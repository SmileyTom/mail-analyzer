"""Review 8, package 3: messages of the mailbox form anybody can read (D8-01, D8-02)."""

from __future__ import annotations

import smtplib
import socket
import ssl

import pytest

from mailanalyzer.web import accountsweb as aw


class LoginError(Exception):
    """Stands in for the error of the IMAP library, which is told by its name."""


@pytest.mark.parametrize("exc, text", [
    (LoginError("b'LOGIN failed. Invalid login/password for user id alex@mailbox.example'"), aw.TEST_LOGIN),
    (Exception("[AUTHENTICATIONFAILED] Authentication failed."), aw.TEST_LOGIN),
    (smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted"), aw.TEST_LOGIN),
    (ConnectionRefusedError(61, "Connection refused"), aw.TEST_REACH),
    (TimeoutError("timed out"), aw.TEST_REACH),
    (socket.gaierror(8, "nodename nor servname provided, or not known"), aw.TEST_NAME),
    (ssl.SSLError(1, "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1032)"), aw.TEST_TLS),
    (ssl.SSLCertVerificationError(1, "certificate verify failed: self-signed certificate"), aw.TEST_CERT),
    (RuntimeError("something else"), aw.TEST_OTHER),
])
def test_a_failed_connection_test_says_what_is_wrong(exc, text):
    got, said = aw.test_failure(exc)
    assert got == text
    assert said and not said.startswith("b'") and len(said) <= 300     # what the server said, readable


def test_every_sentence_of_the_connection_test_has_a_translation():
    from mailanalyzer.i18n import EN
    for text in (aw.TEST_LOGIN, aw.TEST_NAME, aw.TEST_TLS, aw.TEST_CERT, aw.TEST_REACH, aw.TEST_OTHER,
                 aw.NO_SERVER, aw.NO_SMTP):
        assert text in EN, text


def test_an_unknown_provider_is_not_answered_with_the_words_of_the_code():
    from mailanalyzer.config import AccountConfig
    with pytest.raises(Exception) as err:
        AccountConfig.model_validate({"id": "alex-mailbox-example", "username": "alex@mailbox.example",
                                      "source": "app"})
    text = aw._error_text(err.value)
    assert text == aw.NO_SERVER and "preset" not in text and "alex-mailbox-example" not in text


# ------------------------------------------------------------------ package 4
def test_a_mail_of_plain_text_follows_the_dark_design_and_html_does_not():
    """F8-22: text has no colours of its own; a mail in HTML keeps its white page."""
    from mailanalyzer.web.sanitize import render_frame, render_plain
    light, dark, system = (render_plain("Hallo", theme=t) for t in ("light", "dark", "system"))
    assert "color-scheme:dark" not in light
    assert "html{color-scheme:dark}body{background:#1c1c1e" in dark and "@media" not in dark
    assert "@media (prefers-color-scheme: dark){html{color-scheme:dark}" in system
    assert "color-scheme:dark" not in render_frame("<p>Hallo</p>")
    assert "color-scheme:dark" in render_plain("https://example.org/x", go_prefix="/go?u=", theme="dark")


def test_no_emoji_stands_in_for_an_icon_in_the_pages():
    """F8-20: the pages draw the app's own icons (the printed report keeps its signs)."""
    import re
    from pathlib import Path
    root = Path(__file__).parent.parent / "src/mailanalyzer/web/templates"
    signs = re.compile("[🔒🔓📎👤🔗⛓❝⌫🔍🚦🎓☕✦✉★☆⚠]")
    found = [f"{p.name}:{n}" for p in sorted(root.glob("*.html")) if p.name != "report.html"
             for n, line in enumerate(p.read_text().splitlines(), 1) if signs.search(line)]
    assert not found, found
    sprite = (root / "_icons.html").read_text()
    used = set(re.findall(r'icon\("([a-z-]+)"', "".join(p.read_text() for p in root.glob("*.html"))))
    assert not {n for n in used - {"name"} if f'id="i-{n}"' not in sprite}        # "name": the example in a comment
