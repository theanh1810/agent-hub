"""Tests for bin/agent-hub: `check plan` takes the folder from its arguments and always runs the five checks."""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub'
loader = importlib.machinery.SourceFileLoader('agent_hub_bin', str(PLUGIN / 'bin' / 'agent-hub'))
spec = importlib.util.spec_from_loader('agent_hub_bin', loader)
BIN = importlib.util.module_from_spec(spec)
loader.exec_module(BIN)

TASKS = """# Tasks: demo

## Wave 1

- [ ] 1.1 Add login
  Files: src/a.py
  Covers: none
  Exec: sonnet
  Done when: login works
  Test: none
"""
PLAN_VI = "# Kế hoạch\n\n### 1.1 Thêm\n\n#### Dữ liệu và màn hình bị ảnh hưởng\n\nKhông có\n"  # scrub-allow: Vietnamese heading the check matches


class CheckPlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='agent-hub-bin-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.change = self.root / 'openspec/changes/demo'
        self.change.mkdir(parents=True)
        (self.change / 'tasks.md').write_text(TASKS, encoding='utf-8')
        (self.change / 'plan.vi.md').write_text(PLAN_VI, encoding='utf-8')
        self.bin = self.root / 'fakebin'
        self.bin.mkdir()
        self.args_file = self.root / 'openspec-args.txt'
        fake = self.bin / 'openspec'
        fake.write_text(f'#!/bin/sh\necho "$@" > "{self.args_file}"\nexit 1\n', encoding='utf-8')
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)

    def run_check(self, argv):
        out = io.StringIO()
        env = {**os.environ, 'PATH': f'{self.bin}{os.pathsep}{os.environ["PATH"]}'}
        with mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(out):
            code = BIN.check_plan(PLUGIN, argv)
        return code, out.getvalue()

    def test_flag_before_the_folder_is_not_taken_for_the_change_name(self):
        self.run_check(['--stamped', str(self.change)])
        self.assertEqual(self.args_file.read_text().split(), ['validate', 'demo', '--strict'])

    def test_a_failed_openspec_validate_still_prints_the_five_checks(self):
        code, out = self.run_check([str(self.change)])
        self.assertNotEqual(code, 0)
        self.assertIn('plan-check:', out)
        self.assertIn('PASS 1 ok', out)

    def test_no_folder_is_exit_2(self):
        self.assertEqual(self.run_check(['--stamped'])[0], 2)


class AstraFilesDispatchTests(unittest.TestCase):
    def test_astra_files_writes_the_file_list_in_the_cwd(self):
        with tempfile.TemporaryDirectory(prefix='agent-hub-bin-') as tmp:
            root = Path(tmp).resolve()
            (root / 'tasks.md').write_text(TASKS, encoding='utf-8')
            proc = subprocess.run([sys.executable, '-B', '-I', str(PLUGIN / 'bin' / 'agent-hub'), 'astra-files', 'tasks.md', '1.1'],
                                  cwd=root, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual((root / '.cm-tmp' / 'astra-files.txt').read_text().split(), ['src/a.py'])


class DocsDispatchTests(unittest.TestCase):
    def run_bin(self, *args, cwd=None):
        return subprocess.run([sys.executable, '-B', '-I', str(PLUGIN / 'bin' / 'agent-hub'), *args], cwd=cwd, capture_output=True, text=True)

    def test_check_docs_exits_0_on_a_passing_set_and_1_on_a_failing_one(self):
        import hashlib
        with tempfile.TemporaryDirectory(prefix='agent-hub-bin-') as tmp:
            root = Path(tmp).resolve()
            docs = root / 'docs' / 'ba' / 'demo'
            docs.mkdir(parents=True)
            pdf = b'%PDF-1.4\nx\n'
            (docs / 'yeu-cau.pdf').write_bytes(pdf)
            manifest = root / '.agent-hub' / 'docs' / 'demo'
            manifest.mkdir(parents=True)
            sha = hashlib.sha256(pdf).hexdigest()
            (manifest / 'docs.yaml').write_text(
                'slug: demo\ndocs:\n  yeu-cau:\n    file: docs/ba/demo/yeu-cau.pdf\n    version: 1\n    sha256: %s\n'
                '    history:\n      - {version: 1, date: 2026-12-01, note: first}\n' % sha, encoding='utf-8')
            ok = self.run_bin('check', 'docs', str(docs), '--stage', 'start')
            self.assertEqual((ok.returncode, ok.stdout.split()[0]), (0, 'PASS'), ok.stderr)
            (docs / 'yeu-cau.pdf').write_bytes(pdf + b'edited')
            bad = self.run_bin('check', 'docs', str(docs), '--stage', 'end')   # before end a source may stand in for the PDF
            self.assertEqual(bad.returncode, 1)
            self.assertIn('FAIL D2 yeu-cau', bad.stdout)

    def test_feature_is_a_subcommand(self):
        r = self.run_bin('feature', '--help')
        self.assertEqual(r.returncode, 0, r.stderr)
        for verb in ('confirm', 'check', 'link', 'status', 'close'):
            self.assertIn(verb, r.stdout)

    def test_docs_and_project_are_subcommands(self):
        self.assertEqual(self.run_bin('docs', '--help').returncode, 0)
        self.assertEqual(self.run_bin('project', '--help').returncode, 0)

    def test_check_unknown_target_lists_docs(self):
        r = self.run_bin('check', 'nope')
        self.assertEqual(r.returncode, 2)
        self.assertIn('docs', r.stderr)


if __name__ == '__main__':
    unittest.main()
