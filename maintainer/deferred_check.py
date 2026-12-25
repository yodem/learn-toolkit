#!/usr/bin/env python3
"""Check that one session loaded `firecrawl_search` on demand, and used it.

Reads one Claude Code session file and prints counts only, never message text.

    python3 maintainer/deferred_check.py                 newest personal session offered the tool
    python3 maintainer/deferred_check.py <file|id>       that session (a helper file works too)
    python3 maintainer/deferred_check.py --fixture       a small built-in example

"Sent in full" is read from the first request of the session: a later request may
carry the definition because the tool search found it.

Exit codes: 0 deferred and used, 1 not, 2 unknown transcript format or no such
session, 3 provider unavailable (tool not offered, or every call failed).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TOOL = "mcp__plugin_learn-toolkit_firecrawl__firecrawl_search"
PROJECTS = Path.home() / ".claude" / "projects"

_USAGE_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")

FIXTURE = [
    {"type": "attachment", "attachment": {"type": "deferred_tools_delta", "addedNames": [TOOL]}},
    {"type": "api-request-shape", "shape": {"tools": [{"name": "ToolSearch"}]}},
    {"type": "assistant", "message": {"usage": {"input_tokens": 10, "cache_creation_input_tokens": 990},
                                      "content": [{"type": "tool_use", "id": "t1", "name": TOOL}]}},
    {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}},
]


def read_rows(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except ValueError:
                continue  # a session still being written ends in a partial line
            if isinstance(row, dict):
                rows.append(row)
    return rows


def count(rows: list[dict]) -> dict:
    first_tools = None
    first_request_tokens = None
    deferred = False
    calls: set[str] = set()
    results: dict[str, bool] = {}
    for row in rows:
        kind = row.get("type")
        if kind == "api-request-shape" and first_tools is None:
            tools = (row.get("shape") or {}).get("tools")
            if tools:
                first_tools = [t for t in tools if isinstance(t, dict)]
        attachment = row.get("attachment")
        if isinstance(attachment, dict) and attachment.get("type") == "deferred_tools_delta":
            names = (attachment.get("addedNames") or []) + (attachment.get("readdedNames") or [])
            deferred = deferred or TOOL in names
        message = row.get("message")
        if not isinstance(message, dict):
            continue
        usage = message.get("usage")
        if first_request_tokens is None and isinstance(usage, dict):
            total = sum(usage.get(key) or 0 for key in _USAGE_KEYS)
            first_request_tokens = total or None
        content = message.get("content")
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("name") == TOOL:
                calls.add(block.get("id"))
            elif block.get("type") == "tool_result":
                results[block.get("tool_use_id")] = not block.get("is_error")
    full = [t for t in first_tools or [] if not t.get("defer_loading")]
    return {
        "known_format": first_tools is not None and first_request_tokens is not None,
        "tools_in_full": len(full),
        "search_in_full": int(any(t.get("name") == TOOL for t in full)),
        "search_on_demand": int(deferred),
        "search_calls": len(calls),
        "search_results_ok": sum(1 for call in calls if results.get(call)),
        "first_request_tokens": first_request_tokens or 0,
    }


def verdict(counts: dict) -> tuple[int, str]:
    if not counts["known_format"]:
        return 2, "unknown transcript format"
    if not counts["search_in_full"] and not counts["search_on_demand"]:
        return 3, "provider unavailable: firecrawl_search was not offered"
    if counts["search_in_full"]:
        return 1, "firecrawl_search is sent in full"
    if not counts["search_calls"]:
        return 1, "firecrawl_search was not called"
    if not counts["search_results_ok"]:
        return 3, "provider unavailable: no call returned a result"
    return 0, "firecrawl_search is loaded on demand and returned a result"


def offered(path: Path) -> bool:
    counts = count(read_rows(path))
    return bool(counts["search_in_full"] or counts["search_on_demand"])


def find_session(name: str | None, projects: Path) -> Path | None:
    """The named file or session id, else the newest session under `projects`.

    Without a name, sessions that were never offered the tool (one-shot headless
    calls with no tools, mostly) are passed over; if none was offered it, the
    newest file is returned so that the verdict says why.
    """
    if name and Path(name).is_file():
        return Path(name)
    found = sorted(projects.glob(f"*/{name or '*'}.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not found:
        return None
    return found[0] if name else next((p for p in found if offered(p)), found[0])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("session", nargs="?", help="session file or session id")
    parser.add_argument("--fixture", action="store_true", help="run on the built-in example")
    args = parser.parse_args(argv)
    if args.fixture:
        rows = FIXTURE
    else:
        path = find_session(args.session, PROJECTS)
        if path is None:
            print("no session file found", file=sys.stderr)
            return 2
        print(f"session {path.stem[:8]}")
        rows = read_rows(path)
    counts = count(rows)
    code, reason = verdict(counts)
    for key, value in counts.items():
        print(f"{key} {int(value)}")
    print(reason)
    return code


if __name__ == "__main__":
    sys.exit(main())
