from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from mailanalyzer import contacts as cs
from mailanalyzer import vcard
from mailanalyzer.config import AppConfig
from mailanalyzer.models import AnalysisResult, Contact, ContactAddress, Message
from mailanalyzer.verdict import level_for_list, verdict

# these functions run inside a web request (for a user) in the app
pytestmark = pytest.mark.usefixtures("as_admin")

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
ORIGIN = {"origin": "http://testserver"}
_n = 0


def mail(s, addr="anna@example.org", dmarc="pass", dkim=("example.org",), spf=None, late=False,
         source="imap", name="Anna Berg", store=None):
    global _n
    _n += 1
    date = NOW - timedelta(days=10 if late else 0)
    sha = f"{_n:064x}"
    if store is not None:
        sha = store.put(f"From: {name} <{addr}>\r\nSubject: Mail {_n}\r\n\r\nHallo {_n}\r\n".encode())
    m = Message(sha256=sha, size=100, source=source, from_addr=addr, from_name=name,
                subject=f"Mail {_n}", date=date, delivered_at=date, analyzed_at=NOW, analysis_version=99,
                auth_dmarc=dmarc)
    s.add(m)
    s.flush()
    s.add(AnalysisResult(message_id=m.id, module="dmarc", status=dmarc, created_at=NOW,
                         result={"dkim_aligned_domains": list(dkim), "spf_domain": spf, "spf_aligned": bool(spf)}))
    s.flush()
    return m


def test_add_from_authenticated_mail_learns_and_compares(factory):
    with factory() as s:
        first = mail(s)
        ca = cs.add_from_message(s, first)
        assert ca.expect_mode == "learned" and ca.expect_dkim == ["example.org"]
        assert ca.contact.name == "Anna Berg" and ca.contact.source == "mail"
        assert first.contact_check == "ok"

        assert cs.check_message(s, mail(s)) == "ok"
        assert cs.check_message(s, mail(s, dkim=("mailer.example",))) == "changed"
        # learned "signed by example.org": an unsigned mail that only passes SPF is different (SR6 B6-03)
        assert cs.check_message(s, mail(s, dkim=(), spf="example.org")) == "changed"
        forged = mail(s, dmarc="fail", dkim=())
        assert cs.check_message(s, forged) == "mismatch"
        assert level_for_list(forged) == "red"
        v = verdict(s, forged, [], pending=False)
        assert v.level == "red" and any("Kontakt" in r.text for r in v.reasons)
        # checked late or uploaded: no evidence either way
        assert cs.check_message(s, mail(s, dmarc="fail", dkim=(), late=True)) is None
        assert cs.check_message(s, mail(s, dmarc="fail", dkim=(), source="upload")) is None
        assert ca.deviation_count == 3 and ca.last_result == "mismatch"


def test_unauthenticated_mail_learns_from_next_confirmed(factory):
    with factory() as s:
        ca = cs.add_from_message(s, mail(s, dmarc="none", dkim=()))
        assert ca.expect_mode == "learn"
        assert cs.check_message(s, mail(s, dmarc="none", dkim=())) is None   # nothing learned yet
        assert cs.check_message(s, mail(s, dmarc="pass", spf="example.org", dkim=())) == "ok"
        assert ca.expect_mode == "learned" and ca.expect_spf == "example.org"
        assert cs.check_message(s, mail(s, dmarc="fail", dkim=())) == "mismatch"
        # no record today, or a DNS error: no verdict, nothing that contradicts the contact (K08)
        assert cs.check_message(s, mail(s, dmarc="none", dkim=())) is None
        assert cs.check_message(s, mail(s, dmarc="temperror", dkim=())) is None


def test_manual_expectation_and_recheck(factory):
    with factory() as s:
        bad = mail(s, addr="verein@example.net", dmarc="fail", dkim=())
        c = Contact(name="Verein", source="manual")
        ca = ContactAddress(address="verein@example.net", expect_mode="learn", deviation_count=0)
        c.addresses.append(ca)
        s.add(c)
        s.flush()
        cs.set_expectation(s, ca, "manual")
        cs.recheck_address(s, ca.address)
        assert bad.contact_check == "mismatch"
        cs.set_expectation(s, ca, "off")
        cs.recheck_address(s, ca.address)
        assert bad.contact_check is None


def test_vcard_roundtrip():
    text = ("BEGIN:VCARD\r\nVERSION:3.0\r\nN:Berg;Anna;;;\r\nitem1.EMAIL;type=INTERNET;type=HOME:anna@example.org\r\n"
            "EMAIL;TYPE=WORK:a.berg@firma.example\r\nNOTE:Tennis\\, Verein\r\nEND:VCARD\r\n"
            "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Ohne Mail\r\nEND:VCARD\r\n")
    cards = vcard.parse(text)
    assert [(c.shown, c.notes, c.emails) for c in cards] == [
        ("Anna Berg", "Tennis, Verein", [("anna@example.org", "privat"), ("a.berg@firma.example", "Arbeit")]),
        ("Ohne Mail", "", [])]          # a card needs no e-mail address any more
    again = vcard.parse(vcard.dump(cards))
    assert [(c.shown, c.notes, c.emails, c.given, c.family) for c in again] == [
        (c.shown, c.notes, c.emails, c.given, c.family) for c in cards]
    with pytest.raises(ValueError):
        vcard.parse("name,email\n")


