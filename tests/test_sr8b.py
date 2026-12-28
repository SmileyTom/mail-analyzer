"""Review 8b: small faults in what was new since 1.10.0 (package A)."""
from __future__ import annotations

import shutil
import sqlite3
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest

from mailanalyzer import dav, drop, fullbackup, fullrestore, i18n, vcard

HAS_7Z = bool(shutil.which("7zz") or shutil.which("7z"))
ROOT = Path(__file__).resolve().parents[1] / "src" / "mailanalyzer"


def test_a_sync_token_that_is_no_number_is_just_unknown(factory):          # H8-01
    with factory() as s:
        for tail in ("²", "１２", "9" * 5000, "-1", ""):
            assert dav.changes_since(s, dav.TOKEN + tail) is None
        assert dav.changes_since(s, dav.TOKEN + "0") is not None


def test_a_card_says_whether_it_names_a_photo_at_all():                     # H8-05
    def card(line=""):
        return vcard.parse(f"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:A\r\n{line}END:VCARD\r\n")[0]
    assert not card().photo_named and card().photo is None
    linked = card("PHOTO;VALUE=uri:http://127.0.0.1:9/x.png\r\n")
    assert linked.photo is None and linked.photo_named                      # not read, but not "taken away" either
    assert "photo_named" in (ROOT / "dav.py").read_text()


def test_time_left_is_rounded_not_cut():                                    # K8-02
    assert drop.time_left(timedelta(days=7) - timedelta(seconds=1)) == (7, 168)
    assert drop.time_left(timedelta(days=1) - timedelta(seconds=1)) == (1, 24)
    assert drop.time_left(timedelta(hours=1, minutes=20)) == (0, 1)
    assert drop.time_left(timedelta(seconds=-5)) == (0, 0)


def test_errors_with_values_have_an_english_text():                        # J8-06, K8-12
    en = lambda text: i18n.t(text, "en")                                    # noqa: E731
    assert en("Das Vollbackup stammt aus einer Installation mit PostgreSQL, diese läuft mit SQLite. Es lässt sich nur "
              "in dieselbe Datenbankart zurückspielen").startswith("The full backup comes from an installation with PostgreSQL")
    assert en("Tabelle message: 3 statt 5 Zeilen gelesen") == "Table message: 3 rows read instead of 5"
    assert en("Dieses Vollbackup stammt aus einer neueren Version der App (2.0) und lässt sich hier nicht lesen") \
        == "This full backup comes from a newer version of the app (2.0) and cannot be read here"
    assert en("tables/x.copy: Inhalt weicht von der Kopfdatei ab") == "tables/x.copy: content differs from the header file"
    assert en(fullrestore.NOT_SENT) != fullrestore.NOT_SENT and en(fullrestore.NOT_DONE) != fullrestore.NOT_DONE
    assert i18n.t("{n} Dateien", "en", n=5) == "5 files"
    assert i18n.t("Belegt: {used} von {max}", "en", used="1 MB", max="5 GB") == "Used: 1 MB of 5 GB"
    assert en("Ein Text, den es nicht gibt") == "Ein Text, den es nicht gibt"


def test_tables_and_rows_of_a_sqlite_file_are_counted(tmp_path):            # J8-07
    db = sqlite3.connect(tmp_path / "x.sqlite")
    db.executescript('CREATE TABLE a(x); CREATE TABLE "b c"(y); INSERT INTO a VALUES (1),(2),(3); INSERT INTO "b c" VALUES (1);')
    db.commit()
    db.close()
    assert fullrestore._count_sqlite(tmp_path / "x.sqlite") == {"tables": 2, "rows": 4}


