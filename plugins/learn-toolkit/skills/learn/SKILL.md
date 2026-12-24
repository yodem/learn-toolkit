---
name: learn
description: "Domain-aware deep learning workflow. Researches a subject across Tavily, Exa, keyless Firecrawl, Sefaria and Trove (formerly CandleKeep), plus the self-hosted open-search (web-research) server on every run, with two web-search subagents by default (one for a simple subject, three for a complex one), then optionally builds a NotebookLM package and files findings into a Trove field-research book. Routes by domain: tech, philosophy, judaism. Do NOT use for quick factual lookups or for a single URL — use a direct web search instead."
argument-hint: "<subject> [--domain tech|philosophy|judaism] [--language <code>] [--no-notebook] [--deep[=low|medium|high|xhigh]] [--gemini[=N]]"
allowed-tools: Task, Write, Read, Artifact, Bash(tvly *), Bash(firecrawl *), Bash(uv tool list), Bash(uv tool upgrade tavily-cli), Bash(pipx upgrade tavily-cli), Bash(mktemp *), Bash(python3 *), Bash(trove *), Bash(ck *), Bash(echo *), Bash(mkdir *), Bash(test *), Bash(cat *), Bash(cp *)
metadata:
  author: Yotam Fromm
  version: 2.5.1
  mcp-server: tavily, exa, exa-agent, firecrawl, web-research, notebooklm-mcp
  category: learning
  tags: [research, domains, tavily, exa, firecrawl, sefaria, trove, notebooklm]
---

# Learn Workflow

## Important

`/learn <subject>` routes research across exactly three domains: **tech**, **philosophy**,
**judaism**. The domain is inferred from the subject unless `--domain <domain>` is passed,
in which case the flag always wins. Each domain has a language default —
`tech` → `en`; `philosophy` → `he`; `judaism` → `he` — overridden by `--language <code>`
when present. Never hardcode a language; use the value resolved in Phase 0.5.

**Teach basics first.** Everything this workflow shows the user — the synthesis, the
learning page, the final report — runs in one order: **basics → advanced usage →
related research**. Assume the user is new to the subject. Define every term before using
it, say what problem the subject solves before how it works, and give one small concrete
example before any generalization. No numbers, benchmarks, version tables or comparison
grids in the basics; when a number appears later, say in the same sentence what it
measures and why it matters. A table is never the first thing the user sees.

CRITICAL: follow the phases in order. Each phase has a verification gate — do not
proceed until it passes. The **only** hard stop in this entire workflow is zero
available search backends (Phase 0). Every other missing tool — NotebookLM, Trove,
Sefaria, one of the search backends — degrades the run instead of stopping it.

## Instructions

### Phase 0: Discover Available Tools

**Mandatory. Do not skip.**

#### Steps 0a and 0a-2: Tavily and Firecrawl CLI

Load `${CLAUDE_SKILL_DIR}/references/phase0-cli-probes.md` and run both probes. They set `HAS_TAVILY_SKILLS`, `HAS_TAVILY_RESEARCH_CLI`, `HAS_TAVILY_CLI_AUTH` and `HAS_FIRECRAWL_CLI`; never run `firecrawl login` yourself.

#### Step 0b: MCP backends

Run these `ToolSearch` calls in parallel:

1. `ToolSearch(query="+tavily tavily_search")` — match tools ending in
   `__tavily_search` / `__tavily_extract`.
2. `ToolSearch(query="+exa web_search_advanced_exa")` and
   `ToolSearch(query="agent_run")`. Plugin tools are namespaced
   `mcp__plugin_learn-toolkit_<server>__<tool>`; a user may also have their own server,
   so match by suffix. `HAS_EXA` means a tool ending in `__web_search_advanced_exa`
   exists. `HAS_EXA_AGENT` means a tool ending in `__agent_run` exists on a server
   whose name contains `exa`. Use the full discovered tool names in every subagent prompt.
   This workflow uses `web_search_advanced_exa`, `web_search_exa`, and
   `web_fetch_exa`; it uses `agent_run` only with `--deep`.
3. `ToolSearch(query="+sefaria text search")` — look for
   `mcp__claude_ai_Sefaria__text_search`. Only needed if the domain resolves to
   `judaism`, but cheap to check now alongside the others.
4. `ToolSearch(query="+notebooklm")` — look for `mcp__notebooklm-mcp__notebook_create`,
   `source_add`, `studio_create`, `studio_status`. Also look for `research_start`,
   `research_status` and `research_import`, used only by the `--deep` NotebookLM lane.
