"""Texts and help (review 8, package 5): statements that hold, one word for one thing, English
for every text of the app, quoted mail text left alone, the sign-in page in the browser's language."""
from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from mailanalyzer import i18n
from test_multi_user import two  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "mailanalyzer"


def _sources() -> str:
    files = [p for pat in ("*.py", "web/*.py", "analysis/*.py", "web/templates/*.html", "web/static/*.js",
                           "help/de/*.md", "help/en/*.md") for p in SRC.glob(pat)]
    return "\n".join(p.read_text() for p in files)


# ---------------------------------------------------------------- E8-24, E8-26, E8-31
def test_statements_the_app_cannot_keep_are_gone():
    text = _sources()
    for gone in ("Immer nur lesend", "Always read-only", "always read-only", "nie im Hintergrund",
                 "never in the background", "Die Mails bleiben auf diesem Rechner", "Durchschaut jede Mail",
                 "ohnehin nur von hier erreichbar", "ein Fälschungsversuch", "Links werden nie aufgerufen",
                 "Links are never visited", "kann nur der Empfänger eine Mail lesen",
                 "Dein Konto ist davon nicht betroffen", "kein Grund zur Sorge", "(siehe DNS-Tab)", "(see the DNS tab)",
                 "bei euch", "Dein Provider hat DMARC bei der Zustellung bestanden"):
        assert gone not in text, gone
    page = (SRC / "web/templates/settings_ai.html").read_text()
    assert "Einzige Ausnahme, wenn du es unten erlaubst" in page and "KI als Zweitmeinung für auffällige Anmeldungen" in page
    assert "Er ist auch vor der Anmeldung sichtbar." in (SRC / "web/templates/settings.html").read_text()


# ---------------------------------------------------------------- E8-05
def test_the_counter_of_fended_off_attempts_has_one_wording():
    for name in ("base.html", "security.html"):
        page = (SRC / "web/templates" / name).read_text()
        assert "Vor deiner letzten Anmeldung" in page and "Besuch" not in page.split("login_notice")[1][:900]


# ---------------------------------------------------------------- E8-09
def test_one_word_for_one_thing():
    text = _sources()
    for mixed in ("Mail-Programm", "Mail-Client", "einfachen Modus", "Expertenmodus", "Experten-Ansicht",
                  "Zugriffsschlüssel", "Konto ist nur lesend", "Im Konto"):
        assert mixed not in text, mixed
    english = "\n".join(v for v in i18n.EN.values())
    for mixed in ("Logged in", "Login required", "Last login", "Add to contacts", "the own check", "Own theme",
                  "foreign domain", "To the login", "o'clock", "authenticated as usual"):
        assert mixed not in english, mixed
    assert not re.search(r"\bmail apps?\b", english)
    # the names of settings are quoted as the interface shows them
    assert "Display →" not in english and "“Check again now”" not in english
    assert "Display →" not in "\n".join(p.read_text() for p in (SRC / "help/en").glob("*.md"))


def test_a_key_is_withdrawn_not_revoked():
    # the app only stops publishing the key, it writes no OpenPGP revocation
    assert i18n.t("Zurückziehen", "en") == "Withdraw" and i18n.t("Dieser Schlüssel ist zurückgezogen.", "en") == "This key is withdrawn."


# ---------------------------------------------------------------- E8-07
def test_translation_leaves_text_quoted_from_the_mail_alone():
    en = i18n.analysis("angezeigt: Rechnung fehlt 3 Tage · Ziel: evil.example", "en")
    assert en == "shown: Rechnung fehlt 3 Tage · target: evil.example"
    assert i18n.analysis("kein DMARC-Record für fehlt.example", "en") == "no DMARC record for fehlt.example"
    assert i18n.analysis("„Rechnung fehlt.pdf.exe“ – die angezeigte Endung ist gefälscht", "en") \
        == "“Rechnung fehlt.pdf.exe” – the displayed extension is fake"
    # the app's own words in the same texts are still translated
    assert i18n.analysis("Hop 3: 4.5 Tage Verzögerung (Warteschlange, Greylisting oder Zustellversuch)", "en") \
        .startswith("hop 3: 4.5 days delay")
    assert i18n.analysis("Absender nicht eindeutig: 2 Adressen in der Absenderzeile: fehlt@a.example, b@b.example", "en") \
        == "sender not unambiguous: 2 addresses in the sender line: fehlt@a.example, b@b.example"
    assert i18n.analysis("(ohne Namen, text/html): deklariert als text/html", "en") == "(no name, text/html): declared as text/html"


