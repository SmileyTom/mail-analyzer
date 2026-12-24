"""Tags of contacts, domains and addresses; addresses that join by themselves."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from mailanalyzer import contacts as cs
from mailanalyzer import tags, tenancy, transfer
from mailanalyzer.compose import clear_domain_cache
from mailanalyzer.models import (Account, Contact, ContactAddress, ContactDomain, ContactTag, Folder, Location, Message,
                                 MessageTag, Tag, grant, utcnow)
from test_contacts import ORIGIN, client, mail as _mail  # noqa: F401

pytestmark = pytest.mark.usefixtures("as_admin")


@pytest.fixture(autouse=True)
def _domains():
    clear_domain_cache()
    yield
    clear_domain_cache()


def box(s, name="INBOX", use="INBOX", owner=1):
    acc = f"box{owner}"
    if s.get(Account, acc) is None:
        s.add(Account(id=acc, name=acc, host="h", username=f"me{owner}@example.com", owner_id=owner))
        s.flush()
    f = s.scalar(select(Folder).where(Folder.account_id == acc, Folder.name == name))
    if f is None:
        f = Folder(account_id=acc, name=name, special_use=use)
        s.add(f)
        s.flush()
    return f


def mail(s, addr="anna@example.org", folder=None, **kw):
    """A mail that comes in now, in the inbox."""
    m = _mail(s, addr=addr, **kw)
    m.first_seen_at = utcnow()
    f = folder or box(s)
    s.add(Location(message_id=m.id, folder_id=f.id, uidvalidity=1, uid=m.id, flags=""))
    s.flush()
    return m


def names(s, m):
    return sorted(s.scalars(select(Tag.name).join(MessageTag, MessageTag.tag_id == Tag.id)
                            .where(MessageTag.message_id == m.id)))


def bank(s, auto=False):
    """The example of the plan: contact, domain and addresses with tags."""
    c = Contact(name="Bank", source="manual")
    s.add(c)
    s.flush()
    d = cs.add_domain(s, c, "bank.example")
    d.auto_add = auto
    news = ContactAddress(address="news@bank.example", expect_mode="learn", deviation_count=0)
    c.addresses.append(news)
    s.flush()
    cs.set_tags(s, c, ["Banking"])
    cs.set_tags(s, d, ["Domain"])
    cs.set_tags(s, news, ["News"])
    return c, d, news


def check(s, m):
    cs.check_message(s, m)
    s.flush()
    return names(s, m)


BANK = {"dkim": ("bank.example",)}


def test_tags_of_all_levels_together(factory):
    with factory() as s:
        c, d, news = bank(s)
        assert check(s, mail(s, "news@bank.example", **BANK)) == ["Banking", "Domain", "News"]
        assert check(s, mail(s, "andrea@bank.example", **BANK)) == ["Banking", "Domain"]
        assert check(s, mail(s, "a@mail.bank.example", **BANK)) == ["Banking", "Domain"]
        d.include_sub = False
        s.flush()
        assert check(s, mail(s, "b@mail.bank.example", **BANK)) == []
        news.inherit_tags = False
        s.flush()
        assert check(s, mail(s, "news@bank.example", **BANK)) == ["News"]
        # an own contact goes first, although the domain is another contact's
        other = Contact(name="Andrea", source="manual")
        s.add(other)
        other.addresses.append(ContactAddress(address="andrea@bank.example", expect_mode="learn", deviation_count=0))
        s.flush()
        cs.set_tags(s, other, ["Privat"])
        assert check(s, mail(s, "andrea@bank.example", **BANK)) == ["Privat"]


def test_the_more_exact_domain_wins(factory):
    with factory() as s:
        bank(s)
        c = Contact(name="Depot", source="manual")
        s.add(c)
        s.flush()
        cs.add_domain(s, c, "depot.bank.example")
        cs.set_tags(s, c, ["Depot"])
        assert check(s, mail(s, "x@depot.bank.example", **BANK)) == ["Depot"]
        with pytest.raises(ValueError, match="anderen Kontakt"):
            cs.add_domain(s, c, "bank.example")


def test_only_mail_authenticated_as_usual(factory):
    with factory() as s:
        bank(s)
        assert check(s, mail(s, "news@bank.example", **BANK)) != []
        assert check(s, mail(s, "news@bank.example", dmarc="fail", dkim=())) == []          # mismatch
        assert check(s, mail(s, "news@bank.example", dkim=("mailer.example",))) == []        # changed
        assert check(s, mail(s, "news@bank.example", source="upload", **BANK)) == []
        assert check(s, mail(s, "news@bank.example", late=True, **BANK)) == []
        # the domain alone: only with DMARC
        assert check(s, mail(s, "ceo@bank.example", dmarc="fail", dkim=())) == []
        assert check(s, mail(s, "ceo@bank.example", dmarc="none", dkim=())) == []
        for alike in ("a@xbank.example", "a@bank.example.com", "bank.example@evil.example"):
            assert check(s, mail(s, alike)) == []


def test_decided_once_and_never_for_older_mail(factory):
    with factory() as s:
        old = mail(s, "news@bank.example", **BANK)
        old.first_seen_at = utcnow() - timedelta(days=1)
        c, d, news = bank(s)
        assert check(s, old) == []                      # analysed again after an upgrade: left alone
        m = mail(s, "news@bank.example", **BANK)
        assert len(check(s, m)) == 3
        s.delete(s.get(MessageTag, (m.id, news.tags[0].tag_id)))
        s.flush()
        assert check(s, m) == ["Banking", "Domain"]     # taken off by the user: stays off
        # a DNS error says nothing: the next check decides
        m = mail(s, "andrea@bank.example", dmarc="temperror", dkim=())
        assert check(s, m) == []
        m.auth_dmarc = "pass"
        assert check(s, m) == ["Banking", "Domain"]


def test_existing_mail_only_on_request_and_back(factory):
    with factory() as s:
        old = [mail(s, "news@bank.example", **BANK), mail(s, "x@bank.example", **BANK),
               mail(s, "x@bank.example", dmarc="fail", dkim=())]
        c, d, news = bank(s)
        own = s.scalar(select(Tag).where(Tag.name == "News"))
        s.add(MessageTag(message_id=old[0].id, tag_id=own.id))      # tagged by hand before
        taken_off = mail(s, "news@bank.example", **BANK)
        check(s, taken_off)
        s.delete(s.get(MessageTag, (taken_off.id, own.id)))
        s.flush()
        assert cs.untagged_mail(s, c) == 2
        n, mark = cs.tag_existing(s, c)
        assert n == 2 and cs.untagged_mail(s, c) == 0
        assert [names(s, m) for m in old] == [["Banking", "Domain", "News"], ["Banking", "Domain"], []]
        cs.untag_existing(s, c, mark)
        assert [names(s, m) for m in old] == [["News"], [], []] and len(names(s, taken_off)) == 2


def test_new_addresses_join_only_with_confirmed_mail(factory):
    with factory() as s:
        c, d, _ = bank(s, auto=True)
        s.flush()

        def known(a):
            return cs.find_address(s, a)
        junk = box(s, "Junk", "\\Junk")
        for a, kw in (("fake@bank.example", {"dmarc": "fail", "dkim": ()}), ("none@bank.example", {"dmarc": "none", "dkim": ()}),
                      ("spam@bank.example", {"folder": junk, **BANK}), ("up@bank.example", {"source": "upload", **BANK}),
                      ("late@bank.example", {"late": True, **BANK})):
            check(s, mail(s, a, **kw))
            assert known(a) is None, a
        bad = mail(s, "virus@bank.example", **BANK)
        bad.content_risk = "high"
        check(s, bad)
        assert known("virus@bank.example") is None
        sent = mail(s, "me@bank.example", **BANK)
        sent.own_sent = True
        check(s, sent)
        assert known("me@bank.example") is None

        m = mail(s, "Andrea@Bank.example", name="Andrea T.", **BANK)
        assert check(s, m) == ["Banking", "Domain"]
        ca = known("andrea@bank.example")
        assert ca.contact is c and ca.is_new and ca.label == "Andrea T." and ca.expect_mode == "learned"
        # privileges of contacts only after the user has looked at it
        assert m.contact_check == "ok" and not cs.trusted(s, m)
        ca.reviewed_at = utcnow()
        assert cs.trusted(s, m)


def test_removed_address_does_not_come_back(factory):
    with factory() as s:
        c, d, _ = bank(s, auto=True)
        check(s, mail(s, "a@bank.example", **BANK))
        cs.skip_address(s, "a@bank.example")
        c.addresses.remove(cs.find_address(s, "a@bank.example"))
        s.flush()
        assert check(s, mail(s, "a@bank.example", **BANK)) == ["Banking", "Domain"]
        assert cs.find_address(s, "a@bank.example") is None and d.skipped == ["a@bank.example"]


def test_limit(factory, monkeypatch):
    monkeypatch.setattr(cs, "MAX_AUTO", 3)
    with factory() as s:
        bank(s, auto=True)
        for i in range(5):
            assert check(s, mail(s, f"n{i}@bank.example", **BANK)) == ["Banking", "Domain"]
        assert cs.new_addresses(s) == 3


def test_freemail_is_allowed_but_strangers_do_not_join(factory):
    with factory() as s:
        c = Contact(name="Gmail", source="manual")
        s.add(c)
        s.flush()
        assert cs.add_domain(s, c, "@Gmail.com").auto_add is False
        cs.set_tags(s, c, ["Gmail_Neu"])
        friend = Contact(name="Freund", source="manual")
        s.add(friend)
        friend.addresses.append(ContactAddress(address="freund@gmail.com", expect_mode="learn", deviation_count=0))
        s.flush()
        m = mail(s, "stranger@gmail.com", dkim=("gmail.com",))
        assert check(s, m) == ["Gmail_Neu"]
        assert cs.find_address(s, "stranger@gmail.com") is None and not cs.trusted(s, m)
        assert check(s, mail(s, "freund@gmail.com", dkim=("gmail.com",))) == []


@pytest.mark.parametrize("text,out", [("Bücher.example", "xn--bcher-kva.example"), ("*.example.org.", "example.org"),
                                      ("a@b.example", None), ("example", None), ("x_%.example", None), ("", None)])
def test_norm_domain(text, out):
    assert cs.norm_domain(text) == out


def test_public_suffixes_are_refused(factory):
    with factory() as s:
        c = Contact(name="x", source="manual")
        s.add(c)
        s.flush()
        for d in ("co.uk", "com.au"):
            with pytest.raises(ValueError):
                cs.add_domain(s, c, d)


def test_tag_in_the_address_book_is_in_use(factory):
    with factory() as s:
        c, *_ = bank(s)
        t = s.scalar(select(Tag).where(Tag.name == "Banking"))
        tags.drop_if_unused(s, t)
        assert s.get(Tag, t.id) is not None
        gone = cs.set_tags(s, c, [])
        cs.drop_unused(s, gone)
        assert s.scalar(select(Tag).where(Tag.name == "Banking")) is None


@pytest.mark.real_access
def test_two_users_with_the_same_mail(factory):
    with factory() as s:
        with tenancy.system():
            f1, f2 = box(s), box(s, owner=2)
        with tenancy.as_user(1):
            bank(s, auto=True)
        with tenancy.as_user(2):
            c = Contact(name="Meine Bank", source="manual")
            s.add(c)
            s.flush()
            cs.add_domain(s, c, "bank.example").auto_add = False
            cs.set_tags(s, c, ["Geld"])
        with tenancy.system():
            m = _mail(s, "andrea@bank.example", **BANK)
            m.first_seen_at = utcnow()
            s.add_all(Location(message_id=m.id, folder_id=f.id, uidvalidity=1, uid=1, flags="") for f in (f1, f2))
            s.flush()
            grant(s, 1, m.id)
            grant(s, 2, m.id)
            s.commit()
            cs.check_message(s, m)
            s.commit()
            mid = m.id
    for uid, tagged, joined in ((1, ["Banking", "Domain"], 2), (2, ["Geld"], 0)):
        with tenancy.as_user(uid), factory() as s:
            assert names(s, s.get(Message, mid)) == tagged
            assert s.scalar(select(func.count(ContactAddress.id))) == joined


# ------------------------------------------------------------------------ pages
def form(page: str) -> dict:
    """The fields of the contact form as the browser would send them."""
    body = page[page.index('class="contact-form"'):]
    body = body[:body.index("</form>")]
    out: dict[str, list[str]] = {}
    for tag_ in re.findall(r"<input[^>]*>", body):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', tag_))
        if "name" not in a or a.get("type") == "checkbox" and " checked" not in tag_:
            continue
        out.setdefault(a["name"], []).append(a.get("value", "on" if a.get("type") == "checkbox" else ""))
    return out


def test_contact_page(client):  # noqa: F811
    factory, st = client.app.state.factory, client.app.state.store
    with factory() as s:
        for a in ("news@bank.example", "news@bank.example", "andrea@bank.example"):
            mail(s, a, store=st, **BANK)
        s.commit()
    r = client.post("/contacts", headers=ORIGIN, data={"id": "0", "name": "Bank", "new_address": "bank.example"},
                    follow_redirects=False)
    url = r.headers["location"].split("?")[0]
    page = client.get(url).text
    assert "bank.example" in page and "Weitere Adressen aus vorhandenen Mails: 2" in page
    f = form(page)
    f["tag_c"] = ["Banking", "", "banking"]
    f["found"] = ["news@bank.example"]
    assert "saved=1" in client.post("/contacts", headers=ORIGIN, data=f, follow_redirects=False).headers["location"]
    page = client.get(url).text
    assert "denen Tags fehlen: 3" in page
    with factory() as s:
        ca = s.scalar(select(ContactAddress))
        assert not ca.is_new and ca.expect_mode == "learned"
        did = s.scalar(select(ContactDomain.id))
    f = form(page)
    f[f"tag_a{ca.id}"] = ["News"]
    f.pop(f"inherit_{ca.id}")
    f.pop(f"auto_{did}")
    client.post("/contacts", headers=ORIGIN, data=f)
    with factory() as s:
        assert s.scalar(select(ContactAddress.inherit_tags)) is False
        assert s.scalar(select(ContactDomain.auto_add)) is False
        assert s.scalar(select(func.count(ContactTag.id))) == 2
    r = client.post(url + "/tag-existing", headers=ORIGIN, data={}, follow_redirects=False)
    page = client.get(r.headers["location"]).text
    assert "Tags an vorhandene Mails vergeben: 3" in page
    mark = re.search(r'name="undo" value="([^"]+)"', page).group(1).replace("&#43;", "+")
    client.post(url + "/tag-existing", headers=ORIGIN, data={"undo": mark})
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(MessageTag)) == 0
        tid = s.scalar(select(Tag.id).where(Tag.name == "News"))
    assert client.post(url + "/tag-existing", headers=ORIGIN, data={"undo": "x"}).status_code == 400
    assert "Bank" in client.get(f"/contacts?tag={tid}").text
    assert "Im Adressbuch tragen ihn: Bank." in client.get("/settings?tab=display").text
    # a form without the new fields (an old tab) leaves tags and domains alone
    client.post("/contacts", headers=ORIGIN, data={"id": url.rsplit("/", 1)[1], "name": "Bank 2", "addr_id": str(ca.id)})
    with factory() as s:
        assert s.scalar(select(func.count(ContactTag.id))) == 2 and s.scalar(select(func.count(ContactDomain.id))) == 1
    client.post(f"/tags/{tid}/delete", headers=ORIGIN)
    with factory() as s:
        assert s.scalar(select(func.count(ContactTag.id))) == 1
    client.post(url + "/delete", headers=ORIGIN)
    with factory() as s:
        assert [s.scalar(select(func.count()).select_from(t)) for t in (Contact, ContactAddress, ContactDomain, ContactTag, Tag)] \
            == [0] * 5


def test_review_page(client):  # noqa: F811
    factory, st = client.app.state.factory, client.app.state.store
    with factory() as s:
        bank(s, auto=True)
        ms = [mail(s, f"p{i}@bank.example", store=st, **BANK) for i in range(4)]
        for m in ms:
            cs.check_message(s, m)
        s.commit()
        ids = {a.address[:2]: a.id for a in s.scalars(select(ContactAddress).where(ContactAddress.auto_added))}
        mid = ms[0].id
    pane = client.get(f"/messages/{mid}/pane").text
    assert "Neue Adresse von Bank, automatisch" in pane
    assert "neue Adressen: 4" in client.get("/contacts").text
    assert "p0@bank.example" in client.get("/contacts?new=1").text

    def post(**data):
        return client.post("/contacts/review", headers=ORIGIN, data=data, follow_redirects=False)
    assert "error" in post(action="keep").headers["location"]
    assert post(action="nope", id=ids["p0"]).status_code == 400
    post(action="keep", id=ids["p0"])
    post(action="tag", id=ids["p1"], tags=["Wichtig"])
    post(action="move", id=ids["p2"], target="Neuer Kontakt")
    assert post(action="remove", id=ids["p3"]).headers["location"] == "/contacts?saved=1"
    with factory() as s:
        rows = {a.address[:2]: a for a in s.scalars(select(ContactAddress).where(ContactAddress.auto_added))}
        assert set(rows) == {"p0", "p1", "p2"} and not any(a.is_new for a in rows.values())
        assert [t.tag.name for t in rows["p1"].tags] == ["Wichtig"]
        assert rows["p2"].contact.name == "Neuer Kontakt" and rows["p0"].contact.name == "Bank"
        assert s.scalar(select(ContactDomain.skipped)) == ["p3@bank.example"]


def test_whole_domain_from_the_mail(client):  # noqa: F811
    factory, st = client.app.state.factory, client.app.state.store
    with factory() as s:
        a, b = mail(s, "x@news.shop.example", dkim=("shop.example",), store=st), mail(s, "y@shop.example", dmarc="fail", dkim=(), store=st)
        s.commit()
        a, b = a.id, b.id
    assert 'data-domain="shop.example"' in client.get(f"/messages/{a}/pane").text
    assert "data-domain" not in client.get(f"/messages/{b}/pane").text       # not confirmed: not offered
    assert client.post(f"/messages/{a}/contact", headers=ORIGIN, json={"domain": True}).json()["ok"]
    with factory() as s:
        assert s.scalar(select(ContactDomain.domain)) == "shop.example"
    assert "Domain von" in client.get(f"/messages/{b}/pane").text


def test_export_and_import(factory, tmp_path):
    from mailanalyzer.db import init_db, make_engine, make_session_factory
    with factory() as s:
        c, d, news = bank(s, auto=True)
        d.skipped = ["old@bank.example"]
        news.inherit_tags = False
        only = Contact(name="Nur Domain", source="manual")
        s.add(only)
        s.flush()
        cs.add_domain(s, only, "gmail.com")
        check(s, mail(s, "neu@bank.example", **BANK))
        data = transfer.export_data(s)
    engine = make_engine(f"sqlite:///{tmp_path}/other.db")
    init_db(engine)
    with make_session_factory(engine)() as s:
        stats = transfer.import_data(s, data)
        assert stats["contacts"] == 2 and stats["addresses"] == 2
        again = transfer.export_data(s)
        assert again["contacts"] == data["contacts"]
        assert transfer.import_data(s, data)["contacts"] == 0
        # a file from an older version has neither domains nor tags
        assert transfer.import_data(s, {**data, "contacts": [{"name": "Alt", "addresses": [
            {"address": "alt@example.net"}]}]})["contacts"] == 1
        broken = [{"name": "k", "tags": [1, None, "ok"], "domains": ["x", {"domain": 3}, {"domain": "co.uk"},
                   {"domain": "fine.example", "tags": "no", "skipped": [1]}], "addresses": []}]
        assert transfer.import_data(s, {**data, "contacts": broken})["contacts"] == 1


def test_a_contact_with_hundreds_of_addresses_can_be_saved(client):  # noqa: F811
    with client.app.state.factory() as s:
        c, *_ = bank(s)
        for i in range(300):
            c.addresses.append(ContactAddress(address=f"n{i}@bank.example", expect_mode="learn", deviation_count=0))
        s.commit()
        cid = c.id
    f = form(client.get(f"/contacts/{cid}").text)
    f["name"] = ["Neuer Name"]
    r = client.post("/contacts", headers=ORIGIN, data=f, follow_redirects=False)
    assert r.status_code == 303 and "error" not in r.headers["location"]
    with client.app.state.factory() as s:
        assert s.get(Contact, cid).name == "Neuer Name" and s.scalar(select(func.count(ContactAddress.id))) == 301
