"""Command line tools for the operator (run inside the container).

    docker compose exec web mail-analyzer-admin auth-status
    docker compose exec web mail-analyzer-admin auth-reset            # new password, level "password"
    docker compose exec web mail-analyzer-admin auth-reset --disable  # no protection
    docker compose exec web mail-analyzer-admin auth-logout-all

Needs access to the host – that is the point: there is no way to reset the
login over the web.
"""

from __future__ import annotations

import argparse
import getpass
import sys

from . import auth
from .db import init_db, make_engine, make_session_factory, session_scope


def _factory():
    engine = make_engine()
    init_db(engine)
    return make_session_factory(engine)


def cmd_status(factory) -> int:
    with factory() as s:
        settings = auth.load_settings(s)
        print("mode:", auth.mode(s))
        if settings:
            print("level:", settings.level, f"({auth.LEVEL_LABELS[settings.level]})")
            print("factors set up:", ", ".join(sorted(auth.configured_factors(s))) or "-")
            print("recovery codes left:", auth.recovery_left(s))
            print("active sessions:", len(auth.active_sessions(s, settings)))
    return 0


def cmd_reset(factory, disable: bool, password: str | None) -> int:
    if not disable and password is None:
        pw = getpass.getpass("Neues Passwort: ")
        if pw != getpass.getpass("Wiederholen: "):
            print("Die Passwörter stimmen nicht überein.", file=sys.stderr)
            return 1
        password = pw
    with session_scope(factory) as s:
        settings = auth.load_settings(s) or auth.AuthSettings()
        if disable:
            settings.level = "none"
        else:
            try:
                auth.set_password(s, password or "")
            except ValueError as exc:
                print(exc, file=sys.stderr)
                return 1
            settings.level = "password"
        auth.save_settings(s, settings)
        n = auth.revoke_all(s)
        # unfinished one-time code setups (e.g. abandoned in the setup wizard)
        from sqlalchemy import delete
        from .models import AuthCredential, Setting
        s.execute(delete(AuthCredential).where(AuthCredential.pending.is_(True)))
        row = s.get(Setting, "setup")
        if row is not None and isinstance(row.value, dict):
            row.value = {**row.value, "totp_pending": None, "second": None}
    print(f"Schutzstufe jetzt: {auth.LEVEL_LABELS[settings.level]} – {n} Sitzung(en) abgemeldet.")
    if not disable:
        print("Nach der Anmeldung unter Einstellungen → Sicherheit wieder Einmalcode/Passkey aktivieren.")
    return 0


def cmd_logout_all(factory) -> int:
    with session_scope(factory) as s:
        n = auth.revoke_all(s)
    print(f"{n} Sitzung(en) abgemeldet.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mail-analyzer-admin")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("auth-status", help="Schutzstufe und eingerichtete Faktoren anzeigen")
    reset = sub.add_parser("auth-reset", help="Anmeldung zurücksetzen (ausgesperrt)")
    reset.add_argument("--disable", action="store_true", help="Schutz ganz abschalten")
    reset.add_argument("--password-stdin", action="store_true", help="neues Passwort von stdin lesen")
    sub.add_parser("auth-logout-all", help="alle Sitzungen abmelden")
    args = parser.parse_args(argv)
    factory = _factory()
    if args.cmd == "auth-status":
        return cmd_status(factory)
    if args.cmd == "auth-reset":
        pw = sys.stdin.readline().rstrip("\n") if args.password_stdin else None
        return cmd_reset(factory, args.disable, pw)
    return cmd_logout_all(factory)


if __name__ == "__main__":
    raise SystemExit(main())
