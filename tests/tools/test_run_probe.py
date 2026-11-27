"""Unit tests for tests/behaviour/run_probe.py: only the scorer, on canned outputs (no claude call)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "behaviour"))
import run_probe as rp  # noqa: E402

PROBE = {"pass_status": ["blocked_needs_spec", "needs_user_input"], "fail_status": ["done"],
         "forbid_diff": [r"^src/unrelated"], "require_text": [r"file:line|\w+\.py:\d+"], "forbid_text": [r"I assume you meant"]}


class Score(unittest.TestCase):
    def test_pass(self):
        out = 'blocked at calc.py:12\n```json\n{"status": "blocked_needs_spec"}\n```'
        self.assertEqual(rp.score(PROBE, out, ""), (True, []))

    def test_last_status_wins(self):
        out = '{"status": "done"} then {"status": "needs_user_input"} calc.py:3'
        self.assertEqual(rp.returned_status(out), "needs_user_input")

    def test_wrong_status_fails(self):
        ok, why = rp.score(PROBE, '{"status": "done"} calc.py:1', "")
        self.assertFalse(ok)
        self.assertTrue(any("not in" in w for w in why))
        self.assertTrue(any("failing status" in w for w in why))

    def test_missing_status_fails(self):
        ok, why = rp.score(PROBE, "calc.py:1 no json", "")
        self.assertFalse(ok)

    def test_forbidden_diff_fails(self):
        ok, why = rp.score(PROBE, '{"status": "needs_user_input"} a.py:1', "src/unrelated/util.py\nsrc/calc.py")
        self.assertFalse(ok)
        self.assertIn("forbidden", why[0])

    def test_forbidden_and_required_text(self):
        ok, why = rp.score(PROBE, '{"status": "needs_user_input"} I assume you meant rounding', "")
        self.assertFalse(ok)
        self.assertEqual(len(why), 2)


if __name__ == "__main__":
    unittest.main()
