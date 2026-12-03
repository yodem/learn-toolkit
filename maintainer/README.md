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

The weekly job that runs this checker and opens a draft PR on drift lives only on the
maintainer's machine; it is deliberately not in this repository.
