import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "plugins" / "learn-toolkit"
HOOK = PLUGIN / "hooks" / "limit-search.py"
PREFIX = "mcp__plugin_learn-toolkit_"

# one search tool of each connector, with arguments inside the limits
CONNECTORS = {
    "tavily__tavily_search": {"query": "q", "max_results": 5},
    "exa__web_search_exa": {"query": "q", "numResults": 5},
    "firecrawl__firecrawl_search": {"query": "q", "limit": 5},
    "web-research__batch_crawl_urls": {"urls": ["https://example.com/a"]},
}


class LimitSearchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = dict(os.environ, TMPDIR=tmp.name)

    def hook(self, event, **data):
        payload = dict(data, hook_event_name=event, session_id="s1")
        done = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload),
                              capture_output=True, text=True, env=self.env, check=True)
        return json.loads(done.stdout)["hookSpecificOutput"] if done.stdout else None

    def start(self):
        self.hook("UserPromptExpansion", command_name="learn-toolkit:learn")

    def pre(self, tool, args):
        return self.hook("PreToolUse", tool_name=PREFIX + tool, tool_input=args)

    def post(self, tool, args, response):
        return self.hook("PostToolUse", tool_name=PREFIX + tool, tool_input=args,
                         tool_response=response)

    def test_nothing_is_limited_outside_a_run(self):
        self.assertIsNone(self.pre("tavily__tavily_search", {"query": "q"}))
        self.assertIsNone(self.post("tavily__tavily_search", {}, "x" * 50_000))

    def test_the_skill_tool_also_starts_a_run(self):
        self.hook("PreToolUse", tool_name="Skill", tool_input={"skill": "learn-toolkit:learn"})
        self.assertEqual(self.pre("tavily__tavily_search", {"query": "q"})["permissionDecision"], "deny")

    def test_oversized_parameters_are_refused_and_never_approved(self):
        self.start()
        for tool, args in [("tavily__tavily_search", {"query": "q", "max_results": 8}),
                           ("tavily__tavily_extract", {"urls": ["u"] * 4}),
                           ("exa__web_search_exa", {"query": "q"}),
                           ("firecrawl__firecrawl_search", {"query": "q", "limit": 10}),
                           ("web-research__batch_crawl_urls", {"urls": ["u"] * 6}),
                           ("web-research__batch_web_search", {"queries": ["q"], "max_results": 8})]:
            self.assertEqual(self.pre(tool, args)["permissionDecision"], "deny", tool)
        for tool, args in CONNECTORS.items():
            self.assertIsNone(self.pre(tool, args), tool)

    def test_oversized_response_is_cut_and_keeps_urls(self):
        self.start()
        for tool, args in CONNECTORS.items():
            if tool.endswith("batch_crawl_urls"):
                continue
            text = "x" * 40_000 + " https://example.com/omitted"
            out = self.post(tool, args, [{"type": "text", "text": text}])["updatedToolOutput"][0]["text"]
            self.assertLess(len(out), 30_300, tool)
            self.assertIn("characters omitted", out)
            self.assertIn("https://example.com/omitted", out)

    def test_a_recorded_size_page_batch_stays_whole(self):
        # Shape and size of a recorded batch_crawl_urls result: JSON with the server's
        # page headers and its closing arguments to continue.
        self.start()
        names = [f"https://example.com/page-{n}" for n in range(1, 4)]
        pages = "".join(f"=== [{n}/3] {url} | chars 0-12,000, start_char=12000 ===\n" + "w " * 6200
                        for n, url in enumerate(names, 1))
        closing = "batch_crawl_urls " + json.dumps(
            {"urls": names, "start_chars": {url: 12000 for url in names}, "max_chars": 12000})
        text = json.dumps({"result": pages + "\nRead the rest in ONE call:\n" + closing})
        self.assertGreater(len(text), 37_000)
        for response in (text, [{"type": "text", "text": text}]):
            out = self.post("web-research__batch_crawl_urls", {"urls": names}, response)
            self.assertIsNone(out)

    def test_a_cut_page_keeps_its_closing_line_and_says_where_to_go_on(self):
        # JSON envelope as recorded: a crawl_url result of 32,207 characters, just over the limit
        closing = "\n\n... [page continues; call crawl_url again with start_char=36000.]"
        text = json.dumps({"result": "w\n" * 2137 + "p" * (30_000 - 4274) + closing})
        self.assertGreater(len(text), 32_000)
        self.start()
        args = {"url": "https://example.com/a", "start_char": 6000}
        for response in (text, [{"type": "text", "text": text}]):
            out = self.post("web-research__crawl_url", args, response)["updatedToolOutput"]
            out = out if isinstance(out, str) else out[0]["text"]
            self.assertTrue(out.endswith(closing))
            self.assertIn("left out", out)
            self.assertIn("ends at character 29,000", out)
            self.assertIn("start_char=35000", out)

    def test_a_cut_stealth_scrape_keeps_its_last_characters(self):
        closing = "\n\n... [output truncated to stay within MCP response limits.]"
        body = "p" * 32_207 + closing
        self.start()
        out = self.post("web-research__stealth_scrape", {"url": "u"}, body)["updatedToolOutput"]
        self.assertTrue(out.endswith(body[-1000:]))
        self.assertTrue(out.startswith(body[:29_000] + "\n[learn-toolkit limit"))
        self.assertIn("ends at character 29,000", out)
        self.assertNotIn("start_char=", out)

    def test_a_cut_page_batch_keeps_its_closing_arguments(self):
        urls = ["https://example.com/a", "https://example.com/b"]
        closing = "\nbatch_crawl_urls " + json.dumps({"urls": urls, "start_chars": {urls[1]: 99000}})
        head = f"=== [1/2] {urls[0]} | chars 0-100 ===\n" + "a" * 100 + "\n\n"
        head += f"=== [2/2] {urls[1]} | chars 40,000-99,000, continues at start_char=99000 ===\n"
        body = head + "b" * (55_300 - len(head) - len(closing)) + closing
        self.start()
        out = self.post("web-research__batch_crawl_urls", {"urls": urls},
                        json.dumps({"result": body}))["updatedToolOutput"]
        self.assertTrue(out.endswith(closing))
        self.assertIn("left out", out)
        self.assertIn(f'start_chars={{"{urls[1]}": {40_000 + 54_000 - len(head)}}}', out)

    def test_repeated_call_is_refused(self):
        self.start()
        for tool, args in CONNECTORS.items():
            self.assertIsNone(self.pre(tool, args), tool)
            self.post(tool, args, "result")
            self.assertEqual(self.pre(tool, args)["permissionDecision"], "deny", tool)

    def test_one_helper_is_not_refused_what_only_another_saw(self):
        self.start()
        call = {"tool_name": PREFIX + "exa__web_search_exa",
                "tool_input": {"query": "q", "numResults": 5}}
        self.hook("PostToolUse", agent_id="a1", tool_response="result", **call)
        self.assertIsNone(self.hook("PreToolUse", agent_id="a2", **call))
        self.assertIsNone(self.hook("PreToolUse", **call))
        self.assertEqual(self.hook("PreToolUse", agent_id="a1", **call)["permissionDecision"], "deny")

    def test_empty_response_passes_unchanged(self):
        self.start()
        for tool, args in CONNECTORS.items():
            for response in ("", [], [{"type": "text", "text": ""}]):
                self.assertIsNone(self.post(tool, args, response), tool)

    def test_run_budgets(self):
        self.start()
        for n in range(40):
            self.assertIsNone(self.pre("exa__web_search_exa", {"query": str(n), "numResults": 5}))
        self.assertIn("40 search calls", self.pre(
            "exa__web_search_exa", {"query": "more", "numResults": 5})["permissionDecisionReason"])
        self.start()
        passed = 0
        for n in range(15):
            out = self.post("exa__web_search_exa", {"query": str(n)}, "x" * 30_000)
            passed += 30_000 if out is None else out["updatedToolOutput"].count("x")
        # the last 1,000 characters are kept even when nothing else fits
        self.assertEqual(passed, 401_000)
        self.assertIn("400000 characters", self.pre(
            "exa__web_search_exa", {"query": "more", "numResults": 5})["permissionDecisionReason"])

    def test_hooks_json_runs_the_script(self):
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]
        for event in ("UserPromptExpansion", "PreToolUse", "PostToolUse"):
            self.assertIn("limit-search.py", json.dumps(hooks[event]), event)


