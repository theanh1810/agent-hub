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


with tempfile.TemporaryDirectory() as _probe_dir:
    Path(_probe_dir, 'probe').touch()
    IGNORES_CASE = os.path.exists(os.path.join(_probe_dir, 'PROBE'))   # decides which behaviour a test asserts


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
        c = make_repo(self.base / 'src' / 'cli')
        code, _, err = self.run_cli('init', 'other', '--repo', str(c), '--base-branch', 'develop', '--root', str(self.root))
        self.assertEqual(code, 0, err)
        self.assertEqual(read_project(self.parent('other'))['repos']['cli']['base_branch'], 'develop')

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


class HubFoldersTests(ProjectCase):
    def test_init_creates_openspec_and_docs(self):
        a = make_repo(self.base / 'src' / 'api')
        code, _, err = self.run_cli('init', 'shop', '--repo', str(a), '--root', str(self.root))
        self.assertEqual(code, 0, err)
        self.assertTrue((self.parent() / 'openspec').is_dir() and (self.parent() / 'docs').is_dir())
        self.assertFalse((self.parent() / 'AGENTS.md').exists())
        self.assertFalse((a / 'CLAUDE.local.md').exists())

    def test_a_file_where_a_hub_folder_goes_is_refused(self):
        a = make_repo(self.base / 'src' / 'api')
        self.parent().mkdir(parents=True)
        (self.parent() / 'docs').write_text('mine', encoding='utf-8')
        code, _, err = self.run_cli('init', 'shop', '--repo', str(a), '--root', str(self.root))
        self.assertEqual(code, 1)
        self.assertIn(str(self.parent() / 'docs'), err)
        self.assertEqual([p.name for p in self.parent().iterdir()], ['docs'])
        self.assertFalse(self.config.exists())

    def test_init_accepts_physical_child(self):
        repo = make_repo(self.parent() / 'api')
        (self.parent() / 'docs').mkdir()
        (self.parent() / 'docs' / 'kept.md').write_text('kept', encoding='utf-8')
        before = repo.stat().st_ino
        code, _, err = self.run_cli('init', 'shop', '--repo', str(repo), '--root', str(self.root))
        self.assertEqual(code, 0, err)
        self.assertFalse(repo.is_symlink())
        self.assertEqual(repo.stat().st_ino, before)
        self.assertEqual((self.parent() / 'docs' / 'kept.md').read_text(encoding='utf-8'), 'kept')
        self.assertEqual(read_project(self.parent())['repos']['api']['path'], str(repo))


class ScaffoldTests(ProjectCase):
    def init(self, *repos, flags=('--scaffold',)):
        args = [arg for repo in repos for arg in ('--repo', str(repo))]
        return self.run_cli('init', 'shop', *args, '--root', str(self.root), *flags)

    def test_scaffold_writes_the_pair_with_one_row_per_repo(self):
        a, b = make_repo(self.base / 'src' / 'api'), make_repo(self.base / 'src' / 'web')
        code, _, err = self.init(a, b)
        self.assertEqual(code, 0, err)
        claude = self.parent() / 'CLAUDE.md'
        self.assertEqual(os.readlink(claude), 'AGENTS.md')
        text = (self.parent() / 'AGENTS.md').read_text(encoding='utf-8')
        self.assertEqual(claude.read_text(encoding='utf-8'), text)
        self.assertIn('# shop\n', text)
        self.assertIn('| `api` |', text)
        self.assertIn('| `web` |', text)
        self.assertIn('Read `<repo>/AGENTS.md` first', text)
        self.assertNotIn('{', text)
        self.assertLessEqual(len(text.splitlines()), 60)

    def test_scaffold_never_overwrites(self):
        a = make_repo(self.base / 'src' / 'api')
        for name in ('AGENTS.md', 'CLAUDE.md'):
            with self.subTest(name=name):
                self.parent().mkdir(parents=True, exist_ok=True)
                mine = self.parent() / name
                mine.write_text('mine', encoding='utf-8')
                code, _, err = self.init(a)
                self.assertEqual(code, 1)
                self.assertIn(str(mine), err)
                self.assertEqual(mine.read_text(encoding='utf-8'), 'mine')
                self.assertEqual([p.name for p in self.parent().iterdir()], [name])
                self.assertFalse(self.config.exists())
                mine.unlink()

    def test_add_repo_scaffolds_an_existing_project_with_every_repo(self):
        a, b = make_repo(self.base / 'src' / 'api'), make_repo(self.base / 'src' / 'web')
        self.assertEqual(self.init(a, flags=())[0], 0)
        code, _, err = self.run_cli('add-repo', 'shop', '--repo', str(b), '--root', str(self.root), '--scaffold', '--bridge')
        self.assertEqual(code, 0, err)
        text = (self.parent() / 'AGENTS.md').read_text(encoding='utf-8')
        self.assertTrue('| `api` |' in text and '| `web` |' in text)
        self.assertTrue((a / 'CLAUDE.local.md').is_symlink() and (b / 'CLAUDE.local.md').is_symlink())


