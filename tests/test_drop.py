"""Shuttle: files users hand each other – the store, the rules and the addresses."""

from __future__ import annotations

import hashlib
import os
import re
import time
from datetime import timedelta

import pytest
from sqlalchemy import select

from mailanalyzer import drop, dropstore, tenancy, users
from mailanalyzer.models import DropFile, DropItem, DropLog, DropTransfer, utcnow
from test_dav import sign_in
from test_multi_user import ORIGIN, two  # noqa: F401

JSON = {**ORIGIN, "accept": "application/json"}
CHUNK = dropstore.CHUNK


# ------------------------------------------------------------------ helpers
def limits(c, **over):
    """The admin's settings page, as the browser sends it."""
    sign_in(c, 1)
    data = {"enabled": "on", "max_file_gb": "1", "max_user_gb": "2", "max_total_gb": "4", "min_free_gb": "0",
            "default_days": "7", "max_days": "30", "preview": "on", "block": "on", "cache_gb": "10", "webdav_folder": "mail-analyzer-shuttle", **over}
    for key in ("enabled", "preview", "block"):
        if data.get(key) is None:
            del data[key]
    return c.post("/settings/shuttle", headers=JSON, data=data)


def content(size: int, seed: bytes = b"x") -> bytes:
    block = hashlib.sha256(seed).digest()
    return (block * (size // len(block) + 1))[:size]


def upload(c, uid: int, to: list[int], files: dict[str, bytes], send: bool = True, days=None) -> tuple[str, dict]:
    sign_in(c, uid)
    r = c.post("/drop/api/transfers", headers=JSON, json={"recipients": to, "note": "Viel Spaß", "days": days})
    assert r.status_code == 200, r.text
    token, tokens = r.json()["token"], {}
    for name, data in files.items():
        r = c.post(f"/drop/api/transfers/{token}/files", headers=JSON, json={"name": name, "size": len(data)})
        assert r.status_code == 200, r.text
        f = r.json()
        for i in range(f["chunks"]):
            piece = data[i * f["chunk"]:(i + 1) * f["chunk"]]
            r = c.put(f"/drop/api/files/{f['token']}/chunks/{i}", headers={**JSON, "x-chunk-sha256": hashlib.sha256(piece).hexdigest()},
                      content=piece)
            assert r.status_code == 200 and r.json()["received"] == i + 1, r.text
        assert c.post(f"/drop/api/files/{f['token']}/finish", headers=JSON).json() == {"ok": True}
        tokens[name] = f["token"]
    if send:
        r = c.post(f"/drop/api/transfers/{token}/send", headers=JSON)
        assert r.status_code == 200, r.text
    return token, tokens


def shown(c, uid: int, role: str = "") -> list[dict]:
    sign_in(c, uid)
    return c.get("/drop/api/items" + (f"?role={role}" if role else ""), headers=JSON).json()["items"]


def log_of(c, uid: int) -> list[str]:
    with tenancy.as_user(uid), c.app.state.factory() as s:
        return [r.what for r in s.scalars(select(DropLog).order_by(DropLog.id))]


def store_of(c) -> dropstore.DirStore:
    return drop.store_for(c.app.state.config)


def pieces(c) -> list:
    return [p for p in store_of(c).root.rglob("*") if p.is_file() and p.name != dropstore.MARKER]


# -------------------------------------------------------------- the store
def test_a_piece_is_bound_to_its_file_and_its_place():
    key = dropstore.new_key()
    sealed = dropstore.seal(key, "tok", 3, 5, b"hello")
    assert b"hello" not in sealed
    assert dropstore.unseal(key, "tok", 3, 5, sealed) == b"hello"
    for args in (("tok", 2, 5), ("tok", 3, 4), ("other", 3, 5)):          # another place, a shorter file, another file
        with pytest.raises(dropstore.StoreError):
            dropstore.unseal(key, *args, sealed)
    with pytest.raises(dropstore.StoreError):
        dropstore.unseal(key, "tok", 3, 5, sealed[:-1] + bytes([sealed[-1] ^ 1]))
    with pytest.raises(dropstore.StoreError):
        dropstore.unseal(dropstore.new_key(), "tok", 3, 5, sealed)
    assert dropstore.seal(key, "tok", 3, 5, b"hello") != sealed            # a fresh nonce every time


def test_a_store_that_held_files_is_never_started_over(tmp_path):
    store = dropstore.DirStore(tmp_path / "disk")
    assert store.state(False) is None and (store.root / dropstore.MARKER).is_file()
    assert store.state(True) is None
    (store.root / dropstore.MARKER).unlink()                               # the disk is gone: an empty mount point
    assert store.state(True) == "gone" and not (store.root / dropstore.MARKER).exists()
    assert store.state(False) is None                                      # nothing was ever stored: a new store


MOUNT_TABLE = """\
302 290 0:44 / / rw,relatime - overlay overlay rw
328 302 0:45 /thkr/app/data /data rw,nosuid,nodev,relatime - fakeowner /run/host_mark/Users rw,fakeowner
338 302 0:48 /Shuttle/files /drop rw,nosuid,nodev,relatime - fakeowner /run/host_mark/Volumes rw,fakeowner
340 302 8:17 / /mnt/disk rw,relatime - ext4 /dev/sdb1 rw
"""


def test_free_space_is_not_believed_where_the_system_cannot_tell(tmp_path, monkeypatch):
    from pathlib import Path
    known = lambda p: dropstore.free_space_known(Path(p), MOUNT_TABLE)  # noqa: E731
    assert not known("/drop") and not known("/drop/ab/cdef")          # another volume of the computer, seen through a share
    assert known("/data/drop") and known("/mnt/disk/drop") and known("/somewhere")
    assert dropstore.free_space_known(tmp_path, "") and dropstore.free_space_known(tmp_path, "rubbish - \n")
    store = dropstore.DirStore(tmp_path)
    assert isinstance(store.free(), int)
    monkeypatch.setattr(dropstore, "free_space_known", lambda path, table=None: False)
    assert store.free() is None


def test_reading_ranges_across_pieces(tmp_path):
    store, key, sid = dropstore.DirStore(tmp_path), dropstore.new_key(), dropstore.new_id()
    with pytest.raises(OSError):
        store.put(sid, 0, b"x")                                            # not a store yet: nothing is written
    assert store.state(False) is None
    data = content(25, b"r")
    for i in range(3):                                                     # pieces of 10 bytes
        store.put(sid, i, dropstore.seal(key, "t", i, 3, data[i * 10:(i + 1) * 10]))
    get = lambda a=0, b=None: b"".join(dropstore.read(store, key, "t", sid, 25, 10, 3, a, b))  # noqa: E731
    assert get() == data and get(7, 12) == data[7:13] and get(20) == data[20:] and get(24, 99) == data[24:]
    assert get(10, 9) == b""
    store.put(sid, 1, dropstore.seal(key, "t", 1, 3, data[10:19]))         # a piece that is too short
    with pytest.raises(dropstore.StoreError):
        get()


def test_names_are_kept_without_paths_and_tricks():
    assert drop.clean_name("../../etc/passwd") == "passwd"
    assert drop.clean_name("C:\\Users\\a\\Bild.JPG") == "Bild.JPG"
    assert drop.clean_name("rechnung\u202egpj.exe") == "rechnunggpj.exe"   # no direction marks
    assert drop.clean_name("  ..  ") == "Datei" and drop.clean_name("") == "Datei"
    long = drop.clean_name("a" * 400 + ".mp4")
    assert len(long) == 200 and long.endswith(".mp4")


# ----------------------------------------------------------- the whole way
def test_sending_fetching_and_putting_away(two):  # noqa: F811
    assert limits(two).json() == {"ok": True}
    big, small = content(CHUNK + 1000, b"film"), b"kleiner Text\n"
    sign_in(two, 1)
    state = two.get("/drop/api/state", headers=JSON).json()
    assert state["peers"] == [{"id": 2, "name": "Anna"}] and state["store"] is None
    assert state["limits"]["max_file"] == 1024 ** 3 and state["limits"]["days"] == [1, 3, 7, 14, 30]

    # piece by piece; one that is there already is acknowledged, one out of order refused
    r = two.post("/drop/api/transfers", headers=JSON, json={"recipients": [2], "note": "Urlaub"})
    token = r.json()["token"]
    f = two.post(f"/drop/api/transfers/{token}/files", headers=JSON, json={"name": "../Film.mp4", "size": len(big)}).json()
    assert f["name"] == "Film.mp4" and f["chunks"] == 2
    url = f"/drop/api/files/{f['token']}"
    assert two.put(url + "/chunks/1", headers=JSON, content=big[CHUNK:]).status_code == 400
    assert two.put(url + "/chunks/0", headers={**JSON, "x-chunk-sha256": "0" * 64}, content=big[:CHUNK]).status_code == 400
    assert two.put(url + "/chunks/0", headers=JSON, content=big[:CHUNK]).json()["received"] == 1
    assert two.put(url + "/chunks/0", headers=JSON, content=b"anything").json()["received"] == 1
    assert two.post(url + "/finish", headers=JSON).status_code == 400            # not complete yet
    assert two.post(f"/drop/api/transfers/{token}/send", headers=JSON).status_code == 400
    assert two.get(url, headers=JSON).json() == {"ok": True, "received": 1, "chunks": 2, "chunk": CHUNK, "state": "uploading"}
    assert two.put(url + "/chunks/1", headers=JSON, content=big[CHUNK:] + b"!").status_code == 400
    assert two.put(url + "/chunks/1", headers=JSON, content=big[CHUNK:]).json()["received"] == 2
    assert two.post(url + "/finish", headers=JSON).json() == {"ok": True}
    assert shown(two, 2) == []                                                    # nothing before it is sent
    sign_in(two, 2)
    assert two.get(f"/drop/t/{token}/f/{f['token']}").status_code == 404
    assert two.post(f"/drop/api/transfers/{token}/send", headers=JSON).status_code == 404   # not theirs to send
    sign_in(two, 1)
    f2 = two.post(f"/drop/api/transfers/{token}/files", headers=JSON, json={"name": "Notiz.txt", "size": len(small)}).json()
    two.put(f"/drop/api/files/{f2['token']}/chunks/0", headers=JSON, content=small)
    two.post(f"/drop/api/files/{f2['token']}/finish", headers=JSON)
    sent = two.post(f"/drop/api/transfers/{token}/send", headers=JSON).json()["item"]
    assert sent["role"] == "sender" and [x["name"] for x in sent["files"]] == ["Film.mp4", "Notiz.txt"]

    # in the store: nothing readable, no names
    stored = pieces(two)
    assert len(stored) == 3
    raw = b"".join(p.read_bytes() for p in stored)
    assert small not in raw and big[:64] not in raw and b"Film" not in raw
    assert all("Film" not in str(p) and "Notiz" not in str(p) for p in stored)

    # the receiver
    got = shown(two, 2)
    assert len(got) == 1 and got[0]["role"] == "recipient" and got[0]["from"] == "admin" and got[0]["note"] == "Urlaub"
    assert shown(two, 2, "sender") == [] and shown(two, 1, "recipient") == []
    sign_in(two, 2)
    r = two.get(f"/drop/t/{token}/f/{f['token']}")
    assert r.status_code == 200 and r.content == big and r.headers["accept-ranges"] == "bytes"
    assert r.headers["content-type"] == "application/octet-stream" and "attachment" in r.headers["content-disposition"]
    assert "Film.mp4" in r.headers["content-disposition"] and r.headers["x-content-type-options"] == "nosniff"
    r = two.get(f"/drop/t/{token}/f/{f['token']}", headers={"range": f"bytes={CHUNK - 10}-{CHUNK + 9}"})
    assert r.status_code == 206 and r.content == big[CHUNK - 10:CHUNK + 10]
    assert r.headers["content-range"] == f"bytes {CHUNK - 10}-{CHUNK + 9}/{len(big)}" and r.headers["content-length"] == "20"
    assert two.get(f"/drop/t/{token}/f/{f['token']}", headers={"range": "bytes=-5"}).content == big[-5:]
    assert two.get(f"/drop/t/{token}/f/{f['token']}", headers={"range": f"bytes={len(big) - 3}-"}).content == big[-3:]
    r = two.get(f"/drop/t/{token}/f/{f['token']}", headers={"range": f"bytes={len(big)}-"})
    assert r.status_code == 416 and r.headers["content-range"] == f"bytes */{len(big)}"
    assert two.get(f"/drop/t/{token}/f/{f2['token']}").content == small
    assert two.get(f"/drop/t/{token}/f/{'x' * 22}").status_code == 404
    # only the sender takes it back or gives it more time
    assert two.post(f"/drop/api/transfers/{token}/remove", headers=JSON).status_code == 404
    assert two.post(f"/drop/api/transfers/{token}/extend", headers=JSON, json={"days": 14}).status_code == 404

    # the sender sees who fetched it; both have their record
    mine = shown(two, 1)[0]
    assert mine["to"][0]["name"] == "Anna" and mine["to"][0]["loaded_at"]
    assert log_of(two, 1) == ["sent", "fetched"] and log_of(two, 2) == ["received", "loaded", "loaded"]
    sign_in(two, 1)
    assert two.get(f"/drop/t/{token}/f/{f2['token']}").content == small           # the sender may fetch too
    assert two.post(f"/drop/api/transfers/{token}/hide", headers=JSON).status_code == 400

    # the receiver puts it away: gone for them, still there for the sender
    sign_in(two, 2)
    assert two.post(f"/drop/api/transfers/{token}/hide", headers=JSON).json() == {"ok": True}
    assert shown(two, 2) == [] and two.get(f"/drop/t/{token}/f/{f2['token']}").status_code == 404
    assert len(shown(two, 1)) == 1 and len(pieces(two)) == 3

    # the sender takes it back: gone for everybody, and from the store
    sign_in(two, 1)
    assert two.post(f"/drop/api/transfers/{token}/remove", headers=JSON).json() == {"ok": True}
    assert shown(two, 1) == [] and pieces(two) == []
    assert two.get(f"/drop/t/{token}/f/{f2['token']}").status_code == 404
    with tenancy.system(), two.app.state.factory() as s:
        assert s.scalars(select(DropItem)).all() == [] and s.scalars(select(DropFile)).all() == []
    assert log_of(two, 1)[-1] == "removed" and log_of(two, 2)[-1] == "removed"    # 2 had put it away before


def test_nobody_else_reaches_a_transfer(two):  # noqa: F811
    limits(two)
    with two.app.state.factory() as s:
        carl, _ = users.create_user(s, "carl", "Carl")
        s.commit()
        cid = carl.id
    token, files = upload(two, 1, [2], {"a.txt": b"geheim"})
    config = two.app.state.config
    with tenancy.as_user(cid), two.app.state.factory() as s:
        assert drop.items(s) == []
        with pytest.raises(drop.NotFound):
            drop.open_file(s, config, token, files["a.txt"])
        with pytest.raises(drop.NotFound):
            drop.remove(s, token)
        with pytest.raises(drop.NotFound):
            drop.hide(s, token)
        assert s.scalars(select(DropTransfer)).all() == [] and s.scalars(select(DropFile)).all() == []
        assert s.scalars(select(DropLog)).all() == []
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert drop.open_file(s, config, token, files["a.txt"]).name == "a.txt"
        assert s.scalars(select(DropTransfer)).all() == [] and s.scalars(select(DropFile)).all() == []   # not their rows
        assert [i.role for i in s.scalars(select(DropItem))] == ["recipient"]
        with pytest.raises(drop.NotFound):
            drop.building(s, token)
    # a file's token does not open it under another transfer
    other, more = upload(two, 2, [1], {"b.txt": b"anderes"})
    with tenancy.as_user(cid), two.app.state.factory() as s:
        with pytest.raises(drop.NotFound):
            drop.open_file(s, config, other, files["a.txt"])
    with tenancy.as_user(2), two.app.state.factory() as s:
        with pytest.raises(drop.NotFound):
            drop.open_file(s, config, other, files["a.txt"])
    # receivers must be other users that exist
    sign_in(two, 1)
    for bad in ([], [1], [999], ["x"], [2, 999]):
        assert two.post("/drop/api/transfers", headers=JSON, json={"recipients": bad}).status_code == 400


def test_the_limits_hold(two):  # noqa: F811
    limits(two, max_file_gb="0.001", max_user_gb="0.002", max_total_gb="0.003")     # about 1, 2 and 3 MB
    mb = 1024 * 1024
    sign_in(two, 1)
    token = two.post("/drop/api/transfers", headers=JSON, json={"recipients": [2]}).json()["token"]
    add = lambda size, t=token: two.post(f"/drop/api/transfers/{t}/files", headers=JSON, json={"name": "f", "size": size})  # noqa: E731
    assert "leer" in add(0).json()["error"]
    assert "größer" in add(2 * mb).json()["error"]
    assert add(mb).status_code == 200 and add(mb).status_code == 200              # counted before a byte arrived
    assert "reicht dein Platz" in add(mb).json()["error"]
    sign_in(two, 2)
    other = two.post("/drop/api/transfers", headers=JSON, json={"recipients": [1]}).json()["token"]
    assert add(mb, other).status_code == 200
    assert "gerade voll" in add(mb // 2, other).json()["error"]                   # the installation's limit
    # an own limit for one user
    assert limits(two, max_file_gb="0.001", max_user_gb="0.002", max_total_gb="0.01", user_2="0.004").json() == {"ok": True}
    sign_in(two, 2)
    assert two.get("/drop/api/state", headers=JSON).json()["limits"]["max_user"] == int(round(0.004 * 1024)) * mb
    assert add(mb, other).status_code == 200 and add(mb, other).status_code == 200
    # room that has to stay free where the files lie
    limits(two, max_total_gb="4", max_user_gb="2", min_free_gb="100000")
    sign_in(two, 2)
    assert "zu wenig Platz frei" in add(1000, other).json()["error"]
    # where the system cannot tell the free space, that check is left out – and the page says so
    import pytest as _pytest
    with _pytest.MonkeyPatch.context() as m:
        m.setattr(dropstore, "free_space_known", lambda path, table=None: False)
        assert add(1000, other).status_code == 200
        sign_in(two, 1)
        page = two.get("/settings/shuttle").text
        assert "lässt sich hier nicht ermitteln" in page and "wird deshalb nicht geprüft" in page
    assert "wird deshalb nicht geprüft" not in two.get("/settings/shuttle").text
    # the terms
    limits(two)
    sign_in(two, 1)
    for days in (0, 31, "x"):
        assert two.post("/drop/api/transfers", headers=JSON, json={"recipients": [2], "days": days}).status_code == 400
    # a longer term set by the admin is one the sender can choose: the usual steps up to it,
    # and the longest and the usual term themselves
    assert limits(two, max_days="365", default_days="10").status_code == 200
    sign_in(two, 1)
    assert two.get("/drop/api/state", headers=JSON).json()["limits"]["days"] == [1, 3, 7, 10, 14, 30, 60, 90, 180, 365]
    page = two.get("/shuttle").text
    assert '<option value="365">1 Jahr</option>' in page and '<option value="10" selected>10 Tage</option>' in page
    assert two.post("/drop/api/transfers", headers=JSON, json={"recipients": [2], "days": 365}).status_code == 200
    assert two.post("/drop/api/transfers", headers=JSON, json={"recipients": [2], "days": 366}).status_code == 400
    assert limits(two, max_days="45").status_code == 200
    sign_in(two, 1)
    assert two.get("/drop/api/state", headers=JSON).json()["limits"]["days"] == [1, 3, 7, 14, 30, 45]
    limits(two)
    sign_in(two, 1)
    # what does not fit together is refused, in words
    r = limits(two, default_days="40")
    assert r.status_code == 400 and "Frist" in r.json()["error"]
    r = limits(two, max_file_gb="9")
    assert r.status_code == 400 and "aufsteigen" in r.json()["error"]
    assert limits(two, max_file_gb="viel").status_code == 400


def test_time_runs_out_and_leftovers_go(two):  # noqa: F811
    limits(two)
    done, _ = upload(two, 1, [2], {"a.txt": b"eins"}, days=1)
    kept, _ = upload(two, 1, [2], {"b.txt": b"zwei"}, days=14)
    upload(two, 1, [2], {"c.txt": b"drei"}, send=False)
    store, factory, config = store_of(two), two.app.state.factory, two.app.state.config
    assert len(pieces(two)) == 3

    # more time, but never more than the longest term from the day it was sent
    sign_in(two, 1)
    r = two.post(f"/drop/api/transfers/{kept}/extend", headers=JSON, json={"days": 30})
    assert r.status_code == 200
    with tenancy.system(), factory() as s:
        row = s.scalar(select(DropTransfer).where(DropTransfer.token == kept))
        assert abs(drop._aware(row.expires_at) - (drop._aware(row.sent_at) + timedelta(days=30))) < timedelta(seconds=5)
        assert {drop._aware(i.expires_at) for i in s.scalars(select(DropItem).where(DropItem.token == kept))} == {drop._aware(row.expires_at)}
    assert "längste Frist" in two.post(f"/drop/api/transfers/{kept}/extend", headers=JSON, json={"days": 30}).json()["error"]

    later = utcnow() + timedelta(days=2)
    with tenancy.as_user(2), factory() as s:
        assert [i.token for i in drop.items(s, now=later)] == [kept]                 # over its time: not shown, even before the worker came
    with tenancy.system(), factory() as s:
        ids = drop.purge(s, store, now=later)
        s.commit()
    assert len(ids) == 2                                # the one over its time, and the upload nobody finished
    for sid in ids:
        store.remove(sid)
    assert len(pieces(two)) == 1
    assert log_of(two, 1) == ["sent", "sent", "expired"] and log_of(two, 2) == ["received", "received", "expired"]
    assert [i["token"] for i in shown(two, 2)] == [kept]
    with tenancy.system(), factory() as s:
        assert [t.token for t in s.scalars(select(DropTransfer))] == [kept]

    # an upload nobody finished stays for a day, then it goes – without a word in anybody's record
    half, _ = upload(two, 1, [2], {"c.txt": b"drei"}, send=False)
    with tenancy.system(), factory() as s:
        assert drop.purge(s, store, now=utcnow() + timedelta(hours=23)) == []
        ids = drop.purge(s, store, now=utcnow() + timedelta(hours=25))
        s.commit()
    assert len(ids) == 1 and log_of(two, 1)[-1] == "expired"
    for sid in ids:
        store.remove(sid)
    assert len(pieces(two)) == 1

    # pieces nothing points to are swept once they have lain for a day
    lost = dropstore.new_id()
    store.put(lost, 0, b"rest")
    with tenancy.system(), factory() as s:
        assert drop.sweep(s, store) == 0 and len(pieces(two)) == 2
        old = time.time() - 2 * 24 * 3600
        os.utime(store._dir(lost), (old, old))
        assert drop.sweep(s, store) == 1
    assert len(pieces(two)) == 1

    # the worker's round writes down the checksum of what is complete
    with tenancy.system(), factory() as s:
        assert drop.tidy(s, config, store) == ([], 1)
        s.commit()
        assert s.scalar(select(DropFile.sha256)) == hashlib.sha256(b"zwei").hexdigest()


def test_while_the_disk_is_away_nothing_is_lost(two):  # noqa: F811
    limits(two)
    token, files = upload(two, 1, [2], {"a.txt": b"eins"})
    store, factory, config = store_of(two), two.app.state.factory, two.app.state.config
    marker = store.root / dropstore.MARKER
    marker.rename(store.root / "away")
    sign_in(two, 2)
    state = two.get("/drop/api/state", headers=JSON).json()
    assert state["store"] == "gone" and "nicht erreichbar" in state["store_reason"]
    assert len(shown(two, 2)) == 1                                                 # the lists stay
    r = two.get(f"/drop/t/{token}/f/{files['a.txt']}")
    assert r.status_code == 503 and "nicht erreichbar" in r.text
    other = two.post("/drop/api/transfers", headers=JSON, json={"recipients": [1]}).json()["token"]
    r = two.post(f"/drop/api/transfers/{other}/files", headers=JSON, json={"name": "f", "size": 5})
    assert r.status_code == 400 and "nicht erreichbar" in r.json()["error"]
    with tenancy.system(), factory() as s:
        assert drop.tidy(s, config, store) == ([], 0)                              # the worker removes nothing meanwhile
    assert not marker.exists()                                                     # and no new store was started
    # a piece of an upload that was running when the disk went away is refused, not written elsewhere
    with tenancy.as_user(1), factory() as s:
        f = s.scalar(select(DropFile))
        f.received, before = 0, len(pieces(two))
        with pytest.raises(drop.DropError, match="nicht erreichbar"):
            drop.put_chunk(s, config, store, f, 0, b"eins")
        assert len(pieces(two)) == before
        s.rollback()
    (store.root / "away").rename(marker)
    assert two.get(f"/drop/t/{token}/f/{files['a.txt']}").content == b"eins"


def test_switched_off_there_is_no_shuttle(two):  # noqa: F811
    limits(two)
    token, files = upload(two, 1, [2], {"a.txt": b"eins"})
    assert limits(two, enabled=None).json() == {"ok": True}
    for uid in (1, 2):
        sign_in(two, uid)
        assert two.get("/drop/api/state", headers=JSON).status_code == 404
        assert two.get("/drop/api/items", headers=JSON).status_code == 404
        assert two.get(f"/drop/t/{token}/f/{files['a.txt']}").status_code == 404
        assert two.post("/drop/api/transfers", headers=JSON, json={"recipients": [3 - uid]}).status_code == 404
    # the settings stay with the admin – and only with the admin
    sign_in(two, 1)
    page = two.get("/settings/shuttle").text
    assert "Shuttle anbieten" in page and "Anna" in page and 'name="enabled"' in page and 'name="enabled" checked' not in page
    assert "a.txt" not in page                                                     # amounts, no names
    sign_in(two, 2)
    assert "Shuttle anbieten" not in two.get("/settings/shuttle", follow_redirects=True).text
    assert two.post("/settings/shuttle", headers=JSON, data={"enabled": "on"}).status_code == 403
    assert 'href="/settings/shuttle"' not in two.get("/settings").text
    limits(two)
    sign_in(two, 2)
    assert two.get(f"/drop/t/{token}/f/{files['a.txt']}").content == b"eins"       # back as it was


def test_a_deleted_user_leaves_nothing(two):  # noqa: F811
    limits(two)
    with two.app.state.factory() as s:
        carl, _ = users.create_user(s, "carl", "Carl")
        s.commit()
        cid = carl.id
    config, factory = two.app.state.config, two.app.state.factory
    with tenancy.as_user(cid), factory() as s:
        t = drop.create(s, config, [1, 2])
        f = drop.add_file(s, config, store_of(two), t, "c.txt", 4)
        drop.put_chunk(s, config, store_of(two), f, 0, b"vier")
        drop.finish_file(s, f)
        drop.send(s, config, t)
        s.commit()
    upload(two, 1, [cid, 2], {"a.txt": b"eins"})
    assert len(shown(two, 2)) == 2
    with factory() as s:
        users.delete_user(s, s.get(type(carl), cid))
        s.commit()
    with tenancy.system(), factory() as s:
        assert s.scalars(select(DropTransfer.owner_id)).all() == [1]
        assert sorted(s.scalars(select(DropItem.owner_id))) == [1, 2]
        assert cid not in s.scalars(select(DropLog.owner_id)).all()
    assert [i["from"] for i in shown(two, 2)] == ["admin"]


# ------------------------------------------------- the page, the mail, the card
def with_sending(c):
    """The same two users, but both may send mail."""
    from mailanalyzer.config import AccountConfig, AppConfig, ComposeConfig
    from mailanalyzer.web import app as webapp
    old = c.app.state.config
    config = AppConfig(data_dir=old.data_dir, compose=ComposeConfig(enabled=True), drop=old.drop, accounts=[
        AccountConfig(id=f"box{u}", host="127.0.0.1", username=f"box{u}@example.org", password_env="BOX_PW",
                      mode="read_write", owner_id=u, send={"enabled": True, "smtp": {"host": "127.0.0.1"}}) for u in (1, 2)])
    c.app.state.outbox = None           # made anew, with this test's store (the app object outlives a test)
    webapp.apply_config(c.app, config)
    return config


def test_the_page_and_the_sidebar(two):  # noqa: F811
    limits(two)
    sign_in(two, 2)
    page = two.get("/shuttle").text
    assert "Unterhaltungen" in page and "Gerade liegt hier nichts." in page and 'name="to" value="1" checked hidden' in page
    assert 'href="/shuttle?c=1"' in page and "Noch nichts gesendet" in page
    assert "shuttle.js" in page and 'data-chunk="%d"' % CHUNK in page
    token, files = upload(two, 1, [2], {"Urlaub <1>.jpg": b"bild"})
    half, _ = upload(two, 1, [2], {"halb.bin": b"halb"}, send=False)
    sign_in(two, 2)
    page = two.get("/shuttle").text
    assert "Urlaub &lt;1&gt;.jpg" in page and f"/drop/t/{token}/f/{files['Urlaub <1>.jpg']}" in page
    assert "Für mich entfernen" in page and "Nicht mehr benachrichtigen, wenn admin etwas sendet" in page
    assert "halb.bin" not in page and "Für alle löschen" not in page and "Viel Spaß" in page
    link = lambda: re.search(r'<a class="nav" href="/shuttle".*?</a>', two.get("/mail").text, re.S).group(0)  # noqa: E731
    assert '<span class="count unseen">1</span>' in link()
    # the link of the mail: the page at this transfer; anything else says so, without telling more
    r = two.get(f"/shuttle/t/{token}")
    assert r.status_code == 200 and f'id="t-{token}"' in r.text and "sh-bubble them focus" in r.text
    for other in (half, "x" * 22, "kaputt!"):
        r = two.get(f"/shuttle/t/{other}")
        assert r.status_code == 404 and "Diese Sendung gibt es nicht mehr" in r.text and "halb.bin" not in r.text
    two.get(f"/drop/t/{token}/f/{files['Urlaub <1>.jpg']}")
    assert "count" not in link()                                                   # fetched: nothing waits any more
    # the sender's side: what is not sent yet, who fetched, the record
    sign_in(two, 1)
    page = two.get("/shuttle").text
    assert "Angefangen" in page and "halb.bin" in page and "Jetzt senden" in page and "Für alle löschen" in page
    assert "✓ geladen" in page and "Verlauf" in page and "Vom Empfänger geladen" in page
    assert "Frist verlängern auf" in page
    # muting a sender
    sign_in(two, 2)
    assert two.post("/drop/api/mute", headers=JSON, json={"peer": 1}).json() == {"ok": True, "muted": [1]}
    assert "Wieder benachrichtigen, wenn admin etwas sendet" in two.get("/shuttle").text
    assert two.post("/drop/api/mute", headers=JSON, json={"peer": 99}).status_code == 404
    assert two.post("/drop/api/mute", headers=JSON, json={"peer": 1, "on": False}).json()["muted"] == []
    # hidden in the sidebar by the user, gone everywhere when switched off
    limits(two, enabled=None)
    for uid in (1, 2):
        sign_in(two, uid)
        assert two.get("/shuttle").status_code == 404 and 'href="/shuttle"' not in two.get("/mail").text


def test_receivers_are_told_unless_they_muted_the_sender(two):  # noqa: F811
    from mailanalyzer import notify
    from mailanalyzer.models import Notification
    limits(two)
    upload(two, 1, [2], {"a.txt": b"eins"})
    sign_in(two, 2)
    two.post("/drop/api/mute", headers=JSON, json={"peer": 1})
    upload(two, 1, [2], {"b.txt": b"zwei", "c.txt": b"drei"})
    with tenancy.system(), two.app.state.factory() as s:
        rows = s.scalars(select(Notification).where(Notification.kind == "drop")).all()
        assert [(r.owner_id, r.data["files"]) for r in rows] == [(2, 1)]
        text = notify._text(rows, "full", "de")
        assert text["title"] == "Shuttle: neue Datei" and text["body"] == "admin hat dir „a.txt“ bereitgestellt."
        assert text["url"].startswith("/shuttle/t/")
        assert notify._text(rows, "sender", "de")["body"] == "admin hat dir eine Datei bereitgestellt."
        assert notify._text(rows, "none", "en")["body"] == "Something is waiting for you in Shuttle."


def test_the_mail_about_a_transfer_and_the_card_under_it(two):  # noqa: F811
    from mailanalyzer.models import Draft, Message, Outgoing, add_message
    limits(two)
    with_sending(two)
    sign_in(two, 1)
    two.post("/settings/shuttle/address", headers=ORIGIN)
    token, files = upload(two, 1, [2], {"Film.mp4": b"film"}, send=False)
    r = two.post(f"/drop/api/transfers/{token}/send", headers=JSON, json={"mail": True})
    assert r.status_code == 200 and r.json()["mail"] is True, r.text
    store = two.app.state.store
    with tenancy.as_user(1), two.app.state.factory() as s:
        out = s.scalars(select(Outgoing).order_by(Outgoing.id.desc())).first()
        assert out.rcpt_to == ["box2@example.org"] and out.subject == "Shuttle: Film.mp4" and out.state == "queued"
        msg = s.get(Message, out.message_id)
        raw = store.get(msg.sha256).decode()
        msgid, sent_id = out.header_message_id, msg.id
        assert s.scalar(select(DropItem.mail_id)) == msgid
    assert f"http://testserver/shuttle/t/{token}" in raw and "Film.mp4" in raw and "Viel Spa" in raw
    assert "verlangt deine Anmeldung" in raw and "filename=" not in raw           # a link, no attachment
    # the sender's sent copy shows the files
    pane = two.get(f"/messages/{sent_id}/pane").text
    assert 'class="drop-card"' in pane and f"/drop/t/{token}/f/{files['Film.mp4']}" in pane and "In Shuttle öffnen" in pane
    # the receiver's copy, as it comes in from their mailbox
    def arrived(owner, from_addr, mid):
        data = f"From: {from_addr}\r\nMessage-ID: {mid}\r\nSubject: x\r\n\r\nText {os.urandom(4).hex()}\r\n".encode()
        with tenancy.system(), two.app.state.factory() as s:
            m = Message(sha256=store.put(data), size=len(data), source="imap", subject="x", from_addr=from_addr,
                        message_id=mid, first_seen_at=utcnow(), analysis_version=99)
            add_message(s, m, owner)
            s.commit()
            return m.id
    sign_in(two, 2)
    assert 'class="drop-card"' in two.get(f"/messages/{arrived(2, 'box1@example.org', msgid)}/pane").text
    assert 'class="drop-card"' in two.get(f"/messages/{arrived(2, 'box1@example.org', msgid.strip('<>'))}/pane").text
    # a mail that only claims to be it: same Message-ID from somebody else, or another id
    assert 'class="drop-card"' not in two.get(f"/messages/{arrived(2, 'fremd@example.net', msgid)}/pane").text
    assert 'class="drop-card"' not in two.get(f"/messages/{arrived(2, 'box1@example.org', '<anders@example.org>')}/pane").text
    sign_in(two, 1)
    assert 'class="drop-card"' not in two.get(f"/messages/{arrived(1, 'box1@example.org', msgid)}/pane").text   # not the sent copy
    # taken back: no card any more
    two.post(f"/drop/api/transfers/{token}/remove", headers=JSON)
    assert 'class="drop-card"' not in two.get(f"/messages/{sent_id}/pane").text
    # without a mailbox that may send, the transfer goes without a mail
    with_sending(two).compose.enabled = False
    other, _ = upload(two, 1, [2], {"b.txt": b"zwei"}, send=False)
    assert two.post(f"/drop/api/transfers/{other}/send", headers=JSON, json={"mail": True}).json()["mail"] is False
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert s.scalars(select(Draft).where(Draft.subject.like("Shuttle:%"), Draft.state == "editing")).all() == []


# ------------------------------------------------------------ the WebDAV store
class FakeDav:
    """A small WebDAV server: objects in memory, a trash folder that keeps what was deleted."""

    def __init__(self, user="u", password="geheim-123", trash="Papierkorb", ranges=True):
        import base64
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from urllib.parse import unquote
        self.files, self.trash, self.calls = {}, trash, []
        want = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _answer(self, status, body=b"", headers=None):
                self.send_response(status)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _do(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                path = unquote(self.path).strip("/")
                outer.calls.append((self.command, path))
                if self.headers.get("Authorization") != want:
                    return self._answer(401)
                if self.command == "MKCOL":
                    return self._answer(201)
                if self.command == "PUT":
                    new = path not in outer.files
                    outer.files[path] = body
                    return self._answer(201 if new else 204)
                if self.command == "GET":
                    if path not in outer.files:
                        return self._answer(404)
                    data, rng = outer.files[path], self.headers.get("Range")
                    if rng and ranges:
                        a, b = rng.removeprefix("bytes=").split("-")
                        return self._answer(206, data[int(a):int(b) + 1])
                    return self._answer(200, data)
                if self.command == "DELETE":
                    if path not in outer.files:
                        return self._answer(404)
                    data = outer.files.pop(path)
                    if outer.trash and not path.startswith(outer.trash + "/"):
                        outer.files[outer.trash + "/" + path.rsplit("/", 1)[-1]] = data
                    return self._answer(204)
                if self.command == "PROPFIND":
                    inside = sorted(k for k in outer.files if k.rsplit("/", 1)[0] == path)
                    xml = "".join(f"<D:response><D:href>/{k.replace(' ', '%20')}</D:href></D:response>" for k in inside)
                    return self._answer(207, (f'<?xml version="1.0"?><D:multistatus xmlns:D="DAV:"><D:response>'
                                              f"<D:href>/{path}/</D:href></D:response>{xml}</D:multistatus>").encode())
                return self._answer(405)

            do_GET = do_PUT = do_DELETE = do_MKCOL = do_PROPFIND = _do

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def inside(self, folder):
        return sorted(k.rsplit("/", 1)[-1] for k in self.files if k.rsplit("/", 1)[0] == folder)


@pytest.fixture
def dav():
    server = FakeDav()
    yield server
    server.stop()


def test_the_webdav_store_on_the_wire(dav):
    from mailanalyzer import dropremote
    store = dropremote.WebDav(dav.url, "u", "geheim-123", "ein Ordner/shuttle")
    store.ensure()
    name = dropremote.object_name("ab" * 16, 3)
    data = content(5000, b"dav")
    store.put(name, data)
    assert store.get(name) == data and store.get(name, 100, 50) == data[100:150]
    assert store.names() == [name] and dav.inside("ein Ordner/shuttle") == [name]
    # deleted: emptied first, so what the store keeps in its trash folder takes up nothing
    store.delete(name)
    assert store.names() == [] and dav.files == {"Papierkorb/" + name: b""}
    store.delete(name)                                              # gone already: fine
    # with the trash folder named, nothing is left at all
    tidy = dropremote.WebDav(dav.url, "u", "geheim-123", "ein Ordner/shuttle", "Papierkorb")
    tidy.put(name, data)
    tidy.delete(name)
    assert dav.files == {}
    # the check finds the trash folder and whether parts can be read
    assert store.check() == {"ranges": True, "trash": "Papierkorb"} and dav.files == {}
    # a wrong password is said in words
    with pytest.raises(dropremote.RemoteError, match="lehnt die Anmeldung ab"):
        dropremote.WebDav(dav.url, "u", "falsch", "x").ensure()
    with pytest.raises(dropremote.RemoteError):
        dropremote.WebDav("http://127.0.0.1:9", "u", "p", "x", timeout=2).ensure()
    # where pieces lie in an object
    assert dropremote.where(20 * 1024 * 1024, CHUNK, 2) == (0, 2 * (CHUNK + 28), 4 * 1024 * 1024 + 28)
    assert dropremote.where(100 * CHUNK, CHUNK, 17) == (2, CHUNK + 28, CHUNK + 28) and dropremote.objects(17) == 3


def test_a_store_without_byte_ranges_still_works():
    from mailanalyzer import dropremote
    dav = FakeDav(ranges=False, trash="")
    try:
        store = dropremote.WebDav(dav.url, "u", "geheim-123", "s")
        store.put("x", b"0123456789")
        assert store.get("x", 2, 3) == b"234" and store.check() == {"ranges": False, "trash": ""}
    finally:
        dav.stop()


def place_of(c):
    with tenancy.system(), c.app.state.factory() as s:
        return {f.name: f.place for f in s.scalars(select(DropFile))}


def test_files_go_to_the_store_and_the_newest_stay_near(two, dav):  # noqa: F811
    from mailanalyzer import dropremote
    r = limits(two, webdav_enabled="on", webdav_url=dav.url, webdav_user="u", webdav_password="geheim-123",
               webdav_folder="shuttle", cache_gb="0.02")              # room for two of the files below
    assert r.json() == {"ok": True}, r.text
    config, factory, store = two.app.state.config, two.app.state.factory, store_of(two)
    assert config.drop.remote and config.drop.cache_mb == 20
    sign_in(two, 1)
    page = two.get("/settings/shuttle").text
    assert "geheim-123" not in page and "•• gespeichert" in page and "Ein Passwort ist gespeichert" in page and dav.url in page
    # the check: writes, reads, deletes – and notes the trash folder it found
    r = two.post("/settings/shuttle/check", headers=ORIGIN, follow_redirects=True)
    assert "hat alles getan, was Shuttle braucht" in r.text and "„Papierkorb“" in r.text and dav.files == {}
    config = two.app.state.config
    assert config.drop.webdav_trash == "Papierkorb"

    big = {n: content(CHUNK + 1_000_000, n.encode()) for n in ("a.mov", "b.mov", "c.mov", "d.mov")}
    ta, fa = upload(two, 1, [2], {"a.mov": big["a.mov"]})
    assert place_of(two) == {"a.mov": "local"} and dav.inside("shuttle") == []
    # the worker copies it: one object with both pieces, nothing readable in it
    assert drop.round_remote(config, factory, store, True) == 1
    assert place_of(two) == {"a.mov": "both"} and len(dav.inside("shuttle")) == 1
    obj = dav.files["shuttle/" + dav.inside("shuttle")[0]]
    assert len(obj) == len(big["a.mov"]) + 2 * 28 and big["a.mov"][:64] not in obj
    assert dropremote.NAME.fullmatch(dav.inside("shuttle")[0]) and len(pieces(two)) == 2      # and still near
    tb, fb = upload(two, 1, [2], {"b.mov": big["b.mov"]})
    # the third needs room: what is in the store and was not fetched for longest leaves the directory
    tc, fc = upload(two, 1, [2], {"c.mov": big["c.mov"]})
    assert place_of(two) == {"a.mov": "remote", "b.mov": "local", "c.mov": "local"} and len(pieces(two)) == 4
    # … and is read from the store, whole and in parts
    sign_in(two, 2)
    url = f"/drop/t/{ta}/f/{fa['a.mov']}"
    assert two.get(url).content == big["a.mov"]
    assert two.get(url, headers={"range": f"bytes={CHUNK - 5}-{CHUNK + 4}"}).content == big["a.mov"][CHUNK - 5:CHUNK + 5]
    # what is still on its way cannot make room: the next one has to wait; one larger than the room never fits
    sign_in(two, 1)
    t = two.post("/drop/api/transfers", headers=JSON, json={"recipients": [2]}).json()["token"]
    r = two.post(f"/drop/api/transfers/{t}/files", headers=JSON, json={"name": "d.mov", "size": len(big["d.mov"])})
    assert r.status_code == 400 and "Zwischenspeicher von Shuttle ist gerade voll" in r.json()["error"]
    r = two.post(f"/drop/api/transfers/{t}/files", headers=JSON, json={"name": "riesig.mov", "size": 30 * 1024 * 1024})
    assert "größer als der Zwischenspeicher" in r.json()["error"]
    assert drop.round_remote(config, factory, store, False) == 2 and len(dav.inside("shuttle")) == 3
    assert two.post(f"/drop/api/transfers/{t}/files", headers=JSON, json={"name": "d.mov", "size": len(big["d.mov"])}).status_code == 200
    two.post(f"/drop/api/transfers/{t}/remove", headers=JSON)
    # the admin sees where things lie, and that the store did well
    page = two.get("/settings/shuttle").text
    assert "Im Cloud-Speicher" in page and "✓ in Ordnung" in page and "Objekte: 1" in page
    # removed: gone here at once, in the store with the next sweep – and from its trash folder
    dav.files["shuttle/Urlaub.jpg"] = b"not ours"
    with tenancy.system(), factory() as s:
        tag = drop.install(s)["tag"]
        s.commit()
    dav.files["shuttle/" + tag + "0" * 24 + "-00000"] = b"a leftover of ours"
    dav.files["shuttle/" + "f" * 32 + "-00000"] = b"a piece of another installation in the same folder"
    two.post(f"/drop/api/transfers/{ta}/remove", headers=JSON)
    assert drop.round_remote(config, factory, store, True) == 0
    assert len(dav.inside("shuttle")) == 4 and "Urlaub.jpg" in dav.inside("shuttle")      # b, c and what is not ours
    assert "f" * 32 + "-00000" in dav.inside("shuttle")                                   # SR8b G8-07
    assert dav.inside("Papierkorb") == []
    # the store is away: what lies only there waits, what is near still comes
    with tenancy.system(), factory() as s:
        row = s.scalar(select(DropFile).where(DropFile.name == "b.mov"))
        store.remove(row.store_id)
        row.place = "remote"
        s.commit()
    dav.stop()
    sign_in(two, 2)
    r = two.get(f"/drop/t/{tb}/f/{fb['b.mov']}")
    assert r.status_code == 503 and "Cloud-Speicher" in r.text
    assert two.get(f"/drop/t/{tc}/f/{fc['c.mov']}").content == big["c.mov"]
    upload(two, 2, [1], {"e.txt": b"klein"})
    assert drop.round_remote(config, factory, store, False) == 0
    sign_in(two, 1)
    assert "Fehler:" in two.get("/settings/shuttle").text and place_of(two)["e.txt"] == "local"
    # switched on without what it needs: refused in words
    r = limits(two, webdav_enabled="on", webdav_url="", webdav_user="u")
    assert r.status_code == 400 and "fehlen noch" in r.json()["error"]
    assert limits(two, webdav_enabled="on", webdav_url="http://dav.example.org", webdav_user="u").status_code == 400


def test_a_refused_login_is_not_tried_again_and_again(two, dav):  # noqa: F811
    r = limits(two, webdav_enabled="on", webdav_url=dav.url, webdav_user="u", webdav_password="falsch",
               webdav_folder="shuttle")
    assert r.json() == {"ok": True}, r.text
    config, factory, store = two.app.state.config, two.app.state.factory, store_of(two)
    drop._refused.clear()
    upload(two, 1, [2], {"a.txt": b"eins"})
    assert drop.round_remote(config, factory, store, True) == 0
    asked = len(dav.calls)
    assert asked >= 1 and place_of(two) == {"a.txt": "local"}
    # round after round: the store is not asked again with the same login data
    for _ in range(3):
        assert drop.round_remote(config, factory, store, True) == 0
    assert len(dav.calls) == asked
    sign_in(two, 1)
    assert "lehnt die Anmeldung ab" in two.get("/settings/shuttle").text
    # the right password: the next round goes on by itself
    assert limits(two, webdav_enabled="on", webdav_url=dav.url, webdav_user="u", webdav_password="geheim-123",
                  webdav_folder="shuttle").json() == {"ok": True}
    assert drop.round_remote(two.app.state.config, factory, store, True) == 1
    assert place_of(two) == {"a.txt": "both"} and not drop._refused


# ------------------------------------------------------------ from the mail editor
def new_draft(c, **fields) -> int:
    from test_compose import compose_url
    r = c.get(compose_url(c), follow_redirects=False)
    assert r.status_code in (302, 303, 307), r.text
    draft_id = int(r.headers["location"].rsplit("/", 1)[1])
    if fields:
        assert c.post(f"/compose/{draft_id}/save", headers=JSON, json=fields).status_code == 200
    return draft_id


def attach(c, draft_id: int, name: str, data: bytes):
    return c.post(f"/compose/{draft_id}/attachments", headers=ORIGIN, files={"files": (name, data)})


def last_out(c, uid: int = 1):
    from mailanalyzer.models import Message, Outgoing
    with tenancy.as_user(uid), c.app.state.factory() as s:
        out = s.scalars(select(Outgoing).order_by(Outgoing.id.desc())).first()
        raw = c.app.state.store.get(s.get(Message, out.message_id).sha256).decode()
        return out.id, out.header_message_id, list(out.rcpt_to), raw


def test_a_mail_to_users_takes_its_files_by_shuttle(two):  # noqa: F811
    from mailanalyzer.models import Draft, DraftAttachment
    limits(two)
    with_sending(two)
    sign_in(two, 1)
    two.post("/settings/shuttle/address", headers=ORIGIN)
    draft = new_draft(two, to="box2@example.org", subject="Fotos", body="Hier sind sie.\n")
    page = two.get(f"/compose/{draft}").text
    assert 'class="att-via"' in page and "Per Shuttle" in page and "Als Anhang" in page
    assert attach(two, draft, "klein.txt", b"kleiner Text").status_code == 200
    # the editor asks: every recipient is a user, the setting says "always" – so by Shuttle
    state = two.post(f"/compose/{draft}/shuttle", headers=JSON, json={}).json()["shuttle"]
    assert state["allowed"] and state["via"] == "shuttle" and state["token"] is None and state["day"] == 7
    assert [a["filename"] for a in state["attachments"]] == ["klein.txt"]
    # a large file goes up in pieces, into a transfer that belongs to the draft
    state = two.post(f"/compose/{draft}/shuttle", headers=JSON, json={"open": True, "days": 14}).json()["shuttle"]
    token = state["token"]
    assert token and state["day"] == 14
    big = content(CHUNK + 5000, b"gross")
    made = two.post(f"/drop/api/transfers/{token}/files", headers=JSON, json={"name": "gross.bin", "size": len(big)}).json()
    for i in range(made["chunks"]):
        assert two.put(f"/drop/api/files/{made['token']}/chunks/{i}", headers=ORIGIN, content=big[i * CHUNK:(i + 1) * CHUNK]).status_code == 200
    # not complete yet: the mail does not go
    r = two.post(f"/compose/{draft}/send", headers=JSON, json={"confirm": True})
    assert r.status_code == 400 and "vollständig" in r.json()["error"]
    two.post(f"/drop/api/files/{made['token']}/finish", headers=JSON)
    state = two.post(f"/compose/{draft}/shuttle", headers=JSON, json={}).json()["shuttle"]
    assert [(f["filename"], f["ready"]) for f in state["files"]] == [("gross.bin", True)]
    # it is not one of the "started" transfers of the Shuttle page, and it outlives a day
    assert "Angefangen" not in two.get("/shuttle").text
    with tenancy.system(), two.app.state.factory() as s:
        assert drop.purge(s, store_of(two), utcnow() + timedelta(days=3)) == []
        s.rollback()
    sign_in(two, 1)
    r = two.post(f"/compose/{draft}/send", headers=JSON, json={"confirm": True})
    assert r.status_code == 200, r.text
    out_id, msgid, rcpts, raw = last_out(two)
    assert rcpts == ["box2@example.org"] and "Hier sind sie." in raw and "filename=" not in raw
    assert f"http://testserver/shuttle/t/{token}" in raw and "gross.bin" in raw and "klein.txt" in raw
    assert "2 Dateien" in raw and "verlangt deine Anmeldung" in raw
    with tenancy.system(), two.app.state.factory() as s:
        t = s.scalar(select(DropTransfer).where(DropTransfer.token == token))
        assert t.state == "ready" and t.recipients == [2] and t.days == 14 and t.mail_id == msgid
        assert sorted(f.name for f in t.files) == ["gross.bin", "klein.txt"]
        assert s.scalars(select(DraftAttachment)).all() == []
        assert {(i.owner_id, i.role, i.mail_id) for i in s.scalars(select(DropItem))} == {(1, "sender", msgid), (2, "recipient", msgid)}
    # the receiver has the files, whole
    sign_in(two, 2)
    files = {f["name"]: f["token"] for f in two.get("/drop/api/items", headers=JSON).json()["items"][0]["files"]}
    assert two.get(f"/drop/t/{token}/f/{files['gross.bin']}").content == big
    assert two.get(f"/drop/t/{token}/f/{files['klein.txt']}").content == b"kleiner Text"
    # undone: nobody sees the transfer any more, the files wait for the draft again
    sign_in(two, 1)
    assert two.post(f"/outbox/{out_id}/cancel", headers=JSON).json()["draft_id"] == draft
    sign_in(two, 2)
    assert two.get("/drop/api/items", headers=JSON).json()["items"] == []
    assert two.get(f"/drop/t/{token}/f/{files['gross.bin']}").status_code == 404
    sign_in(two, 1)
    state = two.post(f"/compose/{draft}/shuttle", headers=JSON, json={}).json()["shuttle"]
    assert sorted(f["filename"] for f in state["files"]) == ["gross.bin", "klein.txt"] and state["attachments"] == []
    # the draft is thrown away: so are its files
    assert two.post(f"/compose/{draft}/delete", headers=JSON).json() == {"ok": True}
    with tenancy.system(), two.app.state.factory() as s:
        assert s.scalars(select(DropTransfer)).all() == [] and s.get(Draft, draft) is None
    assert pieces(two) == []


def test_how_the_files_of_a_mail_travel_is_the_writers_choice(two):  # noqa: F811
    from mailanalyzer.models import DraftAttachment
    limits(two)
    with_sending(two)
    sign_in(two, 1)
    ask = lambda d, **body: two.post(f"/compose/{d}/shuttle", headers=JSON, json=body).json()["shuttle"]  # noqa: E731
    # somebody outside among the recipients: no Shuttle, and the reason
    draft = new_draft(two, to="box2@example.org, fremd@example.net", subject="x", body="y")
    attach(two, draft, "a.txt", b"eins")
    state = ask(draft)
    assert not state["allowed"] and state["via"] == "attach" and "alle Empfänger Benutzer" in state["why"]
    # … also while the editor has not saved yet: it sends what is typed
    assert ask(draft, to="box2@example.org", cc="", bcc="")["allowed"]
    assert not ask(draft, to="box2@example.org", cc="", bcc="jemand@example.net")["allowed"]
    # somebody in Bcc: in Shuttle the others would see them, so the files go in the mail (SR8b G8-11)
    hidden = ask(draft, to="box1@example.org", cc="", bcc="box2@example.org")
    assert not hidden["allowed"] and hidden["via"] == "attach" and "Bcc" in hidden["why"]
    assert ask(draft, to="box2@example.org", cc="", bcc="BOX2@example.org")["allowed"]      # also in To: nobody hidden
    assert not ask(draft, to="", cc="", bcc="")["allowed"] and ask(draft, to="", cc="", bcc="")["why"] == ""
    assert not ask(draft, to="box1@example.org", cc="", bcc="")["allowed"]          # only myself: nobody to hand it to
    r = two.post(f"/compose/{draft}/send", headers=JSON, json={"confirm": True})
    assert r.status_code == 200 and 'filename="a.txt"' in last_out(two)[3]
    # chosen for one mail: as attachment, although the setting says Shuttle
    draft = new_draft(two, to="box2@example.org", subject="x", body="y")
    attach(two, draft, "b.txt", b"zwei")
    assert ask(draft, via="attach")["via"] == "attach"
    assert two.post(f"/compose/{draft}/send", headers=JSON, json={"confirm": True}).status_code == 200
    raw = last_out(two)[3]
    assert 'filename="b.txt"' in raw and "/shuttle/t/" not in raw
    # the setting of the user: never by itself, and no names in the mail
    assert two.post("/drop/api/prefs", headers=JSON, data={"mode": "never"}).json() == {
        "ok": True, "mode": "never", "names": False, "remind": True, "remind_days": 2}
    assert two.post("/drop/api/prefs", headers=JSON, data={"mode": "quatsch"}).status_code == 400
    page = two.get("/shuttle").text
    assert 'value="never" checked' in page and "Beim Schreiben einer Mail" in page
    draft = new_draft(two, to="box2@example.org", subject="x", body="y")
    attach(two, draft, "geheim.txt", b"drei")
    assert ask(draft)["via"] == "attach" and ask(draft)["mode"] == "never"
    assert ask(draft, via="shuttle")["via"] == "shuttle"
    assert two.post(f"/compose/{draft}/send", headers=JSON, json={"confirm": True}).status_code == 200
    raw = last_out(two)[3]
    assert "/shuttle/t/" in raw and "geheim.txt" not in raw and "eine Datei (4 B)" in raw
    # "only what is too large": small files stay attachments, files in Shuttle go by Shuttle
    assert two.post("/drop/api/prefs", headers=JSON, data={"mode": "large", "names": "on"}).json()["names"] is True
    draft = new_draft(two, to="box2@example.org", subject="x", body="y")
    attach(two, draft, "c.txt", b"vier")
    assert ask(draft)["via"] == "attach"
    token = ask(draft, open=True)["token"]
    made = two.post(f"/drop/api/transfers/{token}/files", headers=JSON, json={"name": "d.bin", "size": 5}).json()
    two.put(f"/drop/api/files/{made['token']}/chunks/0", headers=ORIGIN, content=b"fuenf")
    two.post(f"/drop/api/files/{made['token']}/finish", headers=JSON)
    assert ask(draft)["via"] == "shuttle"
    # then somebody outside is added: the files go back into the mail, as they fit
    two.post(f"/compose/{draft}/save", headers=JSON, json={"to": "box2@example.org, fremd@example.net"})
    assert two.post(f"/compose/{draft}/send", headers=JSON, json={"confirm": True}).status_code == 200
    raw = last_out(two)[3]
    assert 'filename="c.txt"' in raw and 'filename="d.bin"' in raw and "/shuttle/t/" not in raw
    with tenancy.system(), two.app.state.factory() as s:
        assert s.scalars(select(DropTransfer).where(DropTransfer.state == "building")).all() == []
    # … and when they do not fit, the mail says why it does not go
    from mailanalyzer import settings
    with tenancy.as_user(1), two.app.state.factory() as s:
        settings.save_compose_limits(s, two.app.state.config, {"max_attachment_mb": 0.00001})
        s.commit()
    sign_in(two, 1)
    draft = new_draft(two, to="fremd@example.net", subject="x", body="y")
    token = ask(draft, open=True)["token"]
    made = two.post(f"/drop/api/transfers/{token}/files", headers=JSON, json={"name": "e.bin", "size": 500}).json()
    two.put(f"/drop/api/files/{made['token']}/chunks/0", headers=ORIGIN, content=b"x" * 500)
    two.post(f"/drop/api/files/{made['token']}/finish", headers=JSON)
    r = two.post(f"/compose/{draft}/send", headers=JSON, json={"confirm": True})
    assert r.status_code == 400 and "zu groß für eine Mail" in r.json()["error"] and "alle Empfänger Benutzer" in r.json()["error"]
    with tenancy.system(), two.app.state.factory() as s:
        assert s.scalars(select(DraftAttachment).where(DraftAttachment.draft_id == draft)).all() == []
    # the size of a request follows the limit set in the app, not the one of the file
    from mailanalyzer.web import app as webapp
    assert webapp.body_limit("/compose/1/attachments", two.app.state.config, 100) > 100 * 1024 * 1024
    assert webapp.body_limit("/compose/1/attachments", two.app.state.config) < 40 * 1024 * 1024


# ------------------------------------------------------- looking at files, archives
def picture(fmt: str, size=(1200, 800), color=(200, 30, 30)) -> bytes:
    import io
    from PIL import Image
    if fmt == "HEIF":
        import pillow_heif
        pillow_heif.register_heif_opener()
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, fmt)
    return out.getvalue()


MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 5000
PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n" + b"1 0 obj\n<<>>\nendobj\n" * 20
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'


def test_the_kind_of_a_file_is_read_from_its_content():
    from mailanalyzer import dropview
    assert dropview.sniff(picture("JPEG")[:64]) == "image/jpeg" and dropview.sniff(picture("PNG")[:64]) == "image/png"
    assert dropview.sniff(picture("HEIF")[:64]) == "image/heic" and dropview.sniff(MP4[:64]) == "video/mp4"
    assert dropview.sniff(b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 40) == "video/quicktime"
    assert dropview.sniff(PDF[:64]) == "application/pdf" and dropview.sniff(b"PK\x03\x04" + b"\x00" * 60) == "application/zip"
    for other in (SVG, b"<html><script>", b"MZ\x90\x00", b"", b"\x00\x00\x00\x18ftypXXXX"):
        assert dropview.sniff(other[:64]) == "application/octet-stream"
    # what is shown: only kinds from the list, a picture the browser cannot read only with the one made of it
    assert dropview.view_kind("image/jpeg", 1000) == "image" and dropview.view_kind("image/svg+xml", 1000) == ""
    assert dropview.view_kind("image/heic", 1000) == "" and dropview.view_kind("image/heic", 1000, True) == "image"
    assert dropview.view_kind("video/mp4", 10 ** 10) == "video" and dropview.view_kind("text/html", 10) == ""
    assert dropview.view_kind("application/pdf", 1000) == "pdf" and dropview.view_kind("application/pdf", 10 ** 9) == ""
    # a small picture is the app's own JPEG; a broken file or one with too many points gets none
    small, shown = dropview.render(picture("PNG"), "image/png")
    assert small.startswith(b"\xff\xd8\xff") and shown is None and len(small) < 20_000
    small, shown = dropview.render(picture("HEIF", (3000, 2000)), "image/heic")
    assert small.startswith(b"\xff\xd8\xff") and shown.startswith(b"\xff\xd8\xff")
    assert dropview.render(b"\xff\xd8\xff kaputt", "image/jpeg") == (None, None)
    assert dropview.render(picture("PNG"), "image/jpeg") == (None, None)            # not what it says it is
    assert dropview.render(SVG, "image/svg+xml") == (None, None)


def test_pictures_films_and_pdf_are_shown_everything_else_is_a_download(two):  # noqa: F811
    import io
    import zipfile
    from PIL import Image
    limits(two)
    data = {"Foto.jpg": picture("JPEG"), "Handy.HEIC": picture("HEIF", (2400, 1600), (20, 120, 220)), "Film.mp4": MP4,
            "Brief.pdf": PDF, "bild.svg": SVG, "falsch.jpg": b"<html><script>alert(1)</script>", "Foto.JPG": b"zweites"}
    token, files = upload(two, 1, [2], data)
    sign_in(two, 2)
    shown = {f["name"]: f for f in two.get("/drop/api/items", headers=JSON).json()["items"][0]["files"]}
    assert {n: (f["mime"], f["thumb"], f["view"]) for n, f in shown.items()} == {
        "Foto.jpg": ("image/jpeg", True, "image"), "Handy.HEIC": ("image/heic", True, "image"),
        "Film.mp4": ("video/mp4", False, "video"), "Brief.pdf": ("application/pdf", False, "pdf"),
        "bild.svg": ("application/octet-stream", False, ""), "falsch.jpg": ("application/octet-stream", False, ""),
        "Foto.JPG": ("application/octet-stream", False, "")}
    url = lambda name, what="": f"/drop/t/{token}/f/{files[name]}{what}"  # noqa: E731
    # the small picture: a JPEG of the app, in a page that can do nothing
    r = two.get(url("Foto.jpg", "/thumb"))
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and "sandbox" in r.headers["content-security-policy"]
    assert max(Image.open(io.BytesIO(r.content)).size) == 320 and r.headers["x-content-type-options"] == "nosniff"
    assert two.get(url("Film.mp4", "/thumb")).status_code == 404 and two.get(url("bild.svg", "/thumb")).status_code == 404
    # shown: the picture as it is; the one the browser cannot read as the JPEG made of it
    r = two.get(url("Foto.jpg", "/view"))
    assert r.content == data["Foto.jpg"] and r.headers["content-type"] == "image/jpeg" and r.headers["content-disposition"] == "inline"
    r = two.get(url("Handy.HEIC", "/view"))
    assert r.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(r.content)).size == (2048, 1365)
    assert two.get(url("Handy.HEIC")).content == data["Handy.HEIC"]                 # the download is the file itself
    # … and for devices that do not read HEIC: the same photo as a JPEG in full size, made when asked for
    r = two.get(url("Handy.HEIC", "/jpg"))
    assert r.status_code == 200 and "Handy.jpg" in r.headers["content-disposition"] and "attachment" in r.headers["content-disposition"]
    assert Image.open(io.BytesIO(r.content)).size == (2400, 1600) and Image.open(io.BytesIO(r.content)).format == "JPEG"
    assert two.get(url("Foto.jpg", "/jpg")).status_code == 404 and two.get(url("bild.svg", "/jpg")).status_code == 404
    z = zipfile.ZipFile(io.BytesIO(two.get(f"/drop/t/{token}/zip?jpg=1").content))
    assert "Handy.jpg" in z.namelist() and "Handy.HEIC" not in z.namelist() and z.read("Foto.jpg") == data["Foto.jpg"]
    assert Image.open(io.BytesIO(z.read("Handy.jpg"))).size == (2400, 1600)
    # a film: as it is, also in parts (jumping in it)
    r = two.get(url("Film.mp4", "/view"), headers={"Range": "bytes=100-199"})
    assert r.status_code == 206 and r.content == MP4[100:200] and r.headers["content-type"] == "video/mp4"
    # a PDF is for the viewer of the app: opened by itself it is a download
    r = two.get(url("Brief.pdf", "/view"))
    assert r.content == PDF and r.headers["content-type"] == "application/octet-stream" and "attachment" in r.headers["content-disposition"]
    # never shown: what is not on the list, whatever its name says
    for name in ("bild.svg", "falsch.jpg", "Foto.JPG"):
        assert two.get(url(name, "/view")).status_code == 415
        r = two.get(url(name))
        assert r.status_code == 200 and r.headers["content-type"] == "application/octet-stream" and "attachment" in r.headers["content-disposition"]
    # the page: small pictures, "Ansehen", everything as one archive
    page = two.get("/shuttle").text
    assert page.count('class="sh-thumb sh-view"') == 2 and page.count(">Ansehen</button>") == 4 and "Alle als ZIP laden" in page
    assert page.count("als JPG laden") == 1 and f"/drop/t/{token}/zip?jpg=1" in page
    assert f'data-src="{url("Film.mp4", "/view")}"' in page and 'data-kind="pdf"' in page and "dropview.js" in page
    # all of it as one archive: every file whole, the same name twice told apart
    r = two.get(f"/drop/t/{token}/zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.testzip() is None and len(z.namelist()) == 7 and "Foto (2).JPG" in z.namelist()
    assert z.read("Handy.HEIC") == data["Handy.HEIC"] and z.read("Foto.jpg") == data["Foto.jpg"] and z.read("Foto (2).JPG") == b"zweites"
    # the sender sees who fetched; nobody else gets anything
    sign_in(two, 1)
    assert "✓ geladen" in two.get("/shuttle").text
    solo, sfiles = upload(two, 1, [2], {"x.jpg": picture("JPEG")}, send=False)
    sign_in(two, 2)
    for path in (f"/drop/t/{solo}/f/{sfiles['x.jpg']}/thumb", f"/drop/t/{solo}/f/{sfiles['x.jpg']}/view", f"/drop/t/{solo}/zip",
                 f"/drop/t/{token}/f/{'x' * 22}/thumb", f"/drop/t/{'y' * 22}/zip"):
        assert two.get(path).status_code == 404, path
    # the small pictures lie sealed next to the pieces, not in the database
    with tenancy.system(), two.app.state.factory() as s:
        row = s.scalar(select(DropFile).where(DropFile.name == "Foto.jpg"))
        heic = s.scalar(select(DropFile).where(DropFile.name == "Handy.HEIC"))
        assert (row.has_thumb, row.has_view, heic.has_thumb, heic.has_view) == (True, False, True, True)
        jpg_id, heic_id = row.store_id, heic.store_id
    store = store_of(two)
    sealed = store.get_extra(jpg_id, "thumb")
    assert sealed and b"\xff\xd8\xff" not in sealed[:16] and store.get_extra(jpg_id, "view") is None
    assert b"JFIF" not in store.get_extra(heic_id, "view")
    # the pieces leave for the WebDAV store: the small pictures stay
    store.evict(heic_id)
    assert not store.has(heic_id, 0) and two.get(url("Handy.HEIC", "/thumb")).status_code == 200
    assert Image.open(io.BytesIO(two.get(url("Handy.HEIC", "/view")).content)).size == (2048, 1365)
    # … and when one is gone (a directory restored without it), there simply is none
    store.remove(heic_id)
    assert two.get(url("Handy.HEIC", "/thumb")).status_code == 404
    # switched off by the admin: files are downloads, nothing is shown, no file is read for a picture
    limits(two, preview=None)
    sign_in(two, 2)
    assert two.get(url("Foto.jpg", "/view")).status_code == 404 and two.get(url("Foto.jpg")).content == data["Foto.jpg"]
    page = two.get("/shuttle").text
    assert "sh-view" not in page and "Alle als ZIP laden" in page and "als JPG" not in page
    assert two.get(url("Handy.HEIC", "/jpg")).status_code == 404
    off, ofiles = upload(two, 1, [2], {"neu.jpg": picture("JPEG")})
    with tenancy.system(), two.app.state.factory() as s:
        row = s.scalar(select(DropFile).where(DropFile.name == "neu.jpg"))
        assert row.mime == "image/jpeg" and not row.has_thumb and store.get_extra(row.store_id, "thumb") is None


# ------------------------------------------- files Shuttle does not take, known malware
PE = b"MZ" + b"\x00" * 58 + (128).to_bytes(4, "little") + b"\x00" * 64 + b"PE\x00\x00" + b"\x00" * 300
ELF = b"\x7fELF\x02\x01\x01" + b"\x00" * 300
MACHO = b"\xcf\xfa\xed\xfe" + b"\x00" * 300


def test_names_and_contents_shuttle_does_not_take():
    from mailanalyzer import dropblock
    from mailanalyzer.config import DropConfig

    class C:
        drop = DropConfig()
    for name in ("setup.exe", "Bild.JPG.EXE", "x.exe. ", "a.scr", "lies.docm", "start.sh", "x.lnk", "abbild.iso", "a.js", "App.dmg"):
        assert dropblock.match(C, name), name
    for name in ("foto.jpg", "exe.txt", "archiv.zip", "brief.docx", "film.mp4", "notes.shx", "js"):
        assert dropblock.match(C, name) is None, name
    C.drop = DropConfig(block_extra="*.torrent\nGeheim*, *.exe", block_allow=["*.js", "*.iso"])
    assert C.drop.block_extra == ["*.torrent", "geheim*", "*.exe"]
    assert dropblock.match(C, "a.js") is None and dropblock.match(C, "x.iso") is None
    assert dropblock.match(C, "film.TORRENT") == "*.torrent" and dropblock.match(C, "Geheimnis.pdf") == "geheim*"
    assert dropblock.patterns(C).count("*.exe") == 1
    C.drop = DropConfig(block=False, block_extra=["*.torrent"])
    assert dropblock.patterns(C) == [] and dropblock.match(C, "setup.exe") is None
    for bad in ("a/b", "  \x01", "***", "x" * 90):
        with pytest.raises(ValueError):
            DropConfig(block_extra=[bad])
    # programs by their first bytes, whatever they are called
    assert dropblock.content(PE) == "Windows" and dropblock.content(ELF) == "Linux" and dropblock.content(MACHO) == "macOS"
    assert dropblock.content(b"\xca\xfe\xba\xbe\x00\x00\x00\x02" + b"\x00" * 40) == "macOS"
    assert dropblock.content(b"\xca\xfe\xba\xbe\x00\x00\x00\x41" + b"\x00" * 40) == "Java"
    assert dropblock.content(b"L\x00\x00\x00\x01\x14\x02\x00" + b"\x00" * 40) == "Windows-Verknüpfung"
    for fine in (b"MZ ist ein Kennzeichen" + b" " * 80, picture("JPEG"), PDF, b"PK\x03\x04" + b"\x00" * 80, b"", b"MZ"):
        assert dropblock.content(fine) is None


def test_unwanted_files_are_refused_with_the_reason(two):  # noqa: F811
    limits(two)
    sign_in(two, 1)
    assert "*.exe" in two.get("/drop/api/state", headers=JSON).json()["limits"]["blocked"]
    assert "data-blocked=" in two.get("/shuttle").text and "*.exe" in two.get("/shuttle").text
    token = two.post("/drop/api/transfers", headers=JSON, json={"recipients": [2]}).json()["token"]
    add = lambda name, size=400: two.post(f"/drop/api/transfers/{token}/files", headers=JSON, json={"name": name, "size": size})  # noqa: E731
    # by the name: refused before anything is uploaded, and the pattern is named
    r = add("Rechnung.pdf.exe")
    assert r.status_code == 400 and "Muster *.exe" in r.json()["error"]
    r = two.post(f"/drop/api/transfers/{token}/files", headers={**JSON, "accept-language": "en"}, json={"name": "x.docm", "size": 4})
    assert r.status_code == 400
    # by the content: a program called a picture is refused with the first piece, and nothing of it is kept
    for name, body, kind in (("urlaub.jpg", PE, "Windows"), ("daten.bin", ELF, "Linux"), ("lied.mp3", MACHO, "macOS")):
        made = add(name, len(body)).json()
        r = two.put(f"/drop/api/files/{made['token']}/chunks/0", headers=ORIGIN, content=body)
        assert r.status_code == 400 and kind not in r.json()["error"] and "Programme nimmt Shuttle nicht an" in r.json()["error"]
        two.post(f"/drop/api/files/{made['token']}/remove", headers=JSON)
    assert pieces(two) == []
    # what only starts like one is taken
    made = add("text.txt", 100).json()
    assert two.put(f"/drop/api/files/{made['token']}/chunks/0", headers=ORIGIN, content=b"MZ" + b"x" * 98).status_code == 200
    # the admin's list: more patterns, exceptions, and what is no pattern is refused in words
    assert limits(two, block_extra="*.torrent\nGeheim*", block_allow="*.js").json() == {"ok": True}
    sign_in(two, 1)
    assert add("film.torrent").status_code == 400 and add("geheim.txt").status_code == 400 and add("skript.js").status_code == 200
    r = limits(two, block_extra="a/b")
    assert r.status_code == 400 and "kein Muster" in r.json()["error"]
    page = two.get("/settings/shuttle").text
    assert "Unerwünschte Dateien" in page and "*.torrent\ngeheim*</textarea>" in page and "Mitgelieferte Liste" in page
    # switched off: everything is taken again
    limits(two, block=None)
    sign_in(two, 1)
    made = add("setup.exe", len(PE))
    assert made.status_code == 200
    assert two.put(f"/drop/api/files/{made.json()['token']}/chunks/0", headers=ORIGIN, content=PE).status_code == 200
    # from the mail editor: the same check when the attachments become files of the transfer
    limits(two)
    with_sending(two)
    sign_in(two, 1)
    draft = new_draft(two, to="box2@example.org", subject="x", body="y")
    attach(two, draft, "werkzeug.exe", b"kein Programm")
    assert "*.exe" in two.post(f"/compose/{draft}/shuttle", headers=JSON, json={}).json()["shuttle"]["blocked"]
    r = two.post(f"/compose/{draft}/send", headers=JSON, json={"confirm": True})
    assert r.status_code == 400 and "Muster *.exe" in r.json()["error"]


def test_a_file_known_as_malware_is_blocked_for_everybody(two):  # noqa: F811
    import io
    import zipfile
    from mailanalyzer import appconfig, dropscan
    limits(two)
    sign_in(two, 1)
    token, files = upload(two, 1, [2], {"harmlos.txt": b"alles gut", "boese.bin": b"sehr boese", "neu.txt": b"nie gesehen"})
    config, factory, store = two.app.state.config, two.app.state.factory, store_of(two)
    asked = []

    def fake(key, sha):
        asked.append((key, sha))
        return {hashlib.sha256(b"alles gut").hexdigest(): {"known": True, "bad": 1, "total": 70},
                hashlib.sha256(b"sehr boese").hexdigest(): {"known": True, "bad": 41, "total": 70}}.get(sha, {"known": False})
    # off by default, and without a key nothing is asked
    with tenancy.system(), factory() as s:
        drop.hash_pending(s, config, store)
        assert drop.scan_one(s, config, fake) is None and asked == []
        s.commit()
    assert limits(two, scan_enabled="on").json() == {"ok": True}
    page = two.get("/settings/shuttle").text
    assert "Ohne Zugangsschlüssel wird nichts geprüft." in page
    assert limits(two, scan_enabled="on", scan_key="schluessel-123", scan_min="3").json() == {"ok": True}
    config = two.app.state.config
    assert config.drop.scan and config.drop.scan_key() == "schluessel-123"
    page = two.get("/settings/shuttle").text
    assert "schluessel-123" not in page and "Ein Schlüssel ist gespeichert" in page
    with tenancy.system(), factory() as s:
        assert "schluessel-123" not in str(appconfig.overlay(s))            # stored encrypted
        drop._scan_pause.clear()
        assert [drop.scan_one(s, config, fake) for _ in range(4)] == ["known", "bad", "unknown", None]
        s.commit()
    # only checksums left the house
    assert {k for k, _ in asked} == {"schluessel-123"} and all(re.fullmatch(r"[0-9a-f]{64}", sha) for _, sha in asked)
    # the receiver: the blocked file is named with the reason and cannot be had in any way
    sign_in(two, 2)
    shown = {f["name"]: f for f in two.get("/drop/api/items", headers=JSON).json()["items"][0]["files"]}
    assert shown["boese.bin"]["blocked"] == [41, 70] and "blocked" not in shown["harmlos.txt"] and "blocked" not in shown["neu.txt"]
    page = two.get("/shuttle").text
    assert "41 von 70 Prüfprogrammen" in page and f"/f/{files['boese.bin']}" not in page and f"/f/{files['harmlos.txt']}" in page
    assert "geprüft" not in page.split("Verlauf")[0].lower()           # unknown or harmless is not called clean
    r = two.get(f"/drop/t/{token}/f/{files['boese.bin']}")
    assert r.status_code == 403 and "gesperrt" in r.text and b"sehr boese" not in r.content
    assert two.get(f"/drop/t/{token}/f/{files['boese.bin']}/view").status_code == 403
    assert two.get(f"/drop/t/{token}/f/{files['harmlos.txt']}").content == b"alles gut"
    z = zipfile.ZipFile(io.BytesIO(two.get(f"/drop/t/{token}/zip").content))
    assert sorted(z.namelist()) == ["harmlos.txt", "neu.txt"]
    # the sender sees it too, and the admin – without the name of the file
    sign_in(two, 1)
    page = two.get("/shuttle").text
    assert "41 von 70 Prüfprogrammen" in page and "Gesperrt (als Schadsoftware bekannt)" in page
    page = two.get("/settings/shuttle").text
    assert "41 von 70 Prüfprogrammen" in page and "Abfragen heute" in page and "boese.bin" not in page
    # a refused key: said to the admin, and not tried again and again
    def refused(key, sha):
        asked.append("x")
        raise dropscan.ScanError("key")
    upload(two, 1, [2], {"noch.txt": b"eins mehr"})
    before = len(asked)
    with tenancy.system(), factory() as s:
        drop.hash_pending(s, config, store)
        assert [drop.scan_one(s, config, refused, now=100.0), drop.scan_one(s, config, refused, now=200.0)] == ["key", None]
        s.commit()
    assert len(asked) == before + 1
    sign_in(two, 1)
    assert "lehnt den Schlüssel ab" in two.get("/settings/shuttle").text
    # the answer of the database, as it comes over the wire
    with pytest.raises(ValueError):
        dropscan.lookup("k", "kein-hash")


def test_files_go_up_while_the_form_is_filled_in(two):  # noqa: F811
    limits(two)
    sign_in(two, 1)
    page = two.get("/shuttle").text
    assert "data-open='null'" in page and 'class="sh-scene"' in page
    # the page's own transfer: made with the first file, the same one every time, nobody named yet
    opened = two.post("/drop/api/transfers", headers=JSON, json={"open": True}).json()
    token = opened["token"]
    assert opened["files"] == [] and two.post("/drop/api/transfers", headers=JSON, json={"open": True}).json()["token"] == token
    put = lambda name, body, finish=True: (  # noqa: E731
        lambda made: (two.put(f"/drop/api/files/{made['token']}/chunks/0", headers=ORIGIN, content=body),
                      finish and two.post(f"/drop/api/files/{made['token']}/finish", headers=JSON), made["token"])[-1]
    )(two.post(f"/drop/api/transfers/{token}/files", headers=JSON, json={"name": name, "size": len(body)}).json())
    put("eins.txt", b"eins")
    put("halb.txt", b"halb", finish=False)
    # not under "Angefangen": it is what the form shows. A page opened again finds the complete file
    page = two.get("/shuttle").text
    assert "Angefangen" not in page and f'"token": "{token}"' in page.replace('":"', '": "') and "eins.txt" in page
    again = two.post("/drop/api/transfers", headers=JSON, json={"open": True}).json()
    assert [f["name"] for f in again["files"]] == ["eins.txt"]               # what was left half-way is gone
    # sending names the receivers, the sentence and the term
    assert two.post(f"/drop/api/transfers/{token}/send", headers=JSON, json={"recipients": [], "days": 3}).status_code == 400
    assert two.post(f"/drop/api/transfers/{token}/send", headers=JSON, json={"recipients": [1]}).status_code == 400
    r = two.post(f"/drop/api/transfers/{token}/send", headers=JSON, json={"recipients": [2], "note": "Bitte sehr", "days": 3})
    assert r.status_code == 200 and r.json()["item"]["note"] == "Bitte sehr"
    with tenancy.system(), two.app.state.factory() as s:
        t = s.scalar(select(DropTransfer).where(DropTransfer.token == token))
        assert t.state == "ready" and t.recipients == [2] and t.days == 3 and [f.name for f in t.files] == ["eins.txt"]
    sign_in(two, 2)
    assert two.get("/drop/api/items", headers=JSON).json()["items"][0]["note"] == "Bitte sehr"
    # the next file opens a new transfer
    sign_in(two, 1)
    assert two.post("/drop/api/transfers", headers=JSON, json={"open": True}).json()["token"] != token


def test_transfers_show_as_conversations(two):  # noqa: F811
    limits(two)
    with two.app.state.factory() as s:
        third, _ = users.create_user(s, "carl", "Carl")
        s.commit()
        uid3 = third.id
    a, _ = upload(two, 1, [2], {"an-anna.txt": b"eins"})
    g, gf = upload(two, 1, [2, uid3], {"an-beide.txt": b"zwei"})
    b, _ = upload(two, 2, [1], {"von-anna.txt": b"drei"})
    key = f"2-{uid3}"
    # the sender: Anna, Carl (nothing yet), and the group that came about by sending to both
    sign_in(two, 1)
    page = two.get("/shuttle").text
    convs = re.findall(r'class="sh-conv( active)?" href="/shuttle\?c=([0-9-]+)"', page)
    assert {k for _, k in convs} == {"2", str(uid3), key} and convs[-1][1] == str(uid3)        # the empty one last
    assert "Anna, Carl" in page and "Noch nichts gesendet" in page
    # the conversation with Anna: what I sent her and what she sent me, not what went to the group
    page = two.get("/shuttle?c=2").text
    thread = page.split('class="sh-msgs"')[1].split("</section>")[0]
    assert "an-anna.txt" in thread and "von-anna.txt" in thread and "an-beide.txt" not in thread
    assert thread.index("an-anna.txt") < thread.index("von-anna.txt")                          # the newest at the end
    assert 'sh-bubble me' in thread and 'sh-bubble them' in thread and 'name="to" value="2" checked hidden' in page
    assert "has-conv" in page and "Nicht mehr benachrichtigen, wenn Anna etwas sendet" in page
    # the group: its own conversation, sending goes to both
    page = two.get(f"/shuttle?c={key}").text
    thread = page.split('class="sh-msgs"')[1].split("</section>")[0]
    assert "an-beide.txt" in thread and "an-anna.txt" not in thread
    assert page.count('name="to" value=') == 2 and f'name="to" value="{uid3}" checked hidden' in page
    # the link of a mail opens the conversation at its transfer
    page = two.get(f"/shuttle/t/{g}").text
    assert f'id="t-{g}"' in page and "sh-bubble me focus" in page and f'data-conv="{key}"' in page
    # Anna sees the same group from her side: the sender and the other receiver
    sign_in(two, 2)
    page = two.get(f"/shuttle?c=1-{uid3}").text
    thread = page.split('class="sh-msgs"')[1].split("</section>")[0]
    assert "admin, Carl" in page and "an-beide.txt" in thread and "an-anna.txt" not in thread
    assert page.count('class="count unseen"') >= 2          # one waits in each of her two conversations
    # a conversation that does not exist yet: opened by naming its people; nonsense is the default one
    sign_in(two, 1)
    assert "Gerade liegt hier nichts." in two.get(f"/shuttle?c={uid3}").text
    for bad in ("1", "99", "2-2", "x", "2-" * 30):
        assert f'data-conv="{bad}"' not in two.get(f"/shuttle?c={bad}").text
    # the group stays in my list when nothing is in it any more – until I take it out
    assert two.post(f"/drop/api/transfers/{g}/remove", headers=JSON).status_code == 200
    page = two.get(f"/shuttle?c={key}").text
    assert f'href="/shuttle?c={key}"' in page and "Gruppe aus der Liste entfernen" in page and "Gerade liegt hier nichts." in page
    assert two.post("/drop/api/groups/forget", headers=JSON, json={"key": key}).json() == {"ok": True}
    assert f'href="/shuttle?c={key}"' not in two.get("/shuttle").text
    assert two.post("/drop/api/groups/forget", headers=JSON, json={"key": "2"}).status_code == 404


def test_without_the_reader_for_heic_such_photos_are_downloads(two, monkeypatch):  # noqa: F811
    from mailanalyzer import dropview
    monkeypatch.setattr(dropview, "_heif", lambda: False)
    assert dropview.render(picture("HEIF"), "image/heic") == (None, None) and dropview.to_jpeg(picture("HEIF")) is None
    limits(two)
    token, files = upload(two, 1, [2], {"Handy.HEIC": picture("HEIF"), "Foto.jpg": picture("JPEG")})
    sign_in(two, 2)
    shown = {f["name"]: f for f in two.get("/drop/api/items", headers=JSON).json()["items"][0]["files"]}
    assert (shown["Handy.HEIC"]["mime"], shown["Handy.HEIC"]["thumb"], shown["Handy.HEIC"]["view"]) == ("image/heic", False, "")
    assert shown["Foto.jpg"]["view"] == "image" and shown["Foto.jpg"]["thumb"] is True
    page = two.get("/shuttle").text
    assert "als JPG laden" not in page and "mit Fotos als JPG" not in page
    assert two.get(f"/drop/t/{token}/f/{files['Handy.HEIC']}").status_code == 200
    assert two.get(f"/drop/t/{token}/f/{files['Handy.HEIC']}/jpg").status_code == 415


# ------------------------------------------------------------------ the reminder before the end
def _remind(c, days: float) -> int:
    with tenancy.system(), c.app.state.factory() as s:
        n = drop.remind(s, utcnow() + timedelta(days=days))
        s.commit()
        return n


def _ends(c) -> list:
    from mailanalyzer.models import Notification
    with tenancy.system(), c.app.state.factory() as s:
        rows = s.scalars(select(Notification).where(Notification.kind == "dropend").order_by(Notification.owner_id)).all()
        s.expunge_all()
        return rows


def test_a_reminder_before_a_transfer_ends(two):  # noqa: F811
    from mailanalyzer import notify
    limits(two)
    token, _ = upload(two, 1, [2], {"a.txt": b"eins", "b.txt": b"zwei"})      # seven days
    assert _remind(two, 4.9) == 0 and _ends(two) == []                         # two days ahead: not yet
    assert _remind(two, 5.1) == 2
    rows = _ends(two)
    assert [(r.owner_id, r.data["role"], r.data["name"], r.data["count"]) for r in rows] == \
        [(1, "sender", "Anna", 1), (2, "recipient", "admin", 1)]
    mine, theirs = notify._text([rows[0]], "full", "de"), notify._text([rows[1]], "full", "de")
    assert mine["title"] == "Shuttle: Dateien laufen bald ab" and mine["url"] == f"/shuttle/t/{token}"
    assert re.fullmatch(r"Deine Sendung an Anna läuft am \d\d\.\d\d\. ab und wurde noch nicht von allen abgeholt\.", mine["body"])
    assert re.fullmatch(r"Die Dateien von admin sind noch bis \d\d\.\d\d\. verfügbar\.", theirs["body"])
    assert notify._text([rows[1]], "none", "en")["body"] == "Files in Shuttle are available for a short time only."
    assert notify._text([rows[0]], "none", "de")["body"].startswith("Eine deiner Sendungen läuft bald ab")
    assert _remind(two, 5.5) == 0 and len(_ends(two)) == 2                     # once
    # more time: the mark is gone, and the reminder comes again before the new end
    sign_in(two, 1)
    assert two.post(f"/drop/api/transfers/{token}/extend", headers=JSON, json={"days": 14}).status_code == 200
    assert _remind(two, 5.5) == 0
    assert _remind(two, 12.1) == 2 and len(_ends(two)) == 4


def test_who_is_not_reminded(two):  # noqa: F811
    limits(two)
    # the receiver fetched one of two files: they are reminded, the sender is not
    token, files = upload(two, 1, [2], {"a.txt": b"eins", "b.txt": b"zwei"})
    sign_in(two, 2)
    assert two.get(f"/drop/t/{token}/f/{files['a.txt']}").status_code == 200
    assert _remind(two, 5.1) == 1 and [r.owner_id for r in _ends(two)] == [2]
    # everything fetched: nobody
    token, files = upload(two, 1, [2], {"c.txt": b"drei"})
    sign_in(two, 2)
    assert two.get(f"/drop/t/{token}/f/{files['c.txt']}").status_code == 200
    assert _remind(two, 5.1) == 0 and len(_ends(two)) == 1
    with tenancy.system(), two.app.state.factory() as s:
        assert s.scalar(select(DropItem.id).where(DropItem.reminded_at.is_(None))) is None


def test_the_reminder_follows_each_users_setting(two):  # noqa: F811
    limits(two)
    sign_in(two, 2)
    page = two.get("/shuttle").text
    assert "Vor Ablauf erinnern" in page and '<option value="2" selected>' in page
    r = two.post("/drop/api/prefs", headers=JSON, data={"part": "remind", "remind_days": "4"})      # switched off
    assert r.json()["remind"] is False and r.json()["remind_days"] == 4 and r.json()["names"] is True
    assert two.post("/drop/api/prefs", headers=JSON, data={"part": "remind", "remind": "on", "remind_days": "9"}).status_code == 400
    sign_in(two, 1)
    assert two.post("/drop/api/prefs", headers=JSON, data={"part": "remind", "remind": "on", "remind_days": "7"}).json()["remind_days"] == 7
    upload(two, 1, [2], {"a.txt": b"eins"})                                    # seven days: no longer than the sender's seven
    assert _remind(two, 5.1) == 0
    two.post("/drop/api/prefs", headers=JSON, data={"part": "remind", "remind": "on", "remind_days": "3"})
    assert _remind(two, 3.9) == 0
    assert _remind(two, 4.1) == 1 and [r.owner_id for r in _ends(two)] == [1]  # the receiver switched it off
    # a muted sender does not remind either; several transfers come as one message
    sign_in(two, 2)
    two.post("/drop/api/prefs", headers=JSON, data={"part": "remind", "remind": "on", "remind_days": "2"})
    two.post("/drop/api/mute", headers=JSON, json={"peer": 1})
    upload(two, 1, [2], {"b.txt": b"zwei"})
    upload(two, 2, [1], {"c.txt": b"drei"})
    upload(two, 2, [1], {"d.txt": b"vier"})
    from mailanalyzer import notify
    assert _remind(two, 5.1) == 5              # user 1: one sent and two received (three days ahead); user 2: two sent
    rows = _ends(two)
    assert sorted((r.owner_id, r.data["count"]) for r in rows) == [(1, 1), (1, 3), (2, 2)]
    many = next(r for r in rows if r.data["count"] == 3)
    assert notify._text([many], "full", "de") == {"title": "Shuttle: Dateien laufen bald ab", "url": "/shuttle",
                                                  "body": "3 Sendungen in Shuttle laufen bald ab.", "tag": f"dropend-{many.id}"}


def test_no_reminder_in_quiet_hours(two):  # noqa: F811
    from mailanalyzer import notify
    limits(two)
    upload(two, 1, [2], {"a.txt": b"eins"})
    when = utcnow() + timedelta(days=5.1)
    local = when.astimezone()
    with tenancy.as_user(2), two.app.state.factory() as s:
        p = notify.prefs(s)
        p.quiet_from, p.quiet_to = f"{local.hour:02d}:00", f"{(local.hour + 1) % 24:02d}:00"
        notify.save_prefs(s, p)
        s.commit()
    assert _remind(two, 5.1) == 1 and [r.owner_id for r in _ends(two)] == [1]
    assert _remind(two, 5.1 + 1 / 24) == 1 and [r.owner_id for r in _ends(two)] == [1, 2]     # after them


# ------------------------------------------------------------------ the share menu of a device
def test_the_installed_app_stands_in_the_share_menu(two):  # noqa: F811
    limits(two)
    target = two.get("/manifest.webmanifest").json()["share_target"]
    assert target == {"action": "/shuttle/share", "method": "POST", "enctype": "multipart/form-data",
                      "params": {"files": [{"name": "files", "accept": ["*/*"]}]}}
    # the service worker takes the files; a request that reaches the app found none at work
    sign_in(two, 2)
    r = two.post("/shuttle/share", headers=ORIGIN, files={"files": ("a.txt", b"eins")}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/shuttle?shared=0"
    big = two.post("/shuttle/share", headers={**ORIGIN, "content-length": str(3 * 1024 ** 3)}, content=b"x", follow_redirects=False)
    assert big.status_code == 303                                               # the body is not read, however large
    assert two.get("/shuttle/share", follow_redirects=False).headers["location"] == "/shuttle"
    assert two.get("/shuttle?shared=0").status_code == 200
    with tenancy.system(), two.app.state.factory() as s:
        assert s.scalar(select(DropTransfer.id)) is None                        # nothing was taken
    limits(two, enabled=None)
    assert "share_target" not in two.get("/manifest.webmanifest").json()


# ------------------------------------------------------------------ the way in for a shortcut on a device
def _shortcut(c, uid: int, name: str = "Teilen am Telefon") -> dict:
    """A password for a shortcut, made on the settings page; as the header a device sends."""
    sign_in(c, uid)
    page = c.post("/settings/devices/shuttle", headers=ORIGIN, data={"name": name}).text
    secret = re.search(r'<code class="token setup">https://testserver#([a-z0-9-]+)</code>', page).group(1)
    assert f'data-copy="https://testserver#{secret}"' in page
    c.cookies.clear()
    return {"authorization": f"Bearer {secret}"}


def _in(c, method: str, path: str, auth: dict | None = None, body: bytes = b"", **headers):
    return c.request(method, "https://testserver/shuttle/in/" + path, headers={**(auth or {}), **headers}, content=body,
                     follow_redirects=False)


def test_a_shortcut_hands_files_to_shuttle_and_sends_them(two):  # noqa: F811
    from test_dav import switch
    limits(two)
    # not there while devices are switched off, and while nobody has such a password
    assert _in(two, "GET", "people", {"authorization": "Bearer abcde-fghij-kmnop-qrstu"}).status_code in (303, 401, 404)
    switch(two)
    sign_in(two, 1)
    page = two.get("/settings/devices").text
    assert "Shuttle: Dateien vom Gerät teilen" in page and "https://testserver/shuttle/in/" in page
    two.cookies.clear()
    assert _in(two, "GET", "people", {"authorization": "Bearer abcde-fghij-kmnop-qrstu"}).status_code in (303, 401, 404)
    auth = _shortcut(two, 1)
    sign_in(two, 1)
    assert "Teilen am Telefon" in two.get("/settings/devices").text
    # the ready-made shortcut: a signed file without address or password, only for somebody signed in
    got = two.get("/settings/devices/Shuttle.shortcut")
    assert got.status_code == 200 and got.content[:4] == b"AEA1" and 'filename="Shuttle.shortcut"' in got.headers["content-disposition"]
    assert b"testserver" not in got.content
    two.cookies.clear()
    assert two.get("/settings/devices/Shuttle.shortcut", follow_redirects=False).status_code in (303, 401)
    # whom
    assert _in(two, "GET", "people").status_code == 401
    assert _in(two, "GET", "people", {"authorization": "Bearer abcde-fghij-kmnop-qrstu"}).status_code == 401
    assert _in(two, "GET", "people", auth, origin="https://evil.example").status_code == 403
    assert two.get("http://testserver/shuttle/in/people", headers=auth, follow_redirects=False).status_code != 200   # HTTPS only
    r = _in(two, "GET", "people", auth)
    assert r.status_code == 200 and r.json()["people"] == [{"to": "2", "name": "Anna"}] and r.json()["choose"] == {"Anna": "2"}
    # a transfer, two files (one larger than a piece, one without a name), sent
    assert _in(two, "POST", "open?to=9", auth).status_code == 400
    assert _in(two, "POST", "open?to=1", auth).status_code == 400              # not to myself
    t = _in(two, "POST", "open?to=2", auth).json()["t"]
    big = content(CHUNK + 1234, b"film")
    r = _in(two, "POST", f"files?t={t}&name=Urlaub%20am%20See.mov", auth, big)
    assert r.status_code == 200 and r.json() == {"ok": True, "t": t, "name": "Urlaub am See.mov", "size": len(big)}, r.text
    r = _in(two, "POST", f"files?t={t}", auth, b"\xff\xd8\xff\xe0" + b"bild" * 50)
    assert r.status_code == 200 and re.fullmatch(r"Datei \d{4}-\d\d-\d\d \d\d\.\d\d\.\d\d\.jpg", r.json()["name"])
    # what Shuttle does not take is refused here too, and nothing of it stays
    r = _in(two, "POST", f"files?t={t}&name=setup.exe", auth, b"MZ" + b"\0" * 100)
    assert r.status_code == 400 and "*.exe" in r.json()["error"]
    r = _in(two, "POST", f"files?t={t}&name=harmlos.txt", auth, b"\x7fELF" + b"\0" * 200)
    assert r.status_code == 400 and "ihrem Inhalt nach" in r.json()["error"] and "Linux" not in r.json()["error"]
    assert _in(two, "POST", f"files?t={t}&name=leer.txt", auth, b"").status_code == 400
    # a name without an ending gets the one the file has; a name of dots only counts as none
    from mailanalyzer.web import dropin
    assert dropin._name("IMG_1234.", b"\xff\xd8\xff\xe0" + b"\0" * 20) == "IMG_1234.jpg"
    assert dropin._name(" Brief  an Oma.pdf ", b"%PDF-1.7") == "Brief an Oma.pdf"
    assert dropin._name(".", b"%PDF-1.7").startswith("Datei ") and dropin._name(".", b"%PDF-1.7").endswith(".pdf")
    assert _in(two, "POST", "files?t=gibtsnicht&name=a.txt", auth, b"eins").status_code == 404
    with tenancy.system(), two.app.state.factory() as s:
        assert sorted(s.scalars(select(DropFile.state)).all()) == ["ready", "ready"]
        assert s.scalar(select(DropTransfer.state)) == "building"
    r = _in(two, "POST", f"send?t={t}", auth)
    assert r.status_code == 200 and r.json()["files"] == 2 and r.json()["text"] == "2 Dateien an Anna gesendet.", r.text
    assert _in(two, "POST", f"send?t={t}", auth).status_code == 404            # once
    # the receiver has them, whole
    sign_in(two, 2)
    page = two.get("/shuttle").text
    assert "Urlaub am See.mov" in page
    with tenancy.system(), two.app.state.factory() as s:
        ftoken = s.scalar(select(DropFile.token).where(DropFile.name == "Urlaub am See.mov"))
    assert two.get(f"/drop/t/{t}/f/{ftoken}").content == big
    two.cookies.clear()
    # the password opens nothing else: not the pages, not the files, not another user's way in
    assert two.get(f"https://testserver/drop/t/{t}/f/{ftoken}", headers=auth, follow_redirects=False).status_code != 200
    assert two.get("https://testserver/shuttle", headers=auth, follow_redirects=False).status_code != 200
    assert two.request("PROPFIND", "https://testserver/dav/", headers=auth).status_code != 207
    # taken back: at once
    sign_in(two, 1)
    with tenancy.system(), two.app.state.factory() as s:
        from mailanalyzer.models import ApiToken
        tid = s.scalar(select(ApiToken.id).where(ApiToken.scope == "drop"))
    two.post(f"/settings/devices/{tid}/remove", headers=ORIGIN)
    two.cookies.clear()
    assert _in(two, "GET", "people", auth).status_code in (303, 401, 404)


def test_a_file_from_a_shortcut_that_breaks_off_leaves_nothing(two):  # noqa: F811
    from test_dav import switch
    limits(two)
    switch(two)
    auth = _shortcut(two, 1)
    t = _in(two, "POST", "open?to=2", auth).json()["t"]
    assert _in(two, "POST", f"send?t={t}", auth).status_code == 400            # nothing in it yet
    # larger than one request may be
    assert _in(two, "POST", f"files?t={t}&name=a.bin", auth, b"x", **{"content-length": str(3 * 1024 ** 3)}).status_code == 413
    with tenancy.system(), two.app.state.factory() as s:
        assert s.scalar(select(DropFile.id)) is None
    store = drop.store_for(two.app.state.config)
    assert list(store.ids()) == []


def test_after_a_restore_transfers_without_their_files_go(two):  # noqa: F811
    """A full backup holds the rows of Shuttle, never its files."""
    limits(two)
    kept, _ = upload(two, 1, [2], {"bleibt.txt": content(5000)})
    lost, _ = upload(two, 1, [2], {"weg.txt": content(5000, b"y")})
    with tenancy.system(), two.app.state.factory() as s:
        sid = s.scalar(select(DropFile.store_id).join(DropTransfer).where(DropTransfer.token == lost))
    store_of(two).remove(sid)                      # as in a new installation: the pieces are not there
    with tenancy.system(), two.app.state.factory() as s:
        assert drop.after_restore(s, store_of(two)) == 1
        s.commit()
    assert [i["token"] for i in shown(two, 2)] == [kept] and [i["token"] for i in shown(two, 1)] == [kept]
    assert log_of(two, 2)[-1] == "lost" and log_of(two, 1)[-1] == "lost"
    # pieces that lie in the WebDAV store may have outlived the old installation: such a file stays
    with tenancy.system(), two.app.state.factory() as s:
        f = s.scalar(select(DropFile).join(DropTransfer).where(DropTransfer.token == kept))
        f.place = "remote"
        store_of(two).remove(f.store_id)
        s.commit()
        assert drop.after_restore(s, store_of(two)) == 0
