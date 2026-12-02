import importlib.util
import json
import pathlib
import subprocess
import sys

import pytest

MAINT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = MAINT / "check-lanes.py"
spec = importlib.util.spec_from_file_location("cl", SCRIPT)
cl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cl)

FAKE_KEY = "sk-fake-secret-1234567890"


def make_config(tmp_path, servers, version="9.9.9"):
    plugin = tmp_path / "cache" / "learn-toolkit"
    (plugin / "skills" / "learn").mkdir(parents=True)
    (plugin / ".mcp.json").write_text(json.dumps({"mcpServers": servers}))
    (plugin / "skills" / "learn" / "SKILL.md").write_text("Sefaria, Trove and NotebookLM lanes")
    (tmp_path / "plugins").mkdir()
    (tmp_path / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {
        cl.PLUGIN_KEY: [{"installPath": str(plugin), "version": version}]}}))
    return tmp_path


def servers(skip=()):
    all_servers = {name: {"type": "http", "url": f"https://{name}.example/mcp",
                          "headers": {"x-api-key": FAKE_KEY}}
                   for name in ("tavily", "exa", "exa-agent", "web-research", "firecrawl")}
    return {k: v for k, v in all_servers.items() if k not in skip}


def run(tmp_path, *extra):
    return subprocess.run([sys.executable, str(SCRIPT), "--seat", "work", "--config-dir", str(tmp_path),
                           "--offline", *extra], capture_output=True, text=True)


def test_all_lanes_configured(tmp_path):
    make_config(tmp_path, servers())
    proc = run(tmp_path, "--json")
    assert proc.returncode == 0
    data = json.loads(proc.stdout)
    assert data["version"] == "9.9.9" and len(data["lanes"]) == 8
    assert {l["state"] for l in data["lanes"]} == {"pass"}


def test_missing_firecrawl_is_not_installed(tmp_path):
    make_config(tmp_path, servers(skip=("firecrawl",)))
    data = json.loads(run(tmp_path, "--json").stdout)
    states = {l["lane"]: l["state"] for l in data["lanes"]}
    assert states["firecrawl"] == "not installed"
    assert states["tavily"] == "pass"


def test_missing_plugin_exits_2(tmp_path):
    assert run(tmp_path).returncode == 2


def test_no_secret_in_output(tmp_path):
    make_config(tmp_path, servers())
    for extra in (("--json",), ()):
        proc = run(tmp_path, *extra)
        assert FAKE_KEY not in proc.stdout + proc.stderr
