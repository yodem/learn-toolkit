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
        self.assertEqual(passed, 400_000)
        self.assertIn("400000 characters", self.pre(
            "exa__web_search_exa", {"query": "more", "numResults": 5})["permissionDecisionReason"])

    def test_hooks_json_runs_the_script(self):
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]
        for event in ("UserPromptExpansion", "PreToolUse", "PostToolUse"):
            self.assertIn("limit-search.py", json.dumps(hooks[event]), event)


class TroveFilterTest(unittest.TestCase):
    def test_only_matching_titles_are_printed(self):
        page = (PLUGIN / "skills/learn/references/trove-integration.md").read_text()
        step = page.split("### Step 1:")[1].split("### Step 2:")[0]
        code = re.search(r'python3 -c "\n(.*?)\n"\n```', step, re.S).group(1)
        # stop words and parts of words must not match; more matching words come first
        items = [{"id": str(n), "title": "The art of this and that"} for n in range(25)]
        items += [{"id": "a", "title": "Kafka guide"}, {"id": "b", "title": "Kafkaesque tales"},
                  {"id": "c", "title": "Kafka streaming in practice"}]
        done = subprocess.run(
            [sys.executable, "-c", code.replace("<TOPIC WORDS>", "the kafka streaming and this")],
            input=json.dumps(items), capture_output=True, text=True, check=True)
        lines = done.stdout.splitlines()
        self.assertEqual(lines[:2], ["c | Kafka streaming in practice", "a | Kafka guide"])
        self.assertIn("2 matching of 28", lines[2])


    def test_the_plugin_has_no_bare_library_list(self):
        for path in PLUGIN.rglob("*.md"):
            for line in path.read_text().splitlines():
                if "trove items list --json" in line:
                    self.assertIn("| python3", line, path.name)


if __name__ == "__main__":
    unittest.main()
