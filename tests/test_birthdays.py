"""Address book: birthdays – days and ages, the list, the hint, the notification, the calendar."""

from __future__ import annotations

import re
from datetime import date, datetime

import pytest
from sqlalchemy import select

from mailanalyzer import birthdays as bd
from mailanalyzer import devices, notify, tenancy
from mailanalyzer.models import Contact, Notification
from mailanalyzer.web import birthdaysweb
from test_dav import HTTPS, sign_in, switch
from test_multi_user import ORIGIN, two  # noqa: F401

JSON = {**ORIGIN, "accept": "application/json"}


def test_days_and_ages():
    assert bd.day_in(2027, 2, 29) == date(2027, 2, 28) and bd.day_in(2028, 2, 29) == date(2028, 2, 29)
    assert bd.next_day(5, 17, date(2027, 5, 17)) == date(2027, 5, 17)
    assert bd.next_day(5, 17, date(2027, 5, 18)) == date(2028, 5, 17)
    assert bd.next_day(2, 29, date(2027, 1, 1)) == date(2027, 2, 28)
    assert bd.age_on(1984, date(2027, 5, 17)) == 43
    assert bd.age_on(None, date(2027, 5, 17)) is None
    assert bd.age_on(2027, date(2027, 5, 17)) is None and bd.age_on(1084, date(2027, 5, 17)) is None
    assert bd.title("Anna Berg", 43, "paren", "de") == "Anna Berg (43)"
    assert bd.title("Anna Berg", 43, "turns", "de") == "Anna Berg wird 43"
    assert bd.title("Anna Berg", 43, "turns", "en") == "Anna Berg turns 43"
    assert bd.title("Anna Berg", None, "paren", "de") == "Anna Berg"
    assert bd.title("Anna Berg", None, "turns", "en") == "It is Anna Berg's birthday"
    p = bd.Prefs(hint="7", notify="99", notify_time="7:5", title="x").clean()
    assert (p.hint, p.notify, p.notify_time, p.title) == (7, bd.OFF, "08:00", "paren")
    assert bd.Prefs(notify_time="7:05").clean().notify_time == "07:05"


def people(c, uid=1):
    with tenancy.as_user(uid), c.app.state.factory() as s:
        for row in s.scalars(select(Contact)).all():
            s.delete(row)
        s.flush()
        for name, day, shown in (("Anna Berg", "1984-05-17", True), ("Ben Ohnejahr", "--05-20", True),
                                 ("Schalttag, Sara; geb.", "2000-02-29", True), ("Versteckt", "1990-05-18", False),
                                 ("Ohne Geburtstag", None, True)):
            s.add(Contact(name=name, source="manual", birthday=day, birthday_in_calendar=shown, uid=f"uid-{name[:4]}"))
        s.commit()


