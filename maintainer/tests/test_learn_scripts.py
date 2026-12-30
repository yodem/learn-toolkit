"""The scripts of /learn: state, link check, probe, and the hook that shares the check."""
import datetime
import http.server
import importlib.util
import ipaddress
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[2] / "plugins" / "learn-toolkit"
SKILL = PLUGIN / "skills" / "learn"
SCRIPTS = SKILL / "scripts"
FIXTURES = Path(__file__).parent / "fixtures" / "learn"
SUBJECT = "Kafka Event Streaming"
SLUG = "kafka-event-streaming"


def module(name):
    sys.path.insert(0, str(SCRIPTS))
    try:
        spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
        loaded = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(loaded)
        return loaded
    finally:
        sys.path.remove(str(SCRIPTS))


check_links = module("check_links")
probe = module("probe")
SUMMARY = (FIXTURES / "research-summary.md").read_text(encoding="utf-8")
DIGESTS = json.loads((FIXTURES / "digests.json").read_text(encoding="utf-8"))


class Run(unittest.TestCase):
    """One /learn run in its own home; every command is a new process, as in a real session."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.states = self.home / "state"
        self.states.mkdir()
        self.env = dict(os.environ, HOME=tmp.name, LEARN_STATE_DIR=str(self.states))
        self.folder = self.home / "dev/learn-research" / f"learn-{SLUG}"
        self.file = self.states / f"learn-workflow-state-{SLUG}.json"
        self.env.pop("XDG_CONFIG_HOME", None)
        self.config = self.home / ".config/learn-toolkit/config.json"
        self.folder.parent.mkdir(parents=True)
        self.config.parent.mkdir(parents=True)
        self.config.write_text(json.dumps({"research_root": str(self.folder.parent)}))

    def state(self, *args, stdin="", ok=True):
        done = subprocess.run([sys.executable, str(SCRIPTS / "state.py"), *args], input=stdin,
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(done.returncode == 0, ok, done.stdout + done.stderr)
        return done.stdout if ok else done.stderr

    def init(self, *flags, subject=SUBJECT):
        return json.loads(self.state("init", "--domain", "tech", *flags, stdin=subject))

    def write_legacy(self):
        text = (FIXTURES / "state-2.5.2.json").read_text().replace("@HOME@", str(self.home))
        self.file.write_text(text)
        return text

    def checks(self, **changes):
        checks = {"summary": check_links.fingerprint(self.folder), "structure": [],
                  "links": [{"url": "https://docs.example.com/log", "status": "ok", "reason": "200"}],
                  "claims": [{"n": 1, "claim": "c", "url": "u", "verdict": "supported", "quote": "q"}],
                  "unsupported": []}
        check_links.write_checks(self.folder, dict(checks, **changes))

    def finish_phase(self, phase):
        """Write what a phase leaves on disk."""
        if phase == "1":
            shutil.copy(FIXTURES / "digests.json", self.folder)
        elif phase == "2":
            shutil.copy(FIXTURES / "research-summary.md", self.folder)
        elif phase == "2.5":
            (self.folder / "README.md").write_text("# Kafka\n")
            (self.folder / "sources/01-primary.md").write_text("source\n")
        elif phase == "2.6":
            self.checks()
        elif phase == "6":
            (self.folder / "learning-page.html").write_text("<h2>Basics</h2>")
        elif phase == "7":
            self.state("index", SLUG)


class PhasesTest(Run):
    def test_interruption_and_continuation_at_every_phase(self):
        self.assertEqual(self.init("--deep", "low")["next"], "1")
        for phase, following in (("1", "1b"), ("1b", "2"), ("2", "2.5"), ("2.5", "2.6"), ("2.6", "3-5"),
                                 ("3-5", "6"), ("6", "7"), ("7", "finish")):
            with self.subTest(phase=phase):
                before = self.file.read_bytes()
                if phase not in ("1b", "3-5"):  # stopped before the phase left its file
                    self.state("done", SLUG, phase, ok=False)
                    self.assertEqual(self.file.read_bytes(), before)
                again = self.init("--deep", "low")
                self.assertTrue(again["resumed"])
                self.assertEqual(again["next"], phase)
                self.finish_phase(phase)  # stopped between the file and its record
                self.assertEqual(self.init()["next"], phase)
                self.state("done", SLUG, phase)
                self.assertEqual(json.loads(self.state("status", SLUG))["next"], following)
        self.assertIn("COMPLETE", self.state("finish", SLUG))
        self.assertFalse(self.init()["resumed"])  # a finished run starts anew

    def test_no_phase_overtakes_another(self):
        self.init()
        self.assertIn("phase 1 comes first", self.state("done", SLUG, "2", ok=False))
        self.state("done", SLUG, "2", "--skipped", "no time", ok=False)
        self.assertIn("is not recorded", self.state("finish", SLUG, ok=False))

    def test_flags_settle_the_optional_phases(self):
        phases = self.init("--no-notebook")["phases"]
        self.assertTrue(phases["1b"].startswith("skipped"))
        self.assertTrue(phases["3-5"].startswith("skipped"))
        self.assertNotIn("1b", self.init("--gemini", "1", subject="Other")["phases"])

    def test_few_sources_need_a_reason_and_none_never_passes(self):
        self.init()
        (self.folder / "digests.json").write_text(json.dumps(DIGESTS[:2]))
        self.assertIn("recovery round", self.state("done", SLUG, "1", ok=False))
        self.state("done", SLUG, "1", "--degraded", "narrow subject")
        (self.folder / "digests.json").write_text("[]")
        self.assertIn("no source", self.state("done", SLUG, "1", "--degraded", "x", ok=False))
        (self.folder / "digests.json").write_text('["text"]')
        self.state("done", SLUG, "1", ok=False)

    def test_finish_sees_a_summary_that_changed_after_the_check(self):
        self.init("--no-notebook")
        for phase in ("1", "2", "2.5", "2.6", "6", "7"):
            self.finish_phase(phase)
            self.state("done", SLUG, phase)
        with open(self.folder / "research-summary.md", "a") as out:
            out.write("\nMore.\n")
        self.assertIn("changed after the check", self.state("finish", SLUG, ok=False))


class NewRunTest(Run):
    def whole_run(self):
        for phase in ("1", "2", "2.5", "2.6", "6", "7"):
            self.finish_phase(phase)
            self.state("done", SLUG, phase)
        self.state("finish", SLUG)

    def test_a_finished_subject_starts_anew_and_keeps_the_old_folder(self):
        self.init("--no-notebook")
        self.whole_run()
        self.state("index", SLUG, "--book", "book-1")
        again = self.init("--no-notebook")
        self.assertEqual((again["resumed"], again["next"]), (False, "1"))
        old = Path(again["old_folder"])
        self.assertNotEqual(old, self.folder)
        self.assertEqual((old / "research-summary.md").read_text(encoding="utf-8"), SUMMARY)
        self.assertEqual([p.name for p in self.folder.iterdir()], ["sources"])
        for phase in ("1", "2", "2.5", "2.6", "6", "7"):  # nothing old counts as done
            self.state("done", SLUG, phase, ok=False)
            self.finish_phase(phase)
            self.state("done", SLUG, phase)
        rows = [line.split("\t") for line in (self.folder.parent / "INDEX.tsv").read_text().splitlines()[1:]]
        self.assertEqual([(row[0], row[2]) for row in rows], [(old.name, "book-1"), (self.folder.name, "local only")])
        self.state("finish", SLUG)
        third = Path(self.init("--no-notebook")["old_folder"])  # twice on one day
        self.assertNotEqual(third, old)
        self.assertTrue(old.is_dir() and third.is_dir())

    def test_a_folder_without_a_state_file_is_set_aside_too(self):
        self.init()
        self.finish_phase("1")
        self.file.unlink()
        found = self.init()
        self.assertFalse(found["resumed"])
        self.assertTrue(Path(found["old_folder"], "digests.json").is_file())
        self.assertFalse((self.folder / "digests.json").exists())

    def test_other_flags_are_refused_and_new_starts_anew(self):
        self.init("--no-notebook")
        self.finish_phase("1")
        before = self.file.read_bytes()
        for flags, named in ((("--deep", "high"), "--deep"), (("--language", "he"), "--language"),
                             (("--gemini", "2"), "--gemini"), (("--domain", "judaism"), "--domain")):
            with self.subTest(flags):
                told = self.state("init", "--domain", "tech", *flags, stdin=SUBJECT, ok=False)
                self.assertIn(named, told)
                self.assertIn("--new", told)
                self.assertEqual(self.file.read_bytes(), before)
        self.assertTrue((self.folder / "digests.json").is_file())
        found = self.init("--deep", "high", "--new")
        self.assertEqual((found["resumed"], found["options"]["deep"]), (False, "high"))
        self.assertNotIn("1b", found["phases"])
        self.assertTrue(Path(found["old_folder"], "digests.json").is_file())
        self.assertIn("--no-notebook", self.state("init", "--domain", "tech", "--no-notebook", stdin=SUBJECT, ok=False))

    def test_flags_left_out_are_named(self):
        self.init("--deep", "low", "--language", "he")
        self.assertEqual(self.init("--deep", "low", "--language", "he")["kept_flags"], [])
        self.assertEqual(self.init()["kept_flags"], ["--deep low", "--language he"])

    def test_a_finished_run_of_2_5_2_is_finished(self):
        self.write_legacy()
        before = self.file.read_bytes()
        self.folder.mkdir(parents=True)
        shutil.copy(FIXTURES / "research-summary.md", self.folder)
        written = datetime.date.fromtimestamp(self.file.stat().st_mtime)
        table = self.folder.parent / "INDEX.tsv"
        row = f"{self.folder.name}\t%s\tbook-7\n"
        for days, finished in ((-1, False), (0, True), (1, True)):  # 2.5.2 wrote its row last, after the state
            with self.subTest(days=days):
                table.write_text(row % "2026-01-01" + row % (written + datetime.timedelta(days)))
                self.assertEqual("(finished)" in self.state("status"), finished)
                self.assertEqual(json.loads(self.state("status", SLUG))["next"], "(finished)" if finished else "0")
                self.assertEqual(self.file.read_bytes(), before)
        again = self.init("--deep", "low")
        self.assertEqual((again["resumed"], again["next"]), (False, "1"))
        self.assertTrue(Path(again["old_folder"], "research-summary.md").is_file())
        self.assertEqual(Path(f"{self.file}.orig").read_bytes(), before)
        self.assertTrue(self.init("--deep", "low")["resumed"])  # the new run is not finished

    def test_an_old_file_keeps_its_domain(self):
        self.write_legacy()
        self.assertIn("--domain", self.state("init", "--domain", "judaism", stdin=SUBJECT, ok=False))


class StateFileTest(Run):
    def test_reads_the_old_file_and_keeps_the_original(self):
        text = self.write_legacy()
        self.state("status", SLUG)
        self.assertEqual(self.file.read_text(), text)  # reading changes nothing
        found = self.init()
        self.assertTrue(found["resumed"])
        self.assertEqual(found["next"], "1")
        state = json.loads(self.file.read_text())
        self.assertEqual(state["trove"], {"read_ids": ["b1"], "write_id": "book-7"})
        self.assertNotIn("candlekeep", state)
        self.assertEqual((state["total_sources"], state["notebooks"][0]["id"]), (13, "nb-1"))
        original = Path(f"{self.file}.orig")
        self.assertEqual(original.read_text(), text)
        self.state("set", SLUG, stdin='{"total_sources": 14}')
        self.assertEqual(original.read_text(), text)

    def test_round_trip_through_the_rollback(self):
        old = json.loads(self.write_legacy())
        self.init()
        self.state("rollback", SLUG)
        back = json.loads(self.file.read_text())
        self.assertEqual({key: back[key] for key in old}, old)
        self.assertNotIn("trove", back)
        self.state("set", SLUG, stdin="{}")
        self.assertEqual(json.loads(self.file.read_text())["trove"], old["candlekeep"])

    def test_an_empty_value_never_replaces_a_filled_one(self):
        self.write_legacy()
        out = self.state("set", SLUG, stdin='{"notebooks": [], "total_sources": 0, "deep_run_id": "", '
                                            '"candlekeep": {"write_id": null}, "gemini_research": [{"n": 1}]}')
        self.assertIn("kept", out)
        state = json.loads(self.file.read_text())
        self.assertEqual((len(state["notebooks"]), state["total_sources"], state["deep_run_id"]), (1, 13, "run-9"))
        self.assertEqual(state["trove"]["write_id"], "book-7")
        self.assertEqual(state["gemini_research"], [{"n": 1}])

    def test_a_patch_from_a_file(self):
        self.init()
        patch = self.folder / "patch.json"
        patch.write_text('{"total_sources": 3}')
        self.state("set", SLUG, str(patch))
        self.assertEqual(json.loads(self.file.read_text())["total_sources"], 3)

    def test_a_wrong_patch_leaves_the_file_alone(self):
        self.init()
        before = self.file.read_bytes()
        for patch in ('{"phases": {"7": "done"}}', '{"total_sources": "many"}', "[]", "{", '{"trove": 3}'):
            self.state("set", SLUG, stdin=patch, ok=False)
            self.assertEqual(self.file.read_bytes(), before)

    def test_a_broken_file_is_set_aside(self):
        self.file.write_text("{oops")
        self.assertFalse(self.init()["resumed"])
        self.assertEqual(Path(f"{self.file}.broken").read_text(), "{oops")

    def test_subjects(self):
        self.assertEqual(self.init(subject='The "AI" $(id) `x` it\'s\n')["slug"], "the-ai-id-x-its")
        self.assertEqual(self.init(subject="הלכות שבת")["slug"], "הלכות-שבת")
        self.assertNotEqual(self.init(subject="C")["slug"], self.init(subject="C++")["slug"])
        self.state("init", "--domain", "tech", stdin="???", ok=False)

    def test_index_has_one_row_for_each_folder(self):
        self.init()
        table = self.folder.parent / "INDEX.tsv"
        table.write_text("folder\tdate\ttrove_id\nlearn-other\t2026-01-01\tb0\n")
        self.state("index", SLUG)
        self.state("index", SLUG, "--book", "book-9")
        self.state("index", SLUG)
        rows = [line.split("\t") for line in table.read_text().splitlines()]
        self.assertEqual([row[0] for row in rows], ["folder", "learn-other", f"learn-{SLUG}"])
        self.assertEqual(rows[2][2], "book-9")
        self.assertEqual((self.folder / "trove-book-id.txt").read_text(), "book-9\n")


class FolderChoiceTest(Run):
    """Where research is kept: asked once, saved, and never made without a choice."""

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.home / ".config")
        shutil.rmtree(self.home / "dev")
        self.earlier = self.folder.parent
        self.notes = self.home / "my notes"

    def everything(self):
        return {str(p.relative_to(self.home)): p.read_bytes() if p.is_file() else None
                for p in self.home.rglob("*")}

    def root(self, *args):
        return json.loads(self.state("root", *args))

    def saved(self):
        return json.loads(self.config.read_text(encoding="utf-8"))["research_root"]

    def old_research(self):
        self.folder.mkdir(parents=True)
        (self.folder / "research-summary.md").write_text("old\n")

    def test_no_choice_changes_nothing(self):
        suggested = str(self.home / "Documents/learn-research")
        nothing = {"folder": None, "missing": None, "earlier": None, "suggested": suggested}
        self.assertEqual(self.root(), nothing)
        self.old_research()
        self.file.write_text("{oops")
        before = self.everything()
        self.assertEqual(self.root(), dict(nothing, earlier=str(self.earlier)))
        self.assertIn("root --set", self.state("init", "--domain", "tech", stdin=SUBJECT, ok=False))
        self.assertIn("root --set", self.state("init", "--domain", "tech", "--new", stdin="Other", ok=False))
        self.assertEqual(self.everything(), before)

    def test_set_expands_the_home_and_takes_spaces(self):
        found = self.root("--set", "~/my notes")
        self.assertEqual((found["folder"], found["missing"]), (str(self.notes), None))
        self.assertEqual(found, self.root())
        self.assertEqual(self.saved(), str(self.notes))
        self.assertEqual(list(self.notes.iterdir()), [])  # no test file stays
        for subject, slug in ((SUBJECT, SLUG), ("Other", "other")):
            self.assertEqual(self.init(subject=subject)["local_path"], f"{self.notes}/learn-{slug}/")
        self.assertFalse((self.home / "dev").exists())

    def test_set_refuses_and_keeps_the_choice(self):
        self.root("--set", str(self.notes))
        (self.home / "a file").write_text("mine\n")
        before = self.everything()
        for bad in ("relative/folder", "", "  ", "~no-such-user-here/x", str(self.home / "a file"),
                    str(self.home / "a file/below")):
            with self.subTest(bad=bad):
                self.state("root", "--set", bad, ok=False)
                self.assertEqual(self.everything(), before)

    def test_set_refuses_a_folder_that_cannot_be_written(self):
        self.root("--set", str(self.notes))
        locked = self.home / "locked"
        locked.mkdir(mode=0o500)
        self.addCleanup(locked.chmod, 0o700)
        self.state("root", "--set", str(locked), ok=False)
        self.assertEqual(self.saved(), str(self.notes))
        self.assertEqual(list(locked.iterdir()), [])

    def test_the_config_file_follows_xdg(self):
        self.env["XDG_CONFIG_HOME"] = str(self.home / "xdg")
        self.root("--set", str(self.notes))
        self.assertTrue((self.home / "xdg/learn-toolkit/config.json").is_file())
        self.assertFalse(self.config.exists())
        self.env["XDG_CONFIG_HOME"] = "  "
        self.root("--set", str(self.notes))
        self.assertEqual(self.saved(), str(self.notes))

    def test_a_relative_xdg_config_home_is_ignored(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.home)
        self.env["XDG_CONFIG_HOME"] = "xdg"
        self.root("--set", str(self.notes))
        self.assertEqual(self.saved(), str(self.notes))
        self.assertFalse((self.home / "xdg").exists())

    def test_an_unreadable_config_is_no_choice(self):
        self.config.parent.mkdir(parents=True)
        for text in ("{oops", "[]", '{"research_root": 3}', '{"research_root": "relative"}'):
            with self.subTest(text):
                self.config.write_text(text)
                done = subprocess.run([sys.executable, str(SCRIPTS / "state.py"), "root"], capture_output=True,
                                      text=True, env=self.env)
                self.assertEqual((done.returncode, json.loads(done.stdout)["folder"]), (0, None), done.stderr)
                self.assertIn("note:", done.stderr)
                self.assertIn("root --set", self.state("init", "--domain", "tech", stdin=SUBJECT, ok=False))
                self.assertEqual(self.config.read_text(), text)
        self.root("--set", str(self.notes))
        self.assertEqual(self.saved(), str(self.notes))

    def test_unattended_uses_earlier_research_and_saves_nothing(self):
        (self.earlier / "learn-old").mkdir(parents=True)
        found = self.init("--unattended")
        self.assertEqual(found["local_path"], f"{self.folder}/")
        self.assertFalse(self.config.exists())

    def test_unattended_without_earlier_research_refuses(self):
        for make in (lambda: None, lambda: self.earlier.mkdir(parents=True),
                     lambda: (self.earlier / "learn-a-file").write_text("x")):
            make()
            before = self.everything()
            self.assertIsNone(self.root()["earlier"])
            told = self.state("init", "--domain", "tech", "--unattended", stdin=SUBJECT, ok=False)
            self.assertIn("root --set", told)
            self.assertEqual(self.everything(), before)

    def test_a_missing_saved_folder_refuses(self):
        self.root("--set", str(self.notes))
        self.notes.rmdir()
        self.old_research()
        found = self.root()
        self.assertEqual((found["folder"], found["missing"]), (None, str(self.notes)))
        before = self.everything()
        for flags in ((), ("--unattended",)):
            told = self.state("init", "--domain", "tech", *flags, stdin=SUBJECT, ok=False)
            self.assertIn("root --set", told)
            self.assertIn(str(self.notes), told)
            self.assertEqual(self.everything(), before)

    def test_a_resumed_run_stays_where_it_is(self):
        self.root("--set", str(self.notes))
        first = self.init()["local_path"]
        self.root("--set", str(self.home / "elsewhere"))
        again = self.init()
        self.assertEqual((again["resumed"], again["local_path"]), (True, first))
        self.config.unlink()  # a resumed run needs no choice
        self.assertEqual(self.init()["local_path"], first)

    def test_a_new_run_leaves_the_folder_in_another_root_alone(self):
        self.root("--set", str(self.notes))
        self.init()
        old = self.notes / f"learn-{SLUG}"
        (old / "digests.json").write_text("[]")
        self.state("index", SLUG)
        other = self.home / "elsewhere"
        self.root("--set", str(other))
        kept = {p: p.read_bytes() for p in self.notes.rglob("*") if p.is_file()}
        found = self.init("--new")
        self.assertEqual((found["resumed"], found["old_folder"]), (False, str(old)))
        self.assertIsNone(found["other_folder"])
        self.assertEqual(found["local_path"], f"{other}/learn-{SLUG}/")
        self.assertEqual({p: p.read_bytes() for p in self.notes.rglob("*") if p.is_file()}, kept)

    def test_a_rename_is_reported_beside_the_folder_in_another_root(self):
        self.root("--set", str(self.notes))
        self.init()
        first = self.notes / f"learn-{SLUG}"
        (first / "digests.json").write_text("[1]")
        other = self.home / "elsewhere"
        self.root("--set", str(other))
        self.init("--new")
        second = other / f"learn-{SLUG}"
        (second / "digests.json").write_text("[2]")
        self.root("--set", str(self.notes))
        found = self.init("--new")
        renamed = Path(found["old_folder"])
        self.assertEqual(renamed.parent, self.notes)
        self.assertIn(".before-", renamed.name)
        self.assertEqual((renamed / "digests.json").read_text(), "[1]")
        self.assertEqual(found["other_folder"], str(second))
        self.assertEqual((second / "digests.json").read_text(), "[2]")

    def test_the_same_root_by_another_name_is_still_set_aside(self):
        self.root("--set", str(self.notes))
        self.init()
        (self.notes / f"learn-{SLUG}/digests.json").write_text("[]")
        (self.home / "link").symlink_to(self.notes)
        self.root("--set", str(self.home / "link"))
        found = self.init("--new")
        self.assertIn(".before-", found["old_folder"])
        self.assertTrue(Path(found["old_folder"], "digests.json").is_file())


class StructureTest(unittest.TestCase):
    def problems(self, text):
        return check_links.structure_problems(text, DIGESTS)

    def test_the_good_summary_passes(self):
        self.assertEqual(self.problems(SUMMARY), [])

    def test_faults(self):
        cases = {
            "is missing": SUMMARY.replace("## Advanced usage", "## Tips"),
            "is empty": SUMMARY[:SUMMARY.index("Order holds")],
            "must stand in the order": "## Related research\na\n## Basics\nb\n## Advanced usage\nc\n",
            "`## Basics` names no source": SUMMARY.replace("([The log](https://docs.example.com/log))", ""),
            "no source link in": SUMMARY.replace("([Lag](https://blog.example.com/lag))", "(Lag)"),
            "is in no digest": SUMMARY.replace("example.com/lag", "example.com/invented"),
        }
        for expected, text in cases.items():
            with self.subTest(expected):
                self.assertTrue(any(expected in p for p in self.problems(text)), self.problems(text))

    def test_short_text_and_hebrew_heading_are_fine(self):
        text = SUMMARY.replace("## Basics", "## Basics (יסודות)")
        self.assertEqual(self.problems(text), [])
        self.assertLess(len(text), 2500)

    def test_a_bold_label_is_no_claim(self):
        for label in ("**Pitfalls:**", "__Pitfalls:__", "**Pitfalls**:", "- **Pitfalls: **"):
            text = SUMMARY.replace("- Each partition", f"{label}\n\n- Each partition")
            self.assertEqual(self.problems(text), [], label)
        self.assertTrue(self.problems(SUMMARY.replace("- Each partition", "**Note:** all is well.\n\n- Each partition")))

    def test_a_library_citation_is_checked_against_the_digests(self):
        cited = "Trove · Streaming Book, p. 12"
        for good in ("Library: streaming  book, p. 12", "Trove · *Streaming Book*, pp. 12"):
            self.assertEqual(self.problems(SUMMARY.replace(cited, good)), [], good)
        for bad, said in (("Trove · Invented Book, p. 12", "book is in no digest"),
                          ("Trove · Streaming Book, p. 99", "page"), ("Trove · Streaming Book, pp. 12-14", "page"),
                          ("Trove · Streaming Book, p. 1, 12", "page"), ("Trove · Streaming Book", "page")):
            with self.subTest(bad):
                found = self.problems(SUMMARY.replace(cited, bad))
                self.assertEqual(len(found), 1, found)
                self.assertIn(said, found[0])
        more = [dict(DIGESTS[-1], url="trove:b2:3-5", title="Logs (2nd ed.), Part I"), *DIGESTS]
        for page, count in (("p. 4", 0), ("pp. 3–5", 0), ("p. 6", 1)):
            text = SUMMARY.replace(cited, f"Trove · Logs (2nd ed.), Part I, {page}")
            self.assertEqual(len(check_links.structure_problems(text, more)), count, page)

    CITED = "(Trove · Streaming Book, p. 12)"

    def test_the_word_page_and_two_sources_in_one_bracket(self):
        more = [dict(DIGESTS[-1], url="trove:b2:3-5", title="Logs; a history"), *DIGESTS]
        two = ["trove:b1:12", "trove:b2:4"]
        for good, sources in (("(Trove · Streaming Book, page 12)", two[:1]),
                              ("(Trove · Streaming Book, pages 12)", two[:1]),
                              ("(Trove · Logs; a history, p. 4)", two[1:]),
                              ("(Trove · Streaming Book, p. 12; Trove · Logs; a history, p. 4)", two),
                              ("(Trove · Streaming Book, page 12; Logs; a history, page 4)", two),
                              ("(Trove · Streaming Book, p. 12; [Lag](https://blog.example.com/lag))",
                               ["https://blog.example.com/lag", two[0]])):
            with self.subTest(good):
                self.assertEqual(check_links.structure_problems(SUMMARY.replace(self.CITED, good), more), [])
                self.assertEqual(check_links.sources_in(good, more), sources)
        for bad in ("(Trove · Streaming Book, page 99)", "(Trove · Streaming Book, p. 12; Trove · Invented, p. 1)",
                    "(Trove · Invented; Trove · Streaming Book, p. 12)"):
            with self.subTest(bad):
                found = check_links.structure_problems(SUMMARY.replace(self.CITED, bad), more)
                self.assertEqual(len(found), 1, found)

    def test_a_library_bracket_in_another_form_is_a_fault(self):
        link = "([Lag](https://blog.example.com/lag))"
        for bad in ("(Trove - Streaming Book, p. 12)", "[Trove · Streaming Book, p. 12]", "(Library, Streaming Book)",
                    "(trove: Streaming Book, p. 12)", "(Trove Logs (2nd ed.), p. 4)", "(Trove)",
                    "([Lag](https://blog.example.com/lag); Trove · Streaming Book, p. 12)"):
            with self.subTest(bad):  # a good link beside it must not hide it
                found = self.problems(SUMMARY.replace(self.CITED, f"{bad} {link}"))
                self.assertEqual(len(found), 1, found)
                self.assertIn("(Trove · Book Title, p. N)", found[0])
        for good in ("[Library docs](https://docs.example.com/log)", "(library code included) " + link,
                     "`(Trove - x)` " + link):
            self.assertEqual(self.problems(SUMMARY.replace(self.CITED, good)), [], good)

    def test_links(self):
        self.assertIn("https://blog.example.com/keys_(hot)", check_links.links_in(SUMMARY))
        self.assertFalse([url for url in check_links.links_in(SUMMARY) if "localhost" in url])
        self.assertEqual(check_links.links_in("See https://a.example/x. And <https://b.example/y>, "
                                              "(https://c.example/z_(1)), [t](https://d.example/ \"T\")"),
                         ["https://a.example/x", "https://b.example/y", "https://c.example/z_(1)",
                          "https://d.example/"])


class Site(http.server.BaseHTTPRequestHandler):
    codes = {"/ok": 200, "/gone": 404, "/robots": 403, "/slowdown": 429, "/error": 500}

    def answer(self):
        if self.path == "/get-only" and self.command == "HEAD":
            code = 404
        elif self.path.startswith("/to?"):
            self.send_response(302)
            self.send_header("Location", self.path[4:])
            self.end_headers()
            return
        else:
            code = self.codes.get(self.path, 200)
        self.send_response(code)
        self.end_headers()

    do_GET = do_HEAD = answer

    def log_message(self, *args):
        pass


class LinkTest(unittest.TestCase):
    def setUp(self):
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def status(self, path, **more):
        return check_links.check_link(self.base + path, allow_private=True, **more)["status"]

    def test_answers(self):
        for path, status in (("/ok", "ok"), ("/get-only", "ok"), ("/to?/ok", "ok"), ("/gone", "broken"),
                             ("/to?/gone", "broken"), ("/robots", "not checked"), ("/slowdown", "not checked"),
                             ("/error", "no answer"), ("/to?/to?/ok", "ok"), ("/a b/ש?q=ש", "ok")):
            with self.subTest(path):
                self.assertEqual(self.status(path), status)

    def test_a_loop_and_a_closed_port_give_no_answer(self):
        with mock.patch.object(check_links, "request", return_value=(302, "/again")):
            self.assertEqual(self.status("/again"), "no answer")
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{free.getsockname()[1]}/"
            self.assertEqual(check_links.check_link(url, allow_private=True)["status"], "no answer")

    def test_never_connects_to_a_private_address(self):
        shared = ipaddress.ip_network((0x64400000, 10))  # the range that providers share (RFC 6598)
        with mock.patch.object(check_links.socket, "create_connection") as connect:
            for url in (self.base + "/ok", "http://169.254.169.254/latest/meta-data", "http://10.0.0.1/",
                        "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://localhost/", "https://u:p@example.com/",
                        f"http://{shared[1]}/", f"http://{shared[-2]}/", "file:///etc/passwd",
                        "http://0.0.0.0/"):
                with self.subTest(url):
                    self.assertEqual(check_links.check_link(url)["status"], "not checked")
            connect.assert_not_called()

    def test_a_public_page_cannot_redirect_inside(self):
        asked = []

        def request(method, url, allow_private):
            asked.append(url)
            if "public" in url:
                return 302, "http://127.0.0.1/admin"
            return real(method, url, allow_private)

        real = check_links.request
        with mock.patch.object(check_links, "request", request), \
                mock.patch.object(check_links.socket, "create_connection") as connect:
            self.assertEqual(check_links.check_link("https://public.example/")["status"], "not checked")
            connect.assert_not_called()
        self.assertEqual(asked[-1], "http://127.0.0.1/admin")

    def test_unknown_host_is_broken(self):
        error = socket.gaierror(socket.EAI_NONAME, "unknown")
        with mock.patch.object(check_links.socket, "getaddrinfo", side_effect=error):
            self.assertEqual(check_links.check_link("https://nowhere.example/")["status"], "broken")


class ClaimsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        shutil.copy(FIXTURES / "digests.json", self.folder)
        self.answers = {}
        fake = mock.patch.object(check_links, "check_link", lambda url, allow_private=False: {
            "url": url, "status": self.answers.get(url, "ok"), "reason": "test"})
        fake.start()
        self.addCleanup(fake.stop)
        self.write(SUMMARY)

    def write(self, text):
        (self.folder / "research-summary.md").write_text(text, encoding="utf-8")

    def judge(self, verdict="supported", only=None):
        claims = check_links.read_checks(self.folder)["claims"]
        check_links.record_verdicts(self.folder, [
            {"n": c["n"], "verdict": verdict, "quote": "words of the page"} for c in claims
            if only is None or only in c["claim"]])

    def test_every_claim_needs_a_verdict(self):
        claims = check_links.run(self.folder)["claims"]
        self.assertEqual(len(claims), 5)
        self.assertEqual(claims, check_links.run(self.folder)["claims"])  # the same pick each time
        self.assertTrue(check_links.gate(self.folder))
        self.judge()
        self.assertEqual(check_links.gate(self.folder), [])

    def test_a_known_unsupported_claim_cannot_stay(self):
        check_links.run(self.folder)
        self.judge()
        self.judge("not found", only="overloads")
        self.assertIn("its source does not say this", check_links.gate(self.folder, degraded=True)[0])
        check_links.run(self.folder)  # checking again does not wash it off
        self.assertTrue(check_links.gate(self.folder, degraded=True))
        self.write("\n".join(l for l in SUMMARY.splitlines() if "overloads" not in l))
        checks = check_links.run(self.folder)
        self.assertEqual([c["verdict"] for c in checks["claims"]], ["supported"] * 4 + [None])  # verdicts are kept
        self.assertEqual(checks["claims"][4]["url"], "trove:b1:12")  # the free place goes to the next claim
        self.judge()
        self.assertEqual(check_links.gate(self.folder), [])

    HOT = "One key that is used far more often than others overloads a single partition"

    def not_found(self, text=SUMMARY):
        self.write(text)
        check_links.run(self.folder)
        self.judge()
        self.judge("not found", only="overloads")

    def test_a_reworded_claim_is_compared_again_first(self):
        extra = "".join(f"- Setting number {n} changes how the broker writes its files to disk "
                        "([The log](https://docs.example.com/log)).\n" for n in range(12))
        text = SUMMARY.replace("- One key", extra + "- One key")
        rewordings = {
            "close": "One key that is used more often than others can overload a partition",
            "far": "Skewed traffic makes some brokers busier while their neighbours stay idle",
            "short": "Skew is bad",
            "split": "Skewed traffic makes some brokers busier ([Hot keys](https://blog.example.com/keys_(hot))). "
                     "Their neighbours stay idle for a long time",
        }
        for name, words in rewordings.items():
            with self.subTest(name):
                (self.folder / "checks.json").unlink(missing_ok=True)
                self.not_found(text)
                self.write(text.replace(self.HOT, words))
                claims = check_links.run(self.folder)["claims"]
                new = [c for c in claims if c["url"].endswith("(hot)")]
                self.assertEqual(claims[:len(new)], new)
                self.assertEqual(len(new), 2 if name == "split" else 1)
                self.assertTrue(check_links.gate(self.folder, degraded=True))
                check_links.run(self.folder)  # a second run forgets nothing
                self.assertTrue(check_links.gate(self.folder, degraded=True))
                self.judge()
                self.assertEqual(check_links.gate(self.folder), [])
                self.write(text)  # the old words come back
                check_links.run(self.folder)
                self.assertTrue(check_links.gate(self.folder, degraded=True))

    def test_another_source_or_none_is_no_way_out(self):
        self.not_found()
        self.write(SUMMARY.replace("[Hot keys](https://blog.example.com/keys_(hot))",
                                   "[Hot keys](https://blog.example.com/lag)"))
        self.assertIn("overloads", check_links.run(self.folder)["claims"][0]["claim"])
        self.assertTrue(check_links.gate(self.folder, degraded=True))
        self.write(SUMMARY.replace(" ([Hot keys](https://blog.example.com/keys_(hot)))", ""))
        check_links.run(self.folder)
        self.assertTrue(any("names no source" in p for p in check_links.gate(self.folder, degraded=True)))

    def test_a_reworded_claim_can_be_wrong_again(self):
        self.not_found()
        self.write(SUMMARY.replace(self.HOT, "One hot key overloads each broker of the whole cluster at once"))
        check_links.run(self.folder)
        self.judge("not found", only="overloads each")
        self.assertIn("its source does not say this", check_links.gate(self.folder, degraded=True)[0])

    def test_a_wrong_not_found_can_be_corrected(self):
        self.not_found()
        self.judge("supported", only="overloads")
        self.assertEqual(check_links.gate(self.folder), [])
        check_links.run(self.folder)
        self.assertEqual(check_links.gate(self.folder), [])

    def test_library_claims_are_compared_and_counted(self):
        lines = [l for l in SUMMARY.splitlines() if not l.startswith("- ") or "partitions" in l]
        self.write("\n".join(lines).replace("## Related", "Order holds inside one partition of a topic only "
                                            "(Trove · Streaming Book, p. 12).\n\n## Related"))
        claims = check_links.run(self.folder)["claims"]
        self.assertIn("trove:b1:12", [c["url"] for c in claims])
        self.assertIn("library citations: 1", check_links.summary_line(self.folder))

    def test_a_claim_keeps_its_words_and_its_context(self):
        source = "([Pragmas](https://docs.example.com/log))"
        text = ("## Advanced usage\n\n- With `sync_mode=NORMAL` a commit may roll back. It survives a crash of the "
                f"program under either setting. {source}\n- The [log](https://docs.example.com/log) only ever grows, and always at "
                "its end. Compaction is a different subject and has no link of its own here.\n")
        whole, sentence = [claim for claim, _ in check_links.claims_in(text)]
        self.assertTrue(whole.startswith("With `sync_mode=NORMAL` a commit may roll back. It survives"), whole)
        self.assertEqual(sentence, "The log only ever grows, and always at its end.")

    def test_verdicts_come_from_a_file(self):
        check_links.run(self.folder)
        (self.folder / "verdicts.json").write_text(json.dumps(
            [{"n": n, "verdict": "supported", "quote": "it's {so}"} for n in range(1, 6)]))
        done = subprocess.run([sys.executable, str(SCRIPTS / "check_links.py"), "verdicts", str(self.folder)],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(check_links.gate(self.folder), [])

    def test_supported_needs_a_quote(self):
        check_links.run(self.folder)
        for bad in ({"n": 1, "verdict": "supported"}, {"n": 1, "verdict": "yes"}, {"n": 99, "verdict": "not found"}):
            with self.assertRaises(ValueError):
                check_links.record_verdicts(self.folder, [bad])

    def test_a_page_that_refuses_robots_is_no_error_and_not_verified(self):
        self.answers["https://blog.example.com/lag"] = "not checked"
        check_links.run(self.folder)
        self.judge()
        self.judge("not checked", only="slower")
        self.assertEqual(check_links.gate(self.folder), [])
        line = check_links.summary_line(self.folder)
        self.assertIn("1 not checked, 0 without", line)
        self.assertIn("4 of 5 supported, 1 not checked", line)

    def test_degraded_lets_a_timeout_through_but_no_dead_link(self):
        lag = "https://blog.example.com/lag"
        for status, passes in (("no answer", True), ("broken", False)):
            self.answers[lag] = status
            check_links.run(self.folder)
            self.judge()
            self.assertTrue(check_links.gate(self.folder))
            self.assertEqual(check_links.gate(self.folder, degraded=True) == [], passes)


class HookTest(unittest.TestCase):
    def hook(self, path, home):
        return subprocess.run([str(PLUGIN / "hooks/validate-output.sh")], text=True, capture_output=True,
                              input=json.dumps({"tool_input": {"file_path": str(path)}}),
                              env=dict(os.environ, HOME=str(home)))

    def test_summary(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home, "dev/learn-research/learn-x")
            (folder / "sources").mkdir(parents=True)
            (folder / "digests.json").write_text("[]")
            summary = folder / "research-summary.md"
            summary.write_text(SUMMARY, encoding="utf-8")
            self.assertEqual(self.hook(summary, home).returncode, 0)
            summary.write_text(SUMMARY.replace("## Basics", "## Start"), encoding="utf-8")
            done = self.hook(summary, home)
            self.assertEqual(done.returncode, 2)
            self.assertIn("`## Basics` is missing", done.stderr)

    def files(self, folder):
        folder.mkdir(parents=True)
        summary, readme = folder / "research-summary.md", folder / "README.md"
        summary.write_text(SUMMARY.replace("## Basics", "## Start"), encoding="utf-8")
        readme.write_text("no heading\n")
        return summary, readme

    def test_a_research_folder_in_any_place(self):
        with tempfile.TemporaryDirectory() as home:
            folder = Path(home, "my notes/learn-x")
            written = self.files(folder)
            (folder / "sources").mkdir()
            (folder / "digests.json").write_text("[]")
            for path in written:
                self.assertEqual(self.hook(path, home).returncode, 2, path)

    def test_an_unrelated_learn_folder_is_not_checked(self):
        with tempfile.TemporaryDirectory() as home:
            for name, made in (("code/learn-rust", None), ("dev/learn-research/learn-x", None),
                               ("code/learn-go", "sources"), ("code/learn-c", "digests.json"),
                               ("code/rust", "both")):
                folder = Path(home, name)
                written = self.files(folder)
                if made in ("sources", "both"):
                    (folder / "sources").mkdir()
                if made in ("digests.json", "both"):
                    (folder / "digests.json").write_text("[]")
                for path in written:
                    self.assertEqual(self.hook(path, home).returncode, 0, path)

    @unittest.skipUnless(shutil.which("jq"), "the hook reads state files with jq")
    def test_state_file_old_and_new(self):
        old = json.loads((FIXTURES / "state-2.5.2.json").read_text())
        new = dict(old, trove=old["candlekeep"])
        del new["candlekeep"]
        missing = {k: v for k, v in new.items() if k != "topic"}
        for state, code in ((old, 0), (new, 0), (dict(new, trove="x"), 2), (missing, 2)):
            with tempfile.NamedTemporaryFile("w", dir="/tmp", prefix="learn-workflow-state-test-",
                                             suffix=".json") as file:
                json.dump(state, file)
                file.flush()
                self.assertEqual(self.hook(file.name, "/nonexistent").returncode, code)


class TextsTest(unittest.TestCase):
    def test_no_text_makes_or_offers_a_book(self):
        texts = {p.relative_to(PLUGIN).as_posix(): p.read_text(encoding="utf-8") for p in PLUGIN.rglob("*.md")}
        for name, text in texts.items():
            self.assertNotRegex(text, r"trove items (create|append|put|edit|import)", name)
            self.assertNotIn("field-research book", text.lower(), name)
        section = texts["skills/learn/references/trove-integration.md"].split("## Adding to a Book (Phase 7)")[1]
        self.assertIn("the user named an existing book", section)
        self.assertIn("the conclusion was tested", section)

    def test_no_text_offers_a_way_past_the_state(self):
        text = (SKILL / "references/error-recovery.md").read_text(encoding="utf-8")
        row = next(line for line in text.splitlines() if line.startswith("| State file write fails"))
        self.assertIn("LEARN_STATE_DIR", row)
        self.assertNotIn("without state", row)


class ProbeTest(unittest.TestCase):
    def flags(self, tools, texts):
        with mock.patch.object(probe.shutil, "which", lambda name: name if name in tools else None), \
                mock.patch.object(probe, "output", lambda *command: texts.get(" ".join(command))):
            return probe.probe()

    def test_nothing_installed(self):
        flags, notes = self.flags([], {})
        self.assertFalse([name for name, value in flags.items() if value is True])
        self.assertEqual(notes, [])

    def test_signed_out_is_not_signed_in(self):
        flags, notes = self.flags(["tvly", "firecrawl", "ck"], {
            "tvly --version": "tavily-cli 0.1.7", "tvly auth --json": '{"authenticated": false}',
            "firecrawl --status": "Not authenticated"})
        self.assertTrue(flags["HAS_TAVILY_SKILLS"])
        for name in ("HAS_TAVILY_RESEARCH_CLI", "HAS_TAVILY_CLI_AUTH", "HAS_FIRECRAWL_CLI", "HAS_TROVE"):
            self.assertFalse(flags[name], name)
        self.assertEqual(len(notes), 2)

    def test_all_there(self):
        flags, notes = self.flags(["tvly", "firecrawl", "trove"], {
            "tvly --version": "1.2.0", "tvly auth --json": '{"authenticated": true}',
            "firecrawl --status": "● Authenticated via stored credentials"})
        self.assertTrue(all(value for value in flags.values()))
        self.assertEqual(notes, [])


class PageTest(unittest.TestCase):
    """What must come back after a summary stands in the first half of the page."""
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")

    def test_first_half(self):
        half = self.text[:len(self.text) // 2]
        for needed in ("basics → advanced", "| 2.6 |", "| 7 |", "$STATE done", "$STATE finish", "$STATE status",
                       "local_path", "check_links.py", "Hard stop", "user's yes", "## Source Ranking"):
            self.assertIn(needed, half)

    def test_every_helper_names_its_model(self):
        for lane in ("library", "web", "primary", "tavily", "exa", "firecrawl"):
            self.assertRegex(self.text, rf"\| `{lane}`[^|]*\| `sonnet` \|")
        self.assertNotIn("Task", self.text.split("---")[1])

    def test_description(self):
        description = next(l for l in self.text.splitlines() if l.startswith("description:"))
        self.assertLessEqual(len(description), 500)
        self.assertIn("Use when you want to learn a subject in depth", description)


if __name__ == "__main__":
    unittest.main()
