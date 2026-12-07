"""scripts/astra-files.py writes the task Files to .cm-tmp/astra-files.txt in the format hooks/astra_guard.py reads."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub"
SCRIPT = ROOT / "scripts" / "astra-files.py"

TASKS = """## Wave 1
- [ ] 1.1 first
  Files: src/a.py, tests/test_a.py
  Covers: x
  Done when: y
  Test: z
- [ ] 1.2 second
  Files:
  Covers: x
  Done when: y
  Test: z
"""


def load_guard():
    sys.path.insert(0, str(ROOT / "hooks"))
    spec = importlib.util.spec_from_file_location("astra_guard", ROOT / "hooks" / "astra_guard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class AstraFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cwd = Path(self.tmp.name)
        (self.cwd / "tasks.md").write_text(TASKS, encoding="utf-8")

    def run_script(self, task_id):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "tasks.md", task_id],
                              cwd=self.cwd, capture_output=True, text=True)

    def test_writes_two_paths_the_guard_reads(self):
        r = self.run_script("1.1")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = self.cwd / ".cm-tmp" / "astra-files.txt"
        self.assertEqual(out.read_text(encoding="utf-8").splitlines(), ["src/a.py", "tests/test_a.py"])
        want = {os.path.realpath(self.cwd / p) for p in ("src/a.py", "tests/test_a.py")}
        self.assertEqual(load_guard().task_files(str(self.cwd)), want)

    def test_writes_a_per_task_file_so_parallel_tasks_do_not_overwrite(self):
        (self.cwd / "tasks.md").write_text(TASKS.replace("  Files:\n", "  Files: src/b.py\n"), encoding="utf-8")
        self.assertEqual(self.run_script("1.1").returncode, 0)
        self.assertEqual(self.run_script("1.2").returncode, 0)
        d = self.cwd / ".cm-tmp"
        self.assertEqual((d / "astra-files-1.1.txt").read_text(encoding="utf-8").splitlines(), ["src/a.py", "tests/test_a.py"])
        self.assertEqual((d / "astra-files-1.2.txt").read_text(encoding="utf-8").splitlines(), ["src/b.py"])
        self.assertEqual((d / "astra-files.txt").read_text(encoding="utf-8").splitlines(), ["src/b.py"])   # legacy: last writer
        want = {os.path.realpath(self.cwd / p) for p in ("src/a.py", "tests/test_a.py", "src/b.py")}
        self.assertEqual(load_guard().task_files(str(self.cwd)), want)

    def test_failed_run_removes_that_tasks_file(self):
        self.assertEqual(self.run_script("1.1").returncode, 0)
        (self.cwd / "tasks.md").write_text(TASKS.replace("src/a.py,", "../x,"), encoding="utf-8")
        self.assertEqual(self.run_script("1.1").returncode, 2)
        self.assertFalse((self.cwd / ".cm-tmp" / "astra-files-1.1.txt").exists())

    def test_unknown_task_exits_2(self):
        r = self.run_script("9.9")
        self.assertEqual(r.returncode, 2)
        self.assertIn("unknown task id 9.9", r.stderr)
        self.assertFalse((self.cwd / ".cm-tmp" / "astra-files.txt").exists())

    def test_empty_files_exits_2(self):
        r = self.run_script("1.2")
        self.assertEqual(r.returncode, 2)
        self.assertIn("empty Files", r.stderr)

    def test_failed_run_removes_previous_file(self):
        self.assertEqual(self.run_script("1.1").returncode, 0)
        out = self.cwd / ".cm-tmp" / "astra-files.txt"
        self.assertTrue(out.exists())
        self.assertEqual(self.run_script("9.9").returncode, 2)
        self.assertFalse(out.exists())

    def test_missing_tasks_md_exits_2(self):
        (self.cwd / "tasks.md").unlink()
        r = self.run_script("1.1")
        self.assertEqual(r.returncode, 2)
        self.assertIn("cannot read", r.stderr)

    def test_non_utf8_tasks_md_exits_2(self):
        self.assertEqual(self.run_script("1.1").returncode, 0)
        out = self.cwd / ".cm-tmp" / "astra-files.txt"
        self.assertTrue(out.exists())
        (self.cwd / "tasks.md").write_bytes(b"- [ ] 1.1 \xff\xfe\n  Files: a.py\n")
        r = self.run_script("1.1")
        self.assertEqual(r.returncode, 2)
        self.assertIn("cannot read", r.stderr)
        self.assertFalse(out.exists())

    def test_backticks_are_stripped(self):
        (self.cwd / "tasks.md").write_text(TASKS.replace("src/a.py, tests/test_a.py", "`src/a.py`, `tests/test_a.py`"),
                                           encoding="utf-8")
        self.assertEqual(self.run_script("1.1").returncode, 0)
        out = self.cwd / ".cm-tmp" / "astra-files.txt"
        self.assertEqual(out.read_text(encoding="utf-8").splitlines(), ["src/a.py", "tests/test_a.py"])

    def test_path_outside_cwd_exits_2(self):
        for bad in ("../x", "/etc/passwd"):
            (self.cwd / "tasks.md").write_text(TASKS, encoding="utf-8")
            self.assertEqual(self.run_script("1.1").returncode, 0)
            out = self.cwd / ".cm-tmp" / "astra-files.txt"
            self.assertTrue(out.exists())
            (self.cwd / "tasks.md").write_text(TASKS.replace("src/a.py,", bad + ","), encoding="utf-8")
            r = self.run_script("1.1")
            self.assertEqual(r.returncode, 2, bad)
            self.assertIn("outside the cwd", r.stderr)
            self.assertFalse(out.exists())

    def test_wrong_argument_count_removes_previous_file(self):
        self.assertEqual(self.run_script("1.1").returncode, 0)
        out = self.cwd / ".cm-tmp" / "astra-files.txt"
        self.assertTrue(out.exists())
        r = subprocess.run([sys.executable, "-I", str(SCRIPT), "tasks.md"], cwd=self.cwd, capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("usage:", r.stderr)
        self.assertFalse(out.exists())

    def test_rewrite_refreshes_mtime(self):
        self.run_script("1.1")
        out = self.cwd / ".cm-tmp" / "astra-files.txt"
        os.utime(out, (1, 1))
        self.run_script("1.1")
        self.assertGreater(out.stat().st_mtime, 1000)


if __name__ == "__main__":
    unittest.main()
