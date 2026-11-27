"""Tests for scripts/check_cites.py: every fact line (a bullet) cites file:line and the cited line exists."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts' / 'check_cites.py'


class CheckCites(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.d = Path(self._d.name)
        (self.d / 'src').mkdir()
        (self.d / 'src' / 'a.py').write_text('l1\nl2\nl3\n')

    def tearDown(self):
        self._d.cleanup()

    def run_doc(self, text):
        doc = self.d / 'doc.md'
        doc.write_text(text)
        p = subprocess.run([sys.executable, str(SCRIPT), str(doc), '--root', str(self.d)], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_valid_cites(self):
        rc, _ = self.run_doc('# Title\n\nprose is not a fact line\n\n- The login runs here (src/a.py:2).\n- Range src/a.py:1-3 holds it.\n')
        self.assertEqual(rc, 0)

    def test_line_past_end_exit_1(self):
        rc, out = self.run_doc('- claim (src/a.py:4).\n')
        self.assertEqual(rc, 1)
        self.assertIn('doc.md:1', out)

    def test_missing_file_exit_1(self):
        self.assertEqual(self.run_doc('- claim (src/nope.py:1).\n')[0], 1)

    def test_fact_line_without_cite_exit_1(self):
        rc, out = self.run_doc('- a claim with no cite\n')
        self.assertEqual(rc, 1)
        self.assertIn('no file:line', out)

    def test_range_end_past_file_exit_1(self):
        self.assertEqual(self.run_doc('- claim src/a.py:2-9\n')[0], 1)

    def test_path_escape_refused(self):
        self.assertEqual(self.run_doc('- claim (../x.py:1).\n')[0], 1)

    def test_fenced_code_skipped(self):
        self.assertEqual(self.run_doc('```\n- not a fact line\n```\n')[0], 0)

    def test_usage_error(self):
        p = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True)
        self.assertEqual(p.returncode, 2)


if __name__ == '__main__':
    unittest.main()
