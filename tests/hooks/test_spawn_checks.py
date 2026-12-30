"""Tests for hooks/spawn_checks.py and its hooks.json wiring: route check, docs gate and spawn cap on one Agent spawn.

Every case runs the PreToolUse commands hooks.json registers for Agent, by subprocess, the hook JSON on stdin (unittest and pytest).
"""
import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub"
sys.path.insert(0, str(PLUGIN / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs_manifest as M  # noqa: E402
from test_docs_gate import confirm_done  # noqa: E402

BLOCKED = "lane: L9\nDo it."
VALID = "lane: L1\nDo it."
CHECKED = "lane: L2\ndocs_dir: docs/ba/demo\nDo it."


def build_docs(folder):
    """writes a yeu-cau docs set, PDF and manifest, under folder"""
    rel = "docs/ba/demo/yeu-cau.pdf"
    pdf = b"%PDF-1.4\nfixture\n"
    (folder / rel).parent.mkdir(parents=True, exist_ok=True)
    (folder / rel).write_bytes(pdf)
    manifest = {"slug": "demo", "docs": {}}
    M.bump(manifest, "yeu-cau", file=rel, source=".agent-hub/docs/demo/yeu-cau.yaml", pdf_sha=hashlib.sha256(pdf).hexdigest(),
           source_sha="s", note="first", date="2026-12-01", answers=None)
    M.save(folder, "demo", manifest)


class SpawnChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="spawn-checks-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.state = self.tmp / "state"
        self.state.mkdir(mode=0o700)
        self.transcript = self.tmp / "proj" / "s1.jsonl"
        (self.tmp / "proj" / "s1" / "subagents").mkdir(parents=True)
        self.transcript.write_text("")
        self.env = {k: v for k, v in os.environ.items() if k not in ("AGENT_HUB_SPAWN_CAP", "AGENT_HUB_BLOCKS")}
        self.env.update(AGENT_HUB_STATE_DIR=str(self.state), CLAUDE_CONFIG_DIR=str(self.tmp / "cfg"))

    def running(self, count):
        for i in range(count):
            path = self.tmp / "proj" / "s1" / "subagents" / ("agent-r%d.jsonl" % i)
            path.write_text("{}\n")
            stamp = time.time() - 60   # older than the pending window, still active
            os.utime(path, (stamp, stamp))

    def outputs(self, prompt, cap="4", cwd=None):
        """-> the hookSpecificOutput of every hooks.json Agent hook that answers one spawn"""
        groups = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        payload = json.dumps({"tool_name": "Agent", "session_id": "s1", "transcript_path": str(self.transcript), "cwd": str(cwd or self.tmp),
                              "tool_input": {"subagent_type": "agent-hub:implement", "description": "d", "prompt": prompt}})
        answers = []
        for hook in (h for g in groups if g["matcher"] == "Agent" for h in g["hooks"]):
            argv = shlex.split(hook["command"].replace("${CLAUDE_PLUGIN_ROOT}", str(PLUGIN)))
            proc = subprocess.run([sys.executable] + argv[1:], input=payload, capture_output=True, text=True,
                                  env=dict(self.env, AGENT_HUB_SPAWN_CAP=cap), timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            if proc.stdout.strip():
                answers.append(json.loads(proc.stdout)["hookSpecificOutput"])
        return answers

    def spawn(self, prompt, cap="4"):
        """-> the deny reasons of every hooks.json Agent hook for one spawn"""
        return [answer["permissionDecisionReason"] for answer in self.outputs(prompt, cap)]

    def hub_with_a_stray_set(self):
        """-> (repo of a registered project, its stray docs folder); the project folder holds the same set"""
        hub, repo = self.tmp / "shop", self.tmp / "api"
        (hub / ".agent-hub").mkdir(parents=True)
        (hub / ".agent-hub" / "project.json").write_text(json.dumps({"repos": {"api": {"path": str(repo)}}}))
        (self.tmp / "cfg" / "agent-hub").mkdir(parents=True)
        (self.tmp / "cfg" / "agent-hub" / "projects.json").write_text(json.dumps({"parents": [str(hub)]}))
        build_docs(hub)
        build_docs(repo)
        confirm_done(self.tmp / "cfg", hub)
        return repo, repo / "docs" / "ba" / "demo"

    def test_docs_gate_refusals_leave_no_marker_behind(self):
        for _ in range(3):
            self.assertIn("docs gate", self.spawn(BLOCKED)[0])
        self.running(1)
        self.assertEqual(self.spawn(VALID), [])
        self.assertEqual(len(list(self.state.rglob("spawncap-*"))), 1)

    def test_the_cap_message_prints_the_real_count_of_running_agents(self):
        self.running(3)
        reasons = self.spawn(VALID, cap="2")
        self.assertEqual(len(reasons), 1)
        self.assertIn("3 subagents are already running", reasons[0])
        self.assertIn("(cap 2,", reasons[0])

    def test_one_refusal_per_spawn_route_check_first(self):
        self.running(5)
        reasons = self.spawn(BLOCKED)
        self.assertEqual(len(reasons), 1)
        self.assertIn("docs gate", reasons[0])

    def test_a_passing_spawn_names_the_stray_set(self):
        repo, stray = self.hub_with_a_stray_set()
        answers = self.outputs(CHECKED, cwd=repo)
        self.assertEqual(len(answers), 1)
        self.assertNotIn("permissionDecision", answers[0])
        self.assertIn(str(stray), answers[0]["additionalContext"])
        self.assertEqual(len(list(self.state.rglob("spawncap-*"))), 1)

    def test_a_later_refusal_is_the_only_answer_of_a_spawn_with_a_stray_set(self):
        repo, _ = self.hub_with_a_stray_set()
        self.running(3)
        answers = self.outputs(CHECKED, cap="2", cwd=repo)
        self.assertEqual([a.get("permissionDecision") for a in answers], ["deny"])
        self.assertIn("subagents are already running", answers[0]["permissionDecisionReason"])


if __name__ == "__main__":
    unittest.main()
