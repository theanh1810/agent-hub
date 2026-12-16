"""Tests for scripts/project.py and scripts/project_registry.py: the parent project, its symlinks and the registry that maps a physical repo path to its parent."""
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

SCRIPTS = Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import project as PR  # noqa: E402
import project_registry as REG  # noqa: E402


def make_repo(path, branch='main'):
    Path(path).mkdir(parents=True)
    subprocess.run(['git', 'init', '-q', '-b', branch, str(path)], check=True)
    return Path(path).resolve()


def read_project(parent):
    return json.loads((Path(parent) / '.agent-hub' / 'project.json').read_text(encoding='utf-8'))


class ProjectCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='project-')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / 'code'
        self.root.mkdir()
        self.config = self.base / 'config'
        env = mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(self.config)})
        env.start()
        self.addCleanup(env.stop)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = PR.main(list(argv))
            except SystemExit as e:
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def parent(self, name='shop'):
        return self.root / name


class InitTests(ProjectCase):
    def test_init_links_the_repo_and_leaves_it_where_it_was(self):
        repo = make_repo(self.base / 'src' / 'api')
        before = (repo.stat().st_ino, repo.stat().st_dev)
        code, _, err = self.run_cli('init', 'shop', '--repo', str(repo), '--root', str(self.root))
        self.assertEqual(code, 0, err)
        link = self.parent() / 'api'
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), str(repo))
        self.assertEqual((repo.stat().st_ino, repo.stat().st_dev), before)
        self.assertTrue(repo.is_dir() and (repo / '.git').exists())
        self.assertEqual(read_project(self.parent()),
                         {'name': 'shop', 'docs': 'required', 'repos': {'api': {'path': str(repo), 'base_branch': 'main'}}})
        self.assertEqual(REG.project_for(repo), str(self.parent()))

    def test_init_with_two_repos_and_a_base_branch_flag(self):
        a, b = make_repo(self.base / 'src' / 'api'), make_repo(self.base / 'src' / 'web', branch='trunk')
        code, _, err = self.run_cli('init', 'shop', '--repo', str(a), '--repo', str(b), '--root', str(self.root))
        self.assertEqual(code, 0, err)
        repos = read_project(self.parent())['repos']
        self.assertEqual((repos['api']['base_branch'], repos['web']['base_branch']), ('main', 'trunk'))
        code, _, err = self.run_cli('init', 'other', '--repo', str(a), '--base-branch', 'develop', '--root', str(self.root))
        self.assertEqual(code, 0, err)
        self.assertEqual(read_project(self.parent('other'))['repos']['api']['base_branch'], 'develop')

    def test_a_clash_exits_1_and_changes_nothing(self):
        a, b = make_repo(self.base / 'src' / 'api'), make_repo(self.base / 'src' / 'web')
        (self.parent() / 'web').mkdir(parents=True)   # a different entry already sits where the second link goes
        code, _, err = self.run_cli('init', 'shop', '--repo', str(a), '--repo', str(b), '--root', str(self.root))
        self.assertEqual(code, 1)
        self.assertIn('web', err)
        self.assertEqual(sorted(p.name for p in self.parent().iterdir()), ['web'])
        self.assertFalse((self.parent() / 'web').is_symlink())
        self.assertFalse(self.config.exists())
        self.assertTrue(a.is_dir() and b.is_dir())

    def test_a_link_to_another_target_is_a_clash(self):
        a, other = make_repo(self.base / 'src' / 'api'), make_repo(self.base / 'elsewhere' / 'api')
        self.parent().mkdir(parents=True)
        os.symlink(other, self.parent() / 'api')
        code, _, _ = self.run_cli('init', 'shop', '--repo', str(a), '--root', str(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(os.readlink(self.parent() / 'api'), str(other))
        self.assertFalse((self.parent() / '.agent-hub').exists())

    def test_an_existing_link_to_the_same_repo_is_accepted(self):
        a = make_repo(self.base / 'src' / 'api')
        self.parent().mkdir(parents=True)
        os.symlink(a, self.parent() / 'api')
        code, _, err = self.run_cli('init', 'shop', '--repo', str(a), '--root', str(self.root))
        self.assertEqual(code, 0, err)

    def test_a_folder_that_is_not_a_git_repo_is_refused(self):
        plain = self.base / 'src' / 'plain'
        plain.mkdir(parents=True)
        code, _, err = self.run_cli('init', 'shop', '--repo', str(plain), '--root', str(self.root))
        self.assertEqual(code, 1)
        self.assertIn('not a git repo', err)
        self.assertFalse(self.parent().exists())

    def test_init_over_an_existing_project_is_refused(self):
        a = make_repo(self.base / 'src' / 'api')
        self.assertEqual(self.run_cli('init', 'shop', '--repo', str(a), '--root', str(self.root))[0], 0)
        code, _, err = self.run_cli('init', 'shop', '--repo', str(a), '--root', str(self.root))
        self.assertEqual(code, 1)
        self.assertIn('add-repo', err)

    def test_two_repos_with_one_folder_name_are_refused(self):
        a, b = make_repo(self.base / 'one' / 'api'), make_repo(self.base / 'two' / 'api')
        code, _, err = self.run_cli('init', 'shop', '--repo', str(a), '--repo', str(b), '--root', str(self.root))
        self.assertEqual(code, 1)
        self.assertIn('api', err)
        self.assertFalse(self.parent().exists())

    def test_a_name_that_is_a_path_is_refused(self):
        a = make_repo(self.base / 'src' / 'api')
        code, _, _ = self.run_cli('init', '../escape', '--repo', str(a), '--root', str(self.root))
        self.assertEqual(code, 1)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_the_cli_runs_as_a_script(self):
        a = make_repo(self.base / 'src' / 'api')
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.config))
        r = subprocess.run([sys.executable, str(SCRIPTS / 'project.py'), 'init', 'shop', '--repo', str(a), '--root', str(self.root)],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.parent() / 'api').is_symlink())


