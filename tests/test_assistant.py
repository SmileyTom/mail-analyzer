from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from mailanalyzer import assistant as asst
from mailanalyzer.config import AppConfig
from mailanalyzer.mcptools import Tools

from test_contacts import mail

# these functions run inside a web request (for a user) in the app
pytestmark = pytest.mark.usefixtures("as_admin")

ORIGIN = {"origin": "http://testserver"}


@pytest.fixture
def tools(factory, store, tmp_path):
    with factory() as s:
        mail(s, store=store)
        phish = mail(s, addr="paypal@phish.example", dmarc="fail", dkim=(), name="PayPal Service", store=store)
        s.commit()
        pid = phish.id
    t = Tools(factory, AppConfig(data_dir=str(tmp_path)), store, "meta", "http://localhost:8080")
    t.phish_id = pid
    return t


# ------------------------------------------------------------- Anthropic
class FakeAnthropic:
    def __init__(self, script):
        self.script = list(script)
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.requests.append(kw)
        return self.script.pop(0)


def block(**kw):
    return SimpleNamespace(**kw)


def test_anthropic_tool_loop(tools, monkeypatch):
    pid = tools.phish_id
    fake = FakeAnthropic([
        SimpleNamespace(stop_reason="tool_use", content=[
            block(type="text", text="Ich suche."),
            block(type="tool_use", id="tu1", name="search_messages", input={"query": "dmarc:fail"})]),
        SimpleNamespace(stop_reason="end_turn", content=[
            block(type="text", text=f"Eine Mail gab sich als PayPal aus: [#{pid}]. Erfunden: [#999999]")]),
    ])
    monkeypatch.setattr(asst, "_anthropic_client", lambda base, key, *_: fake)
    calls = []
    ans = asst.ask({"kind": "anthropic", "model": "claude-opus-5-5", "api_key": "k"}, "Phishing?", tools,
                   on_call=lambda *a: calls.append(a[0]))
    assert ans.message_ids == [pid]                       # invented ids are dropped
    assert ans.tool_calls == 1 and calls == ["search_messages"]
    first, second = fake.requests
    assert first["model"] == "claude-opus-5-5" and first["output_config"] == {"effort": "medium"}
    assert first["fallbacks"] == "default" and first["betas"] == ["server-side-fallback-2026-07-01"]
    assert "tool_choice" not in first and "thinking" not in first
    assert {t["name"] for t in first["tools"]} >= {"search_messages", "get_message"}
    result = second["messages"][-1]["content"][0]
    assert result["type"] == "tool_result" and result["tool_use_id"] == "tu1" and not result["is_error"]
    assert json.loads(result["content"])["total"] == 1
    # other models: no fallback parameter
    fake2 = FakeAnthropic([SimpleNamespace(stop_reason="end_turn", content=[block(type="text", text="ok")])])
    monkeypatch.setattr(asst, "_anthropic_client", lambda base, key, *_: fake2)
    asst.ask({"kind": "anthropic", "model": "claude-haiku-4-5", "api_key": "k"}, "hi", tools)
    assert "fallbacks" not in fake2.requests[0] and "output_config" not in fake2.requests[0]


def test_anthropic_refusal(tools, monkeypatch):
    fake = FakeAnthropic([SimpleNamespace(stop_reason="refusal", content=[])])
    monkeypatch.setattr(asst, "_anthropic_client", lambda base, key, *_: fake)
    ans = asst.ask({"kind": "anthropic", "model": "claude-opus-5-5", "api_key": "k"}, "x", tools)
    assert ans.refused and "abgelehnt" in ans.text


