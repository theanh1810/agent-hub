"""Tests for scripts/worktree-reap.py: every case builds scratch git repos and a scratch parent project and runs the CLI."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts' / 'worktree-reap.py'
GIT = ['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false']


def git(cwd, *args):
    return subprocess.run(GIT + list(args), cwd=cwd, check=True, capture_output=True, text=True)


@unittest.skipIf(os.name == 'nt', 'worktree-reap is macOS/Linux only')
class WorktreeReapTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='wt-reap-')
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.cfg = self.tmp / 'cfg'
        self.repo = self.tmp / 'repo'
        self.repo.mkdir()
        git(self.repo, 'init', '-q', '-b', 'main')
        (self.repo / 'a.txt').write_text('a\n')
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-q', '-m', 'init')
        self.parent = self.tmp / 'parent'
        (self.parent / '.agent-hub' / 'worktrees').mkdir(parents=True)
        (self.parent / '.worktrees').mkdir()
        (self.parent / '.agent-hub' / 'project.json').write_text(json.dumps(
            {'name': 'p', 'docs': 'required', 'repos': {'repo': {'path': str(self.repo), 'base_branch': 'main'}}}))
        self.bin = self.tmp / 'bin'
        self.bin.mkdir()

    def worktree(self, name, merged=True, dirty=False, created=None, created_head=None):
        """a worktree with one extra commit; merged=True fast-forwards main onto it"""
        wt = self.parent / '.worktrees' / ('repo--' + name)
        git(self.repo, 'worktree', 'add', '-q', '-b', name, str(wt))
        (wt / (name + '.txt')).write_text('x\n')
        git(wt, 'add', '-A')
        git(wt, 'commit', '-q', '-m', name)
        if merged:
            git(self.repo, 'merge', '-q', '--ff-only', name)
        if dirty:
            (wt / 'scratch.txt').write_text('wip\n')
        marker = self.parent / '.agent-hub' / 'worktrees' / ('repo--' + name + '.json')
        info = {'repo': 'repo', 'path': str(wt), 'branch': name, 'base_branch': 'main'}
        if created is not None:
            info['created'] = created
        if created_head is not None:
            info['created_head'] = created_head
        marker.write_text(json.dumps(info))
        return wt, marker

    def reap(self, *args, path_gh=None):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.cfg), PATH=str(self.bin) + os.pathsep + os.environ['PATH'])
        return subprocess.run([sys.executable, str(SCRIPT), '--project', str(self.parent), *args],
                              capture_output=True, text=True, env=env)

    def stub_gh(self, merged_oid):
        gh = self.bin / 'gh'
        gh.write_text('#!/bin/sh\necho \'[{"headRefName":"x","headRefOid":"%s"}]\'\n' % merged_oid)
        gh.chmod(0o755)

    def no_gh(self):
        gh = self.bin / 'gh'
        gh.write_text('#!/bin/sh\nexit 1\n')
        gh.chmod(0o755)

    def test_merged_clean_removed_marker_gone_branch_kept(self):
        wt, marker = self.worktree('a')
        p = self.reap('--apply', '--local-only')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('PASS remove %s' % wt, p.stdout)
        self.assertFalse(wt.exists())
        self.assertFalse(marker.exists())
        self.assertIn('a', git(self.repo, 'branch', '--list', 'a').stdout)

    def test_dry_run_removes_nothing(self):
        wt, marker = self.worktree('a')
        p = self.reap('--local-only')
        self.assertIn('PASS remove', p.stdout)
        self.assertTrue(wt.exists() and marker.exists())

    def test_dry_run_says_would_remove_not_removed(self):
        self.worktree('a')
        self.worktree('b', merged=False)
        out = self.reap('--local-only').stdout
        self.assertIn('would remove 1 | kept 1', out)
        self.assertNotIn('removed', out)
        self.assertIn('removed 1 | kept 1', self.reap('--apply', '--local-only').stdout)

    def test_unmerged_kept(self):
        wt, marker = self.worktree('a', merged=False)
        p = self.reap('--apply', '--local-only')
        self.assertIn('KEEP %s: not-merged' % wt, p.stdout)
        self.assertTrue(wt.exists() and marker.exists())

    def test_dirty_kept(self):
        wt, _ = self.worktree('a', dirty=True)
        p = self.reap('--apply', '--local-only')
        self.assertIn('KEEP %s: dirty:scratch.txt' % wt, p.stdout)
        self.assertTrue(wt.exists())

    def test_live_cwd_kept(self):
        wt, _ = self.worktree('a')
        child = subprocess.Popen(['sleep', '30'], cwd=str(wt))
        self.addCleanup(child.kill)
        time.sleep(0.3)
        p = self.reap('--apply', '--local-only')
        self.assertIn('KEEP %s: in-use' % wt, p.stdout)
        self.assertTrue(wt.exists())

    def test_recent_transcript_kept(self):
        wt, _ = self.worktree('a.b_c')
        folder = self.cfg / 'projects' / re.sub(r'[^A-Za-z0-9]', '-', str(wt))
        self.assertIn('--', folder.name)   # the path has `.` and `_`: both must become `-`
        folder.mkdir(parents=True)
        (folder / 's.jsonl').write_text('{}\n')
        p = self.reap('--apply', '--local-only')
        self.assertIn('KEEP %s: recent-transcript' % wt, p.stdout)
        os.utime(folder / 's.jsonl', (time.time() - 3600, time.time() - 3600))
        self.assertIn('PASS remove', self.reap('--local-only').stdout)

    def test_missing_transcript_folder_with_a_sibling_prefix_is_unknown_and_kept(self):
        wt, _ = self.worktree('a')
        sibling = self.cfg / 'projects' / (re.sub(r'[^A-Za-z0-9]', '-', str(wt)) + '-extra')
        sibling.mkdir(parents=True)
        p = self.reap('--apply', '--local-only')
        self.assertIn('KEEP %s: transcript-unknown' % wt, p.stdout)
        self.assertTrue(wt.exists())

    def test_missing_transcript_folder_without_siblings_is_not_a_blocker(self):
        wt, _ = self.worktree('a')
        self.assertIn('PASS remove %s' % wt, self.reap('--local-only').stdout)

    def test_fresh_worktree_at_its_creation_head_is_kept(self):
        now = time.strftime('%Y-%m-%dT%H:%M:%S')
        head = git(self.repo, 'rev-parse', 'HEAD').stdout.strip()
        wt = self.parent / '.worktrees' / 'repo--f'
        git(self.repo, 'worktree', 'add', '-q', '--detach', str(wt), 'HEAD')
        marker = self.parent / '.agent-hub' / 'worktrees' / 'repo--f.json'
        marker.write_text(json.dumps({'repo': 'repo', 'path': str(wt), 'base_branch': 'main', 'created': now, 'created_head': head}))
        p = self.reap('--apply', '--local-only')
        self.assertIn('KEEP %s: fresh' % wt, p.stdout)
        self.assertTrue(wt.exists() and marker.exists())

    def test_old_worktree_or_one_that_moved_on_is_not_fresh(self):
        old = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(time.time() - 25 * 3600))
        head = git(self.repo, 'rev-parse', 'HEAD').stdout.strip()
        wt = self.parent / '.worktrees' / 'repo--o'
        git(self.repo, 'worktree', 'add', '-q', '--detach', str(wt), 'HEAD')
        marker = self.parent / '.agent-hub' / 'worktrees' / 'repo--o.json'
        marker.write_text(json.dumps({'repo': 'repo', 'path': str(wt), 'base_branch': 'main', 'created': old, 'created_head': head}))
        self.assertIn('PASS remove %s' % wt, self.reap('--local-only').stdout)
        moved, _ = self.worktree('m', created=time.strftime('%Y-%m-%dT%H:%M:%S'), created_head=head)   # one more commit than `head`
        self.assertIn('PASS remove %s' % moved, self.reap('--local-only').stdout)

    def test_a_marker_without_the_creation_head_is_never_fresh(self):
        wt, _ = self.worktree('a', created=time.strftime('%Y-%m-%dT%H:%M:%S'))
        self.assertIn('PASS remove %s' % wt, self.reap('--local-only').stdout)

    def test_squash_merge_needs_gh(self):
        wt, marker = self.worktree('a', merged=False)
        head = git(wt, 'rev-parse', 'HEAD').stdout.strip()
        self.no_gh()
        p = self.reap('--apply')
        self.assertIn('KEEP %s: merged-unknown' % wt, p.stdout)
        self.assertTrue(wt.exists())
        self.stub_gh(head)
        p = self.reap('--apply')
        self.assertIn('PASS remove %s' % wt, p.stdout)
        self.assertFalse(wt.exists() or marker.exists())

    def test_unlisted_worktree_kept(self):
        wt, _ = self.worktree('a')
        git(self.repo, 'worktree', 'remove', str(wt))
        p = self.reap('--apply', '--local-only')
        self.assertIn('KEEP %s: not-listed' % wt, p.stdout)

    def test_budget_exhausted_keeps_rest(self):
        self.worktree('a')
        p = self.reap('--budget', '-1', '--local-only')
        self.assertIn('KEEP', p.stdout)
        self.assertIn(': budget', p.stdout)

    def test_no_force_argv(self):
        """every subprocess argv of an in-process reap run is free of --force and of -f after remove"""
        spec = importlib_load()
        self.worktree('a')
        seen = []
        real = subprocess.run

        def spy(argv, *a, **kw):
            seen.append(list(argv))
            return real(argv, *a, **kw)

        with mock.patch.object(subprocess, 'run', spy):
            spec.main(['--project', str(self.parent), '--apply', '--local-only'])
        self.assertTrue(any('remove' in argv for argv in seen))
        for argv in seen:
            self.assertNotIn('--force', argv)
            if 'remove' in argv:
                self.assertNotIn('-f', argv[argv.index('remove'):])


def importlib_load():
    import importlib.util
    spec = importlib.util.spec_from_file_location('worktree_reap', SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


if __name__ == '__main__':
    unittest.main()
