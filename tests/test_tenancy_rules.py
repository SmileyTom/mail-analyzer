"""Rules that keep the per-user filter complete (see tenancy.py).

* every table is either filtered per user or listed as shared on purpose;
* every place that switches the filter off is listed here with its reason –
  a new one makes this test fail until somebody looked at it.
"""

from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import select

from mailanalyzer import models, tenancy

SRC = Path(models.__file__).parent

# tables with their own criteria in models._criteria (besides OWNED / BY_ACCOUNT)
SPECIAL = {"AppUser", "AiProvider", "Message", "AnalysisResult", "Location", "Event", "MessageTag",
           "DraftAttachment"}


def test_every_table_is_filtered_or_shared_on_purpose():
    classified = ({m.__name__ for m in models.OWNED} | {m.__name__ for m in models.BY_ACCOUNT}
                  | SPECIAL | set(models.GLOBAL))
    mapped = {m.class_.__name__ for m in models.Base.registry.mappers}
    assert mapped - classified == set(), "new table: add it to OWNED / BY_ACCOUNT / GLOBAL in models.py"


# file → number of filter bypasses and why they are fine
ALLOWED_BYPASSES = {
    "sync.py": (2, "content dedup by SHA-256 across users (worker); is the mail new for the mailbox's owner "
                   "(a notification) – asked about that owner's mailboxes only"),
    "backup.py": (4, "backup service: user name for the folder, the user's own password; which users have an "
                     "address book or a trash (only their ids – each book is then read as its user); bringing "
                     "originals back from the archives: the checksums of all mails and which mailboxes exist"),
    "fullrestore.py": (1, "a full backup is read into an empty installation: what was under way for any user "
                          "when it was written (sends, sessions, one-time values) is settled for all of them"),
    "web/restoreweb.py": (1, "after a full backup was read in during the first setup: Shuttle transfers of any "
                             "user whose files are not there are removed (drop.after_restore)"),
    "birthdays.py": (1, "the worker's list of users whose birthdays may be announced; each user's contacts "
                        "are then read as that user"),
    "sharing.py": (17, "sharing contacts between two users is what crosses the line on purpose: each user's rows "
                       "about the other (the agreement), the owner's contact read to write the receiver's copy "
                       "and – with write access – the copy read to change the owner's contact. Every write "
                       "happens as the user whose row it is; nothing is ever shown from another user's rows"),
    "devices.py": (2, "a device signs in with its password before anybody is logged in: the password's row and "
                      "its user are looked up by the hash; whether anybody (or the user a path names) has a "
                      "device password at all – only a count"),
    "dav.py": (1, "the worker thins out the change log of the address books, of every user (by date only)"),
    "web/devicesweb.py": (1, "the admin switches the address book for devices on or off (role checked by the "
                             "route): one settings row of the installation"),
    "contacttrash.py": (1, "the worker removes for good what has waited 30 days in the trash of the address "
                           "book, of every user (by date only, nothing is read)"),
    "outbox.py": (2, "content dedup by SHA-256 when sending – the sender built these bytes; "
                     "the installation-wide send limit counts every user's mail"),
    "web/app.py": (5, "content dedup by SHA-256 on upload – the user has these bytes; is there a second user; "
                   "the password time of the user who logs in (known browser, read only); "
                   "analysing an uploaded or re-checked mail of the user (shared results, as in the worker); the dot at the Status icon for admins: the state of "
                   "the backups of the whole installation (backupstate.summary), numbers and dates only"),
    "web/authweb.py": (2, "who is logged in (the user row itself); signing out removes the web push of that "
                          "session (filtered by the session's owner)"),
    "web/assistantweb.py": (3, "admin: requests per user on shared providers (counts only); role of a provider's owner; "
                            "the installation-wide AI call limits (one settings row, read only)"),
    "web/usersweb.py": (2, "admin area: user list, changes"),
    "web/brandsweb.py": (2, "admin area: the brand lists of the whole installation (one settings row) and the "
                            "record of their last change, written by the system"),
    "appconfig.py": (4, "account ids unique across users; configuration of the whole installation"),
    "auth.py": (2, "login: count users, find the user by name"),
    "users.py": (12, "admin area; revoking access keys on a login reset; a removed mailbox of the user "
                     "themself: tidying its row, removing it for good (the caller checked that it is theirs); "
                     "removing mail nobody has any more"),
    "web/accountsweb.py": (1, "the request to the backup service to remove a removed mailbox's archives "
                              "(an installation setting – written after the user's own mailbox was found)"),
    "admin.py": (2, "operator command line: reset the login of a user picked by name; first admin's name"),
    "models.py": (5, "owners_of(): who gets the contact check (worker); add_message(): shared content row; "
                     "state_of(): a user's state row from sync/actions; grant(): only the app gives access; "
                     "new contacts: which card names are taken (owner and name only – a contact may be made "
                     "for another user by the worker or by an import running as system)"),
    "keystore.py": (26, "encryption settings and the admins' escrow public keys (settings rows of the installation); "
                        "switching off stored decrypted text removes it for everybody; "
                        "so does locking the sealed subjects of the mail list, and a deleted user's go with the keys; "
                        "the key directory: public keys every user may read, written only by the system "
                        "(and asked whether another user already has a key for an address – yes or no only) "
                        "(also the owner's further keys of other programs, always filtered by owner_id); "
                        "removing the keys of a deleted user"),
    "web/keysweb.py": (3, "the sealed ring key in the session row during sign-in (no owner yet) and when the "
                          "token rotates; is the user an admin (escrow)"),
    "cryptosend.py": (1, "keys.openpgp.org cache in peer_key: public keys every user may read, written "
                         "only by the app after the look-up"),
    "analysis/__init__.py": (2, "upload clean-up: remove content nobody has any more; trust boundaries of "
                                "every mailbox a shared mail is in (results are stored once for everybody)"),
    "loginlog.py": (2, "a sign-in event is stored before anybody is logged in (unknown names have no owner); "
                       "the admin statistics of sign-ins read every user's events and counts (role checked "
                       "by the route)"),
    "loginrisk.py": (5, "countries of the installation's trusted sign-ins (only country codes); the user's name "
                        "for a warning; ending the sessions of a sign-in (own after \"that was not me\", any "
                        "for an admin acting on a warning); one question per sign-in attempt"),
    "loginai.py": (1, "the AI provider an admin chose for the second opinion on sign-ins (read during the "
                      "sign-in, before anybody is logged in; its owner must be an admin)"),
    "health.py": (3, "checks of the whole installation (worker and web): the worker's sign of life, failed "
                     "sign-ins of all users, mailboxes that do not synchronise, backup status – warnings for admins"),
    "notify.py": (23, "notifications: the admin's choices and the installation's web push key (settings rows); "
                      "a user's browsers and Home Assistant webhook, always filtered by owner_id – they are "
                      "read before anybody is logged in (a sign-in event) and written by an admin (the webhook); "
                      "browsers switched on in sessions that were just ended (by their session id); "
                      "a user's other browsers when they end every other sign-in (by owner_id); "
                      "the outbox: rows are queued for the user concerned by sync, sign-in and admin actions, "
                      "and the dispatcher (worker) finds what is due for all users, then works as that user"),
    "web/notifyweb.py": (5, "admin area: what users are told and each user's webhook (role checked by the route); "
                            "the app's own address for links (one settings row), remembered only from an admin's "
                            "request"),
    "drop.py": (30, "files users hand each other (Shuttle) cross the line on purpose: the names of the other users "
                    "(whom to send to, who sent, who fetched); the receivers' own rows, written when a transfer is "
                    "sent (with whether a receiver muted the sender), tied to its mail, given more time or "
                    "removed, and a line in the sender's record when a receiver fetches; "
                    "the sender's file row, read for a receiver only after their own item for that transfer was "
                    "found (open_file), with when it was last fetched; the totals of the installation (limit, "
                    "what lies in the directory and what has to leave it for a newcomer, overview for admins – "
                    "amounts, no names); whether the store ever held files; and the worker's rounds (what is "
                    "over its time, copying to the WebDAV store, sweeping there, how the store did)"),
    "web/dropweb.py": (4, "admin area: the limits of Shuttle, its WebDAV store (with the trash folder a check "
                          "found) and the address links in its mails start with are saved as installation "
                          "settings (role checked by the route)"),
    "secalerts.py": (5, "warnings belong to the installation: raised during a sign-in or by a user, settled "
                        "by the system, sent on in the background – read by admins only (row security)"),
}


