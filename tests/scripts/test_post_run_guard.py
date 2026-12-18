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

    def wave_tree(self, *paths):
        env = {'GIT_INDEX_FILE': str(self.d / '.git' / 'wave-idx'), 'PATH': '/usr/bin:/bin:/opt/homebrew/bin',
               'HOME': str(self.d)}
        out = []
        for cmd in (['read-tree', 'HEAD'], ['add'] + list(paths), ['write-tree']):
            p = subprocess.run(['git', '-C', str(self.d)] + cmd, check=True, capture_output=True, text=True, env=env)
            out.append(p.stdout.strip())
        return out[-1]

    def test_base_ignores_earlier_wave_work(self):
        (self.d / 'src' / 'b.py').write_text('2\n')
        (self.d / 'new.py').write_text('x\n')
        base = self.wave_tree('src/b.py', 'new.py')
        self.assertEqual(self.run_guard('--files', 'src/a.py')[0], 1)
        self.assertEqual(self.run_guard('--files', 'src/a.py', '--base', base)[0], 0)

    def test_base_flags_work_after_the_base(self):
        (self.d / 'src' / 'b.py').write_text('2\n')
        (self.d / 'new.py').write_text('x\n')
        base = self.wave_tree('src/b.py', 'new.py')
        (self.d / 'src' / 'b.py').write_text('3\n')
        (self.d / 'late.py').write_text('y\n')
        (self.d / 'new.py').write_text('z\n')
        rc, out = self.run_guard('--files', 'src/a.py', '--base', base)
        self.assertEqual(rc, 1)
        for path in ('src/b.py', 'late.py', 'new.py'):
            self.assertIn('outside Files: ' + path, out)

    def test_non_ascii_path_is_not_c_quoted(self):
        (self.d / '\xe9.py').write_text('x\n')
        self.assertEqual(self.run_guard('--files', '\xe9.py')[0], 0)
        (self.d / 'src' / '\xfc.py').write_text('x\n')
        rc, out = self.run_guard('--files', '\xe9.py')
        self.assertEqual(rc, 1)
        self.assertIn('outside Files: src/\xfc.py', out)

    def test_non_ascii_path_of_an_earlier_wave_is_ignored_with_base(self):
        (self.d / '\xe9.py').write_text('x\n')
        base = self.wave_tree('\xe9.py')
        self.assertEqual(self.run_guard('--files', 'src/a.py', '--base', base)[0], 0)

    def test_base_head_is_the_default(self):
        (self.d / 'src' / 'b.py').write_text('2\n')
        (self.d / 'new.py').write_text('x\n')
        for files in ('src/a.py', 'src/a.py, src/b.py, new.py'):
            self.assertEqual(self.run_guard('--files', files), self.run_guard('--files', files, '--base', 'HEAD'))
        self.assertEqual(self.run_guard('--files', 'src/a.py')[0], 1)
        self.assertEqual(self.run_guard('--files', 'src/a.py, src/b.py, new.py')[0], 0)

    def test_bad_base_exits_two(self):
        rc, out = self.run_guard('--files', 'src/a.py', '--base', 'no-such-ref')
        self.assertEqual(rc, 2)
        self.assertIn('post_run_guard: ', out)
        self.assertNotIn('unrecognized arguments', out)

    def test_usage_errors(self):
        self.assertEqual(self.run_guard()[0], 2)
        self.assertEqual(self.run_guard('--files', 'a', '--acceptance', 'x.json')[0], 2)


if __name__ == '__main__':
    unittest.main()
