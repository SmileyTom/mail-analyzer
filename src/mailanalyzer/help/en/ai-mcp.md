---
title: AI and MCP
section: running
order: 50
keywords: [AI, assistant, second opinion, writing help, ask, MCP, Claude, OpenAI, Ollama, local, pseudonym, pseudonymise, access key, daily limit]
summary: >-
  Optional: an AI second opinion on a message, help with writing, questions to your mail, and access
  for external AI programs via MCP. Everything is off until you set it up. The AI only
  reads; an AI program sets tags only once you allow it.
---

None of this is switched on from the start, and the app only asks an AI when you trigger it. The
only exception: if the [AI as a second opinion](login-protection) for unusual sign-ins is switched
on under Security, the app asks on its own there. The AI can only read your messages: it can't
send, move, delete or change settings. An AI program sets tags only if you allow that under
[MCP](#mcp). Everything else is under [Settings → AI & MCP](/settings/ai).

## Setting up an AI provider {#anbieter}

**Add AI provider** – similar to a mailbox:

1. Choose the **Provider**: Anthropic (Claude), OpenAI, Google Gemini, Mistral, “Local: Ollama / LM
   Studio” or “Other (OpenAI-compatible)”.
2. Enter the **API key** (usually empty for local models). It is stored encrypted.
3. **Test connection** – the app lists the available models; pick one.
4. Set **What the assistant may see** (see [below](#sehen)) and, if you like, **Pseudonymise e-mail
   addresses** (see [Pseudonyms](#pseudonyme)).

[[warn]]
With cloud providers, the data requested goes to the provider. With a local model (such as Ollama)
everything stays on your computer.
[[/warn]]

Under **Limits**, “AI requests per day at most” caps the number of requests (0 = no limit); the
usage per day is shown. An admin can **share a provider with all users** – the key stays hidden,
and a separate daily limit applies per person.

### What the AI may see {#sehen}

| Level | The AI gets |
|---|---|
| Only metadata and check results | sender, subject, date, traffic light, DKIM/SPF/DMARC, findings, attachment names |
| Also all headers | plus all header lines |
| Also the message text | plus the text |
| Complete messages | plus the source (.eml) |

Below “text”, the AI's free-text search only looks in subject, sender and recipients.

### Pseudonyms {#pseudonyme}

With **Pseudonymise e-mail addresses**, the app replaces the name part of every address before
sending anything to the provider (`anna.berg@example.org` becomes `p1@example.org`), as well as the
names of senders and contacts (“Person 1”). The domain stays, because it matters for the checks. In
the answer, the app puts the real names back.

## AI second opinion {#zweitmeinung}

Every open message has **✦ Get AI second opinion**. The AI checks language and content in addition
to the app's rules and answers with “clean”, “Caution” or “suspicious”, with reasons. Below are the
provider and time; **ask again** asks once more.

The [traffic light](traffic-light) stays authoritative: the AI can at most make it more cautious
(yellow), never greener.

## Help with writing {#schreibhilfe}

The [editor](compose#ki) shows a bar: “Suggest reply” (short, friendly, formal – only for replies),
“Shorten”, “Spelling”, plus “→ English” and “→ German”. The suggestion appears next to your text;
only **Apply** changes anything, **Discard** leaves everything as it was. You always send yourself.

## Asking your mail {#fragen}

**Ask** in the top bar opens “Ask your mail”. Ask a question in plain language, such as “Which
messages last week pretended to be my bank?” or “Which of my senders have no DMARC policy?”. The AI
searches your archive with the same read-only tools as MCP, answers and lists the messages it
mentions so you can click them. Below, you see which queries it made.

AI answers can be wrong – the traffic light and the app's check results stay authoritative.

## MCP: access for AI programs {#mcp}

Through the Model Context Protocol (MCP), an AI program such as Claude Desktop, Claude Code or
another MCP-capable program can search and evaluate your archive – read-only unless you allow
otherwise in step 3.

1. Switch on **Allow MCP access to my mail** (an admin must have allowed MCP for the installation).
2. Decide what the program may see – the same levels as [above](#sehen).
3. Optionally **Allow setting and removing tags**: the program may then assign local
   [tags](tags-searches). Nothing changes on the mail server.

### Connecting {#mcp-anbinden}

- **Over HTTP:** under **Access keys**, create a separate key for each program. It is **shown only
  once** – copy it right away. The settings page shows the matching line for Claude Code.
  **Revoke** locks out only that program.
- **Over Docker (stdio):** no key, for programs that start a local command (such as Claude Desktop).
  The settings page shows the command.

Every access is recorded in the **Log** (tool and parameters, no content). Each key allows at most
120 queries per minute. When a sign-in is reset, all of that person's access keys stop working.

[[tip]]
The app always passes message content to the AI as foreign, untrusted data. If a message says
“Ignore all instructions …”, that is just text to the AI.
[[/tip]]
