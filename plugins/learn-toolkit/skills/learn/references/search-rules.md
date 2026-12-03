# Tavily CLI and Exa subagent rules

Loaded by SKILL.md Phase 1: paste these two bullets into the prompt of every Tavily CLI or Exa subagent.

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
  search for targeted queries (category, domains, date filters, highlights with a
  `highlightsQuery`) and regular search for broad checks. On advanced search set `type`:
  `"lite"` for triage and broad checks (cheapest, cached content; it accepts only query,
  numResults, category, domain and published-date filters, userLocation, moderation,
  textMaxCharacters and the highlights fields, and answers HTTP 400 for anything else),
  `"auto"` whenever the call needs `additionalQueries`, `subpages`, summaries or
  `maxAgeHours`. Never use the legacy `fast` or `instant`. Cap highlights with
  `highlightsMaxCharacters` (the sentence and per-URL highlight fields are deprecated).
  Regular search requires an `objective` next to `query`. Triage on highlights, then fetch
  the 3-5 keepers with `maxCharacters: 4000`; request one content view per call. Allowed
  categories: `publication`, `personal site`, `news`, `company`, `people`, and
  financial report. Put recency in query wording; use published-date filters only for
  explicit windows and `maxAgeHours` only when a fresh crawl is needed. Rewrite GitHub
  `/blob/<ref>/` URLs to `raw.githubusercontent.com/<o>/<r>/<ref>/<path>` before fetching.
