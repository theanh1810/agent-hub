"""ledger-record.py: the round it writes parses as YAML, keeps finding text verbatim and refuses unsafe appends."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'plugins' / 'agent-hub' / 'scripts' / 'ledger-record.py'
sys.path.insert(0, str(ROOT / 'plugins' / 'agent-hub' / 'lib'))
import yaml  # noqa: E402  (the plugin's bundled copy)

FINDING = 'path check: uses `startswith`  # not canonical\n  indented "quoted" line · end\n\nlast: line'


def run(*args):
    return subprocess.run([sys.executable, '-B', '-I', str(SCRIPT), *map(str, args)], capture_output=True, text=True)


class LedgerRecord(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        self.errors = self.d / 'errors.yaml'

    def put(self, name, obj, header=''):
        path = self.d / name
        path.write_text(header + json.dumps(obj, ensure_ascii=False), encoding='utf-8')
        return path

    def red_inputs(self):
        review = self.put('review.json', {
            'mode': 'independent', 'verdict': 'blocking', 'review_file': 'review.md ## Round 1 · independent',
            'findings': [{'severity': 'blocking', 'description': FINDING, 'location': 'src/a.rs:10', 'repro': 'cargo test a'},
                         {'severity': 'suggestion', 'description': 'rename x', 'location': 'src/b.rs:2'}],
            'minor': ['src/c.rs:5 — typo — fix it']}, '[reviewer · model: opus]\n')
        test = self.put('test.json', {
            'gate': 'RED', 'failed_test_case_ids': ['TC-1-2'],
            'flow_results': [{'test_case_id': 'TC-1-2', 'failed_stage': 'submit', 'hung': False, 'severity': 'critical'}],
            'exploratory_cases': [{'id': 'EX-1', 'oracle': 'no crash on empty', 'status': 'fail', 'severity': 'minor'},
                                  {'id': 'EX-2', 'oracle': 'ok', 'status': 'pass', 'severity': None}]})
        return review, test

    def test_self_test_passes(self):
        r = run('--self-test')
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_red_round_parses_with_text_verbatim_and_minors_deferred(self):
        review, test = self.red_inputs()
        (self.d / 'docs').mkdir()
        (self.d / 'docs' / 'TC-1-2.md').write_text('Expected: 200\nActual: 500 {"error": "x"}\n', encoding='utf-8')
        r = run('--errors', self.errors, '--round', 1, '--input', review, '--input', test, '--failure-docs', self.d / 'docs')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual((out['verdict'], out['critical'], out['major'], out['minor']), ('red', 2, 0, 3))
        doc = yaml.safe_load(self.errors.read_text(encoding='utf-8'))
        self.assertEqual(doc['meta'], {'error_loop_count': 0})
        rnd = doc['errors'][0]
        self.assertEqual((rnd['round'], rnd['round_source'], rnd['verdict']), (1, 'review-test', 'red'))
        by_id = {e['id']: e for e in rnd['entries']}
        self.assertEqual(by_id['E1-1']['text'], FINDING + '\nlocation: src/a.rs:10\nrepro: cargo test a')
        self.assertEqual(by_id['E1-1']['severity'], 'critical')
        self.assertEqual(by_id['E1-1']['source'], 'reviewer-independent')
        self.assertEqual(by_id['E1-4']['text'], 'Expected: 200\nActual: 500 {"error": "x"}')
        self.assertEqual(by_id['E1-5']['source'], 'test-explore')
        self.assertEqual([d['id'] for d in rnd['analysis']['deferred_errors']], ['E1-2', 'E1-3', 'E1-5'])
        self.assertEqual(rnd['analysis']['deferred_errors'][1]['location'], 'src/c.rs:5')
        self.assertEqual(rnd['analysis']['fix_list'], [])

    def test_yellow_and_green_rounds_and_close_resolved(self):
        review, test = self.red_inputs()
        self.assertEqual(run('--errors', self.errors, '--round', 1, '--input', review, '--input', test).returncode, 0)
        before = self.errors.read_text(encoding='utf-8')
        fixed = before.replace('    fix_list: []', '    fix_list:\n      - id: FX-1-1\n        resolves:\n          - E1-1\n          - E1-4', 1)
        self.errors.write_text(fixed, encoding='utf-8')
        yellow = self.put('yellow.json', {'mode': 'independent', 'verdict': 'pass', 'review_file': 'r2', 'findings': [], 'minor': ['a.rs:1 — nit — tidy']})
        r = run('--errors', self.errors, '--round', 2, '--input', yellow, '--close-resolved')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual((out['verdict'], out['closed']), ('yellow', ['E1-1', 'E1-4']))
        doc = yaml.safe_load(self.errors.read_text(encoding='utf-8'))
        closed = {e['id']: e.get('closed_in') for e in doc['errors'][0]['entries']}
        self.assertEqual(closed, {'E1-1': 2, 'E1-2': None, 'E1-3': None, 'E1-4': 2, 'E1-5': None})
        self.assertEqual(doc['errors'][0]['entries'][0]['text'], FINDING + '\nlocation: src/a.rs:10\nrepro: cargo test a')
        green = self.put('green.json', {'gate': 'GREEN', 'failed_test_case_ids': []})
        r = run('--errors', self.errors, '--round', 3, '--input', green)
        self.assertEqual(json.loads(r.stdout)['verdict'], 'green')
        self.assertEqual(yaml.safe_load(self.errors.read_text(encoding='utf-8'))['errors'][2]['entries'], [])

    def test_refusals_write_nothing(self):
        review, _ = self.red_inputs()
        self.assertEqual(run('--errors', self.errors, '--round', 1, '--input', review).returncode, 0)
        before = self.errors.read_bytes()
        self.assertEqual(run('--errors', self.errors, '--round', 1, '--input', review).returncode, 3)
        self.assertEqual(run('--errors', self.errors, '--round', 2, '--input', self.d / 'absent.json').returncode, 2)
        self.assertEqual(run('--errors', self.errors, '--round', 2).returncode, 2)
        self.assertEqual(self.errors.read_bytes(), before)
        other = self.d / 'other.yaml'
        other.write_text('errors:\n  - round: 1\nmeta:\n  error_loop_count: 1\n', encoding='utf-8')
        self.assertEqual(run('--errors', other, '--round', 2, '--input', review).returncode, 3)
        self.assertEqual(sorted(p.name for p in self.d.iterdir() if p.name.startswith('.ledger-')), [])


if __name__ == '__main__':
    unittest.main()
