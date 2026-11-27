"""A completed test return with a gate carries by_kind: every kind of the enum, each run (pass+fail+skip) or waived (scripts/return-check.py)."""
import importlib.util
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


if __name__ == "__main__":
    unittest.main()
