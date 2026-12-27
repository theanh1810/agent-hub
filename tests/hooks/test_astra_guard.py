"""Tests for hooks/astra_guard.py: PreToolUse guard for agents named astra-*; every other agent is ignored."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "hooks" / "astra_guard.py"


def run(payload, cwd):
    p = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload), capture_output=True, text=True, cwd=cwd)
    out = p.stdout.strip()
    return p.returncode, (json.loads(out) if out else None)


def decision(out):
    return out["hookSpecificOutput"]["permissionDecision"] if out else None


class AstraGuard(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.cwd = self._d.name
        (Path(self.cwd) / ".cm-tmp").mkdir()
        (Path(self.cwd) / ".cm-tmp" / "astra-files.txt").write_text("src/app.py\ntests/test_app.py\n")

    def tearDown(self):
        self._d.cleanup()

    def bash(self, cmd, agent="agent-hub:astra-run"):
        return run({"hook_event_name": "PreToolUse", "tool_name": "Bash", "agent_type": agent, "tool_input": {"command": cmd}}, self.cwd)

    def write(self, path, tool="Write", agent="agent-hub:astra-write"):
        return run({"hook_event_name": "PreToolUse", "tool_name": tool, "agent_type": agent, "tool_input": {"file_path": path}}, self.cwd)

    def test_destructive_commands_denied(self):
        for cmd in ("rm -rf /", "rm -fr build", "git push origin main", "git reset --hard", "git checkout main",
                    "sudo ls", "ssh host ls", "curl -X POST http://x", "curl -XPOST http://x", "cd x && rm -rf y",
                    "env FOO=1 git push"):
            with self.subTest(cmd=cmd):
                rc, out = self.bash(cmd)
                self.assertEqual((rc, decision(out)), (0, "deny"))

    def test_safe_commands_allowed(self):
        for cmd in ("python3 -m unittest", "git status", "git diff --name-only", "ls -la", "echo 'rm -rf'",
                    "curl http://127.0.0.1:47821/_astra/health", "python3 run.py > .cm-tmp/t1/run.log"):
            with self.subTest(cmd=cmd):
                rc, out = self.bash(cmd)
                self.assertEqual((rc, decision(out)), (0, None))

    def test_other_agents_ignored(self):
        for agent in ("agent-hub:implement", "agent-hub:scout", "", None):
            with self.subTest(agent=agent):
                payload = {"tool_name": "Bash", "tool_input": {"command": "rm -rf /"}}
                if agent is not None:
                    payload["agent_type"] = agent
                self.assertEqual(run(payload, self.cwd), (0, None))

    def test_bare_astra_name_also_guarded(self):
        rc, out = self.bash("sudo ls", agent="astra-run")
        self.assertEqual(decision(out), "deny")

    def test_writes_only_under_cm_tmp_or_task_files(self):
        self.assertIsNone(decision(self.write(".cm-tmp/t1/log.txt")[1]))
        self.assertIsNone(decision(self.write(str(Path(self.cwd) / ".cm-tmp" / "t1" / "log.txt"))[1]))
        self.assertIsNone(decision(self.write("src/app.py", tool="Edit")[1]))
        self.assertEqual(decision(self.write("src/other.py")[1]), "deny")
        self.assertEqual(decision(self.write("/etc/hosts")[1]), "deny")
        self.assertEqual(decision(self.write(".cm-tmp/../src/other.py")[1]), "deny")

    def test_bash_write_targets(self):
        self.assertEqual(decision(self.bash("echo x > src/other.py")[1]), "deny")
        self.assertEqual(decision(self.bash("echo x >> src/app.py")[1]), None)
        self.assertEqual(decision(self.bash("tee notes.txt < in")[1]), "deny")
        self.assertEqual(decision(self.bash("sed -i s/a/b/ src/other.py")[1]), "deny")
        self.assertEqual(decision(self.bash("mv a.txt .cm-tmp/t1/a.txt")[1]), "deny")  # source outside is a write (removal)

    def test_list_file_is_not_a_write_target(self):
        lst = ".cm-tmp/astra-files.txt"
        self.assertEqual(decision(self.write(lst)[1]), "deny")
        self.assertEqual(decision(self.write(str(Path(self.cwd) / lst), tool="Edit")[1]), "deny")
        for cmd in ("echo /opt/x/.zshrc >> .cm-tmp/astra-files.txt", "echo x > .cm-tmp/astra-files.txt",
                    "tee -a .cm-tmp/astra-files.txt < in", "cp a.txt .cm-tmp/astra-files.txt",
                    "mv .cm-tmp/t1/a.txt .cm-tmp/astra-files.txt", "sed -i s/a/b/ .cm-tmp/astra-files.txt"):
            with self.subTest(cmd=cmd):
                self.assertEqual(decision(self.bash(cmd)[1]), "deny")

    def test_per_task_lists_union_and_stale_ones_ignored(self):
        d = Path(self.cwd) / ".cm-tmp"
        (d / "astra-files-1.1.txt").write_text("src/one.py\n")
        (d / "astra-files-2.1.txt").write_text("src/two.py\n")
        (d / "astra-files-3.1.txt").write_text("src/old.py\n")
        os.utime(d / "astra-files-3.1.txt", (1, 1))
        self.assertIsNone(decision(self.write("src/one.py")[1]))
        self.assertIsNone(decision(self.write("src/two.py")[1]))
        self.assertEqual(decision(self.write("src/old.py")[1]), "deny")
        self.assertEqual(decision(self.write(".cm-tmp/astra-files-1.1.txt")[1]), "deny")

    def test_list_entry_outside_cwd_grants_nothing(self):
        with tempfile.TemporaryDirectory() as other:
            target = str(Path(other) / "victim.txt")
            Path(self.cwd, ".cm-tmp", "astra-files.txt").write_text("src/app.py\n%s\n../escape.txt\n" % target)
            self.assertEqual(decision(self.write(target)[1]), "deny")
            self.assertEqual(decision(self.write("../escape.txt")[1]), "deny")
            self.assertEqual(decision(self.bash("echo x > %s" % target)[1]), "deny")
            self.assertIsNone(decision(self.write("src/app.py")[1]))

    def test_write_by_other_agent_ignored(self):
        self.assertEqual(self.write("/etc/hosts", agent="agent-hub:implement"), (0, None))

    def test_malformed_input_is_silent(self):
        p = subprocess.run([sys.executable, str(SCRIPT)], input="not json", capture_output=True, text=True, cwd=self.cwd)
        self.assertEqual((p.returncode, p.stdout.strip()), (0, ""))


class FrozenTests(unittest.TestCase):
    """implement and devops may not write a path of `.cm-tmp/<id>/frozen-tests.txt` (agent-hub freeze)."""

    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.cwd = self._d.name
        folder = Path(self.cwd, ".cm-tmp", "plan-1")
        folder.mkdir(parents=True)
        (folder / "frozen-tests.txt").write_text("%s  tests/test_a.py\n" % ("0" * 64))

    def tearDown(self):
        self._d.cleanup()

    def call(self, tool, ti, agent="agent-hub:implement", env=None):
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "agent_type": agent, "tool_input": ti}
        p = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload), capture_output=True, text=True, cwd=self.cwd,
                           env={**os.environ, **(env or {})})
        out = p.stdout.strip()
        return json.loads(out) if out else None

    def test_implement_edit_frozen_denied(self):
        for tool in ("Edit", "Write", "MultiEdit"):
            with self.subTest(tool=tool):
                out = self.call(tool, {"file_path": os.path.join(self.cwd, "tests", "test_a.py")})
                self.assertEqual(decision(out), "deny")
                reason = out["hookSpecificOutput"]["permissionDecisionReason"]
                self.assertIn("agent-hub freeze release", reason)
                self.assertIn("G17", reason)

    def test_implement_bash_redirect_frozen_denied(self):
        for cmd in ("echo x > tests/test_a.py", "cat y >> ./tests/test_a.py", "rm tests/test_a.py", "mv tests/test_a.py /tmp/x",
                    "sed -i s/a/b/ tests/test_a.py", "cp /tmp/x tests/test_a.py", "tee tests/test_a.py"):
            with self.subTest(cmd=cmd):
                self.assertEqual(decision(self.call("Bash", {"command": cmd})), "deny")

    def test_git_rm_frozen_denied(self):
        for cmd in ("git rm tests/test_a.py", "git checkout -- tests/test_a.py", "git restore tests/test_a.py",
                    "git restore --source=HEAD~1 tests/test_a.py"):
            with self.subTest(cmd=cmd):
                self.assertEqual(decision(self.call("Bash", {"command": cmd})), "deny")

    def test_devops_denied_too(self):
        self.assertEqual(decision(self.call("Write", {"file_path": "tests/test_a.py"}, agent="devops")), "deny")

    def test_unfrozen_path_and_read_commands_allowed(self):
        self.assertIsNone(self.call("Write", {"file_path": "src/app.py"}))
        self.assertIsNone(self.call("Bash", {"command": "cat tests/test_a.py && python3 -m unittest > .cm-tmp/x.log 2>&1"}))

    def test_main_thread_ignored(self):
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Write", "tool_input": {"file_path": "tests/test_a.py"}}
        p = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload), capture_output=True, text=True, cwd=self.cwd)
        self.assertEqual(p.stdout.strip(), "")

    def test_test_agent_ignored(self):
        self.assertIsNone(self.call("Write", {"file_path": "tests/test_a.py"}, agent="agent-hub:test"))

    def test_released_path_allowed(self):
        Path(self.cwd, ".cm-tmp", "plan-1", "frozen-tests.txt").write_text("")
        self.assertIsNone(self.call("Write", {"file_path": "tests/test_a.py"}))

    def test_missing_or_unreadable_list_fails_open(self):
        Path(self.cwd, ".cm-tmp", "plan-1", "frozen-tests.txt").unlink()
        self.assertIsNone(self.call("Write", {"file_path": "tests/test_a.py"}))
        Path(self.cwd, ".cm-tmp", "plan-1", "frozen-tests.txt").write_bytes(b"\xff\xfe not text \x00")
        self.assertIsNone(self.call("Write", {"file_path": "tests/test_a.py"}))

    def test_blocks_off_honoured(self):
        self.assertIsNone(self.call("Write", {"file_path": "tests/test_a.py"}, env={"AGENT_HUB_BLOCKS": "0"}))

    def test_frozen_folder_itself_denied(self):
        for path in (".cm-tmp/plan-1/frozen-tests.txt", ".cm-tmp/plan-1/frozen/tests/test_a.py", ".cm-tmp/plan-1/frozen-x/a"):
            with self.subTest(path=path):
                self.assertEqual(decision(self.call("Write", {"file_path": path})), "deny")
        self.assertEqual(decision(self.call("Bash", {"command": "echo > .cm-tmp/plan-1/frozen-tests.txt"})), "deny")

    def test_freeze_release_in_bash_denied(self):
        for cmd in ("agent-hub freeze release plan-1 --words w.txt tests/test_a.py", "python3 scripts/freeze.py release plan-1 --words w tests/test_a.py",
                    "cd x && agent-hub freeze release p"):
            with self.subTest(cmd=cmd):
                out = self.call("Bash", {"command": cmd})
                self.assertEqual(decision(out), "deny")
                self.assertIn("main thread", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIsNone(self.call("Bash", {"command": "agent-hub freeze add plan-1 tests/test_b.py"}))

    def test_freeze_release_anywhere_in_segment_denied(self):
        for cmd in ("agent-hub freeze --root . release p1 --words w.txt x", "python3 scripts/freeze.py --root . release p1 --words w x"):
            with self.subTest(cmd=cmd):
                self.assertEqual(decision(self.call("Bash", {"command": cmd})), "deny")
        self.assertIsNone(self.call("Bash", {"command": "agent-hub freeze check p1 --restore && echo release"}))

    def test_ancestor_of_frozen_path_denied(self):
        Path(self.cwd, "tests").mkdir()
        Path(self.cwd, "empty").mkdir()
        for cmd in ("rm -rf .cm-tmp", "rm -r tests", "find tests -delete", "git rm -r tests",
                    "git checkout HEAD -- tests", "mv tests /tmp/x", "cp -r /tmp/x tests", "rm -r .", "find . -delete"):
            for agent in ("agent-hub:implement", "agent-hub:devops"):
                with self.subTest(cmd=cmd, agent=agent):
                    self.assertEqual(decision(self.call("Bash", {"command": cmd}, agent=agent)), "deny")
        for cmd in ("rm -r empty", "find empty -delete", "git rm -r empty", "rm -r .cm-tmp/other"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.call("Bash", {"command": cmd}))

    def test_filtered_find_cleanup_allowed_unless_filter_names_frozen(self):
        for cmd in ("find . -name '*.pyc' -delete", "find . -name __pycache__ -exec rm -rf {} +", "find . -type d -name build -delete",
                    "find . -newer x -type f -delete"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.call("Bash", {"command": cmd}))
        for cmd in ("find . -name 'test_*.py' -delete", "find . -name test_a.py -delete", "find . -path '*/tests/*' -delete",
                    "find . -name tests -exec rm -rf {} +"):
            with self.subTest(cmd=cmd):
                self.assertEqual(decision(self.call("Bash", {"command": cmd})), "deny")

    def test_cm_tmp_sweep_belongs_to_devops(self):
        for cmd in ("rm -rf .cm-tmp/plan-1", "rm -r .cm-tmp/plan-1"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.call("Bash", {"command": cmd}, agent="agent-hub:devops"))
                out = self.call("Bash", {"command": cmd})
                self.assertEqual(decision(out), "deny")
                self.assertIn("closeout step 10", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertEqual(decision(self.call("Bash", {"command": "rm -rf .cm-tmp"}, agent="agent-hub:devops")), "deny")
        self.assertEqual(decision(self.call("Bash", {"command": "echo > .cm-tmp/plan-1/frozen-tests.txt"}, agent="agent-hub:devops")), "deny")

    def test_freeze_word_in_quoted_text_allowed(self):
        self.assertIsNone(self.call("Bash", {"command": 'git commit -m "freeze the release notes"'}))
        for cmd in ("bash -c 'agent-hub freeze release p1 --words w x'", "FOO=1 agent-hub freeze --root . release p1 --words w x"):
            with self.subTest(cmd=cmd):
                self.assertEqual(decision(self.call("Bash", {"command": cmd})), "deny")

    def test_discard_all_deny_text_names_restore(self):
        Path(self.cwd, "tests").mkdir()
        for cmd in ("git checkout -- .", "git restore ."):
            with self.subTest(cmd=cmd):
                out = self.call("Bash", {"command": cmd})
                self.assertEqual(decision(out), "deny")
                self.assertIn("freeze check <id> --restore", out["hookSpecificOutput"]["permissionDecisionReason"])
                self.assertNotIn(" is frozen", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_more_write_commands_denied(self):
        Path(self.cwd, "x.diff").write_text("--- a/tests/test_a.py\n+++ b/tests/test_a.py\n")
        for cmd in ("patch tests/test_a.py x.diff", "git apply x.diff", "perl -pi -e s/a/b/ tests/test_a.py", "perl -i.bak -pe 1 tests/test_a.py",
                    "ed tests/test_a.py", "dd if=/dev/zero of=tests/test_a.py", "python3 -c \"open('tests/test_a.py','w')\"",
                    "python -c \"import os; os.remove('./tests/test_a.py')\"", "node -e \"require('fs').writeFileSync('tests/test_a.py','')\"",
                    "ruby -e 'File.write(\"tests/test_a.py\", 1)'", "perl -e 'unlink q(tests/test_a.py)'", "python3 -c \"print(open('test_a.py'))\""):
            with self.subTest(cmd=cmd):
                self.assertEqual(decision(self.call("Bash", {"command": cmd})), "deny")

    def test_interpreter_without_frozen_name_allowed(self):
        self.assertIsNone(self.call("Bash", {"command": "python3 -c \"print(1)\""}))
        self.assertIsNone(self.call("Bash", {"command": "git apply other.diff"}))


class ReleaseRecords(unittest.TestCase):
    """implement and devops may not write the release records of scripts/freeze.py, with or without a frozen list."""

    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.cwd = self._d.name

    def tearDown(self):
        self._d.cleanup()

    def call(self, tool, ti, agent="agent-hub:implement"):
        payload = {"tool_name": tool, "tool_input": ti, "cwd": self.cwd}
        if agent:
            payload["agent_type"] = agent
        return decision(run(payload, self.cwd)[1])

    def test_file_tools_denied(self):
        for name in ("released-words.txt", "stores.txt"):
            for path in (".cm-tmp/t1/" + name, os.path.join(self.cwd, "other", ".cm-tmp", "t1", name)):
                for tool in ("Write", "Edit", "MultiEdit"):
                    for agent in ("agent-hub:implement", "devops"):
                        with self.subTest(path=path, tool=tool, agent=agent):
                            self.assertEqual(self.call(tool, {"file_path": path}, agent=agent), "deny")

    def test_bash_writes_denied(self):
        for cmd in ("printf '## tests/a.py\\n' > .cm-tmp/t1/released-words.txt", "echo x >>.cm-tmp/t1/released-words.txt",
                    "cat w | tee -a .cm-tmp/t1/released-words.txt", "cp w .cm-tmp/t1/released-words.txt",
                    "cd .cm-tmp/t1 && echo x >> released-words.txt", "echo %s/repo > .cm-tmp/t1/stores.txt" % self.cwd,
                    "sed -i s/a/b/ .cm-tmp/t1/stores.txt"):
            for agent in ("agent-hub:implement", "agent-hub:devops"):
                with self.subTest(cmd=cmd, agent=agent):
                    self.assertEqual(self.call("Bash", {"command": cmd}, agent=agent), "deny")

    def test_reads_other_files_and_freeze_commands_allowed(self):
        for cmd in ("cat .cm-tmp/t1/released-words.txt", "echo x > .cm-tmp/t1/notes.txt", "echo x > data/stores.txt",
                    "agent-hub freeze add t1 tests/a.py", "agent-hub freeze check t1 --restore"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.call("Bash", {"command": cmd}))
        self.assertIsNone(self.call("Write", {"file_path": "src/stores.txt"}))

    def test_main_thread_release_allowed(self):
        cmd = "agent-hub freeze release t1 --words .cm-tmp/t1/words.txt tests/a.py"
        self.assertIsNone(self.call("Bash", {"command": cmd}, agent=None))


class FrozenInAnotherRepo(unittest.TestCase):
    """The frozen list is found from the edited file's repo or worktree upward, not only from the session cwd."""

    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.cwd = self._d.name
        self.repo = Path(self.cwd, "repo")
        self.tree = self.repo / ".claude" / "worktrees" / "w1"
        for base in (self.repo, self.tree):
            (base / "tests").mkdir(parents=True)
        self.freeze(self.repo)

    def tearDown(self):
        self._d.cleanup()

    def freeze(self, base):
        folder = base / ".cm-tmp" / "plan-1"
        folder.mkdir(parents=True)
        (folder / "frozen-tests.txt").write_text("%s  tests/test_a.py\n" % ("0" * 64))

    def call(self, tool, ti, agent="agent-hub:implement"):
        return decision(run({"tool_name": tool, "agent_type": agent, "cwd": self.cwd, "tool_input": ti}, self.cwd)[1])

    def test_edit_of_a_file_frozen_in_its_repo_is_denied(self):
        self.assertEqual(self.call("Edit", {"file_path": str(self.repo / "tests" / "test_a.py")}), "deny")
        self.assertEqual(self.call("Write", {"file_path": "repo/tests/test_a.py"}, agent="agent-hub:devops"), "deny")
        self.assertIsNone(self.call("Edit", {"file_path": str(self.repo / "tests" / "test_b.py")}))

    def test_bash_write_into_the_repo_is_denied(self):
        for cmd in ("echo x > repo/tests/test_a.py", "echo x >repo/tests/test_a.py", "rm -r %s" % (self.repo / "tests"),
                    "find repo -name test_a.py -delete", "echo x > repo/.cm-tmp/plan-1/frozen-tests.txt"):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.call("Bash", {"command": cmd}), "deny")
        self.assertIsNone(self.call("Bash", {"command": "echo x > repo/tests/test_b.py"}))

    def test_worktree_file_uses_the_worktree_list_and_the_repo_list_above(self):
        target = str(self.tree / "tests" / "test_a.py")
        self.assertIsNone(self.call("Edit", {"file_path": target}))
        self.freeze(self.tree)
        self.assertEqual(self.call("Edit", {"file_path": target}), "deny")

    def test_devops_sweep_of_a_repo_run_folder_allowed(self):
        cmd = "rm -rf %s" % (self.repo / ".cm-tmp" / "plan-1")
        self.assertIsNone(self.call("Bash", {"command": cmd}, agent="agent-hub:devops"))
        self.assertEqual(self.call("Bash", {"command": cmd}), "deny")


