# learn-toolkit

A single Claude Code skill, `/learn-toolkit:learn`, for deep-diving into a subject.
It fans research out across Tavily, Exa, keyless Firecrawl, Sefaria, and Trove (formerly CandleKeep) with domain-aware
routing, synthesizes the findings, saves them locally, and optionally builds a
NotebookLM learning package (podcast, infographic, mind map, flashcards, study guide)
and offers to file the session into a Trove field-research book.

```
/learn-toolkit:learn <subject> [--domain tech|philosophy|judaism] [--language <code>] [--no-notebook] [--deep[=low|medium|high|xhigh]] [--gemini[=N]] [--out <folder>]
```

## Install

```
/plugin marketplace add yodem/learn-toolkit
/plugin install learn-toolkit@learn-toolkit-marketplace
```

Installation prompts for both optional keys and stores them in the system keychain. Exa search works keyless. A blank Tavily key leaves the Tavily MCP unusable. `/learn` then uses the `tvly` CLI (keyless search and extract work without login; run `tvly login` or `tvly init --agent claude-code` for full access), or enter the key with `/plugin configure learn-toolkit@learn-toolkit-marketplace`. Change keys with `/plugin configure learn-toolkit@learn-toolkit-marketplace`. Non-interactive `claude plugin install learn-toolkit@learn-toolkit-marketplace --config exa_api_key=…` is for CI only.

For Tavily CLI fallback: `curl -fsSL https://cli.tavily.com/install.sh | bash && tvly init --agent claude-code`. Search and extract work from `tvly` 0.1.6; `--deep` needs >= 0.1.8 (upgrade with `tvly update`, or `uv tool upgrade tavily-cli` below 0.1.8). The CLI now ships from npm as `@tavily/cli` (1.0+) and needs Node.js 20.1 or newer; the installer above installs it. The PyPI `tavily-cli` is deprecated and frozen at 0.2.2 (it still works and only adds a notice on stderr); move to npm with `npx @tavily/cli init`, then `uv tool uninstall tavily-cli`. The npm `tvly init` also adds the Tavily MCP server to Claude Code; `tvly init --skip-skills` signs in without touching agents. Never paste keys in chat.

