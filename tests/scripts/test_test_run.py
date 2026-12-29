"""Tests for `agent-hub test`: related-test selection, green-run reuse and the one-run-at-a-time lock."""
import ast
import fcntl
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

AGENT_HUB = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'bin' / 'agent-hub'

# Records each call, then exits with the code in $FAKE_EXIT (default 0) after appending $FAKE_TOUCH when set.
FAKE_RUNNER = """#!/bin/sh
echo "$(basename "$0") $*" >> "$FAKE_CALLS"
echo "runner output line"
[ -n "$FAKE_SAY" ] && echo "$FAKE_SAY"
[ -n "$FAKE_TOUCH" ] && echo x >> "$FAKE_TOUCH"
exit "${FAKE_EXIT:-0}"
"""


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='agent-hub-test-run-')
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / 'repo'
        self.fakebin = self.tmp / 'fakebin'
        self.calls_file = self.tmp / 'calls.txt'
        self.repo.mkdir()
        for name in ('flutter', 'dart', 'pnpm', 'npm'):
            self.executable(self.fakebin / name, FAKE_RUNNER)
        subprocess.run(['git', 'init', '-q'], cwd=self.repo, check=True)
        self.env = {**os.environ, 'PATH': f'{self.fakebin}{os.pathsep}{os.environ["PATH"]}',
                    'CLAUDE_CONFIG_DIR': str(self.tmp / 'config'), 'FAKE_CALLS': str(self.calls_file)}

    def executable(self, path, text):
        self.write(path, text)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def write(self, path, text):
        path = self.repo / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def hub(self, *args, cwd=None, **env):
        return subprocess.run([sys.executable, str(AGENT_HUB), 'test', *args], cwd=cwd or self.repo,
                              env={**self.env, **env}, capture_output=True, text=True, timeout=30)

    def calls(self):
        return self.calls_file.read_text(encoding='utf-8').splitlines() if self.calls_file.exists() else []


class DartRelatedTests(Fixture):
    def setUp(self):
        super().setUp()
        self.write('pubspec.yaml', 'name: app\ndependencies:\n  flutter:\n    sdk: flutter\n')
        self.write('lib/a.dart', 'class A {}\n')
        self.write('lib/b.dart', 'class B {}\n')
        self.write('test/one_test.dart', "import 'package:app/a.dart';\n")
        self.write('test/two_test.dart', "import '../lib/a.dart' as a;\n")
        self.write('test/three_test.dart', "import 'package:app/b.dart';\n")

    def test_changed_lib_file_selects_its_two_importing_tests_only(self):
        result = self.hub('related', 'lib/a.dart')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ['flutter test test/one_test.dart test/two_test.dart'])

    def test_mirrored_path_selects_a_test_that_imports_nothing(self):
        self.write('lib/ui/card.dart', 'class Card {}\n')
        self.write('test/ui/card_test.dart', 'void main() {}\n')
        self.hub('related', 'lib/ui/card.dart')
        self.assertEqual(self.calls(), ['flutter test test/ui/card_test.dart'])

    def test_barrel_part_and_helper_lead_to_the_importing_test(self):
        self.write('lib/barrel.dart', "export 'src/lib.dart';\n")
        self.write('lib/src/lib.dart', "part 'piece.dart';\n")
        self.write('lib/src/piece.dart', "part of 'lib.dart';\n")
        self.write('test/helper.dart', "import 'package:app/barrel.dart';\n")
        self.write('test/four_test.dart', "import 'helper.dart';\n")
        self.hub('related', 'lib/src/piece.dart')
        self.assertEqual(self.calls(), ['flutter test test/four_test.dart'])

    def test_file_given_from_a_subfolder_is_found(self):
        self.hub('related', 'a.dart', cwd=self.repo / 'lib')
        self.assertEqual(self.calls(), ['flutter test test/one_test.dart test/two_test.dart'])

    def test_no_related_test_exits_3_and_starts_no_runner(self):
        self.write('lib/lonely.dart', 'class L {}\n')
        result = self.hub('related', 'lib/lonely.dart')
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn('no related test: lib/lonely.dart', result.stdout)
        self.assertEqual(self.calls(), [])

    def test_uncovered_file_is_named_beside_the_run(self):
        result = self.hub('related', 'lib/a.dart', 'pubspec.yaml')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('no related test: pubspec.yaml', result.stdout)
        self.assertEqual(len(self.calls()), 1)


