@AGENTS.md

# Setup Instructions for AI Assistants

Working on the repo itself (not installing it)? The rules and checks are in AGENTS.md:

This repository is a **Claude Code plugin**. When a user shares this repo URL, guide them through the plugin install — do NOT manually copy skill files.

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

This installs the plugin's one skill and configures MCP servers automatically:
- `/learn-toolkit:learn <subject>` — domain-aware deep research (Tavily + Exa, plus
  Sefaria for `judaism`) into a NotebookLM learning package (podcast, infographic, mind
  map, flashcards, study guide), with optional Trove (formerly CandleKeep) library integration.

### Step 2: Set up API keys for /learn (optional but recommended)

The plugin prompts for optional Exa and Tavily API keys during install and stores them in the system keychain. Exa works keyless. A blank Tavily key leaves the Tavily MCP unusable. `/learn` then uses the `tvly` CLI (keyless search and extract work without login; run `tvly login` or `tvly init --agent claude-code` for full access), or enter the key with `/plugin configure learn-toolkit@learn-toolkit-marketplace`. Change the keys with `/plugin configure learn-toolkit@learn-toolkit-marketplace`. Non-interactive `claude plugin install learn-toolkit@learn-toolkit-marketplace --config exa_api_key=…` is for CI only. Never paste keys in chat.

**SECURITY: NEVER ask the user to paste API keys in the chat.**

Detect their shell:
```bash
echo $SHELL
```

Then tell them:

---

The plugin stores optional API keys in the system keychain. Exa search works keyless. A blank Tavily key leaves the Tavily MCP unusable; `/learn` uses the `tvly` CLI (keyless search and extract work without login; `tvly login` or `tvly init --agent claude-code` enables full access), or configure the key with `/plugin configure learn-toolkit@learn-toolkit-marketplace`. Configure later with `/plugin configure learn-toolkit@learn-toolkit-marketplace`. For the CLI fallback, install with `curl -fsSL https://cli.tavily.com/install.sh | bash && tvly init --agent claude-code`; search and extract work from tvly 0.1.6; `--deep` needs >= 0.1.8 (`tvly update`, or `uv tool upgrade tavily-cli` below 0.1.8). The CLI now ships from npm as `@tavily/cli` (Node.js 20.1+); the PyPI `tavily-cli` is deprecated at 0.2.2. Never paste keys in chat.

---

If the user doesn't have API keys and skips this step entirely, `/learn-toolkit:learn`
will detect the missing backends at Phase 0 and show setup instructions instead of
running.

### Step 2b: Install Tavily Agent Skills (recommended)

The Tavily agent skills give `/learn-toolkit:learn` a CLI-based fallback when the Tavily MCP server isn't available, and provide standalone `tvly` commands for direct web search, extraction, crawling, and research.

**Install the skills and CLI:**

```bash
curl -fsSL https://cli.tavily.com/install.sh | bash
tvly init --agent claude-code
```

Search and extract work from `tvly` 0.1.6; `--deep` needs 0.1.8 or newer. Upgrade with `tvly update` (0.1.8+) or, below 0.1.8, `uv tool upgrade tavily-cli`; `/learn` tries this once itself. Run `tvly login` if authentication is needed. The CLI now ships from npm as `@tavily/cli` (1.0+) and needs Node.js 20.1 or newer; the installer above installs it. The PyPI `tavily-cli` is deprecated and frozen at 0.2.2 (it still works and only adds a notice on stderr); move to npm with `npx @tavily/cli init`, then `uv tool uninstall tavily-cli`. The npm `tvly init` also adds the Tavily MCP server to Claude Code; `tvly init --skip-skills` signs in without touching agents.

**Check auth with `tvly auth --json` and read `authenticated`, not the exit code or
`tvly --status`.** `tvly auth` exits 0 even when signed out, and `--status` prints a
two-part banner whose auth line is lost when piped. `/learn-toolkit:learn` reads the
JSON field for exactly this reason:

```bash
tvly auth --json
```

This installs Tavily's agent skills, among them:
- `/tavily-search` — LLM-optimized web search
- `/tavily-extract` — Extract content from URLs
- `/tavily-crawl` — Crawl websites to local markdown
- `/tavily-map` — Discover URLs on a domain
- `/tavily-research` — AI-synthesized deep research with citations
- `/tavily-dynamic-search` — Programmatic search with context isolation
- `/tavily-cli` — Unified CLI reference
- `/tavily-best-practices` — Integration guidance

**How it works with `/learn-toolkit:learn`:** the workflow auto-detects whether Tavily MCP or the Tavily CLI is available. If MCP is configured, it uses MCP for search. If only the CLI is installed, it uses the CLI (piped through a filter so raw HTML never enters context) for everything. Either way, the user gets full Tavily coverage.

### Step 3: NotebookLM (fully optional)

If the user wants podcast/infographic/mind-map/flashcard generation:
- Check if they have `notebooklm-mcp` installed
- If not: "NotebookLM is optional. `/learn-toolkit:learn` will still research your topic, save it locally, and offer the Trove write — it just won't generate a podcast, infographic, mind map, flashcards, or study guide. Add it later from https://github.com/jacob-bd/gemini-notebook-mcp-cli (`uv tool install notebooklm-mcp-cli`), or pass `--no-notebook` any time to skip it deliberately."

