"""Unit and security tests for plugins/agent-hub/hooks/git_guard.py (runs under unittest and pytest)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_docs_gate import confirm_done, make_ready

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
    # outside any repository: the answer must not depend on the commits of the checkout the tests run in
    return subprocess.run([sys.executable, str(SCRIPT)], input=stdin, capture_output=True, text=True, cwd=tempfile.gettempdir())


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
        return subprocess.run([sys.executable, "-c", code], input=stdin, capture_output=True, text=True, cwd=tempfile.gettempdir())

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


MARKED = "feat: tweak\n\nRefs: c / 1\nReview: batch"
DEVOPS = {"agent_id": "a2", "agent_type": "agent-hub:devops"}
FOREIGN = {"agent_id": "a3", "agent_type": "general-purpose"}
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


class BatchGate(unittest.TestCase):
    """main <- feat (one marked commit), plain (one unmarked), spike/idea; origin holds main."""

    def setUp(self):
        made = tempfile.TemporaryDirectory()
        self.addCleanup(made.cleanup)
        self.top = Path(made.name).resolve()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_ENV, HOME=str(self.top), CLAUDE_PLUGIN_DATA=str(self.top / "data"))
        self.repo = self.top / "app"
        self.git("init", "-q", "--bare", "-b", "main", str(self.top / "origin.git"), at=self.top)
        self.git("init", "-q", "-b", "main", str(self.repo), at=self.top)
        self.git("remote", "add", "origin", str(self.top / "origin.git"))
        self.commit("start", "chore: start")
        self.git("push", "-q", "-u", "origin", "main")
        for branch, message in (("plain", "feat: plain"), ("spike/idea", "spike: try"), ("feat", MARKED)):
            self.git("checkout", "-q", "-b", branch, "main")
            self.commit(branch.replace("/", "-"), message)

    def git(self, *args, at=None):
        done = subprocess.run(["git", *args], cwd=str(at or self.repo), env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, name, message):
        (self.repo / name).write_text(name, encoding="utf-8")
        self.git("add", name)
        self.git("commit", "-q", "-m", message)

    def hook(self, cmd, sender=DEVOPS, at=None):
        stdin = json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(at or self.repo), **sender})
        p = subprocess.run([sys.executable, "-B", str(SCRIPT)], input=stdin, capture_output=True, text=True, env=self.env, cwd=str(self.top))
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return decision(p) if p.stdout else None

    def refused(self, cmd, *words, on="feat", **how):
        self.git("checkout", "-q", on)
        with self.subTest(cmd=cmd, on=on):
            out = self.hook(cmd, **how)
            self.assertIsNotNone(out, "not refused")
            self.assertEqual(out["permissionDecision"], "deny")
            self.assertTrue(out["permissionDecisionReason"].startswith("agent-hub git guard: "))
            for word in words:
                self.assertIn(word, out["permissionDecisionReason"])

    def passes(self, cmd, on="feat", **how):
        self.git("checkout", "-q", on)
        with self.subTest(cmd=cmd, on=on):
            self.assertIsNone(self.hook(cmd, **how))

    def close_batch(self, branch="feat"):
        sha = self.git("rev-parse", branch)
        folder = self.repo / ".git" / "agent-hub-batch"
        folder.mkdir(exist_ok=True)
        (folder / ("closed-" + sha)).write_text(json.dumps({"head": sha, "time": 0}), encoding="utf-8")

    def test_unreviewed_batch_cannot_leave(self):
        for cmd in ("git push", "git push origin feat", "git push -u origin HEAD", "git push origin feat:other", "git push origin HEAD:main",
                    "git push --force-with-lease origin feat", "git push --all origin", "git push --mirror", "git push origin 'refs/heads/*'",
                    "git fetch && git push origin feat", 'git push origin "$(git branch --show-current)"', "B=feat; git push origin $B",
                    "gh pr create --fill", "gh pr merge --squash", "gh pr merge feat --squash", "glab mr merge feat"):
            self.refused(cmd, "Review: batch", "agent-hub batch close")
        for cmd in ("git push origin feat", "git tag v1 feat && git push origin v1", "git checkout feat && git push"):
            self.refused(cmd, "Review: batch", on="plain")
        for cmd in ("git merge feat", "git merge --no-ff -m 'merge it' feat", "git merge --squash feat", "git pull . feat", "git rebase feat",
                    "git cherry-pick feat", "git reset --hard feat", "git merge plain feat"):
            self.refused(cmd, "Review: batch", on="main")
        for cmd in ("git checkout main && git merge feat", "git switch main; git merge feat", "git branch -f main feat", "git checkout -B main feat",
                    "git fetch . feat:main", "git update-ref refs/heads/main feat"):
            self.refused(cmd, "Review: batch", on="plain")
        for cmd in ("git -C %s push" % self.repo, "cd %s && git push" % self.repo, "bash -c 'cd %s; git push'" % self.repo,
                    "bash <<'EOF'\ncd %s\ngit push\nEOF" % self.repo, "timeout 60 git -C %s push" % self.repo):
            self.refused(cmd, "Review: batch", at=self.top)
        for sender in (AGENT, FOREIGN):
            self.refused("git push", sender=sender)

        for cmd in ("git push origin plain", "git push origin main", "git push origin --delete old", "git push origin :old", "git push --dry-run",
                    "git status", "git commit -m 'later: git push origin feat'", "gh pr view 3", "git merge plain", "git fetch origin"):
            self.passes(cmd)
        self.passes("git merge feat", on="plain")   # not the base branch
        self.passes("git merge plain", on="main")
        self.passes("git merge --abort", on="main")
        for cmd in ("git push", "git push origin feat:main", "gh pr merge 12 --squash", "git checkout main && git merge feat"):
            self.passes(cmd, sender={})   # the user's own session

        self.close_batch()
        for cmd in ("git push", "git push origin feat:main", "git checkout main && git merge feat", "gh pr merge feat --squash"):
            self.passes(cmd)
        self.commit("later", MARKED)
        self.refused("git push", "1 commit(s)")

    def test_a_push_the_text_does_not_show_is_refused(self):
        for cmd in ("git push origin $BRANCH", "git --git-dir=/elsewhere/.git push", "GIT_DIR=/elsewhere git push", "git -C $WHERE push",
                    "cd $WHERE && git push", "cd /no/such/folder && git push", "gh pr merge 12 --squash", "gh pr merge feat -R o/r",
                    "gh api -X PUT repos/o/r/pulls/12/merge", "git commit -F note.txt && git push", "echo feat | xargs git push origin",
                    "git send-pack origin feat"):
            self.refused(cmd, "cannot be checked", on="plain")
        for cmd in ('git commit -m "$(cat note.txt)" && git push', 'git commit -m "$NOTE" && git push', "git commit --amend --no-edit && git push",
                    "git am 1.patch && git push", "git fetch origin feat && git merge FETCH_HEAD"):
            self.refused(cmd, "cannot be checked", on="plain")
        self.passes("git commit -m 'feat: read_only flag' && git push", on="plain")
        self.git("config", "alias.out", "push origin")
        self.refused("git out feat", "Review: batch")
        self.git("config", "alias.ship", "!git push origin feat")
        self.refused("git ship", "Review: batch")

    def test_commits_gathered_earlier_in_the_command_count(self):
        for cmd in ("git merge feat && git push", "git rebase feat && git push", "git pull . feat && git push", "git cherry-pick feat; git push",
                    "git reset --hard feat && git push", "git branch -f copy feat && git push origin copy", "git branch -M feat copy; git push origin copy",
                    "git checkout -b copy feat && git push", "git fetch . feat:copy && git push origin copy",
                    "git update-ref refs/heads/copy feat; git push origin copy"):
            self.refused(cmd, "Review: batch", on="plain")

    def test_a_checkout_that_does_not_switch_does_not_hide_the_branch(self):
        for cmd in ("git checkout main -- start && git push", "git checkout main start && git push",   # files, not a switch
                    "git checkout main; git push", "git checkout main || git push", "git checkout main\ngit push"):   # it may fail
            self.refused(cmd, "Review: batch")
        self.refused("git checkout plain; git merge feat", "Review: batch", on="main")
        self.passes("git checkout main && git push")
        self.passes("git checkout -b next main; git push -u origin next", on="plain")

    def test_code_and_tools_that_run_a_push_are_read(self):
        for cmd in ("python3 -c \"import os; os.system('git push origin feat')\"", "find . -maxdepth 0 -exec git push origin feat ';'",
                    "echo 'git push origin feat' | sh", "sh <<< 'git push origin feat'", "eval 'git push origin feat'", "(git push origin feat)",
                    "if true; then git push origin feat; fi", "echo $(git push origin feat)", "GIT_TRACE=1 nohup git push origin feat > log 2>&1 &",
                    "git \\\n push origin feat", "rtk git push origin feat", "/usr/bin/git push origin feat", "git -c user.name=x push origin feat",
                    "trap 'git push origin feat' 0", "watch git push origin feat", "script -q /dev/null git push origin feat", "g\\it push origin feat",
                    "G='git push origin feat'; $G", "git $(echo push) origin feat", "sh -c \"$(printf 'git push origin feat')\""):
            self.refused(cmd, "Review: batch", on="plain")
        self.close_batch()
        for cmd in ("git $(echo push) origin feat", "watch git status"):
            self.passes(cmd)

    def test_the_usual_merge_and_push_of_reviewed_work_passes(self):
        self.close_batch()
        for cmd in ("git checkout main && git pull && git merge --no-ff feat && git push", "git fetch origin && git rebase origin/main",
                    "git pull --rebase origin main && git push", "git push origin feat && gh pr create --fill",
                    "git fetch origin main:main", "git reset --soft HEAD~1"):
            self.passes(cmd)
        self.git("branch", "spike/empty", "main")   # a spike with no commit of its own does not make main a spike
        self.passes("git merge main", on="plain")

    def test_a_record_that_cannot_be_read_refuses(self):
        self.close_batch()
        record = next((self.repo / ".git" / "agent-hub-batch").iterdir())
        record.write_text("{", encoding="utf-8")
        self.refused("git push")

    def test_what_the_remote_base_has_is_not_counted_again(self):
        self.git("push", "-q", "origin", "feat:main")   # merged before the gate existed
        self.git("fetch", "-q", "origin")
        self.passes("git push origin feat")

    def test_the_registered_base_branch_counts_as_the_base(self):
        self.git("branch", "develop", "main")
        self.git("push", "-q", "origin", "develop")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/develop")
        self.refused("git merge feat", "Review: batch", on="develop")

    def test_a_folder_outside_a_repository_is_left_to_git(self):
        self.passes("git push", at=self.top)

    def test_spike_never_merged(self):
        self.git("push", "-q", "origin", "spike/idea")
        self.git("branch", "copy", "spike/idea")
        for on in ("main", "plain"):
            for cmd in ("git merge spike/idea", "git merge --squash spike/idea", "git merge origin/spike/idea", "git merge copy",
                        "git cherry-pick spike/idea", "git rebase spike/idea", "git pull origin spike/idea",
                        "git merge refs/heads/spike/idea"):
                self.refused(cmd, "spike", on=on)
        self.refused("git merge -", "cannot be checked", on="main")
        for cmd in ("gh pr merge spike/idea --squash", "gh pr merge", "git push origin spike/idea:main", "git checkout main && git merge spike/idea"):
            self.refused(cmd, "spike", on="spike/idea")
        self.refused("git merge spike/idea", "spike", on="main", sender=AGENT)
        self.passes("git merge spike/idea", on="main", sender={})   # the user's own session
        self.passes("git push origin spike/idea", on="spike/idea")   # kept, not merged
        self.passes("git merge plain", on="spike/idea")


class FeatureGate(unittest.TestCase):
    """A registered project hub/ with the repo hub/app, and origin holding main."""

    SIX = tuple("f%d" % n for n in range(6))
    SENDS = ("gh pr create --fill", "gh pr merge feat --squash", "glab mr create", "git checkout main && git merge feat")

    def setUp(self):
        made = tempfile.TemporaryDirectory()
        self.addCleanup(made.cleanup)
        self.top = Path(made.name).resolve()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_ENV, HOME=str(self.top), CLAUDE_PLUGIN_DATA=str(self.top / "data"), CLAUDE_CONFIG_DIR=str(self.top / "cfg"))
        self.hub = self.top / "hub"
        self.repo = self.hub / "app"
        self.project()
        self.git("init", "-q", "--bare", "-b", "main", str(self.top / "origin.git"), at=self.top)
        self.git("init", "-q", "-b", "main", str(self.repo), at=self.top)
        self.git("remote", "add", "origin", str(self.top / "origin.git"))
        self.commit("start", "chore: start")
        self.git("push", "-q", "-u", "origin", "main")

    git = BatchGate.git
    hook = BatchGate.hook

    def project(self, **more):
        (self.hub / ".agent-hub").mkdir(parents=True, exist_ok=True)
        data = {"repos": {"app": {"path": str(self.repo), "base_branch": "main"}}, **more}
        (self.hub / ".agent-hub" / "project.json").write_text(json.dumps(data), encoding="utf-8")

    def commit(self, names, message):
        for name in (names,) if isinstance(names, str) else names:
            (self.repo / name).write_text(name, encoding="utf-8")
            self.git("add", name)
        self.git("commit", "-q", "-m", message)

    def feature_branch(self, message="feat: x\n\nRefs: demo / 1.1", names="x"):
        self.git("checkout", "-q", "-b", "feat", "main")
        self.commit(names, message)

    def unready(self, record=None):
        folder = self.hub / ".agent-hub" / "docs" / "demo"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "yeu-cau.yaml").write_text("title: T\n", encoding="utf-8")
        if record is not None:
            (folder / "feature.yaml").write_text(record, encoding="utf-8")

    def assert_refused(self, *words, commands=SENDS):
        for cmd in commands:
            with self.subTest(cmd=cmd):
                self.git("checkout", "-q", "feat")
                out = self.hook(cmd)
                self.assertIsNotNone(out, "not refused")
                self.assertEqual(out["permissionDecision"], "deny")
                for word in words:
                    self.assertIn(word, out["permissionDecisionReason"])

    def assert_passes(self):
        for cmd in self.SENDS:
            with self.subTest(cmd=cmd):
                self.git("checkout", "-q", "feat")
                self.assertIsNone(self.hook(cmd))

    def test_a_record_that_is_not_ready_cannot_leave(self):   # AC-3.2-1
        self.unready()
        self.feature_branch()
        self.assert_refused("demo", "FAIL lane", "FAIL D1")
        self.assertIsNone(self.hook("git push origin feat"))
        self.assertIsNone(self.hook("gh pr create --fill", sender={}))   # the user's own session

    def test_a_ready_record_leaves(self):
        make_ready(self.hub, "demo")
        self.feature_branch()
        self.assert_passes()

    def test_an_exempt_lane_leaves(self):
        self.unready("lane: hotfix\n")
        self.feature_branch(names=self.SIX)
        self.assert_passes()

    def test_small_work_without_a_record_leaves(self):
        self.feature_branch("fix: typo", names=self.SIX[:5])
        self.assert_passes()

    def test_hotfix_commits_without_a_record_leave(self):
        self.feature_branch("hotfix(api): stop the crash", names=self.SIX)
        self.assert_passes()

    def test_larger_work_without_a_record_is_refused(self):
        self.feature_branch("feat: big", names=self.SIX)
        self.assert_refused("Refs: <slug>")

    def test_hotfix_commits_naming_an_unready_record_leave(self):
        self.unready()
        self.feature_branch("hotfix(api): stop the crash\n\nRefs: demo / 1.1", names=self.SIX)
        self.assert_passes()

    def test_a_merge_commit_does_not_end_the_hotfix_exemption(self):
        self.git("checkout", "-q", "-b", "side", "main")
        self.commit("side", "hotfix: side")
        self.feature_branch("hotfix(api): stop the crash", names=self.SIX)
        self.git("merge", "-q", "--no-ff", "-m", "Merge branch side", "side")
        self.assert_passes()

    def test_the_file_bound_is_per_commit(self):
        self.feature_branch("fix: one", names=self.SIX[:4])
        self.commit(("g1", "g2", "g3"), "fix: two")
        self.assert_passes()
        self.git("checkout", "-q", "feat")
        self.commit(tuple("h%d" % n for n in range(6)), "feat: big")
        self.assert_refused("Refs: <slug>")

    def test_a_reset_is_not_judged_as_entering_the_base(self):
        self.unready()
        self.feature_branch()
        for cmd in ("git checkout main && git reset --soft feat", "git checkout main && git reset --keep feat"):
            with self.subTest(cmd=cmd):
                self.git("checkout", "-q", "feat")
                self.assertIsNone(self.hook(cmd))

    def test_a_push_to_the_base_branch_is_judged(self):
        self.unready()
        self.feature_branch()
        self.assert_refused("demo", commands=("git push origin feat:main", "git push origin HEAD:refs/heads/main"))
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "feat")   # the user merged it themselves
        for cmd in ("git push", "git push origin main", "git push --all origin"):
            with self.subTest(cmd=cmd):
                self.assertIn("demo", self.hook(cmd)["permissionDecisionReason"])
        self.assertIsNone(self.hook("git push origin feat"))

    def test_a_hotfix_pushed_to_the_base_leaves(self):
        self.unready()
        self.feature_branch("hotfix: now\n\nRefs: demo / 1.1", names=self.SIX)
        self.assertIsNone(self.hook("git push origin feat:main"))

    def test_the_head_of_a_pull_request_is_found_on_the_branch_or_the_remote(self):
        self.unready()
        self.feature_branch()
        self.git("push", "-q", "origin", "feat:far")
        self.git("fetch", "-q", "origin")
        self.git("checkout", "-q", "main")
        for head in ("feat", "far", "someone:feat"):
            with self.subTest(head=head):
                self.assertIn("demo", self.hook("gh pr create --head %s" % head)["permissionDecisionReason"])
        self.assertIn("not known here", self.hook("gh pr create --head nowhere")["permissionDecisionReason"])

    def test_a_pull_request_head_is_not_resolved_outside_the_record_gate(self):
        self.project(docs="off")
        self.assertIsNone(self.hook("gh pr create --head someone:nowhere"))

    def test_an_exempt_lane_the_user_did_not_confirm_is_not_exempt(self):
        make_ready(self.hub, "demo", lane="L2")
        confirm_done(self.top / "cfg", self.hub, "demo")
        self.write_record("lane: hotfix\n")
        self.feature_branch(names=self.SIX)
        self.assert_refused("demo", commands=("gh pr create --fill",))

    def write_record(self, text):
        (self.hub / ".agent-hub" / "docs" / "demo" / "feature.yaml").write_text(text, encoding="utf-8")

    def test_a_refs_line_naming_no_docs_set_does_not_count(self):
        self.feature_branch("feat: big\n\nRefs: nowhere / 1.1", names=self.SIX)
        self.assert_refused("Refs: <slug>")

    def test_docs_off_leaves(self):
        self.project(docs="off")
        self.unready()
        self.feature_branch(names=self.SIX)
        self.assert_passes()

    def old_set(self, since):
        make_ready(self.hub, "demo")
        (self.hub / ".agent-hub" / "docs" / "demo" / "feature.yaml").unlink()
        self.project(feature_gate_from=since)

    def test_a_legacy_set_needs_no_record_to_leave(self):
        self.old_set("2026-12-16")
        self.feature_branch()
        self.assert_passes()

    def test_a_change_older_than_the_gate_needs_no_record_to_leave(self):
        self.old_set("2026-11-15")
        self.feature_branch()
        folder = self.repo / "openspec" / "changes" / "demo"
        folder.mkdir(parents=True)
        (folder / "tasks.md").write_text("- [x] 1.1 done\n", encoding="utf-8")
        (folder / ".openspec.yaml").write_text("created: 2026-11-01\n", encoding="utf-8")
        self.assert_passes()

    def test_what_any_base_of_the_remote_has_is_not_leaving(self):
        self.project(repos={"app": {"path": str(self.repo), "base_branch": "dev"}})
        self.git("push", "-q", "origin", "main:dev")
        self.commit(self.SIX, "feat: released")
        self.git("push", "-q", "origin", "main")
        self.feature_branch("fix: typo")
        self.assertIsNone(self.hook("git push origin feat:main"))

    def test_a_base_push_or_a_pull_request_after_a_commit_waits_for_a_later_call(self):
        make_ready(self.hub, "demo")
        self.feature_branch()
        commit = "git commit --allow-empty -m 'fix: x' && "
        self.assert_refused("push in a later call", commands=[commit + send for send in (
            "git push origin feat:main", "git push origin HEAD:main", "gh pr create --fill", "git push --all origin")])
        self.assertIsNone(self.hook(commit + "git push origin feat"))
        self.project(docs="off")
        self.assertIsNone(self.hook(commit + "git push origin feat:main"))

    def test_a_bare_push_to_an_upstream_base_branch_is_judged(self):
        self.unready()
        self.feature_branch()
        self.git("branch", "-q", "--set-upstream-to=origin/main")
        self.assertIsNone(self.hook("git push"))
        self.git("config", "push.default", "upstream")
        self.assert_refused("demo", commands=("git push", "git push origin"))

    def test_a_fault_in_the_record_check_refuses_and_says_why(self):
        self.unready("a: [")
        self.feature_branch()
        self.assert_refused("feature.yaml", commands=("gh pr create --fill",))


if __name__ == "__main__":
    unittest.main()