class FullRunTests(Fixture):
    def setUp(self):
        super().setUp()
        self.write('pubspec.yaml', 'name: app\ndependencies:\n  flutter:\n    sdk: flutter\n')
        self.write('lib/a.dart', 'class A {}\n')

    def test_second_run_on_the_same_tree_is_reused(self):
        first = self.hub('full')
        second = self.hub('full')
        self.assertEqual((first.returncode, second.returncode), (0, 0), first.stderr + second.stderr)
        self.assertIn('reused', second.stdout)
        self.assertEqual(self.calls(), ['flutter test'])

    def test_runs_again_after_an_edit_or_a_new_untracked_file(self):
        self.hub('full')
        self.write('lib/a.dart', 'class A { int x = 0; }\n')
        self.hub('full')
        self.write('lib/c.dart', 'class C {}\n')
        self.hub('full')
        self.assertEqual(len(self.calls()), 3)

    def test_red_result_is_never_reused(self):
        first = self.hub('full', FAKE_EXIT='1')
        second = self.hub('full', FAKE_EXIT='1')
        self.assertEqual((first.returncode, second.returncode), (1, 1))
        self.assertNotIn('reused', second.stdout)
        self.assertEqual(len(self.calls()), 2)

    def test_tree_changed_during_the_run_is_not_recorded(self):
        self.hub('full', FAKE_TOUCH=str(self.repo / 'lib/a.dart'))
        self.hub('full')
        self.assertEqual(len(self.calls()), 2)

    def test_output_goes_to_a_new_log_per_run(self):
        first = self.hub('full', FAKE_EXIT='1')
        self.hub('full', FAKE_EXIT='1')
        logs = sorted((self.repo / '.cm-tmp').glob('*.log'))
        self.assertEqual(len(logs), 2)
        self.assertIn('runner output line', logs[0].read_text(encoding='utf-8'))
        self.assertIn(str(self.repo / '.cm-tmp'), first.stdout)

    def test_waits_for_the_run_that_holds_the_lock(self):
        lock_path = self.tmp / 'config' / 'agent-hub-test.lock'
        lock_path.parent.mkdir()
        with open(lock_path, 'w', encoding='utf-8') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            waiting = subprocess.Popen([sys.executable, str(AGENT_HUB), 'test', 'full'], cwd=self.repo, env=self.env,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with self.assertRaises(subprocess.TimeoutExpired):
                waiting.wait(timeout=1)
            self.assertEqual(self.calls(), [])
        self.assertEqual(waiting.wait(timeout=30), 0)
        self.assertEqual(self.calls(), ['flutter test'])


class ReuseInputTests(Fixture):
    """What a stored green depends on beyond the tracked and unignored files."""

    def setUp(self):
        super().setUp()
        self.write('pubspec.yaml', 'name: app\ndependencies:\n  flutter:\n    sdk: flutter\n')
        self.write('lib/a.dart', 'class A {}\n')
        self.write('.gitignore', '.env\nlib/gen.dart\n.flutter-plugins-dependencies\nfakebin2/\n')
        self.write('.env', 'A=1\n')
        self.write('lib/gen.dart', 'const g = 1;\n')
        self.write('.flutter-plugins-dependencies', '{"date": 1}\n')
        self.hub('full')

    def runs_after_second_call(self, *args, **env):
        result = self.hub('full', *args, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return len(self.calls())

    def test_edited_ignored_env_file_runs_again(self):
        self.write('.env', 'A=22\n')
        self.assertEqual(self.runs_after_second_call(), 2)

    def test_edited_ignored_source_file_runs_again(self):
        self.write('lib/gen.dart', 'const g = 2;\n')
        self.assertEqual(self.runs_after_second_call(), 2)

    def test_rewritten_ignored_tool_file_is_still_reused(self):
        self.write('.flutter-plugins-dependencies', '{"date": 2}\n')
        self.assertEqual(self.runs_after_second_call(), 1)

    def test_another_launcher_path_runs_again(self):
        other = self.tmp / 'otherbin'
        self.executable(other / 'flutter', FAKE_RUNNER)
        self.assertEqual(self.runs_after_second_call(PATH=f'{other}{os.pathsep}{self.env["PATH"]}'), 2)

    def test_fresh_runs_and_records_its_result(self):
        self.write('lib/a.dart', 'class A { int x = 0; }\n')
        self.hub('full', '--fresh')
        self.assertEqual(self.runs_after_second_call('--fresh'), 3)
        self.assertEqual(self.runs_after_second_call(), 3)

    def test_red_fresh_run_drops_the_stored_green(self):
        self.assertEqual(self.hub('full', '--fresh', FAKE_EXIT='1').returncode, 1)
        self.assertEqual(self.runs_after_second_call(), 3)

    def age_entries(self, hours):
        then = time.time() - hours * 3600
        for entry in (self.repo / '.git' / 'agent-hub-green').iterdir():
            os.utime(entry, (then, then))

    def test_entry_older_than_a_day_runs_again(self):
        self.age_entries(25)
        self.assertEqual(self.runs_after_second_call(), 2)

    def test_reuse_prints_the_age_of_the_entry(self):
        self.age_entries(3)
        self.assertIn('3h00m ago', self.hub('full').stdout)


class JsTests(Fixture):
    def setUp(self):
        super().setUp()
        self.write('package.json', '{"scripts": {"test": "vitest"}, "devDependencies": {"vitest": "3"}}\n')
        self.write('pnpm-lock.yaml', 'lockfileVersion: 9\n')
        self.write('.gitignore', 'node_modules/\n')
        self.write('src/a.ts', 'export const a = 1\n')
        self.executable(self.repo / 'node_modules/.bin/vitest', FAKE_RUNNER)

    def test_related_hands_the_files_to_vitest_related(self):
        result = self.hub('related', 'src/a.ts')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ['vitest related --run --passWithNoTests=false src/a.ts'])

    def test_vitest_finding_no_test_exits_3(self):
        result = self.hub('related', 'src/a.ts', FAKE_EXIT='1', FAKE_SAY='No test files found, exiting with code 1')
        self.assertEqual(result.returncode, 3, result.stdout)

    def test_full_uses_the_package_manager_of_the_lockfile(self):
        self.hub('full')
        self.assertEqual(self.calls(), ['pnpm test'])

    def test_repo_without_a_supported_runner_exits_2(self):
        (self.repo / 'package.json').unlink()
        result = self.hub('full')
        self.assertEqual(result.returncode, 2)
        self.assertIn('no supported test runner', result.stderr)

# The address a stub task-db.sh answers `url` with; no database exists behind it.
STUB_URL = 'postgresql://stub:stubsecret@127.0.0.1:5432/stub_db'
FAKE_TASK_DB = """#!/bin/sh
echo "task-db.sh $*" >> "$FAKE_CALLS"
[ "$1" = url ] && echo "%s"
exit "${FAKE_DB_EXIT:-0}"
""" % STUB_URL


class SlotDatabaseTests(Fixture):
    """A slot with linked env files runs its tests only against the database its record names."""

    def setUp(self):
        super().setUp()
        self.executable(self.fakebin / 'task-db.sh', FAKE_TASK_DB)
        self.executable(self.fakebin / 'npm', '#!/bin/sh\necho "npm $*" >> "$FAKE_CALLS"\n'
                        'printf "%s" "$DATABASE_URL" > "$FAKE_SEEN"\n'
                        'printf "%s" "$DIRECT_URL" > "$FAKE_SEEN.direct"\n'
                        'printf "%s" "$PRISMA_URL" > "$FAKE_SEEN.prisma"\n')
        self.seen = self.tmp / 'seen.txt'
        self.env = {**self.env, 'HOME': str(self.tmp), 'GIT_CONFIG_GLOBAL': os.devnull, 'FAKE_SEEN': str(self.seen),
                    'DATABASE_URL': 'inherited',
                    'DIRECT_URL': 'inherited', 'PRISMA_URL': 'inherited'}
        self.env.pop('WORKTREE_SWEEP_TASK_DB', None)
        self.write('package.json', '{"scripts": {"test": "x"}}\n')
        self.write('.gitignore', '.env\n.cm-tmp/\n')
        for args in (['add', '-A'], ['-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false',
                                     'commit', '-qm', 'init'], ['branch', '-M', 'main']):
            subprocess.run(['git', *args], cwd=self.repo, check=True, env=self.env)

    def worktree(self, *args, cwd=None):
        done = subprocess.run([sys.executable, str(AGENT_HUB), 'worktree', *args], cwd=cwd or self.repo, env=self.env,
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def slot(self, linked_env=True):
        if linked_env:
            self.write('.env', 'FAKE=1\n')
        return Path(self.worktree('new', 'one'))

    def seen_as(self, name):
        return (self.tmp / ('seen.txt.' + name)).read_text()

    def assert_no_address_shown(self, done):
        self.assertNotIn('stubsecret', done.stdout + done.stderr)

    def test_slot_database_required(self):
        slot = self.slot()
        refused = self.hub('full', cwd=slot)
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn('agent-hub worktree database', refused.stderr)
        self.assertEqual(self.calls(), [])
        self.worktree('database', 'proj', cwd=slot)
        done = self.hub('full', cwd=slot)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.seen.read_text(), STUB_URL)
        self.assertEqual(self.seen_as('direct'), STUB_URL)
        self.assertIn('task-db.sh url proj ' + slot.name, self.calls())
        self.assert_no_address_shown(done)

    def test_slot_on_a_branch_that_does_not_ignore_the_env_file_is_refused(self):
        commit = ['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false', 'commit', '-qam', 'bare']
        subprocess.run(['git', 'switch', '-q', '-c', 'bare'], cwd=self.repo, check=True, env=self.env)
        self.write('.gitignore', '.cm-tmp/\n')
        subprocess.run(commit, cwd=self.repo, check=True, env=self.env)
        subprocess.run(['git', 'switch', '-q', 'main'], cwd=self.repo, check=True, env=self.env)
        self.write('.env', 'FAKE=1\n')
        slot = Path(self.worktree('new', 'bare'))
        refused = self.hub('full', cwd=slot)
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn('agent-hub worktree database-env --none', refused.stderr)
        self.assertEqual(self.calls(), [])

    def test_declared_variables_replace_the_default_pair(self):
        slot = self.slot()
        self.worktree('database-env', 'PRISMA_URL')
        self.assertEqual(self.worktree('database-env'), 'PRISMA_URL')
        self.assertEqual(self.hub('full', cwd=slot).returncode, 2)
        self.worktree('database', 'proj', cwd=slot)
        done = self.hub('full', cwd=slot)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.seen_as('prisma'), STUB_URL)
        self.assertEqual((self.seen.read_text(), self.seen_as('direct')), ('inherited', 'inherited'))
        self.assert_no_address_shown(done)

    def test_repo_declared_without_a_database_runs_with_the_inherited_environment(self):
        slot = self.slot()
        self.worktree('database-env', '--none')
        done = self.hub('full', cwd=slot)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.seen.read_text(), self.seen_as('direct')), ('inherited', 'inherited'))
        self.assertNotIn('task-db.sh', ' '.join(self.calls()))

    def test_declaration_of_a_hub_repo_is_kept_in_the_registry_beside_other_keys(self):
        hub = self.tmp / 'hub'
        (hub / '.agent-hub').mkdir(parents=True)
        (hub / '.agent-hub' / 'project.json').write_text(
            json.dumps({'repos': {'api': {'path': str(self.repo), 'base_branch': 'main'}}}))
        registry = self.tmp / 'config' / 'agent-hub' / 'projects.json'
        registry.parent.mkdir(parents=True)
        registry.write_text(json.dumps({'parents': [str(hub)]}))
        slot = self.slot()
        self.assertEqual(slot, hub / '.worktrees' / 'api--1')
        self.worktree('database-env', '--none', '--repo', str(slot), cwd=hub)
        self.assertEqual(json.loads(registry.read_text()),
                         {'parents': [str(hub)], 'database_env': {str(self.repo): []}})
        self.assertEqual(self.hub('full', cwd=slot).returncode, 0)

    def test_bad_declaration_is_refused_and_nothing_is_written(self):
        for args in (['not-a-name'], ['A=B'], ['DATABASE_URL', '--none']):
            done = subprocess.run([sys.executable, str(AGENT_HUB), 'worktree', 'database-env', *args], cwd=self.repo,
                                  env=self.env, capture_output=True, text=True, timeout=30)
            self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
        self.assertEqual(self.worktree('database-env'), 'DATABASE_URL DIRECT_URL')
        self.assertFalse((self.tmp / 'config' / 'agent-hub' / 'projects.json').exists())

    def test_related_run_without_a_database_is_refused(self):
        slot = self.slot()
        self.executable(slot / 'node_modules/.bin/vitest', FAKE_RUNNER)
        result = self.hub('related', 'src/a.ts', cwd=slot)
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn('agent-hub worktree database', result.stderr)
        self.assertEqual(self.calls(), [])

    def test_related_run_from_outside_the_slot_still_needs_its_database(self):
        slot = self.slot()
        self.executable(slot / 'node_modules/.bin/vitest',
                        '#!/bin/sh\nprintf "%s\\n" "$DATABASE_URL" >> "$FAKE_SEEN"\n')
        outside = self.tmp / 'outside'
        outside.mkdir()
        for cwd in (self.repo, outside):
            with self.subTest(cwd=cwd.name, database='none'):
                refused = self.hub('related', str(slot / 'src/a.ts'), cwd=cwd)
                self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
                self.assertIn('agent-hub worktree database', refused.stderr)
                self.assertFalse(self.seen.exists())
        self.worktree('database', 'proj', cwd=slot)
        for cwd in (self.repo, outside):
            with self.subTest(cwd=cwd.name, database='recorded'):
                self.seen.unlink(missing_ok=True)
                done = self.hub('related', str(slot / 'src/a.ts'), cwd=cwd)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertEqual(self.seen.read_text(), STUB_URL + '\n')
                self.assert_no_address_shown(done)

    def test_failed_address_lookup_starts_no_runner(self):
        slot = self.slot()
        self.worktree('database', 'proj', cwd=slot)
        done = self.hub('full', cwd=slot, FAKE_DB_EXIT='2')
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertNotIn('npm test', self.calls())
        self.assert_no_address_shown(done)

    def test_slot_without_linked_env_runs_as_before(self):
        slot = self.slot(linked_env=False)
        self.assertEqual(self.hub('full', cwd=slot).returncode, 0)
        self.assertEqual(self.seen.read_text(), 'inherited')

    def test_main_checkout_runs_as_before(self):
        self.write('.env', 'FAKE=1\n')
        self.assertEqual(self.hub('full').returncode, 0)
        self.assertEqual(self.seen.read_text(), 'inherited')


