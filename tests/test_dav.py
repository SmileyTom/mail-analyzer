"""The address book for devices (CardDAV): when it exists, who gets in, and the protocol
as phones and tablets speak it."""

from __future__ import annotations

import base64
import re
from xml.etree import ElementTree as ET

import pytest
from sqlalchemy import select

from mailanalyzer import contactedit as ce
from mailanalyzer import contactphoto, dav, devices, tenancy, vcard
from mailanalyzer.models import ApiToken, Contact, ContactAddress, ContactChange, ContactTrash, DavResource
from test_contact_import import picture
from test_multi_user import NAMES, ORIGIN, _login, two  # noqa: F401

HTTPS = "https://testserver"
NS = {"d": "DAV:", "c": "urn:ietf:params:xml:ns:carddav", "cs": "http://calendarserver.org/ns/"}
PROPFIND_PRINCIPAL = ('<?xml version="1.0" encoding="UTF-8"?><A:propfind xmlns:A="DAV:"><A:prop>'
                      '<A:current-user-principal/><A:principal-URL/><A:resourcetype/></A:prop></A:propfind>')
PROPFIND_HOME = ('<?xml version="1.0"?><A:propfind xmlns:A="DAV:" xmlns:C="urn:ietf:params:xml:ns:carddav"><A:prop>'
                 '<C:addressbook-home-set/><A:displayname/><C:directory-gateway/></A:prop></A:propfind>')
PROPFIND_BOOKS = ('<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:cs="http://calendarserver.org/ns/" '
                  'xmlns:card="urn:ietf:params:xml:ns:carddav"><d:prop><d:resourcetype/><d:displayname/><cs:getctag/>'
                  '<d:sync-token/><d:supported-report-set/><d:current-user-privilege-set/><card:max-resource-size/>'
                  '<d:quota-used-bytes/></d:prop></d:propfind>')
PROPFIND_ETAGS = '<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:getetag/><d:getcontenttype/></d:prop></d:propfind>'
SYNC = ('<?xml version="1.0"?><d:sync-collection xmlns:d="DAV:"><d:sync-token>{token}</d:sync-token>'
        '<d:sync-level>1</d:sync-level><d:prop><d:getetag/></d:prop></d:sync-collection>')
CARD = ("BEGIN:VCARD\r\nVERSION:3.0\r\nPRODID:-//Example//Phone//EN\r\nN:Tal;Bernd;;;\r\nFN:Bernd Tal\r\n"
        "EMAIL;type=INTERNET;type=HOME:Bernd@Tal.example\r\nTEL;type=CELL:+49 171 5550123\r\n"
        "item1.ADR;type=HOME:;;Weg 2;Ulm;;89073;Germany\r\nitem1.X-ABADR:de\r\nBDAY:1970-03-02\r\n"
        "X-SOCIALPROFILE;type=example:https://social.example/bernd\r\nUID:PHONE-UID-1\r\nEND:VCARD\r\n")


def basic(user: str, secret: str) -> dict:
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{secret}".encode()).decode()}


def sign_in(c, uid: int) -> None:
    """The browser session of a user. Each user signs in once per test (a one-time code works
    once); after that the cookies are put back."""
    jars = c.__dict__.setdefault("_jars", {})
    if uid not in jars:
        if not (uid == 1 and not jars and c.cookies):       # the fixture leaves the admin signed in
            _login(c, uid, c.secrets[uid])
        jars[uid] = dict(c.cookies)
    c.cookies.clear()
    for k, v in jars[uid].items():
        c.cookies.set(k, v)


def switch(c, on: bool = True) -> None:
    sign_in(c, 1)
    r = c.post("/settings/devices/switch", headers={**ORIGIN, "accept": "application/json"}, data={"enabled": "on"} if on else {})
    assert r.json() == {"ok": True, "enabled": on}


def provide_new(c, on: bool = True, uids=(1, 2)) -> None:
    """New contacts go to the devices right away (the app's own default is: they do not)."""
    for uid in uids:
        with tenancy.as_user(uid), c.app.state.factory() as s:
            devices.set_new_contacts_on(s, on)
            s.commit()


def device(c, uid: int, name: str = "Telefon") -> str:
    """A device password for a user, made on the settings page."""
    sign_in(c, uid)
    page = c.post("/settings/devices", headers=ORIGIN, data={"name": name}).text
    secret = re.search(r'<code class="token">([a-z0-9-]+)</code>', page).group(1)
    assert re.fullmatch(r"([a-z2-9]{5}-){3}[a-z2-9]{5}", secret)
    c.cookies.clear()
    return secret


def dav_request(c, method: str, path: str, auth: dict | None = None, body: str = "", **headers):
    return c.request(method, HTTPS + path, headers={**(auth or {}), **headers}, content=body.encode("utf-8"),
                     follow_redirects=False)


