"""Tests for plugins/agent-hub/scripts/worktree_slots.py (unittest and pytest). Temp repos, an isolated HOME and config dir, stub tools."""
import fcntl
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub'
AGENT_HUB = PLUGIN / 'bin' / 'agent-hub'
SCRIPT = PLUGIN / 'scripts' / 'worktree_slots.py'
SWEEP = PLUGIN / 'scripts' / 'worktree-sweep.py'
GIT = ['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false']
STUB = '#!/bin/sh\necho "$(basename "$0") $*" >> "$STUB_LOG"\n'


def git(cwd, *args):
    return subprocess.run(GIT + list(args), cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class SlotTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='wt-slots-')
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.cfg = self.tmp / 'cfg'
        self.log = self.tmp / 'stub.log'
        stubs = self.tmp / 'stubs'
        for name, extra in (('npm', 'mkdir -p node_modules\n'), ('bun', 'mkdir -p node_modules\n'), ('task-db.sh', 'exit "${STUB_DB_EXIT:-0}"\n'), ('gh', 'exit 1\n')):
            put(stubs / name, STUB + extra)
            (stubs / name).chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.tmp), CLAUDE_CONFIG_DIR=str(self.cfg), STUB_LOG=str(self.log),
                        PATH=str(stubs) + os.pathsep + os.environ['PATH'], GIT_CONFIG_GLOBAL=os.devnull)
        self.env.pop('WORKTREE_SWEEP_TASK_DB', None)
        self.repo = self.make_repo(self.tmp / 'app')

    def make_repo(self, path):
        path.mkdir(parents=True)
        git(path, 'init', '-q', '-b', 'main')
        put(path / '.gitignore', '.env\nnode_modules/\nlocal.log\n')
        put(path / 'package-lock.json', '{"v": 1}\n')
        put(path / 'a.txt', 'one\n')
        git(path, 'add', '-A')
        git(path, 'commit', '-qm', 'init')
        return path

    def run_cli(self, *args, cwd=None, code=0, **env):
        done = subprocess.run([sys.executable, str(AGENT_HUB), 'worktree', *args], cwd=cwd or self.repo,
                              env=dict(self.env, **env), capture_output=True, text=True)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done

    def new(self, branch, **kw):
        return Path(self.run_cli('new', branch, **kw).stdout.strip())

    def calls(self, tool):
        lines = self.log.read_text().splitlines() if self.log.exists() else []
        return [ln for ln in lines if ln.startswith(tool + ' ')]

    def commit_in(self, slot, name='b.txt'):
        put(slot / name, 'two\n')
        git(slot, 'add', '-A')
        git(slot, 'commit', '-qm', 'work')

    def records(self):
        return sorted(self.tmp.rglob('*.slot.json'))

    def backdate(self, *slots):
        """as if taken two days ago, so an unasked release does not keep the slot as fresh"""
        for slot in slots:
            record = next(r for r in self.records() if r.name == slot.name + '.slot.json')
            record.write_text(json.dumps(dict(json.loads(record.read_text()), taken=int(time.time()) - 2 * 86400)))

    def register_hub(self):
        hub = self.tmp / 'hub'
        put(hub / '.agent-hub' / 'project.json', json.dumps({'repos': {'api': {'path': str(self.repo), 'base_branch': 'main'}}}))
        put(self.cfg / 'agent-hub' / 'projects.json', json.dumps({'parents': [str(hub)]}))
        return hub

    def test_new_takes_a_slot_under_the_worktree_root_on_the_branch(self):
        slot = self.new('feature/x')
        self.assertEqual(slot.parent, self.cfg / 'worktrees')
        self.assertRegex(slot.name, r'^app-[0-9a-f]{8}--1$')
        self.assertEqual(git(slot, 'branch', '--show-current'), 'feature/x')

    def test_hub_repo_gets_its_slot_in_the_hub(self):
        hub = self.register_hub()
        slot = self.new('feature/x')
        self.assertEqual(slot, hub / '.worktrees' / 'api--1')
        self.assertTrue((hub / '.agent-hub' / 'slots' / 'api--1.slot.json').is_file())
        self.assertEqual(self.new('feature/y', cwd=slot), hub / '.worktrees' / 'api--2')
        self.assertFalse((hub / '.agent-hub' / 'worktrees').exists())

    def test_fourth_slot_refused(self):
        slots = [self.new(b) for b in ('one', 'two', 'three')]
        done = self.run_cli('new', 'four', code=1)
        for slot in slots:
            self.assertIn(str(slot), done.stderr)
        self.assertEqual(len(git(self.repo, 'worktree', 'list').splitlines()), 4)
        self.assertEqual(git(self.repo, 'branch', '--list', 'four'), '')

    def test_dirty_slot_kept(self):
        for how in ('tracked', 'untracked', 'ignored'):
            with self.subTest(how):
                slot = self.new('b-' + how)
                name = {'tracked': 'a.txt', 'untracked': 'new.txt', 'ignored': 'local.log'}[how]
                put(slot / name, 'keep me\n')
                done = self.run_cli('release', slot.name, code=1)
                self.assertIn('dirty:' + name, done.stderr)
                self.assertEqual((slot / name).read_text(), 'keep me\n')
                self.assertEqual(git(slot, 'branch', '--show-current'), 'b-' + how)
        done = self.run_cli('new', 'next', code=1)
        self.assertIn('dirty:a.txt', done.stderr)

    def test_released_slot_that_got_dirty_is_not_reused(self):
        slot = self.new('one')
        self.run_cli('release', slot.name)
        put(slot / 'new.txt', 'keep me\n')
        self.assertNotEqual(self.new('two'), slot)
        self.assertEqual((slot / 'new.txt').read_text(), 'keep me\n')

    def test_released_slot_with_an_unreferenced_commit_is_not_reused(self):
        slot = self.new('one')
        self.run_cli('release', slot.name)
        self.commit_in(slot)
        head = git(slot, 'rev-parse', 'HEAD')
        self.assertNotEqual(self.new('two'), slot)
        self.assertEqual(git(slot, 'rev-parse', 'HEAD'), head)

    def test_unmerged_slot_is_not_released(self):
        slot = self.new('one')
        self.commit_in(slot)
        done = self.run_cli('release', slot.name, code=1)
        self.assertIn('merged', done.stderr)
        self.assertEqual(git(slot, 'branch', '--show-current'), 'one')

    def test_release_of_a_merged_slot_frees_it_and_keeps_the_branch(self):
        slot = self.new('one')
        self.commit_in(slot)
        git(self.repo, 'merge', '-q', '--ff-only', 'one')
        self.run_cli('release', cwd=slot)
        self.assertEqual(git(slot, 'branch', '--show-current'), '')
        self.assertIn('one', git(self.repo, 'branch', '--list', 'one'))
        self.assertEqual(self.new('two'), slot)
        self.assertEqual(git(slot, 'branch', '--show-current'), 'two')

    def test_release_merged_frees_only_merged_slots_within_the_budget(self):
        done_slot, open_slot, fresh = self.new('done'), self.new('open'), self.new('fresh')
        self.commit_in(done_slot)
        git(self.repo, 'merge', '-q', '--ff-only', 'done')
        self.commit_in(open_slot, 'c.txt')
        self.backdate(done_slot, open_slot)
        self.assertEqual(self.run_cli('release', '--merged', '--budget', '0').stdout, '')
        self.assertEqual(git(done_slot, 'branch', '--show-current'), 'done')
        out = self.run_cli('release', '--merged').stdout
        self.assertEqual(out, 'released %s\n' % done_slot.name)
        self.assertEqual(git(open_slot, 'branch', '--show-current'), 'open')
        self.assertEqual(git(fresh, 'branch', '--show-current'), 'fresh')
        self.run_cli('release', done_slot.name, '--merged', code=2)

    def test_release_merged_keeps_a_slot_just_taken_whose_head_has_moved(self):
        git(self.repo, 'branch', 'older')
        self.commit_in(self.repo)
        slot = self.new('older')
        git(slot, 'merge', '-q', '--ff-only', 'main')
        done = self.run_cli('release', '--merged')
        self.assertEqual(done.stdout, '')
        self.assertIn('fresh', done.stderr)
        self.assertEqual(git(slot, 'branch', '--show-current'), 'older')
        self.run_cli('release', slot.name)

    def test_release_merged_does_not_wait_for_a_held_repo(self):
        slot = self.new('one')
        self.backdate(slot)
        lock_path = self.cfg / 'worktrees' / ('.%s.lock' % slot.name.rsplit('--', 1)[0])
        with open(lock_path, 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            done = subprocess.run([sys.executable, str(AGENT_HUB), 'worktree', 'release', '--merged'], cwd=self.repo,
                                  env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('KEEP %s: ' % slot.name, done.stderr)
        self.assertIn('holds this repo', done.stderr)
        self.assertEqual(git(slot, 'branch', '--show-current'), 'one')

    def test_untracked_work_in_a_folder_named_like_build_output_is_kept(self):
        slot = self.new('one')
        put(slot / 'src' / 'build' / 'work.ts', 'keep me\n')
        done = self.run_cli('release', slot.name, code=1)
        self.assertIn('dirty:src/build/work.ts', done.stderr)

    def test_gitnexus_index_does_not_hold_a_slot_but_work_beside_it_does(self):
        slot = self.new('one')
        put(slot / '.gitnexus' / '.gitignore', '*\n')   # as `gitnexus analyze` leaves it
        put(slot / '.gitnexus' / 'lbug', 'index\n')
        put(slot / 'notes.txt', 'work\n')
        self.assertIn('dirty:notes.txt', self.run_cli('release', slot.name, code=1).stderr)
        (slot / 'notes.txt').unlink()
        self.run_cli('release', slot.name)
        self.assertEqual(self.new('two'), slot)

    def test_gitnexus_wiki_holds_a_slot(self):
        slot = self.new('one')
        put(slot / '.gitnexus' / '.gitignore', '*\n')
        put(slot / '.gitnexus' / 'wiki' / 'overview.md', 'wiki\n')
        self.assertIn('dirty:.gitnexus/wiki/overview.md', self.run_cli('release', slot.name, code=1).stderr)

    def test_release_of_a_linked_gitnexus_index_keeps_its_target(self):
        slot = self.new('one')
        target = self.tmp / 'shared-index'
        put(target / 'lbug', 'index\n')
        put(self.repo / '.git' / 'info' / 'exclude', '.gitnexus\n')
        (slot / '.gitnexus').symlink_to(target)
        self.run_cli('release', slot.name)
        self.assertEqual((target / 'lbug').read_text(), 'index\n')

    def test_sweep_apply_keeps_a_slot(self):
        for how in ('unregistered', 'hub'):
            with self.subTest(how):
                if how == 'hub':
                    self.register_hub()
                slot = self.new('s-' + how)
                done = subprocess.run([sys.executable, str(SWEEP), '--apply', '--repo', str(self.repo)], env=self.env,
                                      capture_output=True, text=True)
                self.assertIn('KEEP %s: slot:released with agent-hub worktree release' % slot, done.stdout, done.stderr)
                self.assertTrue(slot.is_dir())

    def test_bun_lock_that_differs_from_main_is_installed_not_cloned(self):
        git(self.repo, 'rm', '-q', 'package-lock.json')
        put(self.repo / 'bun.lock', 'v1\n')
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-qm', 'bun')
        git(self.repo, 'switch', '-q', '-c', 'v2')
        put(self.repo / 'bun.lock', 'v2\n')
        git(self.repo, 'commit', '-qam', 'v2')
        git(self.repo, 'switch', '-q', 'main')
        put(self.repo / 'node_modules' / 'pkg' / 'index.js', 'x\n')
        slot = self.new('v2')
        self.assertFalse((slot / 'node_modules' / 'pkg').exists())
        self.assertEqual(len(self.calls('bun')), 1)

    def test_task_db_is_found_in_the_infra_folder_of_the_local_services_plugin(self):
        (self.tmp / 'stubs' / 'task-db.sh').unlink()
        infra = self.tmp / 'infra'
        script = infra / 'postgres' / 'bin' / 'task-db.sh'
        put(script, STUB)
        script.chmod(0o755)
        put(self.cfg / 'settings.json', json.dumps(
            {'pluginConfigs': {'agent-hub-local-services@market': {'options': {'infra_dir': str(infra)}}}}))
        self.env.pop('CLAUDE_PLUGIN_OPTION_INFRA_DIR', None)
        slot = self.new('one')
        self.run_cli('database', 'proj', cwd=slot)
        self.assertEqual(self.calls('task-db.sh'), ['task-db.sh create proj %s --worktree %s' % (slot.name, slot)])

    def test_test_logs_do_not_hold_a_slot_but_other_scratch_files_do(self):
        slot = self.new('one')
        put(slot / '.cm-tmp' / 'test-x.log', 'log\n')
        self.run_cli('release', slot.name)
        put(self.repo / '.git' / 'info' / 'exclude', '.cm-tmp/\n')
        self.assertEqual(self.new('two'), slot)
        put(slot / '.cm-tmp' / 'notes.txt', 'keep me\n')
        self.assertIn('dirty:.cm-tmp/notes.txt', self.run_cli('release', slot.name, code=1).stderr)
        (slot / '.cm-tmp' / 'notes.txt').unlink()
        self.run_cli('release', slot.name)

    def test_release_naming_a_clean_unmerged_spike_frees_it_and_keeps_its_commits(self):
        slot = self.new('spike/try')
        self.commit_in(slot)
        head = git(slot, 'rev-parse', 'HEAD')
        self.run_cli('release', slot.name)
        self.assertEqual(git(self.repo, 'rev-parse', 'spike/try'), head)
        self.assertEqual(self.new('two'), slot)

    def test_unnamed_or_automatic_release_keeps_an_unmerged_spike(self):
        slot = self.new('spike/try')
        self.commit_in(slot)
        self.assertIn('merged', self.run_cli('release', cwd=slot, code=1).stderr)
        self.backdate(slot)
        self.assertEqual(self.run_cli('release', '--merged').stdout, '')
        self.assertEqual(git(slot, 'branch', '--show-current'), 'spike/try')

    def test_dirty_spike_and_unreferenced_detached_commit_are_kept(self):
        slot = self.new('spike/try')
        put(slot / 'new.txt', 'keep me\n')
        self.assertIn('dirty:new.txt', self.run_cli('release', slot.name, code=1).stderr)
        git(slot, 'switch', '-q', '--detach')
        (slot / 'new.txt').unlink()
        self.commit_in(slot)
        head = git(slot, 'rev-parse', 'HEAD')
        self.assertIn('merged', self.run_cli('release', slot.name, code=1).stderr)
        self.assertEqual(git(slot, 'rev-parse', 'HEAD'), head)

    def test_release_with_no_base_branch_keeps_the_slot_and_says_why(self):
        slot = self.new('one')
        git(self.repo, 'branch', '-m', 'main', 'elsewhere')
        done = self.run_cli('release', slot.name, code=1)
        self.assertIn('no base branch', done.stderr)
        self.assertNotIn('Traceback', done.stderr)
        self.assertEqual(git(slot, 'branch', '--show-current'), 'one')

    def record_of(self, slot):
        return json.loads(next(r for r in self.records() if r.name == slot.name + '.slot.json').read_text())

    def test_database_is_created_from_inside_the_slot_and_recorded(self):
        slot = self.new('one')
        self.run_cli('database', 'proj', cwd=slot)
        self.assertEqual(self.calls('task-db.sh'), ['task-db.sh create proj %s --worktree %s' % (slot.name, slot)])
        self.assertEqual(self.record_of(slot)['database'], {'project': 'proj', 'task': slot.name})
        self.run_cli('release', slot.name)
        self.assertEqual(self.calls('task-db.sh')[-1], 'task-db.sh drop proj ' + slot.name)

    def test_database_is_not_recorded_when_refused_or_failed(self):
        slot = self.new('one')
        self.assertIn('no slot here', self.run_cli('database', 'proj', code=1).stderr)
        self.assertEqual(self.calls('task-db.sh'), [])
        self.run_cli('database', 'proj', cwd=slot, code=1, STUB_DB_EXIT='2')
        self.assertNotIn('database', self.record_of(slot))
        self.run_cli('database', 'proj', cwd=slot)
        done = self.run_cli('database', 'other', cwd=slot, code=1)
        self.assertIn('proj', done.stderr)
        self.assertEqual(self.record_of(slot)['database']['project'], 'proj')
        self.run_cli('release', slot.name)
        self.assertIn('is not taken', self.run_cli('database', 'proj', cwd=slot, code=1).stderr)

    def test_release_of_an_unknown_slot_fails(self):
        self.assertIn('no slot', self.run_cli('release', 'nothing', code=1).stderr)

    def test_slot_reuses_dependencies(self):
        put(self.repo / '.env', 'FAKE=1\n')
        (self.repo / '.env').chmod(0)   # unreadable: a link is the only thing that can succeed
        slot = self.new('one')
        self.assertEqual(len(self.calls('npm')), 1)
        self.assertIn('--prefer-offline', self.calls('npm')[0])
        self.run_cli('release', slot.name)
        self.assertEqual(self.new('two'), slot)
        self.assertEqual(len(self.calls('npm')), 1)
        self.assertTrue((slot / '.env').is_symlink())
        self.assertEqual(os.readlink(slot / '.env'), str(self.repo / '.env'))

    def test_changed_lockfile_installs_again(self):
        slot = self.new('one')
        self.run_cli('release', slot.name)
        put(self.repo / 'package-lock.json', '{"v": 2}\n')
        git(self.repo, 'commit', '-qam', 'deps')
        self.assertEqual(self.new('two'), slot)
        self.assertEqual(len(self.calls('npm')), 2)

    def test_dependencies_of_the_main_checkout_are_cloned_without_an_install(self):
        put(self.repo / 'node_modules' / 'pkg' / 'index.js', 'x\n')
        slot = self.new('one')
        self.assertTrue((slot / 'node_modules' / 'pkg' / 'index.js').is_file())
        self.assertEqual(self.calls('npm'), [])

    def test_failed_install_is_reported_and_tried_again(self):
        put(self.tmp / 'stubs' / 'npm', STUB + 'exit 7\n')
        done = self.run_cli('new', 'one', code=1)
        self.assertIn('install failed', done.stderr)
        slot = Path(done.stdout.strip())
        put(self.tmp / 'stubs' / 'npm', STUB + 'mkdir -p node_modules\n')
        self.run_cli('release', slot.name)
        self.assertEqual(self.new('two'), slot)
        self.assertEqual(len(self.calls('npm')), 2)

    def test_release_drops_only_the_database_the_slot_recorded(self):
        slot = self.new('one')
        self.new('two')
        record = next(r for r in self.records() if r.name.endswith('--1.slot.json'))
        data = json.loads(record.read_text())
        record.write_text(json.dumps(dict(data, database={'project': 'proj', 'task': 'mine'})))
        done = self.run_cli('release', slot.name, code=1, STUB_DB_EXIT='2')
        self.assertIn('database', done.stderr)
        self.assertEqual(git(slot, 'branch', '--show-current'), 'one')
        self.run_cli('release', slot.name)
        self.assertEqual(self.calls('task-db.sh'), ['task-db.sh drop proj mine'] * 2)
        self.assertNotIn('database', json.loads(record.read_text()))

    def test_release_without_a_database_drops_nothing(self):
        self.run_cli('release', self.new('one').name)
        self.assertEqual(self.calls('task-db.sh'), [])

    def test_list_shows_state_and_the_age_of_a_spike(self):
        spike = self.new('spike/try')
        other = self.new('one')
        put(other / 'new.txt', 'x\n')
        lines = self.run_cli('list').stdout.splitlines()
        self.assertRegex(next(ln for ln in lines if str(spike) in ln), r'spike/try.*taken.*clean.*age \d+m')
        dirty = next(ln for ln in lines if str(other) in ln)
        self.assertIn('dirty:new.txt', dirty)
        self.assertNotIn('age', dirty)

    def test_list_reports_links_that_are_broken_or_lead_into_another_worktree_and_keeps_them(self):
        one, two = self.new('one'), self.new('two')
        put(self.repo / 'shared' / 'x', 'x\n')
        (two / 'node_modules').rmdir()
        links = {'into-slot': one / 'node_modules', 'gone': self.tmp / 'removed' / 'node_modules', 'to-main': self.repo / 'shared', 'own': two / 'a.txt'}
        for name, target in links.items():
            (two / name).symlink_to(target)
        (self.repo / 'node_modules').symlink_to(self.tmp / 'removed' / 'node_modules')
        done = self.run_cli('list')
        self.assertEqual(len(done.stdout.splitlines()), 2)
        reported = done.stderr.splitlines()
        self.assertEqual(len(reported), 3, done.stderr)
        for link, state in ((two / 'into-slot', 'leads into the worktree %s' % one), (two / 'gone', 'is broken'), (self.repo / 'node_modules', 'is broken')):
            self.assertEqual(len([ln for ln in reported if '%s -> ' % link in ln and state in ln]), 1, done.stderr)
        self.assertTrue(all((two / name).is_symlink() for name in links))

    def test_a_tracked_broken_link_is_not_reported(self):
        (self.repo / 'fixture').symlink_to('nowhere')
        git(self.repo, 'add', '-A')
        git(self.repo, 'commit', '-qm', 'fixture')
        self.new('one')
        self.assertEqual(self.run_cli('list').stderr, '')

    def test_release_reports_the_links_into_the_released_slot_and_keeps_them(self):
        one, two, three = self.new('one'), self.new('two'), self.new('three')
        (three / 'into-one').symlink_to(one / 'node_modules')
        (three / 'into-two').symlink_to(two / 'node_modules')
        done = self.run_cli('release', one.name)
        self.assertIn('released', done.stdout)
        self.assertIn('%s -> ' % (three / 'into-one'), done.stderr)
        self.assertNotIn('into-two', done.stderr)
        self.assertTrue((three / 'into-one').is_symlink())

    def test_node_modules_that_is_a_link_is_installed_not_copied_as_a_link(self):
        put(self.tmp / 'elsewhere' / 'pkg' / 'index.js', 'x\n')
        (self.repo / 'node_modules').symlink_to(self.tmp / 'elsewhere')
        slot = self.new('one')
        self.assertFalse((slot / 'node_modules').is_symlink())
        self.assertEqual(len(self.calls('npm')), 1)

    def test_a_folder_that_is_not_a_slot_is_left_alone(self):
        first = self.new('one')
        foreign = first.with_name(first.name[:-1] + '2')
        put(foreign / 'mine.txt', 'x\n')
        self.assertTrue(self.new('two').name.endswith('--3'))
        self.assertEqual(sorted(p.name for p in foreign.iterdir()), ['mine.txt'])

    def test_branch_that_cannot_be_taken_leaves_a_free_slot(self):
        self.run_cli('new', 'main', code=1)
        self.assertTrue(self.new('one').name.endswith('--1'))

    def test_bad_input_is_refused(self):
        self.run_cli('new', 'bad..name', code=2)
        self.assertIn('not a git repo', self.run_cli('list', cwd=self.tmp, code=1).stderr)


class BinTest(unittest.TestCase):
    def test_bin_registers_worktree_and_env_names(self):
        loader = SourceFileLoader('agent_hub_bin', str(AGENT_HUB))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        self.assertEqual(module.SUBCOMMANDS.get('worktree'), SCRIPT.name)
        self.assertEqual(module.SUBCOMMANDS.get('env-names'), 'env_names.py')


if __name__ == '__main__':
    unittest.main()