5. `ToolSearch(query="batch_crawl_urls stealth_scrape")` — the optional self-hosted
   web-research server; details in `${CLAUDE_SKILL_DIR}/references/web-research.md`. If it
   finds nothing, re-run this one query once after the other probes finish; never retry per subagent.
6. `ToolSearch(query="+firecrawl firecrawl_search")` — the keyless (free tier) Firecrawl
   server; match tools ending in `__firecrawl_search`, `__firecrawl_scrape` and
   `__firecrawl_parse`. Details in `${CLAUDE_SKILL_DIR}/references/firecrawl.md`.
7. `ToolSearch(query="+claude-in-chrome tabs_context")` — match a tool ending in
   `__tabs_context_mcp`. Only matters with `--gemini`.

Also note whether the `Artifact` tool is in your tool list (it is a built-in Claude Code
tool, not an MCP server, so no `ToolSearch` is needed).

Set:
- `HAS_TAVILY_MCP` = true if a tool ending in `__tavily_search` was found.
- `HAS_TAVILY` = true if `HAS_TAVILY_MCP` OR `HAS_TAVILY_SKILLS`.
- `HAS_EXA` = true if a tool ending in `__web_search_advanced_exa` was found.
- `HAS_EXA_AGENT` = true if `agent_run` was found on a server whose name contains `exa`.
  No `__agent_run` but a tool ending in `__authenticate` on a server whose name contains
  `exa-agent` means it needs auth: show `[Exa Agent ✗ (needs auth / Exa key)]`, not "not found".
- `HAS_SEFARIA` = true if `mcp__claude_ai_Sefaria__text_search` was found.
- `HAS_NOTEBOOKLM` = true if the NotebookLM tools were found.
- `HAS_NOTEBOOKLM_RESEARCH` = true if `HAS_NOTEBOOKLM` and the three research tools were found.
- `HAS_ARTIFACT` = true if the `Artifact` tool is available.
- `HAS_WEB_RESEARCH` = true if a tool ending in `__batch_crawl_urls` exists on a server whose name contains `web-research`.
- `HAS_FIRECRAWL_MCP` = true if a tool ending in `__firecrawl_search` was found.
- `HAS_FIRECRAWL` = true if `HAS_FIRECRAWL_MCP` OR `HAS_FIRECRAWL_CLI`.
- `HAS_CHROME` = true if a tool ending in `__tabs_context_mcp` was found.

If a Tavily MCP call returns an error containing `Invalid Tavily API key`, set
`HAS_TAVILY_MCP=false` and continue with the `tvly` CLI if available. Keyless CLI search
and extract work without login; `tvly login` or `tvly init --agent claude-code` enables
full CLI access.

With no `__tavily_search` tool, show `[Tavily MCP ✗ (key rejected or blank: /plugin configure learn-toolkit@learn-toolkit-marketplace)]`.

#### Step 0c: Trove CLI

```bash
if command -v trove >/dev/null 2>&1; then echo "TROVE_CLI=true"
elif command -v ck >/dev/null 2>&1; then echo "TROVE_CLI=legacy"
else echo "TROVE_CLI=false"; fi
```

Set `HAS_TROVE = true` only when `trove` exists. If only the legacy `ck` CLI exists
(`TROVE_CLI=legacy`), report "found the legacy `ck` CLI; install/upgrade to `trove`", set
`HAS_TROVE = false` and treat Trove as unavailable. Missing is not an error.

#### Report the matrix

```
Research backends: [Tavily MCP ✓/✗] [Tavily CLI ✓/✗] [Tavily CLI auth ✓/✗] [Exa ✓/✗] [Exa Agent ✓/✗] [Sefaria ✓/✗] [Trove ✓/✗] [NotebookLM ✓/✗] [NotebookLM research ✓/✗] [Artifact ✓/✗] [Web research ✓/✗] [Firecrawl MCP ✓/✗] [Firecrawl CLI ✓/✗] [Chrome ✓/✗]
```

When `$GEMINI_RUNS` is set, add `(Gemini lane: N runs)` after the Chrome entry.

When `[Web research ✗]`, read the server's failure reason from the session-start status or `/mcp`, and print one cause with its fix, in bold:

- **✗ not configured** (`INVALID_CONFIG`, blank `web_research_url`): normal if you don't self-host, not an outage. To enable it, deploy `infra/web-research` and set `web_research_url` and `web_research_token` with `/plugin configure learn-toolkit@learn-toolkit-marketplace`.
- **✗ token rejected** (`AUTH_HEADER_REJECTED`, HTTP 401): re-enter `web_research_token` with `/plugin configure learn-toolkit@learn-toolkit-marketplace`.
- **✗ unreachable** (a connection error such as ENOTFOUND, ECONNREFUSED or a timeout): the server is down or the network to it (for example Tailscale) is off. Check the server, then restart the session.

**The only hard stop in the workflow:** if `HAS_TAVILY`, `HAS_EXA`, `HAS_FIRECRAWL` and `HAS_WEB_RESEARCH` are all false,
halt before Phase 0.5 (see `references/error-recovery.md` for the exact directive). Show
setup instructions for every missing backend and end with "Run `/learn-toolkit:learn $ARGUMENTS` again
after fixing the above." Do not fall back to bare `WebSearch`.

**web-research runs on every run.** It is the free open search (SearXNG) on the user's own
server, so its `web` role is dispatched whenever `HAS_WEB_RESEARCH` is true and never counts
toward `$WEB_LANES`. When it is false, print the `[Web research ✗]` cause and fix above in bold, then continue.

When `HAS_TAVILY` and `HAS_EXA` are both false, the web lanes come from Firecrawl alone (see
Phase 0.5) plus web-research. A run that then finds nothing at all is stopped by the
Phase 1 verification gate.

When a backend is missing, print its message from the same reference file (Tavily, Exa, Firecrawl).

Every other backend degrades instead of stopping:
- `HAS_SEFARIA = false` — only matters if the resolved domain is `judaism`; note it in
  the domain announcement and let the web lanes carry more weight.
- `HAS_TROVE = false` — the library subagent and Phase 7 offer are skipped silently.
- `HAS_NOTEBOOKLM = false` — see Phase 3-5.
- `HAS_ARTIFACT = false` — the Phase 6b learning page is still written locally, just not
  published (see Phase 6b).

### Phase 0.5: Resolve Domain

Determine `$DOMAIN`:

1. If `--domain tech|philosophy|judaism` was passed, use it. The flag always wins over
   inference.
2. Otherwise, infer from the subject by matching it against each domain's `## Identity`
   paragraph in `${CLAUDE_SKILL_DIR}/references/domains/<domain>.md`:
   - Software, infrastructure, tooling, languages, frameworks, protocols, AI/ML
     engineering, or anything better answered from documentation/source code/practitioner
     discussion → `tech`.
   - A primary Jewish text (Torah, Talmud, halakha, midrash) is the thing being studied,
     even when the framing is philosophical → `judaism`.
   - Philosophical concepts, arguments, or thinkers answered from argument and secondary
     literature, with no primary Jewish text at the center → `philosophy`.
   - If genuinely ambiguous, default to `tech` and say so plainly in the announcement —
     the user can correct with `--domain`.

Resolve `$LANGUAGE`: `--language <code>` if passed, else the domain default (`tech` →
`en`; `philosophy`/`judaism` → `he`).

Derive `$SUBJECT`: `$ARGUMENTS` with every `--flag value` pair (`--domain <x>`,
`--language <x>`, `--no-notebook`, `--deep`, `--deep=<effort>`, `--gemini`, `--gemini=<N>`) stripped out, leaving only the subject text. This is
the value handed to every subagent in Phase 1 and stored as `"topic"` in the state file
in Phase 2.

Parse deep mode before deriving the subject: bare `--deep` sets `$DEEP_EFFORT=medium`;
`--deep=low|medium|high|xhigh` sets that effort. The effort is only read from the
`--deep=<effort>` form: in `--deep high` the word `high` stays part of the subject. Any other
`--deep=` value prints the allowed values and uses `medium`. Without the flag, leave
`$DEEP_EFFORT` unset.

Parse the Gemini lane the same way: bare `--gemini` sets `$GEMINI_RUNS=1`; `--gemini=N` sets
N for N in 1..3 (any other value prints the allowed values and uses 1). `--gemini` alone
implies deep mode: if `$DEEP_EFFORT` is unset, set it to `medium`. Without the flag, leave
`$GEMINI_RUNS` unset; the Gemini lane never runs without `--gemini`.

