"""Questions and hints come from the app's own dialog (dialog.js), never from the browser."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from mailanalyzer import i18n

from test_tag_filter import web  # noqa: F401  (fixture)

WEB = Path(i18n.__file__).parent / "web"
PAGES = sorted((WEB / "templates").glob("*.html"))
NATIVE = re.compile(r"(?<![\w.$])(?:window\s*\.\s*|self\s*\.\s*|globalThis\s*\.\s*)?(?:alert|confirm|prompt)\s*\(")


def _tags():
    """(file, opening tag) of every form and link that asks first."""
    jinja = r"\{\{.*?\}\}|\{%.*?%\}"
    for p in PAGES:
        for m in re.finditer(rf"<(?:form|a)\b(?:{jinja}|[^>])*>", p.read_text(), re.S):
            if "data-confirm" in m.group(0) or "ask-confirm" in m.group(0):
                yield p.name, m.group(0)


def test_pattern_finds_browser_dialogs():
    for bad in ("window.confirm(x)", "if (!confirm(x))", "alert (1)", "x = window.prompt(1)"):
        assert NATIVE.search(bad), bad
    for good in ("window.maAsk(x)", "auth.confirm(x)", "askConfirm(x)", "form.ask-confirm"):
        assert not NATIVE.search(good), good


@pytest.mark.parametrize("path", sorted((WEB / "static").glob("*.js")), ids=lambda p: p.name)
def test_no_browser_dialogs_in_scripts(path):
    code = re.sub(r"^\s*//.*$", "", path.read_text(), flags=re.M)
    assert not NATIVE.findall(code)


def test_every_question_is_wired_up():
    tags = list(_tags())
    assert len(tags) == 48
    for name, tag in tags:
        assert "data-confirm=" in tag, (name, tag)
        if tag.startswith("<form"):
            assert "ask-confirm" in tag, (name, tag)      # else it would act without asking
        else:
            assert "data-confirm-ok=" in tag, (name, tag)  # a link has no button text to take over


def test_questions_have_a_short_title_in_both_languages():
    for name, tag in _tags():
        text = re.search(r'data-confirm="\{\{ _\("(.*?)"\) \}\}(\??)(?:\{% if .*?\{% endif %\})?"', tag, re.S)
        assert text, (name, tag)
        for shown in (text.group(1), i18n.EN[text.group(1)]):
            title = (shown + text.group(2)).partition("?")
            assert title[1] and len(title[0]) <= 75, (name, shown)


@pytest.mark.parametrize("path", ["/mail", "/settings", "/contacts", "/status", "/help"])
def test_dialog_is_on_every_page_once(web, path):
    page = web.get(path).text
    assert page.count('<dialog class="fm-dialog"') == 1
    assert page.index("/static/dialog.js") < page.index("/static/app.js")


def test_delete_button_knows_the_name(web):
    web.post("/searches", headers={"origin": "http://testserver"}, json={"name": 'A "b"', "query": "x"})
    page = web.get("/mail").text
    assert re.search(r'class="del-search" data-id="\d+" data-name="A &#34;b&#34;"', page)
