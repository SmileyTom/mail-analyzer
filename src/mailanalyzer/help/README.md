# Help texts

The in-app help (`/help`) is written in Markdown, one file per page and language:

```
help/
  de/<id>.md        German page
  en/<id>.md        English page (same ids, same anchors)
  de/terms.yaml     short explanations for the hover overlay
  en/terms.yaml
  diagrams/<name>.svg   small diagrams, shared by both languages
  shots/<name>.<lang>.webp   screenshots per language (made by tools/help_shots.py)
```

Pages are rendered once when the app starts. A test checks that every page exists in both
languages and that every link and anchor points somewhere.

## Page head

```markdown
---
title: DKIM – das digitale Siegel
section: knowledge          # start | reading | tidy | writing | search | contacts | analysis | knowledge | running | keys
order: 40                   # position inside the section
keywords: [Signatur, Siegel, verändert, gefälscht, DomainKeys]
summary: >-
  Der Absender-Server versiegelt die Mail digital. Passt das Siegel beim Empfang, wurde die
  Mail unterwegs nicht verändert und stammt von dieser Domain.
---
```

`summary` is shown on the overview card and in search results (1–3 sentences, plain text).

## Body

Plain Markdown (CommonMark plus tables). Raw HTML is not allowed. Additions:

| Write | Result |
|---|---|
| `## Was du siehst {#ergebnis}` | heading with a fixed anchor (`/help/dkim#ergebnis`); use fixed anchors for everything the app links to |
| `[[diagram:dkim]]` | the diagram `diagrams/dkim.svg` |
| `[[shot:auth-tab\|Der Reiter Authentifizierung]]` | screenshot `shots/auth-tab.<lang>.webp` with caption; a missing picture is left out |
| `[[details:Für Fachleute]]` … `[[/details]]` | a folded section |
| `[[tip]]` … `[[/tip]]`, `[[warn]]` … `[[/warn]]` | a hint or warning box |
| `[[pill:pass]]` `[[pill:fail]]` … | a result badge as in the app (pass, fail, softfail, neutral, none, temperror, permerror, high, warn, ok) |
| `[[key:⌘]]` | a key |
| `[DMARC](dmarc#alignment)` | link to another help page (id without `.md`); `/settings?tab=display` for app pages |

## Diagrams

SVG, `viewBox` about `0 0 320 140`, no scripts, no external references, no fixed colours: use
`currentColor` and the classes `d-line`, `d-muted`, `d-accent`, `d-ok`, `d-warn`, `d-bad`,
`d-fill` (the app colours them for the current theme). Text in diagrams only where needed and
short; when a diagram needs words, make one file per language: `dkim.de.svg`, `dkim.en.svg`.
Keep each file under 4 KB.

## Overlay texts (`terms.yaml`)

```yaml
dkim:
  title: DKIM
  text: >-
    Ein digitales Siegel des Absender-Servers. Passt es, ist die Mail unterwegs nicht verändert
    worden und stammt von der genannten Domain.
  diagram: dkim            # optional
  more: dkim               # help page (and optional #anchor) behind "More"
  results:                 # optional: one line for the result shown in the app
    pass: Das Siegel ist unversehrt.
    fail: Das Siegel passt nicht – die Mail wurde verändert oder nicht von dieser Domain signiert.
    none: Die Mail trägt kein Siegel.
```

At most three sentences per `text`, written for someone without any mail-security knowledge.

## Style

- Address the reader with "du" (German) / "you" (English), as the app does.
- Short sentences. First what it means for the reader, then how it works; technical details
  go into `[[details:…]]`.
- The English page is written for English readers, not translated word by word.

## Screenshots

`python tools/help_shots.py [name ...]` builds the fictional demo instance and saves every
picture listed in its `SHOTS` table in German and English. Add a new picture there (page,
settings, the part to cut out), then reference it with `[[shot:name|caption]]`.
