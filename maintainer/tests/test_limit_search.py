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
                           ("web-research__batch_crawl_urls", {"urls": ["u"] * 6})]:
            self.assertEqual(self.pre(tool, args)["permissionDecision"], "deny", tool)
        for tool, args in CONNECTORS.items():
            self.assertIsNone(self.pre(tool, args), tool)

    def test_oversized_response_is_cut_and_keeps_urls(self):
        self.start()
        for tool, args in CONNECTORS.items():
            text = "x" * 30_000 + " https://example.com/omitted"
            out = self.post(tool, args, [{"type": "text", "text": text}])["updatedToolOutput"][0]["text"]
            self.assertLess(len(out), 20_300, tool)
            self.assertIn("characters omitted", out)
            self.assertIn("https://example.com/omitted", out)

    def test_repeated_call_is_refused(self):
        self.start()
        for tool, args in CONNECTORS.items():
            self.assertIsNone(self.pre(tool, args), tool)
            self.post(tool, args, "result")
            self.assertEqual(self.pre(tool, args)["permissionDecision"], "deny", tool)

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
        for n in range(22):
            out = self.post("exa__web_search_exa", {"query": str(n)}, "x" * 20_000)
            passed += 20_000 if out is None else out["updatedToolOutput"].count("x")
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
        items = [{"id": "1", "title": "Kafka guide"}, {"id": "2", "title": "Private notes"}]
        done = subprocess.run([sys.executable, "-c", code.replace("<TOPIC WORDS>", "kafka streaming")],
                              input=json.dumps(items), capture_output=True, text=True, check=True)
        self.assertIn("Kafka guide", done.stdout)
        self.assertNotIn("Private notes", done.stdout)


if __name__ == "__main__":
    unittest.main()
