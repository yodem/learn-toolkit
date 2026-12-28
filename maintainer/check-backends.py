#!/usr/bin/env python3
"""Weekly drift check for learn-toolkit's Exa and Tavily wiring. Never reads API keys.
Exit: 0 clean, 1 breaking drift, 2 informational drift, 3 probe error.
"""
import argparse
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlparse

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent / "plugins" / "learn-toolkit"  # the plugin being checked
SNAPSHOT = HERE / "backend-snapshot.json"
UA = "learn-toolkit-check/1.0"
EXA_REGISTRY = "https://raw.githubusercontent.com/exa-labs/exa-mcp-server/main/src/toolRegistry.ts"
TAVILY_MCP = "https://mcp.tavily.com/mcp/"
PACKAGES = {
    # the tvly CLI moved to npm; the PyPI tavily-cli is frozen at 0.2.2 (2026-11-16)
    "@tavily/cli": ("https://registry.npmjs.org/@tavily/cli/latest", ["version"]),
    "tavily-python": ("https://pypi.org/pypi/tavily-python/json", ["info", "version"]),
    "exa-py": ("https://pypi.org/pypi/exa-py/json", ["info", "version"]),
    "tavily-mcp": ("https://registry.npmjs.org/tavily-mcp/latest", ["version"]),
    "exa-mcp-server": ("https://registry.npmjs.org/exa-mcp-server/latest", ["version"]),
}
DOC_INDEXES = {"exa": "https://exa.ai/docs/llms.txt", "tavily": "https://docs.tavily.com/llms.txt"}
DEPRECATED = {"get_code_context_exa", "company_research_exa", "people_search_exa", "linkedin_search_exa",
              "deep_search_exa", "crawling_exa", "deep_researcher_start", "deep_researcher_check"}
# The option names the skill tells agents to pass, per Exa tool.
EXA_PARAMS = {
    "web_search_advanced_exa": (
        "query", "objective", "numResults", "type", "includeDomains", "excludeDomains",
        "startPublishedDate", "endPublishedDate", "userLocation", "moderation", "decisions",
        "textMaxCharacters", "snapshotAsOf", "enableHighlights", "highlightsMaxCharacters",
        "highlightsQuery", "enableSummary", "maxAgeHours"),
    "web_search_exa": ("query", "objective", "numResults"),
    "web_fetch_exa": ("urls", "maxCharacters"),
}


class ProbeError(RuntimeError):
    pass


def _plain(text, limit=1999):
    """Text on one line with no control characters, shorter than the report contract's 2000."""
    return "".join(c if c.isprintable() else " " for c in str(text))[:limit] or "no detail"


def _finding(ident, severity, kind, check, detail, **extra):
    """One finding. The id names the subject, never the value, so it stays the same from week to week."""
    safe = re.sub(r"[^A-Za-z0-9._:/@-]", "-", ident)
    if safe != ident or len(safe) > 120:  # keep two odd names from sharing an id
        safe = safe[:111] + "-" + hashlib.sha256(ident.encode("utf-8", "replace")).hexdigest()[:8]
    return {"id": safe, "severity": severity, "kind": kind, "check": check, "detail": _plain(detail), **extra}


def _breaking(ident, check, detail):
    return _finding(f"break:{ident}", "breaking", "break", check, detail)


def http_fetch(url, headers=None, body=None):
    h = {"User-Agent": UA, **(headers or {})}
    req = urllib.request.Request(url, data=body, headers=h, method="POST" if body else "GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.status, response.read().decode(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, "", dict(exc.headers or {})


def parse_exa_registry(ts):
    """Return current and deprecated tool IDs from the Exa registry.

    Tolerant of indentation, digits in ids and field order: each `id: {` block is scanned
    for its `name:` string up to the block's closing brace."""
    current, deprecated = set(), set()
    for match in re.finditer(r'^\s*([a-z][a-z0-9_]*)\s*:\s*\{(.*?)^\s*\},?\s*$', ts, re.M | re.S):
        name = re.search(r'\bname\s*:\s*["\']([^"\']+)["\']', match.group(2))
        if name:
            (deprecated if "deprecated" in name.group(1).lower() else current).add(match.group(1))
    return current, deprecated


def used_exa_tools(mcp_json_path):
    data = json.loads(pathlib.Path(mcp_json_path).read_text(encoding="utf-8"))
    used = set()
    for server in data["mcpServers"].values():
        url = server.get("url", "")
        if "mcp.exa.ai" in url:
            used.update(tool for tool in parse_qs(urlparse(url).query).get("tools", [""])[0].split(",") if tool)
    return used


def _rpc(fetch, url, headers, method, params=None, session=None):
    import itertools
    payload = json.dumps({"jsonrpc": "2.0", "id": next(_rpc.ids), "method": method,
                          **({"params": params} if params is not None else {})}).encode()
    request_headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **headers}
    if session:
        request_headers["mcp-session-id"] = session
    status, text, response_headers = fetch(url, request_headers, payload)
    if method.startswith("notifications/") and status < 400:
        return {}, response_headers.get("mcp-session-id", response_headers.get("Mcp-Session-Id", session))
    if status >= 400:
        raise ProbeError(f"{urlparse(url).netloc} returned HTTP {status}")
    session = response_headers.get("mcp-session-id", response_headers.get("Mcp-Session-Id", session))
    candidates = re.findall(r"(?m)^data:\s*(\{.*\})\s*$", text)
    if candidates:
        text = candidates[-1]
    try:
        obj = json.loads(text)
    except (ValueError, TypeError) as exc:
        raise ProbeError(f"invalid MCP response from {urlparse(url).netloc}") from exc
    if "error" in obj:
        raise ProbeError(f"MCP {method} failed at {urlparse(url).netloc}")
    return obj.get("result", {}), session