Read `${CLAUDE_SKILL_DIR}/references/domains/$DOMAIN.md` in full before doing anything
else — it defines the Phase 1 roster, Source Ranking, Query Patterns, and Output
Settings used by every later phase.

**Size the web lanes.** The web lanes are the Tavily, Exa and Firecrawl subagents; Trove,
Sefaria and web-research are fixed roles and never count. Set `$WEB_LANES`:

- **2 by default.**
- **1** when the subject is simple: one narrow, well-defined term, tool, option or text
  with settled sources (e.g. "Python walrus operator", "what is a CRDT").
- **3** when the subject is complex: it compares two or more technologies or positions,
  spans several subsystems or schools, is an open debate, or `--deep` is set.

Never more than 3. Pick the lanes from the domain file's web-lane order, skipping
backends that are unavailable (`HAS_TAVILY`, `HAS_EXA`, `HAS_FIRECRAWL`); with fewer
available backends than `$WEB_LANES`, run the ones there are. Set `$LANES` to the chosen
backends.

**Announce before spending any research call:**

```
Domain: <name> (inferred|--domain) — <primary sources for this domain, one clause>. Override with --domain.
Web lanes: <n> (<default|simple|complex>: <one-clause reason>) — <backends in $LANES>, plus web-research.
```

Example: `Domain: tech (inferred) — official docs, source repos, practitioner discussion. Override with --domain.`
followed by `Web lanes: 2 (default) — tavily, exa, plus web-research.`

**Verification gate:** domain announced, lane count and backends announced, resolved
language known, domain file read.

### Phase 1: Parallel Research Fan-Out

Dispatch the domain's fixed roles whose backend is available plus one subagent per
backend in `$LANES` **in a single message** (one `Task` call each, all in the same turn —
this is a real fan-out, not a sequence). A query intent of a backend that is not in
`$LANES` moves to the first lane, as the domain file says. For each subagent, hand it:

1. The subject (`$SUBJECT`, derived in Phase 0.5).
2. Its roster entry — role name and which backend/tools it owns, verbatim from the
   domain file.
3. That backend's `## Query Patterns` from the same domain file — the exact query
   shapes, flags, and (for Exa) the "describe the ideal page" framing.
4. The return contract below, reproduced in the subagent's prompt.
5. For a web lane: any query intents moved to it from a backend not in `$LANES`, spelled
   out with their query patterns. For the Firecrawl lane: `HAS_FIRECRAWL_MCP`,
   `HAS_FIRECRAWL_CLI` and the discovered tool names, so it can pick its route.

**Return contract — every subagent returns digests, never raw pages, targeting roughly
1,000-2,000 tokens of distilled findings total (a target to aim for, not a hard count to
enforce):**

```json
[{"url": "...", "title": "...", "kind": "official_docs|tutorial|discussion|library|primary_text|deep_research",
  "why_it_matters": "one sentence", "key_claims": ["...", "..."]}]
```

A subagent that dumps full page text or raw HTML back into the parent context has
failed its contract — tell it explicitly to summarize, not paste. This budget is what
keeps the orchestrator's context clean across a multi-subagent fan-out instead of
accumulating every subagent's raw exploration.

**Token-economy rules — include in every subagent's prompt:**

- Tavily (MCP or CLI) and Exa subagents: paste the rules of `${CLAUDE_SKILL_DIR}/references/search-rules.md`, its limits included, into their prompts (Tavily CLI output goes to a `mktemp -d` file read through a Python filter; Exa uses the discovered `__web_search_advanced_exa`, `__web_search_exa` and `__web_fetch_exa` tools with type `lite` or `auto`).
- Keyless Exa budget: the skill cannot read the Exa key, so whenever `HAS_TAVILY` is false,
  or a rate-limit error was seen in Phase 1 (on re-dispatch), each subagent gets at most 2
  Exa searches plus 3 fetches, prefers web-research `batch_web_search` when `HAS_WEB_RESEARCH`,
  and says so in its digest.
- Firecrawl subagents (only when `firecrawl` is in `$LANES`) follow
  `${CLAUDE_SKILL_DIR}/references/firecrawl.md`: MCP on the keyless free tier, or the
  signed-in CLI when the MCP is missing or refused; either way at most 2
  `firecrawl_search` calls and 3 `firecrawl_scrape` calls (on its own search results) per subagent, markdown only,
  main content only; digests only. On a keyless limit or refusal (`KEYLESS_*`, 403,
  429, "daily limit") switch to the CLI when `HAS_FIRECRAWL_CLI` (the same budget, counted
  across both routes); otherwise, or when the CLI also fails or is out of credits, stop
  calling Firecrawl and return what you have.
