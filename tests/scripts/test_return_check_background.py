"""A completed implement or test return must not carry a pending background job (scripts/return-check.py)."""
import importlib.util
import json
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "scripts" / "return-check.py"
spec = importlib.util.spec_from_file_location("return_check", SCRIPT)
RC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RC)

FLAG = "`background_jobs` must be empty at handback: stop the job you started, by its task id"


def found(role, obj):
    sections = "\n\n".join("%s\nx" % s for s in RC.SECTIONS)
    text = "[%s · model: sonnet]\n\n%s\n\n```json\n%s\n```\n" % (role, sections, json.dumps(obj))
    return RC.problems(text, role, cwd="/nonexistent-cwd", model="sonnet")


class BackgroundJobs(unittest.TestCase):
    def test_completed_implement_with_pending_job_is_flagged(self):
        self.assertIn(FLAG, found("implement", {"status": "completed", "background_jobs": ["bx1"]}))

    def test_completed_test_with_pending_job_is_flagged(self):
        self.assertIn(FLAG, found("test", {"status": "completed", "background_jobs": ["bx1"]}))

    def test_empty_list_passes(self):
        self.assertNotIn(FLAG, found("implement", {"status": "completed", "background_jobs": []}))

    def test_absent_key_passes(self):
        self.assertNotIn(FLAG, found("implement", {"status": "completed"}))


if __name__ == "__main__":
    unittest.main()
