"""Tests for `agent-hub test`: related-test selection, green-run reuse and the one-run-at-a-time lock."""
import ast
import fcntl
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

class Usage(unittest.TestCase):
    def test_docstring_says_a_folder_ignored_as_a_whole_is_not_counted(self):
        source = AGENT_HUB.parents[1] / 'scripts' / 'test_run.py'
        self.assertIn('ignored as a whole', ast.get_docstring(ast.parse(source.read_text(encoding='utf-8'))))


if __name__ == '__main__':
    unittest.main()
