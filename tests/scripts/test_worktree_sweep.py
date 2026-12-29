"""Tests for scripts/worktree-sweep.py: every case builds temporary git repos and runs the CLI (two cases patch the module in-process)."""
import atexit
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import shutil
import time
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts' / 'worktree-sweep.py'
GIT = ['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false']


_STUB_DIR = tempfile.mkdtemp(prefix='wt-sweep-stub-')
atexit.register(shutil.rmtree, _STUB_DIR, True)
STUB = os.path.join(_STUB_DIR, 'task-db.sh')
with open(STUB, 'w') as _f:
    _f.write('#!/bin/sh\nexit 0\n')
os.chmod(STUB, 0o755)
os.environ['WORKTREE_SWEEP_TASK_DB'] = STUB   # in-process tests too: no test reaches the real task-db.sh ledger


def sweep(*args, task_db=STUB, env=None, cwd=None):
    env = dict(env if env is not None else os.environ, WORKTREE_SWEEP_TASK_DB=task_db)
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env, cwd=cwd)


def git(cwd, *args):
    return subprocess.run(GIT + list(args), cwd=cwd, check=True, capture_output=True, text=True)


def load_module():
    spec = importlib.util.spec_from_file_location('worktree_sweep', SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@unittest.skipIf(os.name == 'nt', 'worktree-sweep is macOS/Linux only')
class WorktreeSweepTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='wt-sweep-')
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))

    def repo(self, branch='main'):
        repo = self.tmp / 'repo'
        repo.mkdir()
        git(repo, 'init', '-q', '-b', branch)
        (repo / 'README.md').write_text('hello\n')
        (repo / '.gitignore').write_text('.env\nnode_modules\n')
        git(repo, 'add', '-A')
        git(repo, 'commit', '-q', '-m', 'init')
        return repo

    def worktree(self, repo, name='wt1'):
        path = self.tmp / name
        git(repo, 'worktree', 'add', '-q', '-b', name, str(path))
        return path

    def listed(self, repo):
        return git(repo, 'worktree', 'list', '--porcelain').stdout

    def age(self, repo, name, days=3):
        """Backdate the metadata dir of a linked worktree so git counts the entry as idle for `days` days."""
        meta = repo / '.git' / 'worktrees' / name
        old = time.time() - days * 86400
        for path in [meta, *meta.iterdir()]:
            os.utime(path, (old, old))

    def test_merged_clean_worktree_removed(self):
        repo = self.repo()
        wt = self.worktree(repo)
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'PASS remove {wt}', out)
        self.assertFalse(wt.exists())
        self.assertNotIn(str(wt), self.listed(repo))
        self.assertIn('removed 1', out)

    def test_branch_reachable_removed(self):
        repo = self.repo()
        wt = self.worktree(repo)
        (wt / 'new.txt').write_text('x\n')
        git(wt, 'add', '-A')
        git(wt, 'commit', '-q', '-m', 'work')
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'PASS remove {wt}', out)
        self.assertFalse(wt.exists())
        self.assertIn('wt1', git(repo, 'branch', '--list', 'wt1').stdout)

    def test_untracked_differing_file_kept(self):
        repo = self.repo()
        wt = self.worktree(repo)
        (repo / 'notes.txt').write_text('main copy\n')
        (wt / 'notes.txt').write_text('worktree copy\n')
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'KEEP {wt}: dirty:notes.txt', out)
        self.assertTrue(wt.exists())

    def test_untracked_identical_file_removed(self):
        repo = self.repo()
        wt = self.worktree(repo)
        (repo / 'notes.txt').write_text('same\n')
        (wt / 'notes.txt').write_text('same\n')
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'PASS remove {wt}', out)
        self.assertFalse(wt.exists())

    def test_ignored_env_kept(self):
        repo = self.repo()
        wt = self.worktree(repo)
        (wt / '.env').write_text('SECRET=1\n')
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'KEEP {wt}: dirty:.env', out)
        self.assertTrue((wt / '.env').exists())

    def test_ignored_node_modules_removed(self):
        repo = self.repo()
        wt = self.worktree(repo)
        (wt / 'node_modules').mkdir()
        (wt / 'node_modules' / 'x').write_text('x\n')
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'PASS remove {wt}', out)
        self.assertFalse(wt.exists())

    def gitnexus_index(self, folder):
        """as `gitnexus analyze` leaves it: the index folder ignores itself"""
        folder.mkdir()
        (folder / '.gitignore').write_text('*\n')
        (folder / 'lbug').write_text('index\n')

    def test_gitnexus_index_removed(self):
        repo = self.repo()
        wt = self.worktree(repo)
        self.gitnexus_index(wt / '.gitnexus')
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'PASS remove {wt}', out)
        self.assertFalse(wt.exists())

    def test_gitnexus_wiki_is_kept(self):
        repo = self.repo()
        wt = self.worktree(repo)
        self.gitnexus_index(wt / '.gitnexus')
        (wt / '.gitnexus' / 'wiki').mkdir()
        (wt / '.gitnexus' / 'wiki' / 'overview.md').write_text('wiki\n')
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'KEEP {wt}: dirty:.gitnexus/wiki/overview.md', out)
        self.assertTrue((wt / '.gitnexus' / 'wiki' / 'overview.md').exists())

    def test_work_beside_a_gitnexus_index_is_kept(self):
        repo = self.repo()
        wt = self.worktree(repo)
        self.gitnexus_index(wt / '.gitnexus')
        (wt / 'notes.txt').write_text('work\n')
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'KEEP {wt}: dirty:notes.txt', out)
        self.assertTrue((wt / '.gitnexus' / 'lbug').exists())

    def test_linked_gitnexus_index_keeps_its_target(self):
        repo = self.repo()
        wt = self.worktree(repo)
        target = self.tmp / 'shared-index'
        self.gitnexus_index(target)
        (repo / '.git' / 'info' / 'exclude').write_text('.gitnexus\n')
        (wt / '.gitnexus').symlink_to(target)
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'PASS remove {wt}', out)
        self.assertFalse(wt.exists())
        self.assertEqual((target / 'lbug').read_text(), 'index\n')

    def test_empty_orphan_removed(self):
        orphans = self.tmp / 'orphans'
        child = orphans / 'old-task'
        child.mkdir(parents=True)
        marker = orphans / '.old-task.complete'
        marker.write_text('')
        out = sweep('--apply', '--orphans', str(orphans)).stdout
        self.assertIn(f'PASS remove {child}', out)
        self.assertFalse(child.exists())
        self.assertFalse(marker.exists())

    def test_nonempty_orphan_kept(self):
        orphans = self.tmp / 'orphans'
        child = orphans / 'old-task'
        child.mkdir(parents=True)
        (child / 'keep.txt').write_text('data\n')
        out = sweep('--apply', '--orphans', str(orphans)).stdout
        self.assertIn(f'KEEP {child}: not-a-worktree', out)
        self.assertTrue((child / 'keep.txt').exists())

    def test_dry_run_removes_nothing(self):
        repo = self.repo()
        wt = self.worktree(repo)
        orphans = self.tmp / 'orphans'
        (orphans / 'empty').mkdir(parents=True)
        out = sweep('--repo', str(repo), '--orphans', str(orphans)).stdout
        self.assertEqual(out.count('PASS remove'), 2)
        self.assertIn('removed 0', out)
        self.assertTrue(wt.exists())
        self.assertTrue((orphans / 'empty').exists())

    def test_process_cwd_inside_kept(self):
        repo = self.repo()
        wt = self.worktree(repo)
        proc = subprocess.Popen(['sleep', '30'], cwd=wt)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'KEEP {wt}: in-use:{proc.pid}', out)
        self.assertTrue(wt.exists())

    def test_second_run_idempotent(self):
        repo = self.repo()
        self.worktree(repo)
        sweep('--apply', '--repo', str(repo))
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertNotIn('PASS', out)
        self.assertIn('removed 0', out)

    def test_git_timeout_keeps(self):
        repo = self.repo()
        wt = self.worktree(repo)
        mod = load_module()
        real = subprocess.run

        def slow(cmd, *a, **kw):
            if 'cherry' in cmd:
                raise subprocess.TimeoutExpired(cmd, kw.get('timeout', 1))
            return real(cmd, *a, **kw)

        buf = io.StringIO()
        with mock.patch.object(mod, 'TIMEOUT', 1), mock.patch.object(mod.subprocess, 'run', side_effect=slow), contextlib.redirect_stdout(buf):
            mod.main(['--apply', '--repo', str(repo)])
        self.assertIn(f'KEEP {wt}: timeout:git cherry', buf.getvalue())
        self.assertTrue(wt.exists())

    def test_base_unknown_keeps(self):
        repo = self.repo(branch='trunk')
        wt = self.worktree(repo)
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'KEEP {wt}: base-unknown', out)
        self.assertTrue(wt.exists())

    def test_lsof_failure_keeps(self):
        repo = self.repo()
        wt = self.worktree(repo)
        mod = load_module()
        real_run = mod.run

        def failing_lsof(cmd, cwd=None):
            if cmd[0] == 'lsof':
                return subprocess.CompletedProcess(cmd, 1, '', 'lsof: blocked')
            return real_run(cmd, cwd)

        buf = io.StringIO()
        with mock.patch.object(mod, 'run', failing_lsof), contextlib.redirect_stdout(buf):
            mod.main(['--apply', '--repo', str(repo)])
        self.assertIn(f'KEEP {wt}: in-use-unknown:lsof exit 1', buf.getvalue())
        self.assertTrue(wt.exists())

    def test_refused_removal_restores_identical_untracked(self):
        repo = self.repo()
        locked = self.worktree(repo, 'locked')
        (repo / 'notes.md').write_text('same\n')
        (locked / 'notes.md').write_text('same\n')
        git(repo, 'worktree', 'lock', str(locked))
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'KEEP {locked}: refused:', out)
        self.assertEqual((locked / 'notes.md').read_text(), 'same\n')

    def test_orphans_lists_a_child_with_git(self):
        repo = self.repo()
        orphans = self.tmp / 'orphans'
        orphans.mkdir()
        wt = orphans / 'wt'
        git(repo, 'worktree', 'add', '-q', '-b', 'wt', str(wt))
        out = sweep('--apply', '--orphans', str(orphans)).stdout
        self.assertIn(f'KEEP 1 worktrees of {repo}: not judged, pass that repository as --repo', out)
        self.assertNotIn(f'KEEP {wt}:', out)
        self.assertIn('kept 1', out)
        self.assertTrue(wt.exists())

    def test_missing_repo_exits_2(self):
        p = sweep('--repo', str(self.tmp / 'nonexistent'))
        self.assertEqual(p.returncode, 2)
        self.assertIn('not a folder', p.stderr)
        self.assertNotIn('Traceback', p.stderr)

    def test_refused_removal_keeps_rest(self):
        repo = self.repo()
        locked = self.worktree(repo, 'locked')
        other = self.worktree(repo, 'other')
        git(repo, 'worktree', 'lock', str(locked))
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'KEEP {locked}: refused:', out)
        self.assertTrue(locked.exists())
        self.assertIn(f'PASS remove {other}', out)
        self.assertFalse(other.exists())

    def test_worktree_added_during_run(self):
        repo = self.repo()
        first = self.worktree(repo, 'first')
        mod = load_module()
        late = self.tmp / 'late'
        real_judge = mod.judge_worktree
        calls = []

        def judge_and_add(wt, main, identical):
            if not calls:
                calls.append(1)
                git(repo, 'worktree', 'add', '-q', '-b', 'late', str(late))
            return real_judge(wt, main, identical)

        buf = io.StringIO()
        with mock.patch.object(mod, 'judge_worktree', judge_and_add), contextlib.redirect_stdout(buf):
            mod.main(['--apply', '--repo', str(repo)])
        out = buf.getvalue()
        self.assertIn(f'PASS remove {first}', out)
        self.assertNotIn(str(late), out)   # discovered before it existed: skipped, never half-removed
        self.assertTrue((late / '.git').exists())
        self.assertIn(str(late), self.listed(repo))

    def detached(self, repo, name='det'):
        path = self.tmp / name
        git(repo, 'worktree', 'add', '-q', '--detach', str(path))
        (path / 'new.txt').write_text('x\n')
        git(path, 'add', '-A')
        git(path, 'commit', '-q', '-m', 'work')
        return path

    def test_detached_commit_pinned_then_removed(self):
        repo = self.repo()
        wt = self.detached(repo)
        sha = git(wt, 'rev-parse', 'HEAD').stdout.strip()
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'PIN {wt} -> refs/backup/wt/det', out)
        self.assertEqual(git(repo, 'rev-parse', 'refs/backup/wt/det').stdout.strip(), sha)
        self.assertFalse(wt.exists())

    def test_detached_commit_dry_run_predicts_removal(self):
        repo = self.repo()
        wt = self.detached(repo)
        out = sweep('--repo', str(repo)).stdout
        self.assertIn(f'PIN would {wt} -> refs/backup/wt/det', out)
        self.assertIn(f'PASS remove {wt}', out)
        self.assertNotIn(f'KEEP {wt}', out)
        self.assertEqual(git(repo, 'for-each-ref', 'refs/backup/wt').stdout.strip(), '')
        self.assertTrue(wt.exists())
        self.assertIn('removed 0', out)

    def test_detached_dry_run_matches_apply(self):
        repo = self.repo()
        wt = self.detached(repo)
        sha = git(wt, 'rev-parse', 'HEAD').stdout.strip()
        dry = sweep('--repo', str(repo)).stdout
        app = sweep('--apply', '--repo', str(repo)).stdout
        passed = lambda t: {l.split()[2] for l in t.splitlines() if l.startswith('PASS remove ')}
        self.assertEqual(passed(dry), passed(app))
        self.assertEqual(passed(dry), {str(wt)})
        self.assertIn(f'PIN {wt} -> refs/backup/wt/det', app)
        self.assertEqual(git(repo, 'rev-parse', 'refs/backup/wt/det').stdout.strip(), sha)
        self.assertFalse(wt.exists())

    def test_detached_dry_run_judges_dirty(self):
        repo = self.repo()
        wt = self.detached(repo)
        (repo / 'notes.txt').write_text('main copy\n')
        (wt / 'notes.txt').write_text('worktree copy\n')
        out = sweep('--repo', str(repo)).stdout
        self.assertIn(f'PIN would {wt} -> refs/backup/wt/det', out)
        self.assertIn(f'KEEP {wt}: dirty:notes.txt', out)
        self.assertEqual(git(repo, 'for-each-ref', 'refs/backup/wt').stdout.strip(), '')
        self.assertTrue((wt / 'notes.txt').exists())

    def test_uncommitted_counted(self):
        repo = self.repo()
        wt = self.worktree(repo)
        (repo / 'notes.txt').write_text('main copy\n')
        (wt / 'notes.txt').write_text('worktree copy\n')
        out = sweep('--apply', '--repo', str(repo)).stdout
        self.assertIn(f'KEEP {wt}: dirty:notes.txt', out)
        self.assertIn('kept-uncommitted 1', out)

    def test_orphan_marker_deleted(self):
        folder = self.tmp / 'orph'
        (folder / 'live').mkdir(parents=True)
        (folder / 'live' / 'f.txt').write_text('x\n')
        (folder / '.gone.complete').write_text('')
        (folder / '.live.complete').write_text('')
        sweep('--apply', '--orphans', str(folder))
        self.assertFalse((folder / '.gone.complete').exists())
        self.assertTrue((folder / '.live.complete').exists())

    def counting_stub(self, code=0):
        counter = self.tmp / 'calls.txt'
        stub = self.tmp / 'stub-task-db.sh'
        stub.write_text(f'#!/bin/sh\necho call >> {counter}\nexit {code}\n')
        stub.chmod(0o755)
        return stub, counter

    def test_task_db_sweep_runs_once(self):
        repo = self.repo()
        a, b = self.worktree(repo, 'a'), self.worktree(repo, 'b')
        stub, counter = self.counting_stub()
        sweep('--repo', str(repo), task_db=str(stub))
        self.assertFalse(counter.exists())
        sweep('--apply', '--repo', str(repo), task_db=str(stub))
        self.assertEqual(len(counter.read_text().splitlines()), 1)
        self.assertFalse(a.exists() or b.exists())

    def test_task_db_failure_only_warns(self):
        repo = self.repo()
        wt = self.worktree(repo)
        stub, _ = self.counting_stub(code=1)
        res = sweep('--apply', '--repo', str(repo), task_db=str(stub))
        self.assertIn('KEEP task-db.sh sweep:', res.stdout)
        self.assertEqual(res.returncode, 0)
        self.assertFalse(wt.exists())
        wt2 = self.worktree(repo, 'wt2')
        res = sweep('--apply', '--repo', str(repo), task_db=str(self.tmp / 'missing.sh'))
        self.assertIn('KEEP task-db.sh sweep:', res.stdout)
        self.assertEqual(res.returncode, 0)
        self.assertFalse(wt2.exists())

    def test_missing_directory_dry_run_reports_prune_and_keeps_metadata(self):
        repo = self.repo()
        wt = self.worktree(repo)
        shutil.rmtree(wt)
        self.age(repo, 'wt1')
        res = sweep('--repo', str(repo))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(f'PRUNE {wt}', res.stdout)
        self.assertNotIn('FileNotFoundError', res.stdout)
        self.assertIn('would prune 1', res.stdout)
        self.assertIn(str(wt), self.listed(repo))

    def test_missing_directory_apply_prunes_metadata_only(self):
        repo = self.repo()
        gone = self.worktree(repo, 'gone')
        live = self.worktree(repo, 'live')
        shutil.rmtree(gone)
        self.age(repo, 'gone')
        res = sweep('--apply', '--repo', str(repo))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(f'PRUNE {gone}', res.stdout)
        self.assertIn('pruned 1', res.stdout)
        listed = self.listed(repo)
        self.assertNotIn(str(gone), listed)
        self.assertNotIn('prunable', listed)
        self.assertIn('gone', git(repo, 'branch', '--list', 'gone').stdout)   # metadata only: the branch stays
        self.assertIn(f'PASS remove {live}', res.stdout)   # the live one still goes through its own conditions

    def test_missing_directory_json_verdict_is_prune(self):
        repo = self.repo()
        wt = self.worktree(repo)
        shutil.rmtree(wt)
        self.age(repo, 'wt1')
        res = sweep('--json', '--repo', str(repo))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual([(r['path'], r['verdict']) for r in json.loads(res.stdout)], [(str(wt), 'PRUNE')])

    def test_recently_moved_worktree_is_kept_and_stays_linked(self):
        repo = self.repo()
        wt = self.worktree(repo)
        (wt / 'work.txt').write_text('uncommitted\n')
        moved = self.tmp / 'moved'
        wt.rename(moved)
        for flags in ((), ('--apply',)):
            res = sweep(*flags, '--repo', str(repo))
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn(f'KEEP {wt}: directory gone, younger than 1 day', res.stdout)
            self.assertNotIn('PRUNE', res.stdout)
            self.assertNotIn('prune', res.stdout.splitlines()[-1])
            self.assertIn(str(wt), self.listed(repo))
        self.assertEqual((moved / 'work.txt').read_text(), 'uncommitted\n')
        self.assertEqual(git(repo, 'worktree', 'repair', str(moved)).returncode, 0)

    def test_old_missing_directory_is_pruned(self):
        repo = self.repo()
        wt = self.worktree(repo)
        shutil.rmtree(wt)
        self.age(repo, 'wt1', days=3)
        res = sweep('--apply', '--repo', str(repo))
        self.assertIn(f'PRUNE {wt}', res.stdout)
        self.assertIn('pruned 1', res.stdout)
        self.assertNotIn(str(wt), self.listed(repo))

    def test_prunable_empty_directory_blocks_the_prune(self):
        repo = self.repo()
        gone = self.worktree(repo, 'gone')
        empty = self.worktree(repo, 'empty')
        shutil.rmtree(gone)
        (empty / '.git').unlink()
        for name in ('gone', 'empty'):
            self.age(repo, name)
        for flags in ((), ('--apply',)):
            res = sweep(*flags, '--repo', str(repo))
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn(f'KEEP {gone}: prune-skipped:{empty} also prunable', res.stdout)
            self.assertIn(f'KEEP {empty}: base-unknown', res.stdout)
            self.assertNotIn('PRUNE', res.stdout)
            self.assertNotIn('prune', res.stdout.splitlines()[-1])
            listed = self.listed(repo)
            self.assertIn(str(gone), listed)
            self.assertIn(str(empty), listed)

    def test_locked_entry_stays_when_git_would_not_prune_it(self):
        repo = self.repo()
        wt = self.worktree(repo)
        git(repo, 'worktree', 'lock', str(wt))
        shutil.rmtree(wt)
        self.age(repo, 'wt1')
        res = sweep('--apply', '--repo', str(repo))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(f'KEEP {wt}: directory gone, younger than 1 day or locked', res.stdout)   # git's own dry run leaves a locked entry out
        self.assertIn('kept 1', res.stdout)
        self.assertNotIn('pruned', res.stdout.splitlines()[-1])
        self.assertIn(str(wt), self.listed(repo))


    def test_unreadable_gitdir_file_blocks_the_prune(self):
        repo = self.repo()
        live = self.worktree(repo, 'live')
        gone = self.worktree(repo, 'g')
        shutil.rmtree(gone)
        (repo / '.git' / 'worktrees' / 'live' / 'gitdir').unlink()
        for name in ('live', 'g'):
            self.age(repo, name)
        for flags in ((), ('--apply',)):
            res = sweep(*flags, '--repo', str(repo))
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn(f'KEEP {gone}: prune-skipped:<unmapped:live> also prunable', res.stdout)
            self.assertNotIn('PRUNE', res.stdout)
            self.assertNotIn('prune', res.stdout.splitlines()[-1])
            self.assertTrue((repo / '.git' / 'worktrees' / 'live').is_dir())
            self.assertTrue((repo / '.git' / 'worktrees' / 'g').is_dir())
            self.assertTrue(live.is_dir())

    def localized_git_env(self):
        """An environment whose first PATH entry is a git wrapper that prints git's `Removing worktrees/` line in German unless LC_ALL=C."""
        real = shutil.which('git')
        bin_dir = self.tmp / 'fakebin'
        bin_dir.mkdir()
        wrapper = bin_dir / 'git'
        wrapper.write_text(f"""#!{sys.executable}
import os, subprocess, sys
res = subprocess.run([{real!r}] + sys.argv[1:], capture_output=True, text=True)
loc = os.environ.get('LC_ALL') != 'C'
for stream, text in ((sys.stdout, res.stdout), (sys.stderr, res.stderr)):
    stream.write(text.replace('Removing worktrees/', 'Entferne worktrees/') if loc else text)
sys.exit(res.returncode)
""")
        wrapper.chmod(0o755)
        return dict(os.environ, PATH=f'{bin_dir}{os.pathsep}{os.environ["PATH"]}', LC_ALL='de_DE.UTF-8', LANG='de_DE.UTF-8')

    def test_localized_git_output_still_prunes(self):
        repo = self.repo()
        wt = self.worktree(repo)
        shutil.rmtree(wt)
        self.age(repo, 'wt1', days=3)
        res = sweep('--apply', '--repo', str(repo), env=self.localized_git_env())
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(f'PRUNE {wt}', res.stdout)
        self.assertIn('pruned 1', res.stdout)
        self.assertNotIn(str(wt), self.listed(repo))

    def test_relative_gitdir_resolves_against_the_worktree_metadata_dir(self):
        repo = self.repo()
        path = self.tmp / 'rel'
        git(repo, 'worktree', 'add', '--relative-paths', '-q', '-b', 'rel', str(path))
        self.assertFalse(os.path.isabs((repo / '.git' / 'worktrees' / 'rel' / 'gitdir').read_text().strip()))
        shutil.rmtree(path)
        self.age(repo, 'rel', days=3)
        elsewhere = self.tmp / 'elsewhere'
        elsewhere.mkdir()
        res = sweep('--apply', '--repo', str(repo), cwd=str(elsewhere))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(f'PRUNE {path}', res.stdout)
        self.assertIn('pruned 1', res.stdout)

    def test_prune_cutoff_is_one_absolute_value_for_both_calls(self):
        repo = self.repo()
        wt = self.worktree(repo)
        shutil.rmtree(wt)
        self.age(repo, 'wt1', days=3)
        log = self.tmp / 'git.log'
        bin_dir = self.tmp / 'logbin'
        bin_dir.mkdir()
        wrapper = bin_dir / 'git'
        wrapper.write_text(f"#!/bin/sh\ncase \"$*\" in *'worktree prune'*) echo \"$*\" >> {log};; esac\nexec {shutil.which('git')} \"$@\"\n")
        wrapper.chmod(0o755)
        res = sweep('--apply', '--repo', str(repo), env=dict(os.environ, PATH=f'{bin_dir}{os.pathsep}{os.environ["PATH"]}'))
        self.assertIn('pruned 1', res.stdout, res.stderr)
        flags = [part for line in log.read_text().splitlines() for part in line.split() if part.startswith('--expire=')]
        self.assertEqual(len(flags), 2)
        self.assertEqual(flags[0], flags[1])
        self.assertRegex(flags[0], r'^--expire=@\d+$')