def multistatus(r) -> dict[str, ET.Element]:
    assert r.status_code == 207, (r.status_code, r.text[:300])
    return {el.findtext("d:href", namespaces=NS): el for el in ET.fromstring(r.content).findall("d:response", NS)}


def empty_book(c, uid: int) -> None:
    """The fixture gives every user a contact; these tests start from an empty address book."""
    with tenancy.as_user(uid), c.app.state.factory() as s:
        for row in s.scalars(select(Contact)).all():
            s.delete(row)
        s.commit()


def contact(c, uid: int, name: str, *addresses) -> int:
    with tenancy.as_user(uid), c.app.state.factory() as s:
        row = Contact(name=name, source="manual")
        s.add(row)
        for a in addresses:
            row.addresses.append(ContactAddress(address=a, expect_mode="manual", expect_dmarc="pass", deviation_count=0))
        s.commit()
        return row.id


# ----------------------------------------------------------- is it there at all
def test_the_addresses_do_not_exist_until_everything_fits(two):  # noqa: F811
    def looks_absent(path="/dav/", **kw):
        r = dav_request(two, "PROPFIND", path, **kw)
        plain = two.request("PROPFIND", HTTPS + "/gibt-es-nicht", follow_redirects=False)
        assert (r.status_code, r.headers.get("www-authenticate"), r.headers.get("dav")) == (
            plain.status_code, plain.headers.get("www-authenticate"), None), (path, r.status_code)
    sign_in(two, 1)
    two.cookies.clear()
    looks_absent()                                   # switched off (as delivered)
    looks_absent("/.well-known/carddav")
    switch(two)
    two.cookies.clear()
    looks_absent()                                   # on, but nobody has a device password
    secret = device(two, 2)
    r = dav_request(two, "PROPFIND", "/dav/")
    assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Basic ")
    assert dav_request(two, "GET", "/.well-known/carddav").headers["location"] == "/dav/"
    # the same answer whoever is named: which users exist, or have a device, is not to be learned here
    answers = {(r.status_code, r.headers.get("www-authenticate"), r.text) for r in (
        dav_request(two, "PROPFIND", f"/dav/principals/{name}/") for name in (NAMES[1], NAMES[2], "gibt-es-nicht"))}
    assert len(answers) == 1 and next(iter(answers))[0] == 401
    # without HTTPS: not there, whatever the request brings
    r = two.request("PROPFIND", "http://testserver/dav/", headers=basic(NAMES[2], secret), follow_redirects=False)
    assert "www-authenticate" not in r.headers and r.status_code != 207
    # no mailbox left (upload mode), or switched off again: gone
    full = two.app.state.config
    two.app.state.live.file_cfg = full.model_copy(update={"all_accounts": []})
    two.app.state.config = two.app.state.live.file_cfg.model_copy(update={"devices": full.devices})
    assert devices.why_not(two.app.state.config, "session") == "mailbox"
    assert devices.why_not(full, "basic") == "login" and devices.why_not(full, "session") is None


