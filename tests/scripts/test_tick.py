"""Tests for `agent-hub tick`: boxes of named tasks only, atomic and line-ending safe, and the wave tree hash."""
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AGENT_HUB = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'bin' / 'agent-hub'

TASKS = """# Tasks: demo

## Wave 1

- [ ] 1.1 Add login
  Files: src/a.py
  Done when: a
- [ ] 1.2 Add logout
  Files: src/[id].py, src/gone.py
  Done when: b

## Wave 2

- [ ] 2.1 Add profile
  Files: src/c.py
  Done when: c
"""


class TickTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='agent-hub-tick-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.tasks = self.root / 'openspec/changes/demo/tasks.md'
        self.write('openspec/changes/demo/tasks.md', TASKS)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode('utf-8'))

    def git(self, *args):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', *args],
                              cwd=self.root, check=True, capture_output=True, text=True).stdout

    def commit_base(self):
        self.git('init', '-q')
        for name in ('src/a.py', 'src/c.py', 'src/i.py', 'src/gone.py', 'other.py'):
            self.write(name, 'base\n')
        self.git('add', '-A')
        self.git('commit', '-qm', 'base')

    def tick(self, *ids):
        return subprocess.run([sys.executable, '-B', '-I', str(AGENT_HUB), 'tick', str(self.tasks), *ids],
                              cwd=self.root, capture_output=True, text=True, timeout=30)

    def boxes(self):
        return [line[:9] for line in self.tasks.read_text(encoding='utf-8').splitlines() if line.startswith('- [')]

    def test_tick_unknown_id_changes_nothing(self):
        before = self.tasks.read_bytes()
        result = self.tick('1.1', '9.9')
        self.assertEqual(result.returncode, 1)
        self.assertIn('9.9', result.stderr)
        self.assertEqual(self.tasks.read_bytes(), before)
        self.assertEqual(self.tick('1.1').returncode, 0)
        self.assertEqual(self.boxes(), ['- [x] 1.1', '- [ ] 1.2', '- [ ] 2.1'])

    def test_line_endings_and_mode_are_kept(self):
        self.write('openspec/changes/demo/tasks.md', TASKS.replace('\n', '\r\n'))
        self.tasks.chmod(0o644)
        self.assertEqual(self.tick('1.1').returncode, 0)
        expected = TASKS.replace('- [ ] 1.1', '- [x] 1.1').replace('\n', '\r\n')
        self.assertEqual(self.tasks.read_bytes(), expected.encode('utf-8'))
        self.assertEqual(stat.S_IMODE(os.stat(self.tasks).st_mode), 0o644)
        self.assertEqual(list(self.tasks.parent.iterdir()), [self.tasks])

    def test_wave_tree_holds_the_files_of_every_ticked_task_only(self):
        self.commit_base()
        for name in ('src/a.py', 'src/[id].py', 'src/c.py', 'other.py'):
            self.write(name, 'changed\n')
        (self.root / 'src/gone.py').unlink()
        first = self.tick('1.1', '1.2')
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.tick('2.1')
        self.assertEqual(second.returncode, 0, second.stderr)
        for result, changed in ((first, ['src/[id].py', 'src/a.py', 'src/gone.py']),
                                (second, ['src/[id].py', 'src/a.py', 'src/c.py', 'src/gone.py'])):
            tree = result.stdout.split('wave tree: ')[1].split()[0]
            self.assertEqual(self.git('diff', '--name-only', 'HEAD', tree).split(), changed)
        self.assertEqual(self.git('diff', '--cached', '--name-only'), '')

    def test_outside_git_ticks_and_says_there_is_no_tree(self):
        result = self.tick('2.1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('wave tree: none', result.stdout)

    def test_a_failed_tree_leaves_the_file_unticked(self):
        self.git('init', '-q')   # no commit: HEAD cannot be read
        result = self.tick('1.1')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.tasks.read_bytes(), TASKS.encode('utf-8'))


if __name__ == '__main__':
    unittest.main()
