# Worked examples

Loaded by SKILL.md when the argument or the expected output is ambiguous.


### Example 1 — tech, full package

`/learn-toolkit:learn Next.js App Router`

1. Phase 0: Tavily MCP ✓, Exa ✓, Exa Agent ✓, Trove ✓, NotebookLM ✓, Artifact ✓.
2. Phase 0.5: no `--domain` given → inferred `tech` (documentation/framework subject).
   Announces `Domain: tech (inferred) — official docs, source repos, practitioner
   discussion. Override with --domain.` Language resolves to `en`.
3. Phase 0.5 also announces `Web lanes: 2 (default) — tavily, exa, plus web-research.`
   No research folder is saved yet, so it asks once where to keep research; the user takes
   `~/Documents/learn-research`, which is saved for later runs.
   Phase 1 dispatches `tavily`, `exa`, `library` and `web` from `domains/tech.md` in one
   message.
4. Phase 2: merges digests, ranks official docs > repos > library > discussion, writes
   the synthesis (Basics: what a router is and why the App Router replaced pages;
   Advanced: server components, caching, pitfalls; Related research), saves state file
   with `"domain":"tech"`.
5. Phase 2.5: saves to `~/Documents/learn-research/learn-nextjs-app-router/`.
6. Phase 3-5: creates notebook, generates 5 artifacts in `en`.
7. Phase 6a: ASCII diagram of how a URL maps to folders in the App Router. Phase 6b:
   learning page published as an Artifact — basics of file-based routing first, then
   layouts/caching/streaming, then the ranked sources.
8. Phase 7: offers to file findings into a `Field Research — Next.js App Router` book.

### Example 2 — judaism, primary-text-first

`/learn-toolkit:learn hilchot shabbat candle lighting --domain judaism`

1. Phase 0: Tavily ✓, Sefaria ✓, Trove ✓, NotebookLM ✗ (not configured).
2. Phase 0.5: `--domain judaism` given, so inference is skipped. Language resolves to
   `he` (domain default, no `--language` override). Announces
   `Domain: judaism (--domain) — Sefaria primary text, classical commentators,
   library. Override with --domain.`
3. Phase 0.5 sizes it simple (one well-defined halakhic topic): `Web lanes: 1 (simple)
   — exa, plus web-research.` Phase 1 dispatches `primary` (Sefaria), `library` (Trove),
   `web` and the one `exa` lane — Sefaria resolves the citation first before the
   secondary lanes run their contextualizing search.
4. Phase 2: ranks primary text > commentators > library > academic scholarship >
   shiurim; synthesis in Hebrew framing.
5. Phase 2.5: local files saved; `01-primary.md` holds the Sefaria text and commentary
   chain.
6. Phase 3-5: **skipped** — single notice printed: "NotebookLM not available — skipping
   the notebook package. Research, local files and the Trove offer are
   unaffected." No notebook/artifact tables in the final report.
7. Phase 6a: ASCII diagram of the sugya structure. Phase 6b: Hebrew RTL learning page —
   the text and its plain meaning first, then the commentators and halakhic positions,
   then scholarship.
8. Phase 7: offers to file findings into a Trove field-research book.

### Example 3 — philosophy, degraded search

`/learn-toolkit:learn the Ship of Theseus and personal identity`

1. Phase 0: Tavily ✗ (not configured), Exa ✓, Trove ✓, NotebookLM ✓. Since at
   least one search backend (Exa) is available, the workflow proceeds — only zero
   backends stops it.
2. Phase 0.5: inferred `philosophy` (argument/thinker subject, no primary Jewish text).
   Language resolves to `he`.
3. Phase 0.5: two lanes by default; Tavily is missing, so `$LANES` is `exa, firecrawl`.
   The Tavily overview intent (SEP, IEP) moves to the `exa` lane. Phase 1 dispatches
   `exa`, `firecrawl`, `library` (Trove) and `web`.
4. Phase 2 onward proceeds normally; Phase 6b's learning page opens with the puzzle and
   its terms (identity, persistence), then the positions and objections, then the
   literature.

### Example 4 — tech, deep research with a blank Exa key

`/learn-toolkit:learn WebAssembly component model --deep`

1. Phase 0: Exa search ✓, Exa Agent ✗, Tavily CLI ✓, Tavily CLI auth ✓.
2. Phase 1 runs normal search. Phase 1b uses Tavily research with numbered citations,
   polls the request to completion, and keeps cited findings in the digest.

### Example 5 — tech, deep research plus two Gemini reports

`/learn-toolkit:learn agent harness engineering --deep --gemini=2`

1. Phase 0: Chrome ✓ (Claude in Chrome connected), so `HAS_CHROME` is true. Phase 0.5
   sets `$DEEP_EFFORT=medium` and `$GEMINI_RUNS=2`; the subject is "agent harness
   engineering".
2. Phase 1b runs the Exa/Tavily deep run and the NotebookLM lane, then the Gemini lane:
   run 1 (architecture and core concepts) finishes and is saved as `01-<slug>.md`; run 2
   (verification, quality and evaluation) starts only after that.
3. Each report is added to the notebook as a text source and distilled into digests;
   `gemini_research` records both runs. If run 2 still shows "Creating your report" after
   60 minutes, it is recorded as `running` with its chat URL and the run moves on.
