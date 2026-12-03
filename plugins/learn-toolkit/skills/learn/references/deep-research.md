# Deep research (--deep) and Gemini lane

Loaded by SKILL.md Phase 1b only when `--deep` or `--gemini` is set.

### Deep research (only with --deep)

This is Phase 1b; it runs after the regular search fan-out.

Skip silently unless `$DEEP_EFFORT` is set. If `HAS_EXA_AGENT` is false and
`HAS_TAVILY_RESEARCH_CLI` and `HAS_TAVILY_CLI_AUTH` are both true, use the CLI fallback.
`--output-schema` takes a file path, not inline JSON: run `mktemp -d`, Write the
outputSchema below to `<that dir>/schema.json`, then run
`tvly research "<question>" --model pro --citation-format numbered --no-wait
--output-schema <that dir>/schema.json --json`. Then make one blocking call,
`tvly research poll <request_id> --poll-interval 30 --timeout 300 --json` (Bash timeout
330000 ms); it polls on its own until `completed` or `failed`. If its JSON status is
timeout, report the request ID and continue without deep results.
If `HAS_EXA_AGENT` is false and the authenticated Tavily CLI fallback is unavailable,
print one notice: `--deep` needs an Exa key — run
`/plugin configure learn-toolkit@learn-toolkit-marketplace`, then continue.

Otherwise dispatch one deep subagent using the discovered `agent_run` tool. Its concrete
question is: “What are the core concepts, current best practices and open debates in
<subject>, as explained by <domain primary sources>?” Set `effort` to `$DEEP_EFFORT` and
`systemPrompt` to the domain's `## Source Ranking` line followed by “prefer primary and
official sources; every claim must be supported by a cited page; answer in <$LANGUAGE>”.
Set `outputSchema` to:

```json
{"type":"object","required":["basics","findings","open_questions"],"properties":{"basics":{"type":"string","description":"what it is and the problem it solves, for a newcomer"},"findings":{"type":"array","items":{"type":"object","required":["claim","why_it_matters"],"properties":{"claim":{"type":"string"},"why_it_matters":{"type":"string"}}}},"open_questions":{"type":"array","items":{"type":"string"}}}}
```

If `agent_run` returns `status: "running"` with an `id`, call it again with
the run ID as the `runId` argument (at most 6 re-calls). Read `output` only when status
is `completed`.
On `failed`, `cancelled`, or the poll cap, report the degraded run in the matrix and
continue without deep results. Map each finding to a `deep_research` digest. For Exa,
take its URLs from `output.grounding[].citations[]` for that field; for Tavily, take them
from the response's `sources[]`. Drop a finding only when the run returned no citations or
sources at all. Keep the run ID as `DEEP_RUN_ID=<run id>`; Phase 2 writes it to the state file as
`deep_run_id`, and a follow-up deep run may pass it as `previousRunId`.

#### NotebookLM Deep Research

Runs after the Exa/Tavily deep run, in the same Phase 1b, only when `$DEEP_EFFORT` is set,
`HAS_NOTEBOOKLM_RESEARCH` is true and `--no-notebook` was not passed. It creates the topic
notebook `[Topic] - Core Learning` early and records it in the state file's `notebooks[]`.
It then runs three scoped NotebookLM Deep Research jobs one after another (core concepts,
best practices, debates and failure modes), imports each report plus its top 12 sources
under the 98-source budget, and reads each report back as `deep_research` digests for
Phase 2. A failed, timed-out or quota-limited job is recorded in the state key
`notebooklm_research` and skipped; the run never stops. Follow
`${CLAUDE_SKILL_DIR}/references/notebooklm-deep-research.md`.

#### Gemini app Deep Research (only with --gemini)

Runs after the NotebookLM lane, in the same Phase 1b, only when `$GEMINI_RUNS` is set and
`HAS_CHROME` is true. Google Support has told users that automating the Gemini app is not
permitted, and the lane drives the user's signed-in Google account, so it is opt-in only.
Through Claude in Chrome it opens a new tab, starts Gemini Deep Research and runs up to
`$GEMINI_RUNS` reports strictly one at a time (concurrent runs fail). Each report can take
up to 60 minutes; past that it is recorded as `running` with its chat URL and skipped. Each
finished report is saved under `~/dev/learn-research/learn-<topic-slug>/gemini-reports/`,
added to the notebook as a text source, and distilled into `deep_research` digests for
Phase 2. With `--no-notebook` or no NotebookLM, reports stay local and still feed the
digests. State goes in `gemini_research`. A failed step is recorded and the run continues.
Follow `${CLAUDE_SKILL_DIR}/references/gemini-deep-research.md`.