- web-research subagents (only when `HAS_WEB_RESEARCH`) follow
  `${CLAUDE_SKILL_DIR}/references/web-research.md`: one batch call per lane, digests only.
- Sefaria subagents (domain `judaism` only) resolve the topic to a citation first, then
  pull commentary chains — never substitute open-web search for the primary text.
- Trove `library` subagents follow
  `${CLAUDE_SKILL_DIR}/references/trove-integration.md` — list with the filter command of
  its Step 1 (only matching titles are printed, never the whole list), take up to 3 books,
  `trove items toc` then `trove items read` for at most 10 pages in total, and return the
  same digest contract (`kind: "library"`).

**Verification gate:** every dispatched subagent returned at least one digest entry, and
combined the roster produced at least 5 unique URLs/sources. If not, run **one** recovery
round, then proceed. If the whole roster (Sefaria and Trove included) still returned zero
sources after it, stop with the Phase 0 setup instructions instead of synthesizing from
nothing; if only the web side came back empty, continue on the primary and library
sources with a one-line degraded-web notice.

1. A web lane that failed or came back empty is replaced by the next available backend
   not in `$LANES` (domain order): update `$LANES` to swap it in first, then dispatch it
   with that lane's query intents and the handoff items above.
2. Otherwise (no lane failed, or no spare backend), re-dispatch the weakest subagent once
   with a broadened query.
   A lane whose backend was refused (for Firecrawl: both MCP and CLI routes) is never
   re-dispatched in the same run; pick the weakest of the other subagents instead.
 Report the fan-out as `k of N subagents returned`
in the final report, naming any lane that was refused or empty.

### Deep research (only with --deep)

Load `${CLAUDE_SKILL_DIR}/references/deep-research.md` only when `--deep` or `--gemini` is set, and follow it as Phase 1b (it runs after the fan-out). Otherwise skip it. The Exa `agent_run` there is polled with its `runId` until the status is `completed`; keep the run ID as `DEEP_RUN_ID=<run id>`.

### Phase 2: Merge and Synthesize

1. Collect every subagent's digest array. Deduplicate by URL (library/primary-text
   entries dedupe by id instead).
2. Rank by the resolved domain's `## Source Ranking` order. A `deep_research` entry takes
   the tier of its cited source; when that is unclear, rank it just below the domain's
   first tier. Digests from the NotebookLM and Gemini Deep Research lanes merge with the other
   `deep_research` entries.
3. Write a synthesis of at least ~500 words (~3000 characters — the validation hook
   warns below 2500), drawing only from the digests' `why_it_matters` and `key_claims`,
   not from re-fetching pages. It has one section per tier of the
   resolved domain's `## Output Settings` → Learning ladder line, in this order:
   - A `## Basics` section — what the subject is, the problem it solves, the core terms (each
     defined in plain words), one mental model, one minimal example. No numbers or
     tables.
   - A `## Advanced usage` section — how it is used in depth: patterns, tradeoffs, pitfalls, edge
     cases, building only on terms the Basics already defined.
   - A `## Related research` section — what the sources add: the strongest sources and their key
     claims, where they disagree, open questions.
4. Save the workflow state file. The validation hook requires five keys — `topic`,
   `domain`, `notebooks`, `total_sources`, `local_path` — and rejects the file if any is
   missing. Also write a sixth top-level key, `candlekeep` (`read_ids`, `write_id`; the key keeps its
   legacy name because it is persisted on disk): the
   hook ignores it, but Phase 7 reads and updates `candlekeep.write_id` when filing
   findings, so it must be present from the start. When Phase 1b already wrote the file
(either the NotebookLM or the Gemini lane), Read it and write it back with these keys, keeping its
`notebooks`, `total_sources`, `notebooklm_research` and `gemini_research` values; never overwrite them with empty values. Also write
`notebooklm_research` and `gemini_research` (lists, empty when that lane did not run) and
`deep_run_id`:

```bash
echo "{\"topic\":\"$SUBJECT\",\"domain\":\"$DOMAIN\",\"notebooks\":[],\"total_sources\":0,\"candlekeep\":{\"read_ids\":[],\"write_id\":null},\"deep_run_id\":\"${DEEP_RUN_ID:-}\",\"notebooklm_research\":[],\"gemini_research\":[],\"local_path\":\"$HOME/dev/learn-research/learn-$TOPIC_SLUG/\"}" > "/tmp/learn-workflow-state-$TOPIC_SLUG.json"
```