class BridgeTests(ProjectCase):
    def init(self, repo, *flags):
        return self.run_cli('init', 'shop', '--repo', str(repo), '--root', str(self.root), *flags)

    def status(self, repo):
        return subprocess.run(['git', '-C', str(repo), 'status', '--porcelain'], capture_output=True, text=True, check=True).stdout

    def commit(self, repo, *args):
        subprocess.run(['git', '-C', str(repo), '-c', 'user.name=t', '-c', 'user.email=t@t', *args], check=True, capture_output=True)

    def hub_text(self):
        self.parent().mkdir(parents=True, exist_ok=True)
        (self.parent() / 'AGENTS.md').write_text('hub rules', encoding='utf-8')

    def test_bridge_is_untracked(self):
        repo = make_repo(self.base / 'src' / 'api')
        exclude = repo / '.git' / 'info' / 'exclude'
        exclude.parent.mkdir(exist_ok=True)
        exclude.write_text('*.log', encoding='utf-8')   # no final newline
        code, _, err = self.init(repo, '--scaffold', '--bridge')
        self.assertEqual(code, 0, err)
        bridge = repo / 'CLAUDE.local.md'
        self.assertEqual(os.readlink(bridge), str(self.parent() / 'AGENTS.md'))
        self.assertEqual(exclude.read_text(encoding='utf-8'), '*.log\n/CLAUDE.local.md\n')
        self.assertEqual(self.status(repo), '')

    def test_bridge_from_a_worktree_goes_to_the_main_checkout(self):
        repo = make_repo(self.base / 'src' / 'api')
        self.commit(repo, 'commit', '--allow-empty', '-m', 'one')
        tree = self.base / 'src' / 'api-wt'
        self.commit(repo, 'worktree', 'add', '-q', '-b', 'side', str(tree))
        self.hub_text()
        code, _, err = self.init(tree, '--bridge')
        self.assertEqual(code, 0, err)
        self.assertTrue((repo / 'CLAUDE.local.md').is_symlink())
        self.assertFalse(os.path.lexists(tree / 'CLAUDE.local.md'))
        self.assertEqual(self.status(repo), '')

    def test_an_existing_bridge_file_is_never_overwritten(self):
        a, b = make_repo(self.base / 'src' / 'api'), make_repo(self.base / 'src' / 'web')
        (b / 'CLAUDE.local.md').write_text('mine', encoding='utf-8')
        code, _, err = self.run_cli('init', 'shop', '--repo', str(a), '--repo', str(b), '--root', str(self.root), '--scaffold', '--bridge')
        self.assertEqual(code, 1)
        self.assertIn(str(b / 'CLAUDE.local.md'), err)
        self.assertEqual((b / 'CLAUDE.local.md').read_text(encoding='utf-8'), 'mine')
        self.assertFalse(os.path.lexists(a / 'CLAUDE.local.md'))
        self.assertFalse(self.parent().exists())
        self.assertFalse(self.config.exists())

    def test_a_tracked_bridge_name_is_refused_even_when_deleted(self):
        repo = make_repo(self.base / 'src' / 'api')
        (repo / 'CLAUDE.local.md').write_text('team', encoding='utf-8')
        self.commit(repo, 'add', 'CLAUDE.local.md')
        self.commit(repo, 'commit', '-m', 'one')
        (repo / 'CLAUDE.local.md').unlink()
        code, _, err = self.init(repo, '--scaffold', '--bridge')
        self.assertEqual(code, 1)
        self.assertIn('tracked', err)
        self.assertFalse(os.path.lexists(repo / 'CLAUDE.local.md'))

    def test_a_bridge_already_pointing_at_the_hub_is_kept(self):
        repo = make_repo(self.base / 'src' / 'api')
        self.hub_text()
        os.symlink(self.parent() / 'AGENTS.md', repo / 'CLAUDE.local.md')
        code, _, err = self.init(repo, '--bridge')
        self.assertEqual(code, 0, err)
        self.assertEqual(self.status(repo), '')

    def test_bridge_without_a_hub_agents_file_is_refused(self):
        repo = make_repo(self.base / 'src' / 'api')
        code, _, err = self.init(repo, '--bridge')
        self.assertEqual(code, 1)
        self.assertIn('--scaffold', err)
        self.assertFalse(os.path.lexists(repo / 'CLAUDE.local.md'))
        self.assertFalse(self.parent().exists())

    def test_a_physical_child_needs_no_bridge(self):
        repo = make_repo(self.parent() / 'api')
        code, out, err = self.init(repo, '--scaffold', '--bridge')
        self.assertEqual(code, 0, err)
        self.assertFalse(os.path.lexists(repo / 'CLAUDE.local.md'))
        self.assertIn('no bridge', out)


