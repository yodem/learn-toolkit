import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

MAINT = pathlib.Path(__file__).resolve().parents[1]
ROOT = MAINT.parent / "plugins" / "learn-toolkit"
spec = importlib.util.spec_from_file_location("cb", MAINT / "check-backends.py")
cb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cb)
REG = (MAINT / "tests" / "fixtures" / "toolRegistry.ts").read_text(encoding="utf-8")


class Registry(unittest.TestCase):
    def test_parses_deprecated_and_current(self):
        current, deprecated = cb.parse_exa_registry(REG)
        self.assertIn("web_search_exa", current)
        self.assertIn("agent_run", current)
        self.assertIn("get_code_context_exa", deprecated)
        self.assertNotIn("web_fetch_exa", deprecated)


class Plugin(unittest.TestCase):
    def test_used_exa_tools_from_mcp_json(self):
        used = cb.used_exa_tools(ROOT / ".mcp.json")
        self.assertEqual(used, {"web_search_exa", "web_fetch_exa", "web_search_advanced_exa", "agent_run"})


class Compare(unittest.TestCase):
    def test_deprecated_use_is_breaking(self):
        findings = cb.compare_exa({"get_code_context_exa"}, {"web_search_exa"}, {"get_code_context_exa"})
        self.assertEqual(findings[0]["severity"], "breaking")

    def test_changed_live_tool_list_is_breaking(self):
        findings = cb.compare_live_exa({"web_search_exa"}, {"web_search_exa", "new_tool"})
        self.assertEqual(findings[0]["severity"], "breaking")

    def test_new_upstream_tool_is_info(self):
        findings = cb.compare_exa({"web_search_exa"}, {"web_search_exa", "brand_new_exa"}, set())
        self.assertEqual([item["severity"] for item in findings], ["info"])

    def test_version_change_is_info(self):
        findings = cb.compare_versions({"tavily-cli": "0.1.8"}, {"tavily-cli": "0.1.9"})
        self.assertEqual(findings[0]["severity"], "info")


class ExitCodes(unittest.TestCase):
    def test_probe_error_exit3(self):
        def down(url, headers=None, body=None):
            raise OSError("network down")
        report = cb.run(fetch=down, offline=False)
        self.assertEqual(cb.exit_code(report), 3)

    def test_clean_offline_exit0(self):
        report = cb.run(fetch=None, offline=True)
        self.assertEqual(cb.exit_code(report), 0, json.dumps(report, indent=1))


class NoSecrets(unittest.TestCase):
    def test_script_never_reads_api_keys(self):
        src = (MAINT / "check-backends.py").read_text(encoding="utf-8")
        self.assertNotIn("API_KEY", src)