class AddRepoTests(ProjectCase):
    def test_add_repo_adds_a_link_and_a_row(self):
        a, b = make_repo(self.base / 'src' / 'api'), make_repo(self.base / 'src' / 'web')
        self.run_cli('init', 'shop', '--repo', str(a), '--root', str(self.root))
        code, _, err = self.run_cli('add-repo', 'shop', '--repo', str(b), '--root', str(self.root))
        self.assertEqual(code, 0, err)
        self.assertEqual(os.readlink(self.parent() / 'web'), str(b))
        self.assertEqual(sorted(read_project(self.parent())['repos']), ['api', 'web'])
        self.assertEqual(REG.project_for(b), str(self.parent()))

    def test_add_repo_to_an_unknown_project_or_a_known_name_exits_1(self):
        a = make_repo(self.base / 'src' / 'api')
        self.assertEqual(self.run_cli('add-repo', 'shop', '--repo', str(a), '--root', str(self.root))[0], 1)
        self.run_cli('init', 'shop', '--repo', str(a), '--root', str(self.root))
        before = read_project(self.parent())
        self.assertEqual(self.run_cli('add-repo', 'shop', '--repo', str(a), '--root', str(self.root))[0], 1)
        self.assertEqual(read_project(self.parent()), before)


class RegistryTests(ProjectCase):
    def project(self, repo, name='shop'):
        parent = self.parent(name)
        (parent / '.agent-hub').mkdir(parents=True)
        os.symlink(repo, parent / Path(repo).name)
        data = {'name': name, 'docs': 'required', 'repos': {Path(repo).name: {'path': str(repo), 'base_branch': 'main'}}}
        (parent / '.agent-hub' / 'project.json').write_text(json.dumps(data), encoding='utf-8')
        return parent

    def test_a_path_inside_the_parent_finds_it_without_the_registry(self):
        repo = make_repo(self.base / 'src' / 'api')
        parent = self.project(repo)
        self.assertEqual(REG.project_for(parent / 'api' / 'src'), str(parent))
        self.assertEqual(REG.project_for(parent), str(parent))

    def test_a_physical_repo_path_finds_the_parent_through_the_registry(self):
        repo = make_repo(self.base / 'src' / 'api')
        parent = self.project(repo)
        self.assertIsNone(REG.project_for(repo / 'sub'))   # not registered yet
        REG.register(parent)
        self.assertEqual(REG.project_for(repo), str(parent))
        self.assertEqual(REG.project_for(repo / 'sub' / 'deeper'), str(parent))

    def test_a_sibling_with_a_longer_name_is_not_inside_the_repo(self):
        repo = make_repo(self.base / 'src' / 'api')
        REG.register(self.project(repo))
        self.assertIsNone(REG.project_for(self.base / 'src' / 'api-2' / 'x'))

    def test_outside_every_project_gives_none(self):
        self.assertIsNone(REG.project_for(self.base))
        repo = make_repo(self.base / 'src' / 'api')
        REG.register(self.project(repo))
        self.assertIsNone(REG.project_for(self.base / 'src'))

    def test_register_twice_keeps_one_entry_and_a_corrupt_registry_reads_as_empty(self):
        repo = make_repo(self.base / 'src' / 'api')
        parent = self.project(repo)
        REG.register(parent)
        REG.register(parent)
        self.assertEqual(json.loads(REG.registry_file().read_text(encoding='utf-8')), {'parents': [str(parent)]})
        REG.registry_file().write_text('{not json', encoding='utf-8')
        self.assertIsNone(REG.project_for(repo))

    def test_a_parent_whose_project_json_vanished_is_skipped(self):
        repo = make_repo(self.base / 'src' / 'api')
        parent = self.project(repo)
        REG.register(parent)
        (parent / '.agent-hub' / 'project.json').unlink()
        self.assertIsNone(REG.project_for(repo))


if __name__ == '__main__':
    unittest.main()