def test_list_hint_and_calendar(two):  # noqa: F811
    people(two)
    today = date(2027, 5, 17)
    with tenancy.as_user(1), two.app.state.factory() as s:
        rows = bd.entries(s, today)
        assert [(e.name, e.when.isoformat(), e.age, e.days) for e in rows] == [
            ("Anna Berg", "2027-05-17", 43, 0), ("Ben Ohnejahr", "2027-05-20", None, 3),
            ("Schalttag, Sara; geb.", "2028-02-29", 28, 288)]
        assert [e.name for e in bd.entries(s, today, hidden=True)][1] == "Versteckt"
        assert bd.hint(s, today) == []                                       # off until the user wants it
        assert [e.name for e in bd.hint(s, today, bd.Prefs(hint=0))] == ["Anna Berg"]
        assert [e.name for e in bd.hint(s, today, bd.Prefs(hint=3))] == ["Anna Berg", "Ben Ohnejahr"]
        text = bd.calendar(s, today, "de")
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    flat = text.replace("\r\n ", "")
    # with a year: one entry per year with the age; last year, this one and two more
    assert [x for x in flat.split("\r\n") if x.startswith("SUMMARY:Anna")] == [
        f"SUMMARY:Anna Berg ({n})" for n in (42, 43, 44, 45)]
    assert "DTSTART;VALUE=DATE:20270517\r\nDTEND;VALUE=DATE:20270518" in flat
    # without: one entry that comes back every year
    assert flat.count("SUMMARY:Ben Ohnejahr\r\n") == 1 and "RRULE:FREQ=YEARLY\r\n" in flat
    # 29 February: the 28th in other years; text is escaped
    assert "DTSTART;VALUE=DATE:20270228" in flat and "DTSTART;VALUE=DATE:20280229" in flat
    assert "SUMMARY:Schalttag\\, Sara\\; geb. (27)" in flat
    assert "Versteckt" not in flat and "Ohne Geburtstag" not in flat
    assert flat.count("BEGIN:VEVENT") == flat.count("END:VEVENT") == 4 + 1 + 4
    assert len(set(x for x in flat.split("\r\n") if x.startswith("UID:"))) == 9
    with tenancy.as_user(1), two.app.state.factory() as s:
        s.add(Contact(name="Lea Schalt", source="manual", birthday="--02-29"))
        s.commit()
        flat = bd.calendar(s, today, "en", "turns").replace("\r\n ", "")
    assert "RRULE:FREQ=YEARLY;BYMONTH=2;BYMONTHDAY=-1" in flat and "SUMMARY:It is Lea Schalt's birthday" in flat
    assert "SUMMARY:Anna Berg turns 43" in flat and "X-WR-CALNAME:Birthdays" in flat
    with tenancy.as_user(2), two.app.state.factory() as s:                  # somebody else's birthdays never
        assert "Anna" not in bd.calendar(s, today, "de")


def test_notification_once_per_birthday_at_the_chosen_time(two, monkeypatch):  # noqa: F811
    people(two)
    factory, config = two.app.state.factory, two.app.state.config
    monkeypatch.setattr(notify, "has_channel", lambda s, uid: True)

    def at(text):
        return datetime.fromisoformat(text).astimezone()      # the server's clock, whatever its zone

    def rows():
        with tenancy.system(), factory() as s:
            return [(r.owner_id, r.data["name"], r.data["age"], r.data["date"])
                    for r in s.scalars(select(Notification).where(Notification.kind == "birthday").order_by(Notification.id))]

    assert bd.announce(factory, config, at("2027-05-17T09:00")) == 0 and rows() == []       # nobody asked for it
    with tenancy.as_user(1), factory() as s:
        bd.save_prefs(s, bd.Prefs(notify=0, notify_time="08:30"))
        s.commit()
    assert bd.announce(factory, config, at("2027-05-17T08:29")) == 0                        # not before the time
    assert bd.announce(factory, config, at("2027-05-17T08:30")) == 1
    assert rows() == [(1, "Anna Berg", 43, "2027-05-17")]
    assert bd.announce(factory, config, at("2027-05-17T12:00")) == 0                        # once
    with tenancy.as_user(1), factory() as s:
        bd.save_prefs(s, bd.Prefs(notify=3, notify_time="08:30"))
        p = notify.prefs(s)
        p.quiet_from, p.quiet_to = "22:00", "09:00"
        notify.save_prefs(s, p)
        s.commit()
    assert bd.announce(factory, config, at("2027-05-17T08:45")) == 0                        # quiet hours
    assert bd.announce(factory, config, at("2027-05-17T09:00")) == 1                        # Ben, three days ahead
    assert rows()[-1] == (1, "Ben Ohnejahr", None, "2027-05-20")
    assert bd.announce(factory, config, at("2027-05-18T09:00")) == 0                        # hidden ones never, known ones not again
    # next year again
    assert bd.announce(factory, config, at("2028-05-17T09:30")) == 2
    assert rows()[-2:] == [(1, "Anna Berg", 44, "2028-05-17"), (1, "Ben Ohnejahr", None, "2028-05-20")]
    # what a notification says follows the user's rule
    data = {"contact_id": 5, "name": "Anna Berg", "age": 43, "date": "2027-05-17"}
    today = date(2027, 5, 17)
    assert bd.notification_text(data, "full", "de", today) == {
        "title": "Geburtstag heute", "body": "Anna Berg wird 43", "url": "/contacts/birthdays", "tag": "bday-5"}
    assert bd.notification_text(data, "sender", "de", today)["body"] == "Anna Berg"
    assert bd.notification_text(data, "none", "de", today)["body"] == ""
    assert bd.notification_text(data, "full", "en", date(2027, 5, 16))["title"] == "Birthday tomorrow"
    assert bd.notification_text({**data, "age": None}, "full", "de", date(2027, 5, 14)) == {
        "title": "Geburtstag in 3 Tagen", "body": "Anna Berg", "url": "/contacts/birthdays", "tag": "bday-5"}
    with tenancy.system(), factory() as s:
        row = s.scalar(select(Notification).where(Notification.kind == "birthday"))
        assert notify._text([row], "full", "de")["url"] == "/contacts/birthdays"