@pytest.mark.skipif(not HAS_7Z, reason="7-Zip not installed")
def test_a_small_file_of_an_archive_is_not_read_beyond_its_limit(tmp_path):  # J8-03
    exe = shutil.which("7zz") or shutil.which("7z")
    (tmp_path / "backup.json").write_bytes(b" " * 3_000_000)
    archive = tmp_path / "a.7z"
    subprocess.run([exe, "a", "-bd", "-bso0", "-pgeheim-geheim-geheim", "-mhe=on", str(archive), "backup.json"],
                   cwd=tmp_path, check=True, capture_output=True)
    assert len(fullbackup.read_small(archive, "backup.json", "geheim-geheim-geheim", 4_000_000)) == 3_000_000
    with pytest.raises(fullbackup.FullBackupError, match="kein Vollbackup"):
        fullbackup.read_small(archive, "backup.json", "geheim-geheim-geheim", 1_000_000)
    with pytest.raises(fullbackup.FullBackupError, match="falsches Passwort"):
        fullbackup.read_header(archive, "falsch-falsch-falsch-")


def test_a_chosen_file_is_sent_on_every_page_not_only_the_contact_page():    # K8-07
    js = (ROOT / "web/static/app.js").read_text()
    tail = js[js.rindex("contactPage();"):]
    assert 'document.addEventListener("change"' in tail and "[data-submit-on-pick]" in tail
    assert "data-submit-on-pick" in (ROOT / "web/templates/settings_profile.html").read_text()


# ------------------------------------------------------------ package C, first four
from sqlalchemy import select  # noqa: E402

from mailanalyzer import contacts as cs, sharing, tenancy  # noqa: E402
from mailanalyzer.models import Contact, ContactAddress, ContactTrash, ShareSkip, utcnow  # noqa: E402
from mailanalyzer.verdict import Known, SenderFacts  # noqa: E402
from test_setup import make_client  # noqa: E402,F401
from test_sharing import A, B, connect, new, three  # noqa: E402,F401


def test_a_shared_contact_vouches_for_nothing_until_its_receiver_confirms_it(three):   # H8-02  # noqa: F811
    connect(three)
    with tenancy.as_user(A), three() as s:
        bank = new(s, "Musterbank Service", "info@rnusterbank.example")
        s.commit()
        sharing.share(s, B, bank, "read")
        s.commit()
        source = bank.id
    with tenancy.as_user(B), three() as s:
        copy = s.scalar(select(Contact).where(Contact.shared_from == source))
        assert copy is not None and copy.share_confirmed_at is None
        assert cs.unconfirmed_shared(s) == {"info@rnusterbank.example"}
        assert not SenderFacts(s, ()).is_contact("info@rnusterbank.example")
        assert "info@rnusterbank.example" not in Known((), s)._book["addrs"]
        copy.share_confirmed_at = utcnow()                   # "I know this contact"
        s.commit()
        assert cs.unconfirmed_shared(s) == set() and SenderFacts(s, ()).is_contact("info@rnusterbank.example")
        assert "info@rnusterbank.example" in Known((), s)._book["addrs"]
    # the owner adds an address the receiver never saw: to be confirmed anew
    with tenancy.as_user(A), three() as s:
        bank = s.get(Contact, source)
        bank.addresses.append(ContactAddress(address="neu@anders.example", expect_mode="off", deviation_count=0))
        s.commit()
    with tenancy.as_user(B), three() as s:
        copy = s.scalar(select(Contact).where(Contact.shared_from == source))
        assert copy.share_confirmed_at is None and "neu@anders.example" in cs.unconfirmed_shared(s)


def test_a_device_that_deletes_a_contact_shared_for_editing_only_puts_it_away(three):   # H8-03  # noqa: F811
    connect(three)
    with tenancy.as_user(A), three() as s:
        anna = new(s, "Anna Berg", "anna@example.org")
        s.commit()
        sharing.share(s, B, anna, "write")
        s.commit()
        source = anna.id
    with tenancy.as_user(B), three() as s:
        copy = s.scalar(select(Contact).where(Contact.shared_from == source))
        copy.on_devices = True
        s.commit()
        name = copy.dav_name
        assert name and dav.contact_named(s, name) is not None
        dav.delete(s, name, None)
        s.commit()
        assert s.scalar(select(Contact).where(Contact.shared_from == source)) is None
        assert s.scalar(select(ShareSkip.id).where(ShareSkip.source_id == source)) is not None    # … and stays away
    with tenancy.as_user(A), three() as s:
        assert s.get(Contact, source) is not None            # the owner still has it
        assert s.scalar(select(ContactTrash.id)) is None
    # in the app, on the page of the contact, deleting it for everybody still works (another receiver)


