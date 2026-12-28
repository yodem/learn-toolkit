# Error recovery

Loaded by SKILL.md when a backend, tool or step fails.


| Error | Cause | Action |
|-------|-------|--------|
| Tavily, Exa, Firecrawl and web-research all unavailable | No Tavily MCP or CLI, no Exa, no Firecrawl, no web-research server | **STOP workflow.** Show setup instructions for each missing backend. Do not fall back to bare `WebSearch`. This is the only stop condition in the workflow |
| Tavily CLI not authenticated (`tvly auth --json` shows `"authenticated": false`) | Not logged in | Set `HAS_TAVILY_CLI_AUTH=false`; keep `HAS_TAVILY_SKILLS=true` for search and extract, and ask the user to run `tvly login` for full CLI access |
| Tavily MCP returns `Invalid Tavily API key` | Tavily key is blank or invalid | Set `HAS_TAVILY_MCP=false`; use `tvly` CLI (keyless search and extract work without login; `tvly login` or `tvly init --agent claude-code` enables full access), or enter the key with `/plugin configure learn-toolkit@learn-toolkit-marketplace` |
| web-research `failed` with `AUTH_HEADER_REJECTED` (401) | `token rejected`: token is wrong or blank | `HAS_WEB_RESEARCH=false`; continue on Tavily/Exa; tell the user to re-enter it with `/plugin configure learn-toolkit@learn-toolkit-marketplace` |
| web-research `failed` with `INVALID_CONFIG` | `web_research_url` is blank (not configured; normal if you don't self-host) | `HAS_WEB_RESEARCH=false`; continue on the other backends; print `✗ not configured` with the enable steps, not as an outage |
| web-research `unreachable` | Tailnet down or server stopped | `HAS_WEB_RESEARCH=false`; continue on the other backends |
| web-research returns zero results | Search engines blocked or empty | Treat as a failed lane; lean on Tavily and Exa |
| Firecrawl keyless call refused (`KEYLESS_*`, 403 or 429, "daily limit") | Free-tier rate limit, or a VPN/proxy network it does not accept | Switch the lane to the signed-in CLI when `HAS_FIRECRAWL_CLI`; drop the lane only when the CLI is unavailable, fails or is out of credits. Continue on the other backends and mention it once in the final report |
| Firecrawl MCP not found | Not connected | `/mcp` reconnect `plugin:learn-toolkit:firecrawl`; no key needed. Continue on the other backends |
| Exa MCP not found | Not connected | `/mcp` reconnect; key optional. Proceed on Tavily alone if available |
| Tavily MCP fails at connect with HTTP 401 `AUTH_HEADER_REJECTED` ("Server rejected the configured Authorization header") | `token rejected`, or `not configured` when blank: `tavily_api_key` stale or blank (Tavily then asks for OAuth, which the plugin cannot complete) | `HAS_TAVILY_MCP=false`; continue on the `tvly` CLI; tell the user to re-enter the key with `/plugin configure learn-toolkit@learn-toolkit-marketplace` |
| Exa rate-limit or HTTP 429 error | Keyless Exa throttled by the parallel fan-out | After the fan-out, re-dispatch the starved subagent once, serially, under the keyless Exa budget; tell the user to add an Exa key with `/plugin configure learn-toolkit@learn-toolkit-marketplace` |
| `agent_run` connection returns 401 | `not configured`: Exa key is blank | `--deep` uses Tavily research or is skipped |
| `agent_run` still running after 6 re-calls | Long-running job | Report the run ID and continue without deep results |
| tvly exits 3 | Authentication required, keyless rate-limit cap, or plan limit | Set HAS_TAVILY_CLI_AUTH=false, continue with search and extract only, and tell the user to run tvly login themselves |
| Sefaria MCP not found (domain=judaism) | Not configured | Note in the domain announcement; the web lanes carry more weight; continue |
| NotebookLM not found, or `--no-notebook` passed | Not configured / user opted out | Skip phases 3-5, continue. Emit the single skip notice, omit notebook/artifact tables, proceed to Phase 6 |
| NotebookLM auth expired | Token expired | `nlm` is not in `allowed-tools` and login is a credential action — ask the user to run `nlm login` themselves (in Claude Code they can type `! nlm login` so the output lands in-session); once they confirm it succeeded, retry once |
| NotebookLM research tools not found | Older `notebooklm-mcp` without `research_*` | `HAS_NOTEBOOKLM_RESEARCH=false`; skip the NotebookLM Deep Research lane, continue |
| NotebookLM research job failed or timed out | Job `failed`, or no `completed` after ~15 min | Record the status in `notebooklm_research`, skip that job, continue |
| NotebookLM research quota or rate limit hit | Daily Deep Research limit | Record it in `notebooklm_research`, skip the remaining jobs, continue |
| NotebookLM research import would pass 98 sources | `98 - total_sources` is smaller than the planned import | Trim the source indices to fit; at budget 0 create the overflow notebook first, then import |
| `--gemini` passed but Claude in Chrome is not connected | No `__tabs_context_mcp` tool | `HAS_CHROME=false`; skip the Gemini lane, tell the user to connect Claude in Chrome, continue |
| Gemini shows an error or hangs | "Something went wrong", stuck on "Generating research plan" | Record it in `gemini_research`, retry that run once serially, then skip that run and continue with the next |
| Gemini "Deep research" menu item not found | UI changed | Stop the whole lane after 2-3 attempts, note the UI may have changed (fix in `gemini-deep-research.md`), continue |
| Gemini report still creating after 60 minutes | Long-running report | Record the chat URL with status `running`, continue |
| Signed out of Google in the Gemini tab | No session | Ask the user to sign in themselves; never type credentials; skip the lane if they do not |
| Source add fails for one URL | Blocked or invalid URL | Log it, skip it, continue with remaining sources |
| Notebook source count reaches 98 | Cap approaching | Create overflow notebook per `notebooklm-loading.md`, continue |
| Studio artifact generation fails | NotebookLM internal error | Retry once; if it still fails, report "Failed" in the summary table |
| `Artifact` tool unavailable, or the publish is refused | Not Claude Code, or the file is outside the allowed directories | Copy `learning-page.html` to the scratchpad and retry once; otherwise keep the local file, report its path and the reason, continue |
| State file write fails | `/tmp` is full or not writable | Make a folder that is writable, `mkdir -p "$HOME/dev/learn-research/.state"`, put `LEARN_STATE_DIR="$HOME/dev/learn-research/.state"` in front of every `state.py` command of this run, and run the failed command again. The checks stay the same; the Stop hook does not clear that folder |
| `trove` not found | CLI not installed | `HAS_TROVE=false`; skip library subagent and Phase 7 silently |
| `trove items list` fails | Auth issue | Warn once, set `HAS_TROVE=false`, continue |
| `trove items read` fails for one item | Bad item id | Skip that item, continue with the rest |
| `trove items append` succeeds but the log looks like it failed (`BadRecordMac`) | TLS response-stream error, write may still have landed | Never trust the log — verify with `trove items read "<book-id>:<n>"`. Report actual state from the readback |
| `trove items create`/`append` genuinely fails | Permission or network issue | Warn, leave the local entry file in `~/dev/learn-research/learn-<topic-slug>/`, do not drop the finding |
