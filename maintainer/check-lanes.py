#!/usr/bin/env python3
"""Doctor for /learn research lanes on the learn-toolkit version a Claude seat has installed.
Prints pass, fail or not installed per lane. Never reads, prints or logs an API key or token.
Exit: 0 the script ran (lane failures are data), 2 usage error or unreadable config.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from urllib.parse import urlparse

UA = "learn-toolkit-lanes/1.0"
TIMEOUT = 8
PLUGIN_KEY = "learn-toolkit@learn-toolkit-marketplace"
SEATS = {"personal": "~/.claude", "work": "~/.claude-work"}
LANES = ["tavily", "exa", "exa-agent", "firecrawl", "web-research", "sefaria", "trove", "notebooklm"]
MCP_LANES = {"tavily", "exa", "exa-agent", "firecrawl"}
# Keyless headers only: the check never sends a key.
KEYLESS_HEADERS = {"tavily": {"X-Tavily-Access-Mode": "keyless"}}
SEFARIA_URL = "https://www.sefaria.org/api/index/Genesis"
RATE_LIMIT = re.compile(r"rate.?limit|too many requests|\b429\b", re.I)


class ConfigError(RuntimeError):
    pass


def host(url):
    return urlparse(url).netloc or "host"


def http(url, method="GET", headers=None, body=None):
    """Return (status, text). HTTP error statuses are returned; network errors raise OSError."""
    req = urllib.request.Request(url, data=body, method=method, headers={"User-Agent": UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read(65536).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except urllib.error.URLError as exc:
        raise OSError(str(exc.reason)) from None


def load_seat(seat, config_dir):
    """Return (version, install_path, mcp_servers dict, skill_text, settings dict)."""
    base = pathlib.Path(config_dir).expanduser() if config_dir else pathlib.Path(SEATS[seat]).expanduser()
    try:
        installed = json.loads((base / "plugins" / "installed_plugins.json").read_text(encoding="utf-8"))
        entries = installed["plugins"][PLUGIN_KEY]
        entry = entries[0]
        path = pathlib.Path(entry["installPath"])
        version = str(entry.get("version", "unknown"))
        servers = json.loads((path / ".mcp.json").read_text(encoding="utf-8")).get("mcpServers", {})
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise ConfigError(f"learn-toolkit not readable for seat config {base}: {type(exc).__name__}") from None
    try:
        skill = (path / "skills" / "learn" / "SKILL.md").read_text(encoding="utf-8").lower()
    except OSError:
        skill = ""
    try:
        settings = json.loads((base / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    return version, servers, skill, settings


def rpc_initialize(url, lane):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "learn-toolkit-lanes", "version": "1.0"}}}).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
               **KEYLESS_HEADERS.get(lane, {})}
    return http(url, "POST", headers, body)


def judge_http(status, label):
    if status < 300:
        return "pass", f"{label} answered HTTP {status}"
    if status in (401, 403, 405):
        return "pass", f"reachable (HTTP {status}); auth not tested"
    return "fail", f"{label} returned HTTP {status}"


def test_mcp(lane, server):
    url = server.get("url", "")
    if "${" in url or not url:
        return "fail", "url is not a literal in .mcp.json"
    try:
        status, _ = rpc_initialize(url, lane)
    except OSError as exc:
        return "fail", f"{host(url)} unreachable or timed out ({type(exc).__name__})"
    return judge_http(status, host(url))


def web_research_url(settings):
    """Non-secret sources only: plugin options in settings.json, then WEB_RESEARCH_URL."""
    for key, value in (settings.get("pluginConfigs") or {}).items():
        if key == PLUGIN_KEY and isinstance(value, dict):
            options = value.get("options", value)
            if isinstance(options, dict) and options.get("web_research_url"):
                return str(options["web_research_url"])
    return os.environ.get("WEB_RESEARCH_URL", "")


def test_web_research(settings):
    url = web_research_url(settings)
    if not url:
        return "fail", "web_research_url not readable from settings.json or WEB_RESEARCH_URL (stored outside this script's reach)"
    parts = urlparse(url)
    if not parts.scheme or not parts.netloc:
        return "fail", "web_research_url is not a valid URL"
    try:
        status, _ = http(f"{parts.scheme}://{parts.netloc}/healthz")
    except OSError as exc:
        return "fail", f"{parts.netloc} /healthz unreachable or timed out ({type(exc).__name__})"
    return ("pass", "/healthz answered 200") if status == 200 else ("fail", f"/healthz returned HTTP {status}")


def run_cli(cmd):
    """Run a CLI; return (exit code, output with a leading [claude: ...] banner line removed)."""
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
    lines = (proc.stdout + proc.stderr).splitlines()
    if lines and lines[0].startswith("[claude:"):
        lines = lines[1:]
    return proc.returncode, "\n".join(lines)


def test_trove():
    if not shutil.which("trove"):
        return "fail", "trove CLI not on PATH"
    try:
        code, out = run_cli(["trove", "auth", "whoami", "--json"])
    except subprocess.TimeoutExpired:
        return "fail", "trove timed out"
    if code == 0:
        return "pass", "trove auth whoami exited 0"
    if RATE_LIMIT.search(out):
        return "pass", "rate-limited"
    return "fail", f"trove auth whoami exited {code}"


def test_notebooklm():
    if not shutil.which("nlm"):
        return "fail", "nlm CLI not on PATH"
    try:
        code, out = run_cli(["nlm", "--version"])
    except subprocess.TimeoutExpired:
        return "fail", "nlm timed out"
    if code == 0 and out.strip():
        return "pass", "nlm reports a version"
    return "fail", f"nlm --version exited {code}"


def test_sefaria():
    try:
        status, text = http(SEFARIA_URL)
    except OSError as exc:
        return "fail", f"sefaria.org unreachable or timed out ({type(exc).__name__})"
    if status == 200:
        return "pass", "public API read answered 200 (the claude.ai Sefaria connector itself is not tested)"
    return "fail", f"sefaria.org returned HTTP {status}"


def check(version, servers, skill, settings, offline=False):
    lanes = []
    for lane in LANES:
        if lane in MCP_LANES or lane == "web-research":
            installed = lane in servers
        else:
            installed = {"sefaria": "sefaria", "trove": "trove", "notebooklm": "notebooklm"}[lane] in skill
        if not installed:
            state, reason = "not installed", "installed version has no such lane configured"
        elif offline:
            state, reason = "pass", "configured (offline: not tested)"
        elif lane in MCP_LANES:
            state, reason = test_mcp(lane, servers[lane])
        elif lane == "web-research":
            state, reason = test_web_research(settings)
        elif lane == "sefaria":
            state, reason = test_sefaria()
        elif lane == "trove":
            state, reason = test_trove()
        else:
            state, reason = test_notebooklm()
        lanes.append({"lane": lane, "state": state, "reason": reason, "version": version})
    return lanes


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seat", required=True, choices=sorted(SEATS))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--config-dir")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2
    try:
        version, servers, skill, settings = load_seat(args.seat, args.config_dir)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    lanes = check(version, servers, skill, settings, args.offline)
    if args.json:
        print(json.dumps({"seat": args.seat, "version": version, "lanes": lanes}, indent=2))
    else:
        print(f"seat={args.seat} learn-toolkit {version}")
        for item in lanes:
            print(f"{item['lane']:<13} {item['state']:<14} {item['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
