# Changelog

All notable changes. Versions follow [semantic versioning](https://semver.org); container
images are published as `ghcr.io/smileytom/mail-analyzer:<version>` (and `latest`).

## 1.13.0 – 2027-01-02

**Before updating:** the update changes the database (migration 0060, one new column for the larger
contact picture) – save the database and `data/secret.key` first (commands in
[docs/SETUP.md](docs/SETUP.md#backup)). The database is updated automatically when the app starts. Mails
are not checked again.

What changes for an existing installation:

- **Contact pictures appear next to mail and where a mail is written.** Next to mail this is on by
  default and has two switches under Settings → Appearance; a contact's picture takes the place of a
  brand logo where both exist.
- **The page of a contact looks different:** a card beside the form; in a narrow window and on a phone
  the card comes first and **Edit** opens the form.
- **Uploading a still picture for a contact or a profile has one step more** (choosing the section), and
  the stored pictures are square.
- **Pictures stored before** keep their 512 points and look softer on the card until uploaded again.

### Added

- **The picture of a contact next to their mail.** A contact's photo stands before the sender in the
  reading pane and before the name in the message list, in the place of a brand logo (which it
  replaces where both exist). It appears only under the conditions of a logo – DMARC passes, the
  traffic light is green, the mail is confirmed as usual for the contact, checked in time, not
  uploaded – and on older mail that was checked days after it came, unless that mail is red; always
  only for the contact's very address. The pointer resting on it opens the contact's
  card. On a mail of one's own to exactly one address, the reading pane shows the recipient's picture
  next to “To:”. Two new switches under Settings → Appearance, both on: “Contact pictures next to
  mail” and “Contact pictures in the message list too”. When a mail is written, the picture stands in
  the suggestions, in the choice from the address book and on the card of a recipient.
- **Contact pictures get room.** The page of a contact shows a card next to the form: the picture
  large, the name and round buttons on it (call, the contact's mail, new message), and below it
  telephone numbers, addresses, birthday, note, tags and sharing in boxes that move over the
  picture. The card is to read; the form beside it saves at once as before and the card follows.
  A click on the picture shows it in full size. In a window narrower than 1100 px – on a phone
  always – the card comes first and **Edit** opens the form below it; once opened it stays open on
  that device. *Change photo* and *Remove photo* are now buttons at the top right of the card.
- **Address book as cards: the picture on top**, 4:3, with the initials on a colour where a contact
  has none. The cards are a little narrower, so a row holds one more.
- **The card where the pointer rests.** Half a second on the picture or the name of a contact in the
  list or the cards shows its card next to it; with the keyboard while the name has the focus. Not
  on touch devices and not while selecting.
- **A larger contact picture is kept.** Besides the picture of 512 points the app keeps one of up to
  1024 for the card, where what was uploaded is larger. Devices go on getting the one of 512;
  pictures stored before keep what they have and look softer on the card until uploaded again. The
  backup of the address book holds the larger picture. A device that sends back exactly the picture
  it got no longer has it drawn once more. Migration 0060.
- **Choose the section of a picture.** After a file is chosen for a contact or for your own profile,
  a dialog shows it in a square: move it, and set the size with the slider, the mouse wheel or two
  fingers; a circle shows how it looks in lists. *Change the section …* on the card of a contact does
  the same for the picture it has – only narrower, as the app keeps no original. The browser cuts the
  section, so a photo larger than 5 MB now works too. A moving picture and one the browser cannot show
  are sent as before. New: every upload of a still picture has this one step more, and the pictures
  are square.

### Fixed

- After a change was saved on the page of a contact, choosing a photo and the switches for
  sharing did nothing until the page was loaded again.

## 1.12.0 – 2027-01-01

**Before updating:** the update changes the database (migrations 0054 to 0059) – save the database and
`data/secret.key` first (commands in [docs/SETUP.md](docs/SETUP.md#backup)). The database is updated
automatically when the app starts. Mails are not checked again.

What changes for an existing installation:

- **Take the new `docker-compose.yml`.** The containers run hardened (no special rights, a file system
  that can only be written in the mounted folders, `/tmp` as a volume), and the backup service gets write
  access to `data/raw` for “Bring originals back”. With your own compose file the app runs as before, and
  “Bring originals back” needs that mount. Folders you mount yourself stay as they are.
- **The image runs on Python 3.15.** Who installs from the source needs Python 3.11 or newer, as before.
- **`mail-analyzer-admin` speaks English** – scripts that read its output need a look.
- **On by default:** backups are verified and the newest full backup is read in for a test after every
  run (two switches under Settings → Backup); a message when a device password is used from another
  country (Security → *Notify at once about*). The full backup itself stays off until an admin switches
  it on.
- **New users start in the simple view** unless the admin chooses otherwise when inviting. Existing users
  keep theirs.
- **The sign-in page follows the language of the browser** until it knows who signs in.
- **Some English labels have new names:** *Sign in* for log in, *Appearance* for Display, *Withdraw* for
  a key, *Add to address book*, *Copy into the app*, *Custom theme*. German: *Mailprogramm*,
  *Zugangsschlüssel*.
- **Search** takes at most 20 words and phrases; on PostgreSQL a statement of the web process ends after
  60 seconds (`MA_STATEMENT_SECONDS`).

### Added

- **Full backup of the installation.** Next to the archives of the mailboxes the backup can now write
  one encrypted archive per run with the whole database, the app key, `config.yaml` and the settings
  of the environment that are no secrets (backup folder, `_installation/`). An admin switches it on
  under Settings → Backup; it is off by default, because it holds the data of all users. It has a
  password of its own – the app makes one with 64 characters – and keeps the newest of each of the
  last 7 days, 4 weeks and 3 months (adjustable). “Verify backup” also checks the newest one, the
  status page shows it, and notices warn when it is not written.
- **Restore in the setup wizard.** A new, empty installation can read a full backup in: upload it on
  the wizard's first page, enter its password, and users, mailboxes, settings and everything else are
  back. An archive of an older version is brought up to date; one of a newer version is refused.
  Nothing that was under way comes back to life: no waiting mail is sent, every session ends.
  The originals of the mails are not part of it – they are in the archives of the mailboxes.
- **Restoring into an installation set up by files.** A full backup can now also be read into an
  installation that has a `config.yaml` – where the setup wizard never opens – as long as it is
  empty: open `/setup?step=restore` on the computer the app runs on.
- **Bring originals back.** After a full backup was read into a new installation the app knows all
  mails, but their originals are in the archives of the mailboxes. “Bring originals back” on the status
  page puts them back: only what is missing, each one compared with its checksum, as often as needed.
  Archives that lie only in a cloud storage are skipped and named. In the setup with separate
  containers the backup service now gets write access to `data/raw` (and nothing else) for this –
  `docker-compose.yml` changed. What the archives did not hold is then looked for on the mail server
  by the next synchronisation of each mailbox; a mail is only taken if it is byte for byte what the
  app knew.
- **Restore test for the full backup.** A button on the status page reads the newest full backup in
  completely – into a place of its own in the database, which is removed again. It shows that the
  archive really goes back into a database; nothing of the installation changes.
- **Backups are verified by themselves.** After every daily run the app now verifies what it wrote –
  one archive per mailbox with some mails compared with the originals, the newest full backup – and
  then reads the newest full backup in for a test. Until now both only happened when an admin pressed
  the button, so the dot at the Status icon could show a result from long ago. Two switches under
  Settings → Backup, both on. A result older than two days while its switch is on turns the dot
  yellow; with a switch off the status page says that nothing is verified automatically.
- **The verification covers the address books.** The newest archive of every address book is tested
  completely and both files in it are read; the status page lists them. A full backup that lies only
  in a cloud storage counts as not tested instead of failed.
- **Backup at a glance.** For admins the Status icon in the menu bar carries a dot for the state of
  all backups – mails, address books, full backup: green, yellow or red with a sign and the number of
  things that are not fine; a click leads to the backup section. The section fetches itself again
  (every 60 seconds, every 5 while something runs), says what time its state is from and highlights
  when that is out of date. A mailbox whose archives lie only in a cloud storage now says when it was
  last verified, and counts as fine as long as it is fetched without errors.
- **Full backup switched on, none written yet.** The dot at the Status icon turns yellow until the
  first full backup exists, and the switch in the settings says what it waits for: the backup, its
  password, or the next run. A run asked for right after a change of the settings now works with
  the new settings.
- **Shuttle in the menu bar.** Shuttle has its own entry at the top, on every page and in the menu
  on a phone, with the number of transfers that wait for you. Users without a mailbox of their own
  find it there too.
- **Shuttle: a reminder before files end.** A receiver who has not fetched every file, and the sender
  while a receiver has fetched nothing, get a notification before a transfer ends. Each user turns it
  off or chooses 1 to 7 days ahead behind the gear on the Shuttle page (on, 2 days by default); from
  then on the time left is highlighted in the conversation. Database migration 0054.
- **Shuttle: in the share menu on Android.** The installed web app stands in the share menu of the
  device: files shared from the gallery or a file manager wait in the device, and are uploaded like
  files chosen on the page as soon as a conversation is picked. For this the service worker is now
  registered on every page and answers one request, the share menu's.
- **Shuttle: a way in for a shortcut on a phone or tablet** (first part). Under Settings → Devices a user
  makes a password for a shortcut. With it a device asks whom it can send to, hands over files (one
  request per file, cut and sealed while it arrives, 2 GB at most) and sends the transfer – it reads no
  transfer and fetches no file. Only while devices are switched on, over HTTPS.
- **Shuttle: the shortcut for iPhone and iPad, ready to add.** Settings → Devices offers the shortcut as a
  file and, right after a password is made, a set-up code (address and password in one) with a copy
  button. The shortcut asks for that code once while it is added; the file itself holds neither. It is
  built and signed with `tools/make_shortcut.py` (macOS). Help explains the steps.
- **Shuttle: the page keeps up.** It looks for new transfers when it comes back to the front, when a
  notification about Shuttle arrives, in the list of conversations too (so far only inside one), with
  a refresh button, and on touch devices by pulling down at the top. Nothing is loaded anew, so files
  that are being uploaded stay.
- **Shuttle: the sender sees how many files were downloaded.** A transfer with several files says
  “2 of 5 downloaded” until the recipient has all of them; the tick comes after that. On the page
  of a contact the section for sharing is called *Share*, like the menu.
- **Shuttle with a WebDAV store: two installations in one folder leave each other alone.** New
  pieces carry a mark of the installation, and tidying up deletes only what carries it (or belongs
  to a file from before the change).
- **Shuttle: the list of unwanted files knows more kinds** – further scripts (`*.py`, `*.wsc`, `*.jnlp`
  …), set-up and profile files (`*.inf`, `*.mobileconfig`, `*.msc`), further shortcuts and add-ins
  with macros (`*.xll`, `*.xlsb`). A name is compared as it would run: other widths of the same
  letters and a stream behind the name (`setup.exe::$DATA`) no longer pass. As before an admin can
  allow a pattern again.
- **Address book: filters with three states.** Every filter above the list is off, “with” or
  “without” – one click moves on – and all that are on apply together. Besides the tags and “on my
  devices” there are filters for telephone number, e-mail address, postal address, birthday and photo,
  and for what is shared by you, with you, and with each person. A filter that would change nothing
  or leave nothing goes pale. The choice is in the address of the page; the older links still work.
  On a phone the filters are behind one button.
- **Address book: shares are seen in the list.** A contact you share shows the profile picture of the
  person, with an eye (read only) or a pencil (edit) below; several people overlap. A contact shared
  with you shows the giver's picture and what you may do. A whole address book that is shared is said
  once above the list.
- **Remove a tag from several contacts.** With several contacts selected in the address book,
  **Remove tag** takes the tag you enter away from all of them, also where it is set on one of
  their addresses or domains. Mail that already has the tag keeps it.
- **Sharing contacts: three changes.** The receiver decides for each user whether tags that come
  along become tags of their own (Sharing contacts → *Tags from …*, on by default). Who ended
  sharing asks again instead of connecting alone; the other one accepts. A user who was disabled
  stays on the page while sharing with them is on, so that it can be ended. The page of a contact
  says where sharing starts while nobody is connected yet.
- **Address book on a phone.** While selecting, one line stays on top with the count and
  *Actions*; the actions open on demand. Boxes that pick rows are larger, settings in Shuttle are
  switches. Settings → Devices has *Copy* at the password, the calendar address, server and address.
- Address book: the row of links above the list is now a **More** menu next to **Add contact**.
  **Recently deleted** stays visible beside it while it holds something.
- **Protected subjects in the mail list.** An encrypted mail whose subject is only “...” on the
  way can show its real subject in the list before you open it: Settings › Encryption › Mail list,
  off by default. The app then decrypts such mail as soon as it appears in a list; only the
  subject is stored, sealed with the key of your key ring, and search, AI, MCP and notifications
  do not see it. Mail over 5 MB shows the subject after it was opened once. Admins can lock the
  switch for everybody. Migration 0059.
- **Attachments: a row of small pictures, and a viewer to leaf through.** Pictures and PDF files of
  confirmed contacts stand as small pictures above the text instead of in full size; before, the
  text of a mail with four attachments began three screens down. A click – also on *Preview* next
  to any attachment – opens the file over the whole page, with arrows, keys and swiping through
  all attachments that can be shown, as in Shuttle.
- **Device passwords: where they were last used.** Settings → Devices shows for every device,
  calendar subscription and shortcut not only when but from where it was last used (country or kind
  of network, as in the sign-in log). After a change of your password the page says that these
  passwords stay valid and where to remove them.
- **Device passwords: a message when one is used from another country.** Sent with the other
  messages about the account; an admin switches it off under Security → *Notify at once about*. It is on,
  also where the choice was stored before.
- **Writing: a note at the recipient** when the name before an address mentions another address
  or stands in the address book with another one. Only a note – nothing to confirm.
- **Writing: text a mail hides is left out of the quote** in replies and forwards – parts
  switched invisible, type of size 0, transparent or in the colour of its background, moved out
  of the picture. Not every way of hiding is recognised.
- **Unsaved changes are named.** Pages that save with a button – security, notifications, AI, users,
  brand detection, a mailbox – show a bar at the bottom as soon as something was changed: the
  section, *Save* and *Discard*. *Save* is the main button on all of them. Changes in a second
  section survive the saving of the first (never a password).
- **The app's own icons instead of emoji**, at about fifty places: lock, warning, star, AI, mail,
  attachment, the buttons of the editor, the set-up wizard. Where the colour means something it
  stays in every theme – star orange, lock green, warning amber, traffic light red, yellow, green;
  AI takes the accent of the theme. Appearance → *Coloured icons* (on) switches all of them to the
  colour of the text.
- **Keyboard and screen readers:** Appearance → *Keyboard shortcuts* switches the keys of one
  character off; the box that selects a row shows itself to the keyboard; the closed drawer of the
  mailboxes is out of the tab order; Esc closes it and the menu; a link skips to the list; the
  short message is announced; every view has a heading; the buttons of the editor have names.
- **Setting up a one-time code on the device that shows it:** a link that opens the authenticator
  app, the key to copy, and a sentence on what is needed. A passkey refused because the app was
  opened by an IP address says so. The invitation page is laid out like the sign-in.
- **Inviting: the view to start with.** The admin chooses it with the user name; *simple* is
  preselected (it was *expert*). Existing users keep theirs. A user without a mailbox sees “No
  mailbox connected yet” with a button instead of “No messages”.
- **Errors are pages of the app.** Not found, wrong address or wrong input answered a browser with
  raw JSON. Now there is a page with the menu and a way back, in the user's language; scripts get
  JSON as before, with the app's own texts translated.
- **The sign-in page follows the language of the browser** until it knows who signs in, like the
  invitation page.
- Help: the order of mailboxes, the preview of attachments under “Views”.
- **Help: a picture of the backup section.** The help page on backups shows the status page with
  last run, last verification and the full backup.
- **Demo data:** the mail “Fotos vom Wochenende” carries three drawn pictures and a PDF.

### Changed

- **Containers hardened:** `docker-compose.yml` and the quick start run the app without any of the
  kernel's special rights, without a way to more rights, and with a file system that can only be
  written in the mounted folders (`no-new-privileges`, `cap_drop: ALL`, `read_only`). `/tmp` is a
  volume on disk. An existing installation gets this with the new compose file; if you mount
  further folders yourself, they stay as they are. To take it back, remove the three options.
- **The image is built from locked versions:** `requirements/*.txt` name every package with its
  version and checksums, the base image and the actions of the workflow are named by checksum and
  commit. Two builds of one commit are the same. Newer versions arrive as pull requests of
  Dependabot; `tools/lock.sh` writes the lock files (after a change of `pyproject.toml`, too).
- **The image runs on Python 3.15** (was 3.12); the tests run on the same version. Nothing to do
  for an installation from the image or the compose file.
- **`mail-analyzer-admin` speaks English** like the other commands (help, messages of `auth-reset`).
- **SQLite is for one person:** several users need PostgreSQL, as both Docker set-ups have it. On
  SQLite the Users page says so.
- **`MA_ADMIN_NETWORKS` also covers** the installation's switches under "AI & MCP" and the
  sign-in statistics of all users: from elsewhere an admin has there what any user has.
- **Search:** at most 20 words and phrases per search (filters do not count); on PostgreSQL a
  statement of the web process ends after 60 seconds (`MA_STATEMENT_SECONDS`).
- **About** shows the data folder, Python and system, the database and the protection level to
  admins only.
- Answers no longer carry the header `server`.
- **Tablet upright and zoomed windows: two columns.** Between 761 and 1100 px the app showed three
  columns and left the message a strip about 230 px wide. Now it shows list and message; the
  mailboxes open with ☰ as on a phone.
- **Simple view on a phone: two large buttons.** The open mail shows *Archive* and *Trash* with
  their names, 44 px high. Reply, forward, move, flag, read, junk and the report are in the menu
  “⋯” next to them. The expert view keeps its bar.
- **Writing on a phone stays in the tab.** Reply and “New mail” no longer open a tab the app
  cannot close; after sending the list comes back. On a computer the editor keeps its own window.
- **Tabs of a mail scroll sideways** when they do not fit (nine tabs in German did not), with a
  fading edge where there are more. The short message no longer covers the bar of the selection.
- **Mailbox form in the blocks of the settings:** groups, rows, switches instead of boxes to tick;
  on a phone the label stands above its field. The last two file fields of the browser (import of
  a key, import of the settings) are buttons of the app.
- **Dark design:** boxes to tick, radio buttons, lists and scroll bars are dark; a mail of plain text
  is shown dark (a mail in HTML keeps its white page); hits of a search are readable; the short
  message at the bottom stands out. The bar of the browser follows the brightness.
- **Easier to read:** borders of fields and the switched-off switch have a contrast of 3:1; the
  pills DKIM, SPF, DMARC in the list carry ✓, ✕ or !; long names of tags are cut with “…”.
- **One look:** the four kinds of dialogs share padding, corners and shadow; headings of pages have
  one size; the link back reads “‹ name of the page” everywhere; *Mail* in the menu is also marked
  on newsletters, the comparison and the drafts. Eleven style rules no page used are gone.
- **Long mail lists scroll smoothly.** Rows out of view are neither laid out nor painted, so a
  list of 500 mails per page scrolls on a phone as a short one does. When new mail arrives while
  you are far down the list, the position can shift a little.
- **Selecting several contacts no longer gets lost.** While **Select** is on in the address book,
  a click anywhere on a row or card selects the contact instead of opening it, and selected rows
  are highlighted. The tab remembers the selection: leaving the page and coming back keeps it
  until you choose **Done** or run an action. To open a contact or call a number from the list,
  choose **Done** first (Cmd/Ctrl-click still opens in a new tab).
- **Known sender goes by the time of arrival.** “Earlier mail” was told by the app's own number,
  and the first retrieval reads the inbox before the archive: right after setting up, every
  newsletter counted as an unknown sender (advice “mark as junk” instead of “unsubscribe”, and the
  traffic light with it). Now the time the mail arrived at the mailbox decides.
- **Adding a mailbox: messages anybody can read.** An address of a provider the app does not know
  selects “Other provider” and shows the fields for the server instead of failing on *Save* with
  words of the code. *Test connection* names the cause – user name or password, server name,
  encryption, reachability – with what the server said in brackets.
- **A shared contact no longer takes a warning away by itself.** A contact another user shares
  with you is in your address book without your doing. Until you say **I know this contact** on its
  page, mail from its addresses is checked like mail from a sender who is not in the address book:
  the warnings about a look-alike of a known domain and about the name of one of your own contacts
  stay. When the owner adds an address later, the contact asks again.
- **A device no longer deletes a contact for its owner.** When a phone or tablet deletes a contact
  that somebody shares with you for editing, the contact only leaves your address book and stays
  away; the owner keeps it. Deleting it for everybody is done in the app, on the page of the contact.
- **Shuttle and Bcc.** With a recipient in Bcc the files of a mail travel as attachments: in Shuttle
  the other receivers would have seen who else got the transfer.
- **A full name field says so.** The names of a device, a calendar subscription and a shortcut end
  after 64 characters; the page now says that when the field is full instead of stopping silently.
- **Larger targets on the phone.** In the Shuttle viewer the arrows lie on the edges of the picture
  and are 44 px wide, so the picture uses the full width. *Refresh* and the “×” that removes a file
  from the list are easier to hit, and the bar of letters beside the address book also reacts a
  finger's width to its left.
- **Phone:** a long sender address in the simple view wraps instead of being cut off; the first
  tap on *Filter* opens the filter; the pages "Link check", "New mail?" and the report fit the
  screen. The green verdict has its green tint and border again.
- **Texts say what holds.** AI access is read-only with one named exception (tags, if you allow
  them), and the page says that the AI check of unusual sign-ins asks a provider on its own. A mail
  with several sender lines is “a sign of forgery”, no longer “a forgery attempt”; links are not
  visited “during the check” (one-click unsubscribe is the exception); encryption protects against
  everybody without the recipient's key; admins do not see other people's mail “in the app”, and
  the help names what they can do (backup password, reset a sign-in). The counter of fended-off
  sign-in attempts has one wording. The setting for the name of the app says that the name is
  visible before signing in.
- **One word for one thing.** German: *Mailprogramm*, *einfache Ansicht / Expertenansicht*,
  *Postfach*, *Zugangsschlüssel*. English: *sign in* (not log in), *Junk*, *address book*,
  *confirmed*, *Appearance* for the section of the settings, *mail program*; “the app's own
  check”, “custom” and “your own” instead of “own”. Withdrawing a key is called *Withdraw* in
  English as well: the app stops publishing the key, it writes no revocation.
- **English for every text:** errors of the logo, S/MIME, key and MTA-STS checks, of an AI provider
  and of pages that refuse a request. “1 link, 1 attachment, 1 hop, 1 key”.
- **Text quoted from a mail stays as it is** in the English interface: link text, display names and
  file names are no longer run through the translation.
- Old stored texts are reworded for MCP and the assistant, too. 92 unused entries left the
  translation table.
- **Texts:** *About* names the connections the app makes by default (mail servers, DNS, sender
  domains for MTA-STS and brand logos, country and network data), `SECURITY.md` lists the last one
  too. Hints on encrypted mail and the help say what a program needs to read it. The example of
  an AI question uses a fictional network operator. The warning on signing in through Home Assistant
  says what to do: keep *One factor* and protect the admin accounts there with two factors. An
  unreachable AI provider is reported as such, without a name.
- **Help reachable from three more pages, and one set of words.** Settings → Shuttle, the full
  backup in the settings and the backup section of the status page have the small “?”. The English
  texts say *download*, *time limit*, *recipient*, *restore* and *sync* throughout; the German ones
  *geladen* and *Gerätepasswort*.
- **Texts and help put right.** What the list of unwanted files in Shuttle does and does not do, how
  the look-up of known malware works (in the background, at most 450 files a day), what counts
  towards your space, what happens in a WebDAV store that is shared or switched off, who can get at a
  backup password of your own, and what is shared with a contact are now said as they are. The help
  for Shuttle, backup and the status page follows the pages as they are today. Messages no longer
  name the system a refused program is for.

### Security

- **A burst of sign-ins no longer stops the app.** A sign-in step opened a second
  database connection inside the first; about thirty at once emptied the pool, and every page
  hung for 30 seconds or answered with an error. Now at most four factors are checked at a
  time, a failed try counts before the check (so requests sent together no longer slip past the
  wait per user name), and a request that finds no free connection gets "busy, try again" (503).
  Errors nobody expected carry the security headers too.
- **Long header fields are cut before they are read.** A sender line, `To`, `Cc` or
  `Subject` of 100,000 characters kept the whole process busy for minutes. A header field is
  now read up to 10,000 characters (about 300 recipients); the original file keeps every byte.
- **The limits against guessing count an IPv6 network, not every single address.**
- **An app key is published only for a mailbox that works.** Any user could set up a
  mailbox with somebody else's address, create a key for it, and all users then encrypted mail
  to that address to this key. A key now gets into the directory only once the mailbox has
  signed in at its server, and never for an address another user has a key for. A fingerprint
  you compared also holds against the directory. What remains: a user who runs a mail server
  of their own can still let a mailbox with any name sign in there.
- **One-click unsubscribe needs the sender's own signature.** A valid DKIM signature
  of any domain over the two header fields was enough, so a forwarded mail could carry another
  address for the app to call. The ways "mail" and "web page" are offered as before.
- **"reply to all" that follows `Mail-Followup-To` into another domain** is noticed
  before sending, like a `Reply-To` of another domain.
- **Ending the other sessions also ends web push on every browser** that was not
  switched on in the session that stays – also one that kept its notifications after signing
  out. The same with a new password and with "No, that was not me".
- **"Was it you?" is asked only in a session known for a while.** A single new
  network counts as usual, so an intruder who came in that way could answer for the user. The
  session's network and kind of device must have been known a week before the sign-in asked
  about (or it is the home network).
- **A link without the two slashes is checked like any other.** `https:///host`,
  `https:/host`, `https:host` and the same with backslashes open that host in a browser; the app
  now reads them the same way, so every link check applies (other target than shown, IP address,
  user part, punycode). A web link whose target cannot be told is a finding of its own.

### Fixed

- **A backup run could shrink or remove archives when originals were missing in the app.** If
  the data folder was lost or empty while the database still knew the mails, the next run wrote the
  archives anew without those mails, or removed them as no longer needed – the only copies left. Now
  an existing archive stays exactly as it is while an original it should hold is missing, nothing is
  tidied away for that mailbox, and the run reports the mailbox as not backed up.
- **Mails written in the app were missing from the backup.** When the server filed the very
  same copy under "Sent", the app kept counting the mail as "sent from here" and the backup left it
  out, although it lay in a folder. The backup now takes every mail that lies or lay in a folder of
  the mailbox. The next run writes the archives concerned anew.
- **A database read in with `pg_restore` on a fresh server lost the second layer between the
  users without a word.** A dump does not hold the database role the rules work through; the app then
  ran every statement as the owner. Every start now makes the role and its rights again if they are
  missing, and the status page warns if the database user may not do that. `docs/SETUP.md` says what
  to expect from `pg_restore`.
- **A mail can no longer stop the list or the worker.** A `Date` header far outside our time (the
  year 9999, say) is now treated as no date – before, such a mail made the mail list answer with an
  error and, on Postgres, ended the analysis of all new mails. Dates already stored that way are
  cleared when updating; the date of delivery stays. A failure with one mail no longer ends the
  analysis of the others. And an HTML mail made of nothing but `<` characters no longer holds up
  the worker: preview line, search text and the quoted text of a reply are now made in linear time.
- **Restoring a mail** no longer takes another mail with the same header lines and other
  content for the one it looks for. Removing a mailbox for good answers "not found" for a
  mailbox somebody else has.
- **`z` after archiving or deleting takes the move back.** Opening the next mail marked it as
  read, and `z` took that back instead of the move. *Unread* on the open mail now stays: loading
  the mail again no longer marks it as read at once.
- **A mail with a character set that cannot be decoded** (`charset=undefined`, a NUL in the
  name) opens like any mail with an unknown character set instead of answering with an error.
- **Smaller fixes after the review.** Files shared into Shuttle from another app wait for the user
  who shared them only; somebody else signing in on the same device no longer gets them offered.
  The import of contacts names a file that is neither vCard nor CSV as such, stays on the import
  page, and counts only photos the app can read. A full backup counts the mailboxes of
  `config.yaml` too, and after a restore the first step says to put that file back. The restore
  step of the set-up wizard follows the language of the browser until one is chosen. Pale filters
  in the address book are readable and say whether all or none of the contacts have the property;
  the file choosers of import and restore are buttons of the app; on a phone the page for devices
  puts each value under its name.
- **Fixes after a review of what is new since 1.10.0.**
  - Uploading a profile picture of your own did nothing; it is sent again as soon as the file is chosen.
  - Shuttle: the small picture of a blocked file is no longer served; “all as ZIP” answers with an
    error instead of an empty archive when the cloud storage does not answer, and counts as fetched
    only then; the files of a deleted user leave the disk at once; the limits for room and number of
    transfers hold against requests at the same moment (PostgreSQL); at most two pictures are drawn
    at a time; the time left is rounded instead of cut (“7 days” right after choosing 7); the
    settings ask to sign in again like the other settings pages, and a stored WebDAV password is not
    sent to a newly entered address or user name.
  - Address book on devices: a sync token that is no number is answered as unknown instead of with
    an error; a card whose photo is an address no longer removes the stored photo; a request with
    very long property names is refused; the address book is called “Contacts” for users with the
    English interface.
  - Full backup: after restoring, the status page no longer shows the checks and tests of the old
    installation; the restore test on SQLite says how much it read in; header, key and enclosed
    files of an archive are read up to a limit; what a run that was cut off left in the temporary
    folder is removed at the next start.
  - English interface: “{n} files”, “Used: … of …”, and the messages of restore and verification that
    carry values now have an English text.
  - On a phone the buttons and tables of the backup section and the history of Shuttle stay inside
    the screen.
- On the address book's list and on a contact's page the menu bar showed no profile
  picture.
- No more warning “Multiple rows returned” in the log of the worker.

## 1.11.0 – 2026-12-26

**Before updating:** the update changes the database (migrations 0036 to 0053) – save the database and
`data/secret.key` first (commands in [docs/SETUP.md](docs/SETUP.md#backup)). The database is updated
automatically when the app starts. On an archive with mail the new search index is then built in the
background; until it is ready the search uses the old one. Mails are not checked again.

### Added

- **Profile pictures.** Every user has a profile (Settings → Profile, or a click on the picture in the menu
  bar): one of 29 pictures that come with the app, an own picture, or – with nothing chosen – the initials
  on a colour of their own. Some pictures move; own moving pictures (GIF, WebP, PNG) keep moving. An
  uploaded file is never kept: the app cuts a square, draws the picture anew and stores nothing else the
  file carried. The picture stands in the menu bar in place of the name, next to names in Shuttle
  (conversations, groups with two pictures and a count), in the admin's list of users and where contacts
  are shared – there always still. The profile page also lets everybody set their own display name and
  leads to password, second factor, sessions and the other settings of one's own. The picture is part of
  the export file and of the address book backup.
- **The login page shows who signs in.** After the first factor the login page shows the user's picture
  and name, and now their own colour theme too (its stylesheet used to need a finished sign-in). Before a
  factor was right it shows nobody's picture, also with a single user; a sign-in refused for its risk still
  looks exactly like a wrong password. The picture is a sign to recognise, not a protection against a
  forged page that passes the sign-in on – that is what passkeys are for.
- **Shuttle: files for other users.** Users of one installation hand each other files that do not travel as
  mail attachments: choose or drag them into the Shuttle page, pick who gets them and for how long. Files are
  uploaded in pieces (an upload that broke off goes on), lie encrypted and without their names in a store of
  their own, and are deleted when their term is over. The recipients get a mail with a link – opened in the
  app, the files are right under the mail –, a count in the sidebar and a notification. Senders see who
  fetched the files, can extend the term or delete a transfer for everybody; recipients can remove it for
  themselves or mute a sender. Admins set limits per file, per user and in total, the terms, and where the
  store lies (`MA_DROP_DIR`, for example a disk of its own); files in Shuttle are not part of the backup.
- **Shuttle: a WebDAV store for the files.** The encrypted pieces can lie in any store that speaks WebDAV;
  the app's own disk then only keeps the newest and most recently fetched files (a local cache of a size
  you set), so most downloads stay fast. New files are available at once and are copied to the store in the
  background; what was deleted or is over its time is removed there, too – also from the store's trash
  folder, which "Check the connection" finds by itself. The store sees neither names nor content.
- **Shuttle from the mail editor.** A mail that goes only to users of the installation can take its files by
  Shuttle instead of as attachments: a switch "As attachment / By Shuttle" with the term sits below the
  files. The mail then carries the writer's text and a note with a link; in the receiver's app the files are
  right under the mail. A file that is too large for a mail is offered Shuttle instead of being refused.
  Each user sets what happens by default (always by Shuttle, only what is too large, never by itself) and
  whether the mail names the files. Undoing the send takes the files back; with a recipient from outside the
  files go as ordinary attachments. Terms of up to a year can be offered.
- **Shuttle: looking at files.** Pictures, videos and PDF files are shown in the app: a viewer to leaf
  through the pictures and videos of a transfer (keys, arrows, swiping), videos with jumping, PDF page by
  page. Photos in HEIC are shown as JPEG and can be downloaded as JPEG in full size (one by one or all in
  the ZIP), the plain download stays the unchanged file. Lists show small pictures, stored encrypted next to
  the files in the app's own directory, also when the files themselves lie in a WebDAV store. "Download all as ZIP" fetches a transfer in one go; the archive is made
  while it is sent and kept nowhere. The kind of a file is read from its content, never from its name; only
  known kinds are shown, everything else is a download. An admin can switch the preview off. Photos in HEIC need
  the optional extra `heic` (`pillow-heif`; with Docker `MA_HEIC=1` and a new build): it is not part of the
  published image, because its ready-made packages contain libraries under LGPL and an encoder under GPL.
  Without it such photos are downloads like any other file.
- **Shuttle: unwanted files.** Programs, scripts, shortcuts, disk images and documents with macros are
  refused by the name of the file – a built-in list of patterns that an admin extends or relaxes – and
  programs also by their content, so that renaming does not help. The sender is told which pattern applied.
  Optionally, and off until an admin enters a key of their own, the app asks an online database of known
  malware about the checksum of each file (nothing else leaves the installation); a file known as malware is
  blocked for everybody with the reason shown. A file the database does not know is never called clean.
- **Shuttle: uploading starts when files are chosen.** On the Shuttle page files go up at once, while the
  form is still being filled in and more files are added; "Send" names the recipients and sends – pressed
  early, it sends as soon as everything is up. What was uploaded but not sent waits in the form. A stage in
  the colours of the theme shows it: an electric train at its platform takes one parcel per file and leaves
  when the transfer is sent; the line under the menu carries a light while files go up. The switch
  "As attachment / By Shuttle" in the editor is a two-part button, Shuttle has a train as its icon.
- **Shuttle: conversations.** The Shuttle page shows people and groups on the left and the transfers of the
  chosen one as boxes on the right – yours on one side, received ones on the other, the newest at the
  bottom – with the form to send right below them. Sending to several people at once makes a group, for
  everybody in it; a group stays in the list until you remove it. On a phone the list comes first, then the
  conversation. The link of a mail opens the conversation at its transfer. Sending no longer reloads the
  page: the new transfer appears in the conversation when the train has left, and the list and the
  conversation refresh by themselves while the page is open. A gear holds one's own settings for Shuttle:
  how the files of one's mails travel, whose transfers notify, and the history. Two more figures stand on
  the platform of the stage.

- **Address book: cards.** Two symbols above the list switch between the list and cards with picture, name,
  organisation, first number, first address, place and tags; the choice is remembered per user, and search,
  filters and the selection work in both. What an address is called no longer looks like a state.
- **Address book: the sender's logo as photo.** A new contact made from a mail that shows the logo of its
  sender takes the logo as its photo where it can be drawn (not one with lettering) – drawn once, a picture like any other from then on (new dependency:
  `resvg-py`).
- **Address book: a tidier page.** Birthdays, sharing, tidying up, import and export and the trash are one
  row of links above the list; nothing is left below it. "Tidy up" collects the app's suggestions (possible
  duplicates, contacts of one domain, names to split) on one page, with one number for what is open. A
  suggestion that is meant as it is can be left: it is not made again and not counted, until it changes.
  Import and export have a page of their own.
- **Address book: you choose which contacts go to your devices.** A switch per contact, two actions for a
  selection of contacts and two filters in the list decide what phones and tablets are given; a contact
  taken off the devices disappears there with the next exchange and stays in the app as it is. Each user
  decides whether new contacts go to the devices right away. **By default they do not:** a contact made
  in the app, imported or shared by somebody stays in the app until you release it. Contacts that are in
  the address book at the update stay on the devices, and a contact made on a device is there from the start.
- **Address book: birthdays.** A list of the next birthdays with the age the person reaches; if you wish,
  a hint in the app and a notification (each with its own setting, off by default; quiet hours apply), and a
  calendar that calendar programs subscribe to through an address with a secret key – with the age in the
  title of each entry. A switch per contact leaves a birthday out. The calendar exists only while the
  address book for devices is switched on and over HTTPS.
- **Address book: photos in the app.** Add, change and remove a contact's photo on its page; the app
  draws it anew (at most 512 × 512) and drops what a camera wrote into the file.
- **Traffic light: two more reasons for yellow.** A sender that uses the name of one of your contacts but
  writes from an address that is not theirs, and a sender whose domain begins like a domain you know but
  belongs to somebody else (`bank.example.fremd.example`). The same rule in lists, reading pane,
  statistics, notifications and MCP.
- **Writing: recipient cards always show the address,** not only the name taken from the mail answered to.
- **Sharing contacts: several at once, and a notification.** A selection of contacts can be shared (or no
  longer shared) in one go; a request to share and its acceptance are announced through the user's
  notification channels.
- **Address book: sharing contacts between users.** Users of one installation can share contacts with
  each other – single contacts or the whole address book, for reading or for editing, optionally with the
  expected authentication and the tags. Two users first agree once (one asks, the other accepts); a no is
  remembered and cannot be asked again, and either side can end it. The receiver gets the contact in
  their own address book, kept in step by the app; with “for editing” their changes reach the owner and
  everybody else. Notes are never shared. On devices, contacts shared for reading are in a second address
  book that devices cannot change.
- **The address book on phones and tablets (CardDAV).** Devices can keep the address book in step with
  the app directly: contacts added, changed or deleted on a device are in the app and on the other devices,
  and the other way round – names, e-mail addresses, telephone numbers, postal addresses, web pages,
  birthday, note and photo. Every device gets its own password (Settings → Devices), made by the app and
  shown once; it opens only the address book for devices, never the app, and can be removed on its own.
  What only the app knows – expected authentication, tags, domains, addresses not reviewed yet – stays in
  the app. A contact deleted on a device waits in the trash. The whole feature is off until an admin
  switches it on, and its addresses exist only with user accounts, at least one mailbox, over HTTPS and
  once a user added a device; otherwise they answer like any address the app does not have.
- **Address book: a trash for deleted contacts.** A deleted contact stays under “Recently deleted” for
  30 days and comes back with everything it had – addresses with their expected authentication, tags,
  domains, numbers, postal addresses and photo. After that the app removes it for good.
- **Address book: several contacts at once.** “Select” above the list lets you tag, export or delete
  several contacts in one go.
- **Backup of the address book.** With the backup switched on, every user's address book is saved as well:
  an encrypted archive for each day on which something changed (the last 30 days, before that the last
  one of each month for a year), with the contacts as a vCard file with photos and in the app's own
  format with tags, expected authentication, domains and the trash.
- **Address book: import with a preview, from vCard and CSV.** The import reads vCard 2.1, 3.0 and 4.0
  (also older files in the Windows encoding) and CSV files as address book programs, mail services and
  phones export them, with German or English headings: names, e-mail addresses, telephone numbers, postal
  addresses, web pages, birthday, note, categories and photo. A preview shows what would happen before
  anything is saved: new contacts, contacts that get additions, and what is skipped. An import only adds –
  it fills empty fields and never overwrites – and can be taken back as a whole. Categories become tags
  only on request. What a card holds that the app has no field for is kept and written out again.
- **Address book: photos, full vCard export, possible duplicates.** Photos of contacts are drawn anew by
  the app (JPEG, at most 512 × 512, without the data a picture carries along) and shown in the list and on
  the contact page. The vCard export carries all fields and the photo, for all contacts or those of one
  tag. “Possible duplicates” lists contacts with the same name or a telephone number in common; merged as
  the same person, the contact that stays takes what it lacks, with undo. For sorting by family name the
  app offers to split names into given and family name – you tick where that is right.
- **Address book: telephone numbers, postal addresses and more.** A contact now holds several
  telephone numbers and postal addresses, each with a label, plus given name, family name, organisation,
  job title, birthday (with or without a year) and web pages. A contact no longer needs an e-mail address:
  a name or a telephone number is enough. The contact page saves each of the new fields at once, with undo
  for removed entries; a tap on a number calls it on a phone, and a button copies name and postal address.
  The list shows the organisation and the first number, finds contacts by number (however it is written),
  town, postal code, street and organisation, and can sort by family name and show names as “family name,
  given name” (per user). Merging contacts takes numbers, postal addresses and web pages along and gives
  them back on undo. The app's own export (Settings → Export & import) carries the new fields (format
  version 2; version 1 files are still read). AI clients (MCP) and the assistant do not get the new fields.
- **Filter any view by tags:** a “Tags ▾” button above the message list narrows the current folder or
  view (such as All inboxes) to messages with one or more tags – any of them or all of them – or to
  messages without a tag. The choice shows how many messages carry each tag in this view. A click on
  a tag in the list or in the open message filters by it at once, a second click removes the filter.
  A search applies on top of the filter and starts in the filtered view. The filter ends when another
  folder is opened; “Tag filter when changing folders” under Settings → Appearance → Message list
  keeps it instead.
- **Tags of the current view in the sidebar:** the sidebar lists only the tags that occur in the open
  folder, view or search, with their number there, and a click filters it. “All messages” lists every
  tag. To see every tag everywhere and jump to all its messages as before, switch off “Show only the
  tags of the current view” under Settings → Appearance → Sidebar.
- **First contact:** the open message says when the app has no earlier message from the sender's address,
  and whether confirmed messages from the same domain came in before. It is a neutral note; the traffic
  light stays as it is.
- **Tags from the address book:** tags on a contact, a domain or an address are added to new messages from
  there – only if the message is authenticated as usual, so a forged one does not get them. A tag you
  take off a message stays off. Existing messages get the tags on request, with undo. The address book
  can be filtered by tag; export and import include tags and domains.
- **Whole domains in the address book:** “+ Whole domain” in a confirmed message, or in the contact. New
  addresses from there join the address book by themselves when their message is confirmed, up to 250 per
  domain, and are marked “new” until you keep, tag, move or remove them under “Review”. Until then
  external content, direct links and notifications for contacts do not apply to them. For free mail
  domains this is off at first.
- **Unsubscribe from newsletters:** “Unsubscribe …” in the open message, for confirmed senders you know. The
  app asks first and shows where the request goes: one click (RFC 8058, only if a DKIM signature covers the
  header fields), a prepared message you send yourself, or the web page. With unknown senders it advises
  marking the message as spam instead. Statistics → Newsletters lists all newsletters with their number of
  messages, and whether messages keep coming after you unsubscribed.
- **Overview of newsletters:** also in the sidebar, below “Contacts” (hide it with a right click or in the settings).
  Sort by number or latest message, search, show more than the first 200. A click on the sender shows the
  messages of exactly this newsletter; the new search filter `list:` does the same.
- **Letters in the address book:** a bar from A to Z jumps to the contacts; on the phone it is at the right
  edge and follows the finger. Letters without contacts are grey.
- **Merge contacts of the same domain:** a preview shows all contacts that come together, each can be left
  out. Addresses, notes and tags are kept, and no address gets tags it did not have before. The last merge
  can be undone. For free mail domains nothing is selected at first.
- **Preview of attachments:** “Preview” next to pictures (PNG, JPEG, GIF, WebP) and PDF files shows them in the
  app; the download stays next to it. PDF files are drawn as pictures in a frame of their own, without access to the
  app or the network: links, scripts and forms in them do nothing. For confirmed contacts in the address book
  previews open by themselves – on by default, also after the update; switch it off under Settings → Appearance →
  “Show attachments from confirmed contacts right away”. No preview for red messages and suspicious attachments.
- **Tag several messages at once:** “Tag …” in the selection bar, or the key `t` (for the selection,
  otherwise the open message). Ticks show which tags all selected messages carry, a dash those only
  some carry; typing finds a tag or creates a new one, Enter adds it. Undo – in the notice or with
  `z` – leaves alone messages that had the tag before. Works in read-only mailboxes too, as tags
  stay in the app.

- **Links in messages:** choose when the app asks before opening one – for all links, only for
  suspicious ones, or never. Links from address book contacts open directly if the message is
  authenticated as usual and nothing is suspicious about the link; this can be switched off. In the
  expert view links stay switched off, unless you allow them.

- **A name of your own for the installation:** Settings → Features → “Name of the app”. It appears at
  the top left, in the browser tab and on a phone's home screen, for all users.

- **Order of the mailboxes:** arrows on the cards under Settings → Mailboxes move a mailbox up or down,
  “Sort by name” sorts them all (2 before 10). The order applies wherever mailboxes are listed, such as
  the sidebar, status, statistics and senders, and every user has their own. New mailboxes are added at
  the end. For a new message, the first mailbox that can send is preselected as the sender.
- **Restore deleted messages:** “Restore …” in a message that is gone from the mail server, and for
  several at once under “Deleted on server”, puts the stored copy back into the mailbox – into the
  folder it was in before the trash, or another one you choose. It keeps its date, tags and results,
  and nothing is created twice if the message is still there.
- **Empty the trash:** “Empty trash …” above the list of a trash folder and in its right-click menu
  deletes the messages from the mail server for good, after a question that names the mailbox and the
  number. Copies stay in the app under “Deleted on server”. Messages of which the app has no complete
  copy stay in place. It keeps running when the page is closed, and can be switched off per mailbox
  (“Allow emptying the trash”).
- **Attach files by drag and drop:** drop them anywhere in the editor window, or paste a screenshot or
  copied files. Every file shows its progress and can be cancelled; files that are too large are
  named before the upload starts.
- **Recipients as cards:** remove one with ×, click it to change it, paste several addresses at once.
  An invalid address turns red with the reason; one whose domain looks like a known one turns yellow.
- **Write plain text in the normal font:** new setting under Settings → Appearance → Writing, off by
  default. It changes only the text field, not the message sent.

- **Searching made easier:** suggestions while you type – contacts, senders, tags, filters and your recent
  searches, which stay in the browser and can be cleared or switched off. A button next to the field opens a window
  with sender, period, mailbox, tag and more, so no filter has to be known by heart. Active filters are labels above the list that
  can be removed with ×, and the number of hits is shown. When nothing is found, the app says which change would help.

### Changed

- Address book: importing a vCard file now shows a preview first; cards without an e-mail address are
  imported too, and an address that is there already no longer makes the import skip the rest of its card.
- **Searching without reloading the page:** the search, its place, its order and turning pages only replace the list;
  the open message stays, and the back button leads through the searches. The header of the list is more compact, and on the phone
  the field takes the whole width while you type.
- **New search index:** umlauts and their spelling are the same (“müller” finds “Mueller”), as are accented and
  plain letters. Names of attachments are searched, also with the new filter `filename:`, and shown in the list. In subject and
  sender a word of four letters or more also finds longer ones (“rechnung” finds “Jahresabrechnung”), and a domain also finds
  messages sent to it. After the update the index of an existing archive is built in the background; until
  it is ready the search works as before. This can take some minutes and briefly needs free space
  for a second index.
- **The search finds more, and exactly what you ask for:** a word also finds longer ones that begin with it (from three
  characters on). Quotes search for exactly these words in this order. `-word` and `-"a phrase"` exclude, `OR` (now
  only in capitals) means one of the words – everywhere the same, also in decrypted messages and for the AI. A domain or an address also finds the
  messages sent from there. Saved searches keep working; their free text can find more than before.
- **Faster search by relevance:** the message text is no longer read a second time for sorting. Whole words come before
  beginnings of words, newer messages slightly before older ones. The page links then say “Back” and “Next”.
- **Search filters:** `von:`, `an:`, `betreff:`, `nach:` and `vor:` work as well, dates also as `01.02.2025`. For a
  typing error such as `form:anna` the app suggests the right filter. `is:unread` no longer counts messages that
  are in no folder any more.
- **The page of a contact** saves every change at once and says so; errors stay at the field. Removed
  addresses and domains come back with “Undo”. Tags are suggested in their colours, rarely needed settings
  are folded, and a “?” explains every term.
- **Buttons of the open message:** all with text or all as icons, depending on the width of the reading pane –
  like the menu, and no longer depending on the density.
- The menu at the top has icons and marks the open page more clearly. When the window gets too narrow
  for the texts, it shows the icons only, with the name on hover; the search field keeps its room.
- The editor has a bar with a large “Send” button and “Attach files” that stays in view: at the bottom,
  on a phone at the top. The text field uses the full height of the window.
- After “Send” the app says that the message is sent on its own and the window can be closed. Undo is
  also possible in the outbox. Until it is sent, a message is listed in the outbox only, no longer in
  “All messages”, the search and the drafts; after that it appears in “Sent” within seconds instead of
  minutes. A message that could not be sent is announced above the message list.
- Shortcuts in the editor are shown as the keyboard in use names them: Ctrl+B on Windows, ⌘B on a Mac.
- The question before a link opens (“This link leads to …”) is a dialog in view, instead of replacing
  the message at its very top. The message stays where you were reading. New: “Copy address”.
- Questions such as “Delete saved search?” now appear in the app's own dialog instead of the browser's:
  in the chosen theme and language, with a button that says what happens. For actions that delete or
  remove something, “Cancel” is preselected. A wrong link address in the editor no longer means
  starting over; the dialog stays open and says what is wrong.
- With an active tag filter, archive, move, trash and the other actions on a grouped conversation act
  only on its messages that match the filter, not on hidden ones.

- **Faster lists on large archives:** the check for senders that resemble a known domain runs once per
  page instead of twice and asks the database for all senders together. With 90,000 messages, lists
  and searches that took one to three seconds now take about half a second; the statistics are about
  three times as fast. The traffic lights stay the same.
- The browser keeps the app's styles and scripts instead of loading them again with every page. After
  an update it fetches the changed ones at once.

### Fixed

- **Attachments above about 36 MB were refused although an admin had raised the limit in the app.** The
  check of a request's size only knew the limit from the configuration file.
- Access keys for AI programs (MCP) are now checked for their purpose: a key made for something else is
  never accepted there.
- Address book: error messages in the user's language. Errors of the address book pages (unknown contact,
  an address or domain that belongs to another contact and others) appeared in German for English users.
- Address book in the dark theme: text in the fields was black on dark or white. Fields now take the colours
  of the theme on every page.
- Messages just archived, deleted or moved could come back in the list for up to 20 seconds, when the
  list was being updated in the background at that moment. On the mail server they had been moved.
- The numbers next to “Deleted on server” and “Uploaded” in the sidebar were always 1.
- A message sent while an attachment was still uploading went out without it. Sending now waits.
- Enter in the subject or a recipient field sent the message. Now only the button or Ctrl/⌘ + Enter does.
- “Send anyway” after a warning, and saving after “Undo”, were refused with “This draft has been saved
  elsewhere in the meantime”.
- The address book buttons in the editor were black on dark in the dark theme.
- With the question before links switched off, links in the simple view did not open at all. This
  setting now becomes “Only for suspicious ones”.
- Links in plain-text messages that stand in angle brackets or quotation marks no longer take the
  closing character into the address.
- Links that jump within a message (such as a newsletter's table of contents) work.
- Clicking a tag in the sidebar found nothing when its name contained a quotation mark.
- Help: the buttons in an open message that stands for a conversation in the list act on the whole
  conversation in that folder; the help said they act on the message shown only.

## 1.10.0 – 2026-12-08

**Before updating:** the update changes the database (migration 0035 removes the stored copies of
earlier analysis results that are never read) – save the database and `data/secret.key` first
(commands in [docs/SETUP.md](docs/SETUP.md#backup)). On a large archive the migration runs for
several minutes while the app starts. Mails are not checked again.

### Added

- **Sidebar to your liking:** each user chooses which entries stand above the mailboxes – All
  inboxes, Contacts, All messages, Deleted on server, Uploaded, Drafts, Outbox, Saved searches and
  Tags – under Settings → Appearance → Sidebar, or with a right-click on an entry or group heading
  (“Hide in the sidebar”). Hiding “Uploaded” also removes the “Upload message” button and dropping
  files on the window; uploaded messages stay. Hidden views remain reachable through search and
  links. In upload-only mode (no mailbox) “Uploaded” stays, as it is the main view.
- **Tags stay manageable:** the “Tags” and “Saved searches” groups in the sidebar fold like the
  mailboxes, with their number on the folded heading. The most used tags come first; from 11 tags
  on only the first 8 show until “Show all”, from 12 on a “Find tag …” field filters them (case and
  accents don't matter, Enter opens the first match), and a switch sorts them by name instead. Tags
  no message carries any more stand pale at the end. Order, “show all” and folding are remembered
  per browser. The counts of folded mailboxes now sit on the right like all other counts.

### Changed

- **Reading pane – the buttons stay in one place:** archive, junk, trash, move, read/unread and flag
  now sit in a bar at the very top of the open mail, above the subject and the verdict, and stay
  visible while you scroll. They no longer move with the height of the verdict, so you can go
  through mail after mail clicking at the same spot. Reply, reply all and a “Forward ▾” menu
  (normal, with attachments, as attachment) sit on the right; the report, saving the report and
  “Download .eml” moved into the “⋯” menu. Every button has a line icon – archive, junk and trash
  the same as their folders in the sidebar – and the toggles keep their width when they switch. In
  a narrow pane or with compact density only the icons show; the name is in the tooltip. In
  read-only mailboxes the buttons stay in place, greyed out. Under the recipients the pane now
  says where the mail lies, with the mailbox's name and the folder in plain words.
- **Analysis results take less space:** each update of the checks stored its results next to the
  earlier ones and kept all of them, although only the newest is ever read – after several updates
  up to six copies per check and mail, often most of the analysis data. Now the newest replaces the
  earlier one, and migration 0035 removes the copies already stored. On a large archive it runs for
  several minutes while the app starts. Postgres reuses the freed space for new data;
  `VACUUM FULL analysis_result` returns it to the system at once (the table is locked meanwhile).

### Fixed

- **Moving old mail:** before moving a mail the app compares the server's header block
  with its own copy. For some (mostly older) mails a server can return the header block in another
  form than the stored one – blanks at line ends dropped, a blank added after the colon, non-UTF-8
  characters replaced, additional header lines – so such mails could not be archived, moved or moved back (the app
  reported that the mail on the server does not match its copy). In that case the app now fetches the whole mail
  and moves it only if it is byte for byte the stored copy. The header comparison itself is not
  loosened; a different mail at the same place is still refused.
- **The same mailbox twice:** a double click on “Save” when adding a mailbox sent the form twice
  and set the mailbox up twice. When one of them was removed, its messages stayed in the app's
  archive as intended – but also in “All inboxes”, so every message showed up twice, once without
  the mailbox's colour; set up again, the mailbox got a new internal id and fetched everything
  once more. Now “Save” sends the form only once, and a mailbox that is already set up
  (same server and user name) is not added a second time. Setting up a removed mailbox again
  carries on with the old one – nothing is fetched again; history, colour and backup carry on.
  “All inboxes” and “Contacts” show only mailboxes that are set up (removed ones stay in “All
  messages” and the search), and in “All messages” the colour stripe comes from a set-up mailbox.
  A mailbox removed while it is still fetching stops after the current batch instead of fetching
  all of its messages. Mailboxes left over this way are listed on the Status page under “Mailboxes
  no longer set up” and can be removed for good there.
- **Umlauts with SQLite:** SQLite (local development, tests, demo) only folds A–Z to lower case. So
  giving the tag “Ärger” a second time failed with an error, “ärger” became a second tag, and
  searches missed mails whenever a capital umlaut was involved – `tag:ärger` did not find “Ärger”,
  `from:MÜLLER` not “Müller”. The app now gives SQLite the same lower-case rule as Postgres.
  Installations on Postgres were not affected.

## 1.9.0 – 2026-12-06

**Before updating:** the update changes the database (migrations 0033: what the DMARC check rests on, and
0034: notifications) – save the database and `data/secret.key` first (commands in
[docs/SETUP.md](docs/SETUP.md#backup)). After the update every mail is checked again in the background;
until then a green light shows grey. For web push the worker needs outgoing HTTPS to the notification
services of the browser makers, and a reverse proxy must pass `/sw.js` and `/manifest.webmanifest`
through unchanged.

### Added

- **Notifications:** the app tells a user at once about new mail that matters to them and about
  unusual things happening to their account (Settings → Notifications, help page "Notifications").
  - *New mail:* each user chooses from whom (address book / also everybody they wrote to / everyone)
    and with which traffic light. Both must match, so a forged mail with a contact's address (red)
    stays silent while red is off – the default. Only mail that is new in the inbox and unread;
    several mails arriving together become one notification; quiet hours; sender and subject, sender
    only or just "New mail".
  - *The own account:* an unusual sign-in, a sign-in refused although the password was right, a
    changed password, passkey or second factor, a new access key and a new device for
    notifications. An admin decides which are sent (Settings → Security → "Notify users"); the user
    concerned receives them and cannot switch them off. Never an IP address, and never to a device
    that was only registered in the sign-in in question.
  - *Web push:* notifications in the browser without any further app (the app can now be installed
    to the home screen). The text is encrypted all the way to the browser (RFC 8291, signed requests
    after RFC 8292, built on `cryptography` – no new dependency). The app only sends to the
    notification services of the browser makers; admins can add host names. Signing out ends web
    push on that device unless the user chooses to keep it. Ending other sessions – also with a new
    password, "No, that was not me" or a reset by an admin – ends web push on the devices switched
    on in them, so an intruder's browser gets nothing more.
  - *Home Assistant webhook per user:* an admin enters it under Settings → Users; the text is
    readable in Home Assistant, the help says so. Example automation in `docs/HOME_ASSISTANT.md`.
  - The worker needs outgoing HTTPS to the notification services; a reverse proxy must pass
    `/sw.js` and `/manifest.webmanifest` through unchanged. Database migration 0034.
- **Removing a mailbox for good:** a mailbox that is no longer set up but still has mails in the
  archive gets a "Remove for good" button on the status page ("Mailboxes no longer set up"). It
  deletes what came only through this mailbox; mails that are also in another of your mailboxes
  stay. With a tick the backup service deletes this mailbox's backup archives as well – without it
  they stay in the backup folder.
- **Help section "Backup folder in a cloud storage"** and a hint in the backup settings as soon as
  the app finds archives that are not on the computer (admins, until "Understood").

### Fixed

- **A mailbox that was removed no longer raises a notice:** the notice "not synchronising for more
  than 24 hours" counted mailboxes that had long been taken out of the app, and could not be got rid
  of. Only mailboxes that are set up count now, and a mailbox that never fetched anything leaves
  nothing behind when it is deleted.
- **The notice names the mailbox** (up to three by name, then "and n more") and leads to its card on
  the status page – in the app and in the webhook.
- **Backup into a cloud folder no longer fails on the instructions file:** when the cloud storage had
  taken the file off the computer, the whole run stopped with "Resource deadlock avoided". The file
  is now written as a new file and can never stop a run; it is called `README.txt`, is in German and
  English and names the format only. The old `LIESMICH.txt` is removed.
- **Backup verification with archives that lie only in the cloud:** it takes archives that are on
  the computer – also when a file is only partly there – and shows "Not verified" for a mailbox
  without one, instead of an error.
- A file that cannot be read because it lies only in the cloud is said in plain words. After an
  aborted run the status no longer shows the numbers of the run before, and mailboxes that were not
  backed up get one line each with the reason.

### Changed

- **Domain review of the analysis** (every statement checked from a postmaster's point of view):
  - *DMARC:* a fail stays red, but its wording follows the policy the domain enforces (`p=none`,
    `pct=0` or `t=y`: "may be forged"; quarantine/reject: "very likely forged"); green says whether
    DKIM, SPF or both confirmed. DNS errors are `temperror`, several DMARC records `permerror`. A
    fail checked more than 30 days after delivery without a result of the provider is yellow with a
    hint, and the time of the own check is shown. A provider's pass against the own fail is yellow,
    a provider's fail red. `np=` and `t=y` are honoured. Database migration 0033.
  - *DKIM and ARC:* an analysis upgrade keeps the earlier verification instead of checking again
    with today's keys; `l=` warns only when the body really is longer than the signed part;
    `rsa-sha1` is not verified (RFC 8301); a terminated ARC chain is "fail – chain broken".
  - *Route, TLS, BIMI, uploads:* TLS is "recognisable" rather than "encrypted"; headers below the
    entry point are marked as written by the sender, a forged `Authentication-Results` there is
    named; no web requests (WKD, MTA-STS, BIMI) for senders known only from uploads; a BIMI logo
    needs `sp=` for a subdomain and no test mode.
  - *Brand detection:* one rule for list, reading pane, statistics, MCP and BIMI. The mailbox
    domains of mail providers are never a brand's domain (only their system addresses are). Short
    names count as a whole word in any spelling, except those that are ordinary words as well;
    look-alike letters of other scripts are seen; a brand's domain in the display name counts like
    its name; the sender's own address in the name names no brand. New admin page
    **Settings → Brand detection**: more domains per brand, built-in entries switched off, own
    brands, system addresses and sender domains exempt from the check (only with DMARC pass).
  - *Links and sender line:* a domain with umlauts is information only, mixed scripts are a hint
    (UTS #39); links rewritten by a mail gateway are compared with the target inside them; a sender
    line without a complete address is a hint, not a forgery.
  - *End-to-end encryption:* compressed OpenPGP messages are unpacked and read, and what cannot be
    unpacked never counts as encrypted; after decryption a signature by an unknown key says so; a
    fingerprint compared with the sender counts as confirmed; a protected subject and protected
    headers count only with a valid signature.
  - *Sign-in protection and AI:* the AI never gets text a browser wrote (a device the app does not
    recognise goes out as "unknown"); "Private network (VPN)" instead of a product name, for the
    whole range 100.64.0.0/10; an AI "inconspicuous" on a red or yellow light says "The traffic
    light still decides."
  - *English:* every text the analysis stores has an English form; traffic-light reasons translate
    their values.
  - The analysis version goes up: after the update every mail is checked again in the background,
    and until then a green light shows grey.
- **No statements about other products in the app:** hints no longer say what a particular mail
  program or provider cannot do – they say what is needed instead (for example "a program with
  OpenPGP"). Such statements age with every update of the other product. The interface no longer
  names other companies' products; settings, set-up and help name them only where it helps with a
  concrete step (exporting a key for Thunderbird, an app password for Gmail).
- Example and demo data (the preview when setting up, screenshots, help pictures) use fictional
  companies only.
- The status page recognises a backup folder in other cloud folders too (OneDrive, Dropbox,
  Nextcloud …), not only in iCloud Drive; otherwise it says "no cloud folder detected".
- Help and README carry a short note that the trademarks mentioned belong to their owners.

## 1.8.2 – 2026-12-06

No database changes; update as usual (`docker compose pull && docker compose up -d`).

### Security

- **Invitation links are used up in time:** a link stayed valid until its last step ("Show codes and
  log in") was clicked – even when password and second factor were long set up and the person was
  already signing in normally. Whoever got hold of the link later (chat, mail, a proxy log) could use
  that last step to sign in as the new user, or add a factor of their own, until the link expired.
  Now the set-up only goes on in the browser that chose the password, and the first sign-in uses the
  link up.
- **Deleting a user also deletes their sign-in history:** single sign-ins (with addresses), daily
  counts, warnings and trips of a deleted user were left behind. With SQLite a new user could get the
  same number and inherit the "Was that you?" questions and the places counted as known.

### Fixed

- **Buttons in a warning work again:** "Allow the country for 14 days" and "End session" in the banner
  asked for the security factor first and then forgot what you wanted. After the factor a short
  confirmation page now carries the action out and leads back to where you were.
- "Allow the country" is only offered when the country was the reason for the warning.
- Answering "Was that you?" or acting on a warning returns to the very page you were on (with the
  selected mail), not just to the start of the list.

## 1.8.1 – 2026-12-06

No database changes; update as usual (`docker compose pull && docker compose up -d`).

### Security

- **No open redirect after signing in with a passkey:** the target after the sign-in ("next") may no
  longer contain tabs or line breaks. Browsers drop them from an address, so a prepared link could turn
  `/<tab>/evil.example` into `//evil.example` and send you to another site right after a genuine passkey
  sign-in (also the "Cancel" link when asked to sign in again). Redirects by the server itself were not
  affected.

## 1.8.0 – 2026-12-06

**Before updating:** the update changes the database (migration 0032: sign-in history) – save the
database and `data/secret.key` first (commands in [docs/SETUP.md](docs/SETUP.md#backup)). The background
service downloads the free country and network data of DB-IP (about 20 MB in `data/geoip/`) once a
month; switch it off under Settings → Security if you don't want it.

### Added

- **Sign-in history:** every sign-in and every fended-off attempt is recorded with country, network
  (home network, Tailscale, provider, data centre, privacy relay, Tor) and kind of device – looked up
  only on the server, in the free [DB-IP](https://db-ip.com) databases (CC BY 4.0). Failed attempts
  are stored one by one up to 1000 a day, beyond that only counted. Single events are kept 90 days
  (adjustable), the daily counts a little over a year.
- **Statistics → Sign-ins:** sign-ins and fended-off attempts per day, where attacks come from,
  countries, networks and the latest events; admins see every user and who has no second factor yet.
- **Unusual sign-ins are noticed:** every sign-in with the right password is compared with the user's
  earlier ones – country, network, device, time of day, impossible travel, data centres and Tor. Only
  trusted sign-ins teach the app what is usual; the home network and Tailscale are always usual.
  - *Unusual* (level 1): allowed; the admin is told, and the user is asked later "Was that you?".
  - *Probably a break-in* (level 2): a passkey or code is asked for in addition – also for "password
    only" and for sign-ins through Home Assistant. A user without either is refused (default) or let in
    with an immediate warning (admin setting). A refusal looks exactly like a wrong password.
  - **Allowed countries** (Settings → Security, e.g. only DE) and **trips** (a country for one user or
    everybody until a date; one click in a warning allows it for 14 days).
- **"Was that you?"** – asked at the next ordinary sign-in, never in the unusual session itself.
  "No" ends that sign-in's sessions, warns the admins and only then suggests a new password and a
  passkey; "Yes" teaches the place. Similar sign-ins are answered together.
- **Warnings for admins:** a banner at the top (with "Allow country for 14 days", "End session",
  "Seen"), a list on the status page and optionally a **Home Assistant webhook** – each switchable,
  the events for the webhook selectable, with a "Send test" button. The webhook gets kind, user,
  country, time and a link – never an IP address; it follows no redirects and never delays a sign-in.
- **AI as a second opinion (off by default):** for unusual sign-ins the admin can let one of their AI
  providers judge – a local one (Ollama) or, after explicit consent, a cloud provider. The AI gets
  features only (country, kind of network, kind of device, hours, counts – never the IP address or
  browser text; the settings page shows an example), may only raise the level, never lower it, and is
  given 4 seconds; each question counts towards the admin's daily AI limit.
- **Notices about the installation** (same banner, status page and webhook), settled by themselves when
  the cause is gone: unusually many failed sign-ins (over 500 a day and ten times the usual),
  distributed guessing against one user, password spraying, a mailbox that has not synchronised for a
  day, a failed or old backup, little free space, old country data, a background service that no
  longer reports, a proxy that forwards but is not trusted (`MA_TRUSTED_PROXIES`), requests from
  outside without HTTPS.
- Help: "Sign-in protection" with pictures of the warning, the question, the settings and the
  statistics.

### Changed

- **Fended-off attempts no longer worry anybody:** the note after signing in appears only in the
  expert view, can be switched off right there ("Don't report any more") and no longer advises
  changing the password – whoever types a wrong password does not know the right one.
- With several users a failed sign-in says "User name or password wrong" – it never reveals which
  of the two was wrong or whether the name exists.

## 1.7.1 – 2026-12-05

No database changes; update as usual (`docker compose pull && docker compose up -d`).

### Security

- **Exporting a private key:** the form suggests a random passphrase (five groups of four characters,
  about 99 bits; "Put into both fields") and refuses the sign-in password. OpenPGP keys for Thunderbird
  and GnuPG must use the iterated SHA-256 method of the v4 format, which graphics cards try out quickly –
  the passphrase is what protects the file.
- S/MIME `.p12` exports use 600 000 PBKDF2 rounds instead of 20 000 (checked with the macOS keychain
  and NSS, which Thunderbird uses). The checksum over the file keeps 2048 rounds; the library offers no
  setting for it, so here too the passphrase carries the protection.

## 1.7.0 – 2026-12-05

**Before updating:** the update changes the database (migrations 0028 to 0031) – save the database and
`data/secret.key` first (commands in [docs/SETUP.md](docs/SETUP.md#backup)). Only mail with an S/MIME or
OpenPGP result is checked again in the background; DKIM, SPF and DMARC results stay as they are. Keys made
with 1.6.0 switch to the compatible kind at the next sign-in or unlock (same fingerprint).

### Added

- **Sending without encryption is up to the admin:** two new switches under Encryption → For this
  installation decide whether users may send a single mail without encryption and whether they may
  switch automatic encryption off per own sender address. Without permission a mail is always
  encrypted when a key is known for every recipient – checked on the server, for admins too.
  "Encrypt after all" encrypts a single mail with one click.
- **Export of the own private keys** (expert view, admin switch, on by default): OpenPGP as `.asc`
  protected with a passphrase the user chooses (at least 12 characters; v4 keys with AES-256 and
  iterated S2K, v6 keys with AEAD and Argon2id), S/MIME as `.p12`. Only after the security factor,
  written to the access log, "last exported on …" at the key. Never unprotected.
- **Look-up at keys.openpgp.org** (admin switch, off by default): while writing, for recipients
  without any other key. HTTPS with TLS 1.2 or newer, public addresses only, no redirects, size and
  time limits, results cached (found: a day, nothing: an hour), a limit per user. Keys found there
  count as unconfirmed and are not used for automatic encryption until confirmed.
- **Confirming keys:** "Check fingerprint" (while writing, in the Encryption tab of a mail, at the
  contact) shows a correspondent's fingerprint in groups of four and as a QR code; "Matches" stores
  the confirmation for the user. Levels: confirmed automatically (app users), by the domain (WKD),
  by you, unconfirmed (Autocrypt, keyserver). When the key of a confirmed address changes, the app
  warns and stops encrypting automatically until the new fingerprint is confirmed.
- **"Only readable in the app"**: a quiet line above encrypted mail (readable in the app and in mail
  programs with OpenPGP), "Do not show again", back under Display → Notices; a card in the
  simple view of the encryption page.
- **Sign-in security:** sessions show whether an address is from the home network, a private network
  (Tailscale) or external, and mark a new address or device; after signing in the app reports failed
  attempts since the last visit. `MA_LOGIN_MAX_PER_IP` sets the limit per address; repeated
  lock-outs within a day last twice as long each time (up to a day), and a browser that signed in as
  that user before is not kept out by address limits. Optional `MA_ADMIN_NETWORKS` keeps the security
  area and the administration to the given networks (off by default).
- Tabs above a mail explain themselves on hover; the help explains the technical tab names.
- **Three kinds of OpenPGP keys:** new keys are "compatible" (v4, announcing SEIPDv1 only), so
  Thunderbird and GnuPG up to 2.4 can read mail to them. The expert view offers v4 with SEIPDv2 and
  post-quantum v6. Keys made before switch at the next sign-in or unlock: the self-signatures are
  issued again (same fingerprint), the key directory and the WKD copy follow.
- **Another mail program with a key of its own:** when a mail from one of your own addresses (DKIM or
  DMARC aligned) offers a different key, Settings → Encryption says so – export the app key to that
  program, or mark the key "mine too" after comparing the fingerprint (security factor). Mail to the
  address is then encrypted to both keys, never to that key alone. Off unless chosen, can be removed,
  at most three per address.
- **Attached public keys** (Proton, Mailvelope, Outlook add-ins) check the mail's signature and are
  used like Autocrypt keys for authenticated senders; shown in the encryption tab.
- **WKD while writing:** with "Fetch OpenPGP keys via WKD" on, recipients without a key are looked up
  in their domain's Web Key Directory (cached, limited).
- **Own sent mail** (stored when sending, or in a Sent folder from an own address) gets a grey "sent
  by you" light instead of red DKIM/SPF/DMARC results and stays out of the statistics.
- Home Assistant app on a phone: a clear hint instead of "Cancelled" for passkeys, help for phones.

### Changed

- Encrypted mail with a protected subject shows "🔒 Encrypted subject" in lists and in the outbox
  instead of "..."; the outbox no longer keeps the real subject (earlier entries are replaced). The
  admin switch and the help explain that encrypted mail with a hidden subject is more likely to
  end up in the recipient's spam folder.
- Encrypting with a blind copy: the compose window says that every recipient sees how many keys the
  mail was encrypted to. The compose form fits a phone's width.
- Signatures: signing times in local time, signature parts no longer listed as attachments, "signed,
  cannot be checked" when no key is known, "signature invalid" when a known sender's signature does
  not match.
- S/MIME certificates download as `.pem` (old links still work).
- Encryption page: for an address that has a key, the choice of a further key is folded away – with
  several addresses the page stays short.

### Fixed

- Postgres with row-level security: rolling back to a savepoint after a database error failed, so two
  syncs storing the same new mail at once (a mailbox shared by two users) stored nothing.
- S/MIME signatures with Microsoft's `encryptionKeyPreference` or other unknown attributes (Thunderbird,
  Outlook) are checked instead of "not readable"; S/MIME mail written as BER (Thunderbird) decrypts.
  Mail with an S/MIME or OpenPGP result is checked once more after the update (only that module).
- WKD, MTA-STS and keyserver fetches have a total time limit, not only one per network step.

### Security

- Autocrypt keys are learned only when DMARC passed or a DKIM signature of the sender's own domain
  passed – a valid signature of any other domain proves nothing about the From address and could
  have planted a key for automatic encryption.
- Importing a key, and a further key for an address that already has one, ask for the security
  factor.

### Docs

- README and FEATURES describe encrypted mail and transport security; the help has pictures of
  reading, writing and checking keys, the encryption tab, the protection level and the sign-in
  through Home Assistant (also in HOME_ASSISTANT.md).
- SETUP and SECURITY: real client addresses behind Docker Desktop (proxy natively on the host, PROXY
  protocol), NAT loopback and split DNS, narrow `MA_TRUSTED_PROXIES`; the list of outside connections
  is complete now (MTA-STS and BIMI are on by default).

## 1.6.0 – 2026-12-05

**Before updating:** the update changes the database (migrations 0025 to 0027) – save the database and
`data/secret.key` first (commands in [docs/SETUP.md](docs/SETUP.md#backup)). All mail is analysed again in
the background (pipeline 8). If your `config.yaml` lists `analysis.modules`, add `e2e` and `transport`
(see `config/config.example.yaml`).

### New

- Own OpenPGP keys (off by default, Settings → Encryption): with encryption switched on, every user
  gets a key ring and a key per sender address at sign-in – nothing to do in the simple view. Two
  protection levels, the admin picks the default: *Standard* (keys protected with `secret.key`) and
  *Strict* (only the password, a passkey with PRF or a printable emergency code opens them; the key
  is held only for the session, sealed with the session cookie). Optional emergency access by
  admins per user (off by default, visible to the user). Public keys of all users are in an internal
  directory; keys can be downloaded, revoked and created anew (post-quantum v6 as an expert option).
  `MA_ENCRYPTION=off` switches it all off. Needs `pysequoia` (pinned).
- Reading encrypted mail: an OpenPGP (and, with an imported certificate, S/MIME) encrypted mail is
  decrypted when it is opened – only for the recipient, only in their session, never by the worker.
  Nothing decrypted is stored unless the admin switches on "store decrypted text for search" (never
  with strict protection; switched off, the stored text is deleted). A decrypted mail never loads
  remote content; mail without integrity protection, PGP inside HTML and encrypted parts among other
  parts are not decrypted (EFAIL). The protected subject (RFC 9788) is shown and used for replies;
  the signature inside is checked (app users and WKD keys count as confirmed). The AI assistant and
  MCP see decrypted content only if the admin allows it.
- Sending encrypted: while writing, a line shows whether the mail goes out encrypted. With a key for
  every recipient (app users across all their mailboxes, Autocrypt from DKIM/DMARC-checked mail, Web
  Key Directory) it is encrypted and signed as PGP/MIME, also to the sender's own key, with the
  subject protected as "..." (admin setting). Never automatically with Bcc; "Encrypt" chosen but a
  key missing means the mail is not sent. A reply to an encrypted mail stays encrypted. Expert view:
  encrypt, sign only (OpenPGP or S/MIME), do not encrypt. The own key goes along as Autocrypt header.
- Expert functions: import an existing OpenPGP key (with its passphrase) or an S/MIME certificate
  (.p12) for an own address; the file for publishing a key in the Web Key Directory.
- Confirming the security factor returns to the settings page it was asked for (encryption), and
  confirming with the password also unlocks strictly protected keys.
- Sign-in through Home Assistant (off by default): a small Home Assistant app can hand over a
  signed one-time token (Ed25519, at most 60 seconds, each nonce only once, only for this app's
  address) to `/login/ha`. By default it counts as one factor – it takes the place of the password
  and the user's own second factor is still asked; counting it as the whole sign-in is a separate
  choice and, with several users, needs a second explicit one. Only Home Assistant users an admin
  linked to an existing user get in; no user is ever created. Sessions started this way never
  count as a fresh sign-in for sending and the other sensitive actions. Set up under Settings →
  Security or with `MA_HA_LOGIN`, `MA_HA_PUBLIC_KEY`, `MA_HA_AUDIENCE`; token format in
  [docs/HOME_ASSISTANT.md](docs/HOME_ASSISTANT.md), caveats in the help.
- S/MIME and OpenPGP: encrypted and signed mail is recognised (PGP/MIME, inline PGP, S/MIME
  clear-signed, opaque-signed, enveloped and authEnveloped). Signatures are checked – S/MIME
  against the system's root certificates (optionally own roots), OpenPGP v4 and v6 with keys from
  the sender domain's Web Key Directory (off by default). A lock or seal next to the subject, a new
  tab "Encryption" with method, recipients, algorithms and notes on weak methods, EFAIL patterns
  and header protection (RFC 9788). An invalid signature or a signer who is not the sender makes
  the traffic light yellow; a valid signature is shown as a good reason but never turns a light
  green.
- Transport security: every station is rated (good, outdated TLS, no TLS), `TLS-Required` and
  REQUIRETLS are shown. MTA-STS, DANE (with a validating resolver only) and TLS-RPT of sender
  domains and the domains of your mailboxes are looked up in the background – each can be switched off under
  Settings → Features → Check encryption; HTTPS only, no redirects, public addresses only, cached
  for a week. These checks never change the traffic light.
- Delivery timeline in the Route tab: where the time went (sender, handover, provider, mailbox) and
  likely causes such as greylisting or a queue.
- Statistics: shares of encrypted and signed mail and of sender domains with MTA-STS, DANE and
  TLS-RPT.
- Help pages "S/MIME and OpenPGP" and "MTA-STS, DANE and TLS-RPT"; TLS and route pages updated.

### Fixed

- Backup: the backup state was read after its database session was closed, which left a
  transaction open under Postgres and could block maintenance such as schema changes.

### Security

- Web Key Directory, MTA-STS and BIMI fetches require TLS 1.2 or newer explicitly.
- Passkey registration errors show a fixed message; the library's text goes to the log only.
- The redirect from `/help/<page>.md` applies to plain page names only.

## 1.5.0 – 2026-12-04

**Before updating:** the update changes the database (migrations 0023 and 0024) – save the database and
`data/secret.key` first (commands in [docs/SETUP.md](docs/SETUP.md#backup); the app's own backup holds
the mailboxes, not the database).

### New

- Help center: `?` or "Help" opens pages for every part of the app, laid out like the settings –
  topics on the left, a search across all pages at the top, a table of contents and previous /
  next on each page. New: plain-language explanations of how mail travels, why senders can be
  forged, SPF, DKIM, DMARC, ARC, BIMI, TLS, the mail route, phishing tricks and tracking, with
  small diagrams that follow the theme, screenshots and a glossary. German and English. The pages
  are written in Markdown (`src/mailanalyzer/help/`); screenshots are made from the fictional
  demo data with `tools/help_shots.py`.
- Explanations on hover: technical terms in the analysis (DKIM, SPF, DMARC, alignment, policy,
  HELO, rDNS …), the traffic light and its reasons, findings and the statistics explain
  themselves on hover, keyboard focus or tap – a short text, a small diagram, what the shown
  result means and a link to the matching help page. Small "?" links lead into the help. On by
  default in the simple view, off in the expert view; both and the underline can be switched in
  Settings → Display → Explanations. Pages without explanations load no extra script; the texts
  are fetched on first use.
- Colour themes: standard, rainbow, the logo's colours (red, orange, yellow, green, blue,
  violet), trans and progress, plus graphite and high contrast – each light and dark. A pale mode
  makes the colours quieter, a larger text size helps reading. With an AI set up, a theme can be
  made from a description: only the description goes to the AI, only checked colours with
  enough contrast are kept, at most five own themes. The traffic-light colours stay the same in
  every theme.

### Changed

- One look across the app: shared colours, corner radii and text sizes, one style for buttons and
  focus rings, icons instead of emoji in the navigation and the settings, the current page marked
  in the top navigation. Tables on simple pages sit in cards.
- Drafts and outbox open in the mail layout (list and reading pane) instead of separate pages;
  `/drafts` and `/outbox` lead there.
- Deleting a draft that is already gone, and actions in the outbox, return to the list with a
  message (and the outbox entry still selected) instead of showing raw data. The drafts list
  updates when a draft is saved in another tab.
- Colours: more contrast for secondary text, red text and text on coloured buttons in all themes,
  light and dark – also on selected rows, active entries, chosen cards, tinted sidebars, the
  boxes of the traffic light and the help; outbox and status labels are solid; the pale mode no
  longer pales the traffic light.
- Traffic light: each dot carries a symbol (✕, !, ✓) and the yellow one an outline, so it does not
  depend on colour alone; in the lists it has a text for screen readers.
- Display settings by keyboard: after choosing a theme, brightness, language or text size the
  focus returns to the same field, so the arrow keys go on through the choices.
- Mail with many tags keeps its look: the rewrite that limits deep nesting now follows the
  browser for misnested formatting (no split tables, doubled boxes, swapped colours or text that
  stays bold) and leaves text in `<xmp>` and style sheets as written. The quote of a reply and
  the count of remote content are prepared outside the database session.
- Wording: "mailbox" throughout instead of a mix of account and mailbox; the status page shows
  mailboxes as cards with "read + tidy" or "read only".

- Address book: "Add contact" and the search are at the top of the page; typing in the search
  narrows the list right away. Contacts are listed compactly under their initial letter, with
  labels, the learned confirmation and a warning when the last mail differed; a click anywhere on a
  row opens the contact. The contact page follows the layout of the settings (contact, addresses,
  delete). Import and export can be folded away.
- Settings → Backup: the backup password is no longer saved when leaving the field. It has its
  own form with a repetition field and a confirmation question, because all archives are rewritten
  with it; the same for a user's own backup password.
- Very large, deeply nested HTML mail opens and can be answered quickly: nesting deeper than
  256 levels is flattened before cleaning (the text stays, only that deep formatting goes). A
  1 MB mail of 200 000 nested elements took up to a minute; now well under a second. No size
  limit was lowered.
- Replying to a mail too long for the editor quotes it as text, shortened with a notice, instead
  of leaving the quote out. A draft that is too large for the editor opens as plain text.

### Security

- Trust boundary: the HELO name of a connecting server no longer decides whether a hop belongs to
  the user's provider – the client chooses it freely. A spoofed mail whose server said
  `HELO mx2.<provider>` could make its own `Received-SPF`, `Authentication-Results` or `Received`
  headers count as the provider's and turn green. A hop counts as the provider's only by its
  private IP address or by the reverse-DNS name the provider logged. The connecting address is
  only taken from where the receiving server writes it – never from an address literal as HELO
  (`[10.0.0.5]`), `HELO`/`helo=` notes or ident values in its comment (Postfix, Sendmail, Exim,
  qmail, CommuniGate, Exchange layouts). A hop of the provider whose address cannot be read ends
  the search instead of letting headers below it count. Stored mail is analysed again.
- Deeply nested HTML: the flattening now follows the browser's parsing rules (implicitly closed
  elements, misnested formatting, tables, raw text, tag names with non-ASCII letters), so no markup
  can grow deeper again after it; it takes linear time on any input, and reopened formatting can
  no longer make the cleaned mail many times larger than the original. Formatted drafts are
  cleaned before a database connection is taken.
- AI answers: a provider's answer is read up to 2 MB and its text up to 200 000 characters; a
  JSON object in it is found in linear time. Answers of an unexpected shape give an error
  message instead of an internal error.
- AI limits: every AI call has a total time limit (also for a server that answers very slowly),
  only a few calls run at once (overall and per user), and the assistant makes at most a set
  number of tool calls per answer and per question. All of it is set by an admin in Settings →
  AI. Error pages of a provider are read only in part, compressed answers are not unpacked.
- Anthropic as provider: without an API key of its own the app no longer falls back to keys or
  addresses from the server's environment; the key is needed.
- Login from a known browser: after a successful sign-in the browser is remembered (signed
  cookie, 180 days), and failed attempts of others under the same user name no longer make it
  wait.
- Custom themes: text, links and the text on buttons are checked for contrast on every surface
  they are drawn on – page, sidebars, selected rows, active entries and the pale mode – also in
  dark themes; red, green and amber texts are adjusted to the theme; red, yellow and green are
  never used as the accent (they belong to the traffic light). A theme name cannot carry
  direction overrides; a stored theme keeps its id when the checks change, and the browser
  fetches the new colours at once; an imported list is only looked at up to a few entries.
- Help: diagrams are only used when they contain plain drawing elements; the search index and the
  explanations follow the language (section names in English, cache per language); screenshots
  carry the version; a broken anchor in the address no longer causes a script error.
- When the provider's own `Authentication-Results` say DMARC `fail` at delivery, the app's own
  check can no longer make the mail green: it is yellow ("contradictory"). Such mail does not make
  a sender "known", does not teach a contact and shows no brand logo.
- DKIM `l=` and duplicate headers are judged on the signature that makes DMARC pass. An extra
  valid signature of another domain no longer hides the finding.
- Headers only (pasted or stored): DKIM signatures are now verified over the headers. A made-up
  or altered signature is a `fail` (red for a domain with DMARC) instead of "not checkable".
- Report and MCP: the header section is rebuilt from the parsed headers, so text after an
  unusual header/body separator (none, blanks, NUL, form feed) no longer ends up in it.
- Look-alike tricks: invisible characters (combining grapheme joiner, variation selectors and
  other default-ignorable code points), accents and more look-alike letters (Latin alpha,
  Armenian, Cherokee, Lisu, small capitals, `I` for `l`, `0` for `o`) no longer hide a brand
  name; separators between its letters ("Pay Pal") neither. Link texts: an address in the text,
  ideographic full stops, hidden parts (`display:none`), right-to-left overrides and `<bdo>`,
  and CSS `content:` with escapes, concatenated strings or `attr()` are read the way the browser
  shows them. Numeric hosts such as `https://3232235777/` count as IP links. A domain anywhere in
  the display name is compared with the sender.
- All stored mail is analysed again in the background after the update; SPF keeps the result of
  the time when the connecting IP is unchanged.
- HTML editor: the app's keyboard shortcuts no longer act while typing in the formatted editor
  (`e`, `z`, Delete, `n`, `?` …).
- Setup wizard: a second factor chosen but not finished no longer stays behind as stored state that
  later unlocked the security area for any admin session; "Done" asks to finish it first. Running
  the wizard again needs a fresh sign-in for that.
- Setup of a fresh installation: only the machine the app runs on (loopback, or the Docker network's
  gateway) counts as local; other machines of a private network need the setup token.
- Login: failed attempts are counted per user name and address; the limit for the address as a
  whole is higher, so guessing with made-up names no longer locks out every user behind the same
  address (NAT, Docker Desktop). A password entered without a user name (with a single user)
  counts for that user, like one with the name.
- Known senders and look-alikes: a sender counts as known only from earlier mail on at least two
  different days that passed DMARC, or when you wrote to the address yourself. A new address
  that looks like an older known one (paypa1 for paypal) stays red, however many mails it
  sends.
- Address book: a contact whose mail was signed (DKIM) before is only confirmed with that
  signature; SPF alone no longer counts as a match.
- Known browser: the mark that spares a browser the wait after wrong guesses for its user name now
  ends with a new password, a reset of the login, a user created anew under the same name and
  with signing out. Without an app key the server signs it with a key of its own process instead
  of a fixed one.
- Trust boundary: only private, loopback and link-local addresses count as inside a provider;
  shared address space of internet providers (100.64.0.0/10), Teredo, 6to4 and similar ranges are
  outside.
- After an update, mail whose last analysis is older than the current one shows a grey "still
  being checked" light in the list, the statistics and MCP until it has been analysed again,
  instead of an earlier green. Earlier warnings stay.
- AI answers of any unexpected shape (assistant, connection test, every provider kind) give an
  error message instead of an internal error; so does a second opinion for a mail whose stored
  original is missing.
- Settings: a theme name with a broken character can no longer lock the settings; long lists of
  known tabs from an import are cut; folded vCard lines are joined in linear time (a 5 MB file
  took 11 seconds).
- Help: the search index and the explanations come in the language named in their address; the
  diagrams are written from the checked drawing, not from the file text, and files with
  declarations or processing instructions are refused.
- `mail-analyzer-admin auth-reset --user ""` is refused instead of resetting the first admin.
- Resetting a login (Settings → Users or `mail-analyzer-admin auth-reset`) also revokes the user's
  MCP access keys.
- Postgres row-level security: a user's statements can no longer insert or change rows of
  `message_access` (which messages a user sees); only the app grants access.
- Formatted mail: `<ol start>` only keeps a plain number (a quoted `start="²"` made the reply
  impossible to save); links without `http:`, `https:` or `mailto:` (relative, `//host`) are
  removed.
- Mail rated red in the message view (a new sender whose address looks like a known one, say) is
  quoted as text only, as red mail in the list already was.
- Drafts: an editor that shows an older state (another window, a reload right after typing) can
  no longer overwrite the newer draft – it asks to reload. Unsaved typing is sent when the page
  closes. The text part of a formatted draft always follows its formatted part.
- Outbox: a changed configuration (undo period, accounts) reaches the outbox and the marking of
  the original as answered/forwarded without a restart.
- Sender name with a line break no longer breaks sending; it is stored and sent on one line.
- Malformed input gives an error message instead of an internal error: selection actions, AI help
  in the editor, the contact form, "Add to contacts", tag names, copying to the Sent folder of an
  unknown mail. Copying to Sent twice no longer leaves two copies.
- AI provider address: addresses with a user name, a backslash or anything the check and the
  connection could read as different hosts are refused.
- Address book: saving a contact is all or nothing – an error ("address belongs to another
  contact", unknown expectation) no longer keeps the other changes or leaves an empty contact
  behind; the message is shown in the interface language.
- Undo right after moving mail works with servers that report the new UIDs of `MOVE` in an
  untagged response (most do).
- Address book import: runs outside the request loop with one query for the existing addresses;
  at most 10 000 contacts per file; an address twice in the file no longer fails the import,
  addresses longer than 254 characters are skipped. Export writes every kind of line break in a
  note as `\n`, so a note can no longer hide extra contacts and keeps all its lines.
- Mouse selection: the selection bar floats at the bottom of the list instead of pushing the rows
  down (the next click no longer hits a different mail); a click after dragging over the strip is
  no longer swallowed. In the conversation view an action on a conversation row takes every mail of the
  conversation in that folder, not only the newest.
- AI: parallel first requests of a day no longer fail on Postgres. Settings import: at most 1 000
  new tags per file, written in batches.
- AI pseudonymisation: the display names of recipients (To, Cc) and names in header lines are
  replaced as well, also in the second opinion and the writing help; raw mail is decoded first,
  so names and addresses in quoted-printable or base64 parts are replaced too.
- Backup: very long folder names are shortened with a short hash (file systems take 255 bytes per
  name), so such a folder no longer stops the backup of its mailbox. Cells of the manifest CSV that a
  spreadsheet would run as a formula start with `'`. The restore test lists a mailbox that was never
  backed up as an error instead of leaving it out.
- SQLite: going back to an older version (`alembic downgrade`) with attachments in drafts no longer
  fails on foreign keys; the keys are checked after every migration.
- A mail whose original file is missing (a restore of the database only, say) opens with a notice
  and its stored details instead of an internal error; the original download answers 404.
- Error messages in addresses (`?error=…`) are signed by the app: a link with made-up text shows a
  general message instead.
- Pages without a signed-in user (expired invitation) and the error messages of the AI help follow
  the browser or interface language. The report translates its findings and summaries.
- Settings: the features panel and the protection level are only shown to admins; changing the
  protection level, signing out all other sessions, changing a user's role and disabling a user
  ask for confirmation first. With "Passkey only" and no fallback, the recovery codes section says
  that they do not help.
- Address book: contacts are sorted and grouped by their initial letter without accents (Ä under
  A); the browser's password manager no longer covers the user field.
- Folder names with invisible or direction characters are refused. Account settings are checked
  before deciding whether the server changed. Security headers are sent with the CSRF error too,
  and `/healthz` answers `HEAD`.
- Look-alike senders: a sender whose domain imitates an older known one is red everywhere – list,
  tray, logo, dashboard and the AI tools – not only in the opened mail; an authenticated
  look-alike no longer counts as a known sender. The explanations follow the shown state: an own
  DMARC pass that the provider contradicted reads "contradictory", green without a confirmed
  sender says so.
- Link texts are read as the reader sees them: text hidden or turned around by a style sheet,
  inline `opacity:0`, `font-size:0` or transparent text, a link over only part of an address,
  `quotes`/`list-style` and comments in generated text. Domains in a link text or display name are
  recognised in any script (`paypal.cоm` with a Cyrillic о, in brackets or quotes); link targets
  written in Unicode count as punycode. Brand names are found with any separator (Braille blank,
  middle dot, slash), with more look-alike letters (Coptic, Canadian syllabics, Tifinagh, Hebrew,
  Arabic digits), and a brand joined into a word ("PayPalService") gives a caution. Mails already
  analysed keep their result until they are checked again.
- Sending: a draft is queued only once, also from two tabs or parallel requests; undo and the
  worker cannot both win; an editor with an older state cannot send, and "send again" of an old
  failure no longer replaces a draft that was opened again.
- Database (Postgres): a shared mail row and its analysis results are changed by the system only;
  a user can add an analysis result only for a mail they have (migration 0024). The analysis of an
  uploaded or re-checked mail runs as the system, as in the worker.
- Mail header table and the AI tools end the header section where the mail parser does; the "checked
  afterwards" note for DKIM counts from the delivery, not from the sender's `Date:`.
- Signed error texts are bound to the user, the page and 15 minutes, and the redirect after the
  login drops them; an error no longer contains the name of another contact.
- The setup wizard drops a second factor that was started but not finished at every start, and only
  the first setup unlocks the security area.
- Folders: wrong types or ids give 400, not a server error or "Mail server: …"; AI provider
  addresses must be ASCII (international domains in punycode).
- Address book import: at most 10 000 addresses per file and 100 per contact. Pseudonymisation
  learns the names of every address line (`Resent-*`, `Disposition-Notification-To`, …) and of the
  draft's recipients, matches them regardless of case and spacing, and decodes `&#64;`, `%40` and
  other entities first.
- Backup: the restore test accepts mailboxes with nothing to back up. A foreign-key problem in an
  older SQLite database no longer stops every start (orphaned draft attachments are removed, others
  reported); only new problems after a migration stop it. Stored passwords that cannot be decrypted
  (database restored without `secret.key`) are reported on the status page and in the backup
  settings instead of "none yet".
- Interface: the backup password form stays on the Backup tab; settings errors, click-tracking
  hints and the invitation page follow the language; a mail without its original offers no report,
  download or answer and shows the stored text; after a long press on a touch screen the next tap
  works; attachments are called dangerous only for a critical finding, otherwise "caution".

## 1.4.0 – 2026-12-04

**Before updating:** the update changes the database (migration 0022) – make a backup first.

### New

- Formatted mail: the editor can write bold, italic, underlined and struck-through text, headings,
  lists, quotes and links (toolbar, ⌘B/⌘I/⌘U, ⌘K for links). Settings → Display → Writing sets the
  format of new mail (plain text by default) and of replies and forwards (like the original, always
  plain text or always formatted); "Aa Formatting" in the editor switches it for one message.
  Formatted mail is sent with a plain-text version (multipart/alternative). Everything is cleaned on
  the server with a short allowlist – no scripts, styles, images or forms; links only to https, http
  or mailto. Quoting a formatted mail keeps its text formatting but leaves out images and styles
  (nothing loads from the internet when the recipient opens the reply); mail with a red traffic
  light is quoted as text only. Pasted content is tidied the same way.

### Changed

- Settings: Display, Features, Backup, Export & Import, AI & MCP, Security and Users follow one
  layout – grouped rows with a short explanation under each setting, switches for on/off, options
  that depend on another one are greyed out while it is off, a "✓" at the row that was just saved,
  and a separate danger zone. AI providers, access keys and users are shown as cards; the MCP setup
  guide and the log can be folded away. The side navigation is unchanged.
- Selecting mail with the mouse: a wide strip left of each message selects it (the small box was
  hard to hit); while mail is selected every row shows its box and a click on a row selects instead
  of opening (Esc ends it); dragging along the strip selects several messages at once; "All on the
  page" in the action bar; on phones a long press starts the selection.

### Fixed

- Removing a one-time-code login or a passkey, creating new recovery codes and resetting another
  user's login asked no confirmation question (the question was never shown).

## 1.3.2 – 2026-12-04

**Before updating:** the update changes the database (migrations 0020–0021) – make a backup first.
After the update, stored messages are analysed again in the background (route, provider result,
DMARC, indicators, BIMI – DKIM and SPF are not checked again, so old mail does not turn to "fail"
because of rotated keys).

### Security

- Sender line: the `From` header is read once, before decoding, and that address is used for the
  display, DMARC, indicators and BIMI. An encoded word that decodes to an address
  (`=?utf-8?q?service=40bank.example?= attacker@evil.example`) showed the bank as sender while
  DMARC checked the attacker's domain – now DMARC `permerror` and a red finding.
- SPF: the connecting IP is taken from `Received-SPF`/`Authentication-Results` only when the
  user's provider added them (inside the trust boundary, above the hop that took the mail from
  outside); headers the sender wrote, and all such headers in uploads, are ignored. The provider's
  result shown and used is chosen the same way.
- Traffic light: the `Date` header no longer decides whether a DMARC `fail` is red. A `fail` is
  yellow only when the user's own provider confirmed DMARC at delivery ("confirmed at delivery,
  no longer verifiable today"); otherwise red. Contacts and BIMI logos use the delivery time
  (IMAP INTERNALDATE) instead of `Date`.
- DKIM: a signature with `l=` that does not cover the whole body, and a shown header (Subject,
  To, Cc, Date, Reply-To) present twice without over-signing, are findings ("unsigned content").
- Look-alike tricks: names, link texts and hosts are compared as a reader or browser sees them –
  fullwidth letters and dots, zero-width spaces, soft hyphens, Cyrillic/Greek look-alike letters,
  a trailing dot, `\` in URLs (the browser opens the host before it), image `alt` texts and text
  inserted with CSS `content:`. A DMARC-authenticated domain that merely contains a brand name
  (`paypal-hilfe.example`) is now yellow instead of green; regional banks with many own domains
  match a pattern.
- Report: the message body could appear in the "headers only" report of a mail with LF+CRLF or
  CR line ends.

- Accounts: "new invitation" only for users without a login – for an existing login it handed
  the account over unnoticed; "reset login" now tells the user when and by whom, and an invitation
  link never replaces a password. `mail-analyzer-admin auth-reset` acts on exactly one user
  (`--user NAME`, default the first admin); with several users it keeps the protection level,
  refuses `--disable` and prints a one-time link. Before, it could set the password of any user.
- Setup wizard run again: the protection step no longer replaces an existing login (that is done
  under Settings → Security, with the old password); "no protection" is refused with several
  users; the wizard cannot be finished without the protection step.
- Recovery codes replace the second factor only – at the level "passkey only" a code alone no
  longer signs in.
- Opening wrong invitation links no longer locks the login of that address (own counter), and wrong
  MCP keys from an address no longer lock out a valid key.

- Several users: "flagged" after a reply is set only in the sender's own mailbox, not in another
  user's copy of the same mail; replies and forwards can only use the user's own identities; the
  SMTP password must be entered again when the SMTP server of a mailbox changes; the "known
  domains" cache, the dashboard cache and the trust boundary (own mail servers) are kept per user;
  a changed role takes effect at once.
- Postgres row-level security also covers the user's own row (role and disabled flag cannot be
  changed, an invitation can only be used up) and installation settings (admins only, apart from
  the few keys every user's requests write).
- Known limitation: uploading a file with exactly the same bytes as a mail another user already has
  gives access to that stored copy (mail is stored once per installation) – nothing new is learned,
  since the uploader already has the file.

- AI provider "Anthropic" with an own address: requests go to the checked address and do not follow
  redirects (before, the SDK followed them and resolved the name itself, so a user without admin
  rights could reach internal services); error messages of all providers show only the provider's
  own message, never the page an address answered with.
- Without a login (level "none") the app only answers to `localhost` names and the names in the new
  `MA_ALLOWED_HOSTS` (protection against DNS rebinding). **Opening such an installation by IP address
  or another name now needs that entry**; installations with a login are not affected.

- MCP and assistant below the access level "message text": free-text search only looks at subject,
  sender and recipients – the number of hits revealed what the text contains.
- AI daily limits: each request is counted before it is made (atomically), so parallel requests
  can no longer exceed the limit or lose counts.
- Pseudonymisation also covers addresses with umlauts or international domains and the display
  names of senders and contacts ("Person 1").
- MCP: a JSON-RPC batch holds at most 20 messages, and each one counts towards the limit of 120
  calls per minute.

- Backup: folder names from the mail server can no longer form paths – with `.` as separator a
  name like `jonas/pwned` led out of the user's backup folder (into another user's folder,
  unencrypted). Every archive path is checked against its folder.

- Opening `/compose?to=…` from another page or from a link without the app's own token no longer
  creates a draft; it shows a confirmation page first. The login page only shows its own error
  texts (`?error=` was shown as given).
- "Known sender" and "known recipient" count only mail synced from the user's own mailboxes (and,
  for senders, with DMARC `pass`) – an upload or a forged `From` no longer makes an address known.
- Sending: a retried message counts towards the send limits again; the SMTP greeting no longer
  carries the computer's name; a mail server refused by the network check is "failed", not
  "unclear"; folder names with IMAP special characters (`*`, `%`, `"`, `\`, DEL) are refused;
  "forward as attachment" of a mail stored with headers only is refused (it would send the stub);
  line breaks in names and subjects become spaces.
- Changing the special folders of a mailbox needs a fresh login, like other mailbox settings.

### Fixed

- Backup: an error in one mailbox (folder not writable, …) no longer stops the run – the other
  mailboxes are saved and the status names the failed one; mailboxes added in the app are included
  without restarting the backup service; after a change of the backup password (installation or
  own) all archives are rewritten in the next run, so the restore test does not fail on old ones
  (**the first run after the update rewrites all archives once**); the restore test ignores removed
  mailboxes; a mail whose raw file is missing is no longer listed in the manifest; a mailbox of the
  first admin with the id `users` is saved in `_account-users/`.
- Uploading only the headers of a message (Outlook "internet headers") gave "probably fraud" for
  genuine mail; DKIM is now "not checkable" and DMARC relies on SPF, with a note.
- Error 500 and long computing times: a mail with very many MIME parts is read up to 2,000 parts
  (finding "unusually many MIME parts"; 200,000 parts took minutes); a damaged file in a zip upload
  is skipped instead of failing the upload; "analyse attached mails" takes at most 50; the same mail
  uploaded twice at once no longer fails on SQLite; very long searches, NUL characters, huge ids and
  deeply nested JSON give "400" instead of "500"; the settings import checks types and writes in
  batches (at most 5,000 addresses).
- Interface: analysis texts (route, authentication, findings) follow the interface language; the
  search field's tooltip explains the search syntax; the keys `/` (search) and `n` (new mail) work
  again; Display and AI & MCP settings fit on phone screens; messages show "server not reachable"
  and similar instead of raw error texts; the status page names the reason when the backup service
  did not start (no password, 7-Zip missing, …).

### Known limitations

- The hourly send limit is per installation – one user can use it up for everyone.
- Slow clients (Slowloris): the app relies on the reverse proxy's timeouts; with Apache set
  `RequestReadTimeout` (mod_reqtimeout, on by default), with nginx `client_header_timeout` and
  `client_body_timeout`.

## 1.3.1 – 2026-12-03

No container image was built for 1.3.0 (the test run failed); 1.3.1 is the first image with the
1.3.0 changes. Updating from 1.2.x: read the notes of 1.3.0 below first – make a database backup.

### Other

- Tests: the Postgres tests found their shared helper only when started with `python -m pytest`;
  CI starts `pytest`.

## 1.3.0 – 2026-12-03

**Before updating:** the update changes the database (migrations 0014–0019) – make a backup first
(e.g. `docker compose exec -T db pg_dump -U mailanalyzer -Fc mailanalyzer > before-1.3.0.dump`).
All existing data goes to the first admin; nothing changes for a single user.
`MA_FORWARDED_ALLOW_IPS` is now called `MA_TRUSTED_PROXIES` (the old name is still read).

### New

- Several users on one installation: everyone gets their own mailboxes, mail, contacts, tags,
  searches, drafts, display, AI and MCP settings and access keys – and sees nobody else's, admins
  included. Shared database rows are filtered per user automatically; a mail that reaches two
  users is stored once. Settings → Users (admins): add users with a one-time invitation link
  (password and second factor are set by the invited person), disable, reset the login, change the
  role, delete with all data. With more than one user the login asks for the user name and needs
  password and a second factor. See "Several users" in the README.
- Postgres: row-level security as a second layer – the database itself refuses other users' rows
  (role `ma_rls`; `MA_DB_RLS=off` switches it off). The full-text search keeps using its index
  under these rules and only returns the calling user's mail.
- Admins can share an AI provider with all users (the key stays hidden) and set a daily limit per
  user for it; MCP has a switch for the installation and per-user settings.
- Backup: the mailboxes of further users go to `users/<name>/`; a user can set an own backup
  password. The first admin's archives stay where they are.
- Settings → Export & Import: tags (with their mails' Message-IDs), saved searches, contacts with
  their expectations and the display settings as one JSON file – to move to another installation
  or user. Import only adds.
- Folders can be created, renamed and deleted in the app: right click (or a long press on the
  phone) on a folder or a mailbox name. Only for mailboxes with "read + tidy up"; system folders
  (inbox, sent, drafts, archive, junk, trash) are protected. Renaming takes subfolders along and keeps
  the history. Deleting needs an empty folder – or moves its mails to the trash first (Gmail: or just
  removes the label). New folders are subscribed so other mail programs show them.
- Very large mails (above `max_message_mb`, a mailbox setting, default 200 MB) are kept with their
  headers only and marked as such: the view says so, DKIM, ARC and DMARC report "not checkable"
  instead of a false "fail", the contact check skips them and the backup manifest marks them
  (`headers_only=yes`). The full mail stays on the server.

### Security

- Data of several users is kept apart in more places: the dashboard figures (statistics page and
  MCP `stats`) were cached without the user; uploads and "deleted on the server" are now per user
  (a user saw another's upload file name, one user's mailbox decided what another saw as deleted);
  the sync history of one user could name another's mailbox and folder ("moved to …"); after a
  streamed query the Postgres row-level security layer could keep the previous user's setting on
  that connection.
- A stored mailbox password or AI key is only used for the server it was entered for. If server,
  port, encryption or user name change, the password (or key) has to be typed again – a stolen
  session can no longer send it to another host. Unencrypted IMAP can no longer be chosen in the form.
- Users without admin rights can only connect to public addresses (own mail servers on mail ports,
  AI providers) – no probing of the internal network. The address is checked again right before
  every connection (sync, actions, sending, AI requests) and the connection goes to the checked
  address, so a name changed later or a second DNS answer cannot lead inside. Admins are not
  limited; `MA_ALLOW_PRIVATE_HOSTS=1` lifts the limit for everybody. AI requests no longer follow
  redirects.
- Login: wrong second factors are limited per login attempt (5, then the password again) and per
  user (10 in 15 minutes); wrong passwords for a user name lead to a growing wait (up to 30 seconds)
  instead of a 15-minute lock that anyone knowing the name could trigger; failed logins wait one
  second without holding a server thread; a successful login only clears the user's own failed
  attempts. Wrong MCP access keys have their own counter – an AI client with an old key no longer
  locks the browser login out; revoked or expired keys are reported as such.
- `X-Forwarded-For` / `X-Forwarded-Proto` only count when the request comes from a trusted proxy –
  by default loopback and private networks (`MA_TRUSTED_PROXIES`). A forged header no longer gets
  around the login limits. Until the setup is finished, "opened on this machine" also checks the
  connection's address and that no proxy is in between.
- Changing the password asks for the current one and ends the user's other logins.
- A link or image on another website can no longer create drafts (`/compose` asks first) or force
  the update check.
- Remote content in a mail's `<style>` block (background images, fonts, `image-set()`, also written
  with CSS escapes) is counted, so "load remote content" is offered; `@import` is removed.
- Limits against running out of memory: requests with a too large body get "413" before they are
  read; at most two uploads are processed at a time; a zip is read member by member instead of being
  unpacked into memory. Docker Compose sets a memory limit per container (`MA_MEM_LIMIT`, 1.5 GB;
  2 GB in the quick start), so a container that runs out of memory restarts without hitting the
  database.
- Invitation links no longer appear in the access log.

### Fixes

- Deleting uploaded mails failed on Postgres when they had analysis results.
- The send limit "per hour in total" only counted the current user's mail; it now counts all. On
  Postgres parallel sends can no longer both slip under a limit.
- Attachments with characters such as € or emoji in the file name could not be downloaded.
- A mail with a very deeply nested MIME structure (a trick to make it unreadable) gave an error page.
  It is now shown as text and the analysis warns about the structure.
- Importing a damaged export file could break every page of that user; display settings and tag
  colours are now checked on import.
- `%` and `_` in a search (e.g. `from:a_b`) matched any character; they are now searched as typed.
- A draft deleted or sent in its own tab (e.g. on the phone) stayed in the open drafts list until a
  manual reload. Drafts and outbox lists now refresh when a draft changes in another tab or when you
  come back to them.

### Other

- Tests: SQLite now checks foreign keys like Postgres; CI also runs the tests against Postgres.

## 1.2.1 – 2026-12-02

- MCP: a new setting lets AI programs add and remove tags (off by default). Tags are local labels;
  nothing changes on the mail server; every change is logged. The message list picks up tag changes
  made elsewhere within about 20 seconds.
- Fix: the AI features failed with newer OpenAI models ("Unsupported parameter: 'max_tokens'",
  "Function tools with reasoning_effort are not supported … use /v1/responses"). The OpenAI
  provider now uses the Responses API; other compatible servers keep chat completions and switch
  to `max_completion_tokens` automatically when they ask for it.

## 1.2.0 – 2026-12-02

- AI reply help in the editor: suggest a reply (short, friendly, formal), shorten, proofread,
  translate – shown as a suggestion to take over or discard.
- AI second opinion in the reading pane (on request): an assessment of language and content next to
  the rule-based checks; it can only make the traffic light more cautious, never greener.
- AI providers: optional pseudonymisation of addresses (local parts) and a daily request limit
  with usage per day (Settings → AI & MCP).
- "Ask your mail": an optional AI assistant (✦ Ask in the top bar) that answers questions about the
  archive with the read-only tools and lists the messages it refers to. Providers: Anthropic
  (Claude), OpenAI, Google Gemini, Mistral, local models (Ollama, LM Studio) and any other
  OpenAI-compatible endpoint – set up under Settings → AI & MCP with a connection test; keys are
  stored encrypted; per provider a level for what the assistant may see; requests only when you
  ask. With Claude, a declined request is retried on a suitable model (server-side fallback).
- BIMI brand logos in the reading pane and the message list – only for confirmed (DMARC pass,
  checked in time), green messages. Default: only with a verified mark certificate (VMC/CMC) from
  an approved BIMI authority; the logo comes from the certificate. Fetched by the app once per
  sender domain (default selector only, so no tracking), HTTPS to public addresses only, SVG
  rebuilt from an allowlist. Settings → Display; the BIMI section of the analysis shows the logo
  and the certificate check.
- AI access via the Model Context Protocol (MCP), read-only: AI programs such as Claude Desktop or
  Claude Code can search and analyse the archive (search, message details, conversation,
  statistics, domain report, mailboxes, contacts). Off by default; Settings → AI & MCP sets what
  the AI may see (metadata only up to complete messages with headers), manages access keys and
  shows a log of every call. Connect over HTTP (`/mcp`, access key) or stdio
  (`mail-analyzer mcp`).

## 1.1.0 – 2026-12-01

- Sending works with every provider; own servers get SMTP host, port and encryption in the
  mailbox form. Gmail keeps its own copy in "Sent", the app adds none.
- Setup wizard: password + passkey as protection, and a way back from the one-time code or
  passkey step; finished steps are links. `mail-analyzer-admin auth-reset` also removes
  unfinished one-time code setups.
- Mailbox form explains the access options.
- Tags update the message list and the sidebar right away.
- The message list updates itself: new mail, moves and read status from other devices show up
  within about 20 seconds, without reloading; the open message and the selection stay.
- Conversations show the time next to the date.
- About and Security open inside the settings navigation.
- Update check: a failed check is retried after an hour; "no release yet" is not shown as an error.
- Mailbox colours: a thin coloured stripe per mailbox in the message list and a dot in the sidebar.
  Pick the colour on the mailbox card (Settings → Mailboxes), spread colours automatically or
  remove them all (Settings → Display); `color:` in config.yaml sets a default. No colour by default.
- Tag colours can be changed: click the dot next to a tag in the sidebar, or use the tag list in
  Settings → Display (rename, colour, delete). Without a choice the automatic colour stays.
- The flag star sits left of the time and can be clicked in the list to flag or unflag a message
  (mailboxes with "read + tidy up"); it shows faintly on hover.
- Address book: "+ Add to contacts" in the reading pane, an address book page (several addresses
  per contact, labels, notes) and vCard import/export. For each address the app learns how its
  mail is authenticated (DMARC, aligned DKIM domain) – or you choose "DMARC must pass". A message
  that claims to be a contact but is no longer confirmed turns red; another DKIM signer with
  DMARC still passing is yellow. Late-checked and uploaded messages are never compared.
- Contacts are marked with 👤 in the list; new search filters `is:contact`, `contact:<name>`,
  `contact:mismatch`; a "Contacts" view below "All inboxes" (inboxes, or archived mail too).
- External content (images) of contacts authenticated as usual loads right away – setting
  "Always load external content from confirmed contacts" under Settings → Display, on by default.
- Address book: the message count of each address links to its mail.
- Writing: contacts come first in the address suggestions, and 👤 next to To/Cc/Bcc opens the
  address book.
- System folders (inbox, drafts, sent, archive, junk, trash) have icons and a fixed order at the
  top of each mailbox, also in the "Move to" dialog.
- Fix: actions on messages of some mailboxes (archive, read, flag, …) were always refused with "message on the
  server does not match": a server may fold header lines differently when asked for the header only. The safety
  check now ignores line folding and spacing, but still stops on any other difference.
- Fix: tag colours stay after the list or sidebar updates itself.
- Fix: an empty `accounts:` (all accounts commented out after moving them into the app) no longer stops
  the app from starting.

## 1.0.0 – 2026-11-30

First public release.

### Install and setup
- Ready-made image for amd64 and arm64 (Apple Silicon, Raspberry Pi 4/5) on GHCR; quick start
  with one `compose.yaml` (app + PostgreSQL, database password generated on first start).
- `mail-analyzer serve`: web UI and background services in one process
  (`--role web|worker|backup` for split setups).
- Setup wizard: use (analysis only / read mailboxes / mail client), login (password,
  one-time code, recovery codes), mailboxes with provider detection and connection test,
  encrypted backup, display. Setup token for access not via localhost.
- Mailboxes, features and backup managed in the app; passwords encrypted (AES-256-GCM);
  changes apply without restart. `config.yaml` remains supported ("managed by file").

### Analysis
- Upload `.eml`, `.mbox`, `.zip`, pasted source; mails forwarded as attachment are extracted
  byte for byte. Start page as a drop area when no mailbox is connected.
- Independent DKIM, ARC, SPF (trust boundary), DMARC, BIMI checks; route view with
  anomalies; phishing/malware indicators; compare two messages; statistics per sender domain.
- Analysis report per message (HTML, printable as PDF; without the message body).
- Statistics dashboard: traffic light per month, most common tricks, impersonated companies,
  DMARC/DKIM/SPF over time, DMARC policy of senders, DKIM key strength, TLS in transit,
  arrival heatmap, delivery time, top senders and newsletter share, storage per mailbox.

### For non-experts
- Simple view: traffic light, real sender address, detection of display names pretending to
  be well-known companies, plain-language reasons, link check page before opening, warnings
  for dangerous attachments, known senders and look-alikes. Every part configurable.

### Mail client
- Read-only IMAP sync with history (moves, deletions), immutable archive, full-text search
  with filters, tags, saved searches, conversations.
- Mailbox actions (archive, junk, trash, move, flags) with undo.
- Writing and sending (providers tested so far): drafts, undo send, outbox, pre-send warnings, limits.
- Login with password, TOTP and passkeys; re-authentication for sensitive actions.

### Operations
- Encrypted 7z backup (AES-256, readable without the app) with restore test.
- About page with diagnostics export (no passwords, addresses removed) and an optional,
  off-by-default update check.
- German and English UI.
