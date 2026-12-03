# Phase 0 CLI probes and setup messages

Loaded by SKILL.md Phase 0 for the Tavily and Firecrawl CLI probes and the missing-backend messages.

#### Step 0a: Tavily CLI

```bash
tvly --version 2>/dev/null && echo "TAVILY_CLI=true" || echo "TAVILY_CLI=false"
```

If found, check authentication with `tvly auth --json` and read its `authenticated` field.
`tvly auth` exits 0 even when signed out, so its exit code says nothing; do not use
`tvly --status` either, whose two-part banner drops the auth line when piped:

```bash
tvly auth --json 2>/dev/null | python3 -c "import json,sys; d=json.loads(sys.stdin.read() or '{}'); print('TAVILY_CLI_AUTH=' + ('true' if d.get('authenticated') is True else 'false'))" || echo "TAVILY_CLI_AUTH=false"
```

The CLI ships from npm as `@tavily/cli` (version 1.0 and up, Node.js 20.1+). A version
below 1.0 is the PyPI `tavily-cli`, which is deprecated and frozen at 0.2.2; it still
works (its notice goes to stderr only). Show it in the matrix as `[Tavily CLI ✓ (PyPI, deprecated)]`
and tell the user to switch with `npx @tavily/cli init`, then `uv tool uninstall tavily-cli`; never migrate it yourself.
Below version 0.1.8, which has no `tvly update`, try one upgrade and re-check `tvly --version` once:
`uv tool upgrade tavily-cli` if `uv tool list` shows `tavily-cli`, otherwise `pipx upgrade
tavily-cli`. Never pipe the installer script to a shell. Report it in the matrix as `[Tavily CLI ✓ (upgraded <old>→<new>)]`.
Search and extract work from 0.1.6, so set `HAS_TAVILY_SKILLS=true` whenever `tvly` runs, whether or not the
upgrade worked. Set `HAS_TAVILY_RESEARCH_CLI=true` only at 0.1.8 or newer, because `--deep` needs `tvly research
<query> --citation-format --no-wait`. Set `HAS_TAVILY_CLI_AUTH=true` only when the probe prints `TAVILY_CLI_AUTH=true`; otherwise set it false.

#### Step 0a-2: Firecrawl CLI

```bash
firecrawl --status 2>/dev/null
```

Set `HAS_FIRECRAWL_CLI=true` when the output contains `Authenticated` (a signed-in free
account); otherwise, or when the command is missing, set it false. Never run
`firecrawl login` yourself.

If Tavily is missing:
> **Tavily is not connected.**
> **Option A — CLI** (Node.js 20.1+): `curl -fsSL https://cli.tavily.com/install.sh | bash`
> (installs `@tavily/cli` from npm), then `tvly init --agent claude-code` (or `tvly login`).
> **Option B — MCP:** enter your key with `/plugin configure learn-toolkit@learn-toolkit-marketplace`.
> A blank Tavily key leaves the MCP unusable; `/learn` uses the `tvly` CLI (keyless
> search and extract work without login; `tvly login` or `tvly init --agent claude-code`
> enables full access).
> Do not paste your API key in this chat.

> **Exa is not connected.** It works keyless; if it is missing, run `/mcp` and reconnect
> `plugin:learn-toolkit:exa`. To raise rate limits and enable `--deep`, run
> `/plugin configure learn-toolkit@learn-toolkit-marketplace` and enter your Exa key,
> then `/reload-plugins` or restart.

> **Firecrawl is not connected.** It runs on Firecrawl's keyless free tier; if it is
> missing, run `/mcp` and reconnect `plugin:learn-toolkit:firecrawl`. Calls from a VPN
> or proxy may be refused.
> For the signed-in free-account fallback: `npx -y firecrawl-cli@latest init --all --browser`
> and sign in on the website.
