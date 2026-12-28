"""Tests for where documents go: a registered hub, a repo that keeps its own documents, an undecided repo, and their worktrees."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub'
sys.path.insert(0, str(PLUGIN / 'scripts'))
sys.path.insert(0, str(PLUGIN / 'hooks'))
import docs_check  # noqa: E402
import docs_gate  # noqa: E402
import plan_paths as PP  # noqa: E402
import project as PR  # noqa: E402
import project_registry as REG  # noqa: E402


with tempfile.TemporaryDirectory() as _probe_dir:
    Path(_probe_dir, 'probe').touch()
    IGNORES_CASE = os.path.exists(os.path.join(_probe_dir, 'PROBE'))   # decides which behaviour a test asserts


def git(cwd, *args):
    subprocess.run(['git', '-C', str(cwd), '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false', *args],
                   check=True, capture_output=True)


def make_repo(path):
    path.mkdir(parents=True)
    git(path, 'init', '-q', '-b', 'main')
    git(path, 'commit', '-q', '--allow-empty', '-m', 'x')
    return path


def add_worktree(repo, path):
    git(repo, 'worktree', 'add', '-q', '--detach', str(path))
    return path


class RegistryCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='registry-')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.code = self.base / 'code'
        self.code.mkdir()
        env = mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(self.base / 'config'), 'CODE_ROOT': str(self.code)})
        env.start()
        self.addCleanup(env.stop)

    def hub(self, *repos):
        hub = self.code / 'shop'
        (hub / '.agent-hub').mkdir(parents=True)
        data = {'name': 'shop', 'repos': {r.name: {'path': str(r), 'base_branch': 'main'} for r in repos}}
        (hub / REG.PROJECT_FILE).write_text(json.dumps(data), encoding='utf-8')
        REG.register(hub)
        return str(hub)


class HubTests(RegistryCase):
    def test_registered_hub_wins_from_repo_and_worktrees(self):
        api, web = make_repo(self.code / 'api'), make_repo(self.code / 'web')
        (self.code / 'openspec').mkdir()
        (api / 'openspec').mkdir()
        hub = self.hub(api, web)
        sibling = add_worktree(api, self.code / 'api-bundle')
        outside = add_worktree(web, self.base / 'tmp' / 'web-wt')
        (outside / 'src').mkdir()
        for start in (api, web, sibling, outside, outside / 'src'):
            with self.subTest(start=start.name):
                self.assertEqual(PP.artifact_root(start), hub)
                self.assertEqual(PP.workspace_root(start), hub)

    def test_the_hub_is_found_without_starting_a_process(self):
        api = make_repo(self.code / 'api')
        hub = self.hub(api)
        worktree = add_worktree(api, self.base / 'api-wt')
        with mock.patch.object(subprocess, 'Popen', side_effect=AssertionError('a process was started')):
            self.assertEqual(PP.artifact_root(worktree), hub)


class UnregisteredTests(RegistryCase):
    def test_unregistered_repo_is_undecided(self):
        repo = make_repo(self.code / 'api')
        (repo / 'src').mkdir()
        (repo / 'docs').mkdir()   # technical docs are not a document set
        away = make_repo(self.base / 'away' / 'tool')
        for start in (repo, repo / 'src', add_worktree(repo, self.code / 'api-bundle'), away):
            with self.subTest(start=start.name):
                self.assertEqual(PP.artifact_root(start), PP.UNDECIDED)

    def test_a_repo_with_documents_keeps_its_root(self):
        for name, kept in (('a', 'openspec'), ('b', 'docs/ba'), ('c', '.agent-hub/docs')):
            with self.subTest(kept=kept):
                repo = make_repo(self.code / name)
                (repo / kept).mkdir(parents=True)
                self.assertEqual(PP.artifact_root(repo), str(repo))

    def test_a_repo_inside_a_product_folder_keeps_the_product_root(self):
        repo = make_repo(self.code / 'mall' / 'api')
        self.assertEqual(PP.artifact_root(repo), str(self.code / 'mall'))

    def test_a_home_under_git_does_not_make_every_folder_a_repo(self):
        git(self.base, 'init', '-q')
        (self.code / 'notes').mkdir()
        self.assertEqual(PP.artifact_root(self.code / 'notes'), str(self.code / 'notes'))

    def test_existing_absolute_docs_dir_still_works(self):
        repo = make_repo(self.code / 'api')
        docs_dir = str(self.base / 'elsewhere' / 'docs' / 'ba' / 'demo')
        brief = {'subagent_type': 'agent-hub:brainstorm', 'prompt': f'lane: L2\ndocs_dir: {docs_dir}\n'}
        with mock.patch.object(docs_check, 'check_docs', return_value=[]) as checked:
            self.assertIsNone(docs_gate.decide_agent(brief, str(repo)))
        self.assertEqual(checked.call_args.args[:2], (self.base / 'elsewhere', 'demo'))


class OwnRepoTests(RegistryCase):
    def test_own_repo_keeps_documents(self):
        repo = make_repo(self.code / 'api')
        worktree = add_worktree(repo, self.code / 'api-bundle')
        REG.remember_own(worktree)
        for start in (repo, worktree):
            with self.subTest(start=start.name):
                self.assertEqual(PP.artifact_root(start), str(repo))

    def test_registering_a_hub_and_remembering_a_repo_keep_each_other(self):
        api, tool = make_repo(self.code / 'api'), make_repo(self.code / 'tool')
        REG.remember_own(tool)
        hub = self.hub(api)
        REG.remember_own(tool)
        self.assertEqual((REG.parents(), REG.own_repos()), ([hub], [str(tool)]))

    def test_only_a_git_repo_can_be_remembered(self):
        with self.assertRaisesRegex(ValueError, 'not a git repo'):
            REG.remember_own(self.code)


class LetterCaseTests(RegistryCase):
    def test_entries_written_in_another_case_follow_the_file_system(self):
        repo = make_repo(self.base / 'src' / 'api')
        hub = Path(self.hub(repo))
        wrong = {'name': 'shop', 'repos': {'api': {'path': str(repo.with_name('API')), 'base_branch': 'main'}}}
        (hub / REG.PROJECT_FILE).write_text(json.dumps(wrong), encoding='utf-8')
        REG.registry_file().write_text(json.dumps({'parents': [str(hub.with_name('SHOP'))]}), encoding='utf-8')
        if IGNORES_CASE:
            self.assertEqual(REG.project_for(repo), str(hub))
            with self.assertRaisesRegex(PR.Refused, 'belongs to the project'):
                PR.own(str(repo))
            self.assertEqual(REG.own_repos(), [])
        else:
            self.assertIsNone(REG.project_for(repo))
            with contextlib.redirect_stdout(io.StringIO()):
                PR.own(str(repo))
            self.assertEqual(REG.own_repos(), [str(repo)])

    def test_documents_below_the_root_are_found_from_a_folder_typed_in_another_case(self):
        repo = make_repo(self.code / 'api')
        REG.remember_own(repo)
        manifest = repo / 'sub' / '.agent-hub' / 'docs' / 'demo' / 'docs.yaml'
        manifest.parent.mkdir(parents=True)
        manifest.write_text('', encoding='utf-8')
        typed = str(repo.with_name('API') / 'sub')
        root = PP.artifact_root(typed)
        placed = docs_gate.place_docs(typed, root, 'docs/ba/demo')[0]
        self.assertEqual(placed, os.path.join(str(repo / 'sub') if IGNORES_CASE else root, 'docs/ba/demo'))

    def test_spelled_takes_the_names_from_disk_and_follows_no_link(self):
        folder = self.base / 'src' / 'api'
        folder.mkdir(parents=True)
        os.symlink(folder, self.base / 'link')
        for typed, on_disk in ((self.base / 'SRC' / 'API', folder),
                               (self.base / 'SRC' / 'Missing' / 'API', self.base / 'src' / 'Missing' / 'API'),
                               (self.base / 'LINK', self.base / 'link')):
            with self.subTest(typed=typed.name):
                self.assertEqual(REG.spelled(str(typed)), str(on_disk if IGNORES_CASE else typed))


if __name__ == '__main__':
    unittest.main()