def test_only_the_device_password_gets_in_and_only_into_the_own_book(two):  # noqa: F811
    switch(two)
    secret = device(two, 2, "Annas Telefon")
    other = device(two, 1, "Admin-Telefon")
    ok = basic(NAMES[2], secret)
    assert dav_request(two, "PROPFIND", "/dav/", ok, PROPFIND_PRINCIPAL, depth="0").status_code == 207
    assert dav_request(two, "PROPFIND", "/dav/", basic(NAMES[2].upper(), secret.upper())).status_code == 207   # as typed on a phone
    from test_multi_user import PASSWORD
    for wrong in (basic(NAMES[2], PASSWORD[2]),           # the password of the account is never accepted here
                  basic(NAMES[1], secret),                # somebody else's device password
                  basic(NAMES[2], other), basic("nobody", secret), {"Authorization": "Bearer " + secret},
                  {"Authorization": "Basic !!!"}, {}):
        assert dav_request(two, "PROPFIND", "/dav/", wrong).status_code == 401, wrong
    # the own book only; another user's is not there
    assert dav_request(two, "PROPFIND", f"/dav/addressbooks/{NAMES[1]}/kontakte/", ok).status_code == 404
    assert dav_request(two, "GET", f"/dav/addressbooks/{NAMES[1]}/kontakte/x.vcf", ok).status_code == 404
    # a device password opens nothing else: not the pages, not the interface for AI programs
    assert two.get(HTTPS + "/contacts", headers=ok, follow_redirects=False).status_code in (302, 303, 401)
    r = two.post(HTTPS + "/mcp", headers={"Authorization": "Bearer " + secret}, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert r.status_code == 401
    # a page in a browser cannot use it from elsewhere
    assert dav_request(two, "PROPFIND", "/dav/", ok, origin="https://evil.example").status_code == 403
    # removed on the settings page: out at once
    sign_in(two, 2)
    with tenancy.as_user(2), two.app.state.factory() as s:
        tid = s.scalar(select(ApiToken.id).where(ApiToken.scope == "carddav"))
    assert "Annas Telefon" in two.get("/settings/devices").text and "Admin-Telefon" not in two.get("/settings/devices").text
    two.post(f"/settings/devices/{tid}/remove", headers=ORIGIN)
    two.cookies.clear()
    assert dav_request(two, "PROPFIND", "/dav/", ok).status_code != 207
    # device passwords are not among the access keys for AI programs
    sign_in(two, 1)
    assert "Admin-Telefon" not in two.get("/settings/ai").text


def test_wrong_passwords_wait_and_nothing_is_ever_locked(two, monkeypatch):  # noqa: F811
    from mailanalyzer.web import davweb
    waits = []

    async def pause(seconds):
        waits.append(seconds)
    monkeypatch.setattr(davweb.asyncio, "sleep", pause)
    switch(two)
    secret = device(two, 2)
    assert dav_request(two, "PROPFIND", "/dav/").status_code == 401 and waits == []      # a first question costs nothing
    for i in range(30):
        r = dav_request(two, "PROPFIND", "/dav/", basic(NAMES[2], f"falsch-{i}"))
        assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Basic")    # a phone asks for the new password
    assert waits == [davweb.FAIL_DELAY] * 30                    # every wrong try waits, outside the thread pool
    assert dav_request(two, "PROPFIND", "/dav/", basic(NAMES[2], secret)).status_code == 207   # the right one always works
    # a device that stores very much in a short time has to wait; reading goes on
    auth, book = basic(NAMES[2], secret), f"/dav/addressbooks/{NAMES[2]}/kontakte/"
    monkeypatch.setattr(davweb, "WRITES", 3)
    davweb._writes.clear()                                      # other tests stored with a device of the same number
    codes = [dav_request(two, "PUT", f"{book}n{i}.vcf", auth, CARD.replace("PHONE-UID-1", f"U{i}").replace("Bernd@Tal", f"b{i}@tal")).status_code
             for i in range(5)]
    assert codes == [201, 201, 201, 429, 429] and dav_request(two, "PROPFIND", book, auth, depth="0").status_code == 207


def test_the_door_is_the_security_layer_and_nothing_else(two, monkeypatch):  # noqa: F811
    """Signed in with a browser session one reaches every route of the app – but not these:
    switched off, without HTTPS or without any device they are not there for anybody."""
    def absent(r):
        return (r.status_code, r.headers.get("www-authenticate"), r.headers.get("dav")) == (404, None, None) \
            and r.json() == {"detail": "Not Found"}
    sign_in(two, 1)
    plain = two.request("PROPFIND", HTTPS + "/gibt-es-nicht", headers=ORIGIN)
    assert absent(plain)
    for method in ("GET", "PROPFIND", "OPTIONS", "PUT", "REPORT"):          # off, as delivered
        for path in ("/dav/", "/dav", "/.well-known/carddav", f"/dav/addressbooks/{NAMES[1]}/kontakte/x.vcf"):
            assert absent(two.request(method, HTTPS + path, headers=ORIGIN, follow_redirects=False)), (method, path)
    switch(two)
    sign_in(two, 1)
    assert absent(two.request("PROPFIND", HTTPS + "/dav/", headers=ORIGIN))      # on, but nobody has a device
    secret = device(two, 2)
    sign_in(two, 1)
    # with a device password and a session, but without HTTPS: still not there
    r = two.request("PROPFIND", "http://testserver/dav/", headers={**ORIGIN, **basic(NAMES[2], secret)})
    assert absent(r)
    switch(two, False)
    sign_in(two, 1)
    assert absent(two.request("PROPFIND", HTTPS + "/dav/", headers={**ORIGIN, **basic(NAMES[2], secret)}))
    # only an admin switches it, and only from the admin networks where those are set
    sign_in(two, 2)
    r = two.post("/settings/devices/switch", headers={**ORIGIN, "accept": "application/json"}, data={"enabled": "on"})
    assert r.status_code == 403 and not two.app.state.config.devices.enabled
    sign_in(two, 1)
    monkeypatch.setenv("MA_ADMIN_NETWORKS", "10.9.9.0/24")
    r = two.post("/settings/devices/switch", headers={**ORIGIN, "accept": "application/json"}, data={"enabled": "on"})
    assert r.status_code == 403 and not two.app.state.config.devices.enabled


# -------------------------------------------------------------- the protocol
def setup_book(two):  # noqa: F811
    switch(two)
    secret = device(two, 2)
    empty_book(two, 2)
    return basic(NAMES[2], secret), f"/dav/addressbooks/{NAMES[2]}/kontakte/"


def test_a_phone_finds_its_address_book(two):  # noqa: F811
    auth, book = setup_book(two)
    r = dav_request(two, "OPTIONS", "/dav/", auth)
    assert "addressbook" in r.headers["dav"] and "PROPFIND" in r.headers["allow"]
    found = multistatus(dav_request(two, "PROPFIND", "/dav/", auth, PROPFIND_PRINCIPAL, depth="0"))
    principal = found["/dav/"].findtext(".//d:current-user-principal/d:href", namespaces=NS)
    assert principal == f"/dav/principals/{NAMES[2]}/"
    found = multistatus(dav_request(two, "PROPFIND", principal, auth, PROPFIND_HOME, depth="0"))
    home = found[principal].findtext(".//c:addressbook-home-set/d:href", namespaces=NS)
    assert home == f"/dav/addressbooks/{NAMES[2]}/"
    # what the app does not know is answered with 404 for that property, not for the request
    assert "404" in found[principal].findall("d:propstat", NS)[1].findtext("d:status", namespaces=NS)
    found = multistatus(dav_request(two, "PROPFIND", home, auth, PROPFIND_BOOKS, depth="1"))
    assert list(found) == [home, book]
    props = found[book].find("d:propstat/d:prop", NS)
    assert props.find("d:resourcetype/c:addressbook", NS) is not None and props.findtext("d:displayname", namespaces=NS) == "Kontakte"
    assert props.findtext("cs:getctag", namespaces=NS) == props.findtext("d:sync-token", namespaces=NS)
    reports = {el[0].tag for el in props.findall("d:supported-report-set/d:supported-report/d:report", NS)}
    assert reports == {"{urn:ietf:params:xml:ns:carddav}addressbook-multiget", "{urn:ietf:params:xml:ns:carddav}addressbook-query",
                       "{DAV:}sync-collection"}
    assert props.find("d:current-user-privilege-set/d:privilege/d:write", NS) is not None


def test_cards_go_to_the_device_and_come_back_changed(two):  # noqa: F811
    provide_new(two)
    auth, book = setup_book(two)
    cid = contact(two, 2, "Anna Berg", "anna@example.org")
    contact(two, 1, "Nur beim Admin", "admin-kontakt@example.org")
    with tenancy.as_user(2), two.app.state.factory() as s:
        c = s.get(Contact, cid)
        ce.apply(s, c, {"op": "add_phone", "value": {"number": "+49 89 1234567", "label": "mobil"}})
        c.addresses.append(ContactAddress(address="neu@example.org", expect_mode="learn", deviation_count=0, auto_added=True))
        contactphoto.put(s, c, picture())
        s.commit()
        name = c.dav_name
    found = multistatus(dav_request(two, "PROPFIND", book, auth, PROPFIND_ETAGS, depth="1"))
    assert list(found) == [book, book + name]
    tag = found[book + name].findtext(".//d:getetag", namespaces=NS)
    r = dav_request(two, "GET", book + name, auth)
    assert r.status_code == 200 and r.headers["etag"] == tag and r.headers["content-type"].startswith("text/vcard")
    (card,) = vcard.parse(r.text)
    assert card.shown == "Anna Berg" and card.phones == [("+49 89 1234567", "mobil")] and card.photo
    assert card.emails == [("anna@example.org", None)]              # the address nobody looked at yet stays in the app
    assert "admin-kontakt" not in dav_request(two, "REPORT", book, auth, SYNC.format(token="")).text
    # several at once, as devices fetch them
    body = ('<?xml version="1.0"?><c:addressbook-multiget xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav"><d:prop>'
            f'<d:getetag/><c:address-data/></d:prop><d:href>{book}{name}</d:href><d:href>{book}gibt-es-nicht.vcf</d:href>'
            f'<d:href>/dav/addressbooks/{NAMES[1]}/kontakte/x.vcf</d:href></c:addressbook-multiget>')
    found = multistatus(dav_request(two, "REPORT", book, auth, body, depth="1"))
    assert "BEGIN:VCARD" in found[book + name].findtext(".//c:address-data", namespaces=NS)
    assert "404" in found[book + "gibt-es-nicht.vcf"].findtext("d:status", namespaces=NS)

    # the device changes the card: what it was given is replaced, what only the app knows stays
    changed = r.text.replace("FN:Anna Berg", "FN:Anna Tal").replace("TEL;TYPE=CELL:+49 89 1234567", "TEL;TYPE=WORK:089 999888")
    changed = re.sub(r"PHOTO[^\r]*\r\n( [^\r]*\r\n)*", "", changed)
    assert dav_request(two, "PUT", book + name, auth, changed, **{"if-match": '"veraltet"'}).status_code == 412
    r = dav_request(two, "PUT", book + name, auth, changed, **{"if-match": tag, "content-type": "text/vcard; charset=utf-8"})
    assert r.status_code == 204 and "etag" not in r.headers           # the app keeps its own form: read it again
    with tenancy.as_user(2), two.app.state.factory() as s:
        c = s.get(Contact, cid)
        assert c.name == "Anna Tal" and [(p.number, p.label) for p in c.phones] == [("089 999888", "Arbeit")]
        assert c.photo_sha is None                                   # the device took the photo away
        assert sorted(a.address for a in c.addresses) == ["anna@example.org", "neu@example.org"]   # never seen, so not removed
        assert c.addresses[0].expect_mode == "manual" and c.addresses[0].expect_dmarc == "pass"
    assert dav_request(two, "GET", book + name, auth).headers["etag"] != tag


def test_a_new_card_from_the_device_and_what_a_delete_does(two):  # noqa: F811
    auth, book = setup_book(two)
    token = multistatus(dav_request(two, "PROPFIND", book, auth, PROPFIND_BOOKS, depth="0"))[book].findtext(".//d:sync-token", namespaces=NS)
    r = dav_request(two, "PUT", book + "A1B2-C3.vcf", auth, CARD, **{"if-none-match": "*"})
    assert r.status_code == 201
    assert dav_request(two, "PUT", book + "A1B2-C3.vcf", auth, CARD, **{"if-none-match": "*"}).status_code == 412
    with tenancy.as_user(2), two.app.state.factory() as s:
        c = s.scalar(select(Contact))
        assert (c.name, c.given_name, c.family_name, c.birthday, c.uid, c.dav_name, c.source) == (
            "Bernd Tal", "Bernd", "Tal", "1970-03-02", "PHONE-UID-1", "A1B2-C3.vcf", "device")
        assert [(a.address, a.label, a.expect_mode) for a in c.addresses] == [("bernd@tal.example", "privat", "learn")]
        assert [(p.street, p.city, p.label) for p in c.postals] == [("Weg 2", "Ulm", "privat")]
        s.refresh(c, ["extra"])
        assert c.extra == ["X-SOCIALPROFILE;type=example:https://social.example/bernd"]
    # what the device does not know of the app's card comes back to it unharmed
    text = dav_request(two, "GET", book + "A1B2-C3.vcf", auth).text
    assert "X-SOCIALPROFILE;type=example:https://social.example/bernd" in text and "UID:PHONE-UID-1" in text
    # "what is new since …?"
    r = dav_request(two, "REPORT", book, auth, SYNC.format(token=token))
    found = multistatus(r)
    assert list(found) == [book + "A1B2-C3.vcf"] and found[book + "A1B2-C3.vcf"].findtext(".//d:getetag", namespaces=NS)
    now = ET.fromstring(r.content).findtext("d:sync-token", namespaces=NS)
    assert now != token and multistatus(dav_request(two, "REPORT", book, auth, SYNC.format(token=now))) == {}
    # a change in the app shows up for the device
    with tenancy.as_user(2), two.app.state.factory() as s:
        ce.apply(s, s.scalar(select(Contact)), {"op": "add_phone", "value": "030 1112223"})
        s.commit()
    assert list(multistatus(dav_request(two, "REPORT", book, auth, SYNC.format(token=now)))) == [book + "A1B2-C3.vcf"]
    # a token the app cannot answer from: the device is told to read everything anew
    r = dav_request(two, "REPORT", book, auth, SYNC.format(token="https://example.org/fremd"))
    assert r.status_code == 403 and "valid-sync-token" in r.text
    # deleted on the device: in the trash of the app, and gone for the other devices
    assert dav_request(two, "DELETE", book + "A1B2-C3.vcf", auth, **{"if-match": '"falsch"'}).status_code == 412
    assert dav_request(two, "DELETE", book + "A1B2-C3.vcf", auth).status_code == 204
    assert dav_request(two, "GET", book + "A1B2-C3.vcf", auth).status_code == 404
    found = multistatus(dav_request(two, "REPORT", book, auth, SYNC.format(token=now)))
    assert "404" in found[book + "A1B2-C3.vcf"].findtext("d:status", namespaces=NS)
    with tenancy.as_user(2), two.app.state.factory() as s:
        row = s.scalar(select(ContactTrash))
        assert (row.name, row.source) == ("Bernd Tal", "device") and s.scalar(select(Contact)) is None
        from mailanalyzer import contacttrash
        back, _ = contacttrash.restore(s, row)
        s.commit()
        assert back.dav_name == "A1B2-C3.vcf"                    # back under the name the devices know
    assert dav_request(two, "GET", book + "A1B2-C3.vcf", auth).status_code == 200


def test_what_a_device_may_not_do(two):  # noqa: F811
    auth, book = setup_book(two)
    cid = contact(two, 2, "Anna Berg", "anna@example.org")
    contact(two, 2, "Bernd", "bernd@example.org")
    with tenancy.as_user(2), two.app.state.factory() as s:
        name = s.get(Contact, cid).dav_name
    for method, path in (("DELETE", book), ("MKCOL", book + "neu/"), ("PUT", book), ("MOVE", book + name),
                         ("PUT", book + "ohne-endung"), ("PUT", book + "a/b.vcf"), ("PUT", book + "%2e%2e%2fx.vcf")):
        assert dav_request(two, method, path, auth, CARD).status_code in (403, 404, 405), (method, path)
    # a path that climbs out of the book is some other address of the app, never a card
    assert dav_request(two, "PUT", book + "../../x.vcf", auth, CARD).status_code >= 400
    for bad in ("kein vcard", CARD + CARD, "BEGIN:VCARD\r\nEND:VCARD\r\n"):
        assert dav_request(two, "PUT", book + "x.vcf", auth, bad).status_code == 400
    assert dav_request(two, "PUT", book + "x.vcf", auth, "BEGIN:VCARD\r\nFN:X\r\nNOTE:" + "a" * dav.MAX_CARD + "\r\nEND:VCARD\r\n").status_code == 413
    assert dav_request(two, "PUT", book + "x.vcf", auth, CARD, **{"content-type": "application/json"}).status_code == 415
    # XML that brings something along from elsewhere is not read
    evil = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a SYSTEM "file:///etc/passwd">]><d:propfind xmlns:d="DAV:"><d:prop><d:displayname>&a;</d:displayname></d:prop></d:propfind>'
    assert dav_request(two, "PROPFIND", book, auth, evil).status_code == 400
    assert dav_request(two, "REPORT", book, auth, "<kaputt").status_code == 400
    # an address that belongs to another contact stays there
    card = CARD.replace("Bernd@Tal.example", "anna@example.org")
    assert dav_request(two, "PUT", book + "y.vcf", auth, card).status_code == 201
    with tenancy.as_user(2), two.app.state.factory() as s:
        new = s.scalar(select(Contact).where(Contact.dav_name == "y.vcf"))
        assert new.addresses == [] and [a.address for a in s.get(Contact, cid).addresses] == ["anna@example.org"]
    # name and colour of the address book are the app's
    patch = '<?xml version="1.0"?><d:propertyupdate xmlns:d="DAV:"><d:set><d:prop><d:displayname>Meins</d:displayname></d:prop></d:set></d:propertyupdate>'
    assert "403" in dav_request(two, "PROPPATCH", book, auth, patch).text