@unittest.skipUnless(os.name == 'nt', 'Windows-only: worktree-sweep refusal')
class WindowsRefusalTest(unittest.TestCase):
    def test_windows_prints_not_supported_and_removes_nothing(self):
        """TC-W-1: --apply --orphans on Windows exits 0, prints exactly the not-supported line and nothing on stderr, and leaves every path under the temp folder as it was; the task-db path does not exist, so a run reaching the task-db sweep would print a KEEP line (see test_task_db_failure_only_warns)"""
        tmp = tempfile.TemporaryDirectory(prefix='wt-sweep-win-')
        self.addCleanup(tmp.cleanup)
        base = Path(os.path.realpath(tmp.name))
        orphans = base / 'orphans'
        (orphans / 'stale').mkdir(parents=True)
        (orphans / 'stale' / 'note.txt').write_text('keep\n')
        tree = lambda: sorted(str(Path(dp, n).relative_to(base)) for dp, ds, fs in os.walk(base) for n in ds + fs)
        before = tree()
        res = sweep('--apply', '--orphans', str(orphans), task_db=str(base / 'missing-task-db.sh'))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, 'worktree-sweep: not supported on Windows\n')
        self.assertEqual(res.stderr, '')
        self.assertEqual(tree(), before)
        self.assertEqual((orphans / 'stale' / 'note.txt').read_text(), 'keep\n')


if __name__ == '__main__':
    unittest.main()
