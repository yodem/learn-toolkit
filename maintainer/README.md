# Maintainer tooling (not part of the plugin)

The marketplace installs only `plugins/learn-toolkit/`, so nothing in this folder reaches
plugin users.

## Drift checker

`python3 maintainer/check-backends.py` compares the plugin with the live Exa and Tavily
MCP tool lists, Exa's own tool registry (deprecations parsed from
`exa-mcp-server/src/toolRegistry.ts`), published package versions and both
`llms.txt` documentation indexes, against `maintainer/backend-snapshot.json`. It is
stdlib-only and never reads an API key.

- `--offline` runs only the static checks (`lint-skill.sh`, snapshot sanity).
- `--update-snapshot` accepts the current live versions, tools and documentation links.
- `--json` prints `{status, findings, snapshot}`.

Exit codes: `0` clean, `1` breaking drift, `2` informational drift, `3` a probe could not run.

Tests: `python3 -m unittest discover -s maintainer/tests`. CI runs them on every PR and push to `main`.

## Search limit: full against shortened results

Run 2026-12-24, to check the per-response cap of `hooks/limit-search.py` before release.

Method: 5 recorded search results of public technical subjects, each 25,000 to 29,000
characters (3 `web_search_exa`, 1 `web_search_advanced_exa`, 1 `batch_web_search`). For each,
Sonnet 5.6 listed 10 facts from the full result before any answer was written. Haiku 5.5 then
answered the recorded query once from the full result and once from the result as the hook cut
it, with no tools and no settings. Sonnet 5.6 marked which facts each answer states, without
being told which arm it was. Cost is the list price Claude Code reported for the Haiku answer.

| Case | Full: characters, facts, USD | Cut at 20,000: characters, facts, USD |
|---|---|---|
| 1 | 28,638, 10, 0.0034 | 20,829, 10, 0.0032 |
| 2 | 28,323, 6, 0.0053 | 20,450, 5, 0.0038 |
| 3 | 27,345, 10, 0.0057 | 20,286, 9, 0.0052 |
| 4 | 25,240, 6, 0.0061 | 21,111, 7, 0.0058 |
| 5 | 26,357, 9, 0.0036 | 20,246, 9, 0.0028 |
| Total | 41 of 50, 0.0241 | 40 of 50, 0.0207 (14% less) |

The cut lost facts in two cases, so the cap was raised from 20,000 to 30,000 characters.

Limits of this check: one answer per arm, so a difference of one fact may be chance. At 30,000
none of these 5 results is cut, so they say nothing about what the new cap loses, and on
results of this size it saves nothing. The cost of one answer leaves out the later turns that
read the same result again.
The count limits (results, URLs and calls) were not compared: only the character cap was.

## Lane doctor

`python3 maintainer/check-lanes.py --seat personal|work` finds the learn-toolkit version that
Claude seat has installed (`personal` = `~/.claude`, `work` = `~/.claude-work`, or any
`--config-dir DIR`) and tests each of the 8 `/learn` lanes on that copy: Tavily, Exa, exa-agent,
Firecrawl, web-research, Sefaria, Trove and NotebookLM. Each lane prints `pass` (a real probe
proved it), `fail`, `n/a` (not proven, counted apart from fail) or `not installed` (the installed
version has no such lane). It is stdlib-only, sends only keyless requests and never reads or prints
a key or token. MCP lanes and the web-research search probe pass only on a JSON-RPC result in the
body (a JSON-RPC error or an unparseable body fails). `n/a` covers: a host answering 401/403/405
("auth not tested"), a rate-limited answer, `--offline`, and a web-research URL with credentials or a
query string (not probed). web-research needs `web_research_url` in the seat's `settings.json`
plugin options or the `WEB_RESEARCH_URL` environment variable, otherwise it is `n/a`. Calls time
out after 8 seconds.

- `--json` prints `{seat, version, lanes}`.
- `--offline` skips network and CLI calls and reports configuration only (installed lanes are `n/a`, "configured, not tested").

Exit codes: `0` the script ran (lane failures are data), `2` usage error or unreadable config.

Tests: `python3 -m pytest maintainer/tests/test_check_lanes.py`.

The weekly job is not in this repository: the factory's drift pipeline runs this checker, with
the commands in `.drive/drift.json`, and opens a PR on drift.
