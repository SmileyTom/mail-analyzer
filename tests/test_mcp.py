from __future__ import annotations

import io
import json
import re

import pytest
from fastapi.testclient import TestClient

from mailanalyzer.config import AppConfig
from mailanalyzer.mcpserver import McpServer
from mailanalyzer.mcptools import SETTING, save_settings, settings as mcp_settings
from mailanalyzer.models import Setting

from test_contacts import mail

ORIGIN = {"origin": "http://testserver"}


def rpc(method, params=None, mid=1):
    return {"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}}


def set_mcp(factory, enabled=True, level="meta", allow_tags=False):
    with factory() as s:
        save_settings(s, enabled, level, allow_tags, system=True)
        s.commit()


@pytest.fixture
def server(factory, store, tmp_path):
    cfg = AppConfig(data_dir=str(tmp_path))
    with factory() as s:
        mail(s, store=store)
        phish = mail(s, addr="paypal@phish.example", dmarc="fail", dkim=(), name="PayPal Service", store=store)
        phish.body_text = "Hallo, bitte bestätigen Sie Ihr Konto"
        s.commit()
    return McpServer(factory, lambda: cfg, store, base_url="http://localhost:8080")


def call(server, name, **args):
    r = server.handle(rpc("tools/call", {"name": name, "arguments": args}))
    return r["result"]


def test_handshake_and_catalogue(server):
    init = server.handle(rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                            "clientInfo": {"name": "t", "version": "1"}}))
    assert init["result"]["protocolVersion"] == "2025-06-18"
    assert init["result"]["capabilities"] == {"tools": {"listChanged": False}}
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    tools = server.handle(rpc("tools/list"))["result"]["tools"]
    names = {t["name"] for t in tools}
    assert {"search_messages", "get_message", "stats", "domain_report", "list_contacts"} <= names
    assert all(t["annotations"]["readOnlyHint"] for t in tools)
    assert server.handle(rpc("nope"))["error"]["code"] == -32601


def test_tools_respect_switch_and_levels(server, factory):
    off = call(server, "search_messages", query="")
    assert off["isError"] and "switched off" in off["content"][0]["text"]
    set_mcp(factory, level="meta")
    res = call(server, "search_messages", query="dmarc:fail")
    data = res["structuredContent"]
    assert data["total"] == 1 and data["messages"][0]["from"] == "paypal@phish.example"
    assert data["messages"][0]["link"].startswith("http://localhost:8080/mail?")
    mid = data["messages"][0]["id"]
    msg = call(server, "get_message", id=mid)["structuredContent"]
    assert msg["assessment"]["level"] == "red" and "body_text" not in msg
    denied = call(server, "get_message", id=mid, include_body=True)
    assert denied["isError"] and "not enabled" in denied["content"][0]["text"]
    assert call(server, "get_raw_message", id=mid)["isError"]

    set_mcp(factory, level="full")
    full = call(server, "get_message", id=mid, include_headers=True, include_body=True)["structuredContent"]
    assert "From: PayPal Service" in full["headers"] and "Hallo" in full["body_text"]
    assert "untrusted" in full["_note"]
    raw = call(server, "get_raw_message", id=mid)["structuredContent"]
    assert raw["eml"].startswith("From:")
    assert call(server, "get_message", id=99999)["isError"]


def test_other_tools(server, factory):
    set_mcp(factory)
    rep = call(server, "domain_report", domain="example.org")["structuredContent"]
    assert rep["messages"] == 1 and rep["dmarc_results"] == {"pass": 1}
    assert call(server, "domain_report", domain="not a domain")["isError"]
    assert "mailboxes" in call(server, "list_mailboxes")["structuredContent"]
    assert call(server, "list_contacts")["structuredContent"] == {"contacts": []}
    st = call(server, "stats", days=30)["structuredContent"]
    assert "traffic_light" in st and "top_sender_domains" in st
    from mailanalyzer.models import McpCall
    with factory() as s:
        logged = [(c.tool, c.status) for c in s.query(McpCall).order_by(McpCall.id)]
    assert ("domain_report", "ok") in logged and ("domain_report", "error") in logged


def test_stdio_command(factory, tmp_path, monkeypatch, capsys):
    set_mcp(factory)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setenv("MA_CONFIG", str(tmp_path / "missing.yaml"))
    monkeypatch.setenv("MA_DATA_DIR", str(tmp_path))
    lines = [json.dumps(rpc("ping")), "not json", json.dumps({"jsonrpc": "2.0", "method": "notifications/x"}),
             json.dumps(rpc("tools/call", {"name": "list_contacts", "arguments": {}}, mid=2))]
    monkeypatch.setattr("sys.stdin", io.StringIO("\n".join(lines) + "\n"))
    from mailanalyzer.cli import main
    main(["mcp"])
    out = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert out[0] == {"jsonrpc": "2.0", "id": 1, "result": {}}
    assert out[1]["error"]["code"] == -32700
    assert out[2]["id"] == 2 and out[2]["result"]["structuredContent"] == {"contacts": []}
    assert len(out) == 3