def test_pages_settings_and_switches(two):  # noqa: F811
    people(two)
    sign_in(two, 1)
    page = two.get("/contacts/birthdays").text
    assert "Ben Ohnejahr" in page and "Versteckt" in page and "Ohne Geburtstag" not in page
    assert two.post("/contacts/birthdays/settings", headers=JSON, data={"hint": "30", "notify": "1", "notify_time": "07:15", "title": "turns"}).json() == {"ok": True}
    with tenancy.as_user(1), two.app.state.factory() as s:
        p = bd.prefs(s)
        assert (p.hint, p.notify, p.notify_time, p.title) == (30, 1, "07:15", "turns")
        vid = s.scalar(select(Contact.id).where(Contact.name == "Versteckt"))
        aid = s.scalar(select(Contact.id).where(Contact.name == "Anna Berg"))
    assert two.post("/contacts/birthdays/settings", headers=JSON, data={"hint": "-1"}).json() == {"ok": True}
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert (bd.prefs(s).hint, bd.prefs(s).notify) == (-1, 1)                # one field at a time
    assert two.post("/contacts/birthdays/shown", headers=JSON, data={"id": str(vid), "shown": "on"}).json() == {"ok": True}
    assert two.post("/contacts/birthdays/shown", headers=JSON, data={"id": str(aid)}).json() == {"ok": True}
    assert two.post(f"/contacts/{vid}/edit", headers=JSON, json={"op": "birthday_shown", "value": False}).json()["ok"]
    assert two.post(f"/contacts/{aid}/edit", headers=JSON, json={"op": "birthday_shown", "value": True}).json()["ok"]
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert s.get(Contact, vid).birthday_in_calendar is False and s.get(Contact, aid).birthday_in_calendar is True
    assert two.post("/contacts/birthdays/shown", headers=JSON, data={"id": "999999"}).status_code == 404
    assert 'data-op="birthday_shown"' in two.get(f"/contacts/{aid}").text
    sign_in(two, 2)                                                            # not somebody else's contact
    assert two.post("/contacts/birthdays/shown", headers=JSON, data={"id": str(aid)}).status_code == 404
    assert f'href="/contacts/{aid}"' not in two.get("/contacts/birthdays").text