def test_level_limits_what_the_model_gets(tools, monkeypatch):
    fake = FakeAnthropic([
        SimpleNamespace(stop_reason="tool_use", content=[block(type="tool_use", id="t", name="get_message",
                                                               input={"id": tools.phish_id, "include_body": True})]),
        SimpleNamespace(stop_reason="end_turn", content=[block(type="text", text="ok")])])
    monkeypatch.setattr(asst, "_anthropic_client", lambda base, key, *_: fake)
    asst.ask({"kind": "anthropic", "model": "claude-opus-5-5"}, "x", tools)
    res = fake.requests[1]["messages"][-1]["content"][0]
    assert res["is_error"] and "not enabled" in res["content"]


# ------------------------------------------------------ OpenAI-compatible
def test_openai_compatible_loop(tools, monkeypatch):
    pid = tools.phish_id
    replies = [
        {"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "search_messages",
                                                          "arguments": json.dumps({"query": "dmarc:fail"})}}]}}]},
        {"choices": [{"message": {"content": f"Gefunden: #{pid}"}}]},
    ]
    sent = []

    def fake_http(method, url, headers, body=None):
        sent.append((method, url, headers, body))
        return replies.pop(0)

    monkeypatch.setattr(asst, "_http", fake_http)
    ans = asst.ask({"kind": "ollama", "base_url": "http://host.docker.internal:11434/v1", "model": "qwen"},
                   "Phishing?", tools)
    assert ans.message_ids == [pid]
    assert sent[0][1] == "http://host.docker.internal:11434/v1/chat/completions" and "Authorization" not in sent[0][2]
    assert sent[1][3]["messages"][-1]["role"] == "tool" and sent[1][3]["messages"][-1]["tool_call_id"] == "c1"


def test_gemini_loop(tools, monkeypatch):
    replies = [
        {"candidates": [{"content": {"role": "model", "parts": [
            {"functionCall": {"name": "stats", "args": {"days": 30}}}]}}]},
        {"candidates": [{"content": {"role": "model", "parts": [{"text": "Alles ruhig."}]}}]},
    ]
    sent = []
    monkeypatch.setattr(asst, "_http", lambda m, u, h, b=None: (sent.append((u, h, b)), replies.pop(0))[1])
    ans = asst.ask({"kind": "gemini", "model": "gemini-x", "api_key": "g"}, "Lage?", tools)
    assert ans.text == "Alles ruhig."
    url, headers, body = sent[0]
    assert url.endswith("/models/gemini-x:generateContent") and headers == {"x-goog-api-key": "g"}
    assert "key=" not in url                               # key never in the URL
    decl = body["tools"][0]["functionDeclarations"][0]
    assert "default" not in json.dumps(decl["parameters"])
    assert "functionResponse" in sent[1][2]["contents"][-1]["parts"][0]


# ------------------------------------------------------------------- web
@pytest.fixture
def client(tmp_path, monkeypatch, factory, store):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    from mailanalyzer.web import app as webapp
    webapp.app.state.config = AppConfig(data_dir=str(tmp_path))
    with TestClient(webapp.app) as c:
        yield c