_rpc.ids = iter(range(1, 1000000))


def mcp_tool_list(fetch, url, headers):
    _, session = _rpc(fetch, url, headers, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                                          "clientInfo": {"name": "learn-toolkit-check", "version": "1.0"}})
    _rpc(fetch, url, headers, "notifications/initialized", session=session)
    result, _ = _rpc(fetch, url, headers, "tools/list", session=session)
    return result.get("tools", [])


def mcp_tools(fetch, url, headers):
    return sorted(tool["name"] for tool in mcp_tool_list(fetch, url, headers))


def compare_exa_params(tools):
    """A tool absent from the live list is compare_live_exa's finding, not this one's."""
    findings = []
    for tool in tools:
        name = tool["name"]
        if name not in EXA_PARAMS:
            continue
        properties = (tool.get("inputSchema") or {}).get("properties")
        if not properties:
            raise ProbeError(f"live Exa tool {name} has no inputSchema properties")
        findings.extend(_breaking(f"exa:option:{name}:{option}", "exa-params",
                                  f"{name} no longer accepts option `{option}`")
                        for option in EXA_PARAMS[name] if option not in properties)
    return findings


def compare_exa(used, current, deprecated, known=None):
    known = set(known or ())
    findings = [_breaking(f"exa:tool:{name}", "exa-tools", f"configured tool {name} is deprecated or absent upstream")
                for name in sorted(used) if name in deprecated or name not in current]
    findings.extend(_finding(f"tool:exa:{name}", "info", "tool", "exa-tools", f"new upstream tool {name} is not enabled")
                    for name in sorted(current - used - deprecated - known))
    return findings


def compare_tavily(live, snapshot_list):
    findings = [_breaking(f"tavily:tool:{name}", "tavily-tools", f"skill tool {name} is missing")
                for name in ("tavily_search", "tavily_extract") if name not in live]
    findings.extend(_finding(f"tool:tavily:{name}", "info", "tool", "tavily-tools", f"new Tavily tool {name}")
                    for name in sorted(set(live) - set(snapshot_list)))
    return findings


def compare_live_exa(configured, live):
    configured, live = set(configured), set(live)
    if configured == live:
        return []
    # 800 characters of names each, so both lists and their hashes fit in one detail.
    detail = "; ".join((_name_list("configured and not live", sorted(configured - live), 800),
                        _name_list("live and not configured", sorted(live - configured), 800)))
    return [_breaking("exa:live-list", "exa-live-tools", f"live Exa tools/list differs from configured tools=: {detail}")]


def compare_versions(old, new):
    findings = []
    for name, version in sorted(new.items()):
        if old.get(name) == version:
            continue
        before, after = str(old.get(name, "unknown")), str(version)
        short_before, short_after = _plain(before, 100), _plain(after, 100)
        detail = f"{name}: {short_before} → {short_after}"
        if len(before) > 100 or len(after) > 100:  # the hash keeps two changes with one shortened text apart
            detail += f" [full {_digest([before, after])}]"
        findings.append(_finding(f"version:{name}", "info", "version", "versions", detail,
                                 old=short_before, new=short_after))
    return findings


def _digest(values):
    return hashlib.sha256("\n".join(values).encode("utf-8", "replace")).hexdigest()[:12]


def _name_list(label, names, limit=1800):
    """The count, as many names as fit, and a hash of the full list, so a changed set always changes the text."""
    shown = []
    for name in names[:20]:
        if len(", ".join(shown + [name])) > limit:
            break
        shown.append(name)
    more = f" and {len(names) - len(shown)} more" if len(shown) < len(names) else ""
    return f"{label} ({len(names)}): {', '.join(shown)}{more} [list {_digest(names)}]"


