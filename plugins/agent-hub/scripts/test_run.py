#!/usr/bin/env python3
"""test_run: run a project's tests one heavy run at a time, output to a log, a short summary on screen.

usage: agent-hub test related <file>...   the tests of the changed files (Dart by mirrored path and import, JS/TS
                                          through `vitest related`, Python by test file name and import)
       agent-hub test full [--fresh]      the whole suite of the package holding the current folder; a green result is
                                          reused for 24h while the tree, the individually ignored source files, the
                                          `.env*` files and the command with its launcher are identical (a folder
                                          ignored as a whole does not count); --fresh runs without the lookup, needed
                                          after regenerating such a folder

A folder with no pubspec.yaml or package.json is a Python project when `tests/` or its root holds `test_*.py`. Its test files are
the `test_*.py` at its root, under a folder named `tests`, or elsewhere when they define a test (fixtures and testdata folders left
out); every folder holding one runs in its own `python3 -B -I -u` unittest discovery, the project root put back on sys.path. A folder that runs no test, a run
whose tests are all skipped (some skipped is green), or a test unittest cannot see (a file name that is no identifier, a bare
`def test_*`, or a `class Test*` with no base but `object`), is red. `related` runs the test files named `test_<module>*.py` or importing the module, and every folder when a changed file has no such test. Where a
manifest exists, its runner is used and the Python tests are not run.

In a worktree slot with linked env files the run gets the database variables of the repo (DATABASE_URL and DIRECT_URL unless
`agent-hub worktree database-env` declared others) set to the slot's own database, and is refused without one; a repo declared
with --none runs as it is.

Exit 0 green, the runner's own code when red (5 for a Python folder that runs no test, or a run that skips them all), 2 usage, no supported runner or no slot database, 3 no related test found.
"""
import argparse
import ast
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import _paths
import env_link
import worktree_slots

MANIFESTS = ("pubspec.yaml", "package.json")
JS_LOCKFILES = (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("bun.lock", "bun"), ("bun.lockb", "bun"),
                ("package-lock.json", "npm"))
SCRATCH = ".cm-tmp"
SOURCE_SUFFIXES = (".dart", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py")
REUSE_SECONDS = 24 * 3600
NO_RELATED = 3
NO_TESTS = 5
PYTHON_DEPENDENCIES = ("requirements*.txt", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile", "Pipfile.lock",
                       "poetry.lock", "uv.lock")
NOT_TEST_FOLDERS = {"fixtures", "testdata", "node_modules", "__pycache__", SCRATCH}
# -I also drops the project root from sys.path; unittest is imported before it returns, so no project file shadows the runner
ALL_SKIPPED = "every test was skipped"
RUNNER = """import os, sys, unittest
sys.path.insert(0, os.getcwd())
class Result(unittest.TextTestResult):
    ran = False
    def addSuccess(self, test):
        self.ran = True
        super().addSuccess(test)
    def addSubTest(self, test, subtest, err):
        self.ran = self.ran or err is None
        super().addSubTest(test, subtest, err)
class Runner(unittest.TextTestRunner):
    resultclass = Result
result = unittest.main(module=None, testRunner=Runner, exit=False).result
if result.wasSuccessful() and result.skipped and not (result.ran or result.expectedFailures):
    print("%s")
sys.exit(not result.wasSuccessful())
""" % ALL_SKIPPED   # the skip count of the summary line also counts skipped classes and subtests, so it cannot be compared with `Ran N`
UNITTEST = ["python3", "-B", "-I", "-u", "-c", RUNNER]
UNITTEST_SUMMARY = re.compile(r"^Ran (\d+) tests? in [\d.]+s\s*$", re.M)
GREEN_TAIL, RED_TAIL = 3, 30
DART_DIRECTIVE = re.compile(r"""^\s*(import|export|part)\s+(['"][^;]*);""", re.M)
DART_URI = re.compile(r"""['"]([^'"]+\.dart)['"]""")


class Unsupported(Exception):
    """No runner this command knows for the folder."""


def git(cwd, *args):
    """stdout of a git command in cwd, or None outside a repository."""
    done = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True)
    return os.fsdecode(done.stdout) if done.returncode == 0 else None


def upwards(folder, top):
    """folder and its parents, ending at top (or the filesystem root when top is None or not a parent)."""
    for current in (folder, *folder.parents):
        yield current
        if current == top:
            return


