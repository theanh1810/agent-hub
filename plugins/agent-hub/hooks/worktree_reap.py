#!/usr/bin/env python3
"""SessionStart(startup) hook: reap the finished worktrees of a parent project, local checks only.

Runs scripts/worktree-reap.py with `--apply --local-only --budget 20` (no forced removal; the script keeps a worktree unless all five
conditions pass) when the session folder belongs to a parent project with `.agent-hub/project.json`; elsewhere it prints nothing.
The KEEP lines go to the session as additionalContext. It never blocks the session start: every error and a timeout exit 0.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import read_stdin_json, utf8_stdio  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
BUDGET_S = 20
TIMEOUT_S = 25


def main():
    utf8_stdio()
    try:
        data = read_stdin_json()
        sys.path.insert(0, str(SCRIPTS))
        import project_registry
        parent = project_registry.project_for(data.get("cwd") or os.getcwd())
        if not parent or project_registry.read_project(parent) is None:
            return 0
        done = subprocess.run([sys.executable, str(SCRIPTS / "worktree-reap.py"), "--project", parent, "--apply",
                               "--local-only", "--budget", str(BUDGET_S)],
                              capture_output=True, text=True, timeout=TIMEOUT_S)
        kept = [ln for ln in done.stdout.splitlines() if ln.startswith("KEEP ")]
        if kept:
            text = "agent-hub worktree-reap kept these worktrees (local checks only):\n" + "\n".join(kept)
            sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                                "additionalContext": text}}, ensure_ascii=False) + "\n")
    except Exception:  # a fault here must never block the session start
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
