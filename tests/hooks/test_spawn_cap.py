"""Tests for plugins/agent-hub/hooks/spawn_cap.py: cap on subagents in flight per session (unittest and pytest)."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "hooks" / "spawn_cap.py"


class SpawnCap(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        state = self.tmp / "state"
        state.mkdir(mode=0o700)
        self.transcript = self.tmp / "proj" / "s1.jsonl"
        (self.tmp / "proj" / "s1" / "subagents").mkdir(parents=True)
        self.transcript.write_text("")
        self.env = {k: v for k, v in os.environ.items() if k not in ("AGENT_HUB_SPAWN_CAP", "AGENT_HUB_BLOCKS")}
        self.env["AGENT_HUB_STATE_DIR"] = str(state)

    def running(self, count, age=0):
        """`count` subagent transcripts last written `age` seconds ago."""
        for i in range(count):
            path = self.tmp / "proj" / "s1" / "subagents" / ("agent-r%d-%d.jsonl" % (age, i))
            path.write_text("{}\n")
            stamp = time.time() - age
            os.utime(path, (stamp, stamp))

    def spawn(self, tool="Agent", session="s1", **env):
        payload = {"tool_name": tool, "session_id": session, "transcript_path": str(self.transcript), "tool_input": {}}
        return subprocess.run([sys.executable, str(SCRIPT), "PreToolUse"], input=json.dumps(payload), capture_output=True,
                              text=True, env={**self.env, **env}, timeout=30)

    def denied(self, proc):
        self.assertEqual(proc.returncode, 0)
        if not proc.stdout.strip():
            return False
        spec = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual(spec["permissionDecision"], "deny")
        return spec["permissionDecisionReason"]

    def test_three_running_fourth_denied(self):
        self.running(3)
        reason = self.denied(self.spawn())
        self.assertTrue(reason)
        self.assertIn("AGENT_HUB_SPAWN_CAP", reason)

    def test_two_running_third_allowed(self):
        self.running(2)
        self.assertFalse(self.denied(self.spawn()))

    def test_finished_transcripts_do_not_count(self):
        self.running(3, age=600)
        self.assertFalse(self.denied(self.spawn()))

    def test_handed_back_transcripts_do_not_count(self):
        self.running(3)
        for path in (self.tmp / "proj" / "s1" / "subagents").glob("agent-*.jsonl"):
            path.write_text('{"message":{"content":[{"type":"tool_use","name":"SubagentHandback"}]}}\n{"type":"user"}\n')
        self.assertFalse(self.denied(self.spawn()))

    def test_resumed_after_handback_counts_again(self):
        self.running(3)
        for path in (self.tmp / "proj" / "s1" / "subagents").glob("agent-*.jsonl"):
            path.write_text('{"message":{"content":[{"type":"tool_use","name":"SubagentHandback"}]}}\n{"type":"user"}\n{"type":"assistant"}\n')
        self.assertTrue(self.denied(self.spawn()))

    def test_finished_fresh_transcript_does_not_leave_a_phantom_marker(self):
        self.assertFalse(self.denied(self.spawn()))
        self.assertFalse(self.denied(self.spawn()))
        self.running(2)
        for path in (self.tmp / "proj" / "s1" / "subagents").glob("agent-*.jsonl"):
            path.write_text('{"message":{"content":[{"type":"tool_use","name":"SubagentHandback"}]}}\n')
        self.assertFalse(self.denied(self.spawn()))

    def test_back_to_back_spawns_before_transcripts_exist(self):
        self.assertFalse(self.denied(self.spawn()))
        self.assertFalse(self.denied(self.spawn()))
        self.assertFalse(self.denied(self.spawn()))
        self.assertTrue(self.denied(self.spawn()))

    def test_cap_env_honoured(self):
        self.running(3)
        self.assertFalse(self.denied(self.spawn(AGENT_HUB_SPAWN_CAP="4")))
        self.running(1, age=1)
        self.assertTrue(self.denied(self.spawn(AGENT_HUB_SPAWN_CAP="4")))
        self.assertTrue(self.denied(self.spawn(AGENT_HUB_SPAWN_CAP="1")))

    def test_bad_cap_env_falls_back_to_three(self):
        self.running(3)
        self.assertTrue(self.denied(self.spawn(AGENT_HUB_SPAWN_CAP="lots")))

    def test_other_tools_ignored(self):
        self.running(5)
        self.assertFalse(self.denied(self.spawn(tool="Bash")))
        self.assertFalse(self.denied(self.spawn(tool="Read")))

    def test_fail_open(self):
        for raw in ("not json", "{}", json.dumps({"tool_name": "Agent"}), json.dumps({"tool_name": "Agent", "session_id": "s1"})):
            proc = subprocess.run([sys.executable, str(SCRIPT), "PreToolUse"], input=raw, capture_output=True, text=True,
                                  env=self.env, timeout=30)
            self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))

    def test_blocks_off_allows(self):
        self.running(5)
        self.assertFalse(self.denied(self.spawn(AGENT_HUB_BLOCKS="0")))


if __name__ == "__main__":
    unittest.main()
