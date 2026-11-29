"""In-memory stand-in for imapclient.IMAPClient – only what sync.py uses.

It also enforces the read-only contract: any folder opened without
readonly=True, or any fetch that does not use BODY.PEEK, fails the test.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class FakeFolder:
    uidvalidity: int = 1
    uidnext: int = 1
    messages: dict[int, tuple[bytes, tuple]] = field(default_factory=dict)  # uid -> (raw, flags)
    flags: tuple = (b"\\HasNoChildren",)


class FakeIMAP:
    def __init__(self, condstore: bool = False):
        self.folders: dict[str, FakeFolder] = {"INBOX": FakeFolder()}
        self.selected: str | None = None
        self.condstore = condstore
        self.fetch_log: list[tuple] = []

    # -- test helpers --------------------------------------------------
    def add(self, folder: str, raw: bytes, flags: tuple = ()) -> int:
        f = self.folders.setdefault(folder, FakeFolder())
        uid = f.uidnext
        f.uidnext += 1
        f.messages[uid] = (raw, flags)
        return uid

    def move(self, src: str, uid: int, dst: str) -> int:
        raw, flags = self.folders[src].messages.pop(uid)
        return self.add(dst, raw, flags)

    def delete(self, folder: str, uid: int) -> None:
        del self.folders[folder].messages[uid]

    def reset_uidvalidity(self, folder: str) -> None:
        f = self.folders[folder]
        msgs = list(f.messages.values())
        f.uidvalidity += 1
        f.messages = {}
        f.uidnext = 1
        for raw, flags in msgs:
            self.add(folder, raw, flags)

    # -- IMAPClient API ------------------------------------------------
    def capabilities(self):
        caps = (b"IMAP4REV1", b"IDLE", b"UIDPLUS")
        return caps + ((b"CONDSTORE", b"ENABLE") if self.condstore else ())

    def list_folders(self):
        return [(f.flags + ((b"\\Junk",) if name == "Spam" else ()), b"/", name)
                for name, f in self.folders.items()]

    def folder_status(self, name, what):
        f = self.folders[name]
        out = {b"MESSAGES": len(f.messages), b"UIDNEXT": f.uidnext, b"UIDVALIDITY": f.uidvalidity}
        return {k: v for k, v in out.items() if k in what}

    def select_folder(self, name, readonly=False):
        assert readonly, "sync must open folders read-only (EXAMINE)"
        self.selected = name
        f = self.folders[name]
        return {b"EXISTS": len(f.messages), b"UIDVALIDITY": f.uidvalidity, b"UIDNEXT": f.uidnext}

    def search(self, criteria):
        return sorted(self.folders[self.selected].messages)

    def fetch(self, uids, items, modifiers=None):
        items = [i if isinstance(i, bytes) else i.encode() for i in items]
        assert b"BODY[]" not in items and b"RFC822" not in items, "must use BODY.PEEK[]"
        self.fetch_log.append((self.selected, tuple(items)))
        f = self.folders[self.selected]
        if uids == "1:*":
            uids = list(f.messages)
        out = {}
        for uid in uids:
            if uid not in f.messages:
                continue
            raw, flags = f.messages[uid]
            data = {b"FLAGS": flags, b"SEQ": 1}
            if b"BODY.PEEK[]" in items:
                data[b"BODY[]"] = raw
                data[b"INTERNALDATE"] = datetime(2025, 1, 1, tzinfo=timezone.utc)
                data[b"RFC822.SIZE"] = len(raw)
            out[uid] = data
        return out


def make_raw(n: int, subject: str | None = None, extra: str = "") -> bytes:
    subject = subject or f"Test message {n}"
    return (
        f"From: Sender {n} <sender{n}@example.org>\r\n"
        f"To: me@example.net\r\n"
        f"Subject: {subject}\r\n"
        f"Date: Mon, 0{(n % 9) + 1} Jan 2025 10:00:00 +0100\r\n"
        f"Message-ID: <msg{n}@example.org>\r\n"
        f"{extra}"
        f"MIME-Version: 1.0\r\n"
        f"Content-Type: text/plain; charset=utf-8\r\n"
        f"\r\n"
        f"Hello world {n}\r\n"
    ).encode()
