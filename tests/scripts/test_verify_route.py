"""verify_route.sh: exit 0 only when main model is passthrough AND a subagent line is astra-medium."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts' / 'verify_route.sh'
OLD = '2026-11-27T07:00:00.000Z corr=aaaa0000 POST /v1/messages model="claude-opus-5" effort=absent passthrough 200 5ms\n'
MAIN = '2026-11-27T07:01:00.000Z corr=%s POST /v1/messages model="claude-opus-5" effort=absent passthrough 200 5ms\n'
SUB = '2026-11-27T07:01:01.000Z corr=%s POST /v1/messages model="claude-haiku-5-5" effort="high" astra-medium 200 9ms\n'


def transcript(extra=''):
    rows = [{'type': 'assistant', 'isSidechain': False, 'message': {'model': 'claude-opus-5'}},
            {'type': 'assistant', 'isSidechain': True, 'message': {'model': 'claude-haiku-5-5'}}]
    return ''.join(json.dumps(r) + '\n' for r in rows) + extra


def run(log_text, transcript_text, offset_of_old=True):
    with tempfile.TemporaryDirectory() as d:
        log, tr = Path(d, 'proxy.log'), Path(d, 't.jsonl')
        log.write_text(OLD + log_text)
        tr.write_text(transcript_text)
        off = len(OLD.encode()) if offset_of_old else 0
        return subprocess.run(['sh', str(SCRIPT), str(log), str(off), str(tr)], capture_output=True, text=True, timeout=20)


class VerifyRoute(unittest.TestCase):
    def test_both_present(self):
        self.assertEqual(run(MAIN % 'bbbb1111' + SUB % 'cccc2222', transcript()).returncode, 0)

    def test_subagent_missing(self):
        r = run(MAIN % 'bbbb1111', transcript())
        self.assertEqual(r.returncode, 1)
        self.assertIn('MISSING', r.stdout)

    def test_main_missing_only_before_offset(self):
        # the passthrough line sits before the offset, so it must not count
        self.assertEqual(run(SUB % 'cccc2222', transcript()).returncode, 1)

    def test_corr_match_when_transcript_has_corr(self):
        tr = transcript('{"type":"user","message":"corr=bbbb1111 corr=cccc2222"}\n')
        self.assertEqual(run(MAIN % 'bbbb1111' + SUB % 'cccc2222', tr).returncode, 0)
        # a subagent line whose corr is not in the transcript does not count
        self.assertEqual(run(MAIN % 'bbbb1111' + SUB % 'dddd9999', tr).returncode, 1)

    def test_bad_usage(self):
        self.assertEqual(subprocess.run(['sh', str(SCRIPT)], capture_output=True).returncode, 2)


if __name__ == '__main__':
    unittest.main()