The workflow needs **at least one** of Tavily, Exa, Firecrawl or web-research to run at all; everything else
(Sefaria, Trove, NotebookLM) is optional and degrades gracefully when absent. See
[Backends](#backends) below.

Start `/learn-toolkit:learn` in a fresh session: every later call re-reads what the session
already holds, so earlier work is paid for again throughout the run.

## Search limits

For two hours after a `/learn` call, a plugin hook limits the plugin's Tavily, Exa, Firecrawl
and web-research MCP tools in that session, for the main session and its helpers: at most 5
results a search (3 pages a Tavily extract, 5 pages otherwise), 40 search and fetch calls, no
identical repeat by the same helper, 400,000 returned characters in total and 30,000 per response (55,000 for a
`batch_crawl_urls` page batch, so that its arguments to continue survive). A cut response
keeps its beginning and its last 1,000 characters, says in between how much was left out and where the
beginning ends, and lists the source URLs of the left-out part. Not covered: the `tvly` and
`firecrawl` CLIs, Sefaria, Trove, NotebookLM and Exa `agent_run`, which follow only the
written rules. Also not covered: a result that is saved to a file (Claude Code does this with a
result too large for the context); reading that file back has no limit and is not counted.
The hook needs `python3`.

## How it routes

`/learn-toolkit:learn` resolves exactly one of three domains before doing any research:

| Domain | What it's for | Default language | Learning page ladder (Phase 6b): basics → advanced → research |
|--------|----------------|-------------------|-------------------------------------|
| `tech` | Software, infrastructure, tooling, frameworks, protocols, AI/ML engineering — anything better answered from docs, source code, or practitioner discussion | `en` | concepts and a minimal example → patterns and pitfalls → docs, repos, discussion |
| `philosophy` | Philosophical concepts, arguments, thinkers, traditions — answered from argument and secondary literature, no primary Jewish text at the center | `he` | the question and its terms → positions and objections → literature |
| `judaism` | Torah, Talmud, halakha, midrash, Jewish thought — whenever a primary Jewish text is the thing being studied, even under a philosophical framing | `he` | the text and its plain meaning → commentators and halakha → scholarship |

**Domain resolution:** if `--domain` is passed, it always wins. Otherwise the subject is
matched against each domain's identity description; if genuinely ambiguous, it defaults
to `tech` and says so — correct it with `--domain` on the next run.

**Language resolution:** `--language <code>` if passed, else the resolved domain's
default from the table above. Every phase uses this resolved value — nothing is
hardcoded.

Each domain has its own subagent roster, source ranking, and query patterns (see
`skills/learn/references/domains/{tech,philosophy,judaism}.md`) — the workflow reads the
resolved domain's file in full before dispatching any research.

## What a run does

1. **Phase 0 — Discover tools.** Checks Tavily (CLI and MCP), Exa MCP, Firecrawl (MCP and
   CLI), web-research, Sefaria MCP, Trove CLI, and NotebookLM MCP. Reports a matrix of
   what's available.
2. **Phase 0.5 — Resolve domain and language, and size the web lanes,** read the domain
   file, announce the routing before spending any research call. Tavily, Exa and Firecrawl
   are the web lanes: **2 by default**, 1 for a simple subject, 3 for a complex one (a
   comparison, an open debate, several subsystems, or `--deep`).
3. **Phase 1 — Parallel research fan-out.** The chosen web lanes plus the fixed roles,
   dispatched in a single message: the `web` subagent on the self-hosted open search
   (SearXNG) runs on every run when it is connected, and a `library` subagent
   scans Trove (see [Trove](#trove) below) unconditionally on every
   domain. Each subagent returns digests (URL/id, title, kind, why it matters, key
   claims) — never raw page dumps.
4. **Phase 2 — Merge and synthesize.** Dedupe, rank by the domain's source hierarchy,
   write a synthesis in three sections, basics first: **Basics** (terms
   defined, a mental model, a minimal example — no numbers or tables), **Advanced
   usage**, **Related research**.
5. **Phase 2.5 — Save local files.** Always runs, regardless of what backends were
   available. Output goes to `learn-<topic-slug>/` in your [research folder](#output) —
   **`/tmp` is never used** for this durable output. A new run on a finished subject
   keeps the old folder under another name. **Phase 2.6** then checks every link and
   compares five claims with their sources.
6. **Phase 3-5 — NotebookLM package (optional).** Loads sources into a notebook, then
   generates podcast, infographic, mind map, flashcards, and a domain-adapted study
   guide in parallel, and polls until each artifact completes. See
   [NotebookLM is optional](#notebooklm-is-optional) below.
7. **Phase 6 — Companion visuals.** An ASCII diagram of the basics in the terminal
   (concept map, flowchart or architecture sketch), then a **learning page** for every
   domain: one HTML page in the same basics → advanced usage → related research order,
   saved as `learning-page.html` in the research folder and published as a Claude Code
   Artifact. Without the Artifact tool the local file is kept and its path reported.
8. **Phase 7 — Trove field-research offer (optional).** If Trove is
   available, interactively asks whether to file today's findings into a per-topic
   field-research book. See [Trove](#backends) below.

## Backends

| Backend | Required? | What it's for | If missing |
|---------|-----------|----------------|------------|
| Tavily | One search backend required | General web search, official docs, community discussion | If Exa, Firecrawl and web-research are also missing, the workflow **stops** before Phase 0.5 with setup instructions — the only hard stop in the whole workflow |
| Exa | One search backend required | `web_search_exa`, `web_fetch_exa`, and targeted `web_search_advanced_exa` | Same as above |
| Exa Agent | Optional; key required | Opt-in `agent_run` research with `--deep` | Use Tavily research or skip deep results |
| Sefaria | Optional, `judaism` only | Primary-text search and commentary chains — the authoritative source for that domain | The web lanes carry more weight; noted in the domain announcement |
| Trove | Optional | Unconditional library scan via the `library` subagent (Phase 1) on every domain; interactive field-research offer (Phase 7) | Both phases skip silently — no error, no interruption |
| NotebookLM | Optional | Podcast, infographic, mind map, flashcards, study guide | Phases 3-5 skip **as one unit** with a single notice — research, local files, and the Trove offer are unaffected |
| Firecrawl | Optional, free tier | `firecrawl_search`, plus `firecrawl_scrape` on its own results, favouring JS-heavy pages and public PDFs; keyless MCP, or the signed-in CLI as fallback | Rate-limited and refused on some VPNs/proxies: the lane drops out and the run continues |
| web-research | Optional, self-hosted; runs on every run when connected | Free SearXNG search, batch search and crawl, stealth scraping, package/GitHub/changelog/API-docs lookups | Only the web-research server shows as failed; every other backend works unchanged |

### NotebookLM is optional

NotebookLM is not required to get value from `/learn-toolkit:learn`. If it isn't
configured, or you pass `--no-notebook`, phases 3, 4, and 5 skip together and the
workflow prints exactly one notice:

> NotebookLM not available — skipping the notebook package. Research, local files and
> the Trove offer are unaffected.

The notebook/artifact tables are simply omitted from the final report; the workflow
never stops because of this. The **only** hard stop in the entire workflow is having
zero available search backends (Tavily, Exa, Firecrawl and web-research all missing).

### Exa tools

| Tool | Use |
|------|-----|
| `web_search_exa` | Quick broad searches and code examples |
| `web_fetch_exa` | Fetch selected source pages with a character limit |
| `web_search_advanced_exa` | Targeted search with domain filters, date windows, and highlights |
| `agent_run` | Optional deep research, only when `--deep` is passed; requires an Exa key |

The former specialized Exa search tools and retired categories are no longer supported by this plugin. Search works keyless; Agent requires an Exa key.

Since Exa 3.0 (Oct 2026) subagents pick an advanced-search `type`: `lite` for cheap triage, `auto` when a call needs a parameter Lite rejects (summaries, `maxAgeHours`). The legacy `fast` and `instant` types are not used. The kind of page goes in the query wording; the removed or deprecated options `category`, `subpages` and `additionalQueries` must not be passed.

### Deep research (`--deep`)

`--deep` opts into Exa Agent with medium effort by default. Set `--deep=low|medium|high|xhigh` to choose the effort. Approximate prices per run are low $0.025, medium $0.10, high $0.50, and xhigh $1.00 ([Exa Agent quickstart](https://exa.ai/docs/agent/quickstart)). The plugin deliberately does not offer Exa's metered `auto` and `ultra` efforts, so a `--deep` run always has a fixed price. When the Exa key is blank, the workflow uses Tavily research if the CLI is available; otherwise it reports that a key is needed and continues.

`--deep` also adds two extra lanes after the Exa/Tavily run.

**NotebookLM Deep Research.** When NotebookLM is set up and `--no-notebook` is not passed, NotebookLM runs its own web Deep Research on three scoped questions (core concepts, current best practices, open debates and failure modes). Jobs run one after another. Each report and its top 12 sources are imported into the topic notebook under the 98-source budget, and the report is read back as digests for synthesis. A failed or timed-out job is skipped and the run continues. See `skills/learn/references/notebooklm-deep-research.md`.

**Gemini app Deep Research (`--gemini`, opt-in).** `--gemini` runs one Gemini app Deep Research report. `--gemini=N` runs up to N reports, with N at most 3. It drives the Gemini web app in your Chrome through Claude in Chrome. Needs Claude in Chrome connected and signed in to Gemini. Reports take up to 60 minutes each and run one at a time. Finished reports are saved under `learn-<topic-slug>/gemini-reports/` in your research folder and added to the notebook as text sources. See `skills/learn/references/gemini-deep-research.md`.

Account risk: Google Support has said that automating the Gemini app is not permitted. This lane drives your signed-in Google account. It is opt-in only and never runs without `--gemini`.

### Trove

If the `trove` CLI is on your `PATH` (install the Trove plugin, `trove@trove`),
`/learn-toolkit:learn` will:

- **Scan the library** via the `library` subagent, one of the parallel subagents
  dispatched in Phase 1's fan-out, for existing documents on the topic before
  synthesizing — this runs unconditionally on every invocation when Trove is
  available, on every domain, and returns a digest like every other backend rather than
  a standalone report. There is no flag to disable it.
- **Offer to file findings** (Phase 7) into a per-topic field-research book, at the end
  of the run — this is an interactive question, not a flag. Decline it and nothing is
  written.

There is no `--ck-write` or `--no-ck-read` flag in this version — both behaviors above
replaced the old flag-gated design outright.

## Setup

### Tavily

**Option A — CLI (recommended):**
```bash
curl -fsSL https://cli.tavily.com/install.sh | bash
tvly login                                 # opens browser for OAuth
# or: tvly login --api-key tvly-YOUR_KEY
```
The workflow checks CLI auth with `tvly auth --json` and its `authenticated` field (the
exit code is 0 even when signed out; `tvly --status` drops the auth line when piped). Search and extract work from `tvly` 0.1.6; `--deep` needs >= 0.1.8 (upgrade with `tvly update`, or `uv tool upgrade tavily-cli` below 0.1.8).

**Option B — MCP server:** enter the key through `/plugin configure learn-toolkit@learn-toolkit-marketplace`. A blank Tavily key leaves the MCP unusable; use the `tvly` CLI or configure the key.

### Exa

Exa search works keyless. To increase its rate limit and enable `--deep`, set the key with `/plugin configure learn-toolkit@learn-toolkit-marketplace` and reload plugins or restart Claude Code.

### Sefaria (optional, `judaism` only)

Configured separately as an MCP server; only matters when the resolved domain is
`judaism`. If unavailable, the web lanes carry more weight —
Sefaria is never substituted with open-web search for the primary text.

### Trove (optional)

Install the Trove plugin (`trove@trove`) so the `trove` CLI is on your `PATH`. Detected
automatically — no configuration in this plugin.

### NotebookLM (optional)

Install [notebooklm-mcp-cli](https://github.com/jacob-bd/gemini-notebook-mcp-cli), then:

```bash
nlm login
```

### Firecrawl (free tier)

The bundled `firecrawl` server points at `https://mcp.firecrawl.dev/v2/mcp` with no key: search, scrape and parse work on Firecrawl's keyless free tier, with a per-network rate limit. For a signed-in fallback, install the CLI with `npx -y firecrawl-cli@latest init --all --browser` and sign in on the website (a free account has 1,000 credits a month); `/learn` switches to it when the MCP is missing or refuses a call. `/learn` caps each Firecrawl subagent at 2 searches and 3 scrapes. Crawl, map, extract and the agent endpoints are not used.

### web-research (optional, self-hosted)

A self-hosted server ([elad12390/web-research-assistant](https://github.com/elad12390/web-research-assistant) plus SearXNG, 16 tools) that adds free, unlimited SearXNG search, stealth scraping, an optional residential proxy (`PROXY_URL`, e.g. Evomi, where the `country` argument routes a request through that country), and package, GitHub, changelog and API-docs lookups. Deployment steps are in [`infra/web-research`](https://github.com/yodem/learn-toolkit/tree/main/infra/web-research).

Set two plugin settings with `/plugin configure learn-toolkit@learn-toolkit-marketplace`, then run `/reload-plugins`:

- `web_research_url`: `http://<WRA_BIND_IP>:8765/mcp`
- `web_research_token`: the server's token (sensitive; enter it in the configure prompt, never in chat)

Both are optional. With the URL blank, only the web-research server fails ("URL is unset or invalid"); Tavily and Exa still connect. A wrong token shows as failed with `AUTH_HEADER_REJECTED` (401) in `/mcp`.

## API key safety

- **Never ask for, display, or log an API key value** — not in chat, not in tool calls,
  not in file contents.
- If you accidentally paste a key into the chat, **rotate it immediately** at the
  provider (Tavily, Exa, etc.) — treat it as compromised the moment it's been typed.
- Keys live only in sensitive plugin `userConfig`, stored in the system keychain and
  passed as MCP headers. Change them with `/plugin configure learn-toolkit@learn-toolkit-marketplace`.

## Keeping the backends current

Run `bash plugins/learn-toolkit/scripts/lint-skill.sh` to check skill references,
deprecated Exa tools and categories, MCP server configuration, sensitive key
configuration, and Exa tool agreement across all configured Exa servers.

## Examples

```bash
# tech — inferred domain, English output, full package
/learn-toolkit:learn Next.js App Router

# judaism — explicit domain, Hebrew output (default), no NotebookLM configured
/learn-toolkit:learn hilchot shabbat candle lighting --domain judaism

# philosophy — inferred domain, degraded search (only Exa available)
/learn-toolkit:learn the Ship of Theseus and personal identity

# skip the NotebookLM package explicitly
/learn-toolkit:learn Rust ownership and borrowing --no-notebook

# override the inferred/default language
/learn-toolkit:learn Kafka event streaming --language en

# choose or change the research folder (remembered)
/learn-toolkit:learn Kafka event streaming --out "~/Documents/my research"
```

## Output

The first run asks where to keep research, before any search. It suggests
`~/Documents/learn-research`; if `~/dev/learn-research` already holds research, it offers to keep using
that first. It asks once: the answer is saved in
`${XDG_CONFIG_HOME:-~/.config}/learn-toolkit/config.json`, and `--out <folder>` sets or changes it.
Old research is not moved, and an unfinished run goes on in the folder where it started. When nobody
can answer and no folder is saved, the run uses `~/dev/learn-research` if it holds research, and
otherwise stops before research.

Research is always saved locally, regardless of which optional backends are available:

```
<research-folder>/learn-<topic-slug>/
  README.md              — index with TOC, metadata, domain, date
  research-summary.md    — the synthesis, basics first
  sources/
    01-primary.md        — official docs, or Sefaria text, per domain
    02-library.md        — Trove sources
    03-community.md      — discussion and practitioner sources
    04-articles.md
```

When NotebookLM is available, the run also reports a notebook table and an artifact
status table (podcast, infographic, mind map, flashcards, study guide). NotebookLM
notebooks cap at 100 sources; the workflow overflows to a new notebook before the cap is
hit.

## File Structure

```
learn-toolkit/                                 # Plugin root (plugins/learn-toolkit/)
├── .claude-plugin/
│   └── plugin.json                            # Plugin manifest (name, version 2.7.0)
├── .mcp.json                                   # MCP servers (tavily, exa, exa-agent, firecrawl, web-research); keys from userConfig
├── hooks/
│   ├── hooks.json
│   ├── limit-search.py
│   ├── validate-output.sh
│   └── verify-artifacts.sh
├── scripts/
│   └── lint-skill.sh                           # Skill lint (see Development)
├── references/
│   └── setup-guide.md                          # AI-assistant install walkthrough
├── README.md                                   # This file
├── LICENSE
└── skills/
    └── learn/
        ├── SKILL.md                            # The one command: phases, flags, routing
        ├── scripts/
        │   ├── probe.py                        # Which command-line tools exist
        │   ├── state.py                        # State of a run: save, resume, check each phase
        │   └── check_links.py                  # Sections, sources, links and five claims
        └── references/
            ├── domains/
            │   ├── tech.md
            │   ├── philosophy.md
            │   └── judaism.md
            ├── later-phases.md                # Phases 2, 2.5, 2.6 and 7
            ├── notebooklm-deep-research.md    # NotebookLM Deep Research lane (--deep)
            ├── gemini-deep-research.md        # Gemini app Deep Research lane (--gemini)
            ├── notebooklm-loading.md           # Notebook overflow logic
            ├── artifact-generation.md          # NotebookLM tool signatures
            ├── trove-integration.md            # Trove read/write reference
            ├── firecrawl.md                    # Firecrawl (MCP + CLI) reference
            └── web-research.md                 # web-research tool reference
```

## Development

Run `bash scripts/lint-skill.sh` from the plugin root before committing any change to
`skills/learn/SKILL.md` or its references — it derives everything from the files at
runtime, so it stays meaningful as the skill evolves. It runs 13 checks; the first seven:

1. **Undefined variables** — every `$VAR` used in `SKILL.md` is assigned or derived
   somewhere in the file, aside from a small whitelist of real environment variables.
2. **Body commands vs. `allowed-tools`** — every shell command the skill body instructs
   the agent to run is actually covered by the frontmatter's `allowed-tools`.
3. **Count-vs-enumeration drift** — a stated count ("the five keys") matches the size of
   the list, JSON object, or comma list right next to it.
4. **Cross-file Exa tool-name agreement** — every `*_exa` tool named in prose across the
   skill, its domain references, and the READMEs is actually enabled in `.mcp.json`.
5. **Deprecated tool names** — `crawling_exa`, `deep_researcher_start`, and
   `deep_researcher_check` appear nowhere except on a line that also says why not to use
   them.
6. **Referenced files exist** — every `references/*.md` path `SKILL.md` points to is
   actually present on disk.
7. **Phase numbering** — `### Phase N` headings in `SKILL.md` are non-decreasing, with no
   duplicates or out-of-order phases.

The other six check the MCP config, no hardcoded MCP tool prefixes, no env-var key advice
and bounded `agent_run` polling, and that web-research stays optional, uses known tool
names and appears in the routing matrix.

Exits 0 on a clean run, 1 with a `FAIL: <check> — <detail>` line per finding otherwise.

## License

MIT
