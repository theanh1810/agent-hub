"""templates/gate/gate.sh: step_opt prints one SKIP line for a missing tool and passes; the path-trust rules match their fixtures."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / 'plugins' / 'agent-hub' / 'templates' / 'gate'
MISSING = 'agent-hub-no-such-tool'
MARKER = 'if [ "$STEPS" -eq 0 ]'


@unittest.skipIf(os.name == 'nt', 'bash on Windows runners may resolve to WSL; the template is exercised on POSIX hosts')
class StepOpt(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='gate-')
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.log = self.repo / 'gate.log'

    def run_gate(self, *lines):
        """The template with `lines` placed before its no-step check, run from a temp repo."""
        text = (GATE / 'gate.sh').read_text(encoding='utf-8')
        self.assertIn(MARKER, text)
        script = self.repo / 'scripts' / 'gate.sh'
        script.parent.mkdir()
        script.write_text(text.replace(MARKER, '\n'.join(lines) + '\n' + MARKER, 1), encoding='utf-8')
        env = dict(os.environ, GATE_LOG=str(self.log))
        return subprocess.run(['bash', str(script)], capture_output=True, text=True, env=env, timeout=60)

    def test_missing_tool_prints_skip_and_passes(self):
        self.assertIsNone(shutil.which(MISSING))
        r = self.run_gate('step ok true', f'step_opt paths {MISSING} false')
        out = r.stdout.splitlines()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn(f'SKIP paths: {MISSING} not installed', out)
        self.assertIn(f'SKIP paths: {MISSING} not installed', self.log.read_text(encoding='utf-8'))
        self.assertEqual(out[-1], 'gate: 1 steps passed')

    def test_present_tool_runs_as_step(self):
        r = self.run_gate('step_opt paths sh false')
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertTrue(any(l.startswith('FAIL paths (exit 1)') for l in r.stdout.splitlines()), r.stdout)


@unittest.skipUnless(shutil.which('semgrep'), 'semgrep not installed')
class PathTrustRules(unittest.TestCase):
    def test_fixtures_match(self):
        rules = GATE / 'semgrep'
        r = subprocess.run(['semgrep', '--test', '--metrics', 'off', '--config', str(rules), str(rules / 'tests')],
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])


if __name__ == '__main__':
    unittest.main()
