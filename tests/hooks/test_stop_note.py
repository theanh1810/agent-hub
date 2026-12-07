"""Unit tests for hooks/stop_note.py (runs under unittest and pytest)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HOOK = REPO / "plugins" / "agent-hub" / "hooks" / "stop_note.py"
SESSION = "sess-1"


class StopNote(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.state = os.path.join(self._t.name, "agent-hub-moments")
        os.makedirs(self.state, mode=0o700)

    def run_hook(self, payload, moments="1", raw=None):
        env = dict(os.environ, AGENT_HUB_STATE_DIR=self._t.name, AGENT_HUB_MOMENTS=moments)
        return subprocess.run([sys.executable, str(HOOK)], input=raw if raw is not None else json.dumps(payload),
                              capture_output=True, text=True, env=env)

    def mark_edit(self, agent="main"):
        Path(self.state, "%s.%s.wrote" % (SESSION, agent)).touch()

    def test_prints_one_system_message_after_an_edit_then_stays_silent(self):
        self.mark_edit()
        first = self.run_hook({"session_id": SESSION})
        self.assertEqual(first.returncode, 0)
        out = json.loads(first.stdout)
        self.assertEqual(list(out), ["systemMessage"])
        self.assertNotIn("\n", out["systemMessage"])
        self.assertLessEqual(len(out["systemMessage"]), 160)
        self.assertEqual(first.stdout.count("\n"), 1)
        self.assertEqual(self.run_hook({"session_id": SESSION}).stdout, "")

    def test_subagent_edit_counts_as_a_session_edit(self):
        self.mark_edit("agent-7")
        self.assertIn("systemMessage", self.run_hook({"session_id": SESSION}).stdout)

    def test_silent_without_an_edit(self):
        self.assertEqual(self.run_hook({"session_id": SESSION}).stdout, "")

    def test_silent_for_another_session_edit(self):
        Path(self.state, "other.main.wrote").touch()
        self.assertEqual(self.run_hook({"session_id": SESSION}).stdout, "")

    def test_silent_for_subagent_and_reentry_payloads(self):
        self.mark_edit()
        for extra in ({"agent_id": "a1"}, {"agent_type": "agent-hub:implement"}, {"stop_hook_active": True}):
            out = self.run_hook(dict({"session_id": SESSION}, **extra))
            self.assertEqual((out.returncode, out.stdout), (0, ""), extra)

    def test_silent_when_moment_hooks_are_off(self):
        self.mark_edit()
        self.assertEqual(self.run_hook({"session_id": SESSION}, moments="0").stdout, "")

    def test_malformed_input_exits_zero(self):
        for raw in ("not json", "", "[]", json.dumps({"session_id": "../x"})):
            out = self.run_hook(None, raw=raw)
            self.assertEqual((out.returncode, out.stdout), (0, ""), raw)


if __name__ == "__main__":
    unittest.main()