class OwnTests(ProjectCase):
    def test_own_records_the_main_checkout(self):
        repo = make_repo(self.base / 'src' / 'api')
        (repo / 'sub').mkdir()
        code, out, err = self.run_cli('own', str(repo / 'sub'))
        self.assertEqual(code, 0, err)
        self.assertEqual(REG.own_repos(), [str(repo)])
        self.assertIn(str(repo), out)

    def test_own_outside_a_git_repo_is_refused(self):
        code, _, err = self.run_cli('own', str(self.base))
        self.assertEqual(code, 1)
        self.assertIn('not a git repo', err)
        self.assertFalse(self.config.exists())


def snapshot(folder):
    """-> every entry below folder with the bytes of its files, links not followed"""
    found = {}
    for top, dirs, files in os.walk(folder):
        for name in dirs + files:
            path = Path(top) / name
            found[str(path)] = path.read_bytes() if path.is_file() and not path.is_symlink() else None
    return found


class UnreadableFileTests(ProjectCase):
    def refused(self, path, *argv):
        hub_before, config_before = snapshot(self.root), snapshot(self.config)
        code, _, err = self.run_cli(*argv)
        self.assertEqual(code, 1, err)
        self.assertIn(str(path), err)
        self.assertEqual((snapshot(self.root), snapshot(self.config)), (hub_before, config_before))

    def test_a_broken_project_json_is_never_overwritten(self):
        a, b = make_repo(self.base / 'src' / 'api'), make_repo(self.base / 'src' / 'web')
        self.assertEqual(self.run_cli('init', 'shop', '--repo', str(a), '--root', str(self.root))[0], 0)
        project = self.parent() / '.agent-hub' / 'project.json'
        for text in ('{"name": "shop",}', '[]', '{"repos": []}', '{"repos": {"api": {}}}'):
            project.write_text(text, encoding='utf-8')
            for cmd in ('init', 'add-repo'):
                with self.subTest(text=text, cmd=cmd):
                    path = project if cmd == 'add-repo' or not text.startswith('{"repos"') else self.parent()
                    self.refused(path, cmd, 'shop', '--repo', str(b), '--root', str(self.root))

    def test_a_broken_registry_is_never_overwritten(self):
        repo = make_repo(self.base / 'src' / 'api')
        REG.registry_file().parent.mkdir(parents=True)
        for text in ('{"own": [],}', '"text"', '{"parents": "x", "own": "x"}'):
            REG.registry_file().write_text(text, encoding='utf-8')
            for argv in (('own', str(repo)), ('init', 'shop', '--repo', str(repo), '--root', str(self.root))):
                with self.subTest(text=text, cmd=argv[0]):
                    self.refused(REG.registry_file(), *argv)
        self.assertFalse(self.parent().exists())

    def test_a_file_named_agent_hub_is_refused_before_the_first_write(self):
        repo = make_repo(self.base / 'src' / 'api')
        self.parent().mkdir(parents=True)
        (self.parent() / '.agent-hub').write_text('mine', encoding='utf-8')
        self.refused(self.parent() / '.agent-hub', 'init', 'shop', '--repo', str(repo), '--root', str(self.root))


