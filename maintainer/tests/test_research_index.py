import importlib.util
import os
import pathlib
import subprocess
import sys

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


def test_rows_report_id_or_local_only(tmp_path):
    lines = ri.build(str(make_root(tmp_path)))
    assert lines[0] == ri.HEADER
    rows = [l.split("\t") for l in lines[1:]]
    assert [r[0] for r in rows] == ["learn-alpha", "learn-beta", "learn-gamma"]
    assert rows[0][2] == "book123"
    assert rows[1][2] == "local only"
    assert rows[2][2] == "local only"
    assert all(r[1].startswith("2023-11-1") for r in rows)


def test_cli_writes_index_and_counts_gaps(tmp_path):
    root = make_root(tmp_path)
    r = subprocess.run([sys.executable, str(SCRIPT), str(root)], capture_output=True, text=True)
    assert r.returncode == 0
    assert "3 folders, 2 local only" in r.stdout
    text = (root / "INDEX.tsv").read_text().splitlines()
    assert len(text) == 4


def test_missing_root_exits_2(tmp_path):
    r = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path / "nope")], capture_output=True, text=True)
    assert r.returncode == 2
