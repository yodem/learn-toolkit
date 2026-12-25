"""Tests for maintainer/deferred_check.py, on made-up session rows."""

import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import deferred_check as dc  # noqa: E402


def rows():
    return copy.deepcopy(dc.FIXTURE)


def code(session):
    return dc.verdict(dc.count(session))[0]


class VerdictTest(unittest.TestCase):
    def test_deferred_and_used_passes(self):
        self.assertEqual(code(rows()), 0)

    def test_sent_in_full_fails(self):
        session = rows()
        session[1]["shape"]["tools"].append({"name": dc.TOOL})
        self.assertEqual(code(session), 1)

    def test_full_definition_after_discovery_still_passes(self):
        session = rows()
        session.append({"type": "api-request-shape", "shape": {"tools": [{"name": dc.TOOL}]}})
        self.assertEqual(code(session), 0)

    def test_never_called_fails(self):
        session = rows()[:2] + [{"type": "assistant", "message": {"usage": {"input_tokens": 5}, "content": []}}]
        self.assertEqual(code(session), 1)

    def test_not_offered_is_provider_unavailable(self):
        session = rows()
        session[0]["attachment"]["addedNames"] = []
        self.assertEqual(code(session), 3)

    def test_failed_call_is_provider_unavailable(self):
        session = rows()
        session[3]["message"]["content"][0]["is_error"] = True
        self.assertEqual(code(session), 3)

    def test_unknown_format(self):
        session = [row for row in rows() if row["type"] != "api-request-shape"]
        self.assertEqual(code(session), 2)

    def test_first_request_size(self):
        self.assertEqual(dc.count(rows())["first_request_tokens"], 1000)


class SessionFileTest(unittest.TestCase):
    def test_newest_by_default_and_by_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "p"
            project.mkdir()
            for stamp, name in ((1000, "old"), (2000, "new")):
                path = project / f"{name}.jsonl"
                path.write_text("\n".join(map(json.dumps, rows())) + "\n{partial")
                os.utime(path, (stamp, stamp))
            self.assertEqual(dc.find_session(None, Path(tmp)).stem, "new")
            self.assertEqual(dc.find_session("old", Path(tmp)).stem, "old")
            self.assertIsNone(dc.find_session("absent", Path(tmp)))
            self.assertEqual(code(dc.read_rows(project / "new.jsonl")), 0)

    def test_default_skips_a_newer_session_without_the_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "p"
            project.mkdir()
            one_shot = [{"type": "api-request-shape", "shape": {"tools": []}}]
            for stamp, name, session in ((1000, "real", rows()), (2000, "oneshot", one_shot)):
                path = project / f"{name}.jsonl"
                path.write_text("\n".join(map(json.dumps, session)))
                os.utime(path, (stamp, stamp))
            self.assertEqual(dc.find_session(None, Path(tmp)).stem, "real")

    def test_fixture_flag_prints_counts_and_exits_zero(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(dc.main(["--fixture"]), 0)
        self.assertIn("search_calls 1", out.getvalue())


if __name__ == "__main__":
    unittest.main()
