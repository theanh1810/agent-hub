#!/usr/bin/env python3
"""test-integrity.py (--base REF | --base-dir DIR) [--root DIR] [--index] [--frozen FILE]: did the run weaken the tests?

Compares the test files of the baseline (a git ref, default HEAD with --base, or a baseline folder) with the working
tree under --root, or with the staged files (--index). With --base the working tree is what git sees (tracked and
untracked, never ignored folders or nested worktrees), and during a merge a HEAD baseline is the merge of HEAD and
MERGE_HEAD (HEAD for conflicted files). One line per problem, never file content:
  deleted · fewer tests · fewer assertions · new skip marker (skip, xfail, only, todo) · snapshot changed ·
  unsupported (a changed test file whose language has no counter) · frozen changed (a --frozen line `sha256  path`
  whose file differs or is gone).
Languages: Python, JS/TS, Go, Dart, bats. A test file with only new tests passes. Code files under tests/, test/,
__tests__/ or spec/ (helpers, fixtures) count as test files. A deleted blank file is nothing. A deleted file is
`moved`, a notice, not a problem, when a new or changed test file has its bytes, or new or changed test files together
gained each of its test names (as often as it declared it) and at least as many assertions as it had, or it declares no
test name and a new test file of the same name has no lower counts.
The caller passes the run baseline (`extra.baseline`) as --base; HEAD is the default only when none is given. HEAD holds
no run commits before the change commit (one commit per change, made after Approve), so --base stays the run baseline.
Exit codes: 0 clean · 1 problems · 2 usage error, or a baseline that cannot be read.

Known gaps (not checked here; the reviewer covers what it can):
  - an assertion rewritten to always pass (`assert True`) keeps every count
  - a parametrized case list shortened, or a loop that runs fewer cases; the count of `def test`/`it(` is unchanged
    (such a cut needs the user's words, like `agent-hub freeze release`)
  - a test config or runner flag change (pytest.ini, jest.config, a `-k` filter, a CI test command)
  - a test whose body is emptied while its assert line stays; a mock that replaces the code under test
  - a file renamed and edited whose tests have no literal name (`test.each`) reads as deleted
  - padding unrelated asserts into a replacement file defeats the `moved` rule (assertions are only totalled; a heuristic limit)
  - counts come from regexes, so a marker in a string or comment counts, and a macro-built test is missed
"""
import argparse
import collections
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
DART_TEST = r"\b(?:test|testWidgets|blocTest|testGoldens)\s*(?:<[^()]*>)?\s*\("   # blocTest<Bloc, List<int>>(
LANGS = {
    ".py": (r"(?m)^\s*(?:async\s+)?def test", r"\bassert\b|\.assert\w+\(|pytest\.raises", r"pytest\.mark\.(?:skip|xfail)|unittest\.skip|\bskipTest\(|pytest\.skip\("),
    ".go": (r"(?m)^func Test\w+", r"\bt\.(?:Error|Errorf|Fatal|Fatalf|Fail)\b|\bassert\.|\brequire\.", r"\bt\.Skip"),
    ".dart": (DART_TEST, r"\b(?:expect|expectLater|verify)\s*\(", r"\bskip\s*:"),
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


def git(root, *args, **kwargs):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, **kwargs)


def listing(root, what, *args):
    """The NUL-separated records of a git listing; BadBaseline when it fails."""
    run = git(root, *args)
    if run.returncode:
        raise BadBaseline("cannot list %s: %s" % (what, run.stderr.decode(errors="replace").strip()))
    return [r for r in run.stdout.decode(errors="replace").split("\0") if r]


def tree(root, ref):
    """{relative path: blob sha} of the test files of a tree-ish."""
    out = {}
    for record in listing(root, ref, "ls-tree", "-r", "-z", ref):
        meta, _, rel = record.partition("\t")
        parts = meta.split()
        if len(parts) == 3 and parts[1] == "blob" and is_test(rel):
            out[rel] = parts[2]
    return out


def staged(root):
    """({relative path: blob sha} of the staged test files, the unmerged paths)."""
    out, unmerged = {}, set()
    for record in listing(root, "the index", "ls-files", "-s", "-z"):
        meta, _, rel = record.partition("\t")
        mode, sha, stage = meta.split()
        if stage != "0":
            unmerged.add(rel)
        elif mode != "160000" and is_test(rel):
            out[rel] = sha
    return out, unmerged


def contents(root, blobs):
    """{relative path: bytes} for {relative path: blob sha}."""
    if not blobs:
        return {}
    # one pass: `git cat-file --batch` prints `<sha> blob <size>` then the content
    data, pos = git(root, "cat-file", "--batch", input="".join(s + "\n" for s in blobs.values()).encode()).stdout, 0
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
    return {rel: by_sha.get(sha) for rel, sha in blobs.items()}


