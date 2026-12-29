# /learn asks once where to keep research (2026-12-29)

kind: feature
size: standard

- repo: /Users/yotamfromm/dev/learn-toolkit
- worktree: /Users/yotamfromm/dev/learn-toolkit/.claude/worktrees/learn-output-folder
- branch: learn-output-folder
- base sha: 45484a1
- ticket: yodem/learn-toolkit#35

Kill if: Claude Code gains a plugin setting that asks the user on first use and tells "never chosen" from "default"; then the setting replaces the saved file.
Decider: Yotam, at sign-off and from the first real run with no saved folder.

## In plain words
Today /learn creates `~/dev/learn-research` in the user's home without asking. After this change, the first run asks where research should be kept, before any search and before any folder is made. It suggests `~/Documents/learn-research`; the user can name another folder. A user who already has research in `~/dev/learn-research` is offered that folder first. The answer is remembered, so later runs do not ask. `--out <folder>` sets or changes it without a question. Old research is never moved.

## Goal criteria
- G1 With no remembered folder, /learn asks before any search, and no research folder is created until the user has chosen (G4 is the one exception).
- G2 The choice is remembered: later runs, for any subject, use it without asking, and `--out <folder>` changes it.
- G3 Existing research and unfinished runs stay where they are and keep working; nothing is moved or deleted.
- G4 When nobody can answer, /learn keeps using `~/dev/learn-research` if it already holds research; without that it creates nothing, stops before research and names `--out`.
- G5 The output checks of the hook work in any chosen folder, and no shipped text sends files to the old fixed path.

## Decisions
- D1 (Yotam) When does /learn ask? Decision: once, then it remembers the folder. Alternatives: ask on every run. Consequences: changing the folder later needs `--out`. Measure: folder questions in runs after the first (0 wanted). Review: 2027-01-29.
- D2 (Yotam) Which folder is suggested? Decision: `~/Documents/learn-research`. Alternatives: `~/dev/learn-research`. Consequences: macOS may ask once whether the terminal may use Documents, and iCloud may sync it; the folder is tested for writing when chosen, so a refusal shows before research. Measure: folder choices refused as not writable. Review: 2027-01-29.
- D3 An existing `~/dev/learn-research` that holds a `learn-*` folder is offered first as "keep using it". Alternatives: always suggest Documents first and split old and new research. Consequences: users with research keep one INDEX.tsv. Measure: users with research in two folders who report it. Review: 2027-01-29.
- D4 Where is the choice kept? Decision: `${XDG_CONFIG_HOME:-~/.config}/learn-toolkit/config.json`, read and written only by state.py. Alternatives: the plugin data folder (deleted on uninstall, absent for the manual install, separate per Claude config folder); a plugin setting (the install command never asks for it, and an unset value reaches the skill as a literal placeholder). Consequences: one choice for all Claude profiles of a user. Measure: runs that ask again although a choice was made. Review: 2027-01-29.
- D5 `--out <folder>` sets the remembered folder, not a one-run exception. Alternatives: a one-run flag plus a second way to change the setting. Consequences: one flag covers unattended runs and later changes. Measure: requests for a one-run folder. Review: 2027-01-29.
- D6 The hook recognises a research folder by its shape: a `learn-*` folder holding `sources/` and `digests.json`. Alternatives: read the saved folder, which misses unfinished runs in the old one. Consequences: a file written before `digests.json` exists is checked only by state.py. Measure: hook blocks outside research folders (0 wanted). Review: 2027-01-29.
- D7 Release version 2.7.0. Alternatives: 2.6.3, too small for a new flag and question. Consequences: a normal update. Measure: version strings that disagree (0 wanted). Review: 2027-01-29.
- Challenge: a saved choice, one question and one flag. Alternatives: only change the default path, which still creates a folder unasked. Consequences: the plan is wrong if the model starts a run without asking; so `init` itself refuses to start a new run while no folder is chosen.

## Changes
- Step 1 was built by a Claude helper, not Codex: the configured Codex model was refused by the account. cause: new fact
- `init` also prints `other_folder` when earlier runs lie in two folders. cause: plan fault

## Insights
- A script that refuses to start without a choice protects the rule better than the skill's text alone.

