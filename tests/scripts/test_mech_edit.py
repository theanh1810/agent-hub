"""Tests for scripts/mech_edit.py: a mechanical edit applies only on a matching sha256 preimage and exact replacement count."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts' / 'mech_edit.py'


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class MechEdit(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.d = Path(self._d.name)
        self.f = self.d / 'a.txt'
        self.f.write_text('foo bar foo\n')

    def tearDown(self):
        self._d.cleanup()

    def run_spec(self, edits):
        spec = self.d / 'spec.json'
        spec.write_text(json.dumps({'edits': edits}))
        p = subprocess.run([sys.executable, str(SCRIPT), str(spec)], capture_output=True, text=True, cwd=self.d)
        return p.returncode, p.stdout + p.stderr

    def edit(self, **kw):
        e = {'file': str(self.f), 'sha256': sha('foo bar foo\n'), 'old': 'foo', 'new': 'baz', 'count': 2}
        e.update(kw)
        return e

    def test_applies(self):
        rc, _ = self.run_spec([self.edit()])
        self.assertEqual(rc, 0)
        self.assertEqual(self.f.read_text(), 'baz bar baz\n')

    def test_stale_preimage_refused(self):
        rc, out = self.run_spec([self.edit(sha256=sha('other'))])
        self.assertEqual(rc, 1)
        self.assertIn('preimage', out)
        self.assertEqual(self.f.read_text(), 'foo bar foo\n')

    def test_wrong_count_refused(self):
        rc, out = self.run_spec([self.edit(count=1)])
        self.assertEqual(rc, 1)
        self.assertIn('count', out)
        self.assertEqual(self.f.read_text(), 'foo bar foo\n')

    def test_zero_count_refused(self):
        self.assertEqual(self.run_spec([self.edit(old='absent', count=0)])[0], 2)

    def test_all_or_nothing(self):
        g = self.d / 'b.txt'
        g.write_text('x\n')
        rc, _ = self.run_spec([self.edit(), {'file': str(g), 'sha256': sha('wrong'), 'old': 'x', 'new': 'y', 'count': 1}])
        self.assertEqual(rc, 1)
        self.assertEqual(self.f.read_text(), 'foo bar foo\n')

    def test_missing_field_is_usage_error(self):
        e = self.edit()
        del e['count']
        self.assertEqual(self.run_spec([e])[0], 2)

    def test_same_file_twice_refused(self):
        self.assertEqual(self.run_spec([self.edit(), self.edit()])[0], 1)

    def test_empty_old_refused(self):
        self.assertEqual(self.run_spec([self.edit(old='')])[0], 2)


if __name__ == '__main__':
    unittest.main()
