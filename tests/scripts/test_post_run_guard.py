"""Tests for scripts/post_run_guard.py: the diff stays inside the task Files; test names equal acceptance[] as sets."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts' / 'post_run_guard.py'


def git(d, *a):
    subprocess.run(['git', '-C', str(d)] + list(a), check=True, capture_output=True,
                   env={'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t', 'GIT_COMMITTER_NAME': 't',
                        'GIT_COMMITTER_EMAIL': 't@t', 'PATH': '/usr/bin:/bin:/opt/homebrew/bin', 'HOME': str(d)})


class PostRunGuard(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.d = Path(self._d.name)
        git(self.d, 'init', '-q')
        (self.d / 'src').mkdir()
        (self.d / 'src' / 'a.py').write_text('1\n')
        (self.d / 'src' / 'b.py').write_text('1\n')
        git(self.d, 'add', '.')
        git(self.d, 'commit', '-qm', 'init')

    def tearDown(self):
        self._d.cleanup()

    def run_guard(self, *args):
        p = subprocess.run([sys.executable, str(SCRIPT), '--repo', str(self.d)] + list(args), capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_inside_files_ok(self):
        (self.d / 'src' / 'a.py').write_text('2\n')
        self.assertEqual(self.run_guard('--files', 'src/a.py, src/b.py')[0], 0)

    def test_outside_files_exit_1(self):
        (self.d / 'src' / 'b.py').write_text('2\n')
        rc, out = self.run_guard('--files', 'src/a.py')
        self.assertEqual(rc, 1)
        self.assertIn('src/b.py', out)

    def test_new_untracked_file_outside_is_caught(self):
        (self.d / 'new.py').write_text('x\n')
        self.assertEqual(self.run_guard('--files', 'src/a.py')[0], 1)

    def test_cm_tmp_ignored(self):
        (self.d / '.cm-tmp').mkdir()
        (self.d / '.cm-tmp' / 'log.txt').write_text('x\n')
        self.assertEqual(self.run_guard('--files', 'src/a.py')[0], 0)

    def test_names_equal_acceptance_as_sets(self):
        acc = self.d.parent / (self.d.name + '-acc.json')
        names = self.d.parent / (self.d.name + '-names.txt')
        acc.write_text(json.dumps(['test_a', {'id': 'test_b'}]))
        names.write_text('test_b\ntest_a\n')
        self.assertEqual(self.run_guard('--files', 'src/a.py', '--acceptance', str(acc), '--test-names', str(names))[0], 0)
        names.write_text('test_a\n')
        rc, out = self.run_guard('--files', 'src/a.py', '--acceptance', str(acc), '--test-names', str(names))
        self.assertEqual(rc, 1)
        self.assertIn('test_b', out)
        names.write_text('test_a\ntest_b\ntest_extra\n')
        rc, out = self.run_guard('--files', 'src/a.py', '--acceptance', str(acc), '--test-names', str(names))
        self.assertEqual(rc, 1)
        self.assertIn('test_extra', out)

    def test_usage_errors(self):
        self.assertEqual(self.run_guard()[0], 2)
        self.assertEqual(self.run_guard('--files', 'a', '--acceptance', 'x.json')[0], 2)


if __name__ == '__main__':
    unittest.main()
