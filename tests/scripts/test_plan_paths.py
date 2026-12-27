"""Tests for scripts/plan_paths.py and scripts/plan-locate.py: the location constants and the change-folder lookup."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import plan_paths as PP  # noqa: E402
import project_registry as REG  # noqa: E402
spec = importlib.util.spec_from_file_location('plan_locate', SCRIPTS / 'plan-locate.py')
PL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PL)   # a hyphenated file name: loaded by path


def put(root, rel, text='x\n'):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding='utf-8')
    return p


class RootCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='plan-paths-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()


class ConstantTests(unittest.TestCase):
    def test_the_location_constants(self):
        self.assertEqual((PP.CHANGES_DIR, PP.LIVE_SPECS_DIR, PP.DEBT_FILE, PP.GLOSSARY_FILE),
                         ('openspec/changes', 'openspec/specs', 'openspec/_debt.md', 'openspec/glossary.md'))
        self.assertEqual(PP.SCOPE_FILE, 'openspec/scope.md')
        self.assertEqual((PP.TASKS, PP.PLAN_VI, PP.APPROVAL, PP.ERRORS, PP.QUESTIONS, PP.REVIEWS_DIR),
                         ('tasks.md', 'plan.vi.md', 'approval.md', 'errors.yaml', 'questions.md', 'reviews'))


class ChangeDirTests(RootCase):
    def test_active_archive_and_dated_archive_resolve(self):
        for rel, cid in (('openspec/changes/n1', 'n1'), ('openspec/changes/archive/n2', 'n2'), ('openspec/changes/archive/2026-01-02-n3', 'n3')):
            with self.subTest(rel=rel):
                put(self.root, f'{rel}/tasks.md')
                self.assertEqual(PP.change_dir(self.root, cid), self.root / rel)

    def test_unknown_id_is_none_two_folders_and_bad_id_raise(self):
        self.assertIsNone(PP.change_dir(self.root, 'absent'))
        put(self.root, 'openspec/changes/n5/tasks.md')
        put(self.root, 'openspec/changes/archive/n5/tasks.md')
        with self.assertRaisesRegex(ValueError, r'^n5: expected one change folder, found 2: '):
            PP.change_dir(self.root, 'n5')
        with self.assertRaisesRegex(ValueError, 'lowercase kebab-case'):
            PP.change_dir(self.root, 'Bad_ID')

    def test_workspace_root_and_live_specs(self):
        folder = put(self.root, 'openspec/changes/w1/tasks.md').parent
        self.assertEqual(Path(PP.workspace_root(folder)), self.root)
        self.assertEqual(PP.live_specs(folder), self.root / 'openspec/specs')
        with self.assertRaises(ValueError):
            PP.workspace_root('/')

    def test_ephemeral_dir_is_not_created(self):
        self.assertEqual(PP.ephemeral_dir(self.root, 'demo'), self.root / '.cm-tmp' / 'demo')
        self.assertFalse((self.root / '.cm-tmp').exists())


class LocateTests(RootCase):
    def test_locate_reports_the_change_files(self):
        put(self.root, 'openspec/changes/p1/tasks.md')
        got = PL.locate(self.root, 'p1')
        self.assertEqual((got['plan_id'], got['tasks_ref'], got['plan_vi_ref'], got['archived']),
                         ('p1', str(self.root / 'openspec/changes/p1/tasks.md'), str(self.root / 'openspec/changes/p1/plan.vi.md'), False))
        put(self.root, 'openspec/changes/archive/p2/tasks.md')
        self.assertTrue(PL.locate(self.root, 'p2')['archived'])

    def test_a_workspace_path_named_archive_does_not_archive_a_live_change(self):
        shop = self.root / 'archive' / 'shop'
        put(shop, 'openspec/changes/live-one/tasks.md')
        put(shop, 'openspec/changes/archive/done-one/tasks.md')
        self.assertFalse(PL.locate(shop, 'live-one')['archived'])
        self.assertTrue(PL.locate(shop, 'done-one')['archived'])

    def test_a_folder_without_tasks_md_and_an_unknown_id_raise(self):
        put(self.root, 'openspec/changes/p3/proposal.md')
        for cid in ('p3', 'zzz'):
            with self.assertRaisesRegex(ValueError, 'expected one change folder with tasks.md'):
                PL.locate(self.root, cid)

    def test_cli_prints_json_and_exits_1_with_the_error_on_stderr(self):
        put(self.root, 'openspec/changes/c1/tasks.md')
        run = lambda cid: subprocess.run([sys.executable, str(SCRIPTS / 'plan-locate.py'), '--workspace', str(self.root), cid], capture_output=True, text=True)
        ok = run('c1')
        self.assertEqual((ok.returncode, json.loads(ok.stdout)['plan_id']), (0, 'c1'))
        bad = run('nope')
        self.assertEqual(bad.returncode, 1)
        self.assertTrue(bad.stderr.startswith('plan-locate: nope: expected one change folder'))


class WorkspaceRootTests(RootCase):
    def test_without_a_project_the_nearest_openspec_folder_wins_and_none_raises(self):
        put(self.root, 'openspec/changes/c1/tasks.md')
        self.assertEqual(PP.workspace_root(self.root / 'openspec' / 'changes' / 'c1'), str(self.root))
        self.assertEqual(PP.workspace_root(self.root / 'openspec'), str(self.root))
        self.assertEqual(PP.workspace_root(self.root / 'openspec' / 'nope' / 'deeper'), str(self.root))
        with tempfile.TemporaryDirectory(prefix='plan-paths-none-') as bare, self.assertRaisesRegex(ValueError, 'is not inside an openspec/ workspace'):
            PP.workspace_root(Path(bare) / 'elsewhere')

    def test_a_repo_with_its_own_openspec_stays_its_own_root_when_no_project_lists_it(self):
        repo = self.root / 'repo'
        put(repo, 'openspec/changes/c1/tasks.md')
        put(self.root, 'openspec/specs/a/spec.md')
        with mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(self.root / 'config')}):
            self.assertEqual(PP.workspace_root(repo / 'openspec' / 'changes' / 'c1'), str(repo))
            self.assertEqual(PP.live_specs(repo / 'openspec' / 'changes' / 'c1'), repo / 'openspec' / 'specs')


class ArtifactRootTests(RootCase):
    def setUp(self):
        super().setUp()
        self.code = self.root / 'code'
        (self.code / 'openspec').mkdir(parents=True)
        env = mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(self.root / 'config'), 'CODE_ROOT': str(self.code)})
        env.start()
        self.addCleanup(env.stop)

    def test_under_code_root_it_is_one_segment_below_never_code_root(self):
        deep = self.code / 'app' / 'repo' / 'src'
        put(deep, 'openspec/changes/c1/tasks.md')
        self.assertEqual(PP.artifact_root(deep), str(self.code / 'app'))
        self.assertEqual(PP.artifact_root(self.code / 'app'), str(self.code / 'app'))

    def test_a_project_parent_wins(self):
        put(self.code, 'app/repo/.agent-hub/project.json', '{}')
        self.assertEqual(PP.artifact_root(self.code / 'app' / 'repo' / 'src'), str(self.code / 'app' / 'repo'))

    def test_outside_code_root_the_openspec_folder_wins_else_the_path_itself(self):
        put(self.root, 'elsewhere/openspec/changes/c1/tasks.md')
        self.assertEqual(PP.artifact_root(self.root / 'elsewhere' / 'sub'), str(self.root / 'elsewhere'))
        self.assertEqual(PP.artifact_root(self.root / 'bare'), str(self.root / 'bare'))


class ProjectWorkspaceRootTests(RootCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(self.root / 'config')})
        env.start()
        self.addCleanup(env.stop)
        self.repo = self.root / 'src' / 'api'
        self.repo.mkdir(parents=True)
        self.parent = self.root / 'code' / 'shop'
        (self.parent / '.agent-hub').mkdir(parents=True)
        os.symlink(self.repo, self.parent / 'api')
        data = {'name': 'shop', 'docs': 'required', 'repos': {'api': {'path': str(self.repo), 'base_branch': 'main'}}}
        (self.parent / '.agent-hub' / 'project.json').write_text(json.dumps(data), encoding='utf-8')
        REG.register(self.parent)

    def test_a_physical_repo_path_maps_to_the_parent_that_holds_openspec(self):
        put(self.parent, 'openspec/changes/c1/tasks.md')
        change = self.repo / 'openspec' / 'changes' / 'c1'
        self.assertEqual(PP.workspace_root(change), str(self.parent))
        self.assertEqual(PP.workspace_root(self.repo), str(self.parent))
        self.assertEqual(PP.live_specs(change), self.parent / 'openspec' / 'specs')

    def test_the_logical_path_through_the_link_maps_to_the_parent_too(self):
        put(self.parent, 'openspec/changes/c1/tasks.md')
        self.assertEqual(PP.workspace_root(self.parent / 'api' / 'openspec' / 'changes' / 'c1'), str(self.parent))

    def test_a_repo_with_its_own_openspec_loses_to_the_parent_that_has_one(self):
        put(self.parent, 'openspec/changes/c1/tasks.md')
        put(self.repo, 'openspec/changes/c2/tasks.md')
        self.assertEqual(PP.workspace_root(self.repo / 'openspec' / 'changes' / 'c2'), str(self.parent))

    def test_a_parent_without_openspec_falls_back_to_the_walk_up(self):
        put(self.repo, 'openspec/changes/c2/tasks.md')
        self.assertEqual(PP.workspace_root(self.repo / 'openspec' / 'changes' / 'c2'), str(self.repo))

    def test_a_path_outside_every_project_is_unchanged(self):
        other = self.root / 'other'
        put(other, 'openspec/changes/c3/tasks.md')
        self.assertEqual(PP.workspace_root(other / 'openspec' / 'changes' / 'c3'), str(other))


if __name__ == '__main__':
    unittest.main()
