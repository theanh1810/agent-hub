"""Unit and security tests for plugins/agent-hub/hooks/git_guard.py (runs under unittest and pytest)."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "plugins" / "agent-hub" / "hooks" / "git_guard.py"

GUARDED = {
    "git push --force origin main": "force push",
    "git push --force-with-lease origin main": "force push",
    "git push -f origin main": "force push",
    "git push origin +main": "force push",
    "git reset --hard HEAD~1": "reset --hard",
    "git clean -fd": "clean -f",
    "git clean --force": "clean -f",
    "git branch -D feature": "branch -D",
    "git branch --delete --force feature": "branch -D",
    "git checkout .": "checkout .",
    "git restore .": "restore .",
    "git restore --staged --worktree .": "restore .",
}

WRAPPED = [
    "sudo git reset --hard",
    "env FOO=1 git push -f",
    "FOO=1 git clean -f",
    "command git checkout .",
    "exec git reset --hard",
    "time git push --force",
    "nohup git branch -D x",
    "xargs git clean -f",
    "echo ok && git reset --hard",
    "echo ok; git push -f",
    "true | git checkout .",
    "echo $(git reset --hard)",
    "echo `git clean -f`",
    "bash -c 'git reset --hard'",
    "sh -c \"git push -f\"",
    "zsh -lc 'git checkout .'",
    "dash -c 'git clean -f'",
    "eval git reset --hard",
    "eval 'git push --force'",
    "bash -c 'echo $(git reset --hard)'",
    "echo $(echo $(echo $(git reset --hard)))",
    "git -C /tmp/repo reset --hard",
    "if true; then git reset --hard; fi",
]

SAFE = [
    "git push origin main",
    "git push --set-upstream origin feat",
    "git reset --soft HEAD~1",
    "git reset HEAD file",
    "git restore --staged x",
    "git restore --staged .",
    "git restore file.txt",
    "git branch -d merged",
    "git branch feature",
    "git clean -n",
    "git checkout main",
    "git status",
    "ls -la",
]

QUOTED = [
    'git commit -m "do not run git reset --hard"',
    "echo 'git push --force'",
    "git commit -m 'avoid git clean -f'",
    "echo hi # git reset --hard",
    "cat <<EOF\ngit reset --hard\ngit push -f\nEOF",
    "cat <<'EOF' > notes.txt\ngit checkout .\nEOF\necho done",
    "git commit -F - <<EOF\nrun git clean -f later\nEOF",
]


WORKTREE_ADD = [
    "git worktree add ../wt",
    "git worktree add -b feat/x ../wt HEAD",
    "git worktree add --detach /tmp/base 2bcb2e7",
    "git -C /tmp/repo worktree add ../wt -b feat/x",
    "git -c core.hooksPath=/dev/null worktree add ../wt",
    "git --git-dir /tmp/repo/.git worktree add ../wt",
    "/usr/bin/git worktree add ../wt",
    "cd /tmp/repo && git worktree add ../wt",
    "git fetch; git worktree add ../wt 2>&1 | tail -2 && cd ../wt",
    "git status || git worktree add ../wt",
    "(cd /tmp/repo; git worktree add ../wt)",
    "git status\ngit worktree add ../wt",
    "FOO=1 git worktree add ../wt",
    "bash -c 'git worktree add ../wt'",
    "echo $(git worktree add ../wt)",
    "for b in a b; do git worktree add ../$b $b; done",
    "if true; then git worktree add ../wt; fi",
    "git reset --hard && git worktree add ../wt",
    "git worktree add ../wt && git push --force",
]

WORKTREE_SAFE = [
    "git worktree list",
    "git -C /tmp/repo worktree list --porcelain",
    "git worktree remove ../wt",
    "git worktree prune",
    "git worktree repair",
    "git worktree",
    "git log --grep 'worktree add'",
    "echo git worktree add ../wt",
    'echo "git worktree add ../wt"',
    'git commit -m "refuse git worktree add"',
    "git commit -F - <<EOF\ngit worktree add is refused\nEOF",
    "grep -rn 'git worktree add' plugins",
    "rg git worktree add",
    "ls # git worktree add",
    "agent-hub worktree new feat/x",
    "for f in a b; do git status; done",
]


def run(stdin):
    return subprocess.run([sys.executable, str(SCRIPT)], input=stdin, capture_output=True, text=True)


AGENT = {"agent_id": "a1", "agent_type": "agent-hub:implement"}

# a commit message or PR body read from a quoted-tag heredoc is data, backticks included
CAT_HEREDOC_MENTIONS = [
    'git commit -m "$(cat <<\'EOF\'\nfeat: guard\n\nRefuse a plain `git worktree add` in Bash.\nEOF\n)"',
    'gh pr create --title x --body "$(cat <<\'EOF\'\n- `git worktree add` is refused\nEOF\n)"',
]


def bash(cmd, sender=None):
    return run(json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}, **(sender or {})}))


def decision(proc):
    return json.loads(proc.stdout)["hookSpecificOutput"]


class GuardedForms(unittest.TestCase):
    def test_each_guarded_form_asks(self):
        for cmd, key in GUARDED.items():
            with self.subTest(cmd=cmd):
                p = bash(cmd)
                self.assertEqual(p.returncode, 0)
                out = decision(p)
                self.assertEqual(out["hookEventName"], "PreToolUse")
                self.assertEqual(out["permissionDecision"], "ask")
                reason = out["permissionDecisionReason"]
                self.assertTrue(reason.startswith("agent-hub git guard: "), reason)
                self.assertTrue(reason.endswith(". Approve only if you meant to do this."), reason)
                self.assertIn(key, reason)

    def test_reason_texts_kept(self):
        self.assertIn("force push rewrites shared history", decision(bash("git push -f"))["permissionDecisionReason"])
        self.assertIn("reset --hard discards uncommitted work", decision(bash("git reset --hard"))["permissionDecisionReason"])
        self.assertIn("clean -f deletes untracked files for good", decision(bash("git clean -f"))["permissionDecisionReason"])
        self.assertIn("branch -D deletes a branch even when unmerged", decision(bash("git branch -D x"))["permissionDecisionReason"])
        self.assertIn("checkout . discards all working-tree changes", decision(bash("git checkout ."))["permissionDecisionReason"])
        self.assertIn("restore . discards all working-tree changes", decision(bash("git restore ."))["permissionDecisionReason"])


class WrappedAndNested(unittest.TestCase):
    def test_wrapped_and_nested_forms_ask(self):
        for cmd in WRAPPED:
            with self.subTest(cmd=cmd):
                p = bash(cmd)
                self.assertEqual(p.returncode, 0)
                self.assertEqual(decision(p)["permissionDecision"], "ask")


class SafeAndQuoted(unittest.TestCase):
    def test_safe_lookalikes_pass(self):
        for cmd in SAFE:
            with self.subTest(cmd=cmd):
                p = bash(cmd)
                self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_quoted_and_heredoc_mentions_pass(self):
        for cmd in QUOTED:
            with self.subTest(cmd=cmd):
                p = bash(cmd)
                self.assertEqual((p.returncode, p.stdout), (0, ""))


class PlainWorktreeAdd(unittest.TestCase):
    def test_each_form_is_denied_and_names_the_slot_command(self):
        for cmd in WORKTREE_ADD:
            with self.subTest(cmd=cmd):
                p = bash(cmd, AGENT)
                self.assertEqual(p.returncode, 0)
                self.assertTrue(p.stdout, "nothing refused")
                out = decision(p)
                self.assertEqual(out["permissionDecision"], "deny")
                reason = out["permissionDecisionReason"]
                self.assertTrue(reason.startswith("agent-hub git guard: "), reason)
                for named in ("agent-hub worktree new <branch> [--repo PATH]", "agent-hub worktree release [slot]",
                              "agent-hub worktree list"):
                    self.assertIn(named, reason)

    def test_other_worktree_commands_and_mentions_pass(self):
        for cmd in WORKTREE_SAFE:
            with self.subTest(cmd=cmd):
                p = bash(cmd, AGENT)
                self.assertEqual((p.returncode, p.stdout), (0, ""))


    def test_plain_worktree_add_refused(self):
        self.assertEqual(decision(bash("git worktree add ../wt", AGENT))["permissionDecision"], "deny")
        for cmd in ("git worktree list", "git worktree remove ../wt", "git worktree prune"):
            with self.subTest(cmd=cmd):
                self.assertEqual(bash(cmd, AGENT).stdout, "")
        p = bash("git worktree add ../wt")
        self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_the_users_own_session_is_still_asked_about_the_rest_of_the_command(self):
        out = decision(bash("git worktree add ../wt && git push --force"))
        self.assertEqual(out["permissionDecision"], "ask")
        self.assertIn("force push", out["permissionDecisionReason"])


class CatHeredoc(unittest.TestCase):
    def test_backticked_mentions_pass(self):
        for cmd in CAT_HEREDOC_MENTIONS:
            with self.subTest(cmd=cmd):
                p = bash(cmd, AGENT)
                self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_a_command_after_the_heredoc_still_asks(self):
        for cmd in CAT_HEREDOC_MENTIONS:
            with self.subTest(cmd=cmd):
                self.assertEqual(decision(bash(cmd + " && git push -f", AGENT))["permissionDecision"], "ask")

    def test_an_unquoted_tag_is_still_scanned(self):
        out = decision(bash('git commit -m "$(cat <<EOF\n`git worktree add ../wt`\nEOF\n)"', AGENT))
        self.assertEqual(out["permissionDecision"], "deny")

    def test_a_command_between_two_heredocs_is_still_seen(self):
        cmd = "x=$(cat <<'EOF'\na\nEOF\ngit reset --hard\ncat <<'EOF'\nb\nEOF\n)"
        self.assertEqual(decision(bash(cmd))["permissionDecision"], "ask")


    def test_a_heredoc_fed_to_a_shell_or_eval_is_still_scanned(self):
        heredocs = {"semicolon": '"$(cat <<\'EOF\'\necho "a; git push -f"\nEOF\n)"',
                    "lone quote": '"$(cat <<\'EOF\'\necho 5"\ngit push -f\nEOF\n)"'}
        for name, heredoc in heredocs.items():
            for runner in ("bash -c ", "sh -c ", "/bin/zsh -lc ", "eval "):
                with self.subTest(body=name, runner=runner):
                    self.assertEqual(decision(bash(runner + heredoc, AGENT))["permissionDecision"], "ask")
            for data in ("git commit -m ", "gh pr create --body ", "git add run.sh && git commit -m "):
                with self.subTest(body=name, data=data):
                    self.assertEqual(bash(data + heredoc, AGENT).stdout, "")

    def test_a_heredoc_that_is_not_a_message_is_still_scanned(self):
        heredoc = "$(cat <<'EOF'\necho `git push --force`\nEOF\n)"
        for cmd in ('bash -c "cd /x && %s"', 'eval "true; %s"', 'echo "%s" | bash', 'ssh h "%s"', 'X="%s"; eval "$X"'):
            with self.subTest(cmd=cmd):
                p = bash(cmd % heredoc, AGENT)
                self.assertTrue(p.stdout, "not asked")
                self.assertEqual(decision(p)["permissionDecision"], "ask")

    def test_a_heredoc_used_as_a_message_stays_data(self):
        heredoc = "$(cat <<'EOF'\nuse `git worktree add ../wt`\nEOF\n)"
        for cmd in ('git commit -m "fix bash guard" -m "%s"', 'gh pr create --title t \\\n  --body "%s"'):
            with self.subTest(cmd=cmd):
                p = bash(cmd % heredoc, AGENT)
                self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_the_other_readers_of_split_lines_keep_the_message(self):
        code = ("import sys; sys.path.insert(0, %r); import moment; print(moment.commit_state(sys.argv[1]))"
                % str(SCRIPT.parent))
        for body, state in (("feat: x", "no-refs"), ("feat: x\n\nRefs: c / 1", "refs")):
            with self.subTest(state=state):
                cmd = 'git commit -m "$(cat <<\'EOF\'\n%s\nEOF\n)"' % body
                p = subprocess.run([sys.executable, "-B", "-c", code, cmd], capture_output=True, text=True)
                self.assertEqual(p.stdout.strip(), state, p.stderr)


class NoSlotScript(unittest.TestCase):
    """Where fcntl is missing (Windows) `agent-hub worktree` cannot run, so the plain command is not refused."""

    def run_without_fcntl(self, cmd):
        code = "import runpy, sys; sys.modules['fcntl'] = None; runpy.run_path(%r, run_name='__main__')" % str(SCRIPT)
        stdin = json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}, **AGENT})
        return subprocess.run([sys.executable, "-c", code], input=stdin, capture_output=True, text=True)

    def test_worktree_add_passes(self):
        p = self.run_without_fcntl("git worktree add ../wt")
        self.assertEqual((p.returncode, p.stdout), (0, ""), p.stderr)

    def test_the_other_guards_still_ask(self):
        p = self.run_without_fcntl("git worktree add ../wt && git push --force")
        self.assertEqual(decision(p)["permissionDecision"], "ask")


class Malformed(unittest.TestCase):
    def test_malformed_input_exits_zero_silently(self):
        for stdin in ["not json", "{", "", "[]", "null", json.dumps({"tool_input": None}),
                      json.dumps({"tool_input": {"command": 5}}), json.dumps({})]:
            with self.subTest(stdin=stdin):
                p = run(stdin)
                self.assertEqual((p.returncode, p.stdout), (0, ""))


class NonUtf8Locale(unittest.TestCase):
    def test_utf8_stdin_under_cp1252_still_asks(self):
        cmd = 'git commit -m "\u0110\u1ed5i" && git push --force'
        stdin = json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}}, ensure_ascii=False).encode("utf-8")
        env = dict(os.environ, PYTHONUTF8="0", PYTHONIOENCODING="cp1252")
        p = subprocess.run([sys.executable, str(SCRIPT)], input=stdin, capture_output=True, env=env)
        out = json.loads(p.stdout.decode("utf-8"))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")


if __name__ == "__main__":
    unittest.main()
