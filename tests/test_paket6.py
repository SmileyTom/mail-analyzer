"""Operations (review 8, package 6): lock files, pinned image and actions, hardened containers,
the admin command in English, the note for SQLite."""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

import yaml

from test_multi_user import two  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent


def _pins(name: str) -> dict[str, str]:
    """name → the block of its line in a lock file."""
    text = (ROOT / "requirements" / name).read_text()
    return {re.split(r"[=\s]", b, maxsplit=1)[0].lower().replace("_", "-"): b
            for b in re.split(r"\n(?=\S)", text.strip())}


def _name(requirement: str) -> str:
    return re.split(r"[\[<>=!~;\s]", requirement, maxsplit=1)[0].lower().replace("_", "-")


# ---------------------------------------------------------------- M8-01
def test_every_dependency_is_locked_with_a_version_and_checksums():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    app, heic, dev, build = (_pins(f"{n}.txt") for n in ("app", "heic", "dev", "build"))
    for req in project["dependencies"]:
        assert _name(req) in app, f"{req}: tools/lock.sh was not run after pyproject.toml changed"
    for req in project["optional-dependencies"]["heic"]:
        assert _name(req) in heic or _name(req) in app
    for req in project["optional-dependencies"]["dev"]:
        assert _name(req) in dev or _name(req) in app
    assert {"hatchling", "setuptools"} <= set(build)
    for pins in (app, heic, dev, build):
        for name, block in pins.items():
            assert re.match(r"[A-Za-z0-9_.\-]+==\S+", block), name
            assert "--hash=sha256:" in block, name
    # the reader for HEIC stays out of the image built by default (its licences)
    assert "pillow-heif" not in app


def test_the_image_installs_only_what_was_compared_with_its_checksum():
    text = (ROOT / "docker" / "Dockerfile").read_text()
    installs = [line for line in text.replace("\\\n", " ").splitlines() if re.search(r"\bpip (install|wheel)\b", line)]
    assert installs
    for line in installs:
        for call in re.findall(r"pip (?:install|wheel)[^&;]*", line):
            # from the lock files with checksums, or what the checked build stage made, never the index
            assert "--require-hashes" in call or "--no-index" in call or "--no-build-isolation" in call, call
            assert "--no-deps" in call or "--require-hashes" in call, call


# ---------------------------------------------------------------- M8-04
def test_base_image_and_actions_are_named_by_checksum_and_commit():
    froms = re.findall(r"^FROM (\S+)", (ROOT / "docker" / "Dockerfile").read_text(), re.M)
    assert any("@sha256:" in f for f in froms)
    assert all("@sha256:" in f or f == "base" for f in froms)
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    uses = re.findall(r"uses:\s*(\S+)", workflow)
    assert uses and all(re.fullmatch(r"[\w.\-]+/[\w.\-]+@[0-9a-f]{40}", u) for u in uses), uses
    bot = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text())
    assert {u["package-ecosystem"] for u in bot["updates"]} == {"pip", "github-actions", "docker"}


# ---------------------------------------------------------------- M8-07
def test_the_app_containers_are_hardened_and_tmp_is_on_disk():
    for path, names in (("docker-compose.yml", ("web", "worker", "backup")),
                        ("deploy/quickstart/compose.yaml", ("app",))):
        services = yaml.safe_load((ROOT / path).read_text())["services"]
        for name in names:
            svc = services[name]
            assert svc["security_opt"] == ["no-new-privileges:true"], (path, name)
            assert svc["cap_drop"] == ["ALL"] and svc["read_only"] is True, (path, name)
            # a volume, not memory: a backup being packed must not count against the memory limit
            assert "/tmp" in svc["volumes"] and "tmpfs" not in svc, (path, name)
    backup = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]["backup"]["volumes"]
    # "Bring originals back" of the full backup writes the mails' originals: that mount stays writable
    assert "${MA_DATA_DIR:-./data}/raw:/data/raw" in backup and "${MA_DATA_DIR:-./data}:/data:ro" in backup
    assert "${MA_BACKUP_DIR:-./backup}:/backup" in backup


# ---------------------------------------------------------------- M8-05
def test_the_admin_command_speaks_english(capsys):
    import pytest
    from mailanalyzer import admin, auth
    for args in (["--help"], ["auth-reset", "--help"]):
        with pytest.raises(SystemExit):
            admin.main(args)
    out = capsys.readouterr().out
    assert "reset the sign-in" in out and "sign out all sessions" in out
    assert not re.search(r"[äöüß]|Schutz|Anmeldung|Passwort|Sitzung", out)
    assert not re.search(r"[äöüß]", (ROOT / "src" / "mailanalyzer" / "admin.py").read_text())
    assert all(not re.search(r"[äöüß]|Passwort|Kein|Nur", admin._level(level)) for level in auth.LEVEL_LABELS)


# ---------------------------------------------------------------- M8-06
def test_system_context_does_not_load_some_users_state_of_a_mail(two, recwarn):  # noqa: F811
    from sqlalchemy import select
    from mailanalyzer import tenancy
    from mailanalyzer.models import Message, MessageAccess, MessageUserState
    factory = two.app.state.factory
    with factory() as s, tenancy.system():
        mid = s.scalars(select(Message.id)).first()
        for uid in (1, 2):      # both users see the mail and have a state of their own for it
            if s.scalar(select(MessageAccess).where(MessageAccess.message_id == mid,
                                                    MessageAccess.owner_id == uid)) is None:
                s.add(MessageAccess(message_id=mid, owner_id=uid))
            if s.scalar(select(MessageUserState).where(MessageUserState.message_id == mid,
                                                       MessageUserState.owner_id == uid)) is None:
                s.add(MessageUserState(message_id=mid, owner_id=uid))
        s.commit()
    with factory() as s, tenancy.system():
        m = s.get(Message, mid)
        assert m is not None and m.__dict__.get("user_state") is None
        assert len(s.scalars(select(MessageUserState).where(MessageUserState.message_id == mid)).all()) == 2
    assert not [w for w in recwarn if "Multiple rows" in str(w.message)]
    for uid in (1, 2):          # in a user's context it is that user's row, as before
        with factory() as s, tenancy.as_user(uid):
            assert s.get(Message, mid).user_state.owner_id == uid


# ---------------------------------------------------------------- question 4
def test_the_users_page_says_that_sqlite_is_for_one_person(two):  # noqa: F811
    page = two.get("/settings/users").text
    note = "Diese Installation speichert in SQLite." in page
    assert note == (two.app.state.dialect == "sqlite")
