"""Every text a script of the app shows has an English translation in that script."""

from __future__ import annotations

import re

import pytest

from mailanalyzer.web.assets import STATIC

STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')


def shown_texts(script: str) -> set[str]:
    """The string literals inside T(…), also in T(a ? "x" : "y")."""
    out = set()
    for m in re.finditer(r"(?<![\w.])T\(", script):
        depth, i = 1, m.end()
        while depth and i < len(script):
            if script[i] == '"':
                s = STRING.match(script, i)
                before = script[:i].rstrip()
                if depth == 1 and before[-1] in "(?:|" and before[-3:] != "===":
                    out.add(s[1])
                i = s.end()
                continue
            depth += {"(": 1, ")": -1}.get(script[i], 0)
            i += 1
    return out


@pytest.mark.parametrize("name", ["app.js", "compose.js"])
def test_every_text_of_a_script_is_translated(name):
    script = (STATIC / name).read_text(encoding="utf-8")
    start = script.index("const EN = {")
    known = set(re.findall(r'"((?:[^"\\]|\\.)*)":\s*"', script[start:script.index("\n  };", start)]))
    assert len(known) > 20
    assert sorted(shown_texts(script) - known - {"OK"}) == []