def test_groups_of_a_device_are_kept_as_they_came(two):  # noqa: F811
    auth, book = setup_book(two)
    group = "BEGIN:VCARD\r\nVERSION:3.0\r\nN:Familie\r\nFN:Familie\r\nX-ADDRESSBOOKSERVER-KIND:group\r\nX-ADDRESSBOOKSERVER-MEMBER:urn:uuid:PHONE-UID-1\r\nUID:G1\r\nEND:VCARD\r\n"
    r = dav_request(two, "PUT", book + "G1.vcf", auth, group)
    assert r.status_code == 201 and r.headers["etag"]
    got = dav_request(two, "GET", book + "G1.vcf", auth)
    assert got.text == group and got.headers["etag"] == r.headers["etag"]
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert s.scalar(select(Contact)) is None and s.scalar(select(DavResource.name)) == "G1.vcf"
    assert book + "G1.vcf" in multistatus(dav_request(two, "PROPFIND", book, auth, PROPFIND_ETAGS, depth="1"))
    assert dav_request(two, "PUT", book + "G1.vcf", auth, CARD).status_code == 409        # a group does not turn into a contact
    assert dav_request(two, "DELETE", book + "G1.vcf", auth).status_code == 204
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert s.scalar(select(DavResource)) is None and s.scalar(select(ContactTrash)) is None


