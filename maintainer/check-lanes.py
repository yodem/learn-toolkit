#!/usr/bin/env python3
"""Doctor for /learn research lanes on the learn-toolkit version a Claude seat has installed.
Prints pass, fail, n/a or not installed per lane (pass only when a real probe proved the lane; n/a = not proven:
config unreadable, auth not tested, rate-limited, offline; counted apart from fail), then the installed version per seat against the repo version. Never reads, prints or logs an API key or token.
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
RATE_LIMIT = re.compile(r"rate.?limit|too many requests|\bHTTP(?:/[\d.]+)?:? 429\b|\bstatus(?: code)?:? 429\b", re.I)


class ConfigError(RuntimeError):
    pass


def host(url):
    """Hostname (and port) only: never the userinfo part of the netloc."""
    parts = urlparse(url)
    try:
        port = parts.port
    except ValueError:
        port = None
    name = parts.hostname
    if not name:
        return "host"
    return f"{name}:{port}" if port else name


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


def select_entry(data):
    """The installed_plugins.json entry for the plugin, user scope preferred. Raises KeyError/IndexError/TypeError."""
    entries = data["plugins"][PLUGIN_KEY]
    return next((e for e in entries if isinstance(e, dict) and e.get("scope") == "user"), entries[0])


def load_seat(seat, config_dir):
    """Return (version, install_path, mcp_servers dict, skill_text, settings dict)."""
    base = pathlib.Path(config_dir).expanduser() if config_dir else pathlib.Path(SEATS[seat]).expanduser()
    try:
        entry = select_entry(json.loads((base / "plugins" / "installed_plugins.json").read_text(encoding="utf-8")))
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
        return "n/a", f"reachable (HTTP {status}); auth not tested"
    return "fail", f"{label} returned HTTP {status}"


def parse_rpc(text):
    """First JSON-RPC object in a plain JSON body or a text/event-stream body, else None."""
    text = (text or "").strip()
    candidates = [text]
    candidates += [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
    for cand in candidates:
        try:
            obj = json.loads(cand)
        except ValueError:
            continue
        if isinstance(obj, dict):
            return obj
    return None


def judge_rpc(status, label, text, call=False, need_content=False):
    """judge_http, then a 2xx must carry a JSON-RPC result. Reasons never include the body, only an error code."""
    state, reason = judge_http(status, label)
    if state != "pass":
        return state, reason
    obj = parse_rpc(text)
    if obj is None:
        return "fail", f"{label} answered HTTP {status} without a JSON-RPC body"
    err = obj.get("error")
    if err is not None:
        code = err.get("code") if isinstance(err, dict) else None
        return "fail", f"{label} returned a JSON-RPC error" + (f" (code {code})" if isinstance(code, int) else "")
    result = obj.get("result")
    if not isinstance(result, dict):
        return "fail", f"{label} answered HTTP {status} without a JSON-RPC result"
    if call:
        if result.get("isError") is True:
            return "fail", f"{label} tool call reported an error"
        if need_content and not (isinstance(result.get("content"), list) and result["content"]):
            return "fail", f"{label} tool call returned no content"
    return "pass", f"{label} answered a JSON-RPC result (HTTP {status})"


def test_mcp(lane, server):
    url = server.get("url", "")
    if "${" in url or not url:
        return "fail", "url is not a literal in .mcp.json"
    try:
        status, text = rpc_initialize(url, lane)
    except OSError as exc:
        return "fail", f"{host(url)} unreachable or timed out ({type(exc).__name__})"
    return judge_rpc(status, host(url), text)


def web_research_url(settings):
    """Non-secret sources only: plugin options in settings.json, then WEB_RESEARCH_URL."""
    for key, value in (settings.get("pluginConfigs") or {}).items():
        if key == PLUGIN_KEY and isinstance(value, dict):
            options = value.get("options", value)
            if isinstance(options, dict) and options.get("web_research_url"):
                return str(options["web_research_url"])
    return os.environ.get("WEB_RESEARCH_URL", "")


NA_CONFIG = "n/a"


def web_research_probe(url):
    """One real query through the lane's own MCP endpoint (batch_web_search, one trivial query)."""
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    body = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "batch_web_search", "arguments": {"queries": ["learn-toolkit lane probe"]}}}).encode()
    return http(url, "POST", headers, body)


