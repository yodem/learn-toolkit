#!/usr/bin/env python3
"""Rebuild INDEX.tsv for the learn-research folder, on demand.

One row per learn-* folder: folder, date (YYYY-MM-DD, the folder's modified
date), Trove book id or "local only". The id is read from the fixed file
trove-book-id.txt that /learn Phase 7 writes into the folder. Only that file
and the folder's mtime are read; nothing else in a research folder is opened.

Usage: research_index.py [ROOT]   (default ~/dev/learn-research)
"""
import datetime
import os
import sys

HEADER = "folder\tdate\ttrove_id"
ID_FILE = "trove-book-id.txt"
LOCAL_ONLY = "local only"


def folder_row(path):
    date = datetime.date.fromtimestamp(os.path.getmtime(path)).isoformat()
    trove_id = LOCAL_ONLY
    id_path = os.path.join(path, ID_FILE)
    if os.path.isfile(id_path):
        with open(id_path) as fh:
            text = fh.read().strip().replace("\t", " ").replace("\n", " ")
        if text and text.lower() not in ("null", "none"):
            trove_id = text
    return "%s\t%s\t%s" % (os.path.basename(path), date, trove_id)


def build(root):
    rows = []
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if name.startswith("learn-") and os.path.isdir(path):
            rows.append(folder_row(path))
    return [HEADER] + rows


def main(argv):
    root = os.path.expanduser(argv[1] if len(argv) > 1 else "~/dev/learn-research")
    if not os.path.isdir(root):
        print("research_index: no such folder: %s" % root, file=sys.stderr)
        return 2
    lines = build(root)
    with open(os.path.join(root, "INDEX.tsv"), "w") as fh:
        fh.write("\n".join(lines) + "\n")
    gaps = sum(1 for line in lines[1:] if line.endswith("\t" + LOCAL_ONLY))
    print("research_index: %d folders, %d local only" % (len(lines) - 1, gaps))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