`$TOPIC_SLUG` is the subject lowercased, spaces to hyphens, special characters removed.

**Verification gate:** state file written with the 5 hook-required keys plus `candlekeep`; synthesis has
the three sections in basics → advanced → research order and is ≥2500 characters.

### Phase 2.5: Save Local Files

**Always runs**, regardless of domain or backend availability. Output goes to
`$HOME/dev/learn-research/learn-<topic-slug>/` — **never `/tmp`**, which is not the
canonical location for this workflow's durable output.

```bash
mkdir -p "$HOME/dev/learn-research/learn-$TOPIC_SLUG"
```

```
$HOME/dev/learn-research/learn-<topic-slug>/
  README.md              — index with TOC, metadata, domain, date
  research-summary.md    — the Phase 2 synthesis (basics → advanced → research)
  learning-page.html     — the Phase 6b learning page
  sources/
    01-primary.md        — official docs, or Sefaria text, per domain
    02-library.md        — Trove sources
    03-community.md      — discussion and practitioner sources
    04-articles.md
```

Each source file entry carries: URL or source identifier, title, backend, `kind`, and
the `why_it_matters` / `key_claims` from its digest. `01-primary.md` holds whichever the
resolved domain ranks first (official docs for `tech`, primary texts for `philosophy`,
Sefaria text for `judaism`).

Report the path to the user: `"Research saved to ~/dev/learn-research/learn-<topic-slug>/"`.

**Verification gate:** directory exists, `README.md` and `research-summary.md` exist,
`sources/` has at least one populated file.

### Phases 3-6: NotebookLM and companion visuals

Load `${CLAUDE_SKILL_DIR}/references/phases-3-6.md` and run Phases 3-5 (NotebookLM, one unit; skipped with one notice when `HAS_NOTEBOOKLM` is false or `--no-notebook` is set; never stop for it), then Phase 6 (6a ASCII diagram always, 6b learning page Artifact for every domain, with its verification gate).

### Phase 7: Trove Field Research Offer

**Condition:** `HAS_TROVE = true` for the offer; the index row below is written on every run.

Follow `${CLAUDE_SKILL_DIR}/references/trove-integration.md` → `## Field Research
Offer (Phase 7)` exactly: run the format-tolerant existence check, create + enrich the
book at creation if none exists, then interactively ask the user:

> **Would you like to file today's findings into your Trove field-research book on
> this topic?**

If yes: compose the dated entry per `## Entry Format` in that reference (one H1 per
page, `#` escaped inside any fence, subject/domain/sources/findings/open-questions),
append with `trove items append <book-id> --file <path> --no-session`, then verify with
`trove items read "<book-id>:<n>" --no-session` — **never** by trusting the append
command's own log output. Update the state file's `candlekeep.write_id`, and write the
book id (nothing else) to `$HOME/dev/learn-research/learn-$TOPIC_SLUG/trove-book-id.txt`.

If the append or readback fails, report it plainly and leave the local entry file in
place — do not silently drop the finding.

If the user declines (or `HAS_TROVE = false`), write nothing to Trove.

**Always, last:** append one index row, tab-separated (folder, date, Trove book id or `local only`):

```bash
echo "learn-$TOPIC_SLUG"$'\t'"$(date +%F)"$'\t'"<book id or local only>" >> "$HOME/dev/learn-research/INDEX.tsv"
```

**Verification gate:** skipped, declined, or a successful append confirmed by read-back;
in every case the index row exists.

### Final Report

Open the final message with three to five plain sentences that teach the basics: what
the subject is, the problem it solves and the one idea to hold onto. Then the artifact
link (or the local `learning-page.html` path), then the local research path. Status
tables (backends, notebooks, NotebookLM artifacts) come last, after the explanation —
never first.

The run's state file stays in place (`rm` is not in `allowed-tools`); the `verify-artifacts.sh` Stop hook reaps state files older than 12 hours.

## Examples and error recovery

- Load `${CLAUDE_SKILL_DIR}/references/examples.md` only when the argument or the expected output is ambiguous.
- Load `${CLAUDE_SKILL_DIR}/references/error-recovery.md` when a backend, tool or step fails; the only stop condition is every search backend missing.
