# Facts: letting /learn ask where to store research

Paths are relative to the repo root. `P` = `plugins/learn-toolkit`, `R` = `P/skills/learn/references`, `T` = `maintainer/tests/test_learn_scripts.py`.
"Probe" = a throwaway plugin run with Claude Code 2.1.358, `-p`, `--plugin-dir`, an empty config folder and a local fake API (request captured, no model call).

## 1. Places that name or rely on `~/dev/learn-research` (25)

### Code (6)
- `P/skills/learn/scripts/state.py:47` `research_root()`; used at `:217` (`set_aside`) and `:219` (`local_path` of a new run)
- `P/hooks/validate-output.sh:12` `RESEARCH_ROOT`; used at `:16` (`"$RESEARCH_ROOT"/learn-*`)
- `maintainer/research_index.py:42` default root (an argument overrides it)

### Instructions the model follows (11)
- `P/skills/learn/SKILL.md:28` defines `$OUT` as `$HOME/dev/learn-research/learn-$TOPIC_SLUG/` (also says "`local_path` in the state")
- `R/later-phases.md:35` folder tree
- `R/phases-3-6.md:92` where to write `learning-page.html`
- `R/gemini-deep-research.md:69` where to save the report
- `R/deep-research.md:63` where the finished report is saved
- `R/trove-integration.md:152` "Always save research to ... Never `/tmp`"; `:157` tree
- `R/error-recovery.md:39` `LEARN_STATE_DIR="$HOME/dev/learn-research/.state"` (would create the dev folder unasked); `:44` where the Trove entry file stays
- `R/notebooklm-loading.md:90` `local_path` in the state schema
- `R/examples.md:21` example run

### Tests (3)
- `T:53` `self.folder`; `T:642` hook test folder
- `maintainer/tests/fixtures/learn/state-2.5.2.json:1` `local_path` (`@HOME@` replaced at `T:66`)

### Prose (5)
- `P/README.md:87`, `:151`, `:264`
- `maintainer/research_index.py:2`, `:9` docstring

### Checked, no mention
Root `README.md`, `CLAUDE.md`, `AGENTS.md`, `P/references/setup-guide.md`, `P/scripts/lint-skill.sh`, `P/hooks/hooks.json`, `limit-search.py`, `verify-artifacts.sh` (reads `local_path` at `:38`, no fixed root), `probe.py`, `check_links.py` (works on the folder it is given), `plugin.json`, `.drive/drift.json`.

## 2. A root that changes between runs (`state.py`)

| Case | What happens | Where |
|---|---|---|
| Resume (state file there, unfinished) | Uses the state's `local_path`; the current root is ignored, silently. `mkdir(parents=True)` recreates a deleted or moved folder empty, while phases stay "done" | `:209-215`, `:228` |
| Output choice on resume | `compare_flags` knows nothing of an output folder, so a new choice is neither refused nor reported | `:165-187` |
| `--new` | State is rebuilt under the current root; `set_aside` looks at `current root/learn-<slug>`, **not** the old state's `local_path`. After a root change the old folder keeps its name and `old_folder` is null | `:216-219` |
| Finished subject, root changed | Same: old folder left as it is, not renamed, not reported | `:216-219` |
| State file gone (Stop hook after 12 h, `/tmp` cleared) | Only the current root is searched; an unfinished run in another root is not found and a fresh run starts | `:216-219`, `P/hooks/verify-artifacts.sh` (last command, `-mmin +720 -delete`) |
| Same root, state gone | Folder is set aside (tested at `T:174`) | `:148-162` |
| `set_aside` | Root-free: renames inside `folder.parent`, rewrites that parent's `INDEX.tsv` | `:157-161` |
| `index_row`, `index` | Follow `folder.parent` from `local_path`, so each root gets its own `INDEX.tsv` | `:312-331` |
| `finished_before` (2.5.2 files) | Follows the state's `local_path`; unaffected | `:90-96` |
| `gate`, `finish`, `status` | Follow `local_path` / state dir; unaffected | `:261-292`, `:334-362` |