def test_provider_setup_and_assistant_page(client, monkeypatch):
    assert "Noch kein KI-Anbieter" in client.get("/assistant").text
    assert "/assistant" not in client.get("/settings/ai").text.split("</header>")[0]
    r = client.post("/settings/ai/providers", headers=ORIGIN, follow_redirects=False,
                    data={"kind": "anthropic", "api_key": "sk-test-123", "level": "meta", "model": ""})
    assert r.status_code == 303
    page = client.get("/settings/ai").text
    assert "claude-opus-5-5" in page and "sk-test-123" not in page and "✓ aktiv" in page
    from mailanalyzer.models import AiProvider
    with client.app.state.factory() as s:
        p = s.scalars(__import__("sqlalchemy").select(AiProvider)).one()
        assert p.api_key and "sk-test-123" not in p.api_key      # stored encrypted

    seen = {}

    def fake_list(cfg):
        seen.update(cfg)
        return ["claude-opus-5-5", "claude-sonnet-5-5"]

    monkeypatch.setattr("mailanalyzer.web.assistantweb.list_models", fake_list)
    t = client.post("/settings/ai/providers/test", headers=ORIGIN, data={"kind": "anthropic", "id": str(p.id)}).json()
    assert t == {"ok": True, "models": ["claude-opus-5-5", "claude-sonnet-5-5"]} and seen["api_key"] == "sk-test-123"

    def fake_ask(cfg, question, tools, on_call):
        assert cfg["api_key"] == "sk-test-123" and tools.level == "meta"
        on_call("search_messages", {"query": "x"}, "ok", 0, 0.0, None)
        return asst.Answer(text="Keine Treffer.", message_ids=[], tool_calls=1)

    monkeypatch.setattr("mailanalyzer.web.assistantweb.ask", fake_ask)
    out = client.post("/assistant", headers=ORIGIN, data={"question": "Phishing?"}).text
    assert "Keine Treffer." in out and 'href="/assistant"' in out
    assert "Assistent · Anthropic" in client.get("/settings/ai").text            # logged
    client.post(f"/settings/ai/providers/{p.id}/delete", headers=ORIGIN)
    assert "Noch kein KI-Anbieter" in client.get("/assistant").text


# ------------------------------------------------- stage 4-6 building blocks
def test_pseudonymizer_masks_local_parts_and_restores(tools, monkeypatch):
    p = asst.Pseudonymizer()
    masked = p.mask("Von Anna.Berg@example.org an tom@x.de, nochmal anna.berg@example.org")
    assert masked == "Von p1@example.org an p2@x.de, nochmal p1@example.org"
    assert p.unmask("Schreib p1@example.org") == "Schreib anna.berg@example.org"
    # in the tool loop: results masked for the model, arguments unmasked for the archive
    fake = FakeAnthropic([
        SimpleNamespace(stop_reason="tool_use", content=[block(type="tool_use", id="a", name="search_messages",
                                                               input={"query": "dmarc:fail"})]),
        SimpleNamespace(stop_reason="tool_use", content=[block(type="tool_use", id="b", name="search_messages",
                                                               input={"query": "from:p1@phish.example"})]),
        SimpleNamespace(stop_reason="end_turn", content=[block(type="text", text="Absender p1@phish.example")]),
    ])
    monkeypatch.setattr(asst, "_anthropic_client", lambda base, key, *_: fake)
    ans = asst.ask({"kind": "anthropic", "model": "claude-opus-5-5", "pseudonymize": True}, "x", tools)
    first_result = fake.requests[1]["messages"][-1]["content"][0]["content"]
    assert "paypal@phish.example" not in first_result and "p1@phish.example" in first_result
    second_result = json.loads(fake.requests[2]["messages"][-1]["content"][0]["content"])
    assert second_result["total"] == 1                       # the real address was searched
    assert ans.text == "Absender paypal@phish.example"


def test_complete_and_meter_for_each_kind(monkeypatch):
    counted = []
    meter = asst.Meter(check=lambda: None, add=lambda i, o: counted.append((i, o)))
    fake = FakeAnthropic([SimpleNamespace(stop_reason="end_turn", content=[block(type="text", text=" Hallo ")])])
    monkeypatch.setattr(asst, "_anthropic_client", lambda base, key, *_: fake)
    assert asst.complete({"kind": "anthropic", "model": "claude-opus-5-5", "meter": meter}, "sys", "p") == "Hallo"
    assert "tools" not in fake.requests[0] and fake.requests[0]["system"] == "sys"
    monkeypatch.setattr(asst, "_http", lambda m, u, h, b=None: {"choices": [{"message": {"content": "ok"}}]})
    assert asst.complete({"kind": "mistral", "base_url": "https://api.mistral.ai/v1", "model": "m", "meter": meter},
                         "s", "p") == "ok"
    monkeypatch.setattr(asst, "_http", lambda m, u, h, b=None: {"candidates": [{"content": {"parts": [{"text": "g"}]}}]})
    assert asst.complete({"kind": "gemini", "model": "g", "meter": meter}, "s", "p") == "g"
    assert len(counted) == 3

    def full():
        raise asst.AssistantError("Tageslimit erreicht")
    with pytest.raises(asst.AssistantError, match="Tageslimit"):
        asst.complete({"kind": "mistral", "base_url": "x", "model": "m", "meter": asst.Meter(check=full)}, "s", "p")


