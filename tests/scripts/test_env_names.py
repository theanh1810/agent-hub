"""Tests for plugins/agent-hub/scripts/env_names.py (unittest and pytest). Every name and value is invented, in a temp repo."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts' / 'env_names.py'
GIT = ['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false']


def git(cwd, *args):
    return subprocess.run(GIT + list(args), cwd=cwd, check=True, capture_output=True, text=True)


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class EnvNamesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='env-names-')
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.repo = self.tmp / 'repo'
        self.repo.mkdir()
        self.plan = self.tmp / 'plan.md'
        put(self.plan, 'No new names.\n')
        git(self.repo, 'init', '-q', '-b', 'main')
        git(self.repo, 'config', 'core.excludesFile', os.devnull)

    def commit(self, **files):
        """Commits the files as the base, then leaves HEAD on a feature branch."""
        for rel, text in (files or {'README.md': 'x\n'}).items():
            put(self.repo / rel, text)
        git(self.repo, 'add', '-A', '-f')
        git(self.repo, 'commit', '-q', '-m', 'base')
        git(self.repo, 'checkout', '-q', '-b', 'feature')

    def change(self, rel, text):
        put(self.repo / rel, text)
        git(self.repo, 'add', '-f', rel)

    def run_check(self, base='main', plan=None, cwd=None):
        proc = subprocess.run([sys.executable, '-I', str(SCRIPT), '--base', base, '--plan', str(plan or self.plan)],
                              cwd=cwd or self.repo, capture_output=True, text=True)
        return proc.returncode, proc.stdout + proc.stderr

    def test_unlisted_name_fails(self):
        self.commit(**{'.env.example': 'OLD_URL=x\n'})
        self.change('.env.example', 'OLD_URL=x\nNEW_TOKEN=invented-value-123\n')
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn('NEW_TOKEN', out)
        self.assertNotIn('OLD_URL', out)
        self.assertNotIn('invented-value-123', out)

    def test_listed_name_passes(self):
        self.commit(**{'.env.example': 'OLD_URL=x\n'})
        self.change('.env.example', 'OLD_URL=x\nNEW_TOKEN=y\n')
        put(self.plan, 'New env name `NEW_TOKEN`: a secret.\n')
        code, out = self.run_check()
        self.assertEqual(code, 0, out)

    def test_a_longer_name_in_the_plan_does_not_list_a_shorter_one(self):
        self.commit(**{'.env.example': 'OLD=x\n'})
        self.change('.env.example', 'OLD=x\nTOKEN=y\n')
        put(self.plan, 'New env name API_TOKEN.\n')
        code, out = self.run_check()
        self.assertEqual(code, 1, out)

    def test_no_names_file_skips(self):
        self.commit()
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertIn('SKIP', out)

    def test_every_template_spelling_is_read(self):
        self.commit()
        for number, rel in enumerate(('env.example', 'apps/web/.env.local.sample', 'api.env.template')):
            self.change(rel, 'export NAME_%d="z"\n' % number)
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        for name in ('NAME_0', 'NAME_1', 'NAME_2'):
            self.assertIn(name, out)

    def test_a_commented_optional_name_counts(self):
        self.commit(**{'.env.example': 'OLD=x\n'})
        self.change('.env.example', 'OLD=x\n# OPTIONAL_FLAG=1\n# set the value = as needed\n')
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn('OPTIONAL_FLAG', out)
        self.assertNotIn('value', out.replace('env-names', ''))

    def test_lines_of_a_quoted_value_are_not_names(self):
        self.commit()
        self.change('.env.example', 'CERT="first\nfakeBodyLine=\nlast"\n')
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn('CERT', out)
        self.assertNotIn('fakeBodyLine', out)

    def test_lines_of_a_backticked_value_are_not_names(self):
        self.commit()
        self.change('.env.example', 'A=`line\nSECRETa=1\n`\nB=2\n')
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertEqual(out.split('\n')[1:-1], ['A', 'B'], out)

    def test_value_fragments_are_never_printed(self):
        self.commit()
        self.change('env.example', 'KEY=-----BEGIN KEY-----\nMIIabcFAKE\nQzFRAG9==\n-----END KEY-----\n'
                                   '# K2="-----B\n# SECfrag==\n# "\n')
        self.change('docker-compose.yml', 'services:\n  db:\n    environment:\n      P: pa$ecret123\n'
                                          '      # Q: old$commented\n      U: ${URL:-postgres://u:p$tail@h}\n')
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        for name in ('KEY', 'URL'):
            self.assertIn(name, out.split())
        for fragment in ('QzFRAG9', 'SECfrag', 'ecret123', 'commented', 'tail'):
            self.assertNotIn(fragment, out)

    def test_compose_interpolation_names_are_read(self):
        self.commit(**{'docker-compose.yml': 'a: ${OLD_HOST}\n'})
        self.change('docker-compose.yml', 'a: ${OLD_HOST}\nb: ${NEW_HOST:-invented.local}\nc: $$SHELL_ONLY\n')
        code, out = self.run_check()
        self.assertEqual(code, 1, out)
        self.assertIn('NEW_HOST', out)
        self.assertNotIn('SHELL_ONLY', out)
        self.assertNotIn('invented.local', out)

    def test_real_env_files_are_never_read(self):
        self.commit()
        for rel in ('.env', '.env.local', 'prod.env'):
            self.change(rel, 'REAL_NAME=invented\n')
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertNotIn('REAL_NAME', out)

    def test_a_template_linked_to_a_real_env_file_is_not_followed(self):
        self.commit()
        put(self.repo / '.env', 'REAL_NAME=invented\n')
        os.symlink('.env', self.repo / '.env.example')
        git(self.repo, 'add', '.env.example')
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertNotIn('REAL_NAME', out)

    def test_names_added_on_the_base_after_the_branch_point_are_ignored(self):
        self.commit(**{'.env.example': 'OLD=x\nDROPPED_ON_BASE=x\n'})
        git(self.repo, 'checkout', '-q', 'main')
        self.change('.env.example', 'OLD=x\n')
        git(self.repo, 'commit', '-q', '-m', 'drop')
        git(self.repo, 'checkout', '-q', 'feature')
        code, out = self.run_check()
        self.assertEqual(code, 0, out)

    def test_runs_from_a_subfolder(self):
        self.commit(**{'apps/README.md': 'x\n'})
        self.change('.env.example', 'NEW_NAME=x\n')
        code, out = self.run_check(cwd=self.repo / 'apps')
        self.assertEqual(code, 1, out)

    def test_a_base_with_no_common_history_is_named(self):
        self.commit()
        git(self.repo, 'checkout', '-q', '--orphan', 'unrelated')
        git(self.repo, 'commit', '-q', '-m', 'other')
        code, out = self.run_check()
        self.assertEqual(code, 2, out)
        self.assertIn('no common history with main', out)

    def test_an_unknown_base_or_a_missing_plan_is_a_usage_error(self):
        self.commit()
        for kwargs in ({'base': 'no-such-ref'}, {'plan': self.tmp / 'absent.md'}):
            code, out = self.run_check(**kwargs)
            self.assertEqual(code, 2, out)
            self.assertIn('env-names:', out)
            self.assertNotIn('Traceback', out)


if __name__ == '__main__':
    unittest.main()
