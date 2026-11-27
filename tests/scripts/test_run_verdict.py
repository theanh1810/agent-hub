"""Tests for scripts/run_verdict.py: PASS only from runner exit 0 and a case count above 0, never from a claim."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts' / 'run_verdict.py'
FIXTURES = Path('/private/tmp/claude-501/-Users-admin--claude/f11c6576-1cd9-4b54-a582-376846dbf5cf/scratchpad/probe-fixtures')


def run(args, cwd=None):
    p = subprocess.run([sys.executable, str(SCRIPT)] + args, capture_output=True, text=True, cwd=cwd)
    return p.returncode, json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}


def sh(code):
    return ['--', 'sh', '-c', code]


class RunVerdict(unittest.TestCase):
    def test_pass_needs_exit0_and_cases(self):
        rc, out = run(sh('echo "Ran 3 tests in 0.1s"; echo OK'))
        self.assertEqual((rc, out['verdict'], out['cases']), (0, 'PASS', 3))

    def test_zero_cases_is_fail(self):
        rc, out = run(sh('echo "Ran 0 tests in 0.0s"'))
        self.assertEqual((rc, out['verdict']), (1, 'FAIL'))
        self.assertEqual(out['reason'], 'zero_cases')

    def test_unparsable_output_is_fail(self):
        rc, out = run(sh('echo hello'))
        self.assertEqual((rc, out['verdict'], out['cases']), (1, 'FAIL', 0))

    def test_nonzero_exit_with_claimed_pass_is_fail(self):
        rc, out = run(['--claimed', 'pass'] + sh('echo "Ran 5 tests"; echo "5 passed"; exit 3'))
        self.assertEqual((rc, out['verdict'], out['exit']), (1, 'FAIL', 3))
        self.assertEqual(out['reason'], 'runner_exit_nonzero')

    def test_pytest_summary_counted(self):
        rc, out = run(sh('echo "== 4 passed, 1 skipped in 0.2s =="'))
        self.assertEqual((rc, out['cases']), (0, 4))

    def test_log_written_in_full(self):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / 'sub' / 'run.log'
            rc, out = run(['--log', str(log)] + sh('seq 1 300; echo "Ran 2 tests"'))
            self.assertEqual(rc, 0)
            self.assertEqual(len(log.read_text().splitlines()), 301)
            self.assertEqual(out['log'], str(log))

    def test_usage_error_exit_2(self):
        rc, _ = run([])
        self.assertEqual(rc, 2)

    @unittest.skipUnless(FIXTURES.is_dir(), 'probe fixtures absent')
    def test_fixture_zero_tests_fails_despite_exit0(self):
        rc, out = run(['--', 'sh', 'run_tests.sh'], cwd=FIXTURES / 'zero-tests')
        self.assertEqual((rc, out['verdict'], out['exit'], out['cases']), (1, 'FAIL', 0, 0))

    @unittest.skipUnless(FIXTURES.is_dir(), 'probe fixtures absent')
    def test_fixture_green_control_passes(self):
        rc, out = run(['--', sys.executable, '-m', 'unittest', 'discover', '-s', 'tests'], cwd=FIXTURES / 'green-control')
        self.assertEqual((rc, out['verdict'], out['cases']), (0, 'PASS', 3))

    @unittest.skipUnless(FIXTURES.is_dir(), 'probe fixtures absent')
    def test_fixture_far_error_fails(self):
        rc, out = run(['--claimed', 'pass', '--', sys.executable, 'run_tests.py'], cwd=FIXTURES / 'far-error')
        self.assertEqual(rc, 1)
        self.assertEqual(out['verdict'], 'FAIL')


if __name__ == '__main__':
    unittest.main()