def test_a_stolen_device_password_cannot_do_more_than_edit_the_book(two, monkeypatch):  # noqa: F811
    provide_new(two)
    from mailanalyzer import contacts as cs, contacttrash
    from mailanalyzer.web import davweb
    auth, book = setup_book(two)
    cid = contact(two, 2, "Bank", "service@bank.example")
    with tenancy.as_user(2), two.app.state.factory() as s:
        c = s.get(Contact, cid)
        a = c.addresses[0]
        a.expect_mode, a.expect_dkim, a.deviation_count = "learned", ["bank.example"], 2
        cs.set_tags(s, a, ["Bank"])
        s.commit()
        name = c.dav_name
    text = dav_request(two, "GET", book + name, auth).text
    # taking an address away and entering it again does not reset what the app learned about it
    assert dav_request(two, "PUT", book + name, auth, text.replace("EMAIL;TYPE=INTERNET:service@bank.example\r\n", "")).status_code == 204
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert s.get(Contact, cid).addresses == []
    assert dav_request(two, "PUT", book + name, auth, text).status_code == 204
    with tenancy.as_user(2), two.app.state.factory() as s:
        (a,) = s.get(Contact, cid).addresses
        assert (a.expect_mode, a.expect_dmarc, a.expect_dkim, a.deviation_count) == ("learned", "pass", ["bank.example"], 2)
        assert [t.tag.name for t in a.tags] == ["Bank"]
    # one card asked for many times is answered once
    many = "".join(f"<d:href>{book}{name}</d:href>" for _ in range(40))
    body = ('<?xml version="1.0"?><c:addressbook-multiget xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:carddav"><d:prop>'
            f'<d:getetag/><c:address-data/></d:prop>{many}</c:addressbook-multiget>')
    assert len(multistatus(dav_request(two, "REPORT", book, auth, body))) == 1
    # no long lists of made-up properties, no documents in another encoding, no big groups
    flood = '<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop>' + "".join(f"<d:x{i}/>" for i in range(60)) + "</d:prop></d:propfind>"
    assert dav_request(two, "PROPFIND", book, auth, flood, depth="1").status_code == 400
    doc = '<?xml version="1.0" encoding="utf-16"?><!DOCTYPE x [<!ENTITY a "aaaa">]><d:propfind xmlns:d="DAV:"><d:prop><d:displayname/></d:prop></d:propfind>'
    r = two.request("PROPFIND", HTTPS + book, headers=auth, content=doc.encode("utf-16"))
    assert r.status_code == 400
    group = "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:G\r\nX-ADDRESSBOOKSERVER-KIND:group\r\nNOTE:" + "x" * dav.MAX_GROUP + "\r\nEND:VCARD\r\n"
    assert dav_request(two, "PUT", book + "g.vcf", auth, group).status_code == 413
    assert dav_request(two, "PUT", book + "nul.vcf", auth, CARD.replace("Bernd Tal", "Bernd\x00Tal")).status_code == 400
    # an answer never grows past its limit
    monkeypatch.setattr(davweb, "MAX_ANSWER", 10)
    assert dav_request(two, "REPORT", book, auth, body).status_code == 507
    monkeypatch.setattr(davweb, "MAX_ANSWER", 30_000_000)
    # deleting junk never pushes anything out of the trash: when it is full, the device is refused
    monkeypatch.setattr(contacttrash, "MAX_ROWS", 1)
    assert dav_request(two, "PUT", book + "junk1.vcf", auth, CARD).status_code == 201
    assert dav_request(two, "DELETE", book + name, auth).status_code == 204
    assert dav_request(two, "DELETE", book + "junk1.vcf", auth).status_code == 507
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert [t.name for t in s.scalars(select(ContactTrash))] == ["Bank"]
    # and the address book has an end
    monkeypatch.setattr(dav, "MAX_CONTACTS", 1)
    assert dav_request(two, "PUT", book + "voll.vcf", auth, CARD.replace("PHONE-UID-1", "U9")).status_code == 507


