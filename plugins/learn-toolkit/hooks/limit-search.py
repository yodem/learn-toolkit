#!/usr/bin/env python3
"""Limit what /learn's MCP searches may give back.

One script for four hook events. A /learn call starts a run for the session; while
the run lasts, the plugin's search tools (main session and helpers alike) get:
a bound on result parameters (PreToolUse deny, never an auto-approval), a budget of
calls and returned characters per run, no identical repeat by the same helper, and a cap on each
response (PostToolUse). Anything unexpected fails open. CLI searches are not covered.
"""
import fcntl
import json
import os
import re
import sys
import tempfile
import time

RUN_SECONDS = 2 * 3600
RUN_MAX_CALLS = 40
RUN_MAX_CHARS = 400_000
RESPONSE_MAX_CHARS = 30_000
# A page batch ends with the server's arguments to continue, and the server already
# shares 50,000 characters across its pages, so its whole result has to fit.
PAGE_BATCH_MAX_CHARS = 55_000
MAX_URLS_LISTED = 30
# A closing line says how to read on, so a shortened text always keeps its end.
TAIL_CHARS = 1000
PAGE_HEADER_RE = re.compile(r"=== \[\d+/\d+\] (\S+) \| chars ([\d,]+)-[^\n]*\n")

TOOL_RE = re.compile(r"^mcp__plugin_learn-toolkit_(?:tavily|exa|firecrawl|web-research)__(.+)$")
SKILL_NAMES = {"learn-toolkit:learn", "learn"}

# tool name suffix -> (parameter, maximum, must be set)
NUMBER_LIMITS = {
    "tavily_search": [("max_results", 5, True)],
    "web_search_exa": [("numResults", 5, True)],
    "web_search_advanced_exa": [("numResults", 5, True)],
    "firecrawl_search": [("limit", 5, True)],
    "web_fetch_exa": [("maxCharacters", 4000, True)],
    "web_search": [("max_results", 5, False)],
    "batch_web_search": [("max_results", 5, False)],
}
# tool name suffix -> (list parameter, maximum length)
LIST_LIMITS = {
    "tavily_extract": ("urls", 3),
    "web_fetch_exa": ("urls", 5),
    "batch_crawl_urls": ("urls", 5),
}


def state_path(session_id):
    directory = os.path.join(tempfile.gettempdir(), f"learn-search-limits-{os.getuid()}")
    os.makedirs(directory, mode=0o700, exist_ok=True)
    return os.path.join(directory, re.sub(r"[^A-Za-z0-9_-]", "_", session_id) + ".json")


def start_run(session_id):
    with open(state_path(session_id), "w", encoding="utf-8") as handle:
        json.dump({"started": time.time(), "calls": 0, "chars": 0, "seen": []}, handle)


def signature(data):
    # per helper (the main session has no agent_id): one must not be refused a result it never saw
    return (data.get("agent_id") or "") + " " + data["tool_name"] + json.dumps(data.get("tool_input"), sort_keys=True)


def parameter_problem(tool, args):
    for name, maximum, required in NUMBER_LIMITS.get(tool, []):
        value = args.get(name)
        if value is None:
            if required:
                return f"set {name} to {maximum} or less"
        elif not isinstance(value, (int, float)) or value > maximum:
            return f"set {name} to {maximum} or less"
    if tool in LIST_LIMITS:
        name, maximum = LIST_LIMITS[tool]
        if isinstance(args.get(name), list) and len(args[name]) > maximum:
            return f"pass at most {maximum} items in {name}"
    return None


def check_call(data, tool, state):
    """Return why the call is refused, or None after counting it."""
    problem = parameter_problem(tool, data.get("tool_input") or {})
    if problem:
        return f"{problem}, then call again"
    if signature(data) in state["seen"]:
        return "this exact call already ran in this run; use its result or change the query"
    if state["calls"] >= RUN_MAX_CALLS:
        return f"the run used its {RUN_MAX_CALLS} search calls; stop searching and report what was left out"
    if state["chars"] >= RUN_MAX_CHARS:
        return f"the run used its {RUN_MAX_CHARS} characters of results; stop searching and report what was left out"
    state["calls"] += 1
    return None


def unwrapped(text):
    """The text inside a {"result": "..."} envelope, so that offsets count characters of the page."""
    try:
        value = json.loads(text)
    except ValueError:
        return text
    if isinstance(value, dict) and list(value) == ["result"] and isinstance(value["result"], str):
        return value["result"]
    return text


