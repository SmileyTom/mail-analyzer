# Several users

One installation can serve several people, each with their own mailboxes.
Everyone only sees their own mail, contacts, tags, searches, drafts, AI
settings and access keys – admins included: they manage the installation, not
the other users' mail. A mail that reaches two users is stored once and shown
to both. Uploading a file with exactly the same bytes as a stored mail gives
access to that copy – the uploader already has the content, so nothing is revealed.

1. Settings → Security: set up password and a second factor (one-time code or
   passkey) and choose a level with both. With more than one user only these
   levels are allowed.
2. Settings → Users: add a user (role *user* or *admin*). You get an
   invitation link, valid for 7 days and usable once – pass it on through a
   confidential channel.
3. The invited person opens the link, sets a password and a second factor,
   gets recovery codes and then adds their own mailboxes.

The login then asks for the user name. Admins can disable a user, create a new
invitation link for a user who has no login yet, reset a login (password and
factors are removed, mail and settings stay; the user sees when and by whom) or
delete a user with all their data. The first admin's sign-in is managed under
Settings → Security, or with `mail-analyzer-admin auth-reset` on the server.

What belongs to whom:

| | per user | installation (admins) |
|---|---|---|
| Mailboxes, mail, tags, searches, contacts, drafts | ✓ | |
| Display settings | ✓ | |
| MCP: on/off, level, tagging, access keys | ✓ | MCP switch for everyone |
| AI providers and daily limit | ✓ | share a provider (key stays hidden), limit per user for shared providers |
| Backup | own password (optional) | schedule, folder, installation password |
| Features, protection level, users, diagnostics | | ✓ |

With Postgres there is a second layer below the app: row-level security
policies make the database itself refuse other users' rows, also for a
forgotten filter or raw SQL. Requests for a user run as the restricted role
`ma_rls` (created by the migration; the database user needs the right to create
roles, as the default Postgres container user has); background work runs as
before. `MA_DB_RLS=off` switches this layer off, should it ever get in the way.

Several users are supported on Postgres only. SQLite (running from source without Docker) is meant
for one person: it has neither this second layer nor the time limit for long statements
(`MA_STATEMENT_SECONDS`), and the Users page says so.

Users without admin rights can only connect to public internet addresses:
their own mail servers (on the usual mail ports 25, 143, 465, 587, 993) and AI
providers. A local server – Ollama, a mail server at home – is set up by an
admin, who can share an AI provider with everyone. The address is checked
again before every connection, and the connection goes to the address that was
checked. `MA_ALLOW_PRIVATE_HOSTS=1` lifts this limit for all users.

For the stdio MCP server, choose the user with `mail-analyzer mcp --user <name>`
(or `MA_MCP_USER`); without it the first admin's mail is used.

**Moving data:** Settings → Export & Import writes tags (with the Message-IDs
of their mails), saved searches, contacts with their expectations and the
display settings to a JSON file. Importing it in another installation or as
another user only adds what is missing. The mail itself comes again from the
mail server; tags find their mails by Message-ID.
