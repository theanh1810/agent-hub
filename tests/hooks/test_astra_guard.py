"""Tests for hooks/astra_guard.py: PreToolUse guard for agents named astra-*; every other agent is ignored."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "hooks" / "astra_guard.py"


def run(payload, cwd):
    p = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload), capture_output=True, text=True, cwd=cwd)
    out = p.stdout.strip()
    return p.returncode, (json.loads(out) if out else None)


def decision(out):
    return out["hookSpecificOutput"]["permissionDecision"] if out else None


class AstraGuard(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.cwd = self._d.name
        (Path(self.cwd) / ".cm-tmp").mkdir()
        (Path(self.cwd) / ".cm-tmp" / "astra-files.txt").write_text("src/app.py\ntests/test_app.py\n")

    def tearDown(self):
        self._d.cleanup()

    def bash(self, cmd, agent="agent-hub:astra-run"):
        return run({"hook_event_name": "PreToolUse", "tool_name": "Bash", "agent_type": agent, "tool_input": {"command": cmd}}, self.cwd)

    def write(self, path, tool="Write", agent="agent-hub:astra-write"):
        return run({"hook_event_name": "PreToolUse", "tool_name": tool, "agent_type": agent, "tool_input": {"file_path": path}}, self.cwd)

    def test_destructive_commands_denied(self):
        for cmd in ("rm -rf /", "rm -fr build", "git push origin main", "git reset --hard", "git checkout main",
                    "sudo ls", "ssh host ls", "curl -X POST http://x", "curl -XPOST http://x", "cd x && rm -rf y",
                    "env FOO=1 git push"):
            with self.subTest(cmd=cmd):
                rc, out = self.bash(cmd)
                self.assertEqual((rc, decision(out)), (0, "deny"))

    def test_safe_commands_allowed(self):
        for cmd in ("python3 -m unittest", "git status", "git diff --name-only", "ls -la", "echo 'rm -rf'",
                    "curl http://127.0.0.1:47821/_astra/health", "python3 run.py > .cm-tmp/t1/run.log"):
            with self.subTest(cmd=cmd):
                rc, out = self.bash(cmd)
                self.assertEqual((rc, decision(out)), (0, None))

    def test_other_agents_ignored(self):
        for agent in ("agent-hub:implement", "agent-hub:scout", "", None):
            with self.subTest(agent=agent):
                payload = {"tool_name": "Bash", "tool_input": {"command": "rm -rf /"}}
                if agent is not None:
                    payload["agent_type"] = agent
                self.assertEqual(run(payload, self.cwd), (0, None))

    def test_bare_astra_name_also_guarded(self):
        rc, out = self.bash("sudo ls", agent="astra-run")
        self.assertEqual(decision(out), "deny")

    def test_writes_only_under_cm_tmp_or_task_files(self):
        self.assertIsNone(decision(self.write(".cm-tmp/t1/log.txt")[1]))
        self.assertIsNone(decision(self.write(str(Path(self.cwd) / ".cm-tmp" / "t1" / "log.txt"))[1]))
        self.assertIsNone(decision(self.write("src/app.py", tool="Edit")[1]))
        self.assertEqual(decision(self.write("src/other.py")[1]), "deny")
        self.assertEqual(decision(self.write("/etc/hosts")[1]), "deny")
        self.assertEqual(decision(self.write(".cm-tmp/../src/other.py")[1]), "deny")

    def test_bash_write_targets(self):
        self.assertEqual(decision(self.bash("echo x > src/other.py")[1]), "deny")
        self.assertEqual(decision(self.bash("echo x >> src/app.py")[1]), None)
        self.assertEqual(decision(self.bash("tee notes.txt < in")[1]), "deny")
        self.assertEqual(decision(self.bash("sed -i s/a/b/ src/other.py")[1]), "deny")
        self.assertEqual(decision(self.bash("mv a.txt .cm-tmp/t1/a.txt")[1]), "deny")  # source outside is a write (removal)

    def test_list_file_is_not_a_write_target(self):
        lst = ".cm-tmp/astra-files.txt"
        self.assertEqual(decision(self.write(lst)[1]), "deny")
        self.assertEqual(decision(self.write(str(Path(self.cwd) / lst), tool="Edit")[1]), "deny")
        for cmd in ("echo /opt/x/.zshrc >> .cm-tmp/astra-files.txt", "echo x > .cm-tmp/astra-files.txt",
                    "tee -a .cm-tmp/astra-files.txt < in", "cp a.txt .cm-tmp/astra-files.txt",
                    "mv .cm-tmp/t1/a.txt .cm-tmp/astra-files.txt", "sed -i s/a/b/ .cm-tmp/astra-files.txt"):
            with self.subTest(cmd=cmd):
                self.assertEqual(decision(self.bash(cmd)[1]), "deny")

    def test_per_task_lists_union_and_stale_ones_ignored(self):
        d = Path(self.cwd) / ".cm-tmp"
        (d / "astra-files-1.1.txt").write_text("src/one.py\n")
        (d / "astra-files-2.1.txt").write_text("src/two.py\n")
        (d / "astra-files-3.1.txt").write_text("src/old.py\n")
        os.utime(d / "astra-files-3.1.txt", (1, 1))
        self.assertIsNone(decision(self.write("src/one.py")[1]))
        self.assertIsNone(decision(self.write("src/two.py")[1]))
        self.assertEqual(decision(self.write("src/old.py")[1]), "deny")
        self.assertEqual(decision(self.write(".cm-tmp/astra-files-1.1.txt")[1]), "deny")

    def test_list_entry_outside_cwd_grants_nothing(self):
        with tempfile.TemporaryDirectory() as other:
            target = str(Path(other) / "victim.txt")
            Path(self.cwd, ".cm-tmp", "astra-files.txt").write_text("src/app.py\n%s\n../escape.txt\n" % target)
            self.assertEqual(decision(self.write(target)[1]), "deny")
            self.assertEqual(decision(self.write("../escape.txt")[1]), "deny")
            self.assertEqual(decision(self.bash("echo x > %s" % target)[1]), "deny")
            self.assertIsNone(decision(self.write("src/app.py")[1]))

    def test_write_by_other_agent_ignored(self):
        self.assertEqual(self.write("/etc/hosts", agent="agent-hub:implement"), (0, None))

    def test_malformed_input_is_silent(self):
        p = subprocess.run([sys.executable, str(SCRIPT)], input="not json", capture_output=True, text=True, cwd=self.cwd)
        self.assertEqual((p.returncode, p.stdout.strip()), (0, ""))


if __name__ == "__main__":
    unittest.main()