def package_root(folder, top):
    return next((d for d in upwards(folder, top) if any((d / m).is_file() for m in MANIFESTS)), None)


def ignored_state(top):
    """The individually ignored files a run can read: `.env*` by size and mtime, never opened; sources by content.

    A folder ignored as a whole is not entered."""
    listing = git(top, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory")
    state = []
    for name in sorted(set(listing.split("\0")) - {""}):
        path = top / name
        if name.endswith("/") or SCRATCH in Path(name).parts:
            continue
        if path.name.startswith(".env"):
            info = path.stat() if path.exists() else path.lstat()
            state.append([name, info.st_size, info.st_mtime_ns])
        elif path.suffix in SOURCE_SUFFIXES and path.is_file():
            state.append([name, hashlib.sha256(path.read_bytes()).hexdigest()])
    return state


def tree_hash(top):
    """Digest of every tracked and untracked file of the work tree at top, and of ignored_state; scratch logs left out."""
    digest = hashlib.sha256()
    listing = git(top, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    for name in sorted(set(listing.split("\0")) - {""}):
        if SCRATCH in Path(name).parts:
            continue
        path = top / name
        if path.is_symlink():
            data = os.fsencode(os.readlink(path))
        elif path.is_file():
            data = path.read_bytes() + (b"x" if os.access(path, os.X_OK) else b"")
        elif (path / ".git").exists():  # submodule or nested repository
            data = os.fsencode(tree_hash(path))
        else:
            continue
        digest.update(os.fsencode(name) + b"\0" + hashlib.sha256(data).digest())
    digest.update(json.dumps(ignored_state(top)).encode())
    return digest.hexdigest()


def reuse_key(root, top, command, interpreter=None):
    """Identifies one command on one tree; the dependency files count even when the repository ignores them."""
    locks = ["pubspec.lock"] + [name for name, _ in JS_LOCKFILES] + list(PYTHON_DEPENDENCIES)
    seen = [hashlib.sha256(found.read_bytes()).hexdigest() for d in upwards(root, top) for n in locks
            for found in sorted(d.glob(n)) if found.is_file()]
    found = shutil.which(command[0])
    launcher = [os.path.realpath(found), os.stat(found).st_mtime_ns] if found else None
    parts = [str(root.relative_to(top)), command, launcher, tree_hash(top), seen]
    if interpreter:
        parts.append(interpreter)
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def shown(command):
    """The command as one line for the screen."""
    return " ".join("unittest" if word == RUNNER else word for word in command)


def run(command, root, top, variables=None, verdict=None):
    """Run command in root, `variables` added to the environment, with all output in a new log; print the summary and return (exit code, log path).

    verdict(output, exit code) may turn the runner's exit code into another one."""
    folder = (top or root) / SCRATCH
    folder.mkdir(exist_ok=True)
    handle, log = tempfile.mkstemp(prefix=time.strftime("test-%Y%m%d-%H%M%S-"), suffix=".log", dir=folder)
    started = time.monotonic()
    with os.fdopen(handle, "wb") as out:
        try:
            code = subprocess.run(command, cwd=str(root), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                  env={**os.environ, **(variables or {})}).returncode
        except OSError as err:
            out.write(("cannot run %s: %s\n" % (command[0], err)).encode())
            code = 127
    output = Path(log).read_text(encoding="utf-8", errors="replace")
    if verdict:
        code = verdict(output, code)
    lines = output.splitlines()
    status = "ok  " if code == 0 else "FAIL (exit %d)" % code
    print("%s %s (%ds) log: %s" % (status, shown([Path(command[0]).name] + command[1:]), time.monotonic() - started, log))
    print("\n".join(lines[-(GREEN_TAIL if code == 0 else RED_TAIL):]), flush=True)
    return code, log


def is_dart_test(path, root):
    return path.name.endswith("_test.dart") and root / "test" in path.parents


def dart_references(path, root, name):
    """(directive, file) for each import, export and part of a Dart file that points inside this package."""
    for directive, body in DART_DIRECTIVE.findall(path.read_text(encoding="utf-8", errors="replace")):
        for uri in DART_URI.findall(body):
            if uri.startswith("package:%s/" % name):
                yield directive, root / "lib" / uri.split("/", 1)[1]
            elif ":" not in uri:
                yield directive, Path(os.path.normpath(path.parent / uri))


def dart_tests_of(changed, root, references):
    """Tests that reach the changed file: directly, through a barrel, a part or a test helper, or by mirrored path."""
    targets = {changed}
    grew = True
    while grew:
        grew = False
        for path, refs in references.items():
            if path in targets or is_dart_test(path, root):
                continue
            helper = root / "test" in path.parents
            if any(target in targets and (helper or directive != "import") for directive, target in refs):
                targets.add(path)
                grew = True
    found = {p for p, refs in references.items()
             if is_dart_test(p, root) and (p in targets or any(t in targets for _, t in refs))}
    if root / "lib" in changed.parents:
        mirrored = root / "test" / changed.relative_to(root / "lib").with_name(changed.stem + "_test.dart")
        if mirrored.is_file():
            found.add(mirrored)
    return found


def dart_command(root):
    flutter = re.search(r"sdk:\s*flutter", (root / "pubspec.yaml").read_text(encoding="utf-8"))
    return ["flutter" if flutter else "dart", "test"]


def dart_related(root, files):
    """(command or None, files no test reaches)."""
    name = re.search(r"^name:\s*(\S+)", (root / "pubspec.yaml").read_text(encoding="utf-8"), re.M)
    references = {p: list(dart_references(p, root, name.group(1) if name else root.name))
                  for folder in ("lib", "test") for p in (root / folder).rglob("*.dart")}
    selected, uncovered = set(), []
    for changed in files:
        found = dart_tests_of(changed, root, references) if changed.suffix == ".dart" else set()
        selected |= found
        if not found:
            uncovered.append(changed)
    paths = sorted(str(p.relative_to(root)) for p in selected)
    return (dart_command(root) + paths if paths else None), uncovered


def vitest_related(root, top, files):
    binary = next((d / "node_modules/.bin/vitest" for d in upwards(root, top) if (d / "node_modules/.bin/vitest").is_file()), None)
    if binary is None:
        raise Unsupported("vitest is not installed for %s" % root)
    paths = [str(f.relative_to(root)) for f in files]
    return [str(binary), "related", "--run", "--passWithNoTests=false"] + paths


def full_command(root, top):
    if (root / "pubspec.yaml").is_file():
        return dart_command(root)
    manifest = json.loads((root / "package.json").read_text(encoding="utf-8"))
    if "test" not in manifest.get("scripts", {}):
        raise Unsupported("%s/package.json has no test script" % root)
    manager = next((m for d in upwards(root, top) for lock, m in JS_LOCKFILES if (d / lock).is_file()), "npm")
    return [manager, "run", "test"] if manager == "bun" else [manager, "test"]


def holds_test(path):
    """True when the file defines a `test*` function or method, or cannot be parsed to tell."""
    try:
        tree = ast.parse(path.read_bytes())
    except (SyntaxError, ValueError):
        return True
    return any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test") for node in ast.walk(tree))


def python_test_files(root, top):
    """The test_*.py files under root that are tests by place or content; in a repository only those git does not ignore."""
    if top:
        listing = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard") or ""
        found = [root / name for name in listing.split("\0") if name]
    else:
        found = list(root.rglob("test_*.py"))
    kept = []
    for path in found:
        parts = path.relative_to(root).parts
        skipped = any(part in NOT_TEST_FOLDERS or part.startswith(".") for part in parts[:-1])
        if not skipped and path.match("test_*.py") and path.is_file() and (len(parts) == 1 or "tests" in parts[:-1] or holds_test(path)):
            kept.append(path)
    return sorted(kept)


def python_root(folder, top):
    """The outermost folder from `folder` up to top with tests/ or root test files, or None; outside git, `folder` only."""
    candidates = [(d, python_test_files(d, top)) for d in (upwards(folder, top) if top else [folder])]
    with_files = [d for d, files in candidates if any(f.parent == d or f.relative_to(d).parts[0] == "tests" for f in files)]
    return with_files[-1] if with_files else None


def python_root_of(path, cwd):
    """python_root in the repository of `path`, which may be deleted or another work tree than the one of cwd."""
    folder = next(d for d in path.parents if d.is_dir())
    toplevel = git(folder, "rev-parse", "--show-toplevel")
    return python_root(folder, Path(toplevel.strip()).resolve()) if toplevel else python_root(cwd, None)


def python_folders(root, files):
    """The folders to discover: each one holding a test file, unless discovery of a parent package already reaches it."""
    folders = {f.parent for f in files}

    def reached(folder):
        while folder != root and (folder / "__init__.py").is_file():
            folder = folder.parent
            if folder in folders:
                return True
        return False

    return sorted(f for f in folders if not reached(f))


def discover_command(root, folder, pattern):
    command = [*UNITTEST, "discover", "-s", str(folder.relative_to(root)), "-p", pattern]
    top_level = folder
    while top_level != root and (top_level / "__init__.py").is_file():
        top_level = top_level.parent
    return command + ["-t", str(top_level.relative_to(root))] if top_level != folder else command


def all_skipped(output):
    return ALL_SKIPPED in output.splitlines()


def ran_tests(output, code):
    summaries = UNITTEST_SUMMARY.findall(output)
    if code == 0 and all_skipped(output):
        return code   # run_python judges it with the other folders
    if code == 0 and (not summaries or int(summaries[-1]) == 0):
        return NO_TESTS
    return code


def unseen_by_unittest(path):
    """True when the file holds a test only another runner would collect."""
    if not path.stem.isidentifier():
        return True   # discovery never imports such a file
    try:
        body = ast.parse(path.read_bytes()).body
    except (SyntaxError, ValueError):
        return False   # discovery itself reports the import error
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    return any(
        (isinstance(node, functions) and node.name.startswith("test"))
        or (isinstance(node, ast.ClassDef) and node.name.startswith("Test")
            and all(isinstance(base, ast.Name) and base.id == "object" for base in node.bases)
            and any(isinstance(child, functions) and child.name.startswith("test") for child in node.body))
        for node in body)


def run_python(commands, root, top, variables=None):
    """Every command runs, red or not; -> (first non-zero exit code, NO_TESTS when all of them only skipped, or 0; the log paths)."""
    code, logs, skipped = 0, [], []
    for command in commands:
        result, log = run(command, root, top, variables, verdict=ran_tests)
        if result == NO_TESTS:
            print("no tests ran: %s" % shown(command))
        code = code or result
        logs.append(log)
        skipped.append(result == 0 and all_skipped(Path(log).read_text(encoding="utf-8", errors="replace")))
    if skipped and all(skipped):
        print("FAIL no tests ran: %s" % ALL_SKIPPED)
        code = NO_TESTS
    return code, " ".join(logs)


def python_full(root, top, variables=None):
    files = python_test_files(root, top)
    code, logs = run_python([discover_command(root, f, "test_*.py") for f in python_folders(root, files)], root, top, variables)
    for path in files:
        if unseen_by_unittest(path):
            print("FAIL unittest cannot see the tests of %s" % path.relative_to(root))
            code = code or NO_TESTS
    return code, logs


def python_related(root, top, changed):
    """(commands, files with no matching test)."""
    files = python_test_files(root, top)
    selected, uncovered = set(), []
    for path in changed:
        found = set()
        if path.suffix == ".py" and path.name not in ("__init__.py", "conftest.py"):
            stem = path.stem.replace("-", "_")
            imports = re.compile(r"^\s*(?:from|import)\s+(?:[\w.]+\.)?%s\b" % re.escape(stem), re.M)
            found = {f for f in files if f == path or f.stem == "test_" + stem or f.stem.startswith("test_%s_" % stem)
                     or imports.search(f.read_text(encoding="utf-8", errors="replace"))}
        selected |= found
        if not found:
            uncovered.append(path)
    return [discover_command(root, f.parent, f.name) for f in sorted(selected)], uncovered


def related(names, cwd, top):
    groups, uncovered = {}, []
    for name in names:
        path = Path(os.path.normpath(cwd / name))
        root = package_root(path.parent, top) or python_root_of(path, cwd)
        if root is None:
            uncovered.append(path)
        else:
            groups.setdefault(root, []).append(path)
    variables = {}
    for root in groups:   # all before any run, so one refusal runs nothing
        toplevel = git(root, "rev-parse", "--show-toplevel")
        variables[root] = slot_database(Path(toplevel.strip()).resolve()) if toplevel else {}
    code = 0
    ran = False
    for root, files in groups.items():
        if not any((root / m).is_file() for m in MANIFESTS):
            commands, missed = python_related(root, top, files)
            if missed:
                print("no matching test for %s: running every test folder" % ", ".join(os.path.relpath(f, cwd) for f in missed))
                result = python_full(root, top, variables[root])[0]
            else:
                result = run_python(commands, root, top, variables[root])[0]
            ran = True
            code = code or result
            continue
        if (root / "pubspec.yaml").is_file():
            command, missed = dart_related(root, files)
            uncovered += missed
        else:
            command = vitest_related(root, top, files)
        if command is None:
            continue
        result, log = run(command, root, top, variables[root])
        if result and "No test files found" in Path(log).read_text(encoding="utf-8", errors="replace"):
            uncovered += files
            continue
        ran = True
        code = code or result
    for path in uncovered:
        print("no related test: %s" % os.path.relpath(path, cwd))
    return code if ran else NO_RELATED


def full(cwd, top, fresh):
    root = package_root(cwd, top)
    interpreter = None
    if root is None:
        root = python_root(cwd, top)
        if root is None:
            raise Unsupported("no pubspec.yaml, package.json or Python test files at or above %s" % cwd)
        folders = python_folders(root, python_test_files(root, top))
        command = [*UNITTEST, "discover", "-p", "test_*.py",
                   *(str(f.relative_to(root)) for f in folders)]   # one name for the record; each folder runs on its own
        interpreter = subprocess.run(["python3", "-I", "-c", "import sys; print(sys.version, sys.prefix)"],
                                     capture_output=True, text=True).stdout
        start = lambda: python_full(root, top)
    else:
        command = full_command(root, top)
        start = lambda: run(command, root, top)
    if top is None:
        return start()[0]
    store = (top / git(top, "rev-parse", "--git-common-dir").strip()) / "agent-hub-green"
    key = reuse_key(root, top, command, interpreter)
    entry = store / key
    if not fresh and entry.is_file():
        age = time.time() - entry.stat().st_mtime
        if age < REUSE_SECONDS:
            print("reused: green on this tree %dh%02dm ago, no run: %s (log: %s)"
                  % (age // 3600, age % 3600 // 60, shown(command), entry.read_text(encoding="utf-8")))
            return 0
    code, log = start()
    if code == 0:
        if reuse_key(root, top, command, interpreter) == key:
            store.mkdir(exist_ok=True)
            entry.write_text(log, encoding="utf-8")
        else:
            print("not recorded for reuse: the tree changed during the run")
    else:
        entry.unlink(missing_ok=True)
    return code


def slot_database(top):
    """-> the variables the tests of a slot with linked env files must get, naming its own database; {} anywhere else.

    The env files are looked up in both checkouts: the links come from the main one, whose ignore rules the branch of the slot may lack."""
    slot = worktree_slots.slot_at(top)
    if slot is None:
        return {}
    listed = set(env_link.env_files(slot.repo.main)) | set(env_link.env_files(top))
    if not any((top / name).is_symlink() for name in listed):
        return {}
    names = worktree_slots.database_vars(slot.repo)
    return dict.fromkeys(names, worktree_slots.database_url(slot)) if names else {}


def main(argv):
    parser = argparse.ArgumentParser(prog="agent-hub test", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("related").add_argument("files", nargs="+")
    modes.add_parser("full").add_argument("--fresh", action="store_true")
    args = parser.parse_args(argv)
    cwd = Path.cwd().resolve()
    toplevel = git(cwd, "rev-parse", "--show-toplevel")
    top = Path(toplevel.strip()).resolve() if toplevel else None
    try:
        variables = slot_database(top) if args.mode == "full" and top else {}
    except (worktree_slots.Refused, worktree_slots.sweep.Timeout, OSError) as err:
        print("agent-hub test: %s" % err, file=sys.stderr)
        return 2
    os.environ.update(variables)
    lock_path = _paths.config_dir() / "agent-hub-test.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("waiting for another test run to finish", flush=True)
            fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            return related(args.files, cwd, top) if args.mode == "related" else full(cwd, top, args.fresh)
        except Unsupported as err:
            print("agent-hub test: no supported test runner: %s; run the project's own test command" % err, file=sys.stderr)
            return 2
        except (worktree_slots.Refused, worktree_slots.sweep.Timeout, OSError) as err:
            print("agent-hub test: %s" % err, file=sys.stderr)
            return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