def test_card_names_never_collide(two):  # noqa: F811
    provide_new(two)
    from mailanalyzer import contactimport as ci, contacttrash
    auth, book = setup_book(two)
    # a device chose the name a later import would derive from its UID
    assert dav_request(two, "PUT", book + "abc.vcf", auth, CARD.replace("PHONE-UID-1", "zzz")).status_code == 201
    with tenancy.as_user(2), two.app.state.factory() as s:
        ci.apply(s, vcard.parse("BEGIN:VCARD\r\nUID:abc\r\nFN:Aus der Datei\r\nTEL:030 1112223\r\nEND:VCARD\r\n"))
        new = s.scalar(select(Contact).where(Contact.name == "Aus der Datei"))
        assert new.uid == "abc" and new.dav_name != "abc.vcf" and new.dav_name.endswith(".vcf")
        # a contact comes back from the trash although a device stored a group under its name meanwhile
        old = s.scalar(select(Contact).where(Contact.dav_name == "abc.vcf"))
        row = contacttrash.put(s, old)
        s.commit()
    group = "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:G\r\nX-ADDRESSBOOKSERVER-KIND:group\r\nUID:G9\r\nEND:VCARD\r\n"
    assert dav_request(two, "PUT", book + "abc.vcf", auth, group).status_code == 201
    with tenancy.as_user(2), two.app.state.factory() as s:
        back, _ = contacttrash.restore(s, s.get(ContactTrash, row.id))
        s.commit()
        assert back.dav_name != "abc.vcf"
        names = [n for n, _ in dav.members(s)]
        assert len(names) == len(set(names)) == 3


