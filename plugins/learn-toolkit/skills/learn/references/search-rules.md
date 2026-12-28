# Tavily CLI and Exa subagent rules

Loaded by SKILL.md Phase 1: paste into the prompt of every Tavily (MCP or CLI) or Exa subagent.

- Tavily CLI subagents first run `mktemp -d` in its own Bash call and keep the printed
  path as `OUT=<printed path>` (shell variables do not survive between tool calls, so paste the literal
  path into every later command). They run `tvly search … --json -o "$OUT/<name>.json"`
  and read that file through a Python filter (the `tavily-dynamic-search` pattern). Use
  `--depth advanced --chunks-per-source 3` for research and `--depth fast` for quick
  checks. Extract keepers with `tvly extract <url> --query "<subject>"
  --chunks-per-source 3 --json`. A `tvly` exit code 3 means auth: return
  `{"error":"tavily-auth"}` and never run `tvly login`. Without CLI auth, use only
  search and extract; do not use crawl, map, or research. Those additional CLI features
  require authentication.
- Exa subagents use the discovered full tool names ending in
  `__web_search_advanced_exa`, `__web_search_exa`, and `__web_fetch_exa`. Use advanced
  search for targeted queries (`includeDomains`, `excludeDomains`, `startPublishedDate`,
  `endPublishedDate`, highlights with a `highlightsQuery`) and regular search for broad
  checks. Say what kind of page you want in the `query` wording (peer-reviewed article,
  personal essay, news report): `category`, `subpages` and `additionalQueries` are removed
  or deprecated options and must not be passed. On advanced search set `type`:
  `"lite"` for triage and broad checks (cheapest, cached content; it accepts only `query`,
  `objective`, `numResults`, `includeDomains`, `excludeDomains`, `startPublishedDate`,
  `endPublishedDate`, `userLocation`, `moderation`, `decisions`, `textMaxCharacters`,
  `snapshotAsOf` and the highlights parameters `enableHighlights`,
  `highlightsMaxCharacters` and `highlightsQuery`, and answers HTTP 400 for anything else),
  `"auto"` whenever the call needs summaries (`enableSummary`) or `maxAgeHours`. Never
  use the legacy `fast` or `instant`. Cap highlights with `highlightsMaxCharacters` (the
  sentence and per-URL highlight fields are deprecated). Regular search requires an
  `objective` next to `query`. Triage on highlights, then fetch the 3-5 keepers (`urls`)
  with `maxCharacters: 4000`; request one content view per call. Put recency in query
  wording; use published-date filters only for
  explicit windows and `maxAgeHours` only when a fresh crawl is needed. Rewrite GitHub
  `/blob/<ref>/` URLs to `raw.githubusercontent.com/<o>/<r>/<ref>/<path>` before fetching.

Limits on what one search may give back (paste these with the bullet for the lane):

- Tavily through MCP: `tavily_search` with `max_results` 5 or less, at most 4 searches, then
  `tavily_extract` on at most 3 pages.
- Regular Exa search (`web_search_exa`): `numResults` 5 or less, at most 2 calls. Advanced
  search also takes `numResults` 5 or less; fetches take `maxCharacters` 4000 or less.
- A plugin hook enforces these sizes during a run, with a budget of 40 MCP search and fetch
  calls and 400,000 returned characters, 30,000 per response (55,000 for a page batch). When it refuses a call or cuts a
  response, name what was left out in the digest, and keep the source URLs. A cut
  response keeps its last 1,000 characters; the note above them says where to read on.
