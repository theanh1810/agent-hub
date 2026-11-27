"""Tests for scripts/case-lint.py: a case list (templates/test/CASE-LIST-template.md shape) keeps to the enums and gives each scenario happy + error or a waiver."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LINT = REPO / "plugins" / "agent-hub" / "scripts" / "case-lint.py"
KINDS = "happy edge error fallback timeout retry security partial_failure concurrency migration".split()
HEAD = "| id | covers | layer | kind | nfr | tags | given / when / then | expected | status |\n|---|---|---|---|---|---|---|---|---|\n"


def row(i, scen, kind, layer="unit", nfr="", tags=""):
    return "| TC-1.1-%d | %s | %s | %s | %s | %s | g/w/t | e | pass |\n" % (i, scen, layer, kind, nfr, tags)


def lint(body):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "cases.md"
        f.write_text("# Cases\n\n" + HEAD + body, encoding="utf-8")
        p = subprocess.run([sys.executable, str(LINT), str(f)], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr


class CaseLint(unittest.TestCase):
    def test_every_kind_passes(self):
        body = "".join(row(i, "S%d" % i, "happy") + row(i + 50, "S%d" % i, "error") for i in range(1))
        body += "".join(row(10 + i, "S0", k) for i, k in enumerate(KINDS) if k not in ("happy", "error"))
        self.assertEqual(lint(body)[0], 0, lint(body))

    def test_unknown_kind_fails(self):
        rc, out = lint(row(1, "S", "happy") + row(2, "S", "error") + row(3, "S", "chaos"))
        self.assertEqual(rc, 1)
        self.assertIn("chaos", out)

    def test_scenario_with_only_happy_fails(self):
        rc, out = lint(row(1, "S", "happy"))
        self.assertEqual(rc, 1)
        self.assertIn("error", out)

    def test_waiver_with_evidence_passes(self):
        body = row(1, "S", "happy") + "| WAIVE | S | error | no input can fail it | src/a.py:12 |\n"
        self.assertEqual(lint(body)[0], 0)

    def test_waiver_without_evidence_fails(self):
        rc, out = lint(row(1, "S", "happy") + "| WAIVE | S | error | cannot fail |  |\n")
        self.assertEqual(rc, 1)
        self.assertIn("evidence", out)

    def test_bad_layer_nfr_and_tag_fail(self):
        base = row(1, "S", "happy") + row(2, "S", "error")
        self.assertEqual(lint(base + row(3, "S", "edge", layer="acceptance"))[0], 1)
        self.assertEqual(lint(base + row(3, "S", "edge", nfr="speed"))[0], 1)
        self.assertEqual(lint(base + row(3, "S", "edge", tags="flaky"))[0], 1)
        self.assertEqual(lint(base + row(3, "S", "edge", nfr="performance, recovery", tags="smoke"))[0], 0)


if __name__ == "__main__":
    unittest.main()
