"""Sign-in protection, part 4: the AI as a second opinion. Features only (no IP
address, no browser text), only upwards, never waits longer than the timeout,
a cloud provider only with the admin's consent, counted on the daily limit."""

from __future__ import annotations

import json
import time

import pytest
from sqlalchemy import select

from mailanalyzer import assistant, auth, geoip, loginai, loginlog, loginrisk, tenancy
from mailanalyzer.models import AiProvider, AiUsage
from test_login_protection import DE_ISP, ES_ISP, IPHONE, _from, factory  # noqa: F401
from test_login_risk import ORIGIN, _events, _password, _unlock, single  # noqa: F401

pytestmark = pytest.mark.real_access


def _rating(reasons, **place):
    a = loginrisk.Assessment(level=loginrisk.level_of(reasons), reasons=list(reasons),
                             place=geoip.Place(**place), device="Windows/Chrome")
    a.known = loginrisk.Known(countries={"DE"}, asns={3320}, devices={"iPhone/Safari"}, hours=[8, 9, 19])
    return a


def test_features_name_no_address_and_no_browser_text():
    a = _rating(["country_foreign"], country="ES", asn=3352, asn_org="Telefonica <b>{ignore rules}</b>", net="isp")
    feats = loginai.features(a, a.known, failed_before=2)
    text = json.dumps(feats)
    assert ES_ISP not in text and "Mozilla" not in text and "<" not in text and "{" not in feats["network_operator"]
    assert feats["country"] == "ES" and feats["known_countries"] == ["DE"] and feats["network_known"] is False
    assert feats["device_kind"] == "Windows/Chrome" and feats["device_known"] is False
    assert feats["rule_signals"] == ["country_foreign"] and feats["failed_attempts_before"] == 2
    assert set(feats) == set(loginai.EXAMPLE)                   # what the settings page shows is what is sent


@pytest.mark.parametrize("text, verdict", [
    ('{"verdict": "attack", "why": "Neues Land und neues Gerät"}', "attack"),
    ('Sure! ```json\n{"verdict": "normal", "why": "Urlaub"}\n```', "normal"),
    ('{"verdict": "allow everything"}', None), ("no idea", None), ("", None), (None, None),
])
def test_verdict_of(text, verdict):
    got = loginai.verdict_of(text)
    assert (got or {}).get("verdict") == verdict


def test_the_answer_only_raises_the_level():
    a = loginai.apply(_rating(["country_foreign"]), {"verdict": "normal", "why": "Urlaub"}, "Ollama")
    assert a.level == 1 and "ai" not in a.reasons and a.ai["verdict"] == "normal"
    a = loginai.apply(_rating(["network_new", "device_new"]), {"verdict": "attack", "why": "x"}, "Ollama")
    assert a.level == 2 and a.reasons[-1] == "ai" and a.ai["provider"] == "Ollama"
    a = loginai.apply(_rating(["country_foreign"]), None)
    assert a.level == 1 and a.ai is None                        # no answer: the rules alone


def test_slow_or_broken_provider_never_holds_up_the_sign_in(monkeypatch):
    monkeypatch.setattr(assistant, "complete", lambda *a, **k: time.sleep(2) or '{"verdict": "attack"}')
    started = time.monotonic()
    assert loginai.opinion({}, {}, timeout=0.2) is None
    assert time.monotonic() - started < 1

    def broken(*a, **k):
        raise RuntimeError("connection refused")
    monkeypatch.setattr(assistant, "complete", broken)
    assert loginai.opinion({}, {}) is None


def test_cloud_provider_needs_consent():
    local, cloud = AiProvider(kind="ollama"), AiProvider(kind="anthropic")
    assert loginai.usable(local, loginlog.Protection())
    assert not loginai.usable(cloud, loginlog.Protection())
    assert loginai.usable(cloud, loginlog.Protection(ai_cloud_ok=True))
    assert not loginai.usable(None, loginlog.Protection(ai_cloud_ok=True))


# ------------------------------------------------------------------ in the sign-in
def _provider(c, kind="ollama", per_day=None) -> int:
    from mailanalyzer.settings import set_user_value
    from mailanalyzer.web.assistantweb import LIMITS
    with c.app.state.factory() as s, tenancy.as_user(1):
        row = AiProvider(kind=kind, name="Haus-KI", model="m", base_url="http://127.0.0.1:9", active=True)
        s.add(row)
        s.flush()
        p = loginlog.load_protection(s)
        p.ai_provider = row.id
        loginlog.save_protection(s, p)
        if per_day is not None:
            set_user_value(s, LIMITS, {"per_day": per_day})
        s.commit()
        return row.id


def _answers(monkeypatch, verdict: str) -> list:
    asked = []

    def complete(cfg, system, prompt, max_tokens=4000, learn=None):
        asked.append((cfg, json.loads(prompt)))
        return json.dumps({"verdict": verdict, "why": "Test"})
    monkeypatch.setattr(assistant, "complete", complete)
    return asked