class LintShell(unittest.TestCase):
    def test_lint_detects_prefix_when_rg_is_absent_from_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = pathlib.Path(temp_dir)
            plugin = temp / "plugin"
            shutil.copytree(ROOT, plugin)
            skill = plugin / "skills" / "learn" / "SKILL.md"
            with skill.open("a", encoding="utf-8") as stream:
                stream.write("\nInjected test prefix: mcp__exa__web_search_exa\n")

            bin_dir = temp / "bin"
            bin_dir.mkdir()
            for command in ("python3", "grep", "dirname", "basename"):
                executable = shutil.which(command)
                self.assertIsNotNone(executable, f"test host needs {command}")
                (bin_dir / command).symlink_to(executable)

            env = os.environ.copy()
            env["PATH"] = str(bin_dir)
            result = subprocess.run(
                ["/bin/bash", str(plugin / "scripts" / "lint-skill.sh")],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("FAIL: no-hardcoded-mcp-prefix", result.stdout)
            self.assertIsNone(shutil.which("rg", path=env["PATH"]))


class ReviewFixes(unittest.TestCase):
    def test_registry_parser_tolerates_reformatting(self):
        ts = 'export const R = {\n    web_search_v2_exa: {\n      group: "search",\n      name: "Web Search",\n    },\n    old_exa: {\n      name: "Old (Deprecated)",\n    },\n};\n'
        current, deprecated = cb.parse_exa_registry(ts)
        self.assertEqual(current, {"web_search_v2_exa"})
        self.assertEqual(deprecated, {"old_exa"})

    def test_unrecognised_registry_is_probe_error(self):
        def fetch(url, headers=None, body=None):
            return 200, "nothing parseable here", {}
        self.assertEqual(cb.exit_code(cb.run(fetch=fetch, offline=False)), 3)

    def test_malformed_snapshot_is_probe_error(self):
        original = cb.SNAPSHOT
        with tempfile.TemporaryDirectory() as temp_dir:
            bad = pathlib.Path(temp_dir) / "snap.json"
            bad.write_text("{ not json", encoding="utf-8")
            cb.SNAPSHOT = bad
            try:
                self.assertEqual(cb.exit_code(cb.run(fetch=None, offline=True)), 3)
            finally:
                cb.SNAPSHOT = original

    def test_lint_flags_deprecated_category_without_tool_name(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin = pathlib.Path(temp_dir) / "plugin"
            shutil.copytree(ROOT, plugin)
            tech = plugin / "skills" / "learn" / "references" / "domains" / "tech.md"
            with tech.open("a", encoding="utf-8") as stream:
                stream.write('\nSearch with "category": "github" for repos.\n')
            result = subprocess.run(["/bin/bash", str(plugin / "scripts" / "lint-skill.sh")],
                                    capture_output=True, text=True, check=False)
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("deprecated Exa category `github`", result.stdout)

    def _lint_with(self, extra):
        with tempfile.TemporaryDirectory() as temp_dir:
            plugin = pathlib.Path(temp_dir) / "plugin"
            shutil.copytree(ROOT, plugin)
            tech = plugin / "skills" / "learn" / "references" / "domains" / "tech.md"
            with tech.open("a", encoding="utf-8") as stream:
                stream.write("\n" + extra + "\n")
            return subprocess.run(["/bin/bash", str(plugin / "scripts" / "lint-skill.sh")],
                                  capture_output=True, text=True, check=False)

    def test_lint_flags_removed_exa_options(self):
        for extra, name in (('Search with `category: "publication"`.', "category"),
                            ('Search with "category": "personal site".', "category"),
                            ("Set category=news on the call.", "category"),
                            ("Pass the `category` argument.", "category"),
                            ("Set `subpages: 3` on the call.", "subpages"),
                            ('Set subpageTarget to "docs".', "subpageTarget"),
                            ("Add `additionalQueries` for variants.", "additionalQueries")):
            with self.subTest(extra=extra):
                result = self._lint_with(extra)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(f"removed Exa option `{name}`", result.stdout)

    def test_lint_flags_retired_category_forms_the_old_rule_misses(self):
        for extra in ('Use `category`: "github" for repos.',
                      "Set category: `pdf` for papers.",
                      'Set category: "pdfs" for papers.'):
            with self.subTest(extra=extra):
                result = self._lint_with(extra)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("removed Exa option `category`", result.stdout)

    def test_lint_reports_retired_category_once(self):
        result = self._lint_with('Search with category: "github" for repos.')
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.stdout.count("FAIL:"), 1, result.stdout)
        self.assertIn("deprecated Exa category `github`", result.stdout)

    def test_lint_allows_prohibitions_and_other_categories(self):
        result = self._lint_with("Never pass `category`, `subpages`, `subpageTarget` or `additionalQueries`.\n\n"
                                 "Call `batch_web_search` with `categories: it`.\n\ncategories=general")
        self.assertEqual(result.returncode, 0, result.stdout)


class ExaParams(unittest.TestCase):
    """The options the skill passes, compared with the live tools/list input schemas."""

    @staticmethod
    def _run(edit=lambda tools: None):
        tools = [{"name": name, "inputSchema": {"properties": {option: {} for option in options}}}
                 for name, options in cb.EXA_PARAMS.items()]
        edit(tools)

        def fetch(url, headers=None, body=None):
            if url == cb.EXA_REGISTRY:
                return 200, REG, {}
            if body:
                request = json.loads(body)
                listed = tools if "mcp.exa.ai" in url else [{"name": "tavily_search"}, {"name": "tavily_extract"}]
                result = {"tools": listed} if request["method"] == "tools/list" else {}
                return 200, json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), {}
            for package_url, path in cb.PACKAGES.values():
                if url == package_url:
                    value = "1.0.0"
                    for key in reversed(path):
                        value = {key: value}
                    return 200, json.dumps(value), {}
            return 200, "", {}

        return cb.run(fetch=fetch)

    @staticmethod
    def _params(report):
        return [item for item in report["findings"] if item["check"] == "exa-params"]

    def test_all_options_present_gives_no_finding(self):
        report = self._run()
        self.assertNotEqual(cb.exit_code(report), 3, report["findings"])
        self.assertEqual(self._params(report), [])

    def test_removed_option_is_breaking(self):
        def drop(tools):
            next(t for t in tools if t["name"] == "web_search_advanced_exa")["inputSchema"]["properties"].pop("type")
        report = self._run(drop)
        findings = self._params(report)
        self.assertEqual([item["severity"] for item in findings], ["breaking"])
        self.assertIn("web_search_advanced_exa", findings[0]["detail"])
        self.assertIn("`type`", findings[0]["detail"])
        self.assertEqual(cb.exit_code(report), 1)

    def test_missing_schema_is_probe_error(self):
        def strip(tools):
            del tools[0]["inputSchema"]
        report = self._run(strip)
        self.assertEqual(cb.exit_code(report), 3, report["findings"])
        self.assertIn("inputSchema", report["findings"][0]["detail"])

    def test_every_listed_option_is_in_the_reference_docs(self):
        references = ROOT / "skills" / "learn" / "references"
        docs = "\n".join(path.read_text(encoding="utf-8") for path in sorted(references.rglob("*.md")))
        for tool, options in cb.EXA_PARAMS.items():
            for option in options:
                with self.subTest(tool=tool, option=option):
                    self.assertRegex(docs, rf"(?<![A-Za-z]){option}(?![A-Za-z])")


