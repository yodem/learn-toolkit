## Optional — skip conditions

NotebookLM is **optional**. Phases 3, 4 and 5 form one unit and skip **together** when
either is true:

- NotebookLM tools were not found in Phase 0
- `--no-notebook` was passed

When skipped, emit exactly one notice — `NotebookLM not available — skipping the notebook
package. Research, local files and the Trove (formerly CandleKeep) offer are unaffected.` — omit the notebook
and artifact tables from the final report, and continue to Phase 6.

**Never stop the workflow because NotebookLM is missing.**

# NotebookLM Loading Reference

## Notebook Creation Strategy

Create notebooks with clear naming that reflects content scope:

| Priority | Notebook Name | Contents |
|----------|---------------|----------|
| 1 | `[Topic] - Core Learning` | Official docs, tutorials, main articles, research summary |
| 2 (overflow) | `[Topic] - Deep Dive` | Code examples, comparisons, advanced content |
| 3 (overflow) | `[Topic] - Community` | Blog posts, discussions, alternatives |

## Source Addition

### URLs (bulk, non-blocking)

```
mcp__notebooklm-mcp__source_add(
  notebook_id=<id>,
  source_type="url",
  url=<url>,
  wait=false
)
```

Add URLs in rapid succession without waiting. NotebookLM processes them asynchronously.

### Research Summary (text, blocking)

```
mcp__notebooklm-mcp__source_add(
  notebook_id=<id>,
  source_type="text",
  title="Research Summary - [Topic]",
  text=<compiled summary>,
  wait=true
)
```

Wait for the summary to process before generating artifacts.

## Overflow Logic

```
current_count = read /tmp/learn-workflow-state-<topic-slug>.json -> notebooks[-1].source_count

if current_count >= 98:
  1. Create new notebook with next-tier name
  2. Update state file with new notebook ID
  3. Continue adding to new notebook

After all sources added:
  1. Wait 10 seconds for async processing
  2. Check studio_status to confirm sources are ready
```

## State File Schema

```json
{
  "topic": "string",
  "domain": "tech|philosophy|judaism",
  "notebooks": [
    {
      "id": "uuid",
      "name": "string",
      "url": "string",
      "source_count": 0
    }
  ],
  "total_sources": 0,
  "trove": {
    "read_ids": [],
    "write_id": null
  },
  "local_path": "$HOME/dev/learn-research/learn-<topic-slug>/"
}
```

State file lives at `/tmp/learn-workflow-state-<topic-slug>.json` — topic-scoped, so
concurrent `/learn` runs on different subjects don't clobber each other's state. `scripts/state.py`
writes it: change it only with `state.py set <topic-slug> <patch.json>`. A list in the
patch replaces the whole list. Files from 2.5.2 and older call the key `trove` `candlekeep`; the script
reads both, keeps the original beside it as `.orig`, and `state.py rollback <topic-slug>` gives the old
shape back.

Update the state after every notebook creation and source addition.

## Notebook created in Phase 1b

With `--deep`, the NotebookLM Deep Research lane (see
`${CLAUDE_SKILL_DIR}/references/notebooklm-deep-research.md`) may already have created
the topic notebook and imported sources into it. Reuse `notebooks[-1]` from the state file
instead of creating a second one, and keep counting from `total_sources`. The Gemini Deep Research lane (`--gemini`, see `${CLAUDE_SKILL_DIR}/references/gemini-deep-research.md`) can also create `[Topic] - Core Learning` in Phase 1b when this lane did not; its runs go in the state key `gemini_research`. The state key
`notebooklm_research` records each research job (`query`, `task_id`, `status`, `imported`,
`report_source_id`). Budget every import against the 98-source threshold: before importing,
compute `98 - total_sources` and trim the import or overflow to a new notebook.