def test_a_full_backup_can_go_into_an_empty_installation_that_has_a_config_file(make_client, tmp_path, monkeypatch):  # J8-01  # noqa: F811
    from mailanalyzer.web import restoreweb
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"data_dir: {tmp_path}\n")
    monkeypatch.setenv("MA_CONFIG", str(cfg))
    c = make_client()
    assert not c.app.state.setup_pending and restoreweb.empty_install(c.app)
    page = c.get("/setup?step=restore")
    assert page.status_code == 200 and 'name="archive"' in page.text
    assert "Aus einem Vollbackup wiederherstellen" in c.get("/setup?step=welcome").text
    r = c.post("/setup/restore", headers={"origin": "http://localhost:8080"}, data={"password": ""})
    assert r.status_code != 404                              # open: it asks for file and password
    # … from this machine only
    far = make_client(base_url="http://localhost:8080", peer="203.0.113.7")
    assert far.post("/setup/restore", headers={"origin": "http://localhost:8080"}, data={"password": ""}).status_code == 404
    # not once the installation is in use
    with tenancy.system(), c.app.state.factory() as s:
        s.add(Contact(name="Jemand", source="manual"))
        s.commit()
    assert not restoreweb.empty_install(c.app)
    assert c.post("/setup/restore", headers={"origin": "http://localhost:8080"}, data={"password": ""}).status_code == 404
    monkeypatch.setenv("MA_SETUP", "off")
    assert not restoreweb.empty_install(c.app)


def test_the_list_of_unwanted_files_knows_more_kinds_and_is_not_fooled_by_the_spelling():    # G8-01
    from types import SimpleNamespace
    from mailanalyzer import dropblock
    cfg = SimpleNamespace(drop=SimpleNamespace(block=True, block_extra="", block_allow=""))
    try:
        dropblock.match(cfg, "x.txt")
    except AttributeError:          # another shape of the settings: take the real one
        from mailanalyzer.config import AppConfig
        cfg = AppConfig()
    for name in ("x.py", "X.PYW", "a.wsc", "a.sct", "a.msc", "a.jnlp", "a.inf", "a.mobileconfig", "a.library-ms",
                 "a.settingcontent-ms", "a.xll", "a.xlsb", "setup.exe::$DATA", "setup.\uff45\uff58\uff45", "bild.exe."):
        assert dropblock.match(cfg, name), name
    for name in ("urlaub.jpg", "brief.docx", "tabelle.xlsx", "notiz.txt", "uhrzeit 12:30.txt", "python.pdf"):
        assert dropblock.match(cfg, name) is None, name


# ---------------------------------------------------------------- the points agreed after the review
from test_multi_user import two  # noqa: E402,F401


def test_shuttle_has_its_own_link_in_the_top_bar_with_what_waits(two):       # K8-01  # noqa: F811
    from test_dav import sign_in
    from test_drop import limits, upload

    def nav(path="/contacts"):
        page = two.get(path).text
        start = page.index('<nav class="topnav"')
        return page[start:page.index("</nav>", start)]
    limits(two)
    sign_in(two, 2)
    assert 'href="/shuttle"' in nav() and "nd-accent" not in nav()
    upload(two, 1, [2], {"a.txt": b"eins"})
    sign_in(two, 2)
    for path in ("/contacts", "/settings", "/status"):    # on every page, with the number
        assert '<span class="nav-dot nd-accent" aria-hidden="true">1</span>' in nav(path), path
    assert 'href="/shuttle" class="on"' in nav("/shuttle")
    limits(two, enabled=None)                             # switched off: no link
    sign_in(two, 2)
    assert 'id="shuttle-link"' not in nav()