class FindingIdTests(unittest.TestCase):
    """Every finding has a stable id and a kind, as the drift pipeline's report contract asks."""

    SNAPSHOT = {"versions": {name: "0.9.0" for name in cb.PACKAGES}, "exa_known_tools": [], "tavily_tools": ["tavily_search", "tavily_extract"],
                "doc_links": {"exa": ["https://exa.ai/docs/gone.md"], "tavily": ["https://docs.tavily.com/gone.md"]}}

    def _run(self, version="1.0.0", pages=("https://exa.ai/docs/new.md",), break_things=True, fail=None):
        advanced = "web_search_advanced_exa"
        tools = [{"name": name, "inputSchema": {"properties": {option: {} for option in options
                                                              if not (break_things and option == "type")}}}
                 for name, options in cb.EXA_PARAMS.items()]
        if break_things:
            tools.append({"name": "surprise_exa"})
        tavily = ["tavily_search", "tavily_new"] + ([] if break_things else ["tavily_extract"])
        registry = "".join(f'  {name}: {{\n    name: "Tool",\n  }},\n'
                           for name in (advanced, "web_search_exa", "agent_run", "brand_new_exa"))

        def fetch(url, headers=None, body=None):
            if fail:
                raise OSError(fail)
            if url == cb.EXA_REGISTRY:
                return 200, registry, {}
            if body:
                request = json.loads(body)
                listed = tools if "mcp.exa.ai" in url else [{"name": name} for name in tavily]
                result = {"tools": listed} if request["method"] == "tools/list" else {}
                return 200, json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), {}
            for package_url, path in cb.PACKAGES.values():
                if url == package_url:
                    value = version
                    for key in reversed(path):
                        value = {key: value}
                    return 200, json.dumps(value), {}
            links = pages if url == cb.DOC_INDEXES["exa"] else ("https://docs.tavily.com/new.md",)
            return 200, "\n".join(f"[page]({link})" for link in links), {}

        original = cb.SNAPSHOT
        with tempfile.TemporaryDirectory() as temp_dir:
            cb.SNAPSHOT = pathlib.Path(temp_dir) / "snap.json"
            cb.SNAPSHOT.write_text(json.dumps(self.SNAPSHOT), encoding="utf-8")
            try:
                return cb.run(fetch=fetch)
            finally:
                cb.SNAPSHOT = original

    def _assert_contract(self, report):
        self.assertEqual(set(report), {"status", "findings", "snapshot"})
        ids = [f.get("id") for f in report["findings"]]
        self.assertEqual(len(ids), len(set(ids)), ids)
        for f in report["findings"]:
            self.assertLessEqual(set(f), {"id", "severity", "kind", "detail", "check", "old", "new"}, f)
            self.assertRegex(f.get("id") or "", r"^[A-Za-z0-9._:/@-]{1,120}\Z")
            self.assertIn(f.get("kind"), ("version", "docs-page", "tool", "break"), f)
            self.assertIn(f["severity"], ("info", "breaking"))
            self.assertEqual(f["kind"] == "break", f["severity"] == "breaking", f)
            self.assertTrue(0 < len(f["detail"]) < 2000 and f["detail"].isprintable(), f)
            self.assertIn("check", f)

    @staticmethod
    def _by_id(report):
        return {f["id"]: f for f in report["findings"]}

    def test_every_kind_has_its_id(self):
        report = self._run()
        self._assert_contract(report)
        self.assertEqual(report["status"], "breaking", report)
        self.assertIn("snapshot", report)
        expected = {f"version:{name}": "version" for name in cb.PACKAGES}
        expected.update({f"docs-page:{site}:{change}": "docs-page"
                         for site in ("exa", "tavily") for change in ("added", "removed")})
        expected.update({"tool:exa:brand_new_exa": "tool", "tool:tavily:tavily_new": "tool",
                         "break:exa:tool:web_fetch_exa": "break", "break:tavily:tool:tavily_extract": "break",
                         "break:exa:option:web_search_advanced_exa:type": "break",
                         "break:exa:live-list": "break"})
        self.assertEqual({key: f["kind"] for key, f in self._by_id(report).items()}, expected)

    def test_lint_failure_has_an_id(self):
        original = cb.ROOT
        with tempfile.TemporaryDirectory() as temp_dir:
            cb.ROOT = pathlib.Path(temp_dir)
            try:
                report = cb.run(fetch=None, offline=True)
            finally:
                cb.ROOT = original
        self._assert_contract(report)
        self.assertEqual(list(self._by_id(report)), ["break:lint"])

    def test_ids_stay_and_values_change(self):
        first, second = self._by_id(self._run("1.0.0")), self._by_id(self._run("2.0.0"))
        self.assertEqual(set(first), set(second))
        one, two = first["version:exa-py"], second["version:exa-py"]
        self.assertEqual((one["old"], one["new"], two["new"]), ("0.9.0", "1.0.0", "2.0.0"))

    def test_docs_detail_names_the_site(self):
        findings = self._by_id(self._run())
        self.assertIn("Exa", findings["docs-page:exa:added"]["detail"])
        self.assertIn("Tavily", findings["docs-page:tavily:removed"]["detail"])

    def test_long_page_list_is_shortened_and_still_tells_sets_apart(self):
        pages = [f"https://exa.ai/docs/{number:03}-{'x' * 150}.md" for number in range(60)]
        first = self._run(pages=pages)
        second = self._run(pages=pages[:-1] + ["https://exa.ai/docs/zzz.md"])
        self._assert_contract(first)
        self._assert_contract(second)
        one = self._by_id(first)["docs-page:exa:added"]["detail"]
        two = self._by_id(second)["docs-page:exa:added"]["detail"]
        self.assertIn("(60)", one)
        self.assertIn("more", one)
        self.assertNotEqual(one, two)

    def test_live_list_detail_names_both_sides(self):
        one = cb.compare_live_exa(["b_exa", "a_exa", "same"], ["same", "z_exa", "y_exa"])[0]
        self.assertEqual(one["id"], "break:exa:live-list")
        self.assertRegex(one["detail"], r"configured and not live \(2\): a_exa, b_exa \[.*live and not configured \(2\): y_exa, z_exa \[")
        two = cb.compare_live_exa(["b_exa", "a_exa", "same"], ["same", "z_exa", "x_exa"])[0]
        self.assertNotEqual(one["detail"], two["detail"])

    def test_long_live_list_is_shortened_and_still_tells_sets_apart(self):
        configured = [f"c{number:03}_{'x' * 100}" for number in range(60)]
        live = [f"l{number:03}_{'x' * 100}" for number in range(60)]
        one = cb.compare_live_exa(configured, live)[0]["detail"]
        two = cb.compare_live_exa(configured, live[:-1] + ["zzz"])[0]["detail"]
        self.assertLess(len(one), 1999)
        self.assertTrue(one.endswith("]"), one)
        self.assertIn("live and not configured (60)", one)
        self.assertNotEqual(one, two)

    def test_long_version_values_still_tell_changes_apart(self):
        head = "1" * 2500
        for old, one, two in ((head, "2" * 100 + "a", "2" * 100 + "b"), ("1.0", head + "a", head + "b")):
            first = cb.compare_versions({"exa-py": old}, {"exa-py": one})[0]
            second = cb.compare_versions({"exa-py": old}, {"exa-py": two})[0]
            self.assertNotEqual(first["detail"], second["detail"])
            self.assertRegex(first["detail"], r" \[full [0-9a-f]{12}\]$")
        changed_old = cb.compare_versions({"exa-py": head + "a"}, {"exa-py": "2.0"})[0]
        other_old = cb.compare_versions({"exa-py": head + "b"}, {"exa-py": "2.0"})[0]
        self.assertNotEqual(changed_old["detail"], other_old["detail"])
        self.assertEqual(cb.compare_versions({"exa-py": "1.0"}, {"exa-py": "2.0"})[0]["detail"], "exa-py: 1.0 → 2.0")

    def test_error_report_is_valid_and_exits_3(self):
        report = self._run(fail="network\n\x1bdown " + "x" * 5000)
        self._assert_contract(report)
        self.assertEqual((report["status"], cb.exit_code(report)), ("error", 3))
        self.assertEqual(list(self._by_id(report)), ["break:probe"])

