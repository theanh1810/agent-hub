#!/usr/bin/env python3
"""test-integrity.py (--base REF | --base-dir DIR) [--root DIR] [--frozen FILE]: did the run weaken the tests?

Compares the test files of the baseline (a git ref, default HEAD with --base, or a baseline folder) with the working
tree under --root. One line per problem, never file content:
  deleted · fewer tests · fewer assertions · new skip marker (skip, xfail, only, todo) · snapshot changed ·
  unsupported (a changed test file whose language has no counter) · frozen changed (a --frozen line `sha256  path`
  whose file differs or is gone).
Languages: Python, JS/TS, Go, Dart, bats. A test file with only new tests passes. Code files under tests/, test/,
__tests__/ or spec/ (helpers, fixtures) count as test files. A deleted file whose test names all reappear in another
new or changed test file, whose assertions total at least the deleted file's, is `moved`, a notice, not a problem.
The caller passes the run baseline (`extra.baseline`) as --base; HEAD is the default only when none is given. HEAD holds
no run commits before the change commit (one commit per change, made after Approve), so --base stays the run baseline.
Exit codes: 0 clean · 1 problems · 2 usage error, or a baseline that cannot be read.

Known gaps (not checked here; the reviewer covers what it can):
  - an assertion rewritten to always pass (`assert True`) keeps every count
  - a parametrized case list shortened, or a loop that runs fewer cases; the count of `def test`/`it(` is unchanged
    (such a cut needs the user's words, like `agent-hub freeze release`)
  - a test config or runner flag change (pytest.ini, jest.config, a `-k` filter, a CI test command)
  - a test whose body is emptied while its assert line stays; a mock that replaces the code under test
  - padding unrelated asserts into a replacement file defeats the `moved` rule (assertions are only totalled; a heuristic limit)
  - counts come from regexes, so a marker in a string or comment counts, and a macro-built test is missed
"""
import argparse
import fnmatch
import hashlib
import os
import re
import subprocess
import sys

TEST_DIRS = {"tests", "test", "__tests__", "spec", "specs"}
CODE_EXT = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".dart", ".rb"}
TEST_GLOBS = ("test_*.py", "*_test.py", "*_test.go", "*.test.*", "*.spec.*", "*_test.dart", "*.bats", "*_test.*", "conftest.py")
SKIP_DIRS = {".git", "node_modules", ".cm-tmp", ".venv", "venv", "__pycache__", "dist", "build"}
JS = (r"\b(?:it|test)(?:\.each\b[^(]*)?\s*\(", r"\bexpect\s*\(", r"\b(?:it|test|describe)\.(?:skip|only|todo|fails)\b|\bx(?:it|test|describe)\s*\(|\bf(?:it|describe)\s*\(")
LANGS = {
    ".py": (r"(?m)^\s*(?:async\s+)?def test", r"\bassert\b|\.assert\w+\(|pytest\.raises", r"pytest\.mark\.(?:skip|xfail)|unittest\.skip|\bskipTest\(|pytest\.skip\("),
    ".go": (r"(?m)^func Test\w+", r"\bt\.(?:Error|Errorf|Fatal|Fatalf|Fail)\b|\bassert\.|\brequire\.", r"\bt\.Skip"),
    ".dart": (r"\btest\s*\(", r"\bexpect\s*\(", r"\bskip\s*:"),
    ".bats": (r"(?m)^@test", r"\[\[|\[ |\brun\b", r"\bskip\b"),
}
for _ext in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
    LANGS[_ext] = JS


def is_test(rel):
    base = os.path.basename(rel)
    if TEST_DIRS & set(rel.split("/")[:-1]) and os.path.splitext(rel)[1] in CODE_EXT:
        return True
    return any(fnmatch.fnmatch(base, g) for g in TEST_GLOBS) or "__snapshots__" in rel.split("/") or base.endswith(".snap")


def is_snapshot(rel):
    return "__snapshots__" in rel.split("/") or rel.endswith(".snap")


def walk(root):
    out = []
    for here, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        out += [os.path.relpath(os.path.join(here, f), root).replace(os.sep, "/") for f in files]
    return out


