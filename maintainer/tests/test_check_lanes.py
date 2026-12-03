import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

MAINT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = MAINT / "check-lanes.py"
spec = importlib.util.spec_from_file_location("cl", SCRIPT)
cl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cl)

FAKE_KEY = "sk-fake-secret-1234567890"


def make_config(tmp_path, servers, version="9.9.9", entries=None):
    plugin = tmp_path / "cache" / "learn-toolkit"
    (plugin / "skills" / "learn").mkdir(parents=True)
    (plugin / ".mcp.json").write_text(json.dumps({"mcpServers": servers}))
    (plugin / "skills" / "learn" / "SKILL.md").write_text("Sefaria, Trove and NotebookLM lanes")
    (tmp_path / "plugins").mkdir()
    (tmp_path / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {
        cl.PLUGIN_KEY: entries(plugin) if entries else [{"installPath": str(plugin), "version": version}]}}))
    return tmp_path


def servers(skip=()):
    all_servers = {name: {"type": "http", "url": f"https://{name}.example/mcp",
                          "headers": {"x-api-key": FAKE_KEY}}
                   for name in ("tavily", "exa", "exa-agent", "web-research", "firecrawl")}
    return {k: v for k, v in all_servers.items() if k not in skip}


def run(tmp_path, *extra):
    return subprocess.run([sys.executable, str(SCRIPT), "--seat", "work", "--config-dir", str(tmp_path),
                           "--offline", *extra], capture_output=True, text=True)


class LanesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_path = pathlib.Path(tmp.name)

    def test_all_lanes_configured(self):
        make_config(self.tmp_path, servers())
        proc = run(self.tmp_path, "--json")
        self.assertEqual(proc.returncode, 0)
        data = json.loads(proc.stdout)
        self.assertTrue(data["version"] == "9.9.9" and len(data["lanes"]) == 8)
        self.assertEqual({l["state"] for l in data["lanes"]}, {"pass"})

    def test_missing_firecrawl_is_not_installed(self):
        make_config(self.tmp_path, servers(skip=("firecrawl",)))
        data = json.loads(run(self.tmp_path, "--json").stdout)
        states = {l["lane"]: l["state"] for l in data["lanes"]}
        self.assertEqual(states["firecrawl"], "not installed")
        self.assertEqual(states["tavily"], "pass")

    def test_missing_plugin_exits_2(self):
        self.assertEqual(run(self.tmp_path).returncode, 2)

    def test_no_secret_in_output(self):
        make_config(self.tmp_path, servers())
        for extra in (("--json",), ()):
            proc = run(self.tmp_path, *extra)
            self.assertNotIn(FAKE_KEY, proc.stdout + proc.stderr)

    def test_web_research_not_readable_is_na_not_fail(self):
        with mock.patch.dict("os.environ"):
            os.environ.pop("WEB_RESEARCH_URL", None)
            state, reason = cl.test_web_research({})
        self.assertTrue(state == "n/a" and "not readable" in reason)
        lanes = [{"state": state}, {"state": "fail"}, {"state": "pass"}]
        self.assertEqual(cl.counts(lanes), {"n/a": 1, "fail": 1, "pass": 1})

    def test_web_research_probe_is_one_query(self):
        seen = {}

        def fake_http(url, method="GET", headers=None, body=None):
            seen.update(url=url, method=method, body=json.loads(body))
            return 200, ""
        with mock.patch.object(cl, "http", fake_http):
            state, _ = cl.test_web_research({"pluginConfigs": {cl.PLUGIN_KEY: {"options": {"web_research_url": "https://wr.example/mcp"}}}})
        self.assertTrue(state == "pass" and seen["method"] == "POST")
        self.assertEqual(seen["body"]["params"]["name"], "batch_web_search")
        self.assertEqual(len(seen["body"]["params"]["arguments"]["queries"]), 1)

    def test_seat_version_vs_repo(self):
        a, b = self.tmp_path / "a", self.tmp_path / "b"
        for d, v in ((a, "2.5.0"), (b, "2.3.0")):
            (d / "plugins").mkdir(parents=True)
            (d / "plugins" / "installed_plugins.json").write_text(json.dumps({"plugins": {
                cl.PLUGIN_KEY: [{"installPath": "x", "version": v}]}}))
        info = cl.seat_versions({"personal": a, "work": b, "ghost": self.tmp_path / "none"}, "2.5.0")
        self.assertIs(info["seats"]["personal"]["matches_repo"], True)
        self.assertIs(info["seats"]["work"]["matches_repo"], False)
        self.assertIsNone(info["seats"]["ghost"]["version"])
        self.assertIn("work 2.3.0 (differs from repo)", cl.version_line(info))

    def test_output_has_counts_and_versions(self):
        make_config(self.tmp_path, servers())
        out = run(self.tmp_path).stdout
        self.assertTrue("counts: " in out and "versions: repo" in out)

    def test_host_drops_userinfo_keeps_port(self):
        self.assertEqual(cl.host("https://user:pass@wr.example:8443/mcp"), "wr.example:8443")
        self.assertEqual(cl.host("https://tok@wr.example/mcp"), "wr.example")
        self.assertEqual(cl.host(""), "host")

    def test_userinfo_not_in_web_research_reason(self):
        def boom(*a, **k):
            raise OSError("down")
        settings = {"pluginConfigs": {cl.PLUGIN_KEY: {"options": {"web_research_url": "https://user:s3cret@wr.example/mcp"}}}}
        with mock.patch.object(cl, "http", boom):
            state, reason = cl.test_web_research(settings)
        self.assertEqual(state, "fail")
        self.assertIn("wr.example", reason)
        self.assertNotIn("s3cret", reason)

    def test_user_scope_entry_preferred(self):
        def entries(plugin):
            return [{"scope": "project", "installPath": "/nowhere", "version": "1.0.0"},
                    {"scope": "user", "installPath": str(plugin), "version": "2.0.0"}]
        make_config(self.tmp_path, servers(), entries=entries)
        version, found, _, _ = cl.load_seat("work", str(self.tmp_path))
        self.assertEqual(version, "2.0.0")
        self.assertIn("tavily", found)


if __name__ == "__main__":
    unittest.main()