class ReviewerRow(unittest.TestCase):
    """The reviewer writes only under .cm-tmp/ and its review files; a gate command with a log redirect runs."""

    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.cwd = self._d.name

    def tearDown(self):
        self._d.cleanup()

    def call(self, tool, ti, agent="agent-hub:reviewer", env=None):
        payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "agent_type": agent, "tool_input": ti}
        p = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload), capture_output=True, text=True, cwd=self.cwd,
                           env={**os.environ, **(env or {})})
        out = p.stdout.strip()
        return json.loads(out) if out else None

    def test_reviewer_interpreter_naming_frozen_and_stash_denied(self):
        folder = Path(self.cwd, ".cm-tmp", "plan-1")
        folder.mkdir(parents=True)
        (folder / "frozen-tests.txt").write_text("%s  tests/test_a.py\n" % ("0" * 64))
        for cmd in ("python3 -c \"open('tests/test_a.py','w')\"", "node -e \"require('fs').rmSync('tests/test_a.py')\"", "git stash"):
            with self.subTest(cmd=cmd):
                self.assertEqual(decision(self.call("Bash", {"command": cmd})), "deny")
        self.assertIsNone(self.call("Bash", {"command": "python3 -c \"print(1)\""}))

    def test_agent_type_forms_both_reach_the_row(self):
        for agent in ("reviewer", "agent-hub:reviewer"):
            with self.subTest(agent=agent):
                self.assertEqual(decision(self.call("Edit", {"file_path": "src/app.py"}, agent=agent)), "deny")

    def test_reviewer_edit_denied(self):
        self.assertEqual(decision(self.call("Edit", {"file_path": "src/app.py"})), "deny")
        self.assertEqual(decision(self.call("MultiEdit", {"file_path": "src/app.py"})), "deny")

    def test_reviewer_writes_its_files_allowed(self):
        for path in (".cm-tmp/t1/review-1.log", "docs/changes/x/review.md", "openspec/changes/p/review.md",
                     "openspec/changes/p/evidence/a.png", "docs/changes/adhoc/d-s/independent.md", "docs/changes/adhoc/d-s/record.md",
                     "docs/changes/p/reviews/r1.md", "docs/changes/p/evidence/a.log", "docs/changes/adhoc/d-s/assets/a.png",
                     "docs/reviews/INDEX.md"):
            with self.subTest(path=path):
                self.assertIsNone(self.call("Write", {"file_path": path}))

    def test_reviewer_other_docs_denied(self):
        for path in ("docs/changes/x/design.md", "openspec/changes/p/tasks.md", "docs/README.md", "src/review.md.bak"):
            with self.subTest(path=path):
                self.assertEqual(decision(self.call("Write", {"file_path": path})), "deny")

    def test_reviewer_bash_redirect_outside_cmtmp_denied(self):
        for cmd in ("echo x > src/app.py", "sed -i s/a/b/ src/app.py", "rm src/app.py", "git rm src/app.py", "tee src/app.py"):
            with self.subTest(cmd=cmd):
                self.assertEqual(decision(self.call("Bash", {"command": cmd})), "deny")

    def test_reviewer_test_command_allowed(self):
        cmd = "python3 -m unittest > .cm-tmp/t1/review-1.log 2>&1; echo exit=$?"
        self.assertIsNone(self.call("Bash", {"command": cmd}))

    def test_blocks_off_honoured(self):
        self.assertIsNone(self.call("Edit", {"file_path": "src/app.py"}, env={"AGENT_HUB_BLOCKS": "0"}))

    def test_absolute_temp_path_outside_cwd_allowed(self):
        with tempfile.TemporaryDirectory() as other:
            self.assertIsNone(self.call("Write", {"file_path": os.path.join(other, "review-1.log")}))
            self.assertEqual(decision(self.call("Write", {"file_path": os.path.join(self.cwd, "src", "app.py")})), "deny")
        self.assertEqual(decision(self.call("Write", {"file_path": "/etc/hosts"})), "deny")

    def test_workspace_root_artifacts_allowed_from_subrepo(self):
        ws = Path(self.cwd, "ws")
        (ws / ".cm-tmp").mkdir(parents=True)
        (ws / "sub").mkdir()
        payload = lambda path: {"hook_event_name": "PreToolUse", "tool_name": "Write", "agent_type": "agent-hub:reviewer",
                                "cwd": str(ws / "sub"), "tool_input": {"file_path": path}}
        def go(path):
            p = subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(payload(path)), capture_output=True, text=True)
            return decision(json.loads(p.stdout) if p.stdout.strip() else None)
        self.assertIsNone(go(str(ws / ".cm-tmp" / "t1" / "review-1.log")))
        self.assertIsNone(go(str(ws / "docs" / "changes" / "p" / "review.md")))
        self.assertEqual(go(str(ws / "src" / "app.py")), "deny")


