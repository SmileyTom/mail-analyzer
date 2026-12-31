# AI – assistant and MCP (optional)

Nothing here is switched on by default, and no request leaves the app unless you ask.

## Ask your mail (AI assistant, optional)

**✦ Ask** in the top bar answers questions about your mail – "Which messages last week pretended to
be my bank?" – and lists the messages it found. It uses the same read-only tools as the MCP server
below and only sends requests when you ask a question. Set up a provider under **Settings → AI &
MCP**, like a mailbox, with a connection test that lists the available models:

* Anthropic (Claude, default model `claude-opus-5-5`)
* OpenAI, Mistral, and any other OpenAI-compatible endpoint (gateways, vLLM, llama.cpp server)
* Google Gemini
* local models via Ollama or LM Studio – nothing leaves your computer

API keys are stored encrypted. Per provider you choose what the assistant may see (the same levels
as for MCP) and whether addresses and names are pseudonymised (`anna.berg@…` becomes `p1@…`, the
domain stays; the display names of senders and contacts become "Person 1", …). A daily limit caps the number of AI requests; usage per day is shown. Every lookup
is logged. AI answers can be wrong – the traffic light and the app's own checks stay authoritative.

With a provider set up, two more buttons appear – both only act when clicked:

* **Writing:** suggest a reply (short, friendly, formal), shorten, fix spelling, translate. The
  suggestion appears next to the text; nothing changes until you take it over, and you still send
  yourself.
* **Reading:** "Get AI second opinion" – the AI looks at language and content in addition to the
  rule-based checks. Its assessment is shown separately and can only make the traffic light more
  cautious (green → yellow), never greener.

## AI access (MCP)

An AI program that speaks the [Model Context Protocol](https://modelcontextprotocol.io) – Claude
Desktop, Claude Code or any other MCP client – can search and analyse the archive. It can only
read: nothing is sent, moved, deleted or changed. The one exception is optional: if the user allows
it, the program may set and remove tags in the app (nothing changes on the mail server). Off by default; switch it on under
**Settings → AI & MCP** and choose what the AI may see:

| Level | What the AI gets |
|---|---|
| metadata (default) | sender, subject, date, traffic light, DKIM/SPF/DMARC, findings, attachment names |
| headers | plus the complete header section |
| text | plus the message text |
| full | plus the raw message (.eml) |

Below "text", free-text search only looks at subject, sender and recipients.

Tools: `search_messages` ([search syntax](FEATURES.md#search-syntax)), `get_message`, `get_raw_message`, `get_thread`,
`stats`, `domain_report`, `list_mailboxes`, `list_contacts`. Every call is logged on the settings
page (tool and arguments, no content). Mail content is handed over as untrusted data.

Optionally the AI may also tag messages: with "Allow adding and removing tags" switched on, the
tools `list_tags`, `add_tag` and `remove_tag` appear (one message or up to 200 at once). Tags are
local labels in the app – nothing changes on the mail server – and every change is logged.

Two ways to connect:

* **HTTP** – create an access key on the settings page (shown once), then
  `claude mcp add --transport http mail-analyzer http://localhost:8080/mcp --header "Authorization: Bearer <key>"`.
  Keys can be revoked at any time; at most 120 calls per minute and key (each message of a batch counts; at most 20 per batch).
* **stdio via Docker** – for clients that start a local command:
  `docker compose exec -T app mail-analyzer mcp` (service `web` in the advanced setup).

What the AI requests goes to the provider of the AI program; with a local model it stays on your
computer.
