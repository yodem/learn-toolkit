#!/usr/bin/env python3
"""Print which command-line tools /learn can use, one flag on a line. Changes nothing.

Connector (MCP) tools are not here: a script cannot see them.
"""
import datetime
import json
import re
import shutil
import subprocess


def output(*command):
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    # `tvly auth` and `firecrawl --status` say in their text, not in the exit code, who is signed in
    return done.stdout


def version(text):
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(map(int, match.groups())) if match else None


def signed_in(text):
    try:
        return json.loads(text or "{}").get("authenticated") is True
    except (ValueError, AttributeError):
        return False


def probe():
    flags, notes = {"TODAY": datetime.date.today().isoformat()}, []
    tavily = version(output("tvly", "--version")) if shutil.which("tvly") else None
    flags["TAVILY_CLI_VERSION"] = ".".join(map(str, tavily)) if tavily else "none"
    flags["HAS_TAVILY_SKILLS"] = tavily is not None
    flags["HAS_TAVILY_RESEARCH_CLI"] = tavily is not None and tavily >= (0, 1, 8)
    flags["HAS_TAVILY_CLI_AUTH"] = tavily is not None and signed_in(output("tvly", "auth", "--json"))
    if tavily and tavily < (0, 1, 8):
        notes.append("tvly is older than 0.1.8: try the one upgrade in references/phase0-cli-probes.md")
    elif tavily and tavily < (1, 0, 0):
        notes.append("tvly is the deprecated PyPI version; it works, see references/phase0-cli-probes.md")
    status = output("firecrawl", "--status") if shutil.which("firecrawl") else ""
    flags["HAS_FIRECRAWL_CLI"] = bool(re.search(r"(?<!Not )\bAuthenticated", status or ""))
    flags["HAS_TROVE"] = shutil.which("trove") is not None
    if not flags["HAS_TROVE"] and shutil.which("ck"):
        notes.append("found the legacy `ck` CLI; install/upgrade to `trove`")
    return flags, notes


def main():
    flags, notes = probe()
    for name, value in flags.items():
        print(f"{name}={str(value).lower() if isinstance(value, bool) else value}")
    for note in notes:
        print(f"NOTE: {note}")


if __name__ == "__main__":
    main()
