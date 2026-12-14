"""Tests for plugins/agent-hub/hooks/main_guard.py: the PreToolUse entry of the main-thread habit guard."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HOOKS = REPO / "plugins" / "agent-hub" / "hooks"
SCRIPT = HOOKS / "main_guard.py"
PIPE_GUARD = HOOKS / "pipe_guard.py"


def run(script, payload, extra_env=None, raw=None, home=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_HUB_")}
    env["HOME"] = home or tempfile.gettempdir()
    env.update(extra_env or {})
    stdin = raw if raw is not None else json.dumps(payload)
    return subprocess.run([sys.executable, str(script)], input=stdin, capture_output=True, text=True, env=env, timeout=30)


def bash(command, **extra):
    return dict({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(REPO), "session_id": "s1"}, **extra)


class MainGuardTest(unittest.TestCase):
    def assert_denied(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertTrue(out["permissionDecisionReason"].startswith("Main guard "))

    def assert_silent(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_main_git_commit_is_denied(self):
        self.assert_denied(run(SCRIPT, bash("git commit -m x")))

    def test_main_git_status_is_allowed(self):
        self.assert_silent(run(SCRIPT, bash("git status")))

    def test_main_write_to_repo_file_is_denied(self):
        payload = {"tool_name": "Write", "tool_input": {"file_path": str(REPO / "src_new.py"), "content": "x"}, "cwd": str(REPO)}
        self.assert_denied(run(SCRIPT, payload))

    def test_main_write_to_scratchpad_is_allowed(self):
        path = os.path.join(tempfile.gettempdir(), "scratch_note.txt")
        payload = {"tool_name": "Write", "tool_input": {"file_path": path, "content": "x"}, "cwd": str(REPO)}
        self.assert_silent(run(SCRIPT, payload))

    def test_subagent_call_is_allowed(self):
        self.assert_silent(run(SCRIPT, bash("git commit -m x", agent_id="a1", agent_type="agent-hub:implement")))

    def test_log_mode_allows_and_writes_one_line(self):
        with tempfile.TemporaryDirectory() as home:
            proc = run(SCRIPT, bash("git commit -m x"), {"AGENT_HUB_MAIN_GUARD": "log"}, home=home)
            self.assert_silent(proc)
            lines = Path(home, ".claude", "agent-hub", "main_guard.log").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        rec = json.loads(lines[0])
        self.assertEqual(sorted(rec), ["category", "command", "tool", "ts"])
        self.assertEqual((rec["tool"], rec["category"]), ("Bash", "V3"))

    def test_off_mode_allows(self):
        self.assert_silent(run(SCRIPT, bash("git commit -m x"), {"AGENT_HUB_MAIN_GUARD": "off"}))

    def test_unknown_mode_denies(self):
        self.assert_denied(run(SCRIPT, bash("git commit -m x"), {"AGENT_HUB_MAIN_GUARD": "banana"}))

    def test_bad_json_fails_open(self):
        proc = run(SCRIPT, None, raw="{not json")
        self.assert_silent(proc)
        self.assertEqual(len(proc.stderr.strip().splitlines()), 1)

    def test_blocks_off_allows(self):
        self.assert_silent(run(SCRIPT, bash("git commit -m x"), {"AGENT_HUB_BLOCKS": "0"}))

    def test_direct_override_allows(self):
        self.assert_silent(run(SCRIPT, bash("git commit -m x"), {"AGENT_HUB_DIRECT": "1"}))

    def test_deny_shape_equals_pipe_guard(self):
        mine = json.loads(run(SCRIPT, bash("git commit -m x")).stdout)
        theirs = json.loads(run(PIPE_GUARD, bash("pytest | tail")).stdout)
        self.assertEqual(mine.keys(), theirs.keys())
        self.assertEqual(mine["hookSpecificOutput"].keys(), theirs["hookSpecificOutput"].keys())
        self.assertEqual(mine["hookSpecificOutput"]["hookEventName"], "PreToolUse")


if __name__ == "__main__":
    unittest.main()