PASSING = 'import unittest\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n'
FAILING = 'import unittest\n\nclass T(unittest.TestCase):\n    def test_bad(self):\n        self.fail("boom")\n'

SKIPPED = 'import unittest\n\n@unittest.' 'skip("no database")\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n'
PARTLY = 'import unittest\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.skip' 'Test("x")\n    def test_b(self):\n        %s\n'


class PythonTests(Fixture):
    def setUp(self):
        super().setUp()
        self.write('.gitignore', '__pycache__/\nrequirements-local.txt\ngen.py\n')
        self.write('tests/a/test_alpha.py', PASSING)
        self.write('tests/b-2/test_beta.py', PASSING)

    def logs(self):
        return sorted((self.repo / '.cm-tmp').glob('*.log'))

    def assert_full(self, code, **env):
        result = self.hub('full', **env)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result

    def test_full_discovers_every_test_folder_and_reuses_the_green(self):
        first = self.assert_full(0)
        self.assertIn('discover -s tests/a', first.stdout)
        self.assertIn('discover -s tests/b-2', first.stdout)
        self.assertIn('reused', self.assert_full(0).stdout)
        self.assertEqual(len(self.logs()), 2)

    def test_one_failing_folder_is_red_the_others_still_run_and_nothing_is_stored(self):
        self.write('tests/a/test_alpha.py', FAILING)
        self.assert_full(1)
        self.assertNotIn('reused', self.assert_full(1).stdout)
        self.assertEqual(len(self.logs()), 4)

    def test_folder_where_no_test_runs_is_red(self):
        self.write('tests/a/test_alpha.py', 'X = 1\n')
        self.assertIn('no tests ran', self.assert_full(5).stdout)
        self.assertNotIn('reused', self.assert_full(5).stdout)

    def test_run_where_every_test_is_skipped_is_not_green(self):
        self.write('tests/a/test_alpha.py', SKIPPED)
        self.write('tests/b-2/test_beta.py', PARTLY % 'self.skip' 'Test("y")')
        for mode in (['full'], ['full'], ['related', 'tests/a/test_alpha.py']):
            with self.subTest(mode=mode):
                result = self.hub(*mode)
                self.assertEqual(result.returncode, 5, result.stdout + result.stderr)
                self.assertIn('every test was skipped', result.stdout)
                self.assertNotIn('reused', result.stdout)

    def test_a_skip_of_a_whole_class_or_module_counts_only_when_nothing_else_ran(self):
        body = '    def test_a(self):\n        pass\n'
        in_setup = '    @classmethod\n    def setUpClass(cls):\n        raise unittest.' 'SkipTest("x")\n'
        (self.repo / 'tests/a/test_alpha.py').unlink()
        for name, head in (('class', 'class T(unittest.TestCase):\n' + in_setup), ('module', 'raise unittest.' 'SkipTest("x")\nclass T(unittest.TestCase):\n')):
            with self.subTest(name=name):
                self.write('tests/b-2/test_beta.py', 'import unittest\n' + head + body)
                self.assertIn('every test was skipped', self.assert_full(5).stdout)
                self.write('tests/b-2/test_gamma.py', PASSING)
                self.assert_full(0)
                (self.repo / 'tests/b-2/test_gamma.py').unlink()

    def test_partial_skips_stay_green(self):
        self.write('tests/a/test_alpha.py', SKIPPED)
        self.assertIn('every test was skipped', self.assert_full(0).stdout)   # the other folder ran
        (self.repo / 'tests/a/test_alpha.py').unlink()
        for body in ('pass', 'with self.subTest():\n            pass\n        with self.subTest():\n            self.skip' 'Test("z")'):
            with self.subTest(body=body):
                self.write('tests/b-2/test_beta.py', PARTLY % body)
                self.assertNotIn('every test was skipped', self.assert_full(0).stdout)
        self.write('tests/b-2/test_beta.py', PASSING.replace('    def', '    @unittest.expectedFailure\n    def').replace('pass', 'self.fail()'))
        self.assert_full(0)

    def test_a_skipped_folder_does_not_hide_a_red_one_or_a_killed_run(self):
        self.write('tests/a/test_alpha.py', SKIPPED)
        self.write('tests/b-2/test_beta.py', FAILING)
        self.assert_full(1)
        self.write('tests/a/test_alpha.py', PASSING)
        for code in range(1, 8):
            with self.subTest(code=code):
                self.write('tests/b-2/test_beta.py', PASSING.replace('pass', 'import os; os._exit(%d)' % code))
                self.assert_full(code)

    def test_tests_unittest_cannot_see_are_red(self):
        method = '\n    def test_x(self):\n        assert False\n'
        for name, body in (('test_plain.py', 'def test_plain():\n    assert False\n'), ('test_plain.py', 'class TestPlain:' + method),
                           ('test_plain.py', 'class TestPlain(object):' + method), ('test_foo-bar.py', FAILING)):
            with self.subTest(name=name, body=body):
                self.write('tests/a/' + name, body)
                self.assertIn('tests/a/' + name, self.assert_full(5).stdout)
                (self.repo / 'tests' / 'a' / name).unlink()

    def test_repo_without_any_test_file_is_never_green(self):
        for name in ('tests/a/test_alpha.py', 'tests/b-2/test_beta.py'):
            (self.repo / name).unlink()
        self.assertIn('no supported test runner', self.assert_full(2).stderr)

    def test_root_test_files_and_package_layout_import_the_project(self):
        for name in ('tests/a/test_alpha.py', 'tests/b-2/test_beta.py'):
            (self.repo / name).unlink()
        self.write('mod.py', 'V = 1\n')
        self.write('test_root.py', 'import mod\n' + PASSING)
        self.assert_full(0)
        self.write('tests/__init__.py', '')
        self.write('tests/test_pkg.py', 'import mod\n' + PASSING)
        self.assertIn('discover -s .', self.assert_full(0).stdout)

    def test_a_nested_tests_folder_imports_the_project_package_without_init(self):
        self.write('pkg/m.py', 'x = 1\n')
        self.write('pkg/tests/test_b.py', 'from pkg.m import x\n' + PASSING)
        self.assert_full(0)

    def test_nested_folder_that_is_not_a_package_is_discovered(self):
        self.write('tests/a/deep/test_deep.py', FAILING)
        self.assert_full(1)

    def test_a_failing_test_outside_the_top_tests_folder_is_red(self):
        for name in ('pkg/tests/test_b.py', 'pkg/test_c.py'):
            with self.subTest(name=name):
                self.write(name, FAILING)
                self.assert_full(1)
                (self.repo / name).unlink()

    def test_a_script_named_like_a_test_but_holding_none_is_not_collected(self):
        self.write('tools/test_tool.py', 'def main():\n    pass\n')
        self.assertNotIn('tools', self.assert_full(0).stdout)

    def test_a_service_with_its_own_tests_is_picked_when_the_top_has_none(self):
        for name in ('tests/a/test_alpha.py', 'tests/b-2/test_beta.py'):
            (self.repo / name).unlink()
        self.write('svc/tests/test_own.py', PASSING)
        self.write('other/tests/test_other.py', FAILING)
        result = self.hub('full', cwd=self.repo / 'svc')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_run_from_a_test_folder_runs_the_whole_repo(self):
        result = self.hub('full', cwd=self.repo / 'tests' / 'a')
        self.assertIn('discover -s tests/b-2', result.stdout, result.stderr)

    def test_ignored_dependency_file_and_source_count(self):
        self.write('requirements-local.txt', 'x==1\n')
        self.write('gen.py', 'G = 1\n')
        self.assert_full(0)
        self.write('requirements-local.txt', 'x==2\n')
        self.assertNotIn('reused', self.assert_full(0).stdout)
        self.write('gen.py', 'G = 2\n')
        self.assertNotIn('reused', self.assert_full(0).stdout)

    def test_another_interpreter_runs_again(self):
        self.assert_full(0)
        other = self.tmp / 'otherbin'
        self.executable(other / 'python3', '#!/bin/sh\nexec "%s" "$@"\n' % sys.executable)
        result = self.assert_full(0, PATH=f'{other}{os.pathsep}{self.env["PATH"]}')
        self.assertNotIn('reused', result.stdout)

    def test_manifest_keeps_its_own_runner(self):
        self.write('package.json', '{"scripts": {"test": "x"}}\n')
        self.assert_full(0)
        self.assertEqual(self.calls(), ['npm test'])

    def test_related_runs_the_tests_matching_the_module(self):
        self.write('src/alpha.py', 'V = 1\n')
        self.write('tests/b-2/test_alpha_more.py', PASSING)
        self.write('tests/b-2/test_user.py', PASSING + '\ndef _unused():\n    import alpha\n')
        result = self.hub('related', 'src/alpha.py')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for name in ('-p test_alpha.py', '-p test_alpha_more.py', '-p test_user.py'):
            self.assertIn(name, result.stdout)
        self.assertNotIn('test_beta', result.stdout)

    def test_related_unsure_falls_back_to_the_full_suite(self):
        self.write('lonely.py', 'V = 1\n')
        self.write('data.yaml', 'a: 1\n')
        for name in ('lonely.py', 'data.yaml'):
            with self.subTest(name=name):
                result = self.hub('related', name)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn('running every test folder', result.stdout)
                self.assertIn('discover -s tests/b-2', result.stdout)


class Usage(unittest.TestCase):
    def test_docstring_says_a_folder_ignored_as_a_whole_is_not_counted(self):
        source = AGENT_HUB.parents[1] / 'scripts' / 'test_run.py'
        self.assertIn('ignored as a whole', ast.get_docstring(ast.parse(source.read_text(encoding='utf-8'))))


if __name__ == '__main__':
    unittest.main()