When NotebookLM is absent, or when the user passes `--no-notebook`, the workflow's Phase
3-5 (notebook creation + artifact generation) skip together as one unit. Research, local
file output, and the Trove offer are unaffected — NotebookLM is never a blocker.

### Step 3b: Trove (optional)

If the user has the Trove plugin (`trove@trove`) installed, with the `trove` CLI on `PATH`,
`/learn-toolkit:learn` will automatically:
- **Scan the library** for existing documents on the topic before researching — this
  runs unconditionally on every domain, with no flag to disable it.
- **Offer to write** a compiled field-research entry back to Trove at the end of the
  run — this is an interactive yes/no question at Phase 7, not a flag. It appends to a
  per-topic `Field Research — <Topic>` book; declining writes nothing.

Neither behavior above is flag-gated in this version — the old read/write flags from
earlier releases are gone; the scan is now always-on and the write is always an
interactive prompt. Trove is never required — the workflow skips both the scan and
the offer silently if `trove` is not installed.

### Step 3c: web-research (optional, self-hosted)

An optional fourth backend: [elad12390/web-research-assistant](https://github.com/elad12390/web-research-assistant) plus SearXNG, run in Docker from [`infra/web-research`](https://github.com/yodem/learn-toolkit/tree/main/infra/web-research). It adds free SearXNG search, batch search and crawl, stealth scraping, an optional residential proxy (`PROXY_URL`; the `country` argument routes through that country), and package, GitHub, changelog and API-docs lookups.

If the user wants it:
- Deploy the server from the infra README. The user writes the token and secret into the server's `.env` and `.token` files; never ask for them or paste them in chat.
- Set `web_research_url` (`http://<WRA_BIND_IP>:8765/mcp`) and `web_research_token` with `/plugin configure learn-toolkit@learn-toolkit-marketplace`, then `/reload-plugins`. The user types the token into the configure prompt.

Both settings are optional. A blank URL fails only the web-research server ("URL is unset or invalid"); Tavily and Exa still connect. A wrong token shows as failed with `AUTH_HEADER_REJECTED` (401) in `/mcp`.

### Step 4: Confirm

Tell the user:

---

Plugin **learn-toolkit** installed. Here's what you have:

| Command | Ready? |
|---------|--------|
| `/learn-toolkit:learn <subject>` | Right away — Exa search works keyless; add keys with `/plugin configure` |
| Trove (optional) | Automatic library scan + end-of-run write offer, if `trove` CLI installed |
| NotebookLM (optional) | Podcast/infographic/mind map/flashcards, if `notebooklm-mcp` installed — skip with `--no-notebook` |
| Gemini Deep Research (optional, opt-in) | `--gemini` or `--gemini=N` (N up to 3); `--gemini` implies `--deep` (sets effort medium when `--deep` is omitted); needs Claude in Chrome signed in to Gemini. Account risk: Google Support says automating the Gemini app is not permitted, and it drives your account. Up to 60 min per report |
| Tavily Agent Skills | `/tavily-search`, `/tavily-research`, `tvly` CLI — after Step 2b (`tvly init --agent claude-code`) |
| Firecrawl (keyless) | Right away — free-tier search and scrape, no key |
| web-research (optional, self-hosted) | Search, crawl and package tools, if `web_research_url` and token are set (Step 3c) |

**After installation (keys optional):**
```
/learn-toolkit:learn Kafka event streaming
```

The domain (`tech`, `philosophy`, or `judaism`) is inferred from the subject and
announced before any research runs — override it with `--domain`:

```
/learn-toolkit:learn hilchot shabbat candle lighting --domain judaism
```

Default language follows the resolved domain (`tech` → `en`; `philosophy`/`judaism` →
`he`) — override with `--language <code>`:

```
/learn-toolkit:learn Rust ownership and borrowing --language en
```

The first run asks once where to keep research (suggested: `~/Documents/learn-research`) and
remembers it; `--out <folder>` sets or changes it without a question.

Skip the NotebookLM package for a given run:

```
/learn-toolkit:learn Next.js App Router --no-notebook
```

Add the NotebookLM and opt-in Gemini Deep Research lanes:

```
/learn-toolkit:learn agent harness engineering --deep --gemini
```

**After Tavily skills install (Step 2b):**
```
/tavily-search "Claude Code plugins"
/tavily-research "RAG architecture patterns"
tvly crawl "https://docs.example.com" --output-dir ./docs/
```

---

## Important notes for the AI assistant

- **NEVER ask for, display, or log API key values.** Not in chat, not in tool calls, not in file contents.
- If a user accidentally pastes a key, warn them to rotate it immediately
- The plugin bundles MCP configs (tavily, exa, exa-agent, firecrawl, web-research) via `.mcp.json`; Firecrawl runs keyless on its free tier; API keys come from the plugin's `userConfig` (system keychain) — no manual settings.json editing needed
- If the user's Claude Code version doesn't support plugins (< 1.0.33), fall back to manual skill installation using the skill files in `plugins/learn-toolkit/skills/` (see Option B in README)