@pytest.fixture
def client(tmp_path, monkeypatch, factory, store):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    webapp._failures.clear()
    with TestClient(webapp.app) as c:
        yield c


def test_http_endpoint_with_access_key(client):
    page = client.post("/settings/ai", headers=ORIGIN, data={"enabled": "on", "level": "meta"}, follow_redirects=True)
    assert "MCP-Zugriff erlauben" in page.text
    created = client.post("/settings/ai/tokens", headers=ORIGIN, data={"name": "Claude Desktop"}).text
    token = re.search(r'<code class="token">(ma_[^<]+)</code>', created).group(1)
    # no key, wrong key, foreign origin
    assert client.post("/mcp", json=rpc("ping")).status_code == 401
    assert client.post("/mcp", json=rpc("ping"), headers={"authorization": "Bearer ma_wrong"}).status_code == 401
    auth = {"authorization": f"Bearer {token}"}
    assert client.post("/mcp", json=rpc("ping"), headers={**auth, "origin": "http://evil.example"}).status_code == 403
    r = client.post("/mcp", json=rpc("tools/list"), headers=auth)
    assert r.status_code == 200 and r.json()["result"]["tools"]
    assert client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                       headers=auth).status_code == 202
    assert client.get("/mcp", headers=auth).status_code == 405
    res = client.post("/mcp", json=rpc("tools/call", {"name": "search_messages", "arguments": {}}), headers=auth).json()
    assert res["result"]["isError"] is False
    page = client.get("/settings/ai").text
    assert "Claude Desktop" in page and "search_messages" in page and token not in page   # shown only once
    from mailanalyzer.models import ApiToken
    with client.app.state.factory() as s:
        assert s.query(ApiToken).one().last_used_at is not None
    tid = re.search(r'/settings/ai/tokens/(\d+)/revoke', page).group(1)
    client.post(f"/settings/ai/tokens/{tid}/revoke", headers=ORIGIN)
    r = client.post("/mcp", json=rpc("ping"), headers=auth)
    assert r.status_code == 401 and r.json()["error"] == "access key revoked"
    # a client that keeps using its old key is not locked out like a guesser
    for _ in range(15):
        assert client.post("/mcp", json=rpc("ping"), headers=auth).status_code == 401


def test_tagging_only_when_allowed(server, factory):
    set_mcp(factory)
    names = {t["name"] for t in server.handle(rpc("tools/list"))["result"]["tools"]}
    assert "add_tag" not in names
    mid = call(server, "search_messages", query="dmarc:fail")["structuredContent"]["messages"][0]["id"]
    denied = call(server, "add_tag", id=mid, tag="Phishing")
    assert denied["isError"] and "not allowed" in denied["content"][0]["text"]

    set_mcp(factory, level=mcp_settings_level(factory), allow_tags=True)
    tools = server.handle(rpc("tools/list"))["result"]["tools"]
    assert {"add_tag", "remove_tag", "list_tags"} <= {t["name"] for t in tools}
    assert next(t for t in tools if t["name"] == "add_tag")["annotations"]["readOnlyHint"] is False
    r = call(server, "add_tag", id=[mid], tag="Phishing")["structuredContent"]
    assert r == {"tag": "Phishing", "messages": [mid], "added": 1}
    assert call(server, "search_messages", query='tag:"phishing"')["structuredContent"]["total"] == 1
    assert call(server, "list_tags")["structuredContent"] == {"tags": [{"name": "Phishing", "messages": 1}]}
    assert call(server, "add_tag", id=99999, tag="x")["isError"]
    assert call(server, "remove_tag", id=mid, tag="phishing")["structuredContent"]["removed"] == 1
    assert call(server, "list_tags")["structuredContent"] == {"tags": []}        # unused tag gone
    from mailanalyzer.models import McpCall
    with factory() as s:
        assert ("add_tag", "ok") in [(c.tool, c.status) for c in s.query(McpCall)]


def test_settings_page_saves_tag_permission(client):
    client.post("/settings/ai", headers=ORIGIN, data={"enabled": "on", "level": "meta", "allow_tags": "on"})
    with client.app.state.factory() as s:
        assert mcp_settings(s)["allow_tags"] is True and mcp_settings(s)["enabled"] is True
    assert 'name="allow_tags" checked' in client.get("/settings/ai").text


def mcp_settings_level(factory) -> str:
    with factory() as s:
        return mcp_settings(s)["level"]


def test_wrong_keys_do_not_lock_out_a_valid_key(client):
    client.post("/settings/ai", headers=ORIGIN, data={"enabled": "on", "level": "meta"})
    created = client.post("/settings/ai/tokens", headers=ORIGIN, data={"name": "Desktop"}).text
    token = re.search(r'<code class="token">(ma_[^<]+)</code>', created).group(1)
    for i in range(12):
        client.post("/mcp", json=rpc("ping"), headers={"authorization": f"Bearer ma_wrong{i}"})
    assert client.post("/mcp", json=rpc("ping"), headers={"authorization": "Bearer ma_wrong"}).status_code == 429
    assert client.post("/mcp", json=rpc("ping"), headers={"authorization": f"Bearer {token}"}).status_code == 200