def read(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


class BadBaseline(Exception):
    pass


def baseline(args):
    """{relative path: bytes} of the baseline's test files; BadBaseline when it cannot be read."""
    if args.base_dir:
        if not os.path.isdir(args.base_dir):
            raise BadBaseline("baseline folder %s not found" % args.base_dir)
        return {r: read(os.path.join(args.base_dir, r)) for r in walk(args.base_dir) if is_test(r)}
    ref = args.base or "HEAD"
    ls = subprocess.run(["git", "ls-tree", "-r", ref], cwd=args.root, capture_output=True)
    if ls.returncode:
        raise BadBaseline("cannot list %s: %s" % (ref, ls.stderr.decode(errors="replace").strip()))
    blobs = {}
    for line in ls.stdout.decode(errors="replace").splitlines():
        meta, _, rel = line.partition("\t")
        parts = meta.split()
        if len(parts) == 3 and parts[1] == "blob" and is_test(rel):
            blobs[rel] = parts[2]
    out = {}
    if blobs:   # one pass: `git cat-file --batch` prints `<sha> blob <size>` then the content
        cat = subprocess.run(["git", "cat-file", "--batch"], cwd=args.root, capture_output=True, input="".join(s + "\n" for s in blobs.values()).encode())
        data, pos = cat.stdout, 0
        by_sha = {}
        while pos < len(data):
            end = data.index(b"\n", pos)
            head = data[pos:end].split()
            if len(head) != 3:
                by_sha[head[0].decode()] = None
                pos = end + 1
                continue
            size = int(head[2])
            by_sha[head[0].decode()] = data[end + 1:end + 1 + size]
            pos = end + 1 + size + 1
        out = {rel: by_sha.get(sha) for rel, sha in blobs.items()}
    return out


def counts(rel, data):
    spec = LANGS.get(os.path.splitext(rel)[1])
    if spec is None:
        return None
    text = data.decode("utf-8", errors="replace")
    return tuple(len(re.findall(p, text)) for p in spec)


def test_names(rel, data):
    """The test names a file declares (py, js/ts, go); empty for other languages and for None."""
    if data is None:
        return set()
    text = data.decode("utf-8", errors="replace")
    ext = os.path.splitext(rel)[1]
    if ext == ".py":
        return set(re.findall(r"(?m)^\s*(?:async\s+)?def (test\w*)", text))
    if ext == ".go":
        return set(re.findall(r"(?m)^func (Test\w+)", text))
    if ext in LANGS:
        return set(re.findall(r"\b(?:it|test)\s*\(\s*['\"`]([^'\"`]+)", text))
    return set()


def compare(args):
    problems = []
    before = baseline(args)
    current = [r for r in walk(args.root) if is_test(r)]
    seen = asserts = None
    for rel, old in sorted(before.items()):
        new = read(os.path.join(args.root, rel))
        if new is None:
            wanted = test_names(rel, old)
            if seen is None:
                seen, asserts = set(), 0
                for r in current:
                    data = read(os.path.join(args.root, r))
                    if data is not None and data != before.get(r):
                        seen |= test_names(r, data)
                        asserts += (counts(r, data) or (0, 0))[1]
            if wanted and wanted <= seen and asserts >= (counts(rel, old) or (0, 0))[1]:
                print("moved: %s" % rel)
            else:
                problems.append("deleted: %s" % rel)
        elif old is not None and new != old:
            if is_snapshot(rel):
                problems.append("snapshot changed: %s" % rel)
                continue
            a, b = counts(rel, old), counts(rel, new)
            if a is None:
                problems.append("unsupported: %s" % rel)
                continue
            for label, i in (("fewer tests", 0), ("fewer assertions", 1)):
                if b[i] < a[i]:
                    problems.append("%s: %s (%d -> %d)" % (label, rel, a[i], b[i]))
            if b[2] > a[2]:
                problems.append("new skip marker: %s" % rel)
    for rel in sorted(r for r in walk(args.root) if is_test(r) and r not in before and not is_snapshot(r)):
        found = counts(rel, read(os.path.join(args.root, rel)) or b"")
        if found and found[2]:
            problems.append("new skip marker: %s" % rel)
    return problems


def frozen_problems(path, root):
    out = []
    try:
        with open(path, encoding="utf-8") as fh:
            lines = [ln.rstrip("\n") for ln in fh if ln.strip()]
    except OSError as exc:
        return ["frozen list unreadable: %s" % exc.strerror]
    for ln in lines:
        digest, _, rel = ln.partition("  ")
        data = read(os.path.join(root, rel))
        if data is None or hashlib.sha256(data).hexdigest() != digest:
            out.append("frozen changed: %s" % rel)
    return out


def main(argv):
    ap = argparse.ArgumentParser(prog="test-integrity", description=__doc__.split("\n")[0])
    ap.add_argument("--base", help="git ref of the baseline")
    ap.add_argument("--base-dir", help="folder holding the baseline tree")
    ap.add_argument("--root", default=".")
    ap.add_argument("--frozen", help="frozen-tests.txt (`sha256  path` lines)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    if not (args.base or args.base_dir or args.frozen):
        print("usage: test-integrity.py (--base REF | --base-dir DIR) [--root DIR] [--frozen FILE]", file=sys.stderr)
        return 2
    try:
        problems = compare(args) if (args.base or args.base_dir) else []
    except BadBaseline as exc:
        print("test-integrity: %s" % exc, file=sys.stderr)
        return 2
    if args.frozen:
        problems += frozen_problems(args.frozen, args.root)
    for line in problems:
        print(line)
    if problems:
        print("%d problem(s)" % len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