def test_a_device_password_remembers_where_it_was_last_used(factory):      # H8-06
    from types import SimpleNamespace
    from mailanalyzer import devices, geoip
    from mailanalyzer.models import AppUser
    from mailanalyzer.web.devicesweb import _from
    with factory() as s:
        name = s.get(AppUser, 1).username
        row, secret = devices.create(s, "Telefon")
        s.commit()
        asked = []

        def place():
            asked.append(1)
            return geoip.Place(country="FR", asn=1, asn_org="Beispielnetz", net="isp")
        found = devices.find(s, secret, devices.CARDDAV, name, place=place)
        assert found and found[2] is True and (row.last_country, row.last_net, row.last_org) == ("FR", "isp", "Beispielnetz")
        devices.find(s, secret, devices.CARDDAV, name, place=place)
        assert asked == [1]                               # not on every request of a sync
        ui = SimpleNamespace(language="de", view="simple")
        assert _from(row, ui) == "Frankreich"
        assert _from(row, SimpleNamespace(language="de", view="expert")) == "Frankreich, Beispielnetz"
        row.last_used_at = None                           # a place that cannot be told never refuses a device
        assert devices.find(s, secret, devices.CARDDAV, name, place=lambda: 1 / 0) is not None
        row.last_country, row.last_net, row.last_org = None, "home", None
        assert _from(row, ui) == "Heimnetz"
        row.last_net = None
        assert _from(row, ui) == ""


def test_after_a_new_password_the_page_says_that_device_passwords_stay(two, monkeypatch):   # G8-14  # noqa: F811
    from mailanalyzer.web import authweb
    monkeypatch.setattr(authweb, "has_unlock", lambda request: True)
    assert "password-changed" in two.get("/settings/security?saved=password").text
    assert "gelten weiter" not in two.get("/settings/security?saved=password").text      # none there
    with two.app.state.factory() as s, tenancy.as_user(1):
        from mailanalyzer import devices
        devices.create(s, "Telefon")
        s.commit()
    page = two.get("/settings/security?saved=password").text
    assert "Kurzbefehle gelten weiter" in page and 'href="/settings/devices"' in page


def test_a_full_backup_that_was_never_written_is_yellow(factory):          # J8-08
    import test_backup_state as tb
    from mailanalyzer import backupstate
    tb._fine(factory)
    cfg = tb._cfg(full=True, password="x" * 20)
    assert ("yellow", backupstate.TEXTS["full_never"]) in tb._texts(tb._state(factory, cfg))
    tb._set(factory, fullbackup.STATUS_KEY, last={"at": (tb.NOW - timedelta(hours=1)).isoformat()})
    assert backupstate.TEXTS["full_never"] not in [t for _, t in tb._texts(tb._state(factory, cfg))]


def test_a_run_asked_for_waits_until_the_settings_are_the_stored_ones(factory, tmp_path):   # J8-08
    import threading
    from types import SimpleNamespace
    from mailanalyzer import backup
    ran, settled = [], [False]
    runner = SimpleNamespace(factory=factory, settled=lambda: settled[0], refresh=lambda: None,
                             config=SimpleNamespace(backup=SimpleNamespace(full=True)),
                             run=lambda: ran.append("run"), verify=None, refill=None, restore_test=None,
                             after_run=lambda: ran.append("after"))
    backup.update_setting(factory, backup.REQUEST_KEY, kind="run")
    stop = threading.Event()
    t = threading.Thread(target=lambda: backup.serve(runner, "03:00", stop, poll=0.01, keep_request=True))
    t.start()
    try:
        stop.wait(0.3)
        assert ran == [] and backup.get_setting(factory, backup.REQUEST_KEY) is not None    # kept, not run
        settled[0] = True
        for _ in range(300):
            if ran:
                break
            stop.wait(0.01)
        assert ran == ["run"]
    finally:
        stop.set()
        t.join(timeout=5)
