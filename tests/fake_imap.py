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
    modseq: int = 1


class FakeIMAP:
    SPECIAL = {"Spam": b"\\Junk", "Archiv": b"\\Archive", "Papierkorb": b"\\Trash", "Gesendet": b"\\Sent"}

    def __init__(self, condstore: bool = False, writable: bool = False, copyuid: bool = True,
                 move: bool = True):
        self.folders: dict[str, FakeFolder] = {"INBOX": FakeFolder()}
        self.selected: str | None = None
        self.condstore = condstore
        self.writable = writable      # only action tests may write
        self.copyuid = copyuid
        self.has_move = move
        self.prefix = ""              # personal namespace, e.g. "INBOX."
        self.fetch_log: list[tuple] = []
        self.header_view = None       # how the server shows BODY[HEADER] (Gmail changes it for some mails)
        self.write_log: list[tuple] = []
        # what imaplib keeps of untagged "* OK [CODE data]" answers: {"CODE": [b"data"]}
        self._imap = type("Imaplib", (), {"untagged_responses": {}})()

    # -- test helpers --------------------------------------------------
    def add(self, folder: str, raw: bytes, flags: tuple = ()) -> int:
        f = self.folders.setdefault(folder, FakeFolder())
        uid = f.uidnext
        f.uidnext += 1
        f.messages[uid] = (raw, flags)
        f.modseq += 1
        return uid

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
        caps = (b"IMAP4REV1", b"IDLE", b"UIDPLUS") + ((b"MOVE",) if self.has_move else ())
        return caps + ((b"CONDSTORE", b"ENABLE") if self.condstore else ())

    def list_folders(self, directory="", pattern="*"):
        return [(f.flags + ((self.SPECIAL[name],) if name in self.SPECIAL else ()), b"/", name)
                for name, f in self.folders.items() if pattern in ("*", name)]

    def namespace(self):
        from types import SimpleNamespace
        return SimpleNamespace(personal=[(self.prefix, "/")] if self.prefix else [], other=None, shared=None)

    def folder_exists(self, name):
        return name in self.folders

    def create_folder(self, name):
        self._w()
        self.write_log.append(("create", name))
        self.folders[name] = FakeFolder()

    def subscribe_folder(self, name):
        self.write_log.append(("subscribe", name))

    def rename_folder(self, old, new):
        self._w()
        self.write_log.append(("rename", old, new))
        for name in [n for n in self.folders if n == old or n.startswith(old + "/")]:
            self.folders[new + name[len(old):]] = self.folders.pop(name)

    def delete_folder(self, name):
        self._w()
        assert self.selected != name, "deleting the selected folder"
        self.write_log.append(("delete", name))
        del self.folders[name]

    def folder_status(self, name, what):
        f = self.folders[name]
        out = {b"MESSAGES": len(f.messages), b"UIDNEXT": f.uidnext, b"UIDVALIDITY": f.uidvalidity}
        if self.condstore:
            out[b"HIGHESTMODSEQ"] = f.modseq
        return {k: v for k, v in out.items() if k in what}

    def select_folder(self, name, readonly=False):
        assert readonly or self.writable, "sync must open folders read-only (EXAMINE)"
        self.selected = name
        f = self.folders[name]
        return {b"EXISTS": len(f.messages), b"UIDVALIDITY": f.uidvalidity, b"UIDNEXT": f.uidnext}

    def search(self, criteria):
        msgs = self.folders[self.selected].messages
        if criteria and criteria[0] == "HEADER":        # ["HEADER", name, part of the value]
            want = (criteria[1].lower() + ":").encode()
            return sorted(u for u, (raw, _) in msgs.items() if any(
                line.lower().startswith(want) and criteria[2].encode() in line
                for line in raw.split(b"\r\n\r\n", 1)[0].split(b"\r\n")))
        return sorted(msgs)

    def fetch(self, uids, items, modifiers=None):
        items = [i if isinstance(i, bytes) else i.encode() for i in items]
        assert b"BODY[]" not in items and b"RFC822" not in items, "must use BODY.PEEK[]"
        self.fetch_log.append((self.selected, tuple(items)))
        f = self.folders[self.selected]
        if isinstance(uids, (str, bytes)):
            # like IMAPClient 3: fetch() only works with explicit UIDs
            raise ValueError(f"invalid literal for int() with base 10: {uids!r}")
        out = {}
        for uid in uids:
            if uid not in f.messages:
                continue
            raw, flags = f.messages[uid]
            data = {b"FLAGS": flags, b"SEQ": 1}
            if b"RFC822.SIZE" in items:
                data[b"RFC822.SIZE"] = len(raw)
            if b"BODY.PEEK[HEADER]" in items:
                data[b"BODY[HEADER]"] = raw.split(b"\r\n\r\n", 1)[0] + b"\r\n\r\n"
                if self.header_view:
                    data[b"BODY[HEADER]"] = self.header_view(data[b"BODY[HEADER]"])
            if any(i.startswith(b"BODY.PEEK[HEADER.FIELDS") for i in items):
                mid = next((l for l in raw.split(b"\r\n") if l.lower().startswith(b"message-id:")), b"")
                data[b"BODY[HEADER.FIELDS (MESSAGE-ID)]"] = mid + b"\r\n\r\n"
            if b"BODY.PEEK[]" in items:
                data[b"BODY[]"] = raw
                data[b"INTERNALDATE"] = datetime(2025, 1, 1, tzinfo=timezone.utc)
                data[b"RFC822.SIZE"] = len(raw)
            out[uid] = data
        return out


    # -- write commands (action tests only) -------------------------------
    def _w(self):
        assert self.writable, "write command on a read-only connection"

    def noop(self):
        return b"OK"

    def logout(self):
        return b"BYE"

    def move(self, uids, folder):
        self._w()
        self.write_log.append(("move", self.selected, tuple(uids), folder))
        src, dst = [], []
        for uid in uids:
            src.append(uid)
            dst.append(self.move_msg(self.selected, uid, folder))
        if self.copyuid:   # like real servers: in an untagged OK before the expunges (RFC 6851)
            dv = self.folders[folder].uidvalidity
            self._imap.untagged_responses.setdefault("COPYUID", []).append(
                f"{dv} {','.join(map(str, src))} {','.join(map(str, dst))}".encode())
        return b"Move done"

    def move_msg(self, src, uid, dst):
        raw, flags = self.folders[src].messages.pop(uid)
        return self.add(dst, raw, flags)

    def copy(self, uids, folder):
        self._w()
        self.write_log.append(("copy", self.selected, tuple(uids), folder))
        dst = [self.add(folder, *self.folders[self.selected].messages[u]) for u in uids]
        dv = self.folders[folder].uidvalidity
        return f"[COPYUID {dv} {','.join(map(str, uids))} {','.join(map(str, dst))}] Copy done".encode()

    def uid_expunge(self, uids):
        self._w()
        for u in uids:
            if b"\\Deleted" in self.folders[self.selected].messages[u][1]:
                del self.folders[self.selected].messages[u]

    def append(self, folder, msg, flags=(), msg_time=None):
        self._w()
        if folder not in self.folders:
            raise Exception(f"NO [TRYCREATE] no such folder {folder}")
        self.write_log.append(("append", folder, tuple(flags)))
        self.append_time = msg_time
        uid = self.add(folder, msg, tuple(flags))
        return f"[APPENDUID {self.folders[folder].uidvalidity} {uid}] Append done".encode()

    def add_flags(self, uids, flags, silent=False):
        self._w()
        f = self.folders[self.selected]
        for u in uids:
            raw, fl = f.messages[u]
            f.messages[u] = (raw, tuple(sorted(set(fl) | set(flags))))
        f.modseq += 1

    def remove_flags(self, uids, flags, silent=False):
        self._w()
        f = self.folders[self.selected]
        for u in uids:
            raw, fl = f.messages[u]
            f.messages[u] = (raw, tuple(sorted(set(fl) - set(flags))))
        f.modseq += 1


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
