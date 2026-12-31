---
title: Several users
section: running
order: 40
keywords: [users, several, family, role, admin, invitation, invitation link, reset, disable, delete]
summary: >-
  Several people can use one installation with their own mailboxes. Everyone sees only their own
  messages – admins don't see other people's messages in the app either.
---

## What is kept separate {#getrennt}

Each person has their own mailboxes, messages, contacts, tags, saved searches, drafts, appearance,
AI settings and access keys. **Admins don't see other people's messages in the app
either** – they manage the installation, not the others' mail. They do know the installation's
backup password and that of the [full backup](backup#vollbackup-inhalt), which holds the data of
all users, and they can [reset a sign-in](#zuruecksetzen). So only someone everybody trusts should
be an admin.

| | per person | for everyone (admins) |
|---|---|---|
| Mailboxes, messages, tags, searches, contacts, drafts | ✓ | |
| Appearance | ✓ | |
| AI provider, MCP access, access keys | ✓ | share one provider with everyone, allow MCP for everyone |
| Backup | own password (optional) | schedule, folder, installation password |
| Features, protection level, users, diagnostics | | ✓ |

## Roles {#rollen}

- **Users** set up their own mailboxes after signing in.
- **Admins** also manage users, features, backup and protection level.

## Inviting someone {#einladung}

1. Under [Settings → Security](/settings/security), set up a password and a second factor and choose
   a protection level with both – with several users only such levels are allowed
   ([protection level](app-security#schutzstufe)).
2. Under [Settings → Users](/settings/users), **Add user**: display name, user name (lower-case
   letters, digits, dot, hyphen), role and **View**, then **Create and generate invitation link**.
   The view is the one the person starts with: the [simple](views) one is preselected, the expert
   view can be chosen. They can switch at any time.
3. Pass the **invitation link** on in person or through a confidential channel. It is shown only
   now, is valid for 7 days and works only once.
4. The invited person opens the link, sets a password and second factor, receives recovery codes
   and then adds their mailboxes. After the password, the set-up only continues in the same
   browser; the first sign-in uses the link up at the latest.

From then on, the app also asks for the user name at sign-in.

## Database {#datenbank}

Several users require PostgreSQL – both Docker templates are set up that way. There the database
itself also refuses other users' rows, and a search that runs too long is ended. Running on SQLite
(without Docker, for development) is meant for one person; the **Users** page then says so.

## Managing {#verwalten}

The user list shows role, status (“active”, “invited”, “disabled”), last sign-in, number of
mailboxes, messages and storage. Under **Manage**:

| Action | Effect |
|---|---|
| Save display name and role | applies at once |
| Generate new invitation link | for someone who hasn't set up their sign-in yet |
| Disable / Activate | sessions end immediately; messages and settings stay |
| Reset sign-in | see [below](#zuruecksetzen) |
| Delete user with all data | permanent – type the user name to confirm |

## Resetting a sign-in {#zuruecksetzen}

If someone has lost their password and second factor, click **Reset sign-in**. That person's
password, one-time codes and passkeys are deleted, and you get a new invitation link. Messages and
settings stay. After signing in again, the person sees when and by whom their sign-in was reset.

The first admin's own sign-in is managed under Settings → Security, in an emergency with the
[command on the server](app-security#ausgesperrt).

[[tip]]
A message that two people receive is stored only once by the app and shown to both.
[[/tip]]