def test_calendar_subscription_exists_only_when_switched_on_and_with_its_key(two):  # noqa: F811
    people(two)
    with tenancy.as_user(1), two.app.state.factory() as s:
        _row, card_key = devices.create(s, "Telefon", devices.CARDDAV)
        _row, early = devices.create(s, "Kalender", devices.ICAL)
        s.commit()

    def fetch(key, base=HTTPS, name="geburtstage"):
        jar = dict(two.cookies)
        two.cookies.clear()                                  # a calendar program has no session
        try:
            return two.get(f"{base}/cal/{key}/{name}.ics", follow_redirects=False)
        finally:
            two.cookies.update(jar)

    r = fetch(early)
    assert r.status_code != 200 and "VCALENDAR" not in r.text                        # switched off: not there
    switch(two)
    page = two.post("/settings/devices/calendar", headers=ORIGIN, data={"name": "Kalender am Telefon"}).text
    key = re.search(r'<code class="token">https://[^/]+/cal/([a-z0-9-]+)/geburtstage\.ics</code>', page).group(1)
    assert "Kalender am Telefon" in two.get("/settings/devices").text and key not in two.get("/settings/devices").text
    r = fetch(key, base="http://testserver")                                         # without HTTPS: not there
    assert r.status_code != 200 and "VCALENDAR" not in r.text
    r = fetch(key)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert "SUMMARY:Anna Berg (" in r.text and "no-store" in r.headers["cache-control"]
    assert fetch(key, name="anything").status_code == 200 and fetch(early).status_code == 200
    for wrong in (card_key, key[:-1] + ("a" if key[-1] != "a" else "b"), "x" * 20, "x"):   # another kind of key opens nothing
        assert fetch(wrong).status_code == 404
    jar = dict(two.cookies)
    two.cookies.clear()
    assert two.post(f"{HTTPS}/cal/{key}/geburtstage.ics", headers=ORIGIN, follow_redirects=False).status_code != 200
    two.cookies.update(jar)
    with tenancy.as_user(1), two.app.state.factory() as s:
        for row in devices.active(s, devices.ICAL):
            if row.name == "Kalender am Telefon":
                devices.revoke(s, row.id)
        s.commit()
    assert fetch(key).status_code == 404 and fetch(early).status_code == 200         # only that subscription is gone
    before = birthdaysweb.FETCHES
    try:
        birthdaysweb.FETCHES = 2
        birthdaysweb._fetches.clear()
        assert [fetch(early).status_code for _ in range(3)] == [200, 200, 429]
    finally:
        birthdaysweb.FETCHES = before
        birthdaysweb._fetches.clear()


def test_quiet_hours_over_midnight_only_delay_the_notification(two, monkeypatch):  # noqa: F811
    people(two)
    factory, config = two.app.state.factory, two.app.state.config
    monkeypatch.setattr(notify, "has_channel", lambda s, uid: True)
    with tenancy.as_user(1), factory() as s:
        bd.save_prefs(s, bd.Prefs(notify=1, notify_time="23:00"))
        p = notify.prefs(s)
        p.quiet_from, p.quiet_to = "22:00", "07:00"
        notify.save_prefs(s, p)
        s.commit()

    def at(text):
        return datetime.fromisoformat(text).astimezone()
    assert bd.announce(factory, config, at("2027-05-16T21:59")) == 0        # the day before, before the time
    assert bd.announce(factory, config, at("2027-05-16T23:30")) == 0        # the time has come, but it is quiet
    assert bd.announce(factory, config, at("2027-05-17T06:59")) == 0
    assert bd.announce(factory, config, at("2027-05-17T07:00")) == 1        # Anna's birthday, as soon as it may
    assert bd.announce(factory, config, at("2027-05-17T12:00")) == 0


def test_the_calendar_is_the_same_at_every_fetch_and_its_key_stays_out_of_the_log(two):  # noqa: F811
    from mailanalyzer.web.app import HideTokens
    people(two)
    with tenancy.as_user(1), two.app.state.factory() as s:
        one, other = bd.calendar(s, date(2027, 5, 17), "de"), bd.calendar(s, date(2027, 5, 18), "de")
        assert one == other and "DTSTART;VALUE=DATE:20000520" in one       # the yearless one starts at a fixed year
    line = 'GET /cal/abcde-fghij-kmnop-qrstu/geburtstage.ics HTTP/1.1'
    assert HideTokens()._hide(line) == 'GET /cal/***/geburtstage.ics HTTP/1.1'


def test_no_subscription_is_made_while_devices_are_switched_off(two):  # noqa: F811
    sign_in(two, 1)
    r = two.post("/settings/devices/calendar", headers=ORIGIN, data={"name": "Zu früh"}, follow_redirects=False)
    assert r.status_code == 303
    r = two.post("/settings/devices", headers=ORIGIN, data={"name": "Zu früh"}, follow_redirects=False)
    assert r.status_code == 303
    with tenancy.as_user(1), two.app.state.factory() as s:
        assert devices.active(s, devices.ICAL) == [] and devices.active(s, devices.CARDDAV) == []
    switch(two)
    page = two.post("/settings/devices/calendar", headers=ORIGIN, data={"name": ""}, follow_redirects=True).text
    assert "Namen für das Abo" in page
