"""Stylesheets and scripts: kept by the browser, but never an outdated one."""

from __future__ import annotations

import re

from mailanalyzer.web import assets

from test_web import client  # noqa: F401  (fixture)


def _keep(r) -> bool:
    return r.headers["cache-control"] == assets.KEEP


def test_every_file_of_a_page_has_the_address_of_its_content(client):  # noqa: F811
    pages = [client.get(p).text for p in ("/mail", "/settings", "/help")]
    urls = {u for page in pages for u in re.findall(r'(?:href|src)="(/static/[^"]+)"', page)}
    assert {u.split("?")[0] for u in urls} >= {"/static/app.css", "/static/app.js", "/static/dialog.js",
                                               "/static/early.js", "/static/help.js"}
    for u in urls:
        r = client.get(u)
        assert r.status_code == 200 and _keep(r), u
        again = client.get(u, headers={"If-None-Match": r.headers["etag"]})
        assert again.status_code == 304 and _keep(again)


def test_other_addresses_are_not_kept(client):  # noqa: F811
    good = assets.checksum("app.js")
    for query in ("", "?v=", "?v=1.10.0", "?v=" + "0" * 12, f"?v={good}&v=x"):
        r = client.get("/static/app.js" + query)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store", query
    r = client.get(f"/static/fehlt.js?v={good}")
    assert r.status_code == 404 and r.headers["cache-control"] == "no-store"
    assert client.get("/mail").headers["cache-control"] == "no-store"          # pages with mail: never stored


def test_a_changed_file_gets_a_new_address(tmp_path, monkeypatch):
    monkeypatch.setattr(assets, "STATIC", tmp_path)
    (tmp_path / "a.js").write_text("eins")
    before = assets.static_url("a.js")
    (tmp_path / "a.js").write_text("zwei!")
    assert assets.static_url("a.js") != before
