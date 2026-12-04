"""Regression tests for the account findings of security review 4 (phase S)."""
from __future__ import annotations

from sqlalchemy import select

from mailanalyzer import tenancy
from mailanalyzer.db import session_scope
from mailanalyzer.models import ApiToken, Setting

from test_multi_user import ORIGIN, two  # noqa: F401
from test_setup import make_client, post  # noqa: F401


def _keys(factory, owner):
    with session_scope(factory) as s, tenancy.as_user(owner):
        s.add(ApiToken(name="laptop", token_hash=f"h{owner}", prefix="ma_x", owner_id=owner))
    def revoked():
        with factory() as s, tenancy.system():
            return [t.revoked_at is not None for t in s.scalars(select(ApiToken).where(ApiToken.owner_id == owner))]
    return revoked


# ---------------------------------------------------------------- A4-13
def test_login_reset_revokes_the_users_access_keys(two):  # noqa: F811
    from mailanalyzer import admin
    factory = two.app.state.factory
    anna, first = _keys(factory, 2), _keys(factory, 1)
    two.post("/settings/users/2/reset", headers=ORIGIN)
    assert all(anna()) and not any(first())
    assert admin.cmd_reset(factory, disable=False, password=None, username=None) == 0   # the first admin
    assert all(first())


# ---------------------------------------------------------------- A4-01 / A4-02
def test_stored_wizard_state_does_not_unlock_the_security_area(make_client, monkeypatch):  # noqa: F811
    from mailanalyzer.web import authweb
    c = make_client()
    post(c, step="welcome", language="de")
    post(c, step="profile", profile="read")
    r = post(c, step="protection", choice="passkey", password="ein-langes-passwort-1",
             password2="ein-langes-passwort-1")
    assert r.status_code == 200
    # "done" refuses while the chosen passkey is not set up
    r = post(c, step="done")
    assert "noch nicht fertig eingerichtet" in r.text
    post(c, step="protection", action="change")
    r = post(c, step="protection", choice="password", password="", password2="")
    r = post(c, step="done")
    with c.app.state.factory() as s:
        st = s.get(Setting, "setup").value
        assert st.get("done") and not st.get("second") and not st.get("totp_pending")
    # re-running the wizard later: the stored state never grants the unlock by itself
    with session_scope(c.app.state.factory) as s:
        row = s.get(Setting, "setup")
        row.value = {**row.value, "second": "passkey"}
    granted = []
    monkeypatch.setattr(authweb, "grant_unlock", lambda sid: granted.append(sid))
    monkeypatch.setattr(authweb, "require_fresh", lambda request, context, next_url=None:
                        None if context == "settings" else "stale")
    c.get("/setup?step=protection")
    assert granted == []