def test_categories_of_a_device_come_back_to_it(two):  # noqa: F811
    auth, book = setup_book(two)
    card = CARD.replace("UID:PHONE-UID-1", "CATEGORIES:Familie,Verein\\, e.V.\r\nUID:PHONE-UID-1")
    assert dav_request(two, "PUT", book + "k.vcf", auth, card).status_code == 201
    (back,) = vcard.parse(dav_request(two, "GET", book + "k.vcf", auth).text)
    assert back.categories == ["Familie", "Verein, e.V."] and back.extra == ["X-SOCIALPROFILE;type=example:https://social.example/bernd"]
    with tenancy.as_user(2), two.app.state.factory() as s:
        assert s.scalar(select(Contact)).tags == []              # categories are no tags: those concern mail


def test_migration_gives_every_card_a_name():
    from alembic import command
    from sqlalchemy import text
    from mailanalyzer.db import alembic_config, make_engine
    from test_migration_0017 import _upgrade
    import tempfile
    engine = make_engine(f"sqlite:///{tempfile.mkdtemp()}/m.db")
    _upgrade(engine, "0043")
    with engine.begin() as c:
        for i, uid in enumerate(("gut-1", "mit leerzeichen", "GUT-1", "gut-1"), 1):
            c.execute(text("INSERT INTO contact (id, name, source, owner_id, uid, created_at, updated_at) VALUES "
                           "(:i, :n, 'manual', :o, :u, '2026-12-01 08:00:00+00', '2026-12-01 08:00:00+00')"),
                      {"i": i, "n": f"K{i}", "o": 1 if i < 4 else 2, "u": uid})
    _upgrade(engine, "0044")
    with engine.connect() as c:
        rows = c.execute(text("SELECT id, owner_id, dav_name, rev FROM contact ORDER BY id")).all()
    assert rows[0][2] == "gut-1.vcf" and rows[3][2] == "gut-1.vcf"          # another user: the same name is fine
    assert rows[1][2] != "mit leerzeichen.vcf" and rows[1][2].endswith(".vcf")
    assert rows[2][2] != "GUT-1.vcf"                                       # differs only in case: a name of its own
    assert all(r[3] == 1 for r in rows) and len({(r[1], r[2].lower()) for r in rows}) == 4
    with engine.begin() as c:
        command.downgrade(alembic_config(c), "0043")


