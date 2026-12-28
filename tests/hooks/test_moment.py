"""Tests for plugins/agent-hub/hooks/moment.py, hooks/moments.json and scripts/rule-slice.py (runs under unittest and pytest)."""
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "plugins" / "agent-hub"
HOOKS = PLUGIN / "hooks"
SCRIPT = HOOKS / "moment.py"
RUNNERS_PY = HOOKS / "runners.py"
SLICE = PLUGIN / "scripts" / "rule-slice.py"
CONFIG = json.loads((HOOKS / "moments.json").read_text(encoding="utf-8")) if (HOOKS / "moments.json").exists() else {"moments": []}


def clean_env(**extra):
    """The ambient environment minus everything the hooks read (CLAUDE_*, AGENT_HUB_*), pinned to the repo's plugin tree,
    so the result never depends on the caller (a plain shell, an agent sandbox, an installed plugin's CLAUDE_PLUGIN_ROOT)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_", "AGENT_HUB_"))}
    env["CLAUDE_PLUGIN_ROOT"] = str(PLUGIN)
    env.update(extra)
    return env


with tempfile.TemporaryDirectory() as _probe_dir:
    Path(_probe_dir, 'probe').touch()
    IGNORES_CASE = os.path.exists(os.path.join(_probe_dir, 'PROBE'))   # decides which behaviour a test asserts


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MomentCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="agent-hub-moment-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.races = 0
        patcher = unittest.mock.patch.dict(os.environ, clean_env(AGENT_HUB_STATE_DIR=str(self.tmp)), clear=True)   # in-process loads see it too
        patcher.start()
        self.addCleanup(patcher.stop)

    def env(self, **env_extra):
        return clean_env(AGENT_HUB_STATE_DIR=str(self.tmp), **env_extra)

    def hook(self, event, payload, **env_extra):
        data = payload if isinstance(payload, str) else json.dumps(payload)
        res = subprocess.run([sys.executable, str(SCRIPT), event], input=data, capture_output=True, text=True, env=self.env(**env_extra), timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout) if res.stdout.strip() else {}

    def race(self, event, payloads):
        """One hook process per payload, all released at once by a go file; their parsed outputs."""
        self.races += 1
        go = self.tmp / ("go%d" % self.races)
        wrapper = ("import os, runpy, sys, time\ngo = sys.argv[1]\nopen(go + '.ready.%%d' %% os.getpid(), 'w').close()\n"
                   "while not os.path.exists(go): time.sleep(0.0005)\n"
                   "sys.argv = [%r, %r]\nrunpy.run_path(%r, run_name='__main__')" % (str(SCRIPT), event, str(SCRIPT)))
        procs = [subprocess.Popen([sys.executable, "-c", wrapper, str(go)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, env=self.env()) for _ in payloads]
        for proc, payload in zip(procs, payloads):
            proc.stdin.write(json.dumps(payload))
            proc.stdin.close()
        deadline = time.monotonic() + 30   # every process is up and waiting before the release: no fixed sleep
        while len(list(self.tmp.glob(go.name + ".ready.*"))) < len(procs) and time.monotonic() < deadline:
            time.sleep(0.01)
        go.write_text("go")
        outs = [proc.stdout.read() for proc in procs]
        for proc in procs:
            proc.wait(timeout=30)
        return [json.loads(out) if out.strip() else {} for out in outs]

    def call(self, tool, role="implement", agent="a1", **tool_input):
        payload = {"session_id": "s1", "tool_name": tool, "tool_input": tool_input}
        if role != "main":
            payload.update(agent_id=agent, agent_type="agent-hub:" + role)
        return payload

    def context(self, out):
        return out.get("hookSpecificOutput", {}).get("additionalContext", "")

    def denied(self, out):
        spec = out.get("hookSpecificOutput", {})
        return spec.get("permissionDecisionReason", "") if spec.get("permissionDecision") == "deny" else ""

    def ran_tests(self, role="implement", agent="a1", event="PostToolUse"):
        self.hook(event, self.call("Bash", role, agent, command="python3 -m unittest discover -s tests"))


class Baseline(MomentCase):
    def test_a_code_edit_before_any_test_run_is_refused_twice_then_let_through_with_a_warning(self):
        edit = self.call("Edit", file_path="src/app.py")
        for _ in range(2):
            self.assertIn("has not run the baseline tests yet", self.denied(self.hook("PreToolUse", edit)))
        third = self.hook("PreToolUse", edit)
        self.assertEqual(self.denied(third), "")
        self.assertIn("refused 2 times, then let through", third["systemMessage"])
        self.assertIn("[refs/roles/implement/craft.md § Priorities", self.context(third))
        self.assertNotIn("systemMessage", self.hook("PreToolUse", edit))

    def test_a_finished_test_command_green_or_red_opens_the_edit(self):
        for event in ("PostToolUse", "PostToolUseFailure"):
            agent = "a-" + event
            self.ran_tests(agent=agent, event=event)
            self.assertEqual(self.denied(self.hook("PreToolUse", self.call("Write", agent=agent, file_path="src/app.ts"))), "")

    def test_a_test_command_that_was_only_attempted_does_not_count(self):
        self.hook("PreToolUse", self.call("Bash", command="pytest -q"))
        self.assertNotEqual(self.denied(self.hook("PreToolUse", self.call("Edit", file_path="src/app.py"))), "")

    def test_shell_writes_to_code_are_seen_and_temporary_or_doc_paths_are_not(self):
        heredoc = "python3 - <<'PY'\nopen('src/app.py', 'w').write('x')\nPY"
        for n, command in enumerate(("cat > src/app.py <<'EOF'\nx\nEOF", "sed -i '' 's/a/b/' src/app.py", "echo x | tee src/app.py", heredoc)):
            self.assertNotEqual(self.denied(self.hook("PreToolUse", self.call("Bash", agent="w%d" % n, command=command))), "", command)
        for command in ("cat > .cm-tmp/t1/probe.py <<'EOF'\nx\nEOF", "echo done > notes.md", "grep -c 'a > b' src/app.py", "ls 2>/dev/null"):
            self.assertEqual(self.denied(self.hook("PreToolUse", self.call("Bash", agent="b2", command=command))), "", command)

    def test_a_variable_set_in_the_command_is_resolved_before_the_temporary_check(self):
        for n, command in enumerate(("S=/private/tmp/c/scratchpad; echo x > $S/a.py", "export S=\"/x/scratchpad\" && echo x > \"$S\"/a.py",
                                     "S=/x/scratchpad\nD=${S}/sub\ncat > ${D}/a.py <<'EOF'\nx\nEOF", "S=$TMPDIR/run; echo x | tee $S/a.py")):
            self.assertEqual(self.denied(self.hook("PreToolUse", self.call("Bash", agent="v%d" % n, command=command))), "", command)
        for n, command in enumerate(("R=/repo; echo x > $R/src/app.py", "echo x > $R/src/app.py")):   # an unknown folder may still hold code
            self.assertNotEqual(self.denied(self.hook("PreToolUse", self.call("Bash", agent="u%d" % n, command=command))), "", command)

    def test_only_implement_is_held_to_it(self):
        for role in ("main", "reviewer", "test", "devops"):
            self.assertEqual(self.denied(self.hook("PreToolUse", self.call("Edit", role, file_path="src/app.py"))), "", role)

    def test_blocks_off_turns_the_refusal_into_one_note(self):
        edit = self.call("Edit", file_path="src/app.py")
        first = self.hook("PreToolUse", edit, AGENT_HUB_BLOCKS="0")
        self.assertEqual(self.denied(first), "")
        self.assertIn("has not run the baseline tests yet", self.context(first))
        self.assertNotIn("baseline tests yet", self.context(self.hook("PreToolUse", edit, CLAUDE_PLUGIN_OPTION_HOOK_BLOCKS="off")))

    def test_moments_off_and_bad_input_are_silent(self):
        edit = self.call("Edit", file_path="src/app.py")
        self.assertEqual(self.hook("PreToolUse", edit, AGENT_HUB_MOMENTS="0"), {})
        self.assertEqual(self.hook("PreToolUse", "not json"), {})
        self.assertEqual(self.hook("PreToolUse", {"tool_name": "Edit", "tool_input": {"file_path": "a.py"}}), {})
        self.assertEqual(self.hook("Stop", edit), {})


class BaselineProject(MomentCase):
    """Only a write to a code file of the session's project is held to the baseline run."""
    PROJECT = "/opt/nobody/proj"   # not on disk and not under a temporary folder
    OTHER = "/opt/nobody/other"

    def held(self, number, command=None, cwd=None, tool="Bash", env=None, **tool_input):
        if command is not None:
            tool_input["command"] = command
        payload = dict(self.call(tool, agent="p%d" % number, **tool_input), cwd=cwd or self.PROJECT)
        return self.denied(self.hook("PreToolUse", payload, **(env or {}))) != ""

    def test_baseline_allows_read_only(self):
        for n, command in enumerate((
                "cat src/app.py", "grep -n def src/app.py | head -5", "git diff HEAD -- src/app.py", "sed -n '1,20p' src/app.py",
                "git log --oneline -- src/app.py && git status --porcelain", "rg -n foo src/app.py > /private/tmp/s/out.txt",
                "find . -name '*.py' -not -path './node_modules/*'", "find . -name '*.py' -exec grep -n x {} +", "git ls-files '*.py' | xargs wc -l",
                'for f in src/a.py src/b.py; do wc -l "$f"; done', "git add src/app.py", "pytest --collect-only tests/test_a.py",
                "bash -n scripts/run.sh", "agent-hub store match --files src/app.py", "echo see src/app.py # then > src/app.py",
                "diff src/a.py src/b.py || true", "curl -s https://example.com/lib.js", "python3 -c 'print(open(\"src/app.py\").read())'",
                "while read f; do wc -l \"$f\"; done < src/list.py", "mypy src/app.py", "black --check src/app.py",
                "ruff format --check src/app.py", "node --check src/app.js", "if [ -f src/app.py ]; then echo y; fi")):
            self.assertFalse(self.held(n, command), command)

    def test_baseline_ignores_outside_files(self):
        other = self.OTHER
        self.assertFalse(self.held(0, tool="Edit", file_path=other + "/x.py"))
        self.assertFalse(self.held(1, tool="Write", file_path="../other/x.py"))
        for n, command in enumerate((
                "echo x > %s/x.py" % other, "cd %s && sed -i '' s/a/b/ x.py" % other, "cd /tmp/probe && cat > probe.py <<'EOF'\nx\nEOF",
                "cd %s\npython3 - <<'PY'\nopen('x.py', 'w').write('x')\nPY" % other, "git -C %s checkout -- x.py" % other,
                "mytool %s/x.py" % other, 'D=%s; cp "$D/a.py" $D/b.py' % other, "(cd %s && echo x > x.py)" % other), start=2):
            self.assertFalse(self.held(n, command), command)

    def test_baseline_still_refuses_project_write(self):
        self.assertTrue(self.held(0, tool="Edit", file_path=self.PROJECT + "/src/app.py"))
        for n, command in enumerate((
                "sed -i '' s/a/b/ src/app.py", "sed -i s/a/b/ src/app.py notes.txt", "echo x > src/app.py", "echo x >> %s/src/app.py" % self.PROJECT,
                "cat src/b.py && echo x > src/app.py", "ls; mytool src/app.py", "cat a.txt | tee src/app.py", "mytool --out=src/app.py",
                "black src/app.py", "ruff format src/app.py", "eslint --fix src/a.ts", "mv src/a.py src/b.py", "cp %s/a.py src/new.py" % self.OTHER,
                "rm -f src/app.py", "git checkout -- src/app.py", "python3 scripts/gen.py", "sort -o src/app.py src/app.py",
                "find . -name '*.py' -delete", "find . -name x -exec sed -i s/a/b/ src/app.py ;", "echo $(mytool src/app.py)",
                'echo "$(sed -i s/a/b/ src/app.py)"', 'bash -c "sed -i s/a/b/ src/app.py"',
                "python3 -c \"open('src/app.py', 'w').write('x')\"", "cd src && echo x > app.py", "(cd /tmp && ls); echo x > src/app.py",
                'cd "$SOMEWHERE" && echo x > app.py', "cd %s && echo x > %s/src/app.py" % (self.OTHER, self.PROJECT),
                "git -C %s restore src/app.py" % self.PROJECT, "if true; then mytool src/app.py; fi", "prettier --check --write src/a.ts"), start=1):
            self.assertTrue(self.held(n, command), command)

    def test_more_commands_that_only_read_are_not_held(self):
        for n, command in enumerate((
                "rtk grep -n def src/app.py", "rtk proxy cat src/app.py", "tac src/app.py", "sha1sum src/app.py", "sha512sum src/app.py",
                "cksum src/app.py", "codegraph node src/app.py", "command -v src/app.py", "if command -V src/app.py; then echo y; fi",
                "git hash-object src/app.py", "python3 -m py_compile src/app.py", "python -m compileall src/app.py", "gh pr diff 1 -- src/app.py",
                "gh run view 1 --log src/app.py", "ast-grep -p 'foo($A)' src/app.py", "sg run -p x src/app.py", "cp src/app.py /tmp/b.py",
                "cp -t /tmp/dir src/app.py", "cp src/app.py /tmp/ 2>&1", "tar czf /tmp/x.tgz src/app.py", "tar -cf /tmp/x.tar src/app.py",
                "tar tzf /tmp/x.tgz src/app.py", "tar --list -f /tmp/x.tar src/app.py")):
            self.assertFalse(self.held(n, command), command)

    def test_near_misses_of_the_read_only_commands_are_still_held(self):
        for n, command in enumerate((
                "sort -uo src/app.py src/app.py", "rtk sed -i s/a/b/ src/app.py", "rtk proxy mytool src/app.py", "cp src/a.py src/sub/",
                "cp src/a.py src/b.py 2>&1", "cp src/a.py src/b.py > /private/tmp/s/log", "cp -t src/sub /private/tmp/s/a.py",
                "cp --target-directory=src /private/tmp/s/a.py", 'cp src/a.py "$DEST"', "cp /private/tmp/s/a.py /private/tmp/s/b.py src",
                "ast-grep -p x -r y -U src/app.py", "sg -p x -r y --interactive src/app.py", "gh pr checkout 1 src/app.py",
                "tar xzf /tmp/x.tgz src/app.py", "tar -x -f /tmp/x.tar src/app.py", "tar czf /tmp/x.tgz --remove-files src/app.py",
                "python3 -m black src/app.py")):
            self.assertTrue(self.held(n, command), command)

    def test_a_guessed_write_and_a_certain_write_are_counted_apart(self):
        guessed = dict(self.call("Bash", command="mytool src/app.py"), cwd=self.PROJECT)
        for _ in range(2):
            self.assertIn("has not run the baseline tests yet", self.denied(self.hook("PreToolUse", guessed)))
        third = self.hook("PreToolUse", guessed)
        self.assertEqual(self.denied(third), "")
        self.assertIn("may have edited code", third["systemMessage"])
        self.assertIn("## Risks", self.context(third))
        certain = dict(self.call("Write", file_path="src/app.py"), cwd=self.PROJECT)
        for _ in range(2):
            self.assertIn("has not run the baseline tests yet", self.denied(self.hook("PreToolUse", certain)))
        last = self.hook("PreToolUse", certain)
        self.assertEqual(self.denied(last), "")
        self.assertIn("edited code with no baseline test run", last["systemMessage"])

    def test_redirects_tee_sed_and_script_writes_are_not_spent_by_guessed_ones(self):
        for n, command in enumerate(("echo x > src/app.py", "echo x | tee a.py src/app.py", "sed -i s/a/b/ src/app.py notes.txt",
                                     "python3 -c \"open('src/app.py', 'w').write('x')\"", "mytool src/app.py > src/b.py")):
            for _ in range(3):
                self.hook("PreToolUse", dict(self.call("Bash", agent="c%d" % n, command="mytool src/app.py"), cwd=self.PROJECT))
            self.assertTrue(self.denied(self.hook("PreToolUse", dict(self.call("Bash", agent="c%d" % n, command=command), cwd=self.PROJECT))), command)

    def test_an_exempt_spawn_gets_one_note_for_either_kind_of_write(self):
        self.hook("PostToolUse", self.call("Read", file_path="/repo/.cm-tmp/1.2/progress.yaml"))
        first = self.hook("PreToolUse", dict(self.call("Bash", command="mytool src/app.py"), cwd=self.PROJECT))
        self.assertEqual(self.denied(first), "")
        self.assertIn("has not run the baseline tests yet", self.context(first))
        second = self.hook("PreToolUse", dict(self.call("Write", file_path="src/app.py"), cwd=self.PROJECT))
        self.assertEqual(self.denied(second), "")
        self.assertNotIn("baseline tests yet", self.context(second))

    def test_the_project_is_the_git_root_and_its_registered_worktrees(self):
        main, tree, other = self.tmp / "main", self.tmp / "tree", self.tmp / "other"
        for folder in (main / ".git" / "worktrees" / "tree", main / "docs", tree / "docs", other / ".git"):
            folder.mkdir(parents=True)
        (tree / ".git").write_text("gitdir: %s\n" % (main / ".git" / "worktrees" / "tree"))
        for n, (cwd, path) in enumerate(((main / "docs", "../src/app.py"), (main, "../tree/src/app.py"), (tree / "docs", "../../main/src/app.py"))):
            self.assertTrue(self.held(n, "echo x > " + path, cwd=str(cwd)), path)
        for n, cwd in enumerate((main, tree), start=3):
            self.assertFalse(self.held(n, "echo x > ../other/app.py", cwd=str(cwd)), str(cwd))

    def test_the_project_directory_of_the_session_counts_when_the_shell_is_elsewhere(self):
        env = {"CLAUDE_PROJECT_DIR": self.PROJECT}
        self.assertTrue(self.held(0, "echo x > %s/src/app.py" % self.PROJECT, cwd=self.OTHER, env=env))
        self.assertFalse(self.held(1, "echo x > app.py", cwd=self.OTHER, env=env))

    def test_a_hub_session_holds_its_registered_repos_and_their_worktrees_by_real_path(self):
        # paths stay relative: an absolute one under the temp folder is a temporary file to the hook
        hub, repo, tree, config = self.tmp / "hub", self.tmp / "api", self.tmp / "api-tree", self.tmp / "config"
        for folder in (hub / ".agent-hub", repo / ".git" / "worktrees" / "api-tree", tree, self.tmp / "other" / ".git", config / "agent-hub"):
            folder.mkdir(parents=True)
        (tree / ".git").write_text("gitdir: %s\n" % (repo / ".git" / "worktrees" / "api-tree"))
        (hub / ".agent-hub" / "project.json").write_text(json.dumps({"repos": {"api": {"path": str(repo)}}}))
        (config / "agent-hub" / "projects.json").write_text(json.dumps({"parents": [str(hub)]}))
        env = {"CLAUDE_PROJECT_DIR": str(hub), "CLAUDE_CONFIG_DIR": str(config)}
        for n, path in enumerate(("../api/src/app.py", "../api-tree/src/app.py")):
            self.assertTrue(self.held(n, "echo x > " + path, cwd=str(hub), env=env), path)
        self.assertTrue(self.held(2, tool="Edit", file_path="../api/src/app.py", cwd=str(hub), env=env))
        for n, path in enumerate(("../other/app.py", "../stray.py"), start=3):
            self.assertFalse(self.held(n, "echo x > " + path, cwd=str(hub), env=env), path)
        env["CLAUDE_PROJECT_DIR"] = str(self.tmp / "other")
        self.assertFalse(self.held(5, "echo x > ../api/src/app.py", cwd=str(self.tmp / "other"), env=env))


