#!/usr/bin/env python3
"""Tests for skills/code-review/scripts/review_packet.py on small throwaway git repositories."""

from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
PACKET = pathlib.Path(os.environ.get("REVIEW_PACKET", REPO_ROOT / "skills" / "code-review" / "scripts" / "review_packet.py"))


def function(ext: str, name: str) -> list[str]:
    """One 30-line function as it looks inside a type, with its name in every line."""
    body = [f"{name}_{i}" for i in range(28)]
    return {
        "rs": [f"    pub fn {name}(&self) {{", *[f"        {x}();" for x in body], "    }"],
        "go": [f"func (s *Store) {name}() {{", *[f"\t{x}()" for x in body], "}"],
        "py": [f"    def {name}(self):", *[f"        {x}()" for x in body], f"        return {name}_end"],
        "ts": [f"  async {name}(id: string): Promise<void> {{", *[f"    {x}();" for x in body], "  }"],
        "swift": [f"    private func {name}() -> Int {{", *[f"        {x}()" for x in body], "    }"],
    }[ext]


WRAPPERS = {"rs": ("impl Store {", "}"), "go": ("package a", ""), "py": ("class Store:", ""), "ts": ("export class Store {", "}"), "swift": ("struct Store {", "}")}


# Stands in for `ocr delegate rule`: one rule per file extension, and it writes down how it was called.
# Like the npm version it is a script for an interpreter that is next to it and not in PATH.
FAKE_OCR = """#!/usr/bin/env node-next-to-ocr
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
flags, paths = sys.argv[1:sys.argv.index("--")], sys.argv[sys.argv.index("--") + 1:]
open(os.path.join(here, "ocr.calls"), "a").write(json.dumps(flags) + "\\n")
kinds = sorted({os.path.splitext(p)[1] for p in paths})
print(json.dumps({"groups": [{"pattern": "**/*" + k, "rule": "rule for " + k + "\\nsecond line", "files": [p for p in paths if p.endswith(k)]} for k in kinds if k in (".go", ".rs")]}))
"""


class ReviewPacketTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = pathlib.Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.runs = 0
        self.ocr = self.tmp / "ocr"
        self.ocr.write_text(FAKE_OCR)
        node = self.tmp / "node-next-to-ocr"
        node.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        for file in (self.ocr, node):
            file.chmod(0o755)
        self.git("init", "-q", "-b", "main")

    def git(self, *args: str) -> str:
        cmd = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()

    def write(self, path: str, lines: list[str], end: str = "\n") -> None:
        file = self.repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(("\n".join(lines) + end).encode())

    def commit(self) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")
        return self.git("rev-parse", "HEAD")

    def preview(self, files: dict[str, tuple[int, int]], status: str = "modified", **mode: str) -> dict:
        entries = [{"path": p, "status": status, "insertions": a, "deletions": d} for p, (a, d) in files.items()]
        return {"repository": str(self.repo), "reviewable_files": entries, "excluded_files": [], **mode}

    def branch_preview(self, head: str) -> dict:
        """What `ocr delegate preview --from main --to <head>` says."""
        base = self.git("merge-base", "main", head)
        files = {p: (int(a), int(d)) for a, d, p in (x.split("\t") for x in self.git("diff", "--numstat", base, head).splitlines())}
        return self.preview(files, mode="range", merge_base=base, to=head, **{"from": "main"})

    def run_packet(self, preview: dict, *args: str, areas: dict | None = None) -> subprocess.CompletedProcess:
        self.runs += 1
        file = self.tmp / f"preview{self.runs}.json"
        file.write_text(json.dumps(preview))
        cmd = [sys.executable, str(PACKET), "--preview", str(file), *args]
        if "--out" not in args:
            cmd += ["--out", str(self.tmp / f"out{self.runs}")]
        if "--ocr" not in args:
            cmd += ["--ocr", str(self.ocr)]
        if areas is not None:
            (self.tmp / f"areas{self.runs}.json").write_text(json.dumps(areas))
            cmd += ["--areas", str(self.tmp / f"areas{self.runs}.json")]
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60)

    def packet(self, preview: dict, *args: str) -> tuple[dict, list[str]]:
        p = self.run_packet(preview, *args)
        self.assertEqual(p.returncode, 0, p.stderr)
        summary = json.loads(p.stdout)
        return summary, [pathlib.Path(x).read_bytes().decode() for area in summary["areas"].values() for x in area["parts"]]

    @staticmethod
    def titles(parts: list[str]) -> list[str]:
        """Files of a packet without the block of rules."""
        return [m[1] for part in parts for m in re.finditer(r"^=== (\S+) \(\w+, \+\d+ -\d+\)$", part, re.M)]

    @staticmethod
    def rows(parts: list[str]) -> list[tuple[int | None, str, str]]:
        found = [re.match(r"( *\d*) ([ +~-])(.*)", line, re.S) for part in parts for line in part.split("\n")[2:]]
        return [(int(m[1]) if m[1].strip() else None, m[2], m[3]) for m in found if m]

    def test_keeps_every_changed_line_with_its_number(self) -> None:
        far = [f"row {i}" for i in range(50)]  # puts the changes into two hunks, the second one is shifted by a line
        old = ["select 1;", *far, "-- old comment", "a\x0cb", "keep", "tail"]
        new = ["first", "select 1;", *far, "++ looks like a header", "a\x0cb", "keep", "+new", "tail", "no newline at the end"]
        self.write("q.sql", old)
        base = self.commit()
        self.write("q.sql", new, end="")
        head = self.commit()
        summary, parts = self.packet(self.preview({"q.sql": (4, 1)}, mode="range", merge_base=base, to=head, **{"from": base}))
        rows = self.rows(parts)
        self.assertEqual([t for _, s, t in rows if s == "-"], ["-- old comment"])
        self.assertEqual([t for _, s, t in rows if s == "+"], ["first", "++ looks like a header", "+new", "no newline at the end"])
        for number, sign, text in rows:
            if sign != "-":
                self.assertEqual(text, new[number - 1])
        self.assertEqual(sum(line.startswith("@@") for part in parts for line in part.split("\n")), 2)
        self.assertEqual(summary["warnings"], [])

    def test_shows_the_whole_function_without_its_neighbours(self) -> None:
        def code(ext: str, change: str = "") -> list[str]:
            top, bottom = WRAPPERS[ext]
            lines = [top, *function(ext, "Before"), "", *function(ext, "Middle"), "", *function(ext, "After"), bottom]
            return [x.replace("Middle_14", change or "Middle_14") for x in lines]

        for ext in WRAPPERS:
            self.write(f"a.{ext}", code(ext))
        base = self.commit()
        for ext in WRAPPERS:
            self.write(f"a.{ext}", code(ext, "changed"))
        head = self.commit()
        for ext in WRAPPERS:
            with self.subTest(ext):
                _, parts = self.packet(self.preview({f"a.{ext}": (1, 1)}, mode="range", merge_base=base, to=head))
                shown = [t for _, s, t in self.rows(parts) if s != "-"]
                for line in function(ext, "Middle"):
                    self.assertIn(line.replace("Middle_14", "changed"), shown)
                self.assertFalse([t for t in shown if "Before_10" in t or "After_10" in t])

    def test_cuts_a_huge_function_and_names_the_hidden_lines(self) -> None:
        code = ["fn huge() {", *[f"    step({i});" for i in range(1000)], "}"]
        self.write("h.rs", code)
        base = self.commit()
        code[600] = "    changed();"
        self.write("h.rs", code)
        head = self.commit()
        _, parts = self.packet(self.preview({"h.rs": (1, 1)}, mode="range", merge_base=base, to=head))
        rows = self.rows(parts)
        shown = {n for n, s, _ in rows if n}
        cuts = [tuple(map(int, re.findall(r"\d+", t))) for _, s, t in rows if s == "~"]
        self.assertEqual(len(cuts), 2)
        for first, last in cuts:
            self.assertFalse(shown & set(range(first, last + 1)))
        hidden = {n for first, last in cuts for n in range(first, last + 1)}
        self.assertEqual(shown | hidden, set(range(1, len(code) + 1)))
        self.assertLessEqual({1, 2, 590, 601, 610, len(code)}, shown)

    def test_parts_fit_the_limit_and_lose_nothing(self) -> None:
        for name in ("a.txt", "b.txt"):
            self.write(name, [f"{name} line {i} " + "x" * (i % 50) for i in range(300)])
        head = self.commit()
        preview = self.preview({"a.txt": (300, 0), "b.txt": (300, 0)}, status="added", mode="commit", commit=head)
        _, one = self.packet(preview, "--part-chars", "1000000")
        _, many = self.packet(preview, "--part-chars", "3000")
        self.assertEqual(len(one), 1)
        self.assertGreater(len(many), 5)
        self.assertLessEqual(max(map(len, many)), 3000)
        self.assertEqual(self.rows(many), self.rows(one))
        for part in many:  # .txt has no rules here, so every part starts with a file
            title = part.split("\n")[2]
            self.assertTrue(title.startswith("=== "), title)
            self.assertIn(title.split()[1] + " line", part.split("\n")[4])

    def test_areas_have_to_cover_every_file_once(self) -> None:
        self.write("a.go", ["package a"])
        self.write("b.go", ["package a"])
        preview = self.preview({"a.go": (1, 0), "b.go": (1, 0)}, status="added", mode="commit", commit=self.commit())
        for areas, message in (
            ({"one": ["a.go"]}, "in no area: b.go"),
            ({"one": ["a.go", "b.go", "c.go"]}, "not a file to review: c.go"),
            ({"one": ["a.go", "b.go"], "two": ["a.go"]}, "in more than one area: a.go"),
        ):
            p = self.run_packet(preview, areas=areas)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(message, p.stderr)
        good = self.run_packet(preview, areas={"core/api": ["a.go"], "core api": ["b.go"]})
        parts = [x for area in json.loads(good.stdout)["areas"].values() for x in area["parts"]]
        self.assertEqual(len(set(parts)), 2)
        self.assertIn("a.go", pathlib.Path(parts[0]).read_text())
        self.assertIn("b.go", pathlib.Path(parts[1]).read_text())

    def test_rename_shows_only_what_changed(self) -> None:
        lines = [f"line {i}" for i in range(50)]
        self.write("old.txt", lines)
        base = self.commit()
        self.git("mv", "old.txt", "new.txt")
        self.write("new.txt", lines[:20] + ["other"] + lines[21:])
        head = self.commit()
        summary, parts = self.packet(self.preview({"new.txt": (1, 1)}, status="renamed", mode="range", merge_base=base, to=head))
        self.assertEqual([(s, t) for _, s, t in self.rows(parts) if s in "+-"], [("-", "line 20"), ("+", "other")])
        self.assertIn("rename from old.txt", parts[0])
        self.assertEqual(summary["warnings"], [])

    def test_dirty_tree_has_staged_unstaged_and_untracked_changes(self) -> None:
        self.write("a.go", ["package a", "", "var x = 1", "", "var y = 1"])
        self.commit()
        self.write("a.go", ["package a", "", "var x = 2", "", "var y = 1"])
        self.git("add", "a.go")
        self.write("a.go", ["package a", "", "var x = 2", "", "var y = 2"])
        self.write("new.go", ["package a", "var z = 3"])
        preview = self.preview({"a.go": (2, 2), "new.go": (2, 0)}, mode="workspace")
        summary, parts = self.packet(preview)
        self.assertEqual([t for _, s, t in self.rows(parts) if s == "+"], ["var x = 2", "var y = 2", "package a", "var z = 3"])
        self.assertEqual((summary["head"], summary["warnings"]), ("working tree", []))

    def test_leaves_out_what_happened_on_the_base_branch_meanwhile(self) -> None:
        self.write("a.txt", ["one", *["-"] * 20, "two"])
        fork = self.commit()
        self.git("checkout", "-q", "-b", "feature")
        self.write("a.txt", ["one", *["-"] * 20, "feature"])
        head = self.commit()
        self.git("checkout", "-q", "main")
        self.write("a.txt", ["main moved on", *["-"] * 20, "two"])
        self.commit()
        _, parts = self.packet(self.preview({"a.txt": (1, 1)}, mode="range", merge_base=fork, to=head, **{"from": "main"}))
        self.assertEqual([(s, t) for _, s, t in self.rows(parts) if s in "+-"], [("-", "two"), ("+", "feature")])

    def test_reads_names_literally(self) -> None:
        names = ["pages/[id].ts", "pages/i.ts", "имя файла.go"]
        for name in names:
            self.write(name, ["old " + name])
        base = self.commit()
        for name in names:
            self.write(name, ["new " + name])
        head = self.commit()
        summary, parts = self.packet(self.preview({n: (1, 1) for n in names}, mode="range", merge_base=base, to=head))
        self.assertEqual([t for _, s, t in self.rows(parts) if s == "+"], ["new " + n for n in names])
        self.assertEqual(summary["warnings"], [])

    def test_first_commit_is_shown_in_full(self) -> None:
        self.write("a.go", ["package a", "var x = 1"])
        summary, parts = self.packet(self.preview({"a.go": (2, 0)}, status="added", mode="commit", commit=self.commit()))
        self.assertEqual(self.rows(parts), [(1, "+", "package a"), (2, "+", "var x = 1")])
        self.assertEqual(summary["warnings"], [])

    def test_later_round_shows_only_what_is_new(self) -> None:
        for name in ("a.txt", "b.txt", "c.txt"):
            self.write(name, [f"{name} {i}" for i in range(40)])
        self.commit()
        self.git("checkout", "-q", "-b", "feature")
        for name in ("a.txt", "b.txt"):
            self.write(name, ["reviewed", *[f"{name} {i}" for i in range(1, 40)]])
        reviewed = self.commit()
        self.write("b.txt", ["reviewed", *[f"b.txt {i}" for i in range(1, 39)], "fixed"])
        head = self.commit()
        areas = {"one": ["a.txt"], "two": ["b.txt"]}
        p = self.run_packet(self.branch_preview(head), "--since", reviewed, areas=areas)
        summary = json.loads(p.stdout)
        self.assertEqual(list(summary["areas"]), ["two"])
        part = pathlib.Path(summary["areas"]["two"]["parts"][0]).read_text()
        self.assertEqual([(s, t) for _, s, t in self.rows([part]) if s in "+-"], [("-", "b.txt 39"), ("+", "fixed")])
        self.assertIn(f"since {reviewed[:7]}", part.split("\n")[0])
        self.assertEqual((summary["since"], summary["new_lines"], summary["all_lines"], summary["warnings"]), (reviewed, 2, 6, []))
        self.assertEqual(json.loads(self.run_packet(self.branch_preview(head), "--since", head).stdout)["areas"], {})

    def test_rebase_or_merge_of_the_base_branch_is_not_new(self) -> None:
        lines = [f"row {i}" for i in range(60)]
        for name in ("a.txt", "b.txt"):
            self.write(name, lines)
        self.commit()
        self.git("checkout", "-q", "-b", "feature")
        self.write("a.txt", [*lines[:50], "ours", *lines[51:]])
        self.write("b.txt", [*lines[:50], "ours", *lines[51:]])
        reviewed = self.commit()
        self.git("checkout", "-q", "main")
        self.write("a.txt", ["theirs", "theirs too", *lines[1:]])
        self.write("other.txt", ["theirs"])
        self.commit()
        for how in ("merge", "rebase"):
            with self.subTest(how):
                self.git("checkout", "-q", "-B", how, reviewed)
                self.git(*(["merge", "-q", "-m", "x", "main"] if how == "merge" else ["rebase", "-q", "main"]))
                preview = self.branch_preview(self.git("rev-parse", "HEAD"))
                self.assertEqual([f["path"] for f in preview["reviewable_files"]], ["a.txt", "b.txt"])
                self.assertEqual(self.packet(preview, "--since", reviewed)[0]["areas"], {})
                self.write("b.txt", [*lines[:50], "ours, fixed", *lines[51:]])
                _, parts = self.packet(self.branch_preview(self.commit()), "--since", reviewed)
                self.assertEqual(self.titles(parts), ["b.txt"])

    def test_same_file_on_another_base_is_not_new(self) -> None:
        # a stacked pull request: what it was built on got into main as another commit, so its own patch is smaller now and the file is the same
        self.write("a.txt", ["one", *["-"] * 20, "two"])
        self.commit()
        self.git("checkout", "-q", "-b", "below")
        self.write("a.txt", ["below", *["-"] * 20, "two"])
        self.commit()
        self.git("checkout", "-q", "-b", "feature")
        self.write("a.txt", ["below", *["-"] * 20, "feature"])
        self.write("b.txt", ["feature"])
        reviewed = self.commit()
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--squash", "below")
        self.write("main.txt", ["makes this commit differ from the one on the branch"])
        self.commit()
        self.git("checkout", "-q", "feature")
        self.git("merge", "-q", "-m", "x", "main")
        self.write("b.txt", ["feature, fixed"])
        _, parts = self.packet(self.branch_preview(self.commit()), "--since", reviewed)
        self.assertEqual(self.titles(parts), ["b.txt"])

    def test_later_round_needs_a_known_commit(self) -> None:
        self.write("a.txt", ["one"])
        self.commit()
        self.git("checkout", "-q", "-b", "feature")
        self.write("a.txt", ["two"])
        p = self.run_packet(self.branch_preview(self.commit()), "--since", "f" * 40)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("is not in this repository", p.stderr)

    def test_takes_code_that_ocr_does_not_know(self) -> None:
        code = ["api/plugin.wit", "App.entitlements", "go.mod", "CMakeLists.txt", "requirements-dev.txt", "Info.plist"]
        noise = ["README.md", "Cargo.lock", "go.sum", "notes.txt", "ru.xcstrings", "tls/server.key", "cert.PEM", ".env.example", "deploy/.env.prod"]
        other = {"x_test.go": "default_path", ".npmrc": "secret_exclude", "logo.png": "binary"}
        for name in ["main.go", *code, *noise, *other]:
            self.write(name, ["text of " + name])
        head = self.commit()
        preview = self.preview({"main.go": (1, 0)}, status="added", mode="commit", commit=head)
        reasons = {**dict.fromkeys(code + noise, "unsupported_ext"), **other}
        preview["excluded_files"] = [{"path": p, "status": "added", "insertions": 1, "deletions": 0, "exclude_reason": r} for p, r in reasons.items()]
        summary, parts = self.packet(preview)
        self.assertEqual(self.titles(parts), ["main.go", *code])
        self.assertEqual(summary["warnings"], [])
        p = self.run_packet(preview, areas={"one": ["main.go"]})
        self.assertIn("in no area: api/plugin.wit", p.stderr)

    def test_lists_changed_files_that_it_does_not_show(self) -> None:
        def write(text: str) -> None:
            for name in ("core/a.go", "ui/b.go"):
                self.write(name, [text])

        listed = {"core/a_test.go": "default_path", "core/deep/x_test.go": "default_path", "ui/old.go": "deleted", "README.md": "unsupported_ext"}
        for name in listed:
            self.write(name, ["secret text of " + name])
        write("one")
        self.commit()
        self.git("checkout", "-q", "-b", "feature")
        write("two")
        for name in listed:
            self.write(name, ["changed text of " + name])
        (self.repo / "ui/old.go").unlink()
        reviewed = self.commit()

        def names(*args: str) -> tuple[dict, dict]:
            preview = self.branch_preview(self.git("rev-parse", "HEAD"))
            preview["excluded_files"] = [{**f, "exclude_reason": listed[f["path"]]} for f in preview["reviewable_files"] if f["path"] in listed]
            preview["reviewable_files"] = [f for f in preview["reviewable_files"] if f["path"] not in listed]
            summary = json.loads(self.run_packet(preview, *args, areas={"core": ["core/a.go"], "ui": ["ui/b.go"]}).stdout)
            text = {name: pathlib.Path(area["parts"][0]).read_text() for name, area in summary["areas"].items()}
            for part in text.values():
                self.assertNotIn("text of", part)
                self.assertEqual(len(self.titles([part])), 1)
            return summary["only_listed"], {name: re.findall(r"^(\S+) \(\w+, \+(\d+) -(\d+), (\w+)\)$", part, re.M) for name, part in text.items()}

        readme = ("README.md", "1", "1", "unsupported_ext")
        tests = [("core/a_test.go", "1", "1", "default_path"), ("core/deep/x_test.go", "1", "1", "default_path")]
        counts, found = names()
        self.assertEqual(counts, {"default_path": 2, "deleted": 1, "unsupported_ext": 1})
        self.assertEqual({k: sorted(v) for k, v in found.items()}, {"core": [readme, *tests], "ui": [readme, ("ui/old.go", "0", "1", "deleted")]})
        write("three")
        self.write("core/a_test.go", ["changed text of core/a_test.go", "text of a new case", "text of another one"])
        self.commit()
        self.assertEqual(names("--since", reviewed), ({"default_path": 1}, {"core": [("core/a_test.go", "2", "0", "default_path")], "ui": []}))

    def test_puts_the_rules_of_ocr_into_the_packet_of_their_files(self) -> None:
        for name in ("a.go", "b.rs", "c.wit"):
            self.write(name, ["x"])
        base = self.commit()
        for name in ("a.go", "b.rs", "c.wit"):
            self.write(name, ["y"])
        head = self.commit()
        files = dict.fromkeys(("a.go", "b.rs", "c.wit"), (1, 1))
        p = self.run_packet(self.preview(files, mode="range", merge_base=base, to=head, **{"from": base}), areas={"go": ["a.go"], "rust": ["b.rs"], "wit": ["c.wit"]})
        text = {name: pathlib.Path(area["parts"][0]).read_text() for name, area in json.loads(p.stdout)["areas"].items()}
        self.assertEqual([("rule for .go\nsecond line" in t, "rule for .rs\nsecond line" in t) for t in text.values()], [(True, False), (False, True), (False, False)])
        self.assertLess(text["go"].index("rule for .go"), text["go"].index("=== a.go"))
        self.run_packet(self.preview({"a.go": (1, 1)}, mode="commit", commit=head))
        self.write("a.go", ["z"])
        self.run_packet(self.preview({"a.go": (1, 1)}, mode="workspace"))
        common = ["delegate", "rule", "--format", "json", "--repo", str(self.repo)]
        calls = [json.loads(x) for x in (self.tmp / "ocr.calls").read_text().splitlines()]
        self.assertEqual(calls, [[*common, "--from", base, "--to", head], [*common, "-c", head], common])
        summary, parts = self.packet(self.preview({"a.go": (1, 1)}, mode="workspace"), "--ocr", str(self.tmp / "missing"))
        self.assertIn("no language rules", summary["warnings"][0])
        self.assertEqual(self.titles(parts), ["a.go"])

    def test_does_not_run_a_program_from_the_reviewed_repository(self) -> None:
        self.write("ocr", ["#!/bin/sh", "touch ran"])
        (self.repo / "ocr").chmod(0o755)
        preview = self.preview({"ocr": (2, 0)}, status="added", mode="commit", commit=self.commit())
        (self.tmp / "p.json").write_text(json.dumps(preview))
        cmd = [sys.executable, str(PACKET), "--preview", str(self.tmp / "p.json"), "--out", str(self.tmp / "out")]
        p = subprocess.run(cmd, cwd=self.repo, env={**os.environ, "PATH": "/usr/bin:/bin"}, capture_output=True, text=True)
        self.assertIn("no language rules", json.loads(p.stdout)["warnings"][0])
        self.assertFalse((self.repo / "ran").exists())

    def test_refuses_a_directory_with_old_parts(self) -> None:
        self.write("a.go", ["package a"])
        preview = self.preview({"a.go": (1, 0)}, status="added", mode="commit", commit=self.commit())
        out = str(self.tmp / "same")
        self.assertEqual(self.run_packet(preview, "--out", out).returncode, 0)
        again = self.run_packet(preview, "--out", out)
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("is not empty", again.stderr)

    def test_warns_when_the_packet_and_the_preview_disagree(self) -> None:
        self.write("a.go", ["package a"])
        summary, _ = self.packet(self.preview({"a.go": (5, 0)}, status="added", mode="commit", commit=self.commit()))
        self.assertEqual(summary["warnings"], ["a.go: packet has +1 -0, preview says +5 -0"])


if __name__ == "__main__":
    unittest.main()
