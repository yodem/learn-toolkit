# Working in this repo (all coding agents)

This repo is a Claude Code plugin marketplace with one plugin, `plugins/learn-toolkit/`.
Install guidance for end users lives in `CLAUDE.md` and `plugins/learn-toolkit/references/setup-guide.md`.

## Checks (run before you call a change done)

- `scripts/verify` runs lint, tests and (no) build; `scripts/verify --fast` skips the build. One final line: `verify: PASS` or `verify: FAIL <stage>`. CI (`.github/workflows/verify.yml`) and the pre-commit hook (`scripts/install-hooks.sh` sets `core.hooksPath`) run it.

- `bash plugins/learn-toolkit/scripts/lint-skill.sh` — 13 static checks on the skill, its references and `.mcp.json`. Required after any change under `plugins/learn-toolkit/`.
- `python3 -m unittest discover -s maintainer/tests` — maintainer tests. CI (`.github/workflows/ci.yml`) runs them on every PR and push to `main`.
- `claude plugin validate plugins/learn-toolkit` — manifest, hooks and MCP config.
- `python3 maintainer/check-backends.py --offline` — static drift checks; drop `--offline` to compare against live Exa/Tavily. The weekly check comes from the factory's drift pipeline, which reads its commands from `.drive/drift.json`. Finding ids name the subject, not the value; keep them stable.
- Clean install into a throwaway config (call the binary, `whence -p claude`, if `claude` is a shell function). With no keys, Exa and Firecrawl connect, Tavily is rejected, Exa Agent needs auth and web-research is unset:

  ```bash
  T=$(mktemp -d); CLAUDE_CONFIG_DIR=$T claude plugin marketplace add "$PWD" && \
  CLAUDE_CONFIG_DIR=$T claude plugin install learn-toolkit@learn-toolkit-marketplace && \
  CLAUDE_CONFIG_DIR=$T claude mcp list 2>&1 | grep -E 'tavily|exa|firecrawl|web-research'
  ```

## Rules

- A release bumps the version in both `plugins/learn-toolkit/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`, plus the version mentioned in the READMEs and setup guide.
- Never put API keys or tokens in files, examples or chat; keys come from plugin `userConfig` (keychain).
- Name MCP tools without a hardcoded `mcp__…` prefix in the skill; discover them with `ToolSearch` (the lint enforces it).
- `maintainer/`, `infra/` and `docs/` are not shipped to plugin users; only `plugins/learn-toolkit/` is.
- Backend drift PRs come from the factory's drift pipeline through `.drive/drift.json`; their branches start with `drift/`. List updates (`maintainer/backend-snapshot.json`) come from a script; other fixes always wait for the maintainer.