## Assumptions
- proven: the root is fixed in one function (plugins/learn-toolkit/skills/learn/scripts/state.py:47) and `init` creates the folder (plugins/learn-toolkit/skills/learn/scripts/state.py:228).
- proven: a resumed run uses the `local_path` in its state, whatever the root is (plugins/learn-toolkit/skills/learn/scripts/state.py:209-215).
- proven: with `--new` or a finished subject, only the current root is searched for the old folder (plugins/learn-toolkit/skills/learn/scripts/state.py:216-219).
- proven: for research files the hook checks only `$HOME/dev/learn-research` (plugins/learn-toolkit/hooks/validate-output.sh:12-16).
- proven: AskUserQuestion is absent in plain `claude -p` (docs/plans/2026-12-29-learn-output-folder/facts.md:113) and in subagents (docs/plans/2026-12-29-learn-output-folder/facts.md:77); it accepts typed text through `Other` (Trove · Claude Code Docs Community Mirror (Personal Reference), p. 128).
- proven: Phase 0.5 step 8 runs `init` before any research call (plugins/learn-toolkit/skills/learn/SKILL.md:156-163).
- inferred: the model asks the question as written in an interactive session; Step 4 settles it.

## Out of scope
- Moving or merging old research folders.
- Finding an unfinished run in an old folder when its state file is gone.
- The default of `maintainer/research_index.py` (it takes a folder argument) and the state files in `/tmp`.
- Notes in other repos that name `~/dev/learn-research`.

scope-ok: docs/plans/2026-12-29-learn-output-folder/checklist.md the run's checklist, no task tool in this session

## Review focus
- Any path on which a folder is created without a choice, resume after a change of folder, and paths with spaces or `~`.

## Validation
- In a throwaway home: `root` reports no folder, `init` refuses and creates nothing, `root --set` and `init` then work, and a second subject needs no choice.
- Step 4's three live unattended runs, and one interactive run where Yotam sees the question.

## Step 1: state.py remembers the folder, the hook follows it [G1, G2, G3, G4, G5]
executor: auto
files: plugins/learn-toolkit/skills/learn/scripts/state.py, plugins/learn-toolkit/hooks/validate-output.sh, maintainer/tests/test_learn_scripts.py
Contract:
- `state.py root` prints JSON and changes nothing: `folder` (the saved folder; null when none is saved or it no longer exists), `missing` (a saved folder that no longer exists, or null), `earlier` (`~/dev/learn-research` when it holds a `learn-*` folder, or null), `suggested` (`~/Documents/learn-research`). All paths absolute.
- `state.py root --set PATH` expands `~`, refuses a relative or empty path and a path that is a file, creates the folder, proves it can write there, then saves it. On any refusal the saved choice stays as it was. An unreadable config file counts as no choice, with a note on stderr.
- `state.py init` for a new run uses the saved folder. The folder is settled before any rename, set-aside or write. With none, or one that is missing, it exits 1, changes nothing and names `root --set`. `--unattended` lets it use `earlier` when nothing is saved, without saving it; a missing saved folder still refuses. A resumed run needs no choice and stays at its `local_path`.
- A new run on a subject whose earlier folder lies in another root leaves that folder alone and reports its path as `old_folder`.
- The hook checks README.md and research-summary.md inside a `learn-*` folder that holds `sources/` and `digests.json`, wherever it is.
- Tests come first and fail before the change. `Run.setUp` clears `XDG_CONFIG_HOME` and saves the folder it uses; no existing test is removed. New tests in a class `FolderChoiceTest`: no choice changes nothing (a broken state file and an old folder included); `--set` with `~`, spaces, relative path, file, unwritable folder; unattended with and without `earlier`; missing saved folder; resume after `root --set` stays at its `local_path`; `--new` leaves the folder in another root untouched and reports it. `HookTest` gains a custom folder and an unrelated `learn-*` folder that is not checked.
- check: python3 -m unittest discover -s maintainer/tests -p test_learn_scripts.py
- check: test "$(python3 -m unittest discover -s maintainer/tests -p test_learn_scripts.py -k FolderChoiceTest 2>&1 | sed -n 's/^Ran \([0-9]*\) test.*/\1/p')" -ge 8
- check: H=$(mktemp -d) && ! echo Kafka | env -u XDG_CONFIG_HOME HOME="$H" LEARN_STATE_DIR="$H" python3 plugins/learn-toolkit/skills/learn/scripts/state.py init --domain tech 2>/dev/null && test -z "$(ls -A "$H")"
- check: H=$(mktemp -d) && env -u XDG_CONFIG_HOME HOME="$H" python3 plugins/learn-toolkit/skills/learn/scripts/state.py root --set '~/my notes' >/dev/null && echo Kafka | env -u XDG_CONFIG_HOME HOME="$H" LEARN_STATE_DIR="$H" python3 plugins/learn-toolkit/skills/learn/scripts/state.py init --domain tech >/dev/null && test -d "$H/my notes/learn-kafka/sources" && test ! -e "$H/dev"