class CiGate(unittest.TestCase):
    """The script of the `gate` job in ci.yml, run with planted job results."""

    ACTIONS = ("opened", "synchronize", "reopened", "edited", "labeled", "unlabeled")
    LABEL_SKIPS = ("opened", "labeled", "unlabeled")  # the label job's own `if` skips these
    JOBS = ("ci", "test-integrity-label", "test-integrity-list", "test-integrity")

    @classmethod
    def setUpClass(cls):
        text = (MAINT.parent / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        job = text.split("\n  gate:\n", 1)[1]
        env_block, run_block = job.split("        env:\n", 1)[1].split("        run: |\n", 1)
        cls.env = dict(line.strip().split(": ", 1) for line in env_block.splitlines())
        lines = []
        for line in run_block.splitlines():
            if line and not line.startswith(" " * 10):
                break
            lines.append(line[10:])
        cls.script = "\n".join(lines)

    def _gate(self, event, action, **results):
        planted = {"github.event_name": event, "github.event.action": action}
        planted.update({f"needs.{job}.result": results.get(job, "success") for job in self.JOBS})
        env = {"PATH": os.environ["PATH"]}
        env.update({key: planted[value.strip("${} ")] for key, value in self.env.items()})
        return subprocess.run(["bash", "-c", self.script], capture_output=True, text=True, env=env).returncode

    def _events(self):
        return [("push", "")] + [("pull_request", action) for action in self.ACTIONS]

    def test_script_has_no_interpolation(self):
        self.assertNotIn("${{", self.script)

    def test_all_success_passes(self):
        for event, action in self._events():
            with self.subTest(event=event, action=action):
                self.assertEqual(self._gate(event, action), 0)

    def test_label_skip_only_where_its_condition_skips(self):
        for event, action in self._events():
            with self.subTest(event=event, action=action):
                expected = 0 if event == "push" or action in self.LABEL_SKIPS else 1
                self.assertEqual(self._gate(event, action, **{"test-integrity-label": "skipped"}), expected)

    def test_other_skips_only_on_push(self):
        for event, action in self._events():
            for job in ("test-integrity-list", "test-integrity"):
                with self.subTest(event=event, action=action, job=job):
                    self.assertEqual(self._gate(event, action, **{job: "skipped"}), 0 if event == "push" else 1)
            with self.subTest(event=event, action=action, job="ci"):
                self.assertEqual(self._gate(event, action, ci="skipped"), 1)

    def test_failed_cancelled_or_empty_never_passes(self):
        for event, action in self._events():
            for job in self.JOBS:
                for result in ("failure", "cancelled", ""):
                    with self.subTest(event=event, action=action, job=job, result=result):
                        self.assertEqual(self._gate(event, action, **{job: result}), 1)

    def test_unknown_event_or_action_accepts_no_skip(self):
        for event, action in (("workflow_dispatch", ""), ("workflow_dispatch", "opened"), ("", ""),
                              ("pull_request", ""), ("pull_request", "closed"), ("pull_request", "open")):
            for job in self.JOBS:
                with self.subTest(event=event, action=action, job=job):
                    self.assertEqual(self._gate(event, action, **{job: "skipped"}), 1)


if __name__ == "__main__":
    unittest.main()