def do_import(client, text, name="k.vcf", **options) -> str:
    """Upload, look at the preview, confirm; returns the address the import ends at."""
    data = text if isinstance(text, bytes) else text.encode()
    r = client.post("/contacts/import", headers=ORIGIN, follow_redirects=False, files={"file": (name, data, "text/plain")})
    where = r.headers["location"]
    if not where.startswith("/contacts/import/"):
        return where
    assert client.get(where).status_code == 200
    r = client.post(where, headers=ORIGIN, follow_redirects=False, data={"action": "apply", **options})
    return r.headers["location"]


@pytest.fixture
def client(tmp_path, monkeypatch, factory, store):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    with TestClient(webapp.app) as c:
        yield c


def test_address_book_pages_and_filters(client):
    factory = client.app.state.factory
    st = client.app.state.store
    with factory() as s:
        good = mail(s, store=st)
        s.commit()
        gid = good.id
    r = client.post(f"/messages/{gid}/contact", headers=ORIGIN, json={}).json()
    assert r["ok"] and r["mode"] == "learned"
    page = client.get("/contacts").text
    assert "Anna Berg" in page and "anna@example.org" in page and "signiert von example.org" in page
    with factory() as s:
        bad = mail(s, dmarc="fail", dkim=(), store=st)
        cs.check_message(s, bad)
        other = mail(s, addr="fremd@example.com", name="Fremd", store=st)
        s.commit()
        bad_id, other_id = bad.id, other.id
    pane = client.get(f"/messages/{bad_id}/pane").text
    assert "anders bestätigt als sonst" in pane
    assert "Ins Adressbuch" in client.get(f"/messages/{other_id}/pane").text

    def hits(q):
        return [int(x) for x in __import__("re").findall(r'<li class="msg[^"]*"\s+data-id="(\d+)"',
                                                         client.get("/mail", params={"view": "all", "q": q}).text)]
    assert sorted(hits("is:contact")) == sorted([gid, bad_id])
    assert hits("contact:mismatch") == [bad_id]
    assert sorted(hits('contact:"anna berg"')) == sorted([gid, bad_id])
    assert other_id in hits("-is:contact") and gid not in hits("-is:contact")

    # manual contact, edit, export, import, delete
    r = client.post("/contacts", headers=ORIGIN, data={"name": "Verein", "new_address": "kasse@verein.example",
                                                       "new_mode": "manual"}, follow_redirects=False)
    assert r.status_code == 303
    cid = int(r.headers["location"].split("/contacts/")[1].split("?")[0])
    assert "DMARC muss bestehen" in client.get(f"/contacts/{cid}").text
    vcf = client.get("/contacts/export.vcf").text
    assert "FN:Anna Berg" in vcf
    assert "TYPE=INTERNET:kasse@verein.example" in vcf
    imp = do_import(client, vcf.replace("kasse@verein", "neu@verein"))
    assert "imported=0&added=1" in imp          # the same contact (its UID): the new address comes to it
    client.post(f"/contacts/{cid}/delete", headers=ORIGIN)
    assert "kasse@verein.example" not in client.get("/contacts").text
    picker = client.get("/contacts.json", params={"q": "anna"}).json()
    assert picker == [{"name": "Anna Berg", "address": "anna@example.org", "label": None, "photo": ""}]


def test_compose_suggestions_put_contacts_first(factory):
    from mailanalyzer.compose import suggestions
    with factory() as s:
        for _ in range(5):
            mail(s, addr="anna.newsletter@example.org", name="Anna Newsletter")
        mail(s, addr="anna@example.org", name="Anna Berg")
        c = Contact(name="Anna Berg", source="manual")
        c.addresses.append(ContactAddress(address="anna@example.org", label="privat", expect_mode="learn",
                                          deviation_count=0))
        s.add(c)
        s.flush()
        out = suggestions(s, "anna")
        assert out[0]["address"] == "anna@example.org" and out[0]["contact"] and out[0]["label"] == "privat"
        assert out[1]["address"] == "anna.newsletter@example.org" and not out[1].get("contact")


def test_remote_content_for_confirmed_contacts(client):
    factory, st = client.app.state.factory, client.app.state.store
    with factory() as s:
        known = mail(s, addr="bild@example.org", store=st)
        cs.add_from_message(s, known)
        stranger = mail(s, addr="fremd@example.org", store=st)
        s.commit()
        kid, sid = known.id, stranger.id
    assert "/body?remote=1" in client.get(f"/messages/{kid}/pane").text
    assert "/body?remote=1" not in client.get(f"/messages/{sid}/pane").text.replace('data-src="/messages', "")
    from mailanalyzer.settings import save_ui
    with factory() as s:   # setting off: images blocked for contacts too
        save_ui(s, client.app.state.config, {"contact_remote_content": False})
        s.commit()
    assert f'src="/messages/{kid}/body"' in client.get(f"/messages/{kid}/pane").text
    page = client.get("/contacts").text
    assert '<a href="/mail?view=all&q=from%3Abild%40example.org"' in page


def test_addresses_are_checked_quickly():
    import time
    from mailanalyzer.contacts import norm_address
    assert norm_address(" <Anna@Example.org> ") == "anna@example.org"
    for bad in ("", "anna", "@example.org", "anna@", "anna@org", "anna@.org", "anna@org.", "a@b@c.org", "a b@c.org", "a<b@c.org", "a@c .org"):
        assert norm_address(bad) is None, bad
    start = time.monotonic()
    for bad in ("!" * 200_000, "a@" + "." * 200_000 + "@", "a@" + "b." * 100_000 + "@"):
        assert norm_address(bad) is None
    assert time.monotonic() - start < 2
