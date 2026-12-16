"""Tests for hooks/worktree_reap.py: the SessionStart reap runs local checks only and never blocks the session start (unittest and pytest)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "hooks" / "worktree_reap.py"


class ReapHookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="reap-hook-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.parent = self.root / "proj"
        (self.parent / ".agent-hub" / "worktrees").mkdir(parents=True)

    def run_hook(self, cwd, raw=None):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.root / "cfg"))
        payload = {"hook_event_name": "SessionStart", "source": "startup", "cwd": str(cwd)}
        return subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, cwd=str(self.root), env=env,
                              input=raw if raw is not None else json.dumps(payload))

    def project(self):
        (self.parent / ".agent-hub" / "project.json").write_text(json.dumps({"name": "p", "docs": "required", "repos": {}}))

    def test_folder_without_project_json_prints_nothing(self):
        p = self.run_hook(self.parent)
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_kept_worktree_is_reported_as_additional_context(self):
        self.project()
        (self.parent / ".agent-hub" / "worktrees" / "r--w.json").write_text("{}")
        p = self.run_hook(self.parent)
        self.assertEqual(p.returncode, 0)
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "SessionStart")
        self.assertIn("KEEP ", out["additionalContext"])
        self.assertIn("marker-unreadable", out["additionalContext"])

    def test_project_with_no_worktrees_prints_nothing(self):
        self.project()
        p = self.run_hook(self.parent)
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_garbage_stdin_exits_zero(self):
        self.assertEqual(self.run_hook(self.parent, raw="{not json").returncode, 0)

    def test_hook_source_never_passes_force(self):
        self.assertNotIn("--force", HOOK.read_text())


if __name__ == "__main__":
    unittest.main()