def test_reply_help_opinion_and_limit(client, monkeypatch, store):
    from mailanalyzer.models import Account, AiUsage, Draft, Message
    from mailanalyzer.verdict import level_for_list
    factory = client.app.state.factory
    with factory() as s:
        s.add(Account(id="test", name="test", host="", username="me@example.net"))   # the admin's
        s.commit()
    client.post("/settings/ai/providers", headers=ORIGIN,
                data={"kind": "ollama", "level": "meta", "model": "llama", "pseudonymize": "on"})
    with factory() as s:
        m = mail(s, store=client.app.state.store)
        m.body_text = "Hallo, kommst du am Freitag?"
        d = Draft(account_id="test", identity="me@example.net", mode="reply", ref_message_id=m.id, subject="Re: x",
                  body="ja klar\n\n> Hallo, kommst du am Freitag?")
        s.add(d)
        s.commit()
        mid, did = m.id, d.id
        assert level_for_list(m) == "green"
    prompts = []

    def fake_complete(cfg, system, prompt, max_tokens=4000, learn=None):
        prompts.append((cfg, prompt))
        cfg["meter"].check()
        cfg["meter"].add(10, 5)
        if "security analyst" in system:
            return 'Meine Antwort: {"verdict": "caution", "summary": "Druck und Zahlung.", "reasons": ["Eile"]}'
        return "Ja, ich komme gern!"

    monkeypatch.setattr("mailanalyzer.assistant.complete", fake_complete)
    r = client.post(f"/compose/{did}/ai", headers=ORIGIN, json={"action": "reply_friendly", "text": "ja klar"}).json()
    assert r == {"ok": True, "text": "Ja, ich komme gern!"}
    cfg, prompt = prompts[-1]
    assert cfg["pseudonymize"] is True and "ja klar" in prompt
    assert "kommst du am Freitag" not in prompt and "Text not shared" in prompt     # level meta: no mail text
    assert client.post(f"/compose/{did}/ai", headers=ORIGIN, json={"action": "shorten", "text": ""}).json()["ok"] is False

    op = client.post(f"/messages/{mid}/ai-opinion", headers=ORIGIN, json={}).json()
    assert op["ok"] and op["verdict"] == "caution" and op["reasons"] == ["Eile"]
    with factory() as s:
        m = s.get(Message, mid)
        assert m.ai_verdict == "caution" and level_for_list(m) == "yellow"        # never greener, here more careful
        assert s.query(AiUsage).one().requests == 2
    pane = client.get(f"/messages/{mid}/pane").text
    assert "Einschätzung der KI" in pane and "Druck und Zahlung." in pane

    client.post("/settings/ai/limits", headers=ORIGIN, data={"per_day": "2"})
    r = client.post(f"/compose/{did}/ai", headers=ORIGIN, json={"action": "proofread", "text": "ja klar"}).json()
    assert r["ok"] is False and "Tageslimit" in r["error"]
    page = client.get("/settings/ai").text
    assert 'name="per_day" min="0" max="100000" value="2"' in page and "2 Anfragen" in page


def test_openai_token_limit_parameter(monkeypatch):
    sent = []

    def fake_http(method, url, headers, body=None):
        sent.append(dict(body))
        if "max_tokens" in body:
            raise asst.AssistantError("HTTP 400: Unsupported parameter: 'max_tokens' is not supported with this "
                                      "model. Use 'max_completion_tokens' instead.")
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(asst, "_http", fake_http)
    # a compatible server that wants the new name: switches once
    assert asst.complete({"kind": "compatible", "base_url": "https://gw.example/v1", "model": "m"}, "s", "p") == "ok"
    assert "max_tokens" in sent[0] and "max_completion_tokens" in sent[1] and len(sent) == 2