class TroveFilterTest(unittest.TestCase):
    # topic words with what could break or run a shell command
    HOSTILE = 'the kafka streaming and this \'s רמב"ם $(touch ran) `touch ran` "; touch ran; \''

    def shell(self, heading, placeholder, words, items):
        page = (PLUGIN / "skills/learn/references/trove-integration.md").read_text()
        step = page.split(heading)[1]
        command = re.search(r"```bash\n(.*?)\n```", step, re.S).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "items.json").write_text(json.dumps(items))
            Path(tmp, "trove").write_text(f"#!/bin/sh\ncat '{tmp}/items.json'\n")
            Path(tmp, "trove").chmod(0o755)
            env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"])
            done = subprocess.run(["bash", "-c", command.replace(placeholder, words)], cwd=tmp,
                                  env=env, capture_output=True, text=True, check=True)
            self.assertFalse(Path(tmp, "ran").exists())
        return done.stdout.splitlines()

    def test_only_matching_titles_are_printed(self):
        # stop words and parts of words must not match; more matching words come first
        items = [{"id": str(n), "title": "The art of this and that"} for n in range(25)]
        items += [{"id": "a", "title": "Kafka guide"}, {"id": "b", "title": "Kafkaesque tales"},
                  {"id": "c", "title": "Kafka streaming in practice"}]
        lines = self.shell("### Step 1:", "<TOPIC WORDS>", self.HOSTILE, items)
        self.assertEqual(lines[:2], ["c | Kafka streaming in practice", "a | Kafka guide"])
        self.assertIn("2 matching of 28", lines[2])

    def test_the_field_research_check_takes_any_topic(self):
        items = [{"id": "a", "title": "Field Research — Kafka"}, {"id": "b", "title": "Kafka"}]
        lines = self.shell("## Field Research Offer", "<TOPIC>", self.HOSTILE, items)
        self.assertEqual(lines, ["a | Field Research — Kafka"])

    def test_the_plugin_has_no_bare_library_list(self):
        for path in PLUGIN.rglob("*.md"):
            for line in path.read_text().splitlines():
                if "trove items list --json" in line:
                    self.assertIn("| python3", line, path.name)


if __name__ == "__main__":
    unittest.main()
