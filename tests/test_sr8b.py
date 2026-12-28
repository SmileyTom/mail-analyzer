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