class CurrentFolder(unittest.TestCase):
    """`cd`, subshells and `git -C` move the folder a relative write target resolves from."""

    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.cwd = self._d.name
        folder = Path(self.cwd, "app", ".cm-tmp", "plan-1")
        folder.mkdir(parents=True)
        Path(self.cwd, "app", "tests").mkdir()
        (folder / "frozen-tests.txt").write_text("%s  tests/test_a.py\n" % ("0" * 64))

    def tearDown(self):
        self._d.cleanup()

    def call(self, cmd, agent="agent-hub:implement"):
        return decision(run({"tool_name": "Bash", "agent_type": agent, "cwd": self.cwd, "tool_input": {"command": cmd}}, self.cwd)[1])

    def test_write_after_cd_or_git_dash_c_denied(self):
        for cmd in ("cd app && rm tests/test_a.py", "cd app && echo x > tests/test_a.py", "cd app && sed -i s/a/b/ tests/test_a.py",
                    "cd app/tests; rm test_a.py", "git -C app checkout -- tests/test_a.py", "git -C app rm tests/test_a.py",
                    "git -c a=b -C app restore tests/test_a.py", 'cd app && cd "$X" && rm tests/test_a.py'):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.call(cmd), "deny")

    def test_subshell_folder_is_left_at_its_end(self):
        self.assertIsNone(self.call("(cd app && ls); rm tests/other.py"))
        self.assertIsNone(self.call("(cd app && ls); rm tests/test_a.py"))
        self.assertIsNone(self.call("cd .cm-tmp/x && echo y > f", agent="agent-hub:reviewer"))


