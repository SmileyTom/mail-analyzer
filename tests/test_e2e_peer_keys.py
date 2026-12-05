"""Keys of others (Review 7, A3/A4): look-up at keys.openpgp.org while writing,
confirming a fingerprint, and the warning when a confirmed key changes."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from mailanalyzer import cryptosend, netchecks, pgpcrypt, tenancy
from mailanalyzer.models import Message, PeerKey
from test_e2e_send import _crypto, _draft, send  # noqa: F401
from test_encryption_web import PAGE, _enable, _security_unlocked  # noqa: F401
from test_multi_user import ORIGIN, two  # noqa: F401

pytestmark = pytest.mark.real_access
STRANGER = "fremd@example.net"


@pytest.fixture(autouse=True)
def _fresh_limits():
    cryptosend._ks_use.clear()
    cryptosend._wkd_use.clear()
    yield
    cryptosend._ks_use.clear()
    cryptosend._wkd_use.clear()


class FakeKeyserver:
    """Stands in for keys.openpgp.org: address → armored key (missing: HTTP 404)."""

    def __init__(self, keys: dict[str, bytes] | None = None, fail: bool = False):
        self.keys, self.fail, self.urls = keys or {}, fail, []

    def __call__(self, url: str, limit: int, agent: str = "", timeout: float = 0) -> bytes:
        self.urls.append(url)
        assert url.startswith("https://keys.openpgp.org/vks/v1/by-email/")
        if self.fail:
            raise OSError("timed out")
        addr = url.rsplit("/", 1)[1].replace("%40", "@")
        if addr not in self.keys:
            raise netchecks.FetchError("HTTP 404")
        return self.keys[addr]


def _armored(key) -> bytes:
    return pgpcrypt.armor_public(key.public).encode()


def _peer_rows(c) -> list[PeerKey]:
    with c.app.state.factory() as s:
        with tenancy.system():
            return list(s.scalars(select(PeerKey).where(PeerKey.source == "keyserver")))


# ------------------------------------------------------------------ the fetch itself
def test_fetch_takes_only_a_key_for_exactly_that_address():
    mine, other = pgpcrypt.generate(STRANGER), pgpcrypt.generate("jemand@example.net")
    fake = FakeKeyserver({STRANGER: _armored(mine), "falsch@example.net": _armored(other)})
    res = netchecks.fetch_keyserver("Fremd@Example.NET", fake)
    assert res.status == "ok" and res.fingerprint.lower() == mine.fingerprint and b"BEGIN PGP" not in res.key
    assert netchecks.fetch_keyserver("falsch@example.net", fake).status == "none"     # user ID does not match
    assert netchecks.fetch_keyserver("niemand@example.net", fake).status == "none"    # 404
    assert netchecks.fetch_keyserver(STRANGER, FakeKeyserver(fail=True)).status == "error"
    assert netchecks.keyserver_url("a/b?c@example.net") == \
        "https://keys.openpgp.org/vks/v1/by-email/a%2Fb%3Fc@example.net"


def test_lookup_is_cached_and_limited(send):
    c = send
    fake = FakeKeyserver({STRANGER: _armored(pgpcrypt.generate(STRANGER))})
    with tenancy.as_user(1), c.app.state.factory() as s:
        out = cryptosend.keyserver_lookup(s, 1, [STRANGER, "a@example.net", "b@example.net", "c@example.net"], fake)
        s.commit()
    assert out == {STRANGER: "ok", "a@example.net": "none", "b@example.net": "none", "c@example.net": "later"}
    assert len(fake.urls) == 3                                     # three per check while writing
    with tenancy.as_user(1), c.app.state.factory() as s:
        again = cryptosend.keyserver_lookup(s, 1, [STRANGER, "a@example.net"], fake)
    assert again == {STRANGER: "ok", "a@example.net": "none"} and len(fake.urls) == 3   # from the cache
    cryptosend._ks_use[1] = [__import__("time").monotonic()] * cryptosend.KS_PER_HOUR
    with tenancy.as_user(1), c.app.state.factory() as s:
        assert cryptosend.keyserver_lookup(s, 1, ["d@example.net"], fake) == {"d@example.net": "later"}


# ------------------------------------------------------------------ while writing
def test_keyserver_only_with_the_switch_and_not_automatic(send, monkeypatch):
    c = send
    stranger = pgpcrypt.generate(STRANGER)
    fake = FakeKeyserver({STRANGER: _armored(stranger)})
    monkeypatch.setattr(netchecks, "https_get", fake)
    draft_id, fields = _draft(c, to=STRANGER)
    j = _crypto(c, draft_id, fields)
    assert j["action"] == "plain" and j["missing"] == [STRANGER] and fake.urls == []   # switch off: no request
    _enable(c, protect_subject="on", keyserver="on")
    j = _crypto(c, draft_id, fields)
    assert fake.urls and j["sources"] == {STRANGER: "keyserver"} and j["trust"] == {STRANGER: "unconfirmed"}
    assert j["action"] == "plain" and j["possible"] and "keys.openpgp.org" in j["reason"]   # not automatic …
    j = _crypto(c, draft_id, {**fields, "crypto": "encrypt"})
    assert j["action"] == "encrypt" and j["possible"]                                    # … but "Encrypt" works
    assert len(_peer_rows(c)) == 1


def test_wkd_while_writing(send, monkeypatch):
    """R7-B4: with the admin switch "Web Key Directory" on, the recipient's domain is
    asked while writing (before keys.openpgp.org); its key counts as confirmed."""
    c = send
    stranger = pgpcrypt.generate(STRANGER)
    urls: list[str] = []

    def fake(url: str, limit: int) -> bytes:
        urls.append(url)
        if url.startswith("https://openpgpkey.example.net/"):
            return stranger.public
        raise netchecks.FetchError("HTTP 404")

    monkeypatch.setattr(netchecks, "wkd_quick", fake)
    monkeypatch.setattr(netchecks, "https_get", FakeKeyserver())
    draft_id, fields = _draft(c, to=STRANGER)
    assert _crypto(c, draft_id, fields)["missing"] == [STRANGER] and urls == []        # switch off
    monkeypatch.setattr(c.app.state.config.checks, "wkd", True)
    j = _crypto(c, draft_id, fields)
    assert j["sources"] == {STRANGER: "wkd"} and j["trust"] == {STRANGER: "domain"} and j["action"] == "encrypt"
    assert len(urls) == 1
    _crypto(c, draft_id, fields)
    assert len(urls) == 1                                                              # cached
    with c.app.state.factory() as s:
        with tenancy.system():
            assert s.scalar(select(PeerKey.status).where(PeerKey.address == STRANGER, PeerKey.source == "wkd")) == "ok"


def test_confirming_a_fingerprint_and_a_changed_key(send, monkeypatch):
    c = send
    stranger = pgpcrypt.generate(STRANGER)
    monkeypatch.setattr(netchecks, "https_get", FakeKeyserver({STRANGER: _armored(stranger)}))
    _enable(c, protect_subject="on", keyserver="on")
    page = c.get(PAGE + "/peer", params={"address": STRANGER})
    assert page.status_code == 200
    groups = " ".join(stranger.fingerprint.upper()[i:i + 4] for i in range(0, 40, 4))
    assert groups in page.text and "<svg" in page.text and "Stimmt überein" in page.text
    # only the key the app would use can be confirmed – not a typed-in fingerprint
    r = c.post(PAGE + "/peer", headers=ORIGIN, follow_redirects=False,
               data={"address": STRANGER, "fingerprint": "ab" * 20})
    assert "error=" in r.headers["location"]
    r = c.post(PAGE + "/peer", headers=ORIGIN, follow_redirects=False,
               data={"address": STRANGER, "fingerprint": stranger.fingerprint})
    assert "saved=1" in r.headers["location"]
    draft_id, fields = _draft(c, to=STRANGER)
    j = _crypto(c, draft_id, fields)
    assert j["action"] == "encrypt" and j["trust"] == {STRANGER: "confirmed"}            # now automatic
    # the keyserver now has another key for the address
    newer = pgpcrypt.generate(STRANGER)
    with c.app.state.factory() as s:
        with tenancy.system():
            row = s.scalar(select(PeerKey).where(PeerKey.address == STRANGER, PeerKey.source == "keyserver"))
            row.key_data, row.fingerprint = newer.public, newer.fingerprint.upper()
        s.commit()
    j = _crypto(c, draft_id, fields)
    assert j["action"] == "plain" and j["trust"] == {STRANGER: "changed"} and "bestätigt" in j["reason"]
    assert "Achtung" in c.get(PAGE + "/peer", params={"address": STRANGER}).text
    r = c.post(PAGE + "/peer", headers=ORIGIN, follow_redirects=False,
               data={"address": STRANGER, "fingerprint": newer.fingerprint})
    assert "saved=1" in r.headers["location"]
    assert _crypto(c, draft_id, fields)["action"] == "encrypt"
    # removing the confirmation: unconfirmed again
    c.post(PAGE + "/peer", headers=ORIGIN, data={"address": STRANGER, "forget": "1"})
    assert _crypto(c, draft_id, fields)["trust"] == {STRANGER: "unconfirmed"}


def test_confirmations_are_per_user(send, monkeypatch):
    from test_encryption_web import _sign_in
    c = send
    stranger = pgpcrypt.generate(STRANGER)
    monkeypatch.setattr(netchecks, "https_get", FakeKeyserver({STRANGER: _armored(stranger)}))
    _enable(c, protect_subject="on", keyserver="on")
    c.get(PAGE + "/peer", params={"address": STRANGER})
    c.post(PAGE + "/peer", headers=ORIGIN, data={"address": STRANGER, "fingerprint": stranger.fingerprint})
    _sign_in(c, 2)
    draft_id, fields = _draft(c, to=STRANGER)
    assert _crypto(c, draft_id, fields)["trust"] == {STRANGER: "unconfirmed"}


def test_sender_key_in_the_crypto_tab_and_contact(send):
    c = send
    stranger = pgpcrypt.generate(STRANGER)
    header = cryptosend.autocrypt_header(STRANGER, stranger.public, True).decode()
    raw = (f"From: {STRANGER}\r\nTo: box1@example.org\r\nSubject: Hallo\r\n{header}\r\n"
           "Message-ID: <peer1@example.net>\r\n\r\nHallo\r\n").encode()
    store = c.app.state.store
    with c.app.state.factory() as s:
        with tenancy.system():
            msg = Message(sha256=store.put(raw), size=len(raw), source="imap", subject="Hallo",
                          from_addr=STRANGER, to_addrs="box1@example.org", analysis_version=0,
                          auth_dkim="pass", auth_dmarc="pass")
            s.add(msg)
            s.flush()
            from mailanalyzer.models import grant
            grant(s, 1, msg.id)
            mid = msg.id
        s.commit()
    pane = c.get(f"/messages/{mid}/pane", params={"tab": "crypto"}).text
    assert "Schlüssel des Absenders für Antworten" in pane and "unbestätigt" in pane
    assert "/settings/encryption/peer?address=fremd%40example.net" in pane
    r = c.post(f"/messages/{mid}/contact", headers=ORIGIN, follow_redirects=False)
    assert r.status_code in (200, 303)
    from mailanalyzer.models import ContactAddress
    with c.app.state.factory() as s:
        with tenancy.as_user(1):
            contact_id = s.scalar(select(ContactAddress.contact_id).where(ContactAddress.address == STRANGER))
    assert "Fingerabdruck prüfen" in c.get(f"/contacts/{contact_id}").text


def test_keyserver_keys_do_not_confirm_signatures(send):
    """Only the domain's own directory (WKD) confirms a signer – a key anybody can upload
    to keys.openpgp.org must not turn a signature into "confirmed"."""
    from mailanalyzer.analysis import sender_keys
    c = send
    stranger = pgpcrypt.generate(STRANGER)
    with c.app.state.factory() as s:
        with tenancy.system():
            s.add(PeerKey(address=STRANGER, source="keyserver", status="ok", key_data=stranger.public,
                          fingerprint=stranger.fingerprint.upper()))
        s.commit()
    with tenancy.as_user(1), c.app.state.factory() as s:
        assert sender_keys(s, STRANGER) == []
    with c.app.state.factory() as s:
        with tenancy.system():
            s.add(PeerKey(address=STRANGER, source="wkd", status="ok", key_data=stranger.public,
                          fingerprint=stranger.fingerprint.upper()))
        s.commit()
    with tenancy.as_user(1), c.app.state.factory() as s:
        assert sender_keys(s, STRANGER) == [stranger.public]
