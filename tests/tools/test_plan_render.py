"""Tests for `tools/check.py plan-render CHANGE_DIR`: plan.vi.md carries design.yaml's id, Files, Covers and Test, one block per task."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECK = Path(__file__).resolve().parents[2] / "tools" / "check.py"

DESIGN = """tasks:
  - id: "1.1"
    files: [src/a.py, src/b.py]
    covers: [Login works]
    test: [unit]
  - id: "1.2"
    files: [config.yaml]
    covers: []
    test: [script]
"""


def block(tid, files, covers, test):
    return ("### %s Ti\u00eau \u0111\u1ec1\n\n#### Vi\u1ec7c l\u00e0m v\u00e0 l\u00fd do\n\nx\n\n#### File s\u1ebd s\u1eeda\n\n%s\n\nCovers: %s\nTest: %s\n\n"
            "#### D\u1eef li\u1ec7u v\u00e0 m\u00e0n h\u00ecnh b\u1ecb \u1ea3nh h\u01b0\u1edfng\n\nKh\u00f4ng c\u00f3\n\n") % (tid, "\n".join("- " + f for f in files), covers, test)


OK = "# K\u1ebf ho\u1ea1ch: c\n\n" + block("1.1", ["src/a.py", "src/b.py"], "Login works", "unit") + block("1.2", ["config.yaml"], "none", "script")


def run(plan, design=DESIGN):
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "plan.vi.md").write_text(plan)
        (Path(d) / "design.yaml").write_text(design)
        p = subprocess.run([sys.executable, str(CHECK), "plan-render", d], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr


class PlanRender(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(run(OK)[0], 0)

    def test_files_drift(self):
        rc, out = run(OK.replace("- src/b.py", "- src/c.py"))
        self.assertEqual(rc, 1)
        self.assertIn("1.1", out)

    def test_covers_drift(self):
        self.assertEqual(run(OK.replace("Covers: Login works", "Covers: Other"))[0], 1)

    def test_test_drift(self):
        self.assertEqual(run(OK.replace("Test: script", "Test: unit"))[0], 1)

    def test_missing_block(self):
        self.assertEqual(run(OK.split("### 1.2")[0])[0], 1)

    def test_extra_block(self):
        self.assertEqual(run(OK + block("1.3", ["z"], "none", "unit"))[0], 1)

    def test_duplicate_block(self):
        self.assertEqual(run(OK + block("1.1", ["src/a.py", "src/b.py"], "Login works", "unit"))[0], 1)

    def test_no_design_tasks_is_usage_error(self):
        self.assertEqual(run(OK, design="flows: []\n")[0], 2)


TPL = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "templates" / "plan"


class TemplatesFeedRender(unittest.TestCase):
    """The shipped templates carry what plan-render reads; filled with real values they pass."""

    def test_filled_templates_pass(self):
        import re
        design = (TPL / "design-template.yaml").read_text()
        plan = (TPL / "plan.vi-template.md").read_text()
        for key in ("tasks:", "id:", "files:", "covers:", "test:"):
            self.assertIn(key, design)
        for key in ("#### File s\u1ebd s\u1eeda", "\nCovers: ", "\nTest: "):
            self.assertIn(key, plan)
        design = re.sub(r"\{\{path one\}\}, \{\{path two\}\}", "src/a.py", design)
        design = design.replace("{{scenario name}}", "Login works").replace("{{unit|integration|contract|e2e|security|script}}", "unit")
        plan = plan.replace("### 1.1 {{ti\u00eau \u0111\u1ec1 task}}", "### 1.1 T").replace("- {{\u0111\u01b0\u1eddng d\u1eabn file}}", "- src/a.py")
        plan = re.sub(r"(?m)^Covers: .*$", "Covers: Login works", plan)
        plan = re.sub(r"(?m)^Test: .*$", "Test: unit", plan)
        self.assertEqual(run(plan, design)[0], 0, run(plan, design))


if __name__ == "__main__":
    unittest.main()
