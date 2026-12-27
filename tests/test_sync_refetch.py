"""Originals that are missing in the app are fetched again from the mail server – on request,
and only if they are byte for byte what the database knows (sync.AccountSyncer._refetch)."""

from __future__ import annotations

from sqlalchemy import select

from mailanalyzer.models import Message, Setting
from mailanalyzer.storage import sha256_hex
from mailanalyzer.sync import REFETCH_KEY, refetch_ask, refetch_wanted

from fake_imap import FakeIMAP, make_raw


def _bodies(imap) -> int:
    return sum(1 for _, items in imap.fetch_log if b"BODY.PEEK[]" in items)


def test_missing_originals_are_fetched_again_only_when_asked(syncer, factory, store, clock):
    imap = FakeIMAP()
    for i in range(1, 5):
        imap.add("INBOX", make_raw(i))
    imap.add("Archiv", make_raw(5))
    syncer.run(imap)
    files = sorted(store.root.rglob("*.eml"))
    kept = {f: f.read_bytes() for f in files}
    assert len(files) == 5
    for f in files:
        f.unlink()                                  # a new installation: the database knows, nothing is there
    before = _bodies(imap)
    clock.advance(60)
    syncer.run(imap)
    assert _bodies(imap) == before and not list(store.root.rglob("*.eml"))      # nobody asked: no extra traffic

    refetch_ask(factory, ["test", "another"])
    assert refetch_wanted(factory, "test")
    clock.advance(60)
    stats = syncer.run(imap)
    assert stats["refetched"] == 5
    assert {f: f.read_bytes() for f in sorted(store.root.rglob("*.eml"))} == kept
    assert not refetch_wanted(factory, "test") and refetch_wanted(factory, "another")
    with factory() as s:
        value = s.get(Setting, REFETCH_KEY).value
    assert value["done"]["test"]["fetched"] == 5 and value["done"]["test"]["missing"] == 5
    # one pass per request: the next sync does not look again
    before = _bodies(imap)
    clock.advance(60)
    syncer.run(imap)
    assert _bodies(imap) == before


def test_only_the_very_same_bytes_are_taken(syncer, factory, store, clock):
    imap = FakeIMAP()
    uids = [imap.add("INBOX", make_raw(i)) for i in range(1, 4)]
    syncer.run(imap)
    with factory() as s:
        shas = {m.sha256 for m in s.scalars(select(Message))}
    for f in list(store.root.rglob("*.eml")):
        f.unlink()
    # the server hands out something else for one mail now, and another one is gone there
    box = imap.folders["INBOX"].messages
    changed = sha256_hex(box[uids[0]][0])
    box[uids[0]] = (box[uids[0]][0] + b"changed on the server\r\n", box[uids[0]][1])
    refetch_ask(factory, ["test"])
    orig_fetch = imap.fetch

    def fetch(uid_list, items, modifiers=None):
        out = orig_fetch(uid_list, items, modifiers) if modifiers else orig_fetch(uid_list, items)
        if b"BODY.PEEK[]" in items:
            out.pop(uids[1], None)                  # no answer for this one
        return out
    imap.fetch = fetch
    clock.advance(60)
    syncer.run(imap)
    stored = {f.stem for f in store.root.rglob("*.eml")}
    assert len(stored) == 1 and stored < shas and changed not in stored
    with factory() as s:
        done = s.get(Setting, REFETCH_KEY).value["done"]["test"]
    assert (done["fetched"], done["differs"], done["gone"]) == (1, 1, 1)
    for f in store.root.rglob("*.eml"):
        assert sha256_hex(f.read_bytes()) == f.stem          # never stored under a name it does not have


def test_a_mail_that_was_too_large_comes_back_as_its_headers(syncer, factory, store, clock):
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1) + b"x" * (2 * 1024 * 1024))
    syncer.cfg.max_message_mb = 1
    syncer.run(imap)
    (only,) = list(store.root.rglob("*.eml"))
    data = only.read_bytes()
    assert len(data) < 10_000                       # the headers and a note, not the two megabytes
    only.unlink()
    refetch_ask(factory, ["test"])
    clock.advance(60)
    assert syncer.run(imap)["refetched"] == 1
    assert only.read_bytes() == data


def test_bringing_originals_back_asks_the_sync_for_the_rest(syncer, factory, store, clock, tmp_path, monkeypatch,
                                                             account_cfg):
    import shutil as sh

    import pytest
    if not (sh.which("7zz") or sh.which("7z")):
        pytest.skip("7-Zip not installed")
    from datetime import datetime, timezone

    from mailanalyzer.backup import BackupRunner
    from mailanalyzer.config import AppConfig, BackupConfig
    imap = FakeIMAP()
    imap.add("INBOX", make_raw(1))
    syncer.run(imap)
    monkeypatch.setenv("MA_BACKUP_PASSWORD", "test-backup-passwort-1234")
    cfg = AppConfig(accounts=[account_cfg], backup=BackupConfig(enabled=True, target_dir=str(tmp_path / "bk")))
    runner = BackupRunner(cfg, factory, store, clock=lambda: datetime(2026, 6, 1, tzinfo=timezone.utc))
    runner.run()
    imap.add("INBOX", make_raw(2))                  # arrived after the last backup run
    clock.advance(60)
    syncer.run(imap)
    sh.rmtree(store.root)
    result = runner.refill()
    assert result["restored"] == 1 and result["missing"] == 1
    assert refetch_wanted(factory, "test")          # what the archives did not hold may be on the server
    clock.advance(60)
    assert syncer.run(imap)["refetched"] == 1
    assert len(list(store.root.rglob("*.eml"))) == 2
    assert runner.refill()["missing"] == 0 and not refetch_wanted(factory, "test")
