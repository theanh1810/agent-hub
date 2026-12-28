"""Tests for the auditor plugin's run_cost.py: per-role counts from small crafted transcripts."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub-auditor" / "scripts" / "run_cost.py"
SECRET = "SECRET_TOKEN_XYZ"
CAP = ("PreToolUse:Agent hook error: agent-hub: 3 subagents are already running in this session "
       "(cap 3, set by AGENT_HUB_SPAWN_CAP)")
HOOK = "PreToolUse:Read hook error: context-mode: 78372-byte file, over the one-read limit."


def asst(mid, blocks, usage):
    return {"type": "assistant", "message": {"id": mid, "usage": usage, "content": blocks}}


def use(tid, name, **inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp}


def result(tid, text, err=True):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": tid, "is_error": err, "content": text}]}}


def user(text):
    return {"type": "user", "message": {"content": text}}


def handback(status, reason=None):
    body = {"status": status}
    if reason:
        body["reason"] = reason
    return {"type": "text", "text": "done\n```json\n" + json.dumps(body) + "\n```"}


def usage(i, o, r, c):
    return {"input_tokens": i, "output_tokens": o, "cache_read_input_tokens": r, "cache_creation_input_tokens": c}


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


class RunCost(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name) / "proj"
        write(root / "s1.jsonl", [
            asst("m1", [use("a", "Bash", command=f"grep -rn {SECRET} ."), use("b", "Bash", command="ls"),
                        use("c", "Agent")], usage(10, 5, 100, 20)),
            asst("m1", [use("a", "Bash")], usage(10, 5, 100, 20)),
            result("c", CAP),
        ])
        sub = root / "s1" / "subagents"
        write(sub / "agent-1.jsonl", [
            user("brief\ntask_id: 2.1\n"),
            asst("n1", [use("r1", "Read"), use("r2", "Read"), use("r3", "Bash", command="cat x")], usage(1, 2, 30, 4)),
            result("r1", HOOK),
            asst("n2", [handback("in_progress", "soft_ceiling")], usage(1, 3, 40, 0)),
        ])
        (sub / "agent-1.meta.json").write_text(json.dumps({"agentType": "implement"}))
        write(sub / "agent-2.jsonl", [
            user("brief\ntask_id: 2.2\n"),
            asst("p1", [use("q1", "Read"), handback("completed")], usage(2, 4, 50, 6)),
        ])
        (sub / "agent-2.meta.json").write_text(json.dumps({"agentType": "implement"}))
        self.root = root

    def tearDown(self):
        self.tmp.cleanup()

    def run_cost(self, *args):
        p = subprocess.run([sys.executable, "-B", "-I", str(SCRIPT), str(self.root), "--json", *args],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout, json.loads(p.stdout)

    def test_tokens_summed_per_role(self):
        _, d = self.run_cost()
        self.assertEqual(d["main"]["tokens"], {"in": 10, "out": 5, "cache_read": 100, "cache_create": 20})
        self.assertEqual(d["implement"]["spawns"], 2)
        self.assertEqual(d["implement"]["tokens"]["out"], 2 + 3 + 4)

    def test_tool_calls_and_waste_share(self):
        _, d = self.run_cost()
        self.assertEqual(d["main"]["tool_calls"]["total"], 3)
        self.assertEqual(d["main"]["bash_calls"], 2)
        self.assertEqual(d["main"]["waste_bash"], 1)
        self.assertEqual(d["implement"]["waste_bash"], 1)

    def test_spawn_cap_deny_counted(self):
        _, d = self.run_cost()
        self.assertEqual(d["main"]["spawn_cap_denies"], 1)

    def test_machine_cap_deny_counted(self):
        write(self.root / "s2.jsonl", [
            asst("z1", [use("x", "Agent")], usage(1, 1, 1, 1)),
            result("x", CAP.replace("in this session", "on this machine").replace("CAP)", "CAP_TOTAL)")),
        ])
        _, d = self.run_cost()
        self.assertEqual(d["main"]["spawn_cap_denies"], 2)

    def test_hook_deny_counted_by_name(self):
        _, d = self.run_cost()
        self.assertEqual(d["implement"]["hook_denies"], {"context-mode": 1})
        self.assertEqual(d["main"]["hook_denies"], {"agent-hub": 1})

    def test_ceiling_and_in_progress_counted(self):
        _, d = self.run_cost()
        self.assertEqual(d["implement"]["in_progress"], 1)
        self.assertEqual(d["implement"]["ceilings"], 1)

    def test_cost_per_accepted_task(self):
        _, d = self.run_cost()
        self.assertEqual(d["implement"]["accepted_tasks"], 1)
        self.assertEqual(d["implement"]["cost_per_accepted"], 2 + 4 + 50 + 6)

    def test_no_task_id_prints_na(self):
        out = subprocess.run([sys.executable, "-B", "-I", str(SCRIPT), str(self.root), "--role", "main"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("n/a", out.stdout)
        self.assertNotIn("implement", out.stdout)

    def test_stub_transcript_is_skipped_and_counted(self):
        write(self.root / "stub.jsonl", [user("hello"), {"type": "summary"}])
        text, d = self.run_cost()
        self.assertEqual(d["skipped_files"], 1)
        self.assertEqual(d["main"]["tool_calls"]["total"], 3)
        table = subprocess.run([sys.executable, "-B", "-I", str(SCRIPT), str(self.root)],
                               capture_output=True, text=True).stdout
        self.assertIn("files skipped: 1", table)

    def test_bracketed_script_hook_errors_named_by_basename(self):
        write(self.root / "s2.jsonl", [
            asst("z1", [use("x", "Read"), use("y", "Read")], usage(1, 1, 1, 1)),
            result("x", 'PreToolUse:Read hook error: [node "/p/hooks/guard.cjs"]: nope'),
            result("y", "PreToolUse:Bash hook error: [/p/hooks/other.py]: nope"),
        ])
        _, d = self.run_cost()
        self.assertEqual(d["main"]["hook_denies"], {"agent-hub": 1, "guard.cjs": 1, "other.py": 1})

    def test_never_prints_a_command_string(self):
        text, _ = self.run_cost()
        table = subprocess.run([sys.executable, "-B", "-I", str(SCRIPT), str(self.root)],
                               capture_output=True, text=True).stdout
        for out in (text, table):
            self.assertNotIn(SECRET, out)
            self.assertNotIn("grep -rn", out)


if __name__ == "__main__":
    unittest.main()