def test_web_research(settings):
    url = web_research_url(settings)
    if not url:
        return NA_CONFIG, "config not readable: web_research_url is not in the plugin options of settings.json or WEB_RESEARCH_URL; lane not tested"
    parts = urlparse(url)
    if not parts.scheme or not parts.netloc:
        return "fail", "web_research_url is not a valid URL"
    if parts.username or parts.password or parts.query:
        return NA_CONFIG, "URL carries credentials; not probed"
    try:
        status, text = web_research_probe(url)
    except OSError as exc:
        return "fail", f"{host(url)} search probe unreachable or timed out ({type(exc).__name__})"
    return judge_rpc(status, f"{host(url)} one-query search probe", text, call=True, need_content=True)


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
    except OSError as exc:
        return "fail", f"trove could not run ({type(exc).__name__})"
    if code == 0:
        return "pass", "trove auth whoami exited 0"
    if RATE_LIMIT.search(out):
        return "n/a", "rate-limited; not proven"
    return "fail", f"trove auth whoami exited {code}"


def test_notebooklm():
    if not shutil.which("nlm"):
        return "fail", "nlm CLI not on PATH"
    try:
        code, out = run_cli(["nlm", "--version"])
    except subprocess.TimeoutExpired:
        return "fail", "nlm timed out"
    except OSError as exc:
        return "fail", f"nlm could not run ({type(exc).__name__})"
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
            state, reason = "n/a", "configured, not tested (offline)"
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


def installed_version(config_dir):
    """Installed learn-toolkit version for a seat config dir, or None when unreadable."""
    try:
        data = json.loads((pathlib.Path(config_dir).expanduser() / "plugins" / "installed_plugins.json").read_text(encoding="utf-8"))
        return str(select_entry(data).get("version", "unknown"))
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None


def repo_version(plugin_json=None):
    path = pathlib.Path(plugin_json) if plugin_json else pathlib.Path(__file__).resolve().parents[1] / "plugins" / "learn-toolkit" / ".claude-plugin" / "plugin.json"
    try:
        return str(json.loads(path.read_text(encoding="utf-8")).get("version", "unknown"))
    except (OSError, ValueError, AttributeError):
        return None


def seat_versions(seat_dirs, repo):
    """seat_dirs: {seat: config dir}. Returns {'repo': v, 'seats': {seat: {'version': v, 'matches_repo': bool|None}}}."""
    seats = {}
    for seat, cdir in sorted(seat_dirs.items()):
        ver = installed_version(cdir)
        seats[seat] = {"version": ver, "matches_repo": (ver == repo) if ver and repo else None}
    return {"repo": repo, "seats": seats}


def version_line(info):
    parts = []
    for seat, item in info["seats"].items():
        note = {True: "", False: " (differs from repo)", None: " (unknown)"}[item["matches_repo"]]
        parts.append(f"{seat} {item['version'] or 'not readable'}{note}")
    return f"versions: repo {info['repo'] or 'unknown'}; " + "; ".join(parts) + " (update is a separate, asked step)"


def counts(lanes):
    out = {}
    for item in lanes:
        out[item["state"]] = out.get(item["state"], 0) + 1
    return out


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
    seat_dirs = {name: path for name, path in SEATS.items()}
    if args.config_dir:
        seat_dirs[args.seat] = args.config_dir
    versions = seat_versions(seat_dirs, repo_version())
    tally = counts(lanes)
    if args.json:
        print(json.dumps({"seat": args.seat, "version": version, "lanes": lanes, "counts": tally,
                          "versions": versions}, indent=2))
    else:
        print(f"seat={args.seat} learn-toolkit {version}")
        for item in lanes:
            print(f"{item['lane']:<13} {item['state']:<14} {item['reason']}")
        print("counts: " + ", ".join(f"{k} {v}" for k, v in sorted(tally.items())))
        print(version_line(versions))
    return 0


if __name__ == "__main__":
    sys.exit(main())
