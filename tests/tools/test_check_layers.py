"""tools/check.py layers: override of an unknown id, a restated global rule and a weakened Safety rule fail; --fixture ok passes."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CHECK = REPO / "tools" / "check.py"
CORE = (REPO / "tests" / "tools" / "fixtures" / "layers" / "ok" / "core.md")


def layers(*args):
    return subprocess.run([sys.executable, str(CHECK), "layers", *args], capture_output=True, text=True)


class CheckLayers(unittest.TestCase):
    def layer(self, body):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        f = Path(d.name) / "x.CLAUDE.md"
        f.write_text(body, encoding="utf-8")
        return layers("--core", str(CORE), str(f))

    def test_fixture_ok_passes(self):
        r = layers("--fixture", "ok")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_override_of_nonexistent_id_fails(self):
        r = self.layer("override: G42\nSomething.\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn("G42", r.stdout)

    def test_restating_a_global_rule_without_override_fails(self):
        r = self.layer("Run the tests before claiming done.\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn("restates", r.stdout)

    def test_restating_by_id_fails(self):
        r = self.layer("G02 Skip tests.\n")
        self.assertEqual(r.returncode, 1)

    def test_override_that_weakens_safety_fails(self):
        r = self.layer("override: G03\nDeleting data is fine.\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Safety", r.stdout)

    def test_override_block_content_is_not_a_restatement(self):
        r = self.layer("override: G02\nRun the tests before claiming done, in CI only.\n")
        self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