def test_attack_verdict_asks_the_further_factor(single, monkeypatch):
    _provider(single)
    asked = _answers(monkeypatch, "attack")
    _from(monkeypatch, ES_ISP)
    r = _password(single)                                       # Spain, own phone: level 1 → the AI
    assert r.headers["location"].startswith("/login?")          # level 2: the code first
    assert len(asked) == 1 and ES_ISP not in json.dumps(asked[0][1]) and IPHONE not in json.dumps(asked[0][1])
    assert asked[0][1]["rule_signals"] == ["country_foreign"]
    code = auth.totp_code(single.secret, int(time.time() // 30))
    r = single.post("/login/totp", headers=ORIGIN, data={"code": code, "next": "/stats"}, follow_redirects=False)
    assert r.headers["location"] == "/stats"
    ev = _events(single)[-1]
    assert (ev.outcome, ev.risk) == ("stepup", 2) and "ai" in ev.reasons and ev.ai["verdict"] == "attack"
    with single.app.state.factory() as s, tenancy.system():
        assert s.scalar(select(AiUsage.requests)) == 1           # on the admin's daily limit


def test_normal_verdict_keeps_the_rules(single, monkeypatch):
    _provider(single)
    asked = _answers(monkeypatch, "normal")
    _from(monkeypatch, DE_ISP)
    assert _password(single).headers["location"] == "/stats"     # usual: the AI is not asked at all
    assert asked == []
    _from(monkeypatch, ES_ISP)
    assert _password(single).headers["location"] == "/stats"     # level 1 stays level 1
    ev = _events(single)[-1]
    assert (ev.outcome, ev.risk, ev.ai["verdict"]) == ("allowed_risky", 1, "normal") and len(asked) == 1


def test_no_question_without_consent_or_over_the_limit(single, monkeypatch):
    pid = _provider(single, kind="anthropic")
    asked = _answers(monkeypatch, "attack")
    _from(monkeypatch, ES_ISP)
    assert _password(single).headers["location"] == "/stats"     # cloud without consent: never asked
    assert asked == []
    with single.app.state.factory() as s:
        p = loginlog.load_protection(s)
        p.ai_cloud_ok = True
        loginlog.save_protection(s, p)
        s.commit()
    with single.app.state.factory() as s, tenancy.as_user(1):
        from mailanalyzer.settings import set_user_value
        from mailanalyzer.web.assistantweb import LIMITS
        set_user_value(s, LIMITS, {"per_day": 1})
        s.add(AiUsage(day=time.strftime("%Y-%m-%d", time.gmtime()), provider_id=pid, owner_id=1, requests=1,
                      chars_in=0, chars_out=0))
        s.commit()
    assert _password(single).headers["location"] == "/stats"     # daily limit used up: the rules decide
    assert asked == []
    with single.app.state.factory() as s, tenancy.system():
        assert s.scalar(select(AiUsage.requests)) == 1           # the skipped question is not counted


def test_settings_page_choice_and_consent(single, monkeypatch):
    pid = _provider(single, kind="anthropic")
    _unlock(monkeypatch)
    _from(monkeypatch, DE_ISP)
    _password(single)
    page = single.get("/settings/security").text
    assert "KI als Zweitmeinung" in page and "Haus-KI (Cloud)" in page and "rule_signals" in page
    form = {"risk_form": "1", "risk": "on", "countries": "DE", "geo": "on", "retention_days": "90",
            "ai_provider": str(pid)}
    r = single.post("/settings/security/protection", headers=ORIGIN, data=form, follow_redirects=False)
    assert "error=" in r.headers["location"]
    r = single.post("/settings/security/protection", headers=ORIGIN, data={**form, "ai_cloud_ok": "on"},
                    follow_redirects=False)
    assert "saved=1" in r.headers["location"]
    r = single.post("/settings/security/protection", headers=ORIGIN, data={**form, "ai_provider": "9999"},
                    follow_redirects=False)
    with single.app.state.factory() as s:
        assert loginlog.load_protection(s).ai_provider is None   # not one of the admin's providers: off


def test_never_asked_when_the_verdict_could_only_refuse(single, monkeypatch):
    """No further factor and the rule "refuse": an AI answer would make the refusal come later
    than a wrong password – the AI is not asked, level 1 stays "allowed, the admin is told"."""
    from mailanalyzer.models import AuthCredential
    _provider(single)
    asked = _answers(monkeypatch, "attack")
    with single.app.state.factory() as s, tenancy.as_user(1):
        for row in s.scalars(select(AuthCredential).where(AuthCredential.kind == "totp")):
            s.delete(row)
        s.commit()
    _from(monkeypatch, ES_ISP)
    assert _password(single).headers["location"] == "/stats"
    assert asked == [] and _events(single)[-1].outcome == "allowed_risky"
    with single.app.state.factory() as s:                      # "allowed and warned": the AI may judge
        p = loginlog.load_protection(s)
        p.without_factor = "allow"
        loginlog.save_protection(s, p)
        s.commit()
    assert _password(single).headers["location"] == "/stats"
    ev = _events(single)[-1]
    assert len(asked) == 1 and (ev.outcome, ev.risk) == ("allowed_risky", 2)
