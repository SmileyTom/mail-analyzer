"""Regression tests for the account findings of security review 3 (phase M)."""
from __future__ import annotations

import re


from mailanalyzer import auth, tenancy

from test_multi_user import NAMES, ORIGIN, PASSWORD, _invite, two  # noqa: F401
from test_setup import make_client, post  # noqa: F401


# ---------------------------------------------------------------- R3-05
def test_no_new_invitation_for_a_user_with_a_login(two):  # noqa: F811
    r = two.post("/settings/users/2/invite", headers=ORIGIN, follow_redirects=False)
    assert r.status_code == 303 and "error" in r.headers["location"]
    r = two.post("/settings/users/1/invite", headers=ORIGIN, follow_redirects=False)
    assert "error" in r.headers["location"]
    with two.app.state.factory() as s, tenancy.as_user(2):
        assert auth.check_password(s, PASSWORD[2])


def test_reset_is_shown_to_the_user(two):  # noqa: F811
    page = two.post("/settings/users/2/reset", headers=ORIGIN).text
    token = re.search(r"/welcome/([A-Za-z0-9_\-]+)", page).group(1)
    two.cookies.clear()
    page = two.get(f"/welcome/{token}").text
    assert "zurückgesetzt" in page and NAMES[1] in page


def test_invitation_link_never_replaces_a_password(two):  # noqa: F811
    token = _invite(two, "papa")
    two.cookies.clear()
    for pw in ("papa-passwort-123", "zweites-passwort-1"):
        two.post(f"/welcome/{token}/password", headers=ORIGIN, data={"password": pw, "password2": pw})
    with two.app.state.factory() as s, tenancy.as_user(auth.find_user(s, "papa").id):
        assert auth.check_password(s, "papa-passwort-123")


# ---------------------------------------------------------------- R3-25
def test_wrong_invitation_links_do_not_lock_the_login(two):  # noqa: F811
    two.cookies.clear()
    for i in range(12):
        two.get(f"/welcome/unsinn{i}")
    r = two.post("/login/password", headers=ORIGIN, follow_redirects=False,
                 data={"username": NAMES[1], "password": PASSWORD[1], "next": "/"})
    assert r.status_code == 303 and "error" not in r.headers["location"]


# ---------------------------------------------------------------- R3-06
def test_auth_reset_with_several_users_keeps_the_level_and_hits_only_one_user(two, capsys):  # noqa: F811
    from mailanalyzer import admin
    factory = two.app.state.factory
    assert admin.cmd_reset(factory, disable=True, password=None) == 1
    assert admin.cmd_reset(factory, disable=False, password=None, username="anna") == 0
    out = capsys.readouterr().out
    assert "/welcome/" in out
    with factory() as s:
        assert auth.load_settings(s).level == "password_totp"
        with tenancy.as_user(2):
            assert not auth.configured_factors(s)
        with tenancy.as_user(1):
            assert auth.check_password(s, PASSWORD[1])
    assert admin.cmd_reset(factory, disable=False, password=None, username="niemand") == 1


def test_set_password_without_user_context_is_the_first_admins(two):  # noqa: F811
    with two.app.state.factory() as s:
        if s.bind.dialect.name == "postgresql":
            return      # row-level security: without a user context the database itself refuses
        auth.set_password(s, "operator-passwort-1")     # no user context, like the CLI
        s.commit()
        with tenancy.as_user(2):
            assert auth.check_password(s, PASSWORD[2])
        with tenancy.as_user(1):
            assert auth.check_password(s, "operator-passwort-1")


# ---------------------------------------------------------------- R3-04
def _set_up(c, pw="ein-gutes-passwort-1"):
    post(c, step="welcome", language="de")
    post(c, step="profile", profile="read")
    post(c, step="protection", choice="password", password=pw, password2=pw)
    post(c, step="display", layout="three_column")
    post(c, step="done")
    assert c.app.state.setup_pending is False


def test_done_needs_the_protection_step(make_client):  # noqa: F811
    c = make_client()
    post(c, step="welcome", language="de")
    post(c, step="profile", profile="read")
    r = post(c, step="done")
    assert c.app.state.setup_pending is True and "Schutz" in r.text


def test_rerun_cannot_replace_the_login(make_client, monkeypatch):  # noqa: F811
    from mailanalyzer.web import authweb
    c = make_client()
    _set_up(c)
    monkeypatch.setattr(authweb, "has_unlock", lambda request: True)
    c.post("/setup/restart", headers={"origin": "http://localhost:8080"})
    r = post(c, step="protection", choice="password", password="neues-passwort-12", password2="neues-passwort-12")
    assert "Einstellungen → Sicherheit" in r.text
    r = post(c, step="protection", choice="none")
    with c.app.state.factory() as s:
        assert auth.check_password(s, "ein-gutes-passwort-1")
        assert auth.load_settings(s).level == "password"


# ---------------------------------------------------------------- R3-24
def test_recovery_code_alone_is_no_login(two):  # noqa: F811
    with two.app.state.factory() as s, tenancy.as_user(1):
        codes = auth.new_recovery_codes(s)
        s.commit()
    two.cookies.clear()
    r = two.post("/login/recovery", headers=ORIGIN, follow_redirects=False, data={"code": codes[0], "next": "/"})
    assert "/login" in r.headers["location"]
    assert two.get("/mail", follow_redirects=False).status_code in (303, 401)
    # after the password it replaces the second factor
    r = two.post("/login/password", headers=ORIGIN, follow_redirects=False,
                 data={"username": NAMES[1], "password": PASSWORD[1], "next": "/"})
    r = two.post("/login/recovery", headers=ORIGIN, follow_redirects=False, data={"code": codes[1], "next": "/"})
    assert "/login" not in r.headers["location"]
