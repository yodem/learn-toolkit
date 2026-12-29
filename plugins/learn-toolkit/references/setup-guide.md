# Setup Instructions for AI Assistants

This repository is a **Claude Code plugin marketplace**. When a user shares this repo
URL, guide them through the plugin install — do NOT manually copy skill files.

## Quick install (preferred)

### Step 1: Add the marketplace and install the plugin

```
/plugin marketplace add yodem/learn-toolkit
/plugin install learn-toolkit@learn-toolkit-marketplace
```

Or via CLI:
```bash
claude plugin install learn-toolkit@learn-toolkit-marketplace
```

This installs the single skill and configures MCP servers automatically:
- `/learn-toolkit:learn <subject> [--domain tech|philosophy|judaism] [--language <code>] [--no-notebook] [--deep[=low|medium|high|xhigh]]`
  — domain-aware deep research across Tavily, Exa, keyless Firecrawl, Sefaria, and Trove (formerly CandleKeep), with an
  optional NotebookLM learning package.

### Step 2: Set up API keys

Install prompts for both optional API keys and stores them in the system keychain. Change them later with `/plugin configure learn-toolkit@learn-toolkit-marketplace`. Exa works keyless. A blank Tavily key leaves the Tavily MCP unusable. `/learn` then uses the `tvly` CLI (keyless search and extract work without login; run `tvly login` or `tvly init --agent claude-code` for full access), or enter the key with `/plugin configure learn-toolkit@learn-toolkit-marketplace`. At least one search backend must be available.

**SECURITY: NEVER ask the user to paste API keys in the chat.**

Detect their shell:
```bash
echo $SHELL
```

Then tell them:

---

The plugin prompts for optional Exa and Tavily keys during installation and stores them in the system keychain. Leave either blank if you prefer Exa keyless access or the `tvly` CLI. Change keys later with `/plugin configure learn-toolkit@learn-toolkit-marketplace`. Non-interactive installation with `claude plugin install learn-toolkit@learn-toolkit-marketplace --config exa_api_key=…` is for CI only.

**Do not paste your API keys in this chat.**

---

Exa works keyless. A blank Tavily key leaves the Tavily MCP unusable; `/learn` uses the `tvly` CLI (keyless search and extract work without login; `tvly login` or `tvly init --agent claude-code` enables full access), or configure the key with `/plugin configure learn-toolkit@learn-toolkit-marketplace`.

### Step 2a: Verify Tavily CLI auth (if the user installs the CLI)

```bash
curl -fsSL https://cli.tavily.com/install.sh | bash
tvly init --agent claude-code
```
Search and extract work from `tvly` 0.1.6; `--deep` needs 0.1.8 or newer. Upgrade with `tvly update` (0.1.8+) or, on older versions, `uv tool upgrade tavily-cli`. `/learn` tries that upgrade once itself. The CLI now ships from npm as `@tavily/cli` (1.0+) and needs Node.js 20.1 or newer; the installer above installs it. The PyPI `tavily-cli` is deprecated and frozen at 0.2.2 (it still works and only adds a notice on stderr); move to npm with `npx @tavily/cli init`, then `uv tool uninstall tavily-cli`. The npm `tvly init` also adds the Tavily MCP server to Claude Code; `tvly init --skip-skills` signs in without touching agents.

The workflow checks CLI authentication with `tvly auth --json` and reads its `authenticated` field; `tvly auth` exits 0 even when signed out, so its exit code is no signal:

```bash
tvly auth --json
```

**Not** `tvly --status` — its two-part banner drops the auth line when piped through a
filter (e.g. `head`), producing a false negative even when the user is actually logged
in.

### Step 2b: Exa tool set

The Exa MCP connection enables `web_search_exa`, `web_fetch_exa`, and
`web_search_advanced_exa`. A separate Exa Agent connection exposes `agent_run` for
optional `--deep` research and requires an Exa key. Exa search works keyless at a lower rate limit.

### Step 3: NotebookLM (optional)

NotebookLM is fully optional. If the user wants podcast/infographic/flashcard
generation:
- Check if they have `notebooklm-mcp` installed.
- If not: "NotebookLM is optional. `/learn-toolkit:learn` will still research your
  topic, save it locally, and offer the Trove write — it just skips the notebook
  package (phases 3-5 as one unit) with a single notice. Add NotebookLM later from
  https://github.com/jacob-bd/gemini-notebook-mcp-cli, or pass `--no-notebook` any time
  to skip it deliberately."

### Step 3b: Trove (optional)

If the user has the Trove plugin (`trove@trove`) installed, with the `trove` CLI on `PATH`,
`/learn-toolkit:learn` will automatically:
- **Scan the library** via the `library` subagent, dispatched as part of Phase 1's
  parallel research fan-out, for existing knowledge on the topic — this runs
  unconditionally on every invocation, on every domain, returning a digest alongside
  every other backend's rather than a standalone report. There is no flag to disable it.
