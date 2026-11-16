"""Tests for scripts/review-packet.py: the task table, the base lookup, the exit contract and the diff-only copy."""
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

import yaml

SCRIPT = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts' / 'review-packet.py'
sys.path.insert(0, str(SCRIPT.parent))
from plan_paths import ephemeral_dir  # noqa: E402
spec = importlib.util.spec_from_file_location('review_packet', SCRIPT)
RP = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RP)

TASKS = """# Tasks: demo

## Wave 1

- [ ] 1.1 Edit a and b
  Files: a.txt, b.txt
  Covers: Valid login
  Done when: a changes
  Test: unit

- [ ] 1.2 Create c
  Files: c.txt
  Covers: none
  Done when: c exists
  Test: none
"""


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


class Fixture:
    """root/openspec/changes/demo with tasks 1.1 (edits a.txt and b.txt) and 1.2 (c.txt); backups in root/bk/demo/1.1"""

    def __init__(self, where='openspec/changes/demo'):
        self.tmp = tempfile.TemporaryDirectory(prefix='review-packet-')
        self.root = Path(self.tmp.name)
        self.plan = self.root / where
        self.bk = self.root / 'bk'
        put(self.plan / 'tasks.md', TASKS)
        put(self.bk / 'demo/1.1/a.txt', 'one\ntwo\n')
        put(self.bk / 'demo/1.1/b.txt', 'alpha\nbeta\n')
        put(self.bk / 'demo/1.2/c.txt', '')
        put(self.root / 'a.txt', 'one\nTWO\n')
        put(self.root / 'b.txt', 'alpha\nBETA\n')
        put(self.root / 'c.txt', 'new\n')
        self.out = self.root / 'out'
        self.only = self.root / 'diff-only.md'

    def run(self, *extra):
        with redirect_stderr(io.StringIO()):
            return RP.main([str(self.plan), '--round', '0', '--backups', str(self.bk), '--out-dir', str(self.out),
                            '--diff-only-out', str(self.only), *extra])

    def packet(self):
        return (self.out / 'review-packet-r0.md').read_text(encoding='utf-8')