def test_filter_bypasses_are_known():
    found = {}
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        if rel.startswith("migrations/") or rel == "tenancy.py":
            continue
        n = len(re.findall(r"all_users=True|tenancy\.system\(\)|as_user\(None\)", path.read_text()))
        if n:
            found[rel] = n
    assert found == {k: v[0] for k, v in ALLOWED_BYPASSES.items()}, (
        "a new place switches the per-user filter off – check it, then list it in ALLOWED_BYPASSES")


def test_web_code_has_no_raw_sql():
    """Raw SQL is not filtered; the web layer only uses the ORM (one exception: the schema version)."""
    for path in (SRC / "web").glob("*.py"):
        hits = re.findall(r"\btext\(\"([^\"]*)", path.read_text())
        assert all(h.startswith("SELECT version_num FROM alembic_version") for h in hits), path.name


def test_filter_applies_to_get_count_update_delete(factory):
    from sqlalchemy import func, update

    from mailanalyzer.models import Tag
    with factory() as s:
        s.add_all([Tag(owner_id=1, name="a"), Tag(owner_id=2, name="b")])
        s.commit()
    with tenancy.as_user(1), factory() as s:
        other = s.scalar(select(Tag.id).where(Tag.name == "b").execution_options(all_users=True))
        assert s.get(Tag, other) is None
        assert s.scalar(select(func.count()).select_from(Tag)) == 1
        assert s.execute(update(Tag).values(color="#000000")).rowcount == 1
        s.commit()
    with factory() as s:
        assert {t.name: t.color for t in s.scalars(select(Tag))}["b"] != "#000000"


def test_new_rows_belong_to_the_current_user(factory):
    from mailanalyzer.models import Tag
    with tenancy.as_user(7), factory() as s:
        s.add(Tag(name="x"))
        s.commit()
    with factory() as s:
        assert s.scalar(select(Tag.owner_id).where(Tag.name == "x")) == 7


def test_owner_is_fixed_when_the_row_is_added(factory):
    """``with session_scope() as s, as_user(uid):`` commits after the user context ended."""
    from mailanalyzer.models import Tag
    with factory() as s:
        with tenancy.as_user(7):
            s.add(Tag(name="later"))
        s.commit()      # flush in system context
        assert s.scalar(select(Tag.owner_id).where(Tag.name == "later")) == 7