def read_on(head, tool, args):
    """How to fetch what follows the kept beginning, for the page tools that take an offset."""
    if tool == "crawl_url":
        # the server may put a "[BATCH THIS: ...]" line before the page
        before = head.find("]\n\n") + 3 if head.startswith("[BATCH THIS") else 0
        start = (args.get("start_char") or 0) + len(head) - before
        return f"; to read on from there, call crawl_url with start_char={start}"
    if tool == "batch_crawl_urls":
        pages = list(PAGE_HEADER_RE.finditer(head))
        if pages:
            url, first = pages[-1].groups()
            start = int(first.replace(",", "")) + len(head) - pages[-1].end()
            offsets = json.dumps({url: start}, ensure_ascii=False)
            return f"; to read on from there, call batch_crawl_urls with start_chars={offsets}"
    return ""


def cut(text, room, tool, args):
    """Return (text, characters counted): the beginning and the last TAIL_CHARS within room,
    with a note between them that says what was left out and keeps its URLs."""
    if len(text) <= max(room, TAIL_CHARS):
        return text, len(text)
    text = unwrapped(text)
    head = text[:max(0, room - TAIL_CHARS)]
    omitted = len(text) - len(head) - TAIL_CHARS
    if omitted <= 0:
        return text, len(text)
    tail = text[-TAIL_CHARS:]
    urls = []
    for url in re.findall(r"https?://[^\s\"'<>)\]\\]+", text[len(head):-TAIL_CHARS]):
        if url not in urls and url not in head and url not in tail:
            urls.append(url)
    note = (f"\n[learn-toolkit limit: the beginning kept above ends at character {len(head):,} of this "
            f"result. What lies between it and the last {TAIL_CHARS:,} characters below was left out "
            f"({omitted:,} characters omitted){read_on(head, tool, args)}")
    if urls:
        note += "; source URLs in the omitted part: " + " ".join(urls[:MAX_URLS_LISTED])
        if len(urls) > MAX_URLS_LISTED:
            note += f" and {len(urls) - MAX_URLS_LISTED} more"
    return head + note + "]\n" + tail, len(head) + TAIL_CHARS


def cap_response(response, room, tool, args):
    """Return (new response or None when unchanged, characters passed on)."""
    if isinstance(response, str):
        text, passed = cut(response, room, tool, args)
        return (text if text != response else None), passed
    if isinstance(response, list):
        blocks, total, changed = [], 0, False
        for block in response:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                text, passed = cut(block["text"], max(0, room - total), tool, args)
                if text != block["text"]:
                    block = dict(block, text=text)
                    changed = True
                total += passed
            blocks.append(block)
        return (blocks if changed else None), total
    return None, len(json.dumps(response))


def handle(data):
    event = data.get("hook_event_name")
    session_id = data.get("session_id") or ""
    if not session_id:
        return None
    if event == "UserPromptExpansion":
        if data.get("command_name") in SKILL_NAMES:
            start_run(session_id)
        return None
    if event == "PreToolUse" and data.get("tool_name") == "Skill":
        if (data.get("tool_input") or {}).get("skill") in SKILL_NAMES:
            start_run(session_id)
        return None

    match = TOOL_RE.match(data.get("tool_name") or "")
    path = state_path(session_id)
    if not match or not os.path.exists(path):
        return None
    # Helpers run in parallel, so every read and write of the budget is locked.
    with open(path, "r+", encoding="utf-8") as handle_:
        fcntl.flock(handle_, fcntl.LOCK_EX)
        state = json.load(handle_)
        if time.time() - state["started"] > RUN_SECONDS:
            return None
        output = None
        if event == "PreToolUse":
            reason = check_call(data, match.group(1), state)
            if reason:
                output = {"permissionDecision": "deny",
                          "permissionDecisionReason": f"learn-toolkit search limit: {reason}."}
        elif event == "PostToolUse":
            largest = PAGE_BATCH_MAX_CHARS if match.group(1) == "batch_crawl_urls" else RESPONSE_MAX_CHARS
            room = max(0, min(largest, RUN_MAX_CHARS - state["chars"]))
            replaced, passed = cap_response(data.get("tool_response"), room, match.group(1),
                                            data.get("tool_input") or {})
            state["chars"] += passed
            state["seen"].append(signature(data))
            if replaced is not None:
                output = {"updatedToolOutput": replaced}
        handle_.seek(0)
        handle_.truncate()
        json.dump(state, handle_)
    if output is None:
        return None
    return {"hookSpecificOutput": dict(output, hookEventName=event)}


def main():
    try:
        result = handle(json.load(sys.stdin))
    except Exception as error:  # a broken limit must never break the search itself
        print(f"learn-toolkit limit-search: {type(error).__name__}", file=sys.stderr)
        return 1
    if result:
        print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
