from __future__ import annotations

import re
from pathlib import Path

from mailanalyzer import i18n
from mailanalyzer.actions import PURPOSE_LABELS
from mailanalyzer.analysis import indicators
from mailanalyzer import health, loginrisk, notify, secalerts
from mailanalyzer.web import app as webapp, loginweb, notifyweb

# texts of warnings, stored with the warning and translated when shown
ALERT_TEXTS = ("Abgelehnt, obwohl das Passwort stimmte.", "Passwort richtig, zweiter Faktor falsch.",
               "Mit zusätzlichem Faktor bestätigt.", "Sehr verdächtig, ohne weiteren Faktor zugelassen.",
               "Zugelassen; der Benutzer wird später gefragt.",
               "Der Benutzer sagt: Das war ich nicht. Jemand kennt das Passwort.")

# errors of the notification pages, translated when shown
NOTIFY_ERRORS = ("Dieser Browser nutzt einen Benachrichtigungsdienst, den die App nicht kennt. "
                 "Ein Admin kann ihn unter Sicherheit ergänzen.",
                 "Zu viele Geräte – entferne zuerst eines, das du nicht mehr nutzt.",
                 "Es ist noch kein Weg für Benachrichtigungen eingerichtet.",
                 "Bitte nur Hostnamen eintragen, zum Beispiel push.example.org.",
                 "Bitte eine Webhook-Adresse eintragen.", "Benutzer nicht gefunden")

from test_web_actions import ORIGIN, web  # noqa: F401  (fixture)

TEMPLATES = Path(webapp.__file__).parent / "templates"


def template_keys() -> set[str]:
    keys = set()
    for f in TEMPLATES.glob("*.html"):
        for m in re.finditer(r'_\("((?:[^"\\]|\\.)*)"\)', f.read_text()):
            keys.add(m.group(1).replace('\\"', '"'))
    return keys


def finding_titles() -> set[str]:
    src = Path(indicators.__file__).read_text()
    titles = set(re.findall(r'Finding\("(?:high|warn|info)", "\w+",\s*"([^"]+)"', src))
    titles |= {v for v in indicators.RISKY_EXT.values()}
    return titles


def test_every_ui_text_has_an_english_translation():
    needed = (template_keys() | {label for _, label in webapp.TABS} | set(webapp.TAB_HINTS.values())
              | set(webapp.EVENT_LABELS.values())
              | set(PURPOSE_LABELS.values()) | finding_titles()
              | {"Alle Posteingänge", "Auf Server gelöscht", "Alle Nachrichten", "Hochgeladen"}
              | set(loginweb.NET_LABELS.values()) | set(loginweb.OUTCOME_LABELS.values())
              | set(loginweb.FACTOR_NAMES.values()) | set(loginrisk.REASON_LABELS.values())
              | set(secalerts.KIND_TITLES.values()) | set(ALERT_TEXTS) | set(health.TEXTS.values())
              | set(notify.TEXTS) | set(notify.EVENT_TITLES.values()) | set(NOTIFY_ERRORS)
              | {x for row in notifyweb.CIRCLE_LABELS for x in row[1:]}
              | {label for _, label in notifyweb.LIGHT_LABELS + notifyweb.CONTENT_LABELS})
    missing = sorted(k for k in needed if k not in i18n.EN and i18n.t(k, "en") == k)
    assert missing == []


def test_translate_with_placeholders():
    assert i18n.t("{n} Nachrichten ausgewählt", "en", n=3) == "3 messages selected"
    assert i18n.t("Unbekannt", "en") == "Unbekannt"     # fallback to German
    assert i18n.t("Archivieren", "de") == "Archivieren"
    assert i18n.t("Ausführbarer Dateityp .exe", "en") == "Executable file type .exe"


def test_switch_ui_to_english(web):  # noqa: F811
    r = web.post("/settings", headers=ORIGIN, data={
        "language": "en", "layout": "three_column", "theme": "system", "density": "comfortable",
        "page_size": "50", "visible_tabs": ["message", "indicators", "auth"]})
    assert r.status_code == 200 and "Saved ✓" in r.text
    page = web.get("/mail?view=inbox").text
    assert '<html lang="en"' in page and "All inboxes" in page and "Alle Posteingänge" not in page
    pane = web.get("/messages/1/pane").text
    assert "Archive" in pane and "Indicators" in pane and "Archivieren" not in pane
    assert "Keyboard shortcuts" in web.get("/help").text
    r = web.post("/actions", headers=ORIGIN, json={"purpose": "flag", "items": [{"message_id": 1}]}).json()
    assert r["label"] == "Flagged"
    assert web.post("/settings", headers=ORIGIN, data={"language": "xx"}).text.count("Not saved") == 1


def test_analysis_report_follows_the_interface_language(web):  # noqa: F811
    """SR4 E4-03: the report used the stored German texts as they are."""
    from mailanalyzer.analysis import AnalysisRunner
    from mailanalyzer.config import AppConfig
    runner = AnalysisRunner(AppConfig(accounts=[]), web.app.state.factory, web.app.state.store,
                            dns_client=_NoDns())
    runner.analyze_message(1)
    web.post("/settings", headers=ORIGIN, data={
        "language": "en", "layout": "three_column", "theme": "system", "density": "comfortable",
        "page_size": "50", "visible_tabs": ["message", "indicators", "auth"]})
    report = web.get("/messages/1/report").text
    assert '<html lang="en"' in report
    for german in ("keine DKIM-Signatur", "kein DMARC-Record", "keine ARC-Kette", "Auffälligkeiten"):
        assert german not in report, german


class _NoDns:
    queries: list = []

    def txt(self, name):
        return []

    def __getattr__(self, name):
        return lambda *a, **k: []
