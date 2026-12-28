#!/usr/bin/env python3
"""SessionStart(startup) hook: reap the finished worktrees of a parent project and release the merged worktree slots.

First, when the session folder belongs to a parent project with `.agent-hub/project.json`, runs scripts/worktree-reap.py with
`--apply --local-only --budget 20` (no forced removal; the script keeps a worktree unless all five conditions pass). Then, in the
time left, runs `worktree_slots.py release --merged` for that project or the session's repo: nothing is removed, and a slot that
is dirty, unmerged, in use, just taken or unsure stays. The reaper's KEEP lines and the released slots go to the session as
additionalContext; with neither it prints nothing. It never blocks the session start: every error and a timeout exit 0.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import read_stdin_json, utf8_stdio  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
BUDGET_S = 20
TIMEOUT_S = 25   # for both runs together
MERGE_CHECK_S = 10   # the gh call of one slot: none starts with less than this left


def run(script, *args, timeout):
    return subprocess.run([sys.executable, str(SCRIPTS / script), *args], capture_output=True, text=True, timeout=timeout)


def reap(cwd):
    """-> the report of the parent project's worktrees the reaper kept, None when there is nothing to say"""
    import project_registry
    parent = project_registry.project_for(cwd)
    if not parent or project_registry.read_project(parent) is None:
        return None
    done = run("worktree-reap.py", "--project", parent, "--apply", "--local-only", "--budget", str(BUDGET_S), timeout=TIMEOUT_S)
    kept = [ln for ln in done.stdout.splitlines() if ln.startswith("KEEP ")]
    if not kept:
        return None
    return "agent-hub worktree-reap kept these worktrees (local checks only):\n" + "\n".join(kept)


def release_slots(cwd, left):
    """-> the report of the merged slots released in the seconds left, None when there is none"""
    if left <= MERGE_CHECK_S:
        return None
    done = run("worktree_slots.py", "release", "--merged", "--repo", cwd, "--budget", str(left - MERGE_CHECK_S), timeout=left)
    released = [ln for ln in done.stdout.splitlines() if ln.startswith("released ")]
    if not released:
        return None
    return "agent-hub freed merged worktree slots (folders and branches kept):\n" + "\n".join(released)


def main():
    utf8_stdio()
    started = time.monotonic()
    reports = []
    try:
        data = read_stdin_json()
        sys.path.insert(0, str(SCRIPTS))
        cwd = data.get("cwd") or os.getcwd()
        for step in (lambda: reap(cwd), lambda: release_slots(cwd, TIMEOUT_S - (time.monotonic() - started))):
            try:
                reports.append(step())
            except Exception:  # one step failing must not lose the other's report
                pass
        text = "\n".join(filter(None, reports))
        if text:
            sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                                "additionalContext": text}}, ensure_ascii=False) + "\n")
    except Exception:  # a fault here must never block the session start
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