class RepoPlacementTests(ProjectCase):
    def test_a_worktree_is_recorded_as_its_main_checkout(self):
        repo = make_repo(self.base / 'src' / 'api')
        subprocess.run(['git', '-C', str(repo), '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '--allow-empty', '-m', 'one'],
                       check=True)
        tree = self.base / 'src' / 'api-wt'
        subprocess.run(['git', '-C', str(repo), 'worktree', 'add', '-q', '-b', 'side', str(tree)], check=True)
        code, _, err = self.run_cli('init', 'shop', '--repo', str(tree), '--root', str(self.root))
        self.assertEqual(code, 0, err)
        self.assertEqual(read_project(self.parent())['repos'], {'api': {'path': str(repo), 'base_branch': 'main'}})

    def test_a_project_folder_inside_the_repo_is_refused(self):
        repo = make_repo(self.root / 'shop')
        for name, root in (('shop', self.root), ('hub', repo)):
            with self.subTest(name=name):
                before = snapshot(repo)
                code, _, err = self.run_cli('init', name, '--repo', str(repo), '--root', str(root))
                self.assertEqual(code, 1, err)
                self.assertIn('project own', err)
                self.assertEqual(snapshot(repo), before)
                self.assertFalse(self.config.exists())

    def test_a_repo_of_another_project_is_refused(self):
        repo = make_repo(self.base / 'src' / 'api')
        self.assertEqual(self.run_cli('init', 'shop', '--repo', str(repo), '--root', str(self.root))[0], 0)
        code, _, err = self.run_cli('init', 'other', '--repo', str(repo), '--root', str(self.root))
        self.assertEqual(code, 1)
        self.assertIn(str(self.parent()), err)
        self.assertFalse(self.parent('other').exists())

    def test_own_of_a_project_repo_is_refused(self):
        repo = make_repo(self.base / 'src' / 'api')
        self.assertEqual(self.run_cli('init', 'shop', '--repo', str(repo), '--root', str(self.root))[0], 0)
        code, _, err = self.run_cli('own', str(repo))
        self.assertEqual(code, 1)
        self.assertIn(str(self.parent()), err)
        self.assertEqual(REG.own_repos(), [])


class LetterCaseTests(ProjectCase):
    def test_a_project_name_differing_only_in_case_from_the_repo_folder_follows_the_file_system(self):
        repo = make_repo(self.root / 'acme')
        before = snapshot(repo)
        code, _, err = self.run_cli('init', 'Acme', '--repo', str(repo), '--scaffold', '--root', str(self.root))
        if IGNORES_CASE:
            self.assertEqual(code, 1, err)
            self.assertIn('inside the repo', err)
            self.assertFalse(self.config.exists())
        else:
            self.assertEqual(code, 0, err)
            self.assertEqual(read_project(self.root / 'Acme')['repos']['acme']['path'], str(repo))
        self.assertEqual(snapshot(repo), before)

    def test_a_repo_typed_in_another_case_is_recorded_as_spelled_on_disk(self):
        repo = make_repo(self.base / 'src' / 'x1')
        code, _, err = self.run_cli('init', 'shop', '--repo', str(repo.with_name('X1')), '--root', str(self.root))
        if IGNORES_CASE:
            self.assertEqual(code, 0, err)
            self.assertEqual(read_project(self.parent())['repos'], {'x1': {'path': str(repo), 'base_branch': 'main'}})
            self.assertEqual(REG.project_for(repo), str(self.parent()))
        else:
            self.assertEqual(code, 1)
            self.assertIn('not a git repo', err)
            self.assertFalse(self.parent().exists())
            self.assertFalse(self.config.exists())


class AddRepoWithoutRepoTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.repo = make_repo(self.base / 'src' / 'api')
        self.assertEqual(self.run_cli('init', 'shop', '--repo', str(self.repo), '--root', str(self.root))[0], 0)

    def test_scaffold_and_bridge_need_no_repo(self):
        code, _, err = self.run_cli('add-repo', 'shop', '--root', str(self.root), '--scaffold')
        self.assertEqual(code, 0, err)
        self.assertIn('| `api` |', (self.parent() / 'AGENTS.md').read_text(encoding='utf-8'))
        code, _, err = self.run_cli('add-repo', 'shop', '--root', str(self.root), '--bridge')
        self.assertEqual(code, 0, err)
        self.assertTrue((self.repo / 'CLAUDE.local.md').is_symlink())

    def test_nothing_to_do_exits_2(self):
        code, _, err = self.run_cli('add-repo', 'shop', '--root', str(self.root))
        self.assertEqual(code, 2)
        self.assertIn('--scaffold', err)

    def test_a_new_repo_names_the_rows_to_add_and_leaves_the_hub_text(self):
        (self.parent() / 'AGENTS.md').write_text('mine', encoding='utf-8')
        web = make_repo(self.base / 'src' / 'web')
        code, out, err = self.run_cli('add-repo', 'shop', '--repo', str(web), '--root', str(self.root))
        self.assertEqual(code, 0, err)
        rows = [line for line in out.splitlines() if str(self.parent() / 'AGENTS.md') in line]
        self.assertEqual(len(rows), 1, out)
        self.assertIn('`web`', rows[0])
        self.assertEqual((self.parent() / 'AGENTS.md').read_text(encoding='utf-8'), 'mine')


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
