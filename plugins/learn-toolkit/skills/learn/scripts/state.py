#!/usr/bin/env python3
"""Keep the state of one /learn run on disk, so an interrupted run goes on where it stopped.

  state.py root [--set PATH]      where research is kept; --set saves the folder
  state.py init --domain D [--language L] [--deep] [--gemini N] [--no-notebook] [--new]
                [--unattended] < subject
                                  goes on with an unfinished run and refuses flags that differ from
                                  it; --new starts again. An old folder is kept under another name.
                                  A new run needs the saved folder; --unattended takes the earlier
                                  ~/dev/learn-research when none is saved
  state.py status [SLUG]          what is done, what comes next (no slug: every run on disk)
  state.py set SLUG PATCH.json    merge keys; an empty value never replaces a filled one
  state.py done SLUG PHASE [--skipped WHY | --degraded WHY]   check the phase's files, record it
  state.py index SLUG [--book ID] one row for this folder in INDEX.tsv
  state.py finish SLUG            the final check of the whole run
  state.py rollback SLUG          give the file the shape that version 2.5.2 reads

Files from 2.5.2 and older use the key `candlekeep`; it is read as `trove`. The first
change of such a file keeps an untouched copy beside it (`.orig`).
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import check_links

PREFIX = "learn-workflow-state-"
PHASES = ["0", "0.5", "1", "1b", "2", "2.5", "2.6", "3-5", "6", "7"]
SKIPPABLE = {"1b", "3-5"}
DEGRADABLE = {"1", "2.6"}
REQUIRED = {"topic": str, "domain": str, "notebooks": list, "total_sources": int, "local_path": str}
MIN_SOURCES = 5


class StateError(Exception):
    pass


def state_dir():
    return Path(os.environ.get("LEARN_STATE_DIR", "/tmp"))


def config_path():
    base = os.environ.get("XDG_CONFIG_HOME", "")
    return (Path(base) if os.path.isabs(base) else Path.home() / ".config") / "learn-toolkit" / "config.json"


def saved_root():
    """The folder the user chose, whether it still exists or not. None when there is no choice."""
    path = config_path()
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError("not a JSON object")
        value = config.get("research_root")
        if value is not None and not (isinstance(value, str) and os.path.isabs(value)):
            raise ValueError("research_root is not an absolute path")
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        print(f"note: cannot read {path} ({error}); no research folder is chosen", file=sys.stderr)
        return None
    return Path(value) if value else None


def earlier_root():
    """The folder of versions before 2.7.0, when it holds research."""
    old = Path.home() / "dev" / "learn-research"
    return old if any(path.is_dir() for path in old.glob("learn-*")) else None


def run_root(unattended):
    """The folder for a new run. Never creates it."""
    saved = saved_root()
    if saved and saved.is_dir():
        return saved
    if not saved and unattended and earlier_root():
        return earlier_root()
    why = f"the saved research folder {saved} no longer exists" if saved else "no research folder is chosen"
    raise StateError(f"{why}; choose one with: state.py root --set <folder>")


def set_root(raw):
    folder = Path(os.path.expanduser(raw))
    if not raw.strip() or not folder.is_absolute():
        raise StateError(f"give an absolute path or one that starts with ~, not {raw!r}")
    if folder.exists() and not folder.is_dir():
        raise StateError(f"{folder} is a file, not a folder")
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryFile(dir=folder) as probe:  # gone when closed
        probe.write(b"x")
    config_path().parent.mkdir(parents=True, exist_ok=True)
    write_atomic(config_path(), json.dumps({"research_root": str(folder)}, ensure_ascii=False) + "\n")


def show_root():
    saved, earlier = saved_root(), earlier_root()
    there = bool(saved) and saved.is_dir()
    print(json.dumps({"folder": str(saved) if there else None,
                      "missing": str(saved) if saved and not there else None,
                      "earlier": str(earlier) if earlier else None,
                      "suggested": str(Path.home() / "Documents" / "learn-research")},
                     ensure_ascii=False, indent=1))


def state_path(slug):
    if not slug or "/" in slug:
        raise StateError(f"not a slug: {slug!r}")
    return state_dir() / f"{PREFIX}{slug}.json"


def make_slug(topic):
    slug = re.sub(r"[^\w\s-]", "", topic.lower())
    return re.sub(r"[\s_-]+", "-", slug).strip("-")[:80].strip("-")


def normalize(raw):
    """The new shape of a state file, old or new. Never changes its argument."""
    if not isinstance(raw, dict):
        raise StateError("the state file is not a JSON object")
    state = dict(raw)
    old = state.pop("candlekeep", None) or {}
    new = state.get("trove") or {}
    if not isinstance(old, dict) or not isinstance(new, dict):
        raise StateError("trove must be an object")
    state["trove"] = {
        "read_ids": new.get("read_ids") or old.get("read_ids") or [],
        "write_id": new.get("write_id") or old.get("write_id"),
    }
    for key, empty in (("deep_run_id", ""), ("notebooklm_research", []), ("gemini_research", []),
                       ("phases", {}), ("options", {})):
        state.setdefault(key, empty)
    for key, kind in REQUIRED.items():
        if not isinstance(state.get(key), kind):
            raise StateError(f"key {key} is missing or not {kind.__name__}")
    return state


def legacy(state):
    """The shape that 2.5.2 reads: the key `candlekeep` in place of `trove`."""
    old = {key: value for key, value in state.items() if key != "trove"}
    old["candlekeep"] = state["trove"]
    return old


def finished_before(path, state):
    """Whether the run of a file from 2.5.2, which records no phases, came to its end: its last act was
    the row in INDEX.tsv. An older row belongs to an earlier run of the subject."""
    folder = Path(state["local_path"])
    written = datetime.date.fromtimestamp(path.stat().st_mtime).isoformat()
    rows = [line.split("\t") for line in index_lines(folder.parent)]
    return any(len(row) > 1 and row[0] == folder.name and row[1] >= written for row in rows)


def load(slug):
    path = state_path(slug)
    try:
        state = normalize(json.loads(path.read_text(encoding="utf-8")))
        if not state["phases"] and finished_before(path, state):
            state["finished"] = True
        return state
    except FileNotFoundError:
        raise StateError(f"no state file {path}; start with init") from None
    except ValueError as error:
        raise StateError(f"{path} is not valid JSON ({error})") from None


def write_atomic(path, text):
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=".learn-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise


def save(slug, state, shape=None):
    path = state_path(slug)
    original = path.with_name(path.name + ".orig")
    if path.exists() and not original.exists() and '"candlekeep"' in path.read_text(encoding="utf-8"):
        shutil.copy2(path, original)
    write_atomic(path, json.dumps(shape or state, ensure_ascii=False, indent=1) + "\n")


def next_phase(state):
    return next((phase for phase in PHASES if phase not in state["phases"]), None)


def report(slug, state, **more):
    following = "(finished)" if state.get("finished") else next_phase(state)
    print(json.dumps(dict(more, slug=slug, topic=state["topic"], domain=state["domain"],
                          language=state.get("language"), options=state["options"],
                          phases=state["phases"], next=following or "finish",
                          local_path=state["local_path"]), ensure_ascii=False, indent=1))


def index_lines(root):
    path = root / "INDEX.tsv"
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def holds_files(folder):
    return folder.is_dir() and any(path.is_file() for path in folder.rglob("*"))


def set_aside(folder):
    """Give the folder of an earlier run another name, in INDEX.tsv too. None when it holds no file."""
    if not holds_files(folder):
        return None
    name = f"{folder.name}.before-{datetime.date.today().isoformat()}"
    free, count = folder.with_name(name), 1
    while free.exists():
        count += 1
        free = folder.with_name(f"{name}-{count}")
    if index_row(folder):
        lines = [free.name + line[len(folder.name):] if line.split("\t")[0] == folder.name else line
                 for line in index_lines(folder.parent)]
        write_atomic(folder.parent / "INDEX.tsv", "\n".join(lines) + "\n")
    folder.rename(free)
    return str(free)


def compare_flags(args, state):
    """(differ, left_out): flags of this call that contradict the unfinished run, and flags of
    that run that this call does not name."""
    options, language = state["options"], state.get("language")
    differ, left_out = [], []
    if args.domain != state["domain"]:
        differ.append(f"--domain {state['domain']}, not {args.domain}")
    if state["phases"]:  # a file from an older version holds no options
        for name in ("deep", "gemini"):
            asked, has = getattr(args, name), options.get(name)
            if asked and asked != has:
                differ.append(f"--{name} {has or 'not set'}, not {asked}")
            elif has and not asked:
                left_out.append(f"--{name} {has}")
        if args.no_notebook and not options.get("no_notebook"):
            differ.append("--no-notebook not set")
        elif options.get("no_notebook") and not args.no_notebook:
            left_out.append("--no-notebook")
    if args.language and language and args.language != language:
        differ.append(f"--language {language}, not {args.language}")
    elif not args.language and language not in (None, "en" if state["domain"] == "tech" else "he"):
        left_out.append(f"--language {language}")
    return differ, left_out


def init(args, topic):
    topic = " ".join(topic.split())
    slug = make_slug(topic)
    if not slug:
        raise StateError("the subject has no letters or digits")
    path, state, unreadable = state_path(slug), None, None
    if path.exists():
        try:
            state = load(slug)
        except StateError as error:
            unreadable = error  # set aside only once the folder is settled
    if state and state["topic"] != topic and make_slug(state["topic"]) == slug:
        # "C" and "C++" give one slug; each needs its own file and folder
        if state["topic"].lower() != topic.lower():
            slug = f"{slug}-{hashlib.sha256(topic.encode()).hexdigest()[:6]}"
            state = load(slug) if state_path(slug).exists() else None
    left_out, old_folder, other_folder = [], None, None
    resumed = bool(state) and not state.get("finished") and not args.new
    if resumed:
        differ, left_out = compare_flags(args, state)
        if differ:
            raise StateError(f"an unfinished run of this subject has other flags: {'; '.join(differ)}. Go on with it "
                             "by giving its flags, or add --new to start again; its folder is then kept under "
                             "another name")
    else:
        folder = run_root(args.unattended) / f"learn-{slug}"
        if unreadable:
            broken = path.with_name(path.name + ".broken")
            os.replace(path, broken)
            print(f"note: {unreadable}; kept as {broken}, starting again", file=sys.stderr)
        previous = Path(state["local_path"]) if state else None
        old_folder = set_aside(folder)
        # still there after set_aside: it lies in another root, and stays as it is
        if previous and holds_files(previous):
            if old_folder:
                other_folder = str(previous)
            else:
                old_folder = str(previous)
        state = normalize({"topic": topic, "domain": args.domain, "notebooks": [], "total_sources": 0,
                           "local_path": f"{folder}/"})
    if not state["phases"]:  # new, or written by an older version
        state["language"] = args.language or state.get("language") or ("en" if args.domain == "tech" else "he")
        state["options"] = {"deep": args.deep, "gemini": args.gemini, "no_notebook": args.no_notebook}
        state["phases"] = {"0": "done", "0.5": "done"}
        if not args.deep and not args.gemini:
            state["phases"]["1b"] = "skipped: no --deep"
        if args.no_notebook:
            state["phases"]["3-5"] = "skipped: --no-notebook"
    Path(state["local_path"], "sources").mkdir(parents=True, exist_ok=True)
    save(slug, state)
    report(slug, state, resumed=resumed, kept_flags=left_out, old_folder=old_folder,
           other_folder=other_folder)


def merge(state, patch):
    """Merge patch into state; return the keys whose empty value was not taken over."""
    if not isinstance(patch, dict):
        raise StateError("the patch must be a JSON object")
    patch = dict(patch)
    if "candlekeep" in patch:
        patch["trove"] = dict(patch.pop("candlekeep") or {}, **(patch.get("trove") or {}))
    unknown = set(patch) - set(REQUIRED) - {"trove", "deep_run_id", "notebooklm_research", "gemini_research"}
    if unknown:
        raise StateError(f"unknown keys: {', '.join(sorted(unknown))}")
    kept = []
    for key, value in patch.items():
        if key == "trove":
            if not isinstance(value, dict):
                raise StateError("trove must be an object")
            value = dict(state["trove"], **{k: v for k, v in value.items() if v})
        if not value and state.get(key):
            kept.append(key)
        else:
            state[key] = value
    normalize(state)
    return kept


def filled(path):
    return path.is_file() and bool(path.read_text(encoding="utf-8", errors="replace").strip())


def gate(state, phase, degraded=None):
    """Why this phase is not finished yet: a list of problems, empty when it is."""
    folder = Path(state["local_path"])
    if phase == "1":
        try:
            count = len({check_links.same_url(d["url"]) for d in check_links.read_digests(folder)})
        except (OSError, ValueError, KeyError, TypeError) as error:
            return [f"digests.json must be a JSON list of digests, each with a url ({type(error).__name__})"]
        if count == 0:
            return ["digests.json is missing or holds no source"]
        if count < MIN_SOURCES and not degraded:
            return [f"{count} different sources, {MIN_SOURCES} wanted: run the one recovery round, "
                    "then pass --degraded with the reason"]
    if phase == "2":
        if not filled(folder / "research-summary.md"):
            return ["research-summary.md is missing or empty"]
        return check_links.structure_problems(
            (folder / "research-summary.md").read_text(encoding="utf-8"), check_links.read_digests(folder))
    if phase == "2.5":
        problems = [f"{name} is missing or empty" for name in ("README.md", "research-summary.md")
                    if not filled(folder / name)]
        if not any(filled(path) for path in (folder / "sources").glob("*.md")):
            problems.append("sources/ has no filled file")
        return problems
    if phase == "2.6":
        return check_links.gate(folder, bool(degraded))
    if phase == "6" and not filled(folder / "learning-page.html"):
        return ["learning-page.html is missing or empty"]
    if phase == "7" and not (state.get("indexed") and index_row(folder)):  # an older row does not count
        return ["no row in INDEX.tsv: run state.py index"]
    return []


def done(slug, phase, skipped, degraded):
    state = load(slug)
    if skipped and phase not in SKIPPABLE:
        raise StateError(f"phase {phase} cannot be skipped")
    if degraded and phase not in DEGRADABLE:
        raise StateError(f"phase {phase} cannot be degraded")
    before = [p for p in PHASES[:PHASES.index(phase)] if p not in state["phases"]]
    if before:
        raise StateError(f"phase {before[0]} comes first: a later phase reads the file of the one before")
    problems = [] if skipped else gate(state, phase, degraded)
    if problems:
        raise StateError(f"phase {phase} is not finished:\n- " + "\n- ".join(problems))
    state["phases"][phase] = (f"skipped: {skipped}" if skipped else
                              f"degraded: {degraded}" if degraded else "done")
    save(slug, state)
    print(f"phase {phase}: {state['phases'][phase]}; next: {next_phase(state) or 'finish'}")


def index_row(folder):
    return next((line for line in index_lines(folder.parent) if line.split("\t")[0] == folder.name), None)


def index(slug, book):
    state = load(slug)
    folder = Path(state["local_path"])
    id_file = folder / "trove-book-id.txt"
    if book:
        if not re.fullmatch(r"[\w-]+", book):
            raise StateError("not a book id")
        write_atomic(id_file, book + "\n")
        state["trove"]["write_id"] = book
    trove_id = id_file.read_text(encoding="utf-8").strip() if id_file.is_file() else ""
    row = f"{folder.name}\t{datetime.date.today().isoformat()}\t{trove_id or 'local only'}"
    lines = index_lines(folder.parent) or ["folder\tdate\ttrove_id"]
    write_atomic(folder.parent / "INDEX.tsv", "\n".join([l for l in lines if l.split("\t")[0] != folder.name] + [row]) + "\n")
    state["indexed"] = True
    save(slug, state)
    print(row)


def finish(slug):
    state = load(slug)
    problems = [f"phase {phase} is not recorded" for phase in PHASES if phase not in state["phases"]]
    for phase, value in state["phases"].items():
        if not value.startswith("skipped"):
            why = value.partition("degraded: ")[2]
            problems += [f"phase {phase}: {problem}" for problem in gate(state, phase, why)]
    if problems:
        raise StateError("the run is not finished:\n- " + "\n- ".join(problems))
    state["finished"] = True
    save(slug, state)
    print("COMPLETE")
    for phase, value in state["phases"].items():
        if value != "done":
            print(f"phase {phase}: {value}")
    print(check_links.summary_line(Path(state["local_path"])))


def status(slug):
    if slug:
        report(slug, load(slug))
        return
    for path in sorted(state_dir().glob(f"{PREFIX}*.json")):
        name = path.name[len(PREFIX):-len(".json")]
        try:
            state = load(name)
            print(f"{name}\tnext: {'(finished)' if state.get('finished') else next_phase(state) or 'finish'}")
        except StateError as error:
            print(f"{name}\tunreadable: {error}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("root").add_argument("--set", metavar="PATH")
    p = commands.add_parser("init")
    p.add_argument("--domain", required=True, choices=["tech", "philosophy", "judaism"])
    p.add_argument("--language")
    p.add_argument("--deep", nargs="?", const="medium", choices=["low", "medium", "high", "xhigh"])
    p.add_argument("--gemini", type=int, choices=[1, 2, 3])
    p.add_argument("--no-notebook", action="store_true")
    p.add_argument("--new", action="store_true", help="start again although an unfinished run exists")
    p.add_argument("--unattended", action="store_true", help="nobody can answer: use earlier research")
    commands.add_parser("status").add_argument("slug", nargs="?")
    for name in ("finish", "rollback"):
        commands.add_parser(name).add_argument("slug")
    p = commands.add_parser("set")
    p.add_argument("slug")
    p.add_argument("patch", nargs="?", help="a JSON file; stdin without it")
    p = commands.add_parser("done")
    p.add_argument("slug")
    p.add_argument("phase", choices=PHASES[2:])
    why = p.add_mutually_exclusive_group()
    why.add_argument("--skipped", metavar="WHY")
    why.add_argument("--degraded", metavar="WHY")
    p = commands.add_parser("index")
    p.add_argument("slug")
    p.add_argument("--book", metavar="ID")
    args = parser.parse_args(argv)
    try:
        if args.command == "root":
            if args.set is not None:
                set_root(args.set)
            show_root()
        elif args.command == "init":
            init(args, sys.stdin.read())
        elif args.command == "status":
            status(args.slug)
        elif args.command == "set":
            state = load(args.slug)
            kept = merge(state, json.loads(Path(args.patch).read_text(encoding="utf-8") if args.patch
                                            else sys.stdin.read()))
            save(args.slug, state)
            print("saved" + (f"; kept the filled value of: {', '.join(kept)}" if kept else ""))
        elif args.command == "done":
            done(args.slug, args.phase, args.skipped, args.degraded)
        elif args.command == "index":
            index(args.slug, args.book)
        elif args.command == "finish":
            finish(args.slug)
        else:
            state = load(args.slug)
            save(args.slug, state, legacy(state))
            print("the file has the 2.5.2 shape again")
    except (StateError, OSError, ValueError) as error:
        print(f"state.py: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