class LetterCase(MomentCase):
    def test_a_hub_and_a_file_typed_in_another_case_follow_the_file_system(self):
        hub, repo, config = self.tmp / "hub", self.tmp / "api", self.tmp / "config"
        for folder in (hub / ".agent-hub", repo / ".git", config / "agent-hub"):
            folder.mkdir(parents=True)
        (hub / ".agent-hub" / "project.json").write_text(json.dumps({"repos": {"api": {"path": str(repo)}}}))
        (config / "agent-hub" / "projects.json").write_text(json.dumps({"parents": [str(hub)]}))
        typed = str(self.tmp / "HUB")
        os.environ.update(CLAUDE_PROJECT_DIR=typed, CLAUDE_CONFIG_DIR=str(config))
        moment = load(SCRIPT, "moment_case")
        project = moment.session_project(typed)
        held = moment.in_project(str(self.tmp / "API" / "src" / "app.py"), project)
        if IGNORES_CASE:
            self.assertIn(str(repo), project[0])
            self.assertTrue(held)
        else:
            self.assertNotIn(str(repo), project[0])
            self.assertFalse(held)


class Commit(MomentCase):
    MARKS = "Refs: tweak / 1.2\nReview: batch"
    HEREDOC = "$(cat <<'EOF'\nfix(mail): set `Reply-To`\n\n" + MARKS + "\n\nCo-Authored-By: Claude <noreply@anthropic.com>\nEOF\n)"
    GOOD = 'git add -A && git commit -m "%s"' % HEREDOC
    GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}

    def setUp(self):
        super().setUp()
        self.repo = self.tmp / "app"
        self.git("init", "-q", "-b", "main", str(self.repo), at=self.tmp)
        for path in ("src/app.py", "tests/test_app.py", "tests/data/users.json", "tests/README.md", "db/migrations/001_users.sql", "old.txt"):
            self.write(path, "one\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "chore: start")
        self.git("checkout", "-q", "-b", "feat/x")
        self.write("src/app.py", "two\n")
        self.git("add", "-A")

    def git(self, *args, at=None):
        done = subprocess.run(["git", *args], cwd=str(at or self.repo), env=self.env(**self.GIT_ENV), capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def write(self, path, text):
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text(text, encoding="utf-8")

    def commit(self, command, role="implement", at=None, **env_extra):
        payload = {**self.call("Bash", role, command=command), "cwd": str(at or self.repo)}
        return self.hook("PreToolUse", payload, **self.GIT_ENV, **env_extra)

    def refused(self, command, *words, **how):
        with self.subTest(command=command):
            reason = self.denied(self.commit(command, **how))
            self.assertIn("agent-hub: commit refused", reason)
            for word in words:
                self.assertIn(word, reason)

    def passes(self, command, **how):
        with self.subTest(command=command):
            self.assertEqual(self.denied(self.commit(command, **how)), "")

    def test_implement_commit_rules(self):
        marked = 'git commit -m "%s"' % self.HEREDOC
        for command in (marked, self.GOOD, "git commit -m 'feat: x' -m 'Refs: tweak / 1' -m 'Review: batch'",
                        "git add src/app.py && git commit -m 'feat: x\n\n%s'" % self.MARKS, "git commit -F - <<'EOF'\nfeat: x\n\n%s\nEOF" % self.MARKS):
            self.passes(command)
        self.write(".cm-tmp/msg.txt", "feat: x\n\n" + self.MARKS + "\n")
        self.git("reset", "-q")
        self.git("add", "src/app.py")
        self.passes("git commit -F .cm-tmp/msg.txt")
        self.passes("cd %s && git commit -F .cm-tmp/msg.txt" % self.repo, at=self.tmp)
        self.passes("git -C %s %s" % (self.repo, marked[4:]), at=self.tmp)

        for number in range(4):   # never let through after some refusals: an unmarked commit would pass the push gate too
            self.refused("git commit -m 'feat: x %d'" % number, "`Refs:`", "`Review: batch`")
        self.refused("git commit -m 'feat: x\n\nRefs: tweak / 1'", "`Review: batch`")
        self.refused("git commit -m 'feat: x\n\nReview: batch'", "`Refs:`")
        self.refused("git commit -m 'feat: x, Refs: a / 1, Review: batch'")

        self.git("checkout", "-q", "main")
        self.refused(marked, "base branch")
        self.git("checkout", "-q", "--detach")
        self.refused(marked, "no branch")
        self.git("checkout", "-q", "feat/x")
        for command in ("git checkout main && " + marked, "git switch -c other; " + marked, "git stash pop && " + marked):
            self.refused(command, "earlier call")

        for path, text, word in (("db/migrations/002_mail.sql", "new\n", "migration"), ("db/migrations/001_users.sql", "two\n", "migration"),
                                 ("alembic/versions/ab12_mail.py", "new\n", "migration"), ("db/V2__mail.sql", "new\n", "migration"),
                                 ("tests/test_app.py", "two\n", "existing test"), ("tests/data/users.json", "two\n", "existing test")):
            self.write(path, text)
            self.git("add", path)
            self.refused(marked, word, path)
            self.git("reset", "-q", "--hard")
            self.write("src/app.py", "two\n")
            self.git("add", "src/app.py")
        self.git("rm", "-q", "tests/test_app.py")
        self.refused(marked, "existing test", "tests/test_app.py")
        self.git("reset", "-q", "HEAD", "tests/test_app.py")
        self.git("checkout", "-q", "--", "tests/test_app.py")
        self.write("tests/test_mail.py", "new\n")   # a new test is not a changed one
        self.write("tests/README.md", "two\n")
        self.git("add", "-A")
        self.passes(marked)

    def test_a_file_the_same_call_would_stage_counts(self):
        marks = "-m 'x\n\n%s'" % self.MARKS
        self.write("tests/test_app.py", "two\n")
        self.passes("git commit " + marks)   # changed, not staged
        for command in ("git add -A && git commit " + marks, "git commit -a " + marks, "git commit -am 'x\n\n%s'" % self.MARKS,
                        "git commit %s tests/test_app.py" % marks, "git commit --only %s -- tests" % marks):
            self.refused(command, "tests/test_app.py")
        self.refused("git add -f ignored.sql && git commit " + marks, "earlier call")

    def test_a_commit_the_text_does_not_show_is_refused(self):
        marks = "-m 'x\n\n%s'" % self.MARKS
        for command in ('git commit -m "$MSG"', 'git commit -m "$(cat .git/msg)"', "git commit -F missing.txt", "git commit", "git commit --amend --no-edit",
                        "git commit --amend " + marks, "git commit -C HEAD", "git commit --fixup HEAD", 'git commit -F - <<EOF\nx $(date)\n\n%s\nEOF' % self.MARKS,
                        "bash -c \"git commit -m x\"", "eval 'git commit -m x'", "git -C $WHERE commit " + marks, "GIT_DIR=/x git commit " + marks,
                        "git commit %s && git commit -m y" % marks, "python3 -c \"import os; os.system('git commit -m x')\"",
                        "git $(echo commit) -m x", "watch git commit -m x",
                        "git commit-tree HEAD^{tree}", "git revert --no-edit HEAD", "git am 1.patch", "git cherry-pick main", "git cherry-pick --continue"):
            self.refused(command)
        self.git("config", "alias.ci", "commit")
        self.refused("git ci -m x")
        for command in ("git status", "git log --grep commit", "echo 'git commit -m x'", "git cherry-pick --abort", "git revert -n HEAD", "git show HEAD"):
            self.passes(command)

    def test_each_commit_maker_gives_its_flags_their_own_meaning(self):
        for command in ("git am -n 1.patch", "git am --skip", "git cherry-pick --skip"):
            self.refused(command)
        for command in ("git cherry-pick -n main", "git revert -n HEAD", "git revert --no-commit HEAD", "git am --abort", "git am --quit"):
            self.passes(command)
        self.assertIn("write it in an earlier call", self.denied(self.commit("git commit -F missing.txt")))

    def test_only_an_implement_spawn_is_held_to_it_and_blocks_off_makes_it_a_note(self):
        for role in ("main", "devops"):
            self.passes("git commit -m wip", role=role)
        out = self.commit("git commit -m wip", AGENT_HUB_BLOCKS="0")
        self.assertEqual(self.denied(out), "")
        self.assertIn("commit refused", self.context(out))

    def test_a_marked_message_passes_and_brings_the_commit_section_once(self):
        first = self.commit(self.GOOD)
        self.assertEqual(self.denied(first), "")
        self.assertIn("[refs/roles/implement/close-task.md § Commit]", self.context(first))
        self.assertEqual(self.commit(self.GOOD), {})

    def test_forms_of_commit(self):
        mod = load(SCRIPT, "moment")
        cases = {
            "git commit -m 'a' -m 'Refs: x / 1.1'": "refs",
            "git -C repo commit -am 'a\n\nRefs: x / 1.1'": "refs",
            "git -c user.name=a commit --message='a\n\nRefs: x / 1'": "refs",
            "git commit -m 'mentions Refs: inline only'": "no-refs",
            "git commit -m 'a' && git commit -m 'b\n\nRefs: x / 1'": "no-refs",
            "git commit -F msg.txt": "unread",
            "git commit --amend --no-edit": "unread",
            "git commit": "unread",
            "echo 'git commit -m x'": None,
            "git log --grep commit": None,
            "grep -rn 'git commit' docs": None,
        }
        for command, want in cases.items():
            self.assertEqual(mod.commit_state(command), want, command)

    def test_main_thread_commits_are_not_held_to_it(self):
        self.assertEqual(self.denied(self.hook("PreToolUse", self.call("Bash", "main", command="git commit -m wip"))), "")


class Advisory(MomentCase):
    def test_first_python_write_brings_craft_the_language_file_and_the_discipline_slices_once(self):
        self.ran_tests()
        text = self.context(self.hook("PreToolUse", self.call("Edit", file_path="src/app.py")))
        for head in ("[refs/roles/implement/craft.md § Priorities", "[refs/roles/implement/craft.md § Cases and security]", "[rules/code-style/python.md]"):
            self.assertIn(head, text)
        self.assertNotIn("paths:", text.split("[rules/code-style/python.md]")[1][:80])
        self.assertLess(len(text), 9500)
        later = self.context(self.hook("PreToolUse", self.call("Edit", file_path="src/other.py")))   # what did not fit goes out on the next write
        for head in ("§ Naming]", "§ Function and file shape]"):
            self.assertIn(head, later)
        self.assertEqual(self.hook("PreToolUse", self.call("Edit", file_path="src/third.py")), {})

    def test_the_discipline_file_is_read_at_intake_so_only_the_main_thread_is_handed_its_slices(self):
        self.ran_tests()
        seen = "".join(self.context(self.hook("PreToolUse", self.call("Edit", file_path="src/f%d.py" % n))) for n in range(4))
        self.assertNotIn("[rules/code-style/_discipline.md", seen)
        main = "".join(self.context(self.hook("PreToolUse", {**self.call("Edit", "main", file_path="src/f%d.py" % n), "session_id": "m1"})) for n in range(3))
        for head in ("[rules/code-style/_discipline.md § 4. Scope]", "[rules/code-style/_discipline.md § The quality floor]"):
            self.assertEqual(main.count(head), 1, head)

    def test_craft_arrives_whole_at_the_first_writes_with_cases_ahead_of_the_language_style(self):
        self.ran_tests()
        seen = []
        for _ in range(4):
            seen.append(self.context(self.hook("PreToolUse", self.call("Edit", file_path="src/app.py"))))
        for head in ("§ Priorities", "§ Naming]", "§ Function and file shape]", "§ Cases and security]", "[rules/code-style/python.md]"):
            self.assertEqual("".join(seen).count(head), 1, head)
        self.assertLess(seen[0].index("§ Cases and security]"), seen[0].index("[rules/code-style/python.md]"))
        for text in seen:
            self.assertLess(len(text), 9500)

    def test_what_does_not_fit_one_call_goes_out_on_the_next_matching_one(self):
        self.ran_tests()
        seen = ""
        for _ in range(4):
            seen += self.context(self.hook("PreToolUse", self.call("Write", file_path="web/Button.tsx")))
        for head in ("[rules/code-style/typescript.md]", "[rules/code-style/react.md]", "[rules/UI_RULES.md]"):
            self.assertEqual(seen.count(head), 1, head)

    def test_state_is_per_spawn(self):
        self.ran_tests(agent="a1")
        self.ran_tests(agent="a2")
        self.assertIn("python.md", self.context(self.hook("PreToolUse", self.call("Edit", agent="a1", file_path="a.py"))))
        self.assertIn("python.md", self.context(self.hook("PreToolUse", self.call("Edit", agent="a2", file_path="a.py"))))

    def test_role_scoped_moments(self):
        self.assertIn("§ Review shape]", self.context(self.hook("PreToolUse", self.call("Write", "reviewer", agent="r1", file_path="openspec/changes/x/review.md"))))
        self.assertIn("§ Where writing is allowed]", self.context(self.hook("PreToolUse", self.call("Write", "devops", agent="d1", file_path="docs/devops/SERVER-INFO.md"))))
        self.assertIn("§ Lookup order]", self.context(self.hook("PreToolUse", self.call("WebSearch", "research", agent="s1", query="x"))))
        self.assertIn("H1 and H5", self.context(self.hook("PreToolUse", self.call("Bash", "scout", agent="s2", command="grep -rn foo src 2>/dev/null | head -5"))))
        self.assertIn("§ 1.1 Spec Layer", self.context(self.hook("PreToolUse", self.call("Read", "test", agent="t1", file_path="openspec/specs/mail/spec.md"))))
        spec_edit = self.context(self.hook("PreToolUse", self.call("Write", "implement", agent="a9", file_path="openspec/specs/mail/spec.md")))
        self.assertIn("undo this write", spec_edit)
        self.assertNotIn("undo this write", self.context(self.hook("PreToolUse", self.call("Edit", "implement", agent="a10", file_path="openspec/changes/x/tasks.md"))))

    def test_the_layout_table_stays_off_scratch_and_unknown_variable_writes(self):
        commands = ("S=/private/tmp/c/scratchpad; echo x > $S/a.txt", "S=/private/tmp/c/scratchpad; echo x > \"${S}/a.txt\"",
                    "echo x > $OUT/a.txt", "echo x > \"$(mktemp -d)/a.txt\"", "D=$(mktemp -d); echo x > $D/a.txt")
        for n, command in enumerate(commands):
            self.assertEqual(self.hook("PreToolUse", self.call("Bash", "devops", agent="q%d" % n, command=command)), {}, command)
        for n, command in enumerate(("echo x > docs/x.md", "D=docs; echo x > $D/x.md", "echo 'S=/private/tmp/' && echo x > docs/x.md")):
            got = self.hook("PreToolUse", self.call("Bash", "devops", agent="k%d" % n, command=command))
            self.assertIn("§ Where writing is allowed]", self.context(got), command)

    def test_red_results(self):
        fail = self.call("Bash", "test", command="npx playwright test")
        self.assertIn("§ Evidence", self.context(self.hook("PostToolUseFailure", fail)))
        self.assertEqual(self.context(self.hook("PostToolUseFailure", fail)), "")
        red = self.call("Bash", "implement", command="pytest -q")
        self.assertEqual(self.context(self.hook("PostToolUseFailure", red)), "")
        self.hook("PostToolUse", self.call("Edit", "implement", file_path="src/app.py"))
        self.assertIn("red after three attempts", self.context(self.hook("PostToolUseFailure", red)))

    def test_the_counter_speaks_at_the_soft_and_hard_stops_of_each_role(self):
        stops = {"implement": (40, 60), "devops": (40, 60), "reviewer": (40, 60), "test": (60, 80), "brainstorm": (60, 80), "designer": (25, 40)}
        for role, (soft, hard) in stops.items():
            said = {}
            for n in range(1, hard + 2):
                text = self.context(self.hook("PostToolUseFailure" if n % 7 == 0 else "PostToolUse", self.call("Read", role, agent="stops-" + role, file_path="a.md")))
                if text:
                    said[n] = text
            self.assertEqual(sorted(said), ([10] if role == "test" else []) + [soft, hard], role)
            self.assertIn("soft stop", said[soft])
            self.assertIn("hard stop", said[hard])
            self.assertIn("Tool call %d of this spawn" % soft, said[soft])
        for n in range(1, 30):
            self.assertEqual(self.context(self.hook("PostToolUse", self.call("Read", "scout", agent="s1", file_path="a.md"))), "")

    def test_a_compaction_lets_the_main_threads_notes_fire_again(self):
        edit = self.call("Edit", "main", file_path="a.py")
        self.assertIn("python.md", self.context(self.hook("PreToolUse", edit)))
        self.assertEqual(self.hook("PreToolUse", edit), {})
        self.hook("SessionStart", {"session_id": "s1", "source": "compact"})
        self.assertIn("python.md", self.context(self.hook("PreToolUse", edit)))
        self.assertEqual(self.hook("PreToolUse", edit), {})


class Concurrency(MomentCase):
    """Parallel tool calls run their hooks at once: no fact may be lost and no moment or call number given twice."""

    def test_concurrent_calls_of_one_spawn_number_each_call_once(self):
        outs = self.race("PostToolUse", [self.call("Read", "reviewer", agent="r-race", file_path="a.md")] * 50)
        self.assertEqual(sum("soft stop" in self.context(out) for out in outs), 1)
        said = [self.context(self.hook("PostToolUse", self.call("Read", "reviewer", agent="r-race", file_path="a.md"))) for _ in range(15)]
        self.assertEqual([n for n, text in enumerate(said, 51) if text], [60])

    def test_a_finished_test_run_is_never_lost_to_a_concurrent_call(self):
        for round_no in range(5):
            agent = "t-race%d" % round_no
            payloads = [self.call("Bash", agent=agent, command="pytest -q")] + [self.call("Read", agent=agent, file_path="a.py")] * 5
            self.race("PostToolUse", payloads)
            self.assertEqual(self.denied(self.hook("PreToolUse", self.call("Edit", agent=agent, file_path="src/app.py"))), "", round_no)

    def test_concurrent_first_writes_deliver_each_moment_once(self):
        self.ran_tests(agent="w-race")
        outs = self.race("PreToolUse", [self.call("Edit", agent="w-race", file_path="src/a%d.py" % n) for n in range(6)])
        self.assertEqual(sum(self.context(out).count("[rules/code-style/python.md]") for out in outs), 1)

    def test_claimed_reads_a_claim_without_making_one(self):
        code = ("import sys; sys.path.insert(0, %r); import _state; p = {'session_id': 's1', 'agent_id': 'a1'}; "
                "print(_state.claimed(p, 'x'), _state.claimed(p, 'x'), _state.claim(p, 'x'), _state.claimed(p, 'x'), _state.claim(p, 'x'))" % str(HOOKS))
        res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.env(), timeout=30)
        self.assertEqual(res.stdout.split(), ["False", "False", "True", "True", "False"], res.stderr)


class Runners(MomentCase):
    """The baseline gate opens on a test runner that ran as the command word of a shell segment, and only then."""
    counter = 0

    def opens(self, command, event="PostToolUse", **extra):
        Runners.counter += 1
        agent = "g%d" % Runners.counter
        self.hook(event, {**self.call("Bash", agent=agent, command=command), **extra})
        return self.denied(self.hook("PreToolUse", self.call("Edit", agent=agent, file_path="src/app.py"))) == ""

    RUNNERS = (
        "pytest -q", "python3 -m pytest -x", "python3.12 -m pytest", "python -m unittest discover -s tests", "tox -e py312", "nox -s tests",
        "npm test", "npm t", "pnpm test", "yarn test", "bun test", "npm run test", "npx jest --ci", "pnpm exec vitest run", "npx mocha",
        "npx playwright test", "node --test", "deno test", "go test ./...", "cargo test", "cargo nextest run", "./gradlew test", "gradle check",
        "mvn test", "./mvnw verify", "dotnet test", "rspec", "bundle exec rspec", "bundle exec rake", "rake test", "swift test",
        "xcodebuild -scheme App test", "flutter test", "dart test", "mix test", "php artisan test", "phpunit", "composer test", "make test",
        "make check", "make -j4 test", "ctest", "bazel test //...", "./scripts/test-all.sh", "bash scripts/run-tests.sh", "FOO=1 poetry run pytest",
        "uv run pytest", "cd sub && pytest", "PYTHONPATH=. python3 -m pytest", "agent-hub test full", "agent-hub test related lib/a.dart src/b.ts",
    )
    WRAPPED = (
        "timeout 600 pytest", "gtimeout 60 pytest", "nice pytest", "nice -n 10 pytest", "ionice -c3 pytest", "stdbuf -oL pytest", "env -i pytest",
        "env -u X pytest", "if pytest; then echo ok; fi", "for f in a b; do pytest $f; done", "while ! pytest; do sleep 1; done", "! pytest",
    )
    FAMILIES = (
        "npm run test:unit", "pnpm test:unit", "yarn test-e2e", "python manage.py test", "./manage.py test", "coverage run -m pytest",
        "coverage run -m unittest", "hatch test", "rails test", "./vendor/bin/pest", "vendor/bin/phpunit", "just test", "task test", "turbo test",
        "turbo run test", "nx test app", "nx run app:test",
    )
    NOT_TESTS = (
        "npm run lint", "npm run build", "npm run typecheck", "eslint .", "ruff check .", "shellcheck a.sh", "tsc --noEmit", "agent-hub check",
        "python3 tools/check.py ruleset", "cargo check", "cargo clippy", "make", "make -j4", "make build", "make -n test", "pytest --version",
        "pytest -V", "pytest --help", "pytest -h", "pytest --collect-only", "cargo test --list-tests", "npm test --dry-run", "npx jest --version",
        "ls tests", "nice -n 10 ls", "if grep pytest x; then echo ok; fi", "just build", "turbo run build", "nx run app:build", "python manage.py migrate",
        "agent-hub test", "agent-hub test --help", "agent-hub test full --help", "agent-hub test related -h",
    )

    def test_every_runner_family_opens_the_gate(self):
        for command in self.RUNNERS:
            self.assertTrue(self.opens(command), command)

    def test_a_runner_behind_a_wrapper_or_a_shell_keyword_is_still_the_command_word(self):
        mod = load(RUNNERS_PY, "runners_wrapped")
        for command in self.WRAPPED + self.FAMILIES:
            with self.subTest(command=command):
                self.assertTrue(mod.runs_tests(command))

    def test_only_a_test_run_opens_the_gate_not_a_lint_a_build_a_check_or_a_version_call(self):
        mod = load(RUNNERS_PY, "runners_narrow")
        for command in self.NOT_TESTS:
            with self.subTest(command=command):
                self.assertFalse(mod.runs_tests(command))
        for command in ("npm run lint", "eslint .", "ruff check .", "tsc --noEmit", "agent-hub check", "python3 tools/check.py ruleset", "cargo clippy",
                        "make", "make -j4", "npm run typecheck", "shellcheck a.sh"):
            with self.subTest(broad=command):
                self.assertTrue(mod.runs_checks(command))
        for command in ("pytest --version", "make -n test", "ls", "make build"):
            with self.subTest(broad=command):
                self.assertFalse(mod.runs_checks(command))
        for n, command in enumerate(("npm run lint", "make", "cargo check")):
            self.assertFalse(self.opens(command), command)

    def test_a_red_lint_after_an_edit_still_brings_the_red_after_edit_note(self):
        self.hook("PostToolUse", self.call("Edit", agent="l1", file_path="src/app.py"))
        out = self.hook("PostToolUseFailure", self.call("Bash", agent="l1", command="npm run lint"))
        self.assertIn("red after three attempts", self.context(out))

    def test_a_runner_named_in_text_but_not_run_does_not_open_it(self):
        for command in ("grep pytest pyproject.toml", "cat package.json | grep jest", "echo run npm test", "git log --grep=pytest", "cat tests/test.sh", "ls tests"):
            self.assertFalse(self.opens(command), command)

    def test_a_runner_that_never_ran_does_not_count_but_a_red_run_does(self):
        self.assertFalse(self.opens("pytest -q", "PostToolUseFailure", error="Exit code 127\nbash: pytest: command not found"))
        self.assertFalse(self.opens("pytest -q", "PostToolUse", tool_response={"stdout": "", "stderr": "/usr/bin/python3: No module named pytest"}))
        self.assertFalse(self.opens("python3 -m unittest", "PostToolUseFailure", error="No module named unittest"))
        self.assertFalse(self.opens("npm test", "PostToolUseFailure", error="Exit code 127\nsh: jest: command not found"))
        self.assertFalse(self.opens("pytest", "PostToolUse", tool_response="'pytest' is not recognized as an internal or external command"))
        self.assertFalse(self.opens("pytest", "PostToolUseFailure", error="Exit code 127"))
        self.assertTrue(self.opens("pytest -q", "PostToolUseFailure", error="Exit code 1\nFAILED tests/test_a.py::test_b - assert 1 == 2"))

    RAN = (   # (command, payload fields): a runner that ran, whatever else the output says
        ("npm test", {"tool_response": {"stdout": "12 passing", "stderr": "sh: husky: command not found"}}),
        ("pytest && jq .", {"error": "Exit code 127\nbash: jq: command not found\n======= 120 passed in 3s ======="}),
        ("python3 -m pytest", {"error": "Exit code 1\nModuleNotFoundError: No module named 'unittest.mock2'\n1 failed, 3 passed"}),
        ("pytest -q", {"error": "Exit code 1\nE   AssertionError: pytest: command not found\n1 failed"}),
        ("pytest -q", {"error": "Exit code 1\n    assert 'command not found: pytest' in out\n1 failed"}),
        ("pytest -q", {"error": "Exit code 1\n    assert 'No module named pytest' == out\nFAILED tests/test_a.py::test_b"}),
        ("python3 -m unittest", {"error": "Exit code 1\nRan 3 tests in 0.1s\nFAILED (failures=1)"}),
        ("pytest -q", {"error": "Exit code 1\n    assert '(eval):1: command not found: pytest' in out\n1 failed"}),
        ("go test ./... && jq . x.json", {"error": "Exit code 127\nok  \texample.com/pkg\t0.01s\n(eval):1: command not found: jq"}),
        ("node --test && jq .", {"error": "Exit code 127\n\u2139 pass 5\n(eval):1: command not found: jq"}),
    )
    NOT_RAN = (   # a launch that failed
        ("npm test", {"error": "Exit code 1\nnpm error Missing script: \"test\""}),
        ("pnpm test", {"error": "Exit code 1\n ERR_PNPM_NO_SCRIPT  Missing script: test"}),
        ("npx jest", {"error": "Exit code 1\nnpm error could not determine executable to run"}),
        ("make test", {"error": "Exit code 2\nmake: *** No rule to make target 'test'.  Stop."}),
        ("cargo test", {"error": "Exit code 101\nerror: could not find `Cargo.toml` in `/x` or any parent directory"}),
        ("python3 run_tests.py", {"error": "Exit code 2\n/usr/bin/python3: can't open file '/x/run_tests.py': [Errno 2] No such file or directory"}),
        ("./scripts/test-all.sh", {"error": "Exit code 126\nbash: ./scripts/test-all.sh: Permission denied"}),
        ("pytest -q", {"error": "Exit code 127\nbash: line 1: pytest: command not found"}),
        ("pytest -q", {"error": "Exit code 127\nzsh: command not found: pytest"}),
        ("pytest -q 2>&1 | tail -5", {"tool_response": {"stdout": "(eval):1: command not found: pytest", "stderr": ""}}),
        ("pytest -q", {"error": "Exit code 127\nzsh:1: command not found: pytest"}),
        ("pytest -q", {"error": "Exit code 127\n(eval):1: pytest: command not found"}),
        ("pytest -q", {"tool_response": {"stdout": "", "stderr": "sh: 1: pytest: not found"}}),
        ("uv run pytest", {"error": "Exit code 127\nbash: uv: command not found"}),
        ("python3 -m pytest", {"tool_response": {"stdout": "", "stderr": "/usr/bin/python3: No module named pytest"}}),
        ("python3 -m pytest", {"error": "ModuleNotFoundError: No module named 'pytest'"}),
    )

    def test_never_ran_reads_the_shells_own_error_line_for_the_runners_own_name(self):
        mod = load(RUNNERS_PY, "runners_never")
        for command, fields in self.RAN:
            with self.subTest(ran=command, fields=fields):
                self.assertFalse(mod.never_ran({"tool_name": "Bash", "tool_input": {"command": command}, **fields}))
        for command, fields in self.NOT_RAN:
            with self.subTest(not_ran=command, fields=fields):
                self.assertTrue(mod.never_ran({"tool_name": "Bash", "tool_input": {"command": command}, **fields}))

    def test_a_passing_run_with_a_missing_helper_in_its_output_opens_the_gate(self):
        self.assertTrue(self.opens("npm test", "PostToolUse", tool_response={"stdout": "12 passing", "stderr": "sh: husky: command not found"}))
        self.assertFalse(self.opens("npm test", "PostToolUseFailure", error="Exit code 1\nnpm error Missing script: \"test\""))

    def test_a_code_extension_no_runner_can_satisfy_is_not_guarded(self):
        for n, path in enumerate(("web/site.css", "web/index.html", "db/schema.sql", "web/a.scss")):
            self.assertEqual(self.denied(self.hook("PreToolUse", self.call("Edit", agent="u%d" % n, file_path=path))), "", path)
        self.assertNotEqual(self.denied(self.hook("PreToolUse", self.call("Edit", agent="u-py", file_path="src/app.py"))), "")


class Exemptions(MomentCase):
    def test_refusal_texts_promise_no_later_pass(self):
        edit = self.call("Edit", file_path="src/app.py")
        self.assertNotIn("goes through", self.denied(self.hook("PreToolUse", edit)).lower())
        bad = self.call("Bash", command="git commit -m 'x'")
        self.ran_tests(agent="c1")
        reason = self.denied(self.hook("PreToolUse", {**bad, "agent_id": "c1"}))
        self.assertTrue(reason)
        self.assertNotRegex(reason.lower(), r"goes through|let through|third")

    def test_a_resumed_spawn_that_read_its_progress_file_gets_the_baseline_text_once_and_no_deny(self):
        self.hook("PostToolUse", self.call("Read", file_path="/repo/.cm-tmp/1.2/progress.yaml"))
        edit = self.call("Edit", file_path="src/app.py")
        first = self.hook("PreToolUse", edit)
        self.assertEqual(self.denied(first), "")
        self.assertIn("has not run the baseline tests yet", self.context(first))
        self.assertNotIn("baseline tests yet", self.context(self.hook("PreToolUse", self.call("Edit", file_path="src/b.py"))))
        self.assertNotIn("systemMessage", first)

    def test_a_resume_that_read_its_checkpoint_with_cat_is_exempt_too(self):
        for n, command in enumerate(("cat .cm-tmp/1.2/progress.yaml", "head -n 40 /repo/.cm-tmp/1.2/progress.yaml", "less .cm-tmp/t/progress.yaml",
                                     "sed -n '1,40p' .cm-tmp/t/progress.yaml", "cd /repo && cat '.cm-tmp/t/progress.yaml'")):
            agent = "r%d" % n
            self.hook("PostToolUse", self.call("Bash", agent=agent, command=command))
            out = self.hook("PreToolUse", self.call("Edit", agent=agent, file_path="src/app.py"))
            self.assertEqual(self.denied(out), "", command)
            self.assertIn("has not run the baseline tests yet", self.context(out), command)
        for n, command in enumerate(("echo .cm-tmp/t/progress.yaml", "cat src/progress.yaml", "grep x .cm-tmp/t/progress.yaml", "sed 's/a/b/' .cm-tmp/t/progress.yaml")):
            agent = "q%d" % n
            self.hook("PostToolUse", self.call("Bash", agent=agent, command=command))
            self.assertNotEqual(self.denied(self.hook("PreToolUse", self.call("Edit", agent=agent, file_path="src/app.py"))), "", command)

    def test_the_baseline_refusal_asks_to_repeat_the_call_not_the_edit(self):
        reason = self.denied(self.hook("PreToolUse", self.call("Bash", command="cat > src/app.py <<'EOF'\nx\nEOF")))
        self.assertTrue(reason.endswith("Then repeat this call."), reason)

    def test_reading_another_file_or_another_skill_or_a_mere_attempt_exempts_nothing(self):
        self.hook("PostToolUse", self.call("Read", agent="x1", file_path="/repo/src/progress.yaml"))
        self.hook("PostToolUse", self.call("Skill", agent="x1", skill="review"))
        self.hook("PreToolUse", self.call("Read", agent="x1", file_path="/repo/.cm-tmp/1.2/progress.yaml"))
        self.hook("PostToolUse", self.call("Skill", agent="x1", skill="simplify"))
        self.assertNotEqual(self.denied(self.hook("PreToolUse", self.call("Edit", agent="x1", file_path="src/app.py"))), "")

    def test_a_pass_with_warning_tells_the_model_to_report_it_under_risks(self):
        edit = self.call("Edit", file_path="src/app.py")
        for _ in range(2):
            self.hook("PreToolUse", edit)
        third = self.hook("PreToolUse", edit)
        self.assertIn("## Risks", self.context(third))
        self.assertIn("without the baseline test run", self.context(third))


class Unread(MomentCase):
    def test_a_message_built_by_the_shell_is_unread_not_missing(self):
        mod = load(SCRIPT, "moment_unread")
        cases = {
            'git commit -m "$MSG"': "unread",
            'git commit -m "$(cat .git/msg)"': "unread",
            "git commit -m \"$(printf 'fix: x\\n')\"": "unread",
            "git commit -m `cat msg`": "unread",
            "git commit -m 'costs $5 today'": "no-refs",
            "cd $R && git commit -m 'fix $PATH handling'": "no-refs",
            "cd $R && git commit -m 'fix: x\n\nRefs: a / 1'": "refs",
            'cd $R && git commit -m "fix $PATH handling"': "unread",
            "cd $R && git commit -m 'a' -m \"$MSG\"": "unread",
            "git commit -m 'a\n\nRefs: x / 1'": "refs",
            "git commit -m \"fix: x\"": "no-refs",
            "echo '$MSG'; git commit -m \"$MSG\"": "unread",
            "git commit -m 'feat: cost $5 fix'": "no-refs",
        }
        for command, want in cases.items():
            self.assertEqual(mod.commit_state(command), want, command)


class Scope(MomentCase):
    def test_the_layout_moment_reaches_the_agents_that_write_layout_files_only(self):
        write = {"tool_name": "Write", "tool_input": {"file_path": "docs/notes/README.md"}, "session_id": "s1"}
        other = self.hook("PreToolUse", {**write, "agent_id": "z1", "agent_type": "codex:codex-rescue"})
        self.assertEqual(other, {})
        for n, kind in enumerate(("agent-hub:devops", "agent-hub:brainstorm")):
            got = self.hook("PreToolUse", {**write, "agent_id": "z%d" % (n + 2), "agent_type": kind})
            self.assertIn("§ Where writing is allowed]", self.context(got), kind)
        for n, kind in enumerate(("agent-hub:reviewer", "agent-hub:test")):
            self.assertEqual(self.hook("PreToolUse", {**write, "agent_id": "y%d" % n, "agent_type": kind}), {}, kind)
        self.assertEqual(self.hook("PreToolUse", {**write, "session_id": "s2"}), {})


class Output(MomentCase):
    def test_a_prune_that_raises_costs_no_output(self):
        mod = load(SCRIPT, "moment_prune")
        payload = {**self.call("Write", "devops", agent="p1", file_path="docs/notes/README.md")}
        out = io.StringIO()
        with unittest.mock.patch.dict(os.environ, self.env()), unittest.mock.patch("sys.stdin", io.StringIO(json.dumps(payload))), \
                contextlib.redirect_stdout(out), unittest.mock.patch.object(mod._state, "prune_sometimes", side_effect=OSError("boom")):
            mod.main(["PreToolUse"])
        self.assertIn("Where writing is allowed", out.getvalue())


class Config(unittest.TestCase):
    def setUp(self):
        patcher = unittest.mock.patch.dict(os.environ, clean_env(), clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_slice_resolves_and_every_moment_fits_the_context_cap(self):
        slicer, mod = load(SLICE, "rule_slice"), load(SCRIPT, "moment")
        ids = [m["id"] for m in CONFIG["moments"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 19)
        for moment in CONFIG["moments"]:
            self.assertRegex(moment["id"], r"^[a-z0-9-]{1,60}$")   # it becomes part of a marker file name
            self.assertIn(moment["on"], ("write", "touch", "bash", "commit", "web", "fail", "calls"), moment["id"])
            self.assertTrue(moment.get("slices") or moment.get("note"), moment["id"])
            text = mod.render(moment, slicer)
            self.assertTrue(text, "a slice of %s does not resolve" % moment["id"])
            self.assertLess(len(text), CONFIG["limits"]["max_chars"], moment["id"])

    def test_slices(self):
        slicer = load(SLICE, "rule_slice")
        text = slicer.slice_text(str(PLUGIN), "refs/turn-budget.md#The ceiling")
        self.assertTrue(text.startswith("## The ceiling\n"))
        self.assertNotIn("## The context backstop", text)
        self.assertIn("**Soft stop, 40 tool calls**", text)
        for bad in ("refs/turn-budget.md#No such heading", "refs/absent.md", "../../README.md", "#The ceiling"):
            with self.assertRaises(slicer.NoSlice):
                slicer.slice_text(str(PLUGIN), bad)
        res = subprocess.run([sys.executable, str(SLICE), "refs/turn-budget.md#Nope"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 2)
        res = subprocess.run([sys.executable, str(SLICE), "rules/code-style/python.md"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0)
        self.assertFalse(res.stdout.startswith("---"))

    def test_hooks_json_wires_the_four_events_and_pairs_no_if_with_a_multi_tool_matcher(self):
        hooks = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        for event in ("PreToolUse", "PostToolUse", "PostToolUseFailure"):
            commands = [h["command"] for g in hooks[event] for h in g["hooks"]]
            self.assertIn('python3 "${CLAUDE_PLUGIN_ROOT}/hooks/moment.py" ' + event, commands)
        compact = [h["command"] for g in hooks["SessionStart"] if g.get("matcher") == "compact" for h in g["hooks"]]
        self.assertIn('python3 "${CLAUDE_PLUGIN_ROOT}/hooks/moment.py" SessionStart', compact)
        for groups in hooks.values():
            for group in groups:
                for handler in group["hooks"]:
                    if "if" in handler:   # an `if` names one tool: a matcher of several tools would leave the others unfiltered
                        self.assertRegex(group.get("matcher", ""), r"^\w+$", handler["command"])

    def test_the_hook_keeps_no_read_modify_write_state(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"_state\.(?:load|save|state_file)\(", source))


if __name__ == "__main__":
    unittest.main()
