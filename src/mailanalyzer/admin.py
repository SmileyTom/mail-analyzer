"""Command line tools for the operator (run inside the container).

    docker compose exec web mail-analyzer-admin auth-status
    docker compose exec web mail-analyzer-admin auth-reset            # new password, level "password"
    docker compose exec web mail-analyzer-admin auth-reset --disable  # no protection (one user only)
    docker compose exec web mail-analyzer-admin auth-reset --user jonas
    docker compose exec web mail-analyzer-admin auth-logout-all

With several users ``auth-reset`` never lowers the protection level: it
removes the login of one user (default: the first admin) and prints a
one-time link to set it up again.

Needs access to the host – that is the point: there is no way to reset the
login over the web.
"""

from __future__ import annotations

import argparse
import getpass
import sys

from . import auth, i18n, tenancy
from .db import init_db, make_engine, make_session_factory, session_scope


def _factory():
    engine = make_engine()
    init_db(engine)
    return make_session_factory(engine)


def _level(level: str) -> str:
    """The name of a protection level, in English like the rest of the command line."""
    return i18n.t(auth.LEVEL_LABELS[level], "en")


def cmd_status(factory) -> int:
    with factory() as s:
        settings = auth.load_settings(s)
        print("mode:", auth.mode(s))
        if settings:
            print("level:", settings.level, f"({_level(settings.level)})")
            print("factors set up:", ", ".join(sorted(auth.configured_factors(s))) or "-")
            print("recovery codes left:", auth.recovery_left(s))
            print("active sessions:", len(auth.active_sessions(s, settings)))
    return 0


def _reset_multi(factory, username: str | None, disable: bool) -> int:
    """Several users: reset the login of one user, keep the level for everybody."""
    from . import users
    from .models import AppUser
    if disable:
        print("With several users the protection cannot be switched off.", file=sys.stderr)
        return 1
    with session_scope(factory) as s, tenancy.system():
        user = auth.find_user(s, username) if username else s.get(AppUser, tenancy.ADMIN_ID)
        if user is None:
            print(f"User {username!r} not found.", file=sys.stderr)
            return 1
        if user.id == tenancy.ADMIN_ID:
            # reset_login protects the first admin against other admins – here the operator acts
            from sqlalchemy import delete
            from .models import AuthCredential
            s.execute(delete(AuthCredential).where(AuthCredential.owner_id == user.id))
            users.revoke_access_keys(s, user.id)
            users.revoke_sessions(s, user)
            token = users._invite_token(user)
        else:
            token = users.reset_login(s, user, by="mail-analyzer-admin")
        label = user.label
    print(f"Sign-in of {label} reset (protection level unchanged). One-time link, valid for "
          f"{users.INVITE_DAYS} days – set up the password and the second factor there again:")
    print(f"  <address of the app>/welcome/{token}")
    return 0


def cmd_reset(factory, disable: bool, password: str | None, username: str | None = None) -> int:
    with factory() as s:
        multi = auth.multi_user(s)
    if multi:
        return _reset_multi(factory, username, disable)
    if username and username.strip().lower() != _first_admin_name(factory):
        print(f"User {username!r} not found.", file=sys.stderr)
        return 1
    if not disable and password is None:
        pw = getpass.getpass("New password: ")
        if pw != getpass.getpass("Repeat: "):
            print("The passwords do not match.", file=sys.stderr)
            return 1
        password = pw
    with session_scope(factory) as s, tenancy.as_user(tenancy.ADMIN_ID):
        settings = auth.load_settings(s) or auth.AuthSettings()
        if disable:
            settings.level = "none"
        else:
            try:
                auth.set_password(s, password or "")
            except ValueError as exc:
                print(i18n.t(str(exc), "en"), file=sys.stderr)
                return 1
            settings.level = "password"
        auth.save_settings(s, settings)
        n = auth.revoke_all(s)
        from .users import revoke_access_keys
        keys = revoke_access_keys(s)        # whoever took the login over must not keep a way in
        # unfinished one-time code setups (e.g. abandoned in the setup wizard)
        from sqlalchemy import delete
        from .models import AuthCredential, Setting
        s.execute(delete(AuthCredential).where(AuthCredential.pending.is_(True)))
        row = s.get(Setting, "setup")
        if row is not None and isinstance(row.value, dict):
            row.value = {**row.value, "totp_pending": None, "second": None}
    print(f"Protection level now: {_level(settings.level)} – {n} session(s) signed out"
          + (f", {keys} access key(s) revoked." if keys else "."))
    if not disable:
        print("After signing in, switch the one-time code or passkey on again under Settings → Security.")
    return 0


def _first_admin_name(factory) -> str:
    from .models import AppUser
    with factory() as s, tenancy.system():
        admin = s.get(AppUser, tenancy.ADMIN_ID)
        return (admin.username or "").lower() if admin is not None else ""


def cmd_logout_all(factory) -> int:
    with session_scope(factory) as s:
        n = auth.revoke_all(s)
    print(f"{n} session(s) signed out.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mail-analyzer-admin")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("auth-status", help="show the protection level and the factors set up")
    reset = sub.add_parser("auth-reset", help="reset the sign-in (locked out)")
    reset.add_argument("--disable", action="store_true", help="switch the protection off altogether")
    reset.add_argument("--password-stdin", action="store_true", help="read the new password from stdin")
    reset.add_argument("--user", help="user name (default: the first admin)")
    sub.add_parser("auth-logout-all", help="sign out all sessions")
    args = parser.parse_args(argv)
    if args.cmd == "auth-reset" and args.user is not None and not args.user.strip():
        # an empty name must not fall back to the first admin (SR6 E6-08)
        print("--user needs a user name.", file=sys.stderr)
        return 2
    factory = _factory()
    if args.cmd == "auth-status":
        return cmd_status(factory)
    if args.cmd == "auth-reset":
        pw = sys.stdin.readline().rstrip("\n") if args.password_stdin else None
        return cmd_reset(factory, args.disable, pw, args.user)
    return cmd_logout_all(factory)


if __name__ == "__main__":
    raise SystemExit(main())