# ---------------------------------------------------------------- E8-08, E8-14
def test_one_link_one_attachment_one_hop():
    assert i18n.analysis("2 kritisch, 1 Hinweis(e) · 1 Links, 1 Anhänge", "en") == "2 critical, 1 hint · 1 link, 1 attachment"
    assert i18n.analysis("3 Hinweis(e) · 11 Links, 21 Anhänge", "en") == "3 hints · 11 links, 21 attachments"
    assert i18n.analysis("1 Hops, Gesamtdauer 3 s, 1 Auffälligkeit(en)", "en") == "1 hop, total 3 s, 1 anomaly"
    assert i18n.analysis("4 Hops, 2 Auffälligkeit(en)", "en") == "4 hops, 2 anomalies"
    assert (i18n.t("Zahl1::Schlüssel", "en"), i18n.t("Zahl::Schlüssel", "en")) == ("key", "keys")
    assert i18n.t("Zahl::Schlüssel", "de") == "Schlüssel"


# ---------------------------------------------------------------- E8-06, E8-12
def test_errors_of_checks_and_of_an_ai_provider_have_english():
    texts = ["Zertifikat nicht lesbar", "Logo zu groß", "größer als 32 KB", "Zertifikat gilt nicht für a.example",
             "nicht erreichbar: timed out", "keine Signatur (enveloped-data)", "Verfahren rsa-pss nicht prüfbar",
             "keine Wurzelzertifikate", "Zeitlimit überschritten", "Policy ungültig", "kein Schlüssel veröffentlicht",
             "KI-Anbieter meldet 529: overloaded", "Antwort der KI zu groß", "Postfach nicht gefunden",
             "keine Mails ausgewählt", "Senden ist nicht eingerichtet"]
    for text in texts:
        assert i18n.t(text, "en") != text, text
        assert not re.search(r"[äöüß]", i18n.t(text, "en")), text
    assert i18n.analysis("größer als 32 KB", "en") == "larger than 32 KB"
    # every German error of the logo check is known
    for found in re.findall(r'BimiError\("([^"]+)"\)|error="([^"]+)"', (SRC / "bimilogo.py").read_text()):
        text = found[0] or found[1]
        assert i18n.t(text, "en") != text, text


# ---------------------------------------------------------------- E8-23
def test_old_stored_texts_leave_the_app_in_todays_wording():
    old = "BIMI-Record ohne Zertifikat (Gmail/Apple zeigen dann kein Logo)"
    assert "Gmail" not in i18n.reworded(old) and "Mailprogramm des Empfängers" in i18n.reworded(old)
    assert i18n.reworded(None) is None and i18n.reworded("pass") == "pass"
    assert (SRC / "mcptools.py").read_text().count("reworded(") >= 3


# ---------------------------------------------------------------- E8-13, E8-44
def test_sign_in_page_follows_the_browser_until_somebody_is_known(two):  # noqa: F811
    fresh = TestClient(two.app, follow_redirects=False)
    en = fresh.get("/login", headers={"accept-language": "en-GB,en;q=0.9"})
    de = fresh.get("/login", headers={"accept-language": "de-DE,de;q=0.9,en;q=0.5"})
    if en.status_code == 200:       # an installation with a sign-in
        assert '<html lang="en"' in en.text and "Sign in" in en.text
        assert '<html lang="de"' in de.text and "Anmelden" in de.text


def test_answers_do_not_name_the_server_software():
    assert "server_header=False" in (SRC / "cli.py").read_text()


# ---------------------------------------------------------------- E8-10
def test_no_text_is_in_the_table_twice_with_two_meanings():
    source = (SRC / "i18n.py").read_text()
    assert len(re.findall(r"""^\s*["']Schlüssel["']: """, source, re.M)) <= 1