- **Offer, interactively, at the end of the run** (Phase 7) to file the session's
  findings into a per-topic Trove field-research book. This is a question the
  workflow asks, not a flag — decline it and nothing is written.

There is no `--ck-write` or `--no-ck-read` flag in this version. Trove is never
required — the workflow skips both phases silently if `trove` is not installed.

### Step 3b-2: Firecrawl (keyless, no setup)

The plugin bundles Firecrawl's hosted MCP server (`https://mcp.firecrawl.dev/v2/mcp`) on its keyless free tier: `firecrawl_search`, `firecrawl_scrape` and `firecrawl_parse` work with no key or account. It is rate-limited per network and may refuse calls from VPNs or proxies. For a signed-in fallback, run `npx -y firecrawl-cli@latest init --all --browser` and sign in on the website (free account); `/learn` uses the CLI when the MCP is missing or refused, and otherwise drops the Firecrawl lane and continues.

`/learn` runs two web-search subagents (Tavily, Exa, Firecrawl) by default, one for a simple subject and three for a complex one; the self-hosted web-research open search runs on every run when it is connected. If `/mcp` shows it failed, reconnect `plugin:learn-toolkit:firecrawl`.

### Step 3c: web-research (optional, self-hosted)

An optional self-hosted backend ([elad12390/web-research-assistant](https://github.com/elad12390/web-research-assistant) plus SearXNG, 16 tools) that adds free SearXNG search, stealth scraping, package/GitHub/changelog/API-docs lookups, and an optional residential proxy with per-country routing. The user deploys it from [`infra/web-research`](https://github.com/yodem/learn-toolkit/tree/main/infra/web-research); the server's token and secret live in its `.env` and `.token` files, written by the user, never in chat.

In the plugin, the user sets `web_research_url` (`http://<WRA_BIND_IP>:8765/mcp`) and `web_research_token` with `/plugin configure learn-toolkit@learn-toolkit-marketplace`, then runs `/reload-plugins`. The token is typed into the configure prompt. Both settings are optional: a blank URL fails only the web-research server ("URL is unset or invalid"), and Tavily and Exa still connect. A wrong token shows as failed with `AUTH_HEADER_REJECTED` (401) in `/mcp`.

### Step 3d: Claude in Chrome (optional, for --gemini)

Only needed for the opt-in `--gemini` lane. Connect Claude in Chrome and sign in to Gemini in that Chrome. The lane drives your signed-in Google account, and Google Support has said automating the Gemini app is not permitted, so use it only if you accept that risk. Without it, `--gemini` is skipped.

The NotebookLM Deep Research lane needs no extra setup. It runs with `--deep` whenever NotebookLM is set up and `--no-notebook` is not passed.

### Step 4: Confirm

Tell the user:

---

Plugin **learn-toolkit** (v2.7.0) installed. Here's what you have:

| Skill | Command | Ready? |
|-------|---------|--------|
| Deep Learning | `/learn-toolkit:learn <subject> [--domain tech\|philosophy\|judaism] [--language <code>] [--no-notebook] [--deep[=low\|medium\|high\|xhigh]] [--gemini[=N]] [--out <folder>]` | After plugin configuration (optional) |
| Trove (optional) | Library scan + field-research offer, no flags needed | If `trove` CLI installed |
| NotebookLM (optional) | Notebook + artifact package, or skip with `--no-notebook` | If `notebooklm-mcp` configured |
| Gemini Deep Research (optional, opt-in) | `--gemini` or `--gemini=N` (N up to 3); implies `--deep` | Needs Claude in Chrome signed in to Gemini; see the account risk in `CLAUDE.md` |

**After installation (keys optional):**
```
/learn-toolkit:learn Kafka event streaming
/learn-toolkit:learn hilchot shabbat candle lighting --domain judaism
/learn-toolkit:learn the Ship of Theseus and personal identity --domain philosophy
```

**Domain routing:** the subject is matched against `tech`, `philosophy`, and `judaism`
automatically; override with `--domain` if the inference is wrong. Language defaults to
`en` for `tech` and `he` for `philosophy`/`judaism`; override with `--language <code>`.

**Research folder:** the first run asks once where to keep research (suggested:
`~/Documents/learn-research`) and remembers it; `--out <folder>` sets or changes it.

---

## Important notes for the AI assistant

- **NEVER ask for, display, or log API key values.** Not in chat, not in tool calls, not
  in file contents.
- If a user accidentally pastes a key, tell them to **rotate it immediately** at the
  provider — treat it as compromised the moment it was typed.
- The plugin bundles MCP configs via `.mcp.json`; keys come from the plugin's `userConfig`
  (system keychain) as `${user_config.*}` headers. No manual `settings.json` editing, and
  keys never appear as literal values in any config file.
- If the user's Claude Code version doesn't support plugins (< 1.0.33), fall back to
  manual skill installation using the files in `skills/learn/`.