def compare_docs(site, old_links, new_links):
    changes = {"added": sorted(set(new_links) - set(old_links)), "removed": sorted(set(old_links) - set(new_links))}
    return [_finding(f"docs-page:{site}:{change}", "info", "docs-page", "docs",
                     _name_list(f"{site.capitalize()} docs pages {change}", pages))
            for change, pages in changes.items() if pages]


def _json_path(value, path):
    for key in path:
        value = value[key]
    return value


def _get_links(text):
    return sorted(set(re.findall(r'\]\((https?://[^)]+)\)', text)))


def load_snapshot():
    """The stored snapshot; a missing or malformed file is a local fault (ProbeError), not drift."""
    empty = {"versions": {}, "exa_known_tools": [], "tavily_tools": [], "doc_links": {}}
    if not SNAPSHOT.exists():
        return empty
    try:
        snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProbeError(f"snapshot unreadable: {exc}") from exc
    if not isinstance(snapshot, dict) or not set(empty) <= set(snapshot):
        raise ProbeError("snapshot is missing required keys " + ", ".join(sorted(empty)))
    return snapshot


def run(fetch=http_fetch, offline=False):
    snapshot = {}
    findings = []
    try:
        snapshot = load_snapshot()
        lint = subprocess.run(["bash", str(ROOT / "scripts/lint-skill.sh")], capture_output=True, text=True)
        if lint.returncode:
            findings.append(_breaking("lint", "static-lint", "lint-skill.sh failed"))
        if offline:
            return {"status": "breaking" if findings else "clean", "findings": findings, "snapshot": snapshot}
        registry_status, registry_text, _ = fetch(EXA_REGISTRY)
        if registry_status != 200:
            raise ProbeError(f"Exa registry returned HTTP {registry_status}")
        current, deprecated = parse_exa_registry(registry_text)
        if len(current) + len(deprecated) < 3:
            raise ProbeError("Exa registry format not recognised (parsed fewer than 3 tools)")
        used = used_exa_tools(ROOT / ".mcp.json")
        findings.extend(compare_exa(used, current, deprecated, snapshot.get("exa_known_tools", [])))
        config = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]
        exa_url = next(server["url"] for server in config.values() if "mcp.exa.ai" in server.get("url", "") and "agent_run" not in server["url"])
        exa_tools = mcp_tool_list(fetch, exa_url, {"x-api-key": ""})
        live_exa = sorted(tool["name"] for tool in exa_tools)
        findings.extend(compare_live_exa(parse_qs(urlparse(exa_url).query).get("tools", [""])[0].split(","), live_exa))
        findings.extend(compare_exa_params(exa_tools))
        tavily_url = config["tavily"]["url"]
        tavily_live = mcp_tools(fetch, tavily_url, {"X-Tavily-Access-Mode": "keyless"})
        findings.extend(compare_tavily(tavily_live, snapshot.get("tavily_tools", [])))
        versions = {}
        for name, (url, path) in PACKAGES.items():
            status, body, _ = fetch(url)
            if status != 200: raise ProbeError(f"package version endpoint returned HTTP {status}")
            versions[name] = str(_json_path(json.loads(body), path))
        findings.extend(compare_versions(snapshot.get("versions", {}), versions))
        doc_links = {}
        for name, url in DOC_INDEXES.items():
            status, body, _ = fetch(url)
            if status != 200: raise ProbeError(f"{name} docs index returned HTTP {status}")
            doc_links[name] = _get_links(body)
            findings.extend(compare_docs(name, snapshot.get("doc_links", {}).get(name, []), doc_links[name]))
        current_snapshot = {"versions": versions, "exa_known_tools": sorted(current),
                            "tavily_tools": tavily_live, "doc_links": doc_links}
        findings = list({f["id"]: f for f in findings}.values())  # a tool listed twice is one finding
        report = {"status": "clean", "findings": findings, "snapshot": current_snapshot}
        report["status"] = "breaking" if any(f["severity"] == "breaking" for f in findings) else ("info" if findings else "clean")
        return report
    except Exception as exc:
        # The contract has no error severity or kind: status says error, the finding carries the reason.
        return {"status": "error", "findings": [_breaking("probe", "probe", exc)], "snapshot": snapshot}


def exit_code(report):
    status = report.get("status")
    return {"clean": 0, "breaking": 1, "info": 2, "error": 3}.get(status, 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--update-snapshot", action="store_true")
    args = parser.parse_args()
    report = run(offline=args.offline)
    if args.update_snapshot and exit_code(report) in (0, 2):
        SNAPSHOT.write_text(json.dumps(report["snapshot"], indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True) if args.json else f"{report['status']}: {len(report['findings'])} finding(s)")
    return exit_code(report)


if __name__ == "__main__":
    sys.exit(main())