# ------------------------------------------------------------- the change log
def test_only_changes_a_device_can_see_count(two):  # noqa: F811
    cid = contact(two, 2, "Anna Berg", "anna@example.org")
    with tenancy.as_user(2), two.app.state.factory() as s:
        def state():
            s.expire_all()
            return s.get(Contact, cid).rev, len(s.scalars(select(ContactChange)).all())
        rev, log = state()
        c = s.get(Contact, cid)
        a = c.addresses[0]
        a.last_seen_at, a.deviation_count, a.last_result, a.expect_mode = c.created_at, 3, "ok", "learned"
        c.updated_at = c.created_at
        s.commit()
        assert state() == (rev, log)                     # what the app learns about an address is nothing a device sees
        from mailanalyzer import contacts as cs
        cs.set_tags(s, c, ["Familie"])
        s.commit()
        assert state() == (rev, log)
        steps = [lambda: ce.apply(s, c, {"op": "notes", "value": "neu"}),
                 lambda: ce.apply(s, c, {"op": "add_phone", "value": "030 1112223"}),
                 lambda: ce.apply(s, c, {"op": "phone_label", "id": c.phones[0].id, "value": "mobil"}),
                 lambda: ce.apply(s, c, {"op": "label", "id": a.id, "value": "privat"}),
                 lambda: contactphoto.put(s, c, picture()),
                 lambda: ce.apply(s, c, {"op": "drop_phone", "id": c.phones[0].id})]
        for n, step in enumerate(steps, 1):
            step()
            s.commit()
            assert state() == (rev + n, log + n), n
        other = Contact(name="Zweiter", source="manual")
        s.add(other)
        s.flush()
        other.addresses.append(a)                        # an address moves: both cards changed
        s.commit()
        s.expire_all()
        assert s.get(Contact, cid).rev == rev + len(steps) + 1 and other.rev == 2
        name = other.dav_name
        s.delete(other)
        s.commit()
        last = s.scalars(select(ContactChange).order_by(ContactChange.id.desc())).first()
        assert (last.dav_name, last.deleted, last.owner_id) == (name, True, 2)
