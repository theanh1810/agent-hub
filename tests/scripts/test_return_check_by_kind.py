"""A completed test return with a gate carries by_kind: every kind of the enum, each run (pass+fail+skip) or waived (scripts/return-check.py)."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "scripts" / "return-check.py"
spec = importlib.util.spec_from_file_location("return_check", SCRIPT)
RC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RC)

KINDS = "happy edge error fallback timeout retry security partial_failure concurrency migration".split()


def by_kind(**over):
    out = {k: {"pass": 1, "fail": 0, "skip": 0, "waived": 0} for k in KINDS}
    out.update(over)
    return out


def problems(**extra):
    obj = {"gate": "GREEN", "commands": [{"cmd": "x", "exit": 0, "evidence_path": "e.txt"}], "task_id": "1.1"}
    obj.update(extra)
    return [p for p in RC.role_problems("test", obj, "/nonexistent-cwd") if "by_kind" in p]


class ByKind(unittest.TestCase):
    def test_missing_by_kind_fails(self):
        self.assertTrue(problems())

    def test_complete_by_kind_passes(self):
        self.assertEqual(problems(by_kind=by_kind()), [])

    def test_kind_with_no_case_and_no_waiver_fails(self):
        out = problems(by_kind=by_kind(migration={"pass": 0, "fail": 0, "skip": 0, "waived": 0}))
        self.assertTrue(any("migration" in p for p in out))

    def test_waived_kind_passes(self):
        self.assertEqual(problems(by_kind=by_kind(migration={"pass": 0, "fail": 0, "skip": 0, "waived": 1})), [])

    def test_missing_key_fails(self):
        bk = by_kind()
        del bk["retry"]
        self.assertTrue(any("retry" in p for p in problems(by_kind=bk)))


class KindsNa(unittest.TestCase):
    def tasks_file(self, kinds_line):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "tasks.md"
        path.write_text("- [ ] 2.1 docs task\n  Files: a.md\n%s  Done when: x\n- [ ] 2.2 other\n  kinds: n/a happy — no\n" % kinds_line, encoding="utf-8")
        return str(path)

    def na_problems(self, na, **extra):
        obj = {"gate": "GREEN", "commands": [{"cmd": "x", "exit": 0, "evidence_path": "e.txt"}], "task_id": "2.1", **extra}
        return [p for p in RC.role_problems("test", obj, "/nonexistent-cwd", na) if "by_kind" in p]

    def test_na_for_ten_kinds_passes_and_is_recorded(self):
        na = RC.na_kinds(self.tasks_file("  kinds: n/a %s — docs only\n" % ", ".join(KINDS)), "2.1")
        self.assertEqual(len(na), 10)
        self.assertEqual(self.na_problems(na, by_kind={}), [])

    def test_same_return_without_flags_has_ten_problems(self):
        self.assertEqual(len(self.na_problems((), by_kind={})), 10)

    def test_kind_not_listed_and_no_waiver_still_fails(self):
        na = RC.na_kinds(self.tasks_file("  kinds: n/a %s — docs only\n" % ",".join(KINDS[:-1])), "2.1")
        out = self.na_problems(na, by_kind={})
        self.assertEqual(len(out), 1)
        self.assertIn("migration", out[0])

    def test_na_line_of_another_task_or_missing_task_is_ignored(self):
        path = self.tasks_file("")
        self.assertEqual(RC.na_kinds(path, "2.1"), [])
        self.assertEqual(RC.na_kinds(path, "9.9"), [])


if __name__ == "__main__":
    unittest.main()
