# Phase 0 CLI probes and setup messages

Loaded by SKILL.md Phase 0 when `scripts/probe.py` prints a `NOTE` or a backend is missing. The
script runs the probes; this page says what to do about the result.

#### Tavily CLI versions

The CLI ships from npm as `@tavily/cli` (version 1.0 and up, Node.js 20.1+). A version
below 1.0 is the PyPI `tavily-cli`, which is deprecated and frozen at 0.2.2; it still
works (its notice goes to stderr only). Show it in the matrix as `[Tavily CLI ✓ (PyPI, deprecated)]`
and tell the user to switch with `npx @tavily/cli init`, then `uv tool uninstall tavily-cli`; never migrate it yourself.
Below version 0.1.8, which has no `tvly update`, try one upgrade and re-check `tvly --version` once:
`uv tool upgrade tavily-cli` if `uv tool list` shows `tavily-cli`, otherwise `pipx upgrade
tavily-cli`. Never pipe the installer script to a shell. Report it in the matrix as `[Tavily CLI ✓ (upgraded <old>→<new>)]`.
Then run the probe again. Search and extract work from 0.1.6; `--deep` needs 0.1.8.

#### Setup messages

Never run `firecrawl login` or `tvly login` yourself.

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
