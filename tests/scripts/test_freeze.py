"""Tests for scripts/freeze.py: one words file per change id, and lists stored at the git root of the frozen file."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "scripts" / "freeze.py"


class Base(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.ws = Path(self._d.name).resolve()
        self.words = self.ws / "words.txt"
        self.words.write_text("yes, change that test\n")

    def tearDown(self):
        self._d.cleanup()

    def fz(self, *args, root=None):
        p = subprocess.run([sys.executable, str(SCRIPT), *args, "--root", str(root or self.ws)], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def put(self, rel, text="def test_a():\n    assert 1\n"):
        p = self.ws / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def repo(self, name):
        (self.ws / name / ".git").mkdir(parents=True)
        self.put("%s/tests/test_a.py" % name)
        return self.ws / name


class WordsOnce(Base):
    def test_words_of_another_change_are_refused(self):
        self.put("tests/test_a.py")
        self.put("tests/test_b.py")
        for cid, rel in (("one", "tests/test_a.py"), ("two", "tests/test_b.py")):
            self.assertEqual(self.fz("add", cid, rel)[0], 0)
        self.assertEqual(self.fz("release", "one", "--words", str(self.words), "tests/test_a.py")[0], 0)
        rc, out = self.fz("release", "two", "--words", str(self.words), "tests/test_b.py")
        self.assertEqual(rc, 2, out)
        self.assertIn("one", out)
        self.assertEqual(self.fz("check", "two")[0], 0)
        self.assertIn("tests/test_b.py", self.fz("list", "two")[1])

    def test_same_words_for_the_same_change_pass(self):
        for rel in ("tests/test_a.py", "tests/test_b.py"):
            self.put(rel)
            self.fz("add", "one", rel)
        for rel in ("tests/test_a.py", "tests/test_b.py"):
            self.assertEqual(self.fz("release", "one", "--words", str(self.words), rel)[0], 0)

    def test_words_reused_across_repos_of_a_workspace_are_refused(self):
        for cid, name in (("one", "r1"), ("two", "r2")):
            self.repo(name)
            self.fz("add", cid, "%s/tests/test_a.py" % name)
        self.assertEqual(self.fz("release", "one", "--words", str(self.words), "r1/tests/test_a.py")[0], 0)
        self.assertEqual(self.fz("release", "two", "--words", str(self.words), "r2/tests/test_a.py")[0], 2)


class StoreAtGitRoot(Base):
    def test_list_lives_in_the_repo_and_is_found_from_the_workspace_and_the_repo(self):
        repo = self.repo("repo")
        self.assertEqual(self.fz("add", "one", "repo/tests/test_a.py")[0], 0)
        self.assertIn("  tests/test_a.py\n", (repo / ".cm-tmp" / "one" / "frozen-tests.txt").read_text())
        self.assertFalse((self.ws / ".cm-tmp" / "one" / "frozen-tests.txt").exists())
        self.assertEqual(self.fz("check", "one", "--require")[0], 0)
        self.assertEqual(self.fz("check", "one", "--require", root=repo)[0], 0)
        (repo / "tests" / "test_a.py").write_text("changed\n")
        rc, out = self.fz("check", "one", "--restore")
        self.assertEqual(rc, 1, out)
        self.assertIn("differs: repo/tests/test_a.py", out)
        self.assertEqual(self.fz("check", "one")[0], 0)

    def test_release_records_repo_relative_paths_in_the_repo(self):
        repo = self.repo("repo")
        self.fz("add", "one", "repo/tests/test_a.py")
        self.assertEqual(self.fz("release", "one", "--words", str(self.words), "repo/tests/test_a.py")[0], 0)
        self.assertIn("## - tests/test_a.py\n", (repo / ".cm-tmp" / "one" / "released-words.txt").read_text())

    def test_release_of_a_never_frozen_deleted_file_is_recorded(self):
        repo = self.repo("repo")
        (repo / "tests" / "test_a.py").unlink()
        rc, out = self.fz("release", "one", "--words", str(self.words), "tests/test_a.py", root=repo)
        self.assertEqual(rc, 1, out)
        self.assertIn("not frozen: tests/test_a.py", out)
        self.assertIn("## - tests/test_a.py\n", (repo / ".cm-tmp" / "one" / "released-words.txt").read_text())


class HeadBlobInHeading(Base):
    def test_each_path_has_a_heading_with_its_head_blob(self):
        def git(*args):
            return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=self.ws, check=True,
                                  capture_output=True, text=True).stdout.strip()
        self.put("tests/test_a.py")
        git("init", "-q")
        git("add", "tests/test_a.py")
        git("commit", "-qm", "x")
        self.put("tests/test_new.py")
        self.fz("release", "one", "--words", str(self.words), "tests/test_a.py", "tests/test_new.py")
        words = "yes, change that test"
        self.assertEqual((self.ws / ".cm-tmp" / "one" / "released-words.txt").read_text(),
                         "## %s tests/test_a.py\n%s\n\n## - tests/test_new.py\n%s\n\n" % (git("rev-parse", "HEAD:tests/test_a.py"), words, words))
        self.assertEqual(self.fz("release", "two", "--words", str(self.words), "tests/test_a.py")[0], 2)


if __name__ == "__main__":
    unittest.main()
