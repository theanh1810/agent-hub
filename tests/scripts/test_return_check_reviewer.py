"""scripts/return-check.py: a test-backed reviewer finding cites exit_code and log_path; a failed test-integrity run is a problem."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "scripts" / "return-check.py"
spec = importlib.util.spec_from_file_location("return_check", SCRIPT)
RC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RC)


def review(findings):
    return {"verdict": "needs_changes", "review_file": None, "findings": findings}


def finding(**kw):
    return {"severity": "warning", "description": "d", "location": "a.py:1", **kw}


class ReviewerTestBacked(unittest.TestCase):
    def problems(self, findings):
        return RC.role_problems("reviewer", review(findings), None)

    def test_untagged_finding_passes(self):
        self.assertEqual(self.problems([finding()]), [])

    def test_reviewer_test_backed_finding_needs_exit_and_log(self):
        out = self.problems([finding(test_backed=True)])
        self.assertTrue(any("exit_code" in p and "log_path" in p for p in out), out)
        out = self.problems([finding(test_backed=True, exit_code="1", log_path="/x/review-1.log")])
        self.assertTrue(any("exit_code" in p for p in out), out)

    def test_reviewer_log_path_missing_flagged(self):
        out = self.problems([finding(test_backed=True, exit_code=1, log_path="/nonexistent/review-1.log")])
        self.assertTrue(any("does not exist" in p for p in out), out)

    def test_relative_log_path_resolved_against_cwd(self):
        with tempfile.TemporaryDirectory() as cwd:
            f = [finding(test_backed=True, exit_code=1, log_path="review-1.log")]
            self.assertTrue(any("does not exist" in p for p in RC.role_problems("reviewer", review(f), cwd)))
            Path(cwd, "review-1.log").write_text("x")
            self.assertEqual(RC.role_problems("reviewer", review(f), cwd), [])

    def test_existing_log_passes(self):
        with tempfile.NamedTemporaryFile(suffix=".log") as log:
            self.assertEqual(self.problems([finding(test_backed=True, exit_code=1, log_path=log.name)]), [])


class IntegrityGate(unittest.TestCase):
    def test_test_integrity_failure_is_a_problem(self):
        gate = {"cmd": "test-integrity.py", "exit": 1}
        self.assertTrue(any("test-integrity" in p for p in RC.integrity_problems({"test_integrity": gate})))
        self.assertTrue(any("test-integrity" in p for p in RC.integrity_problems({"closeout": {"test_integrity": gate}})))

    def test_implement_with_acceptance_or_test_files_needs_integrity(self):
        base = {"status": "completed", "pattern_reference": "a.py:1", "extra": {"files_modified": 1, "test_results": {"commands": [{"cmd": "t", "exit": 0}]}}}
        self.assertEqual([p for p in RC.role_problems("implement", base, None) if "test_integrity" in p], [])
        acc = {**base, "extra": {**base["extra"], "acceptance": {"files": [{"path": "tests/test_a.py"}]}}}
        self.assertTrue(any("test_integrity" in p for p in RC.role_problems("implement", acc, None)))
        touched = {**base, "files_touched_or_referenced": ["src/app.py", "tests/test_a.py"]}
        self.assertTrue(any("test_integrity" in p for p in RC.role_problems("implement", touched, None)))
        ok = {**touched, "closeout": {"test_integrity": {"cmd": "x", "exit": 0}}}
        self.assertEqual([p for p in RC.role_problems("implement", ok, None) if "test_integrity" in p], [])

    def test_docs_named_tests_or_spec_are_not_test_paths(self):
        base = {"status": "completed", "pattern_reference": "a.py:1", "extra": {"files_modified": 1, "test_results": {"commands": [{"cmd": "t", "exit": 0}]}},
                "files_touched_or_referenced": ["docs/spec/readme.md", "docs/tests/index.md", "src/app.py"]}
        self.assertEqual([p for p in RC.role_problems("implement", base, None) if "test_integrity" in p], [])
        base["files_touched_or_referenced"].append("spec/app.rb")
        self.assertTrue(any("test_integrity" in p for p in RC.role_problems("implement", base, None)))

    def test_green_test_return_needs_integrity_exit_zero(self):
        self.assertTrue(any("test_integrity" in p for p in RC.integrity_problems({"gate": "GREEN"}, "test")))
        self.assertEqual(RC.integrity_problems({"gate": "GREEN", "test_integrity": {"exit": 0}}, "test"), [])
        self.assertEqual(RC.integrity_problems({"gate": "RED"}, "test"), [])

    def test_clean_or_absent_passes(self):
        self.assertEqual(RC.integrity_problems({"test_integrity": {"cmd": "x", "exit": 0}}), [])
        self.assertEqual(RC.integrity_problems({}), [])

    def test_non_integer_exit_flagged(self):
        self.assertTrue(RC.integrity_problems({"test_integrity": {"cmd": "x", "exit": "0"}}))


if __name__ == "__main__":
    unittest.main()
