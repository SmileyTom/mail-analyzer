"""Security review 3, phase O: network, AI, MCP."""
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from mailanalyzer import assistant, netguard


class _Handler(BaseHTTPRequestHandler):
    hits: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        _Handler.hits.append((self.path, self.headers.get("Host")))
        if self.path.startswith("/internal"):
            body = b"INTERNAL-ONLY-DATA-42"
            self.send_response(200)
        elif self.path.startswith("/v1/models"):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/internal")
            body = b""
        else:
            body = b"<html>INTERNAL-ONLY-DATA-42</html>"
            self.send_response(418)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_GET


@pytest.fixture
def http_server(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _Handler.hits = []
    # the provider's name "resolves" to a public address – the test server stands in for it
    monkeypatch.setattr(netguard, "public_ip", lambda host, port: "127.0.0.1")
    monkeypatch.delenv(netguard.ALLOW_ENV, raising=False)
    yield srv.server_port
    srv.shutdown()


def test_anthropic_connects_to_checked_address_and_refuses_redirects(http_server):
    cfg = {"kind": "anthropic", "base_url": f"http://ai.example.test:{http_server}", "api_key": "k",
           "public_only": True}
    with pytest.raises(assistant.AssistantError) as err:
        assistant.list_models(cfg)
    paths = [p for p, _ in _Handler.hits]
    assert paths and all(p.startswith("/v1/models") for p in paths)     # redirect not followed
    assert _Handler.hits[0][1] == f"ai.example.test:{http_server}"          # Host stays the name
    assert "302" in str(err.value) and "INTERNAL" not in str(err.value)


def test_error_messages_carry_no_response_page(http_server):
    cfg = {"kind": "anthropic", "base_url": f"http://ai.example.test:{http_server}/other", "api_key": "k",
           "public_only": True, "model": "m"}
    with pytest.raises(assistant.AssistantError) as err:
        assistant.complete(cfg, "s", "p")
    assert "418" in str(err.value) and "INTERNAL" not in str(err.value)
    cfg = {"kind": "custom", "base_url": f"http://ai.example.test:{http_server}/other", "model": "m",
           "public_only": True}
    with pytest.raises(assistant.AssistantError) as err:
        assistant.list_models(cfg)
    assert "INTERNAL" not in str(err.value)


def test_api_detail_keeps_provider_messages():
    assert assistant._api_detail({"error": {"message": "model not found"}}) == "model not found"
    assert assistant._api_detail({"error": "bad key"}) == "bad key"
    assert assistant._api_detail("<html>x</html>") == ""


# ------------------------------------------------------------ R3-10 host check
from test_setup import make_client  # noqa: E402,F401


def _installed(make_client, tmp_path, base_url):
    from mailanalyzer.config import AccountConfig, AppConfig
    cfg = AppConfig(data_dir=str(tmp_path), accounts=[AccountConfig(
        id="x", preset="gmx", username="x@gmx.net", password_env="X")])
    return make_client(base_url=base_url, config=cfg)


def test_without_login_only_known_names_get_an_answer(make_client, tmp_path, monkeypatch):
    monkeypatch.delenv("MA_ALLOWED_HOSTS", raising=False)
    assert _installed(make_client, tmp_path, "http://localhost:8080").get("/").status_code == 200
    r = _installed(make_client, tmp_path, "http://rebind.attacker.example").get("/")
    assert r.status_code == 400 and "MA_ALLOWED_HOSTS" in r.text
    assert _installed(make_client, tmp_path, "http://rebind.attacker.example").get("/healthz").status_code == 200
    monkeypatch.setenv("MA_ALLOWED_HOSTS", "nas.home.example, 192.168.1.10")
    assert _installed(make_client, tmp_path, "http://nas.home.example:8080").get("/").status_code == 200
    assert _installed(make_client, tmp_path, "http://192.168.1.10:8080").get("/").status_code == 200


def test_with_login_the_name_does_not_matter(make_client, tmp_path, monkeypatch):
    from mailanalyzer import auth
    monkeypatch.delenv("MA_ALLOWED_HOSTS", raising=False)
    c = _installed(make_client, tmp_path, "http://mail.example.org")
    with c.app.state.factory() as s:
        auth.save_settings(s, auth.AuthSettings(level="password"))
        s.commit()
    r = c.get("/", follow_redirects=False)
    assert r.status_code in (302, 303, 401) and r.status_code != 400


# ------------------------------------------------------------ R3-18 search below level "body"
from test_mcp import call, server, set_mcp  # noqa: E402,F401


def test_search_below_body_level_does_not_look_into_the_text(server, factory):
    set_mcp(factory, level="meta")
    assert call(server, "search_messages", query="bestätigen")["structuredContent"]["total"] == 0
    assert call(server, "search_messages", query="bestätigen", order="relevance")["structuredContent"]["total"] == 0
    assert call(server, "search_messages", query="PayPal")["structuredContent"]["total"] == 1
    set_mcp(factory, level="headers")
    assert call(server, "search_messages", query="bestätigen")["structuredContent"]["total"] == 0
    set_mcp(factory, level="body")
    assert call(server, "search_messages", query="bestätigen")["structuredContent"]["total"] == 1


# ------------------------------------------------------------ R3-27 MCP batches
def test_mcp_batch_is_limited_and_every_entry_counts(server, factory):
    from mailanalyzer.mcpserver import MAX_BATCH
    from mailanalyzer.web import mcpweb
    set_mcp(factory, level="meta")
    ping = {"jsonrpc": "2.0", "method": "ping"}
    too_big = server.handle([{**ping, "id": i} for i in range(MAX_BATCH + 1)])
    assert too_big["error"]["code"] == -32600
    nested = server.handle([[{**ping, "id": 1}], {**ping, "id": 2}])
    assert nested[0]["error"]["code"] == -32600 and nested[1]["result"] == {}
    mcpweb._calls.clear()
    assert mcpweb._rate_ok(4711, mcpweb.RATE_PER_MINUTE - 5)
    assert not mcpweb._rate_ok(4711, 6)
    assert mcpweb._rate_ok(4711, 5) and not mcpweb._rate_ok(4711)
    mcpweb._calls.clear()


# ------------------------------------------------------------ R3-19 daily limit
def test_parallel_ai_requests_respect_the_daily_limit(factory):
    from concurrent.futures import ThreadPoolExecutor

    from mailanalyzer.models import AiProvider, AiUsage
    from mailanalyzer.web import assistantweb
    with factory() as s:
        p = AiProvider(kind="ollama", name="x", model="m", base_url="http://x")
        s.add(p)
        assistantweb.set_user_value(s, assistantweb.LIMITS, {"per_day": 3})
        s.commit()
        pid = p.id

    def one(_):
        try:
            assistantweb.reserve_request(factory, pid, 1, False)
            return True
        except assistantweb.AssistantError:
            return False

    with ThreadPoolExecutor(8) as pool:
        ok = list(pool.map(one, range(12)))
    assert ok.count(True) == 3
    with factory() as s:
        assert s.get(AiUsage, (assistantweb._today(), pid, 1)).requests == 3


# ------------------------------------------------------------ R3-26 pseudonyms
def test_pseudonyms_cover_unicode_addresses_and_display_names():
    p = assistant.Pseudonymizer()
    p.learn_names({"messages": [{"from": "jörg@müller.example", "from_name": "Jörg Müller"}],
                   "contact_info": {"name": "Mia Schön", "expected": "x"}, "tag": {"name": "Rechnungen"}})
    text = p.mask('{"from": "jörg@müller.example", "headers": "From: Jörg Müller <jörg@müller.example>", '
                  '"to": "mia@例え.テスト", "contact": "Mia Schön", "tag": "Rechnungen"}')
    assert "jörg" not in text.lower() and "Müller" not in text and "Mia" not in text and "mia@" not in text
    assert "@müller.example" in text and "Rechnungen" in text       # domains and tags stay
    assert p.unmask("Person 1 schrieb von p1@müller.example") == "Jörg Müller schrieb von jörg@müller.example"