- `local_path` is stored absolute, with a trailing `/` (`:219`). `state.py` never calls `expanduser`: a value `~/x` would create a folder literally named `~` under the working directory, and a relative value would depend on the working directory.
- `local_path` can be overwritten by `state.py set` (it is in `REQUIRED`, `:34`, `:233-258`).
- `status()` lists only `LEARN_STATE_DIR` (default `/tmp`, `:42-43`). The Stop hook looks only at `/tmp`, not at `LEARN_STATE_DIR`.
- A remembered choice kept inside the research root cannot work; it has to live elsewhere.

## 3. The hook outside the fixed root

`validate-output.sh` is a PostToolUse hook on `Write` only (`P/hooks/hooks.json`). It reads stdin JSON and takes `tool_input.file_path` (`:10`). `python3` check of `research-summary.md` at `:30-37`; the state-file check matches `/tmp/learn-workflow-state-*.json` only (`:17`, `:41`).

What it can read:
- stdin: common fields `session_id`, `transcript_path`, `cwd`, `permission_mode`, `hook_event_name`, plus `tool_name`, `tool_input`, `tool_use_id`. `file_path` is absolute for `Write`. https://code.claude.com/docs/en/hooks#common-input-fields
- env: `CLAUDE_PLUGIN_ROOT`, `CLAUDE_PLUGIN_DATA`, `CLAUDE_PROJECT_DIR`, `CLAUDE_PLUGIN_OPTION_<KEY>` (see 6)
- **Probe:** `CLAUDE_PLUGIN_OPTION_<KEY>` is set only for configured values, not for manifest `default`s, and `~` is passed unexpanded.

Ways to recognise a research file:
1. Folder shape: parent (or ancestor) is named `learn-*` and holds `sources/` (made by `init`, `state.py:228`) or `digests.json`. Needs no settings. `T:640-651` builds no `sources/`, so it would need one. Also matches set-aside names `learn-x.before-...`.
2. Read `local_path` from the state files in `/tmp`. Misses runs that use `LEARN_STATE_DIR` unless the hook gets the same variable.
3. `CLAUDE_PLUGIN_OPTION_<KEY>` or a file under `${CLAUDE_PLUGIN_DATA}`. Covers only the remembered root, not a one-off choice.

The current glob `*` also matches nested files (`sources/`, `gemini-reports/`).

## 4. allowed-tools, questions, lint

- `P/skills/learn/SKILL.md:5`: `AskUserQuestion` is **not** listed.
- An unlisted tool still works: "Claude can still call tools that aren't listed, under your permission settings." https://code.claude.com/docs/en/skills#pre-approve-tools-for-a-skill
- The skill asks one question: the Trove offer in Phase 7, as plain quoted text, not a named tool (`R/later-phases.md`, "### Phase 7"; `SKILL.md:64-65`), with "In a session where nobody can answer, that is a no". Phase 0.5 asks nothing. Other "ask the user" lines are about logins (`R/error-recovery.md:9`, `:25`, `:34`).
- A question about the folder has to come before `init` (Phase 0.5 step 8, `SKILL.md:156-163`), because `init` creates the folder (`state.py:228`).
- Helpers cannot ask: `AskUserQuestion` "is not currently available in subagents spawned via the Agent tool". https://code.claude.com/docs/en/agent-sdk/user-input
- Lint (`P/scripts/lint-skill.sh`, 13/13 pass now): **no length or line limit** on SKILL.md (now 234 lines, 14429 characters). Relevant checks:
  - `check1_undefined_vars`: every `${NAME}` / `$NAME` must be whitelisted (`HOME, ARGUMENTS, CLAUDE_SKILL_DIR, CLAUDE_PLUGIN_ROOT, TAVILY_API_KEY, EXA_API_KEY, SHELL`) or defined on a line with `=`, "is the", "set", "derive", "resolve" etc. `${user_config.x}` is read as `user_config`; `CLAUDE_PLUGIN_DATA` is not whitelisted.
  - `check2_allowed_tools`: every command in a ```bash block or "Run `...`" must be allowed (`mkdir` already is).
  - Check 8 (`:807-830`): sensitivity is required only for keys used in `.mcp.json`, so a non-sensitive folder option passes.
- Tests limit wording and place: `T:712-716` requires listed strings (including `local_path`, `user's yes`) in the first half of SKILL.md; `T:723-726` caps the `description:` line at 500.

## 5. Test layout (`T`)

