---
title: Appearance
section: running
order: 60
keywords: [appearance, look, language, light, dark, brightness, colour theme, theme, rainbow, contrast, pale, font size, own theme, explanations, hover, help markers, layout, density, tabs]
summary: >-
  Language, brightness, colour theme, font size, layout and explanations on hover. Everything applies
  at once and only to you.
---

You'll find all settings on this page under [Settings → Appearance](/settings?tab=display). They are
saved as soon as you change them and apply only to you.

## Language {#sprache}

Deutsch or English. The analysis texts – findings, check details, route notes – follow the language
too.

## Brightness {#helligkeit}

“like system” follows your operating system's setting; “light” and “dark” fix it.

## Colour theme {#themen}

The **Colour theme** sets the app's accent colour – links, buttons, selection – and tints surfaces
very slightly. A click on a swatch switches at once:

| Theme | Effect |
|---|---|
| Standard | the familiar blue |
| Rainbow | violet as accent and a stripe in all six logo colours below the top bar |
| Red, Orange, Yellow, Green, Blue, Violet | one colour from the logo as accent |
| Trans, Progress | a stripe in the colours of the flag below the top bar |
| Graphite | understated grey |
| High contrast | darker text, stronger lines, a black background in dark mode |

Every theme adapts to light and dark. The colours of the [traffic light](traffic-light) and the
check results stay the same in every theme – red always means warning.

[[shot:appearance-themes|Appearance with the colour theme picker and the “Pale” switch]]

### Pale {#blass}

**Pale** takes colour out everywhere – plainer and calmer. Accents turn greyish; the traffic light
is only slightly toned down and stays easy to see.

### Custom theme {#eigenes-thema}

When an [AI provider](ai-mcp#anbieter) is set up, Appearance also shows an **Custom theme** section.
Describe colours and mood in your own words – for example “calm sea blue with warm sand” – and click
**Suggest**. The app shows a preview for light and dark; **Use this theme** saves the theme and switches to
it. It then appears among the colour themes; **Delete** removes it again. You can keep up to five
own themes.

- **Only your description** goes to the AI – no messages, no addresses, nothing from your mailbox.
- From the answer, the app takes **only colour values** for accent, surfaces, lines and text –
  nothing else.
- The app checks the **contrast** and darkens or lightens colours until text and buttons are easy to
  read.
- The **traffic-light colours never change**; red, yellow and green aren't used as accents.

## Font size {#schriftgroesse}

“normal” or “large”. Large makes the text bigger throughout the app.

## Explanations on hover {#erklaerungen}

When you move the mouse over a technical term like DKIM or SPF, a short explanation in everyday
language appears; on a phone, tap the term. A link in it leads to the matching page of this help.

In the **Explanations** section you switch this per view:

- **Explanations on hover – simple view** – on by default,
- **Explanations on hover – expert view** – off by default.

Which view you use is explained under [Simple or expert](views).

### Show help markers {#hilfe-markierungen}

When this switch is on (the default), terms with an explanation are subtly underlined – so you see
where there's something to learn.

### At once or with “Save” {#speichern}

The switches under Appearance, Features and Backup apply at once. Security, Notifications, AI, Users,
Brand detection and a mailbox save only with **Save** – there a change affects everybody or the
sign-in. As soon as you change something on such a page, a bar **Unsaved changes** stands at the
bottom with the name of the section, **Save** and **Discard**. If you changed two sections, the bar
offers the other one after saving the first.

### Coloured icons {#farbige-symbole}

Star, lock, warning and traffic light have a colour that means something: the star is orange, the
lock green, the warning amber. AI icons take the colour of the chosen theme. With the switch off, all
icons are drawn in the colour of the text.

### Keyboard shortcuts {#tastaturkuerzel}

The [keys of one character](shortcuts) – such as [[key:n]], [[key:e]] or [[key:#]] – can be switched
off. That helps when you work with speech input or an on-screen keyboard, where a single character
would otherwise trigger an action. Arrow keys, [[key:Esc]], [[key:Del]] and shortcuts with
[[key:Ctrl]] or [[key:⌘]] keep working.

## Layout and density {#layout}

- **Layout:** “3 columns” or “List on top, preview below”.
- **Density:** “normal” or “compact” – compact shows more messages at once.
- **Messages per page:** 10 to 500.
- Drag the divider to change column widths; double-click resets it.

## Message list {#mail-liste}

- **Group messages by conversation** – like the [Conversations](mail-list#unterhaltungen) button.
- **Tag filter when changing folders** – whether the [tag filter](tags-searches#filtern) above the list
  ends (“clear it”) or comes along (“keep it”).
- **DKIM/SPF/DMARC badges in the list** – small check results next to each message (in the expert
  view).
- **Brand logos in the message list too** – see [BIMI](bimi).
- **Contact pictures in the message list too** – see [The picture next to a mail](contacts#bild-an-mail).

## Sidebar {#seitenleiste}

Which entries are listed on the left above your mailboxes: All inboxes, Contacts, Newsletters, All messages,
Deleted on server, Uploaded, Drafts, Outbox, Saved searches and Tags – as far as your installation
has them. Without “Uploaded”, the “Upload message” button and dropping files go away too. More
under [Hiding entries](mail-list#ausblenden).

**Show only the tags of the current view** – the sidebar lists only tags that occur in the open
folder, and a click filters it. Off, it always lists every tag ([more](tags-searches#seitenleiste)).

## Privacy while reading {#datenschutz}

- **Block remote content (tracking pixels) by default** – the app only loads images and fonts from
  the internet on click; otherwise the sender learns when you open the message
  ([tracking](tracking)). Below it: always load for confirmed contacts.
- **Contact pictures next to mail** – a contact's photo next to their mail, under the same conditions
  as a brand logo ([The picture next to a mail](contacts#bild-an-mail)).
- **Brand logos (BIMI)** – “Only with a verified mark certificate (recommended)”, “Also without
  certificate if DMARC is strict” or “Off”.

## Visible tabs and view {#reiter}

- **Visible tabs** – which tabs appear above an open message ([Simple or expert](views#reiter)).
- **Links in messages** – when the app asks before opening one, see
  [Opening links](views#links).
- **View** – “Simple” or “Expert”, with the switches of the simple view; see
  [Simple or expert](views) and [cautious mode](traffic-light#vorsichtig).
- **Writing** – whether new messages and replies start as plain text or formatted
  ([Writing messages](compose#formatiert)).

## Colours and tags {#farben}

- **Mailbox colours** – assign automatically or remove all ([Mailboxes](mailboxes#farben)).
- **Tags** – rename, choose a colour, delete ([Tags](tags-searches#tags)).

## Name of the app {#name}

As an admin you can give your installation a name of its own under
[Settings → Features](/settings?tab=features). It applies to all users and is shown at the top left
(on a phone there is only the icon), in the title of the browser tab and below the icon if you add
the app to your home screen afterwards. In authenticator apps and for passkeys it remains
“mail-analyzer”.

The name is also visible before signing in: it is shown on the sign-in page. So don't enter
anything that not everybody who knows the app's address may read.

## Reset {#zuruecksetzen}

**Reset** in the section at the very bottom returns appearance, features and backup settings to the
installation's defaults – for installations with a `config.yaml`, to the values in that file.
