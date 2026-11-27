"""load_gate.sh: exit 1 when 1-min load > 12 or free pages < 3000."""
import os
import subprocess
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts' / 'load_gate.sh'


def gate(load, pages):
    env = dict(os.environ, LOAD_GATE_LOAD=str(load), LOAD_GATE_FREE_PAGES=str(pages))
    return subprocess.run(['sh', str(SCRIPT)], capture_output=True, text=True, env=env, timeout=20)


class LoadGate(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(gate('3.5', 50000).returncode, 0)

    def test_load_boundary(self):
        self.assertEqual(gate('12.00', 50000).returncode, 0)
        r = gate('12.01', 50000)
        self.assertEqual(r.returncode, 1)
        self.assertIn('load', r.stderr)

    def test_free_pages_boundary(self):
        self.assertEqual(gate('1', 3000).returncode, 0)
        r = gate('1', 2999)
        self.assertEqual(r.returncode, 1)
        self.assertIn('free pages', r.stderr)

    def test_real_probe_runs(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith('LOAD_GATE_')}
        self.assertIn(subprocess.run(['sh', str(SCRIPT)], capture_output=True, env=env, timeout=20).returncode, (0, 1))


if __name__ == '__main__':
    unittest.main()