- `class Run` (`T:43-91`): a temp dir as `HOME`, `LEARN_STATE_DIR=<tmp>/state`, `self.folder = HOME/dev/learn-research/learn-kafka-event-streaming`; each `state.py` call is a new process with that env (`T:56-60`). The rest of `os.environ` is inherited, so a new variable (for example `CLAUDE_PLUGIN_OPTION_*`) would leak in from the outer session unless cleared. `state.py` runs with the test's working directory.
- `HookTest` (`T:634-663`): runs `validate-output.sh` with `{"tool_input":{"file_path":...}}` on stdin and only `HOME` overridden. The state-file case writes real temp files in `/tmp` with `HOME=/nonexistent`.
- `maintainer/tests/test_research_index.py` passes its own root; unaffected.
- `scripts/verify` runs lint then `unittest discover`; test removal needs the `tests-removed` label (`scripts/test-integrity.json`).

## 6. Official docs

Source unless said: https://code.claude.com/docs/en/plugins/manifest-reference#user-configuration

- Types: "One of `string`, `number`, `boolean`, `directory`, or `file`". `default`: "Value used when the user provides nothing". `required`: "If `true`, the configuration dialog doesn't accept an empty value". Unknown keys fail validation. `options` is for `string` only and needs v2.1.271+.
- Storage: "Non-sensitive values are saved under `pluginConfigs` in the user's `settings.json`."
- When asked: at enable time. "The `claude plugin install` shell command never prompts for `userConfig` values" (use `--config KEY=VALUE`). https://code.claude.com/docs/en/plugins/components . Non-sensitive options also appear in `/config` (v2.1.269+).
- Skill body: "`${user_config.KEY}`: substituted in MCP server config, LSP server config, exec-form hook `args`, and skill and agent content. In skill and agent content, only non-sensitive values are substituted".
- Hooks: "`CLAUDE_PLUGIN_OPTION_<KEY>`: exported to hook processes for every option". Shell-form hook commands reject `${user_config.*}`.
- Scripts run through Bash: "The variables aren't present in the environment of commands Claude runs through the Bash tool" (said of the path variables, "Where each variable resolves"; no option export to Bash is documented). The value must be passed as an argument written into the skill text.
- `${CLAUDE_PLUGIN_DATA}`: "`~/.claude/plugins/data/<id>/`, created on first reference and kept across plugin updates"; deleted on uninstall of the only installation unless `--keep-data`. Substituted in plugin skill content and in `allowed-tools` Bash rules (https://code.claude.com/docs/en/skills). It follows the config folder, so two Claude config folders have two data folders (probe: it was under `CLAUDE_CONFIG_DIR`).
- Blank optional values: the docs do **not** say. **Probe results:**

| Option state | In skill text | In hook env |
|---|---|---|
| unset, no default | literal `${user_config.nodef}` | variable absent |
| unset, with default `~/dev/x` (string or directory) | `~/dev/x`, unexpanded | variable absent |
| configured `/a b/c` or `~/q` | that text | that text |
| configured `""` with a default | empty | not tested |
| sensitive, unset | `[sensitive option 'secret' not available in skill content]` | not tested |

  A `default` therefore hides "never chosen" from the skill: it cannot tell a default from a user's choice.
- `AskUserQuestion` in `claude -p`: "In non-interactive mode with the `-p` flag, Claude Code offers them only when the run has a permission host". https://code.claude.com/docs/en/hooks#askuserquestion . In `dontAsk` mode it is "denied even when an allow rule matches" (https://code.claude.com/docs/en/headless). Probe: not in the tool list under plain `-p`.
- An unanswered question can auto-close if the user set `askUserQuestionTimeout`; "Claude proceeds on its own judgment". https://code.claude.com/docs/en/tools-reference#askuserquestion-tool-behavior

## Not found or not checked
- Docs text on what a blank optional value substitutes to (probe only).
- Whether existing users are prompted for a newly added option after a plugin update.
- Whether a `directory` option is checked for existence, expanded or made absolute by the `/config` dialog or the enable dialog (only `--settings` values were probed).
- Whether listing `AskUserQuestion` in `allowed-tools` changes its behaviour in an interactive session (docs silent; not tested).
- Older Claude Code versions.
