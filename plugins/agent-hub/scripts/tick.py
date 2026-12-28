#!/usr/bin/env python3
"""tick: tick the boxes of the named tasks in tasks.md and print the wave tree hash.

usage: agent-hub tick <tasks.md> <task id>...

The wave tree is a git tree (refs/roles/implement/close-task.md § Freeze for review): HEAD plus the `Files:` of every
ticked task, built in a temporary index, so it needs no hash of the previous wave and leaves the real index alone.
Outside a git repository the boxes are ticked and there is no tree. Exit 0 done, 1 nothing changed, 2 usage.
"""
import argparse
import importlib.util
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))   # python3 -I leaves the script folder off sys.path
_spec = importlib.util.spec_from_file_location("plan_check", HERE / "plan-check.py")
plan_check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(plan_check)


class TickError(Exception):
    """A reason to stop with tasks.md unchanged."""


def git(cwd, *args, **env):
    done = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, env={**os.environ, **env})
    if done.returncode != 0:
        raise TickError("git %s failed: %s" % (args[0], os.fsdecode(done.stderr).strip()))
    return os.fsdecode(done.stdout)


def ticked_text(text, ids):
    """-> (text with the boxes of ids ticked, ids of every ticked task afterwards); line endings untouched."""
    lines, ticked = text.splitlines(keepends=True), []
    for number, line in enumerate(lines):
        task = plan_check.TASK_LINE.match(line.rstrip("\r\n"))
        if not task:
            continue
        if task.group(1) in ids:
            lines[number] = "- [x]" + line[len("- [x]"):]
        if task.group(1) in ids or not line.startswith("- [ ]"):
            ticked.append(task.group(1))
    return "".join(lines), ticked


def wave_tree(folder, paths):
    """The tree of HEAD plus paths (relative to the repository root), or None outside a repository."""
    try:
        top = Path(git(folder, "rev-parse", "--show-toplevel").rstrip("\n"))
    except TickError:
        return None
    with tempfile.TemporaryDirectory(prefix="agent-hub-tick-") as scratch:
        env = {"GIT_INDEX_FILE": os.path.join(scratch, "index"), "GIT_LITERAL_PATHSPECS": "1"}
        git(top, "read-tree", "HEAD", **env)
        # a path neither on disk nor in HEAD makes `git add` fail; no path at all would make it add everything
        known = [p for p in paths if os.path.lexists(top / p) or git(top, "ls-files", "--", p, **env)]
        if known:
            git(top, "add", "-A", "--", *known, **env)
        return git(top, "write-tree", **env).strip()


def replace_file(path, data):
    """Write data to a temp file beside path with path's mode, then os.replace it over path."""
    handle, temp = tempfile.mkstemp(dir=str(path.parent), prefix=".tick-", suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.chmod(temp, stat.S_IMODE(os.stat(path).st_mode))
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def tick(tasks_path, ids):
    path = Path(tasks_path).resolve()   # a symlinked tasks.md stays a link
    text = path.read_bytes().decode("utf-8")
    tasks, _ = plan_check.scan_tasks(text)
    unknown = [i for i in ids if i not in tasks]
    if unknown:
        raise TickError("unknown task id: %s" % ", ".join(unknown))
    new_text, ticked = ticked_text(text, set(ids))
    files = [f for i in ticked for f in plan_check.csv(tasks[i].get("Files", "")) if f != "none"]
    tree = wave_tree(path.parent, sorted(set(files)))
    replace_file(path, new_text.encode("utf-8"))
    return tree


def main(argv):
    parser = argparse.ArgumentParser(prog="agent-hub tick", description=__doc__.split("\n", 1)[0])
    parser.add_argument("tasks", help="path of tasks.md")
    parser.add_argument("ids", nargs="+", help="task ids, for example 1.1 1.2")
    args = parser.parse_args(argv)
    try:
        tree = tick(args.tasks, args.ids)
    except (TickError, OSError, UnicodeDecodeError) as err:
        print("agent-hub tick: %s; nothing changed" % err, file=sys.stderr)
        return 1
    print("ticked: %s" % " ".join(args.ids))
    print("wave tree: %s" % (tree or "none (not a git repository)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
