"""Tests for hooks/commit_tests_guard.py: an agent's `git commit` is refused when the working tree weakens the tests."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub"
SCRIPT = PLUGIN / "hooks" / "commit_tests_guard.py"
TWO = "def test_a():\n    assert 1\n\n\ndef test_b():\n    assert 2\n"
ONE = "def test_a():\n    assert 1\n"


class CommitGuard(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.ws = Path(self._d.name).resolve()
        self.repo = self.ws / "repo"
        self.put("tests/test_a.py", TWO)
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")

    def tearDown(self):
        self._d.cleanup()

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)

    def put(self, rel, text):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def call(self, cmd="git commit -m x", agent="agent-hub:devops", cwd=None, env=None):
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(cwd or self.repo), "tool_input": {"command": cmd}}
        if agent:
            payload["agent_type"] = agent
        p = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload), capture_output=True, text=True,
                           env={**os.environ, "AGENT_HUB_BLOCKS": "", **(env or {})})
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else {}

    def reason(self, out):
        hook = out.get("hookSpecificOutput", {})
        return hook["permissionDecisionReason"] if hook.get("permissionDecision") == "deny" else None

    def test_dropped_test_is_refused_and_the_file_listed(self):
        self.put("tests/test_a.py", ONE)
        why = self.reason(self.call())
        self.assertIn("fewer tests: tests/test_a.py", why)
        self.assertIn("freeze release", why)

    def test_deleted_and_skipped_tests_are_refused(self):
        self.put("tests/test_new.py", "import unittest\n\n\n@unittest." "skip('later')\ndef test_c():\n    assert 3\n")
        self.assertIn("new skip marker: tests/test_new.py", self.reason(self.call()))
        (self.repo / "tests" / "test_new.py").unlink()
        (self.repo / "tests" / "test_a.py").unlink()
        self.assertIn("deleted: tests/test_a.py", self.reason(self.call()))

    def test_every_commit_form_is_checked(self):
        self.put("tests/test_a.py", ONE)
        for cmd, cwd in (("git add -A && git commit -m x", None), ("git -C repo commit -m x", self.ws), ("cd repo && git commit -m x", self.ws),
                         ("bash -c 'git commit -m x'", None), ("rtk git commit -m x", None), ("git -c user.name=a commit --amend", None),
                         ("git commit -m \"$(cat <<'EOF'\nsubject\nEOF\n)\"", self.repo / "tests")):
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.reason(self.call(cmd, cwd=cwd)))

    def test_other_commands_and_the_user_session_are_left_alone(self):
        self.put("tests/test_a.py", ONE)
        for cmd in ("git status", "echo 'git commit'", "git log --grep commit", "git commit-tree HEAD^{tree}"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.call(cmd), {})
        self.assertEqual(self.call(agent=None), {})
        self.assertEqual(self.call(env={"AGENT_HUB_BLOCKS": "0"}), {})

    def test_commit_adding_tests_passes(self):
        self.put("tests/test_a.py", TWO + "\n\ndef test_c():\n    assert 3\n")
        self.put("tests/test_more.py", ONE)
        self.assertEqual(self.call(), {})

    def test_skip_marker_in_a_nested_worktree_or_ignored_folder_is_not_counted(self):
        skipped = "@pytest.mark." "skip\ndef test_c():\n    assert 3\n"
        self.put(".gitignore", "vendor/\n")
        self.put("vendor/tests/test_v.py", skipped)
        self.put("nested/tests/test_w.py", skipped)
        self.git("worktree", "add", "-q", "wt")
        self.put("wt/tests/test_x.py", skipped)
        subprocess.run(["git", "init", "-q"], cwd=self.repo / "nested", check=True)
        self.assertIsNone(self.reason(self.call()), self.call())

    def test_recorded_release_lets_that_file_pass(self):
        self.put("tests/test_b.py", "def test_z():\n    assert 9\n")
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "more")
        self.put("tests/test_a.py", ONE)
        words = self.ws / "words.txt"
        words.write_text("yes, drop test_b\n")
        subprocess.run([sys.executable, str(PLUGIN / "scripts" / "freeze.py"), "release", "run-1", "--words", str(words), "tests/test_a.py",
                        "--root", str(self.repo)], capture_output=True)
        self.assertEqual(self.call(), {})
        (self.repo / "tests" / "test_b.py").unlink()
        why = self.reason(self.call())
        self.assertIn("deleted: tests/test_b.py", why)
        self.assertNotIn("test_a.py", why)

    def commit(self, message="more"):
        self.git("add", "-A")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message)

    def release(self, run_id, rel, words="yes, drop it"):
        path = self.ws / ("words-%s.txt" % run_id)
        path.write_text(words + "\n")
        subprocess.run([sys.executable, str(PLUGIN / "scripts" / "freeze.py"), "release", run_id, "--words", str(path), rel,
                        "--root", str(self.repo)], capture_output=True)

    def test_removal_chained_before_the_commit_is_refused(self):
        for cmd in ("git rm -q tests/test_a.py && git commit -m x", "rm tests/test_a.py && git commit -am x",
                    "git show HEAD:tests/test_a.py > tests/test_a.py; git commit -am x", "> tests/test_a.py && git commit -am x",
                    "git commit -m \"$(rm tests/test_a.py)\"", "bash -c 'rm tests/test_a.py && git commit -am x'",
                    "bash -c 'rm tests/test_a.py'; git commit -am x", "echo $(rm tests/test_a.py) && git commit -am x",
                    "git commit -m x $(rm tests/test_a.py)", "git diff --output=tests/test_a.py && git commit -am x",
                    "git checkout HEAD -- . && git commit -m x", "git branch -D other && git commit -m x",
                    "git commit -m a && rm tests/test_a.py && git commit -am b"):
            with self.subTest(cmd=cmd):
                self.assertIn("run it in an earlier call, then commit alone", self.reason(self.call(cmd)) or "")

    def test_harmless_commands_around_the_commit_pass(self):
        for cmd in ("git add -A && git commit -m \"$(cat <<'EOF'\nfix `moved` (1) don't \"q\nEOF\n)\" && git log -1",
                    "git add x 2>&1 && git commit -m x", "git commit -F - <<'EOF'\nsubject\nrm -rf x\nEOF",
                    "cd . && git status && git diff --cached >/dev/null 2>&1 && git commit -m x",
                    "git branch --show-current; git rev-parse HEAD; git ls-files | cat; git commit -m 'a -> b'",
                    "test -f tests/test_a.py && [ -d tests ] && echo \"a > b ${HOME}\" >&2 && git commit -m x",
                    "if true; then git add -A; fi; git commit -m x", "git commit -m x > log.txt 2>&1; echo exit=$?",
                    "git commit -m x && git push && rm -f log.txt"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.call(cmd), {})

    def test_staged_removal_is_refused_while_the_file_is_on_disk(self):
        self.git("rm", "-q", "--cached", "tests/test_a.py")
        why = self.reason(self.call())
        self.assertIn("deleted: tests/test_a.py (staged)", why)
        self.assertIn("in an earlier call", why)

    def test_weakened_index_with_a_restored_worktree_is_refused(self):
        self.put("tests/test_a.py", ONE)
        self.git("add", "-A")
        self.put("tests/test_a.py", TWO)
        self.assertIn("fewer tests: tests/test_a.py (2 -> 1) (staged)", self.reason(self.call()))

    def test_copy_in_a_nested_worktree_or_ignored_folder_does_not_make_a_delete_a_move(self):
        self.put(".gitignore", "vendor/\n")
        self.commit()
        self.git("worktree", "add", "-q", "wt")
        self.put("vendor/tests/test_a.py", TWO)
        (self.repo / "tests" / "test_a.py").unlink()
        self.assertIn("deleted: tests/test_a.py", self.reason(self.call()))

    def merge_dropping_a_test(self):
        self.put("tests/test_old.py", "def test_old():\n    assert 1\n")
        self.commit()
        self.git("checkout", "-qb", "up")
        self.git("rm", "-q", "tests/test_old.py")
        self.commit("upstream drops a test")
        self.git("checkout", "-q", "-")
        self.put("lib.py", "x = 1\n")
        self.commit("ours")
        self.git("-c", "user.name=t", "-c", "user.email=t@t", "merge", "-q", "--no-commit", "--no-ff", "up")

    def test_merge_taking_an_incoming_removal_passes(self):
        self.merge_dropping_a_test()
        self.assertEqual(self.call(), {})

    def test_merge_also_dropping_one_of_ours_is_refused(self):
        self.merge_dropping_a_test()
        self.git("rm", "-q", "tests/test_a.py")
        why = self.reason(self.call())
        self.assertIn("deleted: tests/test_a.py", why)
        self.assertNotIn("test_old", why)

    def test_release_covers_only_the_version_it_was_given_for(self):
        self.put("tests/test_a.py", ONE)
        self.release("run-1", "tests/test_a.py")
        self.assertEqual(self.call(), {})
        self.commit("released")
        self.put("tests/test_a.py", "x = 1\n")
        self.assertIn("fewer tests: tests/test_a.py", self.reason(self.call()))

    def test_record_of_an_older_version_or_the_old_format_is_not_honoured(self):
        self.release("run-old", "tests/test_a.py")
        self.put("tests/test_a.py", TWO + "\n\ndef test_c():\n    assert 3\n")
        self.commit("grow")
        self.put(".cm-tmp/plain/released-words.txt", "## tests/test_a.py\nyes\n\n")
        self.put("tests/test_a.py", ONE)
        self.assertIn("fewer tests: tests/test_a.py", self.reason(self.call()))

    def test_a_fault_allows_and_warns(self):
        self.put("tests/test_a.py", ONE)
        out = self.call(env={"CLAUDE_PLUGIN_ROOT": str(self.ws / "nowhere")})
        self.assertIsNone(self.reason(out))
        self.assertIn("not checked", out["systemMessage"])

    def test_outside_a_repo_or_before_the_first_commit_is_silent(self):
        self.assertEqual(self.call(cwd=self.ws), {})
        empty = self.ws / "empty"
        empty.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=empty, check=True)
        self.assertEqual(self.call(cwd=empty), {})

    def two_repos(self):
        """a: clean; b: a test dropped."""
        for name in ("a", "b"):
            repo = self.ws / name
            (repo / "tests").mkdir(parents=True)
            (repo / "tests" / "test_a.py").write_text(TWO)
            for args in (("init", "-q"), ("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")):
                subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
        (self.ws / "b" / "tests" / "test_a.py").write_text(ONE)

    def test_cd_in_a_subshell_or_substitution_does_not_move_later_commands(self):
        self.two_repos()
        why = self.reason(self.call("(cd a && git add -A && git commit -qm 1); (cd b && git add -A && git commit -qm 2)", cwd=self.ws))
        self.assertIn("weakens the tests of %s:" % (self.ws / "b"), why or "")
        for cmd in ("(cd ../a && git status); git commit -am x", "echo $(cd ../a && pwd); git commit -am x",
                    "echo `cd ../a`; git commit -am x", "(\ncd ../a\n)\ngit commit -am x"):
            with self.subTest(cmd=cmd):
                self.assertIn("fewer tests", self.reason(self.call(cmd, cwd=self.ws / "b")) or "")

    def test_commit_in_a_missing_folder_is_reported_as_not_checked(self):
        self.put("tests/test_a.py", ONE)
        out = self.call("cd nowhere && git commit -m x")
        self.assertIsNone(self.reason(out))
        self.assertIn("not checked", out.get("systemMessage", ""))
        self.assertIn("commit folder not found", out.get("systemMessage", ""))

    def test_read_only_shell_commands_before_the_commit_pass(self):
        for cmd in ("git diff --cached --stat | head -5 && git commit -m x", "git status --short | grep a; git commit -m x",
                    "ls && pwd && git commit -m x", "cd . || exit 1; git commit -m x", "set -e; export X=1; git commit -m x",
                    "git log --oneline | tail -3 | wc -l; git commit -m x"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.call(cmd), {})
        why = self.reason(self.call("grep x f > tests/test_a.py; git commit -am x"))
        self.assertIn("run it in an earlier call", why or "")

    def test_rename_with_only_the_removal_staged_names_the_index(self):
        (self.repo / "tests" / "test_a.py").rename(self.repo / "tests" / "test_b.py")
        self.git("rm", "-q", "--cached", "tests/test_a.py")
        why = self.reason(self.call())
        self.assertIn("replaces it", why)
        self.assertIn("in an earlier call", why)
        self.assertNotIn("Restore them", why)

    def test_mixed_problems_keep_restore_and_the_staged_note(self):
        self.put("tests/test_b.py", TWO)
        self.commit()
        self.git("rm", "-q", "--cached", "tests/test_b.py")
        self.put("tests/test_a.py", ONE)
        why = self.reason(self.call())
        self.assertIn("Restore them", why)
        self.assertIn("A (staged) line is in the index", why)


if __name__ == "__main__":
    unittest.main()
