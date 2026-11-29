"""An implement return stopped at a ceiling carries no gate verdict: `extra.test_results` on it is flagged (scripts/return-check.py)."""
import importlib.util
import json
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "scripts" / "return-check.py"
spec = importlib.util.spec_from_file_location("return_check", SCRIPT)
RC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RC)

FLAG = "ceiling stop runs no gate: set extra.test_results to null; main thread re-runs the gates"


def message(obj):
    sections = "\n\n".join("%s\nx" % s for s in RC.SECTIONS)
    return "[implement · model: sonnet]\n\n%s\n\n```json\n%s\n```\n" % (sections, json.dumps(obj))


def found(obj):
    return RC.problems(message(obj), "implement", cwd="/nonexistent-cwd", model="sonnet")


class Ceiling(unittest.TestCase):
    def test_soft_ceiling_with_test_results_is_flagged(self):
        obj = {"status": "in_progress", "reason": "soft_ceiling", "extra": {"test_results": {"commands": []}}}
        self.assertIn(FLAG, found(obj))

    def test_hard_ceiling_with_test_results_is_flagged(self):
        obj = {"status": "in_progress", "reason": "hard_ceiling", "extra": {"test_results": {"commands": [{"cmd": "x", "exit": 0}]}}}
        self.assertIn(FLAG, found(obj))

    def test_ceiling_with_null_test_results_passes(self):
        obj = {"status": "in_progress", "reason": "soft_ceiling", "extra": {"test_results": None}}
        self.assertNotIn(FLAG, found(obj))

    def test_ceiling_without_test_results_passes(self):
        self.assertNotIn(FLAG, found({"status": "in_progress", "reason": "soft_ceiling", "extra": {}}))

    def test_completed_with_test_results_is_not_flagged(self):
        obj = {"status": "completed", "reason": None, "extra": {"test_results": {"commands": [{"cmd": "x", "exit": 0}]}}}
        self.assertNotIn(FLAG, found(obj))


if __name__ == "__main__":
    unittest.main()