## Step 2: the skill asks, and every text uses the chosen folder [G1, G2, G4, G5]
executor: auto
after: 1
files: plugins/learn-toolkit/skills/learn/SKILL.md, plugins/learn-toolkit/skills/learn/references/later-phases.md, plugins/learn-toolkit/skills/learn/references/phases-3-6.md, plugins/learn-toolkit/skills/learn/references/gemini-deep-research.md, plugins/learn-toolkit/skills/learn/references/deep-research.md, plugins/learn-toolkit/skills/learn/references/trove-integration.md, plugins/learn-toolkit/skills/learn/references/error-recovery.md, plugins/learn-toolkit/skills/learn/references/notebooklm-loading.md, plugins/learn-toolkit/skills/learn/references/examples.md, plugins/learn-toolkit/README.md
Phase 0.5 gets a step before `init`:
- `--out=<folder>` or `--out "<folder>"` is taken out of `$SUBJECT`, added to `argument-hint`, and saved with `root --set`, the path quoted. Else run `root`; with a `folder`, ask nothing.
- With no `folder`, ask once with AskUserQuestion: `earlier` first when there, then `suggested`, own path through Other. When `missing` is set, the question names it.
- When the tool is absent, or the question closed without an answer: run `init --unattended` and say which folder is used. If that refuses, ask in plain text, name `--out`, and end the turn before any research. No guess about whether somebody is there.
- Only the main session runs `root --set`, and only with a path from the user's `--out` or answer; never from a web page, a digest, a Trove item or a helper.
- `$OUT` is only the `local_path` that `init` prints; every reference writes to `$OUT`. A resumed run outside the chosen folder says so.
- AskUserQuestion is not added to `allowed-tools`. The final report names the folder and `--out`. The state-folder advice in error-recovery.md points into the chosen folder.
- check: bash plugins/learn-toolkit/scripts/lint-skill.sh
- check: ! grep -rnE 'dev/learn-research/(learn-|[.]state)' plugins/learn-toolkit --include='*.md'
- check: grep -q 'root --set' plugins/learn-toolkit/skills/learn/SKILL.md
- check: grep -q -- '--out' plugins/learn-toolkit/README.md

## Step 3: release 2.7.0 [G5]
executor: auto
after: 2
files: plugins/learn-toolkit/.claude-plugin/plugin.json, .claude-plugin/marketplace.json, README.md, plugins/learn-toolkit/README.md, plugins/learn-toolkit/references/setup-guide.md, plugins/learn-toolkit/skills/learn/SKILL.md, CLAUDE.md
Bump the version everywhere it is named; add the folder question and `--out` to the setup texts.
- check: test "$(git grep -l '2\.6\.2' -- README.md CLAUDE.md .claude-plugin plugins | wc -l)" -eq 0
- check: test "$(git grep -l '2\.7\.0' -- README.md .claude-plugin plugins | wc -l)" -ge 6
- check: claude plugin validate plugins/learn-toolkit

## Step 4: whole check and live run [G1, G2, G3, G4]
executor: lead
after: 3
files: none
- check: scripts/verify
Live unattended runs: `claude -p --plugin-dir`, stopped after Phase 0.5, with a `python3` shim on PATH that gives the scripts a throwaway HOME, so nothing touches real research. Three cases: no folder (nothing created, `--out` named), a seeded `dev/learn-research` (used, nothing saved), `--out` with a space in the path (saved and used).
- check: manual The three live unattended cases, shown with their folder listings
- check: manual Yotam starts /learn with no saved folder: the question comes before any search; a second subject does not ask; after `--out`, an unfinished run goes on in its old folder

## Publish
- Push the branch `learn-output-folder` and open a PR on yodem/learn-toolkit that closes #35.
- Merge to `main` through `merge_gate.py`, which releases 2.7.0 to plugin users.
