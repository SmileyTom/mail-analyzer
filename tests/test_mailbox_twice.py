"""The same mailbox must not end up twice: a double click on "Save" sets it up once, adding
one that is already set up says so, and setting up a removed one again takes its id back
instead of fetching and listing every mail a second time. A mailbox taken out of the app
keeps its mails in "All messages", but not in "All inboxes", and gives no list row its
colour. A mailbox removed during its first sync stops fetching right away."""

from __future__ import annotations

import threading
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from mailanalyzer import sync as sync_mod
from mailanalyzer import tenancy
from mailanalyzer.config import AccountConfig
from mailanalyzer.models import Account, AccountRecord, Location, SyncRun, utcnow
from mailanalyzer.sync import AccountSyncer, SyncStopped

from fake_imap import FakeIMAP, make_raw
from test_app_accounts import FORM, client  # noqa: F401  (fixture)
from test_web_actions import ORIGIN

pytestmark = pytest.mark.real_access


def _records(c) -> list[str]:
    with c.app.state.factory() as s:
        return sorted(s.scalars(select(AccountRecord.id)))


def _inbox(*numbers: int) -> FakeIMAP:
    imap = FakeIMAP()
    for n in numbers:
        imap.add("INBOX", make_raw(n))
    return imap


def test_saving_the_same_form_twice_sets_up_one_mailbox(client):  # noqa: F811
    first = client.post("/settings/accounts/save", headers=ORIGIN, data=FORM, follow_redirects=False)
    again = client.post("/settings/accounts/save", headers=ORIGIN, data=FORM, follow_redirects=False)
    assert first.status_code == again.status_code == 303
    assert again.headers["location"] == first.headers["location"]       # looks saved, as it is
    assert _records(client) == ["neu-web-de"]


def test_adding_a_mailbox_that_is_already_set_up_says_so(client):  # noqa: F811
    client.post("/settings/accounts/save", headers=ORIGIN, data=FORM)
    with client.app.state.factory() as s:
        s.get(AccountRecord, "neu-web-de").created_at = utcnow() - timedelta(hours=1)
        s.commit()
    r = client.post("/settings/accounts/save", headers=ORIGIN, data={**FORM, "username": " NEU@web.de"})
    assert r.status_code == 422 and "schon eingerichtet" in r.text
    # also a mailbox from config.yaml
    r = client.post("/settings/accounts/save", headers=ORIGIN, data={**FORM, "preset": "gmx", "username": "filebox@gmx.net"})
    assert r.status_code == 422 and "schon eingerichtet" in r.text
    assert _records(client) == ["neu-web-de"]
    # another login on the same server is another mailbox
    assert client.post("/settings/accounts/save", headers=ORIGIN, data={**FORM, "username": "zwei@web.de"}).status_code == 200
    assert _records(client) == ["neu-web-de", "zwei-web-de"]


def test_setting_up_a_removed_mailbox_again_takes_its_id_back(client, store):  # noqa: F811
    factory = client.app.state.factory
    client.post("/settings/accounts/save", headers=ORIGIN, data=FORM)
    imap = _inbox(1, 2)
    AccountSyncer(client.app.state.config.account("neu-web-de"), factory, store).run(imap)
    client.post("/settings/accounts/neu-web-de/delete", headers=ORIGIN)
    with tenancy.system(), factory() as s:
        assert s.get(Account, "neu-web-de") is not None                    # its mails stay in the archive
    assert client.post("/settings/accounts/save", headers=ORIGIN, data={**FORM, "username": "Neu@Web.de"}).status_code == 200
    assert _records(client) == ["neu-web-de"]
    stats = AccountSyncer(client.app.state.config.account("neu-web-de"), factory, store).run(imap)
    assert not stats.get("new")                                             # nothing fetched again
    with tenancy.system(), factory() as s:
        assert s.scalar(select(func.count(Location.id))) == 2


def _leftover_and_set_up(client, store) -> None:  # noqa: F811
    """\"alt\": the same mailbox, removed earlier (rows and mails kept, not set up any more)."""
    factory = client.app.state.factory
    client.post("/settings/accounts/save", headers=ORIGIN, data=FORM)
    imap = _inbox(1, 2)
    old = AccountConfig(id="alt", preset="webde", username="neu@web.de", password_env="NOPE")
    AccountSyncer(old, factory, store).run(imap)
    AccountSyncer(client.app.state.config.account("neu-web-de"), factory, store).run(imap)


def _rows(page: str) -> str:
    start = page.index('<ul class="messages">')
    return page[start:page.index("</ul>", start)]


def test_all_inboxes_leave_out_a_removed_mailbox(client, store):  # noqa: F811
    _leftover_and_set_up(client, store)
    rows = _rows(client.get("/mail", params={"view": "inbox"}).text)
    assert rows.count('data-account="neu-web-de"') == 2
    assert 'data-account="alt"' not in rows and "data-thread=" not in rows
    rows = _rows(client.get("/mail", params={"view": "all"}).text)        # the archive keeps them
    assert rows.count('<li class="msg') == 2


def test_colour_stripe_comes_from_the_set_up_mailbox(client, store):  # noqa: F811
    _leftover_and_set_up(client, store)
    client.post("/settings/accounts/neu-web-de/color", headers=ORIGIN, data={"color": "#112233"})
    page = client.get("/mail", params={"view": "all"}).text
    rows = [line for line in page.splitlines() if '<li class="msg' in line]
    assert len(rows) == 2 and all("colored" in line for line in rows)


class _StopAfter(threading.Event):
    """Set once it has been asked ``n`` times – the mailbox is removed during the sync."""

    def __init__(self, n: int):
        super().__init__()
        self.left = n

    def is_set(self) -> bool:
        self.left -= 1
        return self.left < 0


def test_a_removed_mailbox_stops_fetching_between_batches(factory, store, monkeypatch):
    monkeypatch.setattr(sync_mod, "FETCH_BATCH", 10)
    cfg = AccountConfig(id="weg", preset="webde", username="weg@web.de", password_env="NOPE")
    syncer = AccountSyncer(cfg, factory, store, stop=_StopAfter(2))   # asked before the folder and after each batch
    with pytest.raises(SyncStopped):
        syncer.run(_inbox(*range(1, 31)))
    with tenancy.system(), factory() as s:
        assert s.scalar(select(func.count(Location.id))) == 20           # two batches, not all 30
        run = s.scalar(select(SyncRun).where(SyncRun.account_id == "weg"))
        assert run.status == "stopped" and run.finished_at is not None
        assert s.get(Account, "weg").last_error is None                   # no error on the status page