class PacketTests(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()
        self.addCleanup(self.fx.tmp.cleanup)

    def test_table_and_diffs(self):
        self.assertEqual(self.fx.run(), 0)
        text = self.fx.packet()
        self.assertIn('| 1.1 | Valid login | unit |', text)
        self.assertIn('| 1.2 | none | none |', text)
        self.assertIn('+TWO', text)
        self.assertIn('+new', text)
        self.assertEqual(oct((self.fx.out / 'review-packet-r0.md').stat().st_mode & 0o777), '0o666' if os.name == 'nt' else '0o644')

    def test_missing_base_prints_no_base_and_exits_1(self):
        (self.fx.bk / 'demo/1.1/a.txt').unlink()
        self.assertEqual(self.fx.run(), 1)
        self.assertIn('NO BASE', self.fx.packet())

    def test_diff_only_file_carries_no_plan_text(self):
        self.fx.run()
        only = self.fx.only.read_text(encoding='utf-8')
        for token in ('Valid login', '1.1', 'demo', 'Covers'):
            self.assertNotIn(token, only)
        self.assertIn('+TWO', only)

    def test_base_dir_diffs_only_the_fix_round_change(self):
        fix = self.fx.root / 'fix'
        put(fix / 'a.txt', 'one\nTWO\n')
        put(self.fx.root / 'a.txt', 'one\nTWO\nthree\n')
        self.assertEqual(self.fx.run('--base-dir', str(fix)), 0)
        only = self.fx.only.read_text(encoding='utf-8')
        self.assertIn('+three', only)
        self.assertNotIn('-two', only)
        self.assertNotIn('b.txt', only)

    def test_base_dir_diffs_a_file_created_in_the_fix_round_against_empty(self):
        fix = self.fx.root / 'fix'
        fix.mkdir()
        put(self.fx.plan / 'errors.yaml', yaml.safe_dump({'errors': [
            {'round': 1, 'analysis': {'fix_list': [{'id': 'FX-1-1', 'files': [{'path': 'g.txt'}]}]}}]}))
        put(self.fx.root / 'g.txt', 'gee\n')
        self.assertEqual(self.fx.run('--base-dir', str(fix)), 0)
        self.assertIn('+gee', self.fx.only.read_text(encoding='utf-8'))
        self.assertIn('created in fix round', self.fx.packet())

    def test_missing_base_dir_and_empty_fix_diff_exit_1(self):
        self.assertEqual(self.fx.run('--base-dir', str(self.fx.root / 'nope')), 1)
        self.assertIn('NO BASE', self.fx.packet())
        fix = self.fx.root / 'fix'
        fix.mkdir()
        self.assertEqual(self.fx.run('--base-dir', str(fix)), 1)
        self.assertIn('NO BASE: empty fix diff', self.fx.packet())

    def test_unreadable_change_and_folder_outside_openspec_exit_2(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(RP.main([str(self.fx.root / 'openspec/changes/none'), '--round', '0']), 2)
        tmp = tempfile.TemporaryDirectory(prefix='review-packet-')
        self.addCleanup(tmp.cleanup)
        put(Path(tmp.name) / 'elsewhere/demo/tasks.md', TASKS)
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(RP.main([str(Path(tmp.name) / 'elsewhere/demo'), '--round', '0']), 2)
        self.assertIn('is not inside an openspec/ workspace', err.getvalue())

    def test_deleted_node_modules_file_is_one_line_in_both_outputs(self):
        put(self.fx.bk / 'demo/1.1/node_modules/pkg/index.js', 'BODY-ONE\nBODY-TWO\nBODY-THREE\n')
        put(self.fx.plan / 'tasks.md', TASKS.replace('a.txt, b.txt', 'a.txt, node_modules/pkg/index.js'))
        self.fx.run()
        for text in (self.fx.packet(), self.fx.only.read_text(encoding='utf-8')):
            self.assertEqual(text.count('node_modules/pkg/index.js deleted (3 lines)'), 1)
            self.assertNotIn('BODY-', text)

    def test_glob_path_is_labelled_and_does_not_exit_1(self):
        put(self.fx.plan / 'tasks.md', TASKS.replace('a.txt, b.txt', 'a.txt, logs/*.txt'))
        self.assertEqual(self.fx.run(), 0)
        self.assertIn('| logs/*.txt | glob: not expanded |', self.fx.packet())
        self.assertNotIn('NO BASE', self.fx.packet())

    def test_directory_path_expands_to_its_files(self):
        put(self.fx.bk / 'demo/1.1/d/x.txt', 'x1\n')
        put(self.fx.root / 'd/x.txt', 'x2\n')
        put(self.fx.root / 'd/y.txt', 'y\n')
        put(self.fx.plan / 'tasks.md', TASKS.replace('a.txt, b.txt', 'a.txt, d'))
        self.fx.run()
        self.assertIn('### d/x.txt', self.fx.packet())
        self.assertIn('### d/y.txt', self.fx.packet())

    def test_git_base_ref_is_read_with_git_show(self):
        if shutil.which('git') is None:
            self.skipTest('git missing')
        root = self.fx.root
        git = ['git', '-C', str(root), '-c', 'user.name=t', '-c', 'user.email=t@t']
        subprocess.run(git + ['init', '-q'], check=True)
        put(root / 'g.txt', 'g1\n')
        subprocess.run(git + ['add', 'g.txt'], check=True)
        subprocess.run(git + ['commit', '-q', '-m', 'base'], check=True)
        sha = subprocess.run(git + ['rev-parse', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
        put(root / 'g.txt', 'g2\n')
        put(self.fx.plan / 'tasks.md', TASKS.replace('a.txt, b.txt', 'a.txt, g.txt'))
        self.fx.run('--base-ref', sha)
        self.assertIn(f'git {sha}', self.fx.packet())
        self.assertIn('-g1', self.fx.packet())
        self.assertIn('+g2', self.fx.packet())

    def test_a_backup_of_another_plan_with_the_same_task_id_is_ignored(self):
        shutil.rmtree(self.fx.bk / 'demo')
        put(self.fx.bk / '1.1/a.txt', 'stale from another plan\n')
        self.assertEqual(self.fx.run(), 1)
        self.assertNotIn('stale from another plan', self.fx.packet())
        self.assertIn('NO BASE', self.fx.packet())

    def _git_repo(self):
        root = self.fx.root
        git = ['git', '-C', str(root), '-c', 'user.name=t', '-c', 'user.email=t@t']
        subprocess.run(git + ['init', '-q'], check=True)
        put(root / 'g.txt', 'g1\n')
        subprocess.run(git + ['add', 'g.txt'], check=True)
        subprocess.run(git + ['commit', '-q', '-m', 'base'], check=True)
        sha = subprocess.run(git + ['rev-parse', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
        put(root / 'g.txt', 'g2\n')
        put(self.fx.plan / 'tasks.md', TASKS.replace('a.txt, b.txt', 'g.txt'))
        return sha

    def test_base_ref_in_a_git_work_tree_beats_a_backup(self):
        if shutil.which('git') is None:
            self.skipTest('git missing')
        sha = self._git_repo()
        put(self.fx.bk / 'demo/1.1/g.txt', 'backup body\n')
        self.fx.run('--base-ref', sha)
        self.assertIn(f'git {sha}', self.fx.packet())
        self.assertIn('-g1', self.fx.packet())
        self.assertNotIn('backup body', self.fx.packet())

    def test_invalid_base_ref_exits_2_and_writes_nothing(self):
        if shutil.which('git') is None:
            self.skipTest('git missing')
        self._git_repo()
        err = io.StringIO()
        with redirect_stderr(err):
            code = RP.main([str(self.fx.plan), '--round', '0', '--backups', str(self.fx.bk), '--out-dir', str(self.fx.out), '--base-ref', 'mian'])
        self.assertEqual(code, 2)
        self.assertIn('mian', err.getvalue())
        self.assertFalse(self.fx.out.exists())

    def test_path_outside_the_workspace_is_never_read(self):
        outside = Path(tempfile.mkdtemp(prefix='rp-outside-'))
        self.addCleanup(shutil.rmtree, outside, True)
        put(outside / 'secret.txt', 'TOP-SECRET-BODY\n')
        for name in (str(outside / 'secret.txt'), '../' + outside.name + '/secret.txt'):
            put(self.fx.plan / 'tasks.md', TASKS.replace('a.txt, b.txt', name))
            put(self.fx.bk / 'demo/1.1/placeholder', '')
            code = self.fx.run()
            self.assertEqual(code, 1, name)
            self.assertNotIn('TOP-SECRET-BODY', self.fx.packet(), name)
            self.assertIn('NO BASE: outside workspace', self.fx.packet(), name)

    def test_default_packet_goes_to_cm_tmp_and_leaves_the_change_folder_alone(self):
        with redirect_stderr(io.StringIO()):
            RP.main([str(self.fx.plan), '--round', '3', '--backups', str(self.fx.bk)])
        self.assertTrue((ephemeral_dir(self.fx.root, 'demo') / 'review-packet-r3.md').is_file())
        self.assertEqual(sorted(p.name for p in self.fx.plan.iterdir()), ['tasks.md'])

    def test_write_leaves_no_temp_file_when_replace_fails(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        real = RP.os.replace
        RP.os.replace = lambda *a, **k: (_ for _ in ()).throw(OSError('replace failed'))
        try:
            with self.assertRaises(OSError):
                RP.write(str(d / 'packet.md'), 'text')
        finally:
            RP.os.replace = real
        self.assertEqual([p.name for p in d.iterdir() if p.name.startswith('.review-packet-')], [])


if __name__ == '__main__':
    unittest.main()
