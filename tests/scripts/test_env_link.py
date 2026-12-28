"""Tests for plugins/agent-hub/scripts/env_link.py (unittest and pytest). Every env file is a fake one in a temp repo."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'plugins' / 'agent-hub' / 'scripts'))
import env_link  # noqa: E402

GIT = ['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false']


def git(cwd, *args):
    return subprocess.run(GIT + list(args), cwd=cwd, check=True, capture_output=True, text=True)


def put(path, text='FAKE=1\n'):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@unittest.skipUnless(os.name == 'posix', 'symlink needs privileges on Windows')
class EnvLinkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='env-link-')
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.main = self.tmp / 'main'
        self.tree = self.tmp / 'tree'
        self.main.mkdir()
        self.tree.mkdir()
        git(self.main, 'init', '-q', '-b', 'main')
        git(self.main, 'config', 'core.excludesFile', os.devnull)
        put(self.main / '.gitignore', '.env\n.env.local\n*.env\nsecrets/\nnode_modules/\ncache.txt\n')

    def test_env_files_are_the_ignored_env_names_only(self):
        for rel in ('.env', '.env.local', 'apps/web/.env', 'local.env', 'secrets/deep/.env', 'node_modules/pkg/.env',
                    'cache.txt', '.env.unignored'):
            put(self.main / rel)
        self.assertEqual(sorted(env_link.env_files(self.main)),
                         ['.env', '.env.local', 'apps/web/.env', 'local.env', 'secrets/deep/.env'])

    def test_link_points_at_the_main_file_and_creates_folders(self):
        put(self.main / '.env')
        put(self.main / 'apps/web/.env')
        self.assertEqual(env_link.link_env(self.main, self.tree), (['.env', 'apps/web/.env'], []))
        for rel in ('.env', 'apps/web/.env'):
            self.assertEqual(os.readlink(self.tree / rel), str(self.main / rel))

    def test_existing_file_is_never_replaced(self):
        put(self.main / '.env')
        put(self.tree / '.env', 'OWN=1\n')
        self.assertEqual(env_link.link_env(self.main, self.tree), ([], []))
        self.assertFalse((self.tree / '.env').is_symlink())
        self.assertEqual((self.tree / '.env').read_text(), 'OWN=1\n')

    def test_a_link_that_cannot_be_made_is_reported(self):
        put(self.main / 'apps/web/.env')
        put(self.tree / 'apps', 'a file where the folder should be\n')
        self.assertEqual(env_link.link_env(self.main, self.tree), ([], ['apps/web/.env']))

    def test_template_names_are_not_env_files(self):
        for name in ('.env.example', '.env.sample', '.env.template', 'envoy.yaml', '.envrc'):
            self.assertFalse(env_link.is_env(name), name)
        for name in ('.env', 'a/b/.env.production', 'prod.env'):
            self.assertTrue(env_link.is_env(name), name)

    def test_tracked_env_lists_only_what_git_tracks(self):
        put(self.main / '.env')
        put(self.main / '.env.test')
        git(self.main, 'add', '-f', '.env.test')
        self.assertEqual(env_link.tracked_env(self.main), ['.env.test'])
        with self.assertRaises(OSError):
            env_link.tracked_env(self.tree)

    def test_outside_a_repo_raises(self):
        with self.assertRaises(OSError):
            env_link.env_files(self.tree)


if __name__ == '__main__':
    unittest.main()
