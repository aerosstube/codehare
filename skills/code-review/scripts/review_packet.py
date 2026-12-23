#!/usr/bin/env python3
"""Builds review packets: every changed line together with the whole functions around it.

Usage:
  ocr delegate preview --format json [mode flags] > preview.json
  review_packet.py --preview preview.json [--areas areas.json] [--since COMMIT] [--ocr PATH] [--out DIR]

areas.json maps area names to files, {"storage": ["src/db.rs", "src/cache.rs"]}. Every file to review
has to be in exactly one area. Without --areas all files go into one packet.

--since is for later rounds and names the commit of the last review. The packet then has only the files
whose change is not the same as in that review, and shows what is new in them.

A packet starts with the checklist of `ocr` for its languages and the names of changed files it does not
show, such as tests. It is split into parts that fit into one read each. Lines look like `  120 +text`:
the number is the line in the reviewed version, `+` is added, `-` is removed and has no number, `~` marks
a cut. Prints a JSON summary with the revisions and the part files of every area.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

PART_CHARS = 28_000  # agents usually cut the output of one read at about 30,000 characters
MAX_CONTEXT = 400  # unchanged lines of one function before its middle is cut out
KEEP = 40  # unchanged lines kept on both sides of such a cut
MAX_LINE = 2_000  # minified code would fill a part with a single line
CHECKLIST = "What to look for. It was written for another tool: `file_read` and `code_search` are your own ways to read and search, and what it says about confidence, severity and staying silent does not count here."

# `ocr` leaves out every format it does not know. Of those only documents, lock files, translations, data and keys stay out.
NOT_CODE = re.compile(
    r"\.(md|mdc|mdx|rst|adoc|lock|sum|resolved|strings|stringsdict|xcstrings|arb|resx|po|pot|csv|tsv|snap|ipynb|svg|log|pem|crt|cer|key|p12|pfx)$"
    r"|(^|/)\.env|(^|/)(?!CMakeLists|requirements)[^/]*\.txt$",
    re.IGNORECASE,
)

# Where a function starts. git knows most languages, the two it does not know are described below.
DRIVERS = {
    "rust": "rs", "golang": "go", "python": "py pyi", "java": "java", "kotlin": "kt kts", "csharp": "cs",
    "cpp": "c h cc cpp cxx hh hpp", "objc": "m mm", "php": "php", "ruby": "rb", "bash": "sh bash", "elixir": "ex exs",
    "packetjs": "js jsx mjs cjs ts tsx mts cts", "packetswift": "swift",
}
FUNCTION_START = {
    "packetjs": r"""^[ \t]*((it|test|describe|beforeEach|afterEach|beforeAll|afterAll)[.(].*)$
!^[ \t]*(if|else|for|while|do|switch|case|catch|return|throw|await|new|typeof|with)[ \t({].*$
!^[ \t]+[A-Za-z_$][A-Za-z0-9_$]*\(.*=>[ \t]*\{[ \t]*$
^[ \t]*((export[ \t]+)?(default[ \t]+)?(declare[ \t]+)?(abstract[ \t]+)?(async[ \t]+)?(function|class|interface|enum|namespace)[ \t*<({].*)$
^((export[ \t]+)?(const|let|var)[ \t].*)$
^[ \t]+(((public|private|protected|static|override|readonly|async|get|set)[ \t]+)*[#A-Za-z_$][A-Za-z0-9_$]*[ \t]*(<[^>]*>)?\([^;]*\{)[ \t]*$""",
    "packetswift": r"""^[ \t]*((@[A-Za-z0-9_]+(\([^)]*\))?[ \t]+)*((public|private|fileprivate|internal|open|package|static|class|final|override|mutating|nonmutating|nonisolated|convenience|required|indirect)(\([a-z]+\))?[ \t]+)*(func|init|deinit|subscript|class|struct|enum|extension|protocol|actor)[ \t(<?{].*)$""",
}

Line = tuple  # number in the reviewed version, sign, text


class Git:
    def __init__(self, repo: str, attributes: str):
        self.repo = repo
        self.base = ["git", "--literal-pathspecs", "-C", repo, "-c", "core.quotePath=false", "-c", "diff.suppressBlankEmpty=false", "-c", f"core.attributesFile={attributes}"]
        for name, pattern in FUNCTION_START.items():
            self.base += ["-c", f"diff.{name}.xfuncname={pattern}"]

    def __call__(self, *args: str, ok: tuple[int, ...] = (0,)) -> str:
        p = subprocess.run([*self.base, *args], stdin=subprocess.DEVNULL, capture_output=True)
        if p.returncode not in ok:
            sys.exit(f"git {' '.join(args)}: {p.stderr.decode('utf-8', 'replace').strip()}")
        return p.stdout.decode("utf-8", "replace")

    def diff(self, *args: str, ok: tuple[int, ...] = (0,)) -> str:
        return self("diff", "--no-ext-diff", "--no-textconv", "--no-color", "-M", *args, ok=ok)


def revisions(git: Git, preview: dict) -> list[str]:
    """The two sides of the diff, the same ones `ocr` used. A dirty tree has only the first one."""
    if preview["mode"] == "range":
        return [preview.get("merge_base") or preview["from"], preview["to"]]
    if preview["mode"] == "commit":
        commit = preview["commit"]
        parent = git("rev-parse", "--verify", "--quiet", f"{commit}^", ok=(0, 1)).strip()
        return [parent or git("hash-object", "-t", "tree", "--stdin").strip(), commit]
    return ["HEAD"]


def parse(diff: str) -> tuple[list[str], list[tuple[str, list[Line]]]]:
    """Notes without line content (mode change, binary) and the hunks. Hunks are read by their line counts, a removed `-- x` looks like a header."""
    notes, hunks = [], []
    lines = diff.split("\n")  # not splitlines(), it also breaks at form feeds and shifts the numbers
    i = 0
    while i < len(lines):
        m = re.match(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)", lines[i])
        if not m:
            if re.match(r"(old mode|new mode|Binary files|rename from|deleted file)", lines[i]):
                notes.append(lines[i])
            i += 1
            continue
        old, number, new = int(m[1] or 1), int(m[2]), int(m[3] or 1)
        body: list[Line] = []
        i += 1
        while old or new or lines[i].startswith("\\"):
            sign, text = lines[i][:1], lines[i][1:]
            i += 1
            if sign == "\\":
                continue
            body.append((None if sign == "-" else number, sign, text))
            old -= sign != "+"
            new -= sign != "-"
            number += sign != "-"
        hunks.append((m[4], body))
    return notes, hunks


def cut_middle(body: list[Line]) -> list[Line]:
    """Leaves out the unchanged middle of a huge function and says which lines are missing."""
    if sum(sign == " " for _, sign, _ in body) <= MAX_CONTEXT:
        return body
    out: list[Line] = []
    run: list[Line] = []
    for line in [*body, (None, "end", "")]:
        if line[1] == " ":
            run.append(line)
            continue
        if len(run) > 2 * KEEP + 1:
            run[KEEP:-KEEP] = [(None, "~", f"lines {run[KEEP][0]}-{run[-KEEP - 1][0]} are unchanged and not shown")]
        out += [*run, line]
        run = []
    return out[:-1]


def render(notes: list[str], hunks: list[tuple[str, list[Line]]]) -> list[str]:
    width = max((len(str(n)) for _, body in hunks for n, _, _ in body if n), default=1)
    out = list(notes)
    for where, body in hunks:
        out.append(f"@@ {where}".rstrip())
        for number, sign, text in cut_middle(body):
            if len(text) > MAX_LINE:
                text = f"{text[:MAX_LINE]} ~[{len(text) - MAX_LINE} more characters]"
            out.append(f"{number or '':>{width}} {sign}{text}")
    return out


def split(files: list[tuple[str, list[str]]], limit: int) -> list[str]:
    """Packs files into parts. A file that does not fit goes on in the next part under its own title."""
    parts: list[list[str]] = [[]]
    size = 0
    for title, lines in files:
        whole = len(title) + sum(len(x) + 1 for x in lines) + 2
        if size + whole > limit and size > limit // 2:
            parts.append([])
            size = 0
        for i, line in enumerate([title, *lines]):
            if size and size + len(line) + 1 > limit:
                parts.append([] if i == 0 else [f"{title} (continued)"])
                size = len(title) + 13 if i else 0
            parts[-1].append(line)
            size += len(line) + 1
    return ["\n".join(p) + "\n" for p in parts if p]


def files_to_review(preview: dict) -> dict[str, dict]:
    """What `ocr` selected and the code, contracts and configuration it does not know, such as `.wit`, `go.mod` or `.entitlements`."""
    unknown = [f for f in preview.get("excluded_files") or [] if f["exclude_reason"] == "unsupported_ext" and not NOT_CODE.search(f["path"])]
    return {f["path"]: f for f in [*preview["reviewable_files"], *unknown]}


def renames(git: Git, revs: list[str]) -> dict[str, str]:
    """New names of moved files and the old ones."""
    names = git.diff("--diff-filter=R", "--name-status", "-z", *revs).split("\0")
    return dict(zip(names[2::3], names[1::3]))


def change(git: Git, revs: list[str], old: dict[str, str], path: str, *options: str) -> tuple[list[str], list[tuple[str, list[Line]]]]:
    text = git.diff(*options, *revs, "--", *filter(None, [old.get(path), path]))
    if not text and len(revs) == 1 and os.path.lexists(os.path.join(git.repo, path)):
        text = git.diff(*options, "--no-index", "--", "/dev/null", path, ok=(0, 1))  # untracked file
    return parse(text)


def only_new(git: Git, preview: dict, revs: list[str], since: str, paths: list[str]) -> list[str]:
    """Files that are not the same as in the last review because of this pull request. What a rebase or a merge brought from the base branch is no news, so the patches have to differ too."""
    if preview["mode"] != "range":
        sys.exit("--since needs a preview made with --from and --to")
    if git("cat-file", "-t", since, ok=(0, 128)).strip() != "commit":
        sys.exit(f"commit {since} is not in this repository, fetch it or review without --since")
    touched = set(git.diff("--name-only", "-z", since, revs[1]).split("\0"))
    paths = [path for path in paths if path in touched]
    before = [git("merge-base", preview["from"], since).strip(), since]
    old, old_before = renames(git, revs), renames(git, before)

    def edits(side: list[str], moved: dict[str, str], path: str) -> tuple[list[str], list[Line]]:
        notes, hunks = change(git, side, moved, path, "-U0")
        return notes, [line[1:] for _, body in hunks for line in body]  # without the numbers, code above may have moved them

    def is_new(path: str) -> bool:
        return edits(revs, old, path) != edits(before, old_before, path)

    with ThreadPoolExecutor(8) as pool:
        return [path for path, new in zip(paths, pool.map(is_new, paths)) if new]


def assign(areas: dict[str, list[str]] | None, known: dict[str, dict], paths: list[str]) -> dict[str, list[str]]:
    """Makes sure that every file is in exactly one area. Known files without news may be listed and are left out."""
    if areas is None:
        areas = {"all": paths}
    listed = Counter(path for files in areas.values() for path in files)
    problems = [f"not a file to review: {p}" for p in listed if p not in known]
    problems += [f"in no area: {p}" for p in paths if p not in listed]
    problems += [f"in more than one area: {p}" for p, n in listed.items() if n > 1]
    if problems:
        sys.exit("\n".join(problems))
    wanted = set(paths)
    areas = {name: [p for p in files if p in wanted] for name, files in areas.items()}
    return {name: files for name, files in areas.items() if files}


def nearest(path: str, areas: dict[str, list[str]]) -> list[str]:
    """Areas with the files that are closest to this one in the directory tree."""
    folder = path.split("/")[:-1]
    shared = {name: max(len(os.path.commonprefix([folder, p.split("/")[:-1]])) for p in files) for name, files in areas.items()}
    best = max(shared.values())
    return [name for name, depth in shared.items() if depth == best]


def language_rules(ocr: str, preview: dict, revs: list[str], paths: list[str]) -> list[dict]:
    """Rule groups of `ocr delegate rule`, each with its `pattern`, `rule` text and `files`."""
    side = {"range": ["--from", revs[0], "--to", revs[-1]], "commit": ["-c", revs[-1]]}.get(preview["mode"], [])
    cmd = [ocr, "delegate", "rule", "--format", "json", "--repo", preview["repository"], *side, "--", *paths]
    search = [os.path.dirname(ocr), os.environ.get("PATH")]  # the npm version is a script for the `node` next to it
    env = {**os.environ, "PATH": os.pathsep.join(filter(None, search))}
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or f"exit code {p.returncode}")
    return json.loads(p.stdout)["groups"]


def main() -> None:
    ap = argparse.ArgumentParser(description="Build review packets from `ocr delegate preview --format json`")
    ap.add_argument("--preview", required=True, help="JSON file written by `ocr delegate preview --format json`")
    ap.add_argument("--areas", help="JSON file that maps area names to lists of files")
    ap.add_argument("--since", help="commit of the last review, only what changed after it goes into the packet")
    ap.add_argument("--ocr", default=shutil.which("ocr"), help="path to `ocr`, the one from PATH by default")
    ap.add_argument("--out", help="new or empty directory for the parts, a temporary one by default")
    ap.add_argument("--part-chars", type=int, default=PART_CHARS, help="maximum size of one part")
    args = ap.parse_args()

    preview = json.loads(pathlib.Path(args.preview).read_text(encoding="utf-8"))
    areas = json.loads(pathlib.Path(args.areas).read_text(encoding="utf-8")) if args.areas else None
    entries = files_to_review(preview)
    others = {f["path"]: f for f in preview.get("excluded_files") or [] if f["path"] not in entries}
    warnings: list[str] = []

    with tempfile.TemporaryDirectory() as tmp:
        attributes = pathlib.Path(tmp, "attributes")
        attributes.write_text("".join(f"*.{ext} diff={name}\n" for name, exts in DRIVERS.items() for ext in exts.split()), encoding="utf-8")
        git = Git(preview["repository"], str(attributes))
        revs = revisions(git, preview)
        paths = [*entries, *others]
        if args.since:
            paths = only_new(git, preview, revs, args.since, paths)
        others = {p: others[p] for p in paths if p in others}
        paths = [p for p in paths if p in entries]
        areas = assign(areas, entries, paths)
        shown = [args.since, revs[1]] if args.since else revs
        old = renames(git, shown)
        changed = Counter()

        def size(hunks: list[tuple[str, list[Line]]]) -> tuple[int, int]:
            count = Counter(line[1] for _, body in hunks for line in body)
            return count["+"], count["-"]

        def packet(path: str) -> tuple[str, list[str]]:
            entry = entries[path]
            notes, hunks = change(git, shown, old, path, "-W")
            added, removed = size(hunks)
            changed[path] = added + removed
            if not args.since and (added, removed) != (entry["insertions"], entry["deletions"]):
                warnings.append(f"{path}: packet has +{added} -{removed}, preview says +{entry['insertions']} -{entry['deletions']}")
            return f"=== {path} ({entry['status']}, +{added} -{removed})", render(notes, hunks)

        def listed(path: str) -> str:
            added, removed = size(change(git, shown, old, path, "-U0")[1])
            return f"{path} ({others[path]['status']}, +{added} -{removed}, {others[path]['exclude_reason']})"

        with ThreadPoolExecutor(8) as pool:
            files = dict(zip(paths, pool.map(packet, paths)))
            names = dict(zip(others, pool.map(listed, others)))

    rules: list[dict] = []
    try:
        if paths:
            rules = language_rules(args.ocr or "ocr", preview, revs, paths)
    except (OSError, RuntimeError, ValueError) as e:
        warnings.append(f"the packet has no language rules, ocr failed: {e}")

    if args.out:
        out = pathlib.Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        if any(out.iterdir()):
            sys.exit(f"{out} is not empty, old parts would mix with new ones")
    else:
        parent = pathlib.Path(tempfile.gettempdir(), "code-review")
        parent.mkdir(exist_ok=True)
        out = pathlib.Path(tempfile.mkdtemp(prefix="packet-", dir=parent))

    summary: dict = {"base": revs[0], "head": revs[1] if len(revs) > 1 else "working tree"}
    if args.since:
        summary.update(since=args.since, new_lines=sum(changed.values()), all_lines=sum(f["insertions"] + f["deletions"] for f in entries.values()))
    summary.update(areas={}, only_listed=Counter(f["exclude_reason"] for f in others.values()), warnings=warnings)
    closest = {path: nearest(path, areas) for path in names} if areas else {}
    marks = "+ added, - removed" + (f" since {args.since[:7]}" if args.since else "")
    for i, (name, members) in enumerate(areas.items(), 1):
        mine = set(members)
        text = [line for g in rules if mine & set(g["files"]) for line in (f"## {g['pattern']}", *g["rule"].split("\n"), "")]
        blocks = [("--- checklist for the languages of this packet", [CHECKLIST, "", *text])] if text else []
        near = [names[path] for path, best in closest.items() if name in best]
        if near:
            blocks.append(("--- changed files that are only listed", [*near, ""]))
        texts = split(blocks + [files[p] for p in members], args.part_chars - 200)
        slug = re.sub(r"[^\w.-]+", "-", name)
        parts = []
        for n, text in enumerate(texts, 1):
            path = out / f"{i:02d}-{slug}-{n:02d}.txt"
            path.write_text(f"Packet {name}, part {n} of {len(texts)}. Number = line in the reviewed version, {marks}, ~ cut.\n\n{text}", encoding="utf-8")
            parts.append(str(path))
        summary["areas"][name] = {"files": len(members), "chars": sum(map(len, texts)), "parts": parts}
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