def test_openai_uses_responses_api(tools, monkeypatch):
    pid = tools.phish_id
    replies = [
        {"id": "resp_1", "status": "completed", "output": [
            {"type": "reasoning", "id": "rs_1", "summary": []},
            {"type": "function_call", "call_id": "call_1", "name": "search_messages",
             "arguments": json.dumps({"query": "dmarc:fail"})}]},
        {"id": "resp_2", "status": "completed", "output": [
            {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": f"Gefunden: #{pid}"}]}]},
    ]
    sent = []
    monkeypatch.setattr(asst, "_http", lambda m, u, h, b=None: (sent.append((u, b)), replies.pop(0))[1])
    ans = asst.ask({"kind": "openai", "base_url": "https://api.openai.com/v1", "model": "gpt-x", "api_key": "k"},
                   "Phishing?", tools)
    assert ans.message_ids == [pid] and ans.text == f"Gefunden: #{pid}"
    url, first = sent[0]
    assert url == "https://api.openai.com/v1/responses" and "reasoning_effort" not in first
    assert first["tools"][0]["type"] == "function" and "parameters" in first["tools"][0]
    second = sent[1][1]
    assert second["previous_response_id"] == "resp_1"
    assert second["input"][0]["type"] == "function_call_output" and second["input"][0]["call_id"] == "call_1"
    assert json.loads(second["input"][0]["output"])["total"] == 1
    # single requests (reply help, second opinion) also go to /responses
    sent.clear()
    monkeypatch.setattr(asst, "_http", lambda m, u, h, b=None: (sent.append((u, b)), {"output": [
        {"type": "message", "content": [{"type": "output_text", "text": " ok "}]}]})[1])
    assert asst.complete({"kind": "openai", "model": "gpt-x", "api_key": "k"}, "sys", "p", 500) == "ok"
    assert sent[0][0].endswith("/responses") and sent[0][1]["max_output_tokens"] == 500
    assert "max_tokens" not in sent[0][1]


def test_stored_key_never_goes_to_a_changed_address(client, monkeypatch):
    """SEC-12: a new base_url with an empty key field reused the stored key."""
    from sqlalchemy import select

    from mailanalyzer.models import AiProvider
    client.post("/settings/ai/providers", headers=ORIGIN,
                data={"kind": "openai", "api_key": "sk-geheim", "level": "meta", "model": "gpt"})
    with client.app.state.factory() as s:
        pid = s.scalars(select(AiProvider.id)).one()
    calls = []
    monkeypatch.setattr("mailanalyzer.web.assistantweb.list_models", lambda cfg: calls.append(cfg) or ["m"])
    same = {"kind": "openai", "id": str(pid), "level": "meta", "model": "gpt"}
    assert client.post("/settings/ai/providers/test", headers=ORIGIN, data=same).json()["ok"]
    for change in ({"base_url": "https://evil.example/v1"}, {"kind": "compatible", "base_url": "https://evil.example"}):
        calls.clear()
        r = client.post("/settings/ai/providers/test", headers=ORIGIN, data={**same, **change}).json()
        assert r["ok"] is False and "Schlüssel erneut" in r["error"] and calls == []
        r = client.post("/settings/ai/providers", headers=ORIGIN, follow_redirects=False, data={**same, **change})
        assert "error=" in r.headers["location"]
    with client.app.state.factory() as s:
        assert s.get(AiProvider, pid).base_url in (None, "https://api.openai.com/v1")
    r = client.post("/settings/ai/providers", headers=ORIGIN, follow_redirects=False,
                    data={**same, "base_url": "https://other.example/v1", "api_key": "sk-neu"})
    assert "saved=1" in r.headers["location"]