def baseline_blobs(root, ref):
    """{relative path: blob sha} of the ref; during a merge, of HEAD merged with MERGE_HEAD."""
    ours = tree(root, ref)
    if ref != "HEAD" or git(root, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode:
        return ours
    merge = git(root, "merge-tree", "--write-tree", "-z", "--name-only", "HEAD", "MERGE_HEAD")
    if merge.returncode not in (0, 1):
        return ours
    fields = merge.stdout.decode(errors="replace").split("\0")
    merged = tree(root, fields[0])
    if merge.returncode == 1:   # conflicted paths follow the tree id, up to an empty field
        prefix = git(root, "rev-parse", "--show-prefix").stdout.decode(errors="replace").strip()
        for path in fields[1:fields.index("", 1)]:
            if path.startswith(prefix):
                rel = path[len(prefix):]
                merged.pop(rel, None)
                if rel in ours:
                    merged[rel] = ours[rel]
    return merged


def baseline(args):
    """{relative path: bytes} of the baseline's test files; BadBaseline when it cannot be read."""
    if args.base_dir:
        if not os.path.isdir(args.base_dir):
            raise BadBaseline("baseline folder %s not found" % args.base_dir)
        return {r: read(os.path.join(args.base_dir, r)) for r in walk(args.base_dir) if is_test(r)}
    return contents(args.root, baseline_blobs(args.root, args.base or "HEAD"))


def working_files(args):
    """The test files of the working tree: what git sees with --base, every file with --base-dir."""
    if args.base_dir:
        found = walk(args.root)
    else:
        seen = listing(args.root, "the working tree", "ls-files", "-z", "--cached", "--others", "--exclude-standard")
        found = [r for r in seen if not SKIP_DIRS & set(r.split("/")[:-1])]
    return [r for r in found if is_test(r)]


def counts(rel, data):
    spec = LANGS.get(os.path.splitext(rel)[1])
    if spec is None:
        return None
    text = data.decode("utf-8", errors="replace")
    return tuple(len(re.findall(p, text)) for p in spec)


def test_names(rel, data):
    """{test name: times declared} of a file (py, js/ts, go, dart); empty for other languages and for None."""
    if data is None:
        return collections.Counter()
    text = data.decode("utf-8", errors="replace")
    ext = os.path.splitext(rel)[1]
    if ext == ".py":
        pattern = r"(?m)^\s*(?:async\s+)?def (test\w*)"
    elif ext == ".go":
        pattern = r"(?m)^func (Test\w+)"
    elif ext == ".dart":
        pattern = DART_TEST + r"\s*r?['\"]([^'\"]+)"
    elif ext in LANGS:
        pattern = r"\b(?:it|test)\s*\(\s*['\"`]([^'\"`]+)"
    else:
        return collections.Counter()
    return collections.Counter(re.findall(pattern, text))


def moved(rel, old, before, now):
    """True when the tests of a file that is gone live on in `now` ({path: bytes} of the current test files)."""
    if old is None:
        return False
    changed = {r: data for r, data in now.items() if data is not None and data != before.get(r)}
    if old in changed.values():
        return True
    wanted, need = test_names(rel, old), counts(rel, old)
    if wanted:
        gained, assertions = collections.Counter(), 0
        for r, data in changed.items():
            gained += test_names(r, data) - test_names(r, before.get(r))
            assertions += max(0, (counts(r, data) or (0, 0))[1] - (counts(r, before.get(r) or b"") or (0, 0))[1])
        return not wanted - gained and assertions >= need[1]
    return need is not None and any(
        r not in before and os.path.basename(r) == os.path.basename(rel) and all(a >= b for a, b in zip(counts(r, data)[:2], need[:2]))
        for r, data in changed.items())


def compare(args):
    problems = []
    before = baseline(args)
    if args.index:
        blobs, unmerged = staged(args.root)
        now = contents(args.root, blobs)
        before = {rel: data for rel, data in before.items() if rel not in unmerged}
    else:
        now = {r: read(os.path.join(args.root, r)) for r in set(working_files(args)) | set(before)}
    for rel, old in sorted(before.items()):
        new = now.get(rel)
        if new is None:
            if old is not None and not old.strip():
                continue
            if moved(rel, old, before, now):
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
    for rel in sorted(r for r in now if r not in before and not is_snapshot(r)):
        found = counts(rel, now[rel] or b"")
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
    ap.add_argument("--index", action="store_true", help="judge the staged files, not the working tree")
    ap.add_argument("--frozen", help="frozen-tests.txt (`sha256  path` lines)")
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    if not (args.base or args.base_dir or args.frozen):
        print("usage: test-integrity.py (--base REF | --base-dir DIR) [--root DIR] [--index] [--frozen FILE]", file=sys.stderr)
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