class EveryAgentButMain(unittest.TestCase):
    """The release records and `freeze release` are fenced for every agent type; only the main thread passes."""

    ROLES = ("agent-hub:implement", "agent-hub:test", "agent-hub:reviewer", "agent-hub:brainstorm", "agent-hub:astra-run")

    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.cwd = self._d.name
        Path(self.cwd, ".cm-tmp", "t1").mkdir(parents=True)

    def tearDown(self):
        self._d.cleanup()

    def call(self, cmd, agent="agent-hub:implement"):
        payload = {"tool_name": "Bash", "cwd": self.cwd, "tool_input": {"command": cmd}}
        if agent:
            payload["agent_type"] = agent
        return decision(run(payload, self.cwd)[1])

    def test_record_and_release_forms_denied_for_each_role(self):
        for cmd in ("echo x > .cm-tmp/t1/released-words.txt", "echo x >| .cm-tmp/t1/released-words.txt",
                    "python3 -c \"open('.cm-tmp/t1/released-words.txt','w').write('x')\"",
                    "node -e \"require('fs').writeFileSync('.cm-tmp/t1/stores.txt','')\"",
                    "cp m/released-words.txt .cm-tmp/t1/", "mv m/stores.txt .cm-tmp/t1", "agent-hub freeze \\\nrelease t1 --words w x",
                    "agent-hub freeze release t1 --words w x", "cat w | agent-hub freeze release t1 --words w x",
                    'cat "$(agent-hub freeze release t1 --words w x)"', "# don't\nagent-hub freeze release t1 --words w x"):
            for agent in self.ROLES:
                with self.subTest(cmd=cmd, agent=agent):
                    self.assertEqual(self.call(cmd, agent), "deny")

    def test_reading_about_a_release_allowed(self):
        for cmd in ('grep "agent-hub freeze release"', 'rg -n "a|agent-hub freeze release" docs'):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.call(cmd, agent="agent-hub:brainstorm"))

    def test_commit_messages_and_searches_about_a_release_allowed(self):
        Path(self.cwd, ".cm-tmp", "t1", "frozen-tests.txt").write_text("%s  tests/test_a.py\n" % ("0" * 64))
        for cmd in ("git commit -m 'feat: agent-hub freeze binds a release'",
                    "git commit -m \"$(cat <<'EOF'\nfix\n\n`agent-hub freeze release` records blobs\nEOF\n)\"",
                    "git commit -F - <<'EOF'\nfix\n\n`agent-hub freeze release` records blobs\nEOF",
                    "git commit -F - <<'EOF'\nfix\n\nrm tests/test_a.py was considered\nEOF",
                    "git -C . grep -n 'agent-hub freeze release'", "git log --grep 'agent-hub freeze release'"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.call(cmd, agent="agent-hub:devops"))

    def test_commit_text_that_runs_is_still_denied(self):
        Path(self.cwd, ".cm-tmp", "t1", "frozen-tests.txt").write_text("%s  tests/test_a.py\n" % ("0" * 64))
        release = "agent-hub freeze release t1 --words w x"
        for cmd in ('git commit -m "$(%s)"' % release, "git commit -m x && " + release,
                    "git bisect run " + release, "bash <<'EOF'\nrm tests/test_a.py\nEOF",
                    "git commit -m \"$(cat <<'EOF' | bash\nrm tests/test_a.py\nEOF\n)\""):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.call(cmd, agent="agent-hub:devops"), "deny")

    def test_reading_a_record_through_an_interpreter_names_the_way_to_read_it(self):
        payload = {"tool_name": "Bash", "cwd": self.cwd, "agent_type": "agent-hub:devops",
                   "tool_input": {"command": "python3 -c \"print(open('.cm-tmp/t1/released-words.txt').read())\""}}
        out = run(payload, self.cwd)[1]
        self.assertIn("use `cat` or `grep` without an interpreter", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_main_thread_passes(self):
        for cmd in ("agent-hub freeze release t1 --words w x", "echo x > .cm-tmp/t1/released-words.txt"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.call(cmd, agent=None))


if __name__ == "__main__":
    unittest.main()
