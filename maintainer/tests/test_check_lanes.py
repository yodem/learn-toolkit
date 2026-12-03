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


def test_web_research_not_readable_is_na_not_fail(tmp_path, monkeypatch):
    monkeypatch.delenv("WEB_RESEARCH_URL", raising=False)
    state, reason = cl.test_web_research({})
    assert state == "n/a" and "not readable" in reason
    lanes = [{"state": state}, {"state": "fail"}, {"state": "pass"}]
    assert cl.counts(lanes) == {"n/a": 1, "fail": 1, "pass": 1}


def test_web_research_probe_is_one_query(monkeypatch):
    seen = {}

    def fake_http(url, method="GET", headers=None, body=None):
        seen.update(url=url, method=method, body=json.loads(body))
        return 200, ""
    monkeypatch.setattr(cl, "http", fake_http)
    state, _ = cl.test_web_research({"pluginConfigs": {cl.PLUGIN_KEY: {"options": {"web_research_url": "https://wr.example/mcp"}}}})
    assert state == "pass" and seen["method"] == "POST"
    assert seen["body"]["params"]["name"] == "batch_web_search"
    assert len(seen["body"]["params"]["arguments"]["queries"]) == 1


def test_seat_version_vs_repo(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    for d, v in ((a, "2.5.0"), (b, "2.3.0")):
        (d / "plugins").mkdir(parents=True)
        (d / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {
            cl.PLUGIN_KEY: [{"installPath": "x", "version": v}]}}))
    info = cl.seat_versions({"personal": a, "work": b, "ghost": tmp_path / "none"}, "2.5.0")
    assert info["seats"]["personal"]["matches_repo"] is True
    assert info["seats"]["work"]["matches_repo"] is False
    assert info["seats"]["ghost"]["version"] is None
    assert "work 2.3.0 (differs from repo)" in cl.version_line(info)


def test_output_has_counts_and_versions(tmp_path):
    make_config(tmp_path, servers())
    out = run(tmp_path).stdout
    assert "counts: " in out and "versions: repo" in out
