import importlib.util
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

MAINT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = MAINT / "research_index.py"
spec = importlib.util.spec_from_file_location("ri", SCRIPT)
ri = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ri)


def make_root(tmp_path):
    (tmp_path / "learn-alpha").mkdir()
    (tmp_path / "learn-alpha" / "trove-book-id.txt").write_text("book123\n")
    (tmp_path / "learn-beta").mkdir()
    (tmp_path / "learn-gamma").mkdir()
    (tmp_path / "learn-gamma" / "trove-book-id.txt").write_text("null")
    (tmp_path / "other").mkdir()
    (tmp_path / "learn-file.txt").write_text("x")
    old = 1700000000  # 2023-11-14 UTC
    for d in ("learn-alpha", "learn-beta", "learn-gamma"):
        os.utime(tmp_path / d, (old, old))
    return tmp_path


class ResearchIndexTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp_path = pathlib.Path(tmp.name)

    def test_rows_report_id_or_local_only(self):
        lines = ri.build(str(make_root(self.tmp_path)))
        self.assertEqual(lines[0], ri.HEADER)
        rows = [l.split("\t") for l in lines[1:]]
        self.assertEqual([r[0] for r in rows], ["learn-alpha", "learn-beta", "learn-gamma"])
        self.assertEqual(rows[0][2], "book123")
        self.assertEqual(rows[1][2], "local only")
        self.assertEqual(rows[2][2], "local only")
        self.assertTrue(all(r[1].startswith("2023-11-1") for r in rows))

    def test_cli_writes_index_and_counts_gaps(self):
        root = make_root(self.tmp_path)
        r = subprocess.run([sys.executable, str(SCRIPT), str(root)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("3 folders, 2 local only", r.stdout)
        text = (root / "INDEX.tsv").read_text().splitlines()
        self.assertEqual(len(text), 4)

    def test_missing_root_exits_2(self):
        r = subprocess.run([sys.executable, str(SCRIPT), str(self.tmp_path / "nope")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
