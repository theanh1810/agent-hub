"""Tests for the Exec rule of `tools/check.py plan`: every task names Exec, and `Exec: astra` never covers business logic."""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECK = Path(__file__).resolve().parents[2] / "tools" / "check.py"
spec = importlib.util.spec_from_file_location("agent_hub_check", CHECK)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def task(tid, files, covers, exec_=None):
    lines = ["- [ ] %s title" % tid, "  Files: %s" % files, "  Covers: %s" % covers, "  Done when: x", "  Test: unit"]
    if exec_:
        lines.insert(1, "  Exec: %s" % exec_)
    return "\n".join(lines) + "\n"


def doc(*tasks):
    return "# Tasks: c\n\n## Wave 1\n\n" + "\n".join(tasks)


class ExecRule(unittest.TestCase):
    def test_ok(self):
        text = doc(task("1.1", "src/a.py", "Login works", "sonnet"), task("1.2", "config.yaml", "none", "astra"))
        self.assertEqual(check.exec_problems(text), [])

    def test_missing_exec_fails(self):
        problems = check.exec_problems(doc(task("1.1", "src/a.py", "none")))
        self.assertEqual(len(problems), 1)
        self.assertIn("1.1", problems[0])
        self.assertIn("Exec", problems[0])

    def test_unknown_exec_value_fails(self):
        self.assertEqual(len(check.exec_problems(doc(task("1.1", "a", "none", "gpt")))), 1)

    def test_astra_with_business_logic_covers_fails(self):
        problems = check.exec_problems(doc(task("1.1", "src/a.py", "Discount applies over 100", "astra")))
        self.assertEqual(len(problems), 1)
        self.assertIn("1.1", problems[0])

    def test_astra_test_only_files_may_cover(self):
        text = doc(task("1.1", "tests/test_a.py, tests/test_b.py", "Discount applies over 100", "astra"))
        self.assertEqual(check.exec_problems(text), [])

    def test_sonnet_may_cover_anything(self):
        self.assertEqual(check.exec_problems(doc(task("1.1", "src/a.py", "Discount applies", "sonnet"))), [])

    def test_cli_exec_only(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "tasks.md").write_text(doc(task("1.1", "src/a.py", "none")))
            bad = subprocess.run([sys.executable, str(CHECK), "plan", d, "--exec-only"], capture_output=True, text=True)
            self.assertEqual(bad.returncode, 1)
            self.assertIn("1.1", bad.stdout + bad.stderr)
            (Path(d) / "tasks.md").write_text(doc(task("1.1", "src/a.py", "none", "sonnet")))
            ok = subprocess.run([sys.executable, str(CHECK), "plan", d, "--exec-only"], capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0)


if __name__ == "__main__":
    unittest.main()
