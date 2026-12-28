"""Tests for plugins/agent-hub/hooks/spawn_cap.py: caps on subagents in flight per session and per machine (unittest and pytest)."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "hooks" / "spawn_cap.py"


def assistant(content, stop_reason):
    return {"type": "assistant", "message": {"stop_reason": stop_reason, "content": content}}


TOOL_USE = assistant([{"type": "tool_use", "id": "t1", "name": "Bash"}], "tool_use")
RESULT = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1"}]}}


class SpawnCap(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        state = self.tmp / "state"
        state.mkdir(mode=0o700)
        self.root = self.tmp / "config" / "projects"
        self.transcript = self.root / "proj" / "s1.jsonl"
        self.subagents = self.root / "proj" / "s1" / "subagents"
        self.subagents.mkdir(parents=True)
        self.transcript.write_text("")
        dropped = ("AGENT_HUB_SPAWN_CAP", "AGENT_HUB_SPAWN_CAP_TOTAL", "AGENT_HUB_BLOCKS")
        self.env = {k: v for k, v in os.environ.items() if k not in dropped}
        self.env["AGENT_HUB_STATE_DIR"] = str(state)
        self.env["CLAUDE_CONFIG_DIR"] = str(self.tmp / "config")

    def running(self, count, age=0, records=({},), project="proj", session="s1"):
        """`count` subagent transcripts holding `records`, last written `age` seconds ago."""
        directory = self.root / project / session / "subagents"
        directory.mkdir(parents=True, exist_ok=True)
        for i in range(count):
            path = directory / ("agent-r%d-%d.jsonl" % (age, i))
            path.write_text("".join(json.dumps(record) + "\n" for record in records))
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
        for path in self.subagents.glob("agent-*.jsonl"):
            path.write_text('{"message":{"content":[{"type":"tool_use","name":"SubagentHandback"}]}}\n{"type":"user"}\n')
        self.assertFalse(self.denied(self.spawn()))

    def test_resumed_after_handback_counts_again(self):
        self.running(3)
        for path in self.subagents.glob("agent-*.jsonl"):
            path.write_text('{"message":{"content":[{"type":"tool_use","name":"SubagentHandback"}]}}\n{"type":"user"}\n{"type":"assistant"}\n')
        self.assertTrue(self.denied(self.spawn()))

    def test_finished_fresh_transcript_does_not_leave_a_phantom_marker(self):
        self.assertFalse(self.denied(self.spawn()))
        self.assertFalse(self.denied(self.spawn()))
        self.running(2)
        for path in self.subagents.glob("agent-*.jsonl"):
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

    def test_attachments_after_handback_do_not_count(self):
        handback = assistant([{"type": "tool_use", "name": "SubagentHandback"}], "tool_use")
        noise = [{"type": "attachment", "attachment": {"type": "hook_success"}}, {"type": "api-request"},
                 {"type": "api-request-blob", "message": {}}, {"type": "system"}]
        self.running(3, records=[handback, RESULT, *noise])
        self.assertFalse(self.denied(self.spawn()))

    def test_end_turn_without_handback_does_not_count(self):
        for reason in ("end_turn", "stop_sequence"):
            with self.subTest(reason=reason):
                self.running(3, records=[assistant([{"type": "text", "text": "done"}], reason), {"type": "attachment"}])
                self.assertFalse(self.denied(self.spawn()))

    def test_interrupted_does_not_count(self):
        for content in ("[Request interrupted by user]", [{"type": "text", "text": "[Request interrupted by user for tool use]"}]):
            with self.subTest(content=content):
                self.running(3, records=[{"type": "user", "message": {"content": content}}])
                self.assertFalse(self.denied(self.spawn()))

    def test_records_without_a_message_count_as_running(self):
        self.running(3, records=[{"type": "user"}, {"type": "assistant", "message": None}, []])
        self.assertTrue(self.denied(self.spawn()))

    def test_pending_tool_use_counts_while_idle_within_its_window(self):
        self.running(3, age=300, records=[TOOL_USE, {"type": "attachment"}])
        self.assertTrue(self.denied(self.spawn()))

    def test_pending_tool_use_idle_past_its_window_does_not_count(self):
        self.running(3, age=700, records=[TOOL_USE])
        self.assertFalse(self.denied(self.spawn()))

    def test_a_result_longer_than_the_tail_does_not_hide_the_unanswered_call(self):
        calls = [assistant([{"type": "tool_use", "id": i, "name": "Bash"}], "tool_use") for i in ("t1", "t2")]
        long_result = {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t2", "content": "x" * 300000}]}}
        self.running(1, age=300, records=(*calls, long_result))
        self.assertTrue(self.denied(self.spawn(AGENT_HUB_SPAWN_CAP="1")))

    def test_answered_tool_use_idle_does_not_count(self):
        self.running(3, age=300, records=[TOOL_USE, RESULT])
        self.assertFalse(self.denied(self.spawn()))

    def test_session_cap_ignores_other_sessions(self):
        self.running(3, session="s2")
        self.running(2)
        self.assertFalse(self.denied(self.spawn()))

    def test_machine_cap_denies_across_sessions_and_projects(self):
        self.running(3, session="s2")
        self.running(3, project="other", session="s3")
        self.running(2, project="other", session="s4")
        reason = self.denied(self.spawn())
        self.assertIn("8 subagents", reason)
        self.assertIn("on this machine", reason)
        self.assertIn("AGENT_HUB_SPAWN_CAP_TOTAL", reason)

    def test_seven_on_the_machine_allows_one_more(self):
        self.running(3, session="s2")
        self.running(3, project="other", session="s3")
        self.running(1, project="other", session="s4")
        self.assertFalse(self.denied(self.spawn()))

    def test_session_deny_names_the_session_cap(self):
        self.running(3)
        reason = self.denied(self.spawn())
        self.assertIn("3 subagents are already running in this session (cap 3", reason)
        self.assertNotIn("AGENT_HUB_SPAWN_CAP_TOTAL", reason)

    def test_pending_markers_of_other_sessions_count_for_the_machine_only(self):
        for session in ("s2", "s3"):
            self.assertFalse(self.denied(self.spawn(session=session, AGENT_HUB_SPAWN_CAP_TOTAL="2")))
        self.assertIn("2 subagents", self.denied(self.spawn(AGENT_HUB_SPAWN_CAP_TOTAL="2")))
        self.assertFalse(self.denied(self.spawn()))

    def test_machine_cap_env_override_and_bad_value(self):
        self.running(3, session="s2")
        self.assertTrue(self.denied(self.spawn(AGENT_HUB_SPAWN_CAP_TOTAL="3")))
        for value in ("4", "0", "lots"):
            with self.subTest(value=value):
                self.assertFalse(self.denied(self.spawn(AGENT_HUB_SPAWN_CAP_TOTAL=value, AGENT_HUB_SPAWN_CAP="9")))

    def test_machine_cap_off_with_blocks_off(self):
        self.running(9, session="s2")
        self.assertFalse(self.denied(self.spawn(AGENT_HUB_BLOCKS="0")))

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
