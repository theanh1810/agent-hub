"""Tests for plugins/agent-hub/hooks/return_check.py and scripts/return-check.py (runs under unittest and pytest)."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLUGIN = REPO / "plugins" / "agent-hub"
HOOK = PLUGIN / "hooks" / "return_check.py"
SCRIPT = PLUGIN / "scripts" / "return-check.py"
SIX = "## Understanding\nfix the header\n## Files\n- src/mail.py\n## Changes / Plan\nset Reply-To\n## Validation\n`pytest -q` exit 0\n## Risks\n- none\n## Next Step\nreview\n"


def report(role, model, obj, sections=SIX):
    return "[%s · model: %s]\n%s```json\n%s\n```\n" % (role, model, sections, json.dumps(obj, indent=2))


IMPLEMENT = {"status": "completed", "task_id": "1.2", "summary": "done", "pattern_reference": "src/mail.py:40",
             "extra": {"files_modified": 1, "test_results": {"total": 3, "passed": 3, "failed": 0,
                                                             "commands": [{"cmd": "pytest -q", "exit": 0, "evidence_path": ".cm-tmp/1.2/test.log"}]}}}
SCOUT = {"status": "completed", "mode": "scan", "hits": [], "handoff": {"understanding": "", "files_touched_or_referenced": [],
                                                                         "changes_or_findings": "", "validation_done": "", "risks": [], "next_step": ""}}
BRIEF_WITH_REFS = 'sub_question: hook cap\n"doc_sources": ["search: hook cap"], "cache_refs": ["research-cache/tool-x-hooks.md"]'


def load_checker():
    spec = importlib.util.spec_from_file_location("return_check_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_transcript(path, brief, tools=(), meta_first=False):
    """A subagent transcript as Claude Code writes it: the brief is the first user line that is not meta."""
    lines = [{"type": "user", "isMeta": True, "timestamp": "2026-11-23T00:59:00.000Z", "message": {"role": "user", "content": "cache_refs: [\"research-cache/meta.md\"]"}}] if meta_first else []
    lines.append({"type": "user", "timestamp": "2026-11-23T01:00:00.000Z", "message": {"role": "user", "content": brief}})
    lines += [{"type": "assistant", "message": {"model": "claude-sonnet-4-6", "id": "m%d" % n,
                                                "content": [{"type": "tool_use", "id": "t%d" % n, "name": name, "input": {}}]}} for n, name in enumerate(tools)]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return path


class Shape(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="agent-hub-return-")
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name).resolve()
        self.check = load_checker().problems

    def test_conforming_returns_have_no_problem(self):
        self.assertEqual(self.check(report("implement", "sonnet", IMPLEMENT), "implement", str(self.cwd)), [])
        self.assertEqual(self.check(report("brainstorm", "opus", {"status": "needs_user_input", "user_questions": []}), "brainstorm", str(self.cwd)), [])
        self.assertEqual(self.check("[scout · model: sonnet]\n" + json.dumps(SCOUT), "scout", str(self.cwd)), [])
        self.assertEqual(self.check(report("implement", "sonnet", IMPLEMENT).replace("```json", "```jsonc"), "implement", str(self.cwd)), [])

    def test_each_missing_part_is_named(self):
        good = report("implement", "sonnet", IMPLEMENT)
        cases = {
            good.replace("[implement · model: sonnet]", "**[implement · model: sonnet]**"): "line 1 must be exactly `[implement · model: sonnet]`",
            good.replace("model: sonnet", "model: opus"): "line 1 must be exactly `[implement · model: sonnet]`",
            good.replace("## Risks\n- none\n", ""): "section `## Risks` is missing or out of order",
            good.replace("## Files", "## Validation").replace("## Validation\n`pytest", "## Files\n`pytest"): "section `## Changes / Plan` is missing or out of order",
            good.split("```json")[0]: "must end with one fenced ```json block",
            good.replace('"status": "completed"', '"status": "completed", // done'): "does not parse as JSON",
            good.replace('"status": "completed"', '"status": "done"'): "`status` must be one of: completed, in_progress",
            good.replace('"src/mail.py:40"', '"see the mail module"'): "`pattern_reference` must be the `file:line`",
            good.replace('"cmd": "pytest -q",', ""): "`extra.test_results.commands[]` must list",
        }
        for text, want in cases.items():
            found = self.check(text, "implement", str(self.cwd))
            self.assertTrue(any(want in line for line in found), (want, found))

    def test_the_model_that_ran_wins_over_the_agent_file(self):
        opus = report("implement", "opus", IMPLEMENT)
        self.assertEqual(self.check(opus, "implement", str(self.cwd), model="opus"), [])
        self.assertNotEqual(self.check(opus, "implement", str(self.cwd)), [])

    def test_a_blocking_status_is_held_to_the_shape_only(self):
        self.assertEqual(self.check(report("reviewer", "opus", {"status": "needs_user_input"}), "reviewer", str(self.cwd)), [])

    def test_reviewer_needs_a_verdict_word_and_a_review_file_with_a_round_section(self):
        obj = {"status": "completed", "verdict": "LGTM", "review_file": "review.md ## Round 1 · independent"}
        found = self.check(report("reviewer", "opus", obj), "reviewer", str(self.cwd))
        self.assertEqual(len(found), 2, found)
        (self.cwd / "review.md").write_text("# Review\n\n## Round 1 · independent\n", encoding="utf-8")
        obj["verdict"] = "needs_changes"
        self.assertEqual(self.check(report("reviewer", "opus", obj), "reviewer", str(self.cwd)), [])

    def test_test_needs_a_gate_commands_with_evidence_and_clean_evidence(self):
        kept = self.cwd / "evidence" / "login.txt"
        kept.parent.mkdir()
        kept.write_text("status 200\n", encoding="utf-8")
        obj = {"status": "completed", "gate": "GREEN", "cleanup_done": True,
               "commands": [{"cmd": "npx playwright test", "exit": 0, "evidence_path": "evidence/login.txt"},
                            {"cmd": "curl -s localhost", "exit": 0, "evidence_path": ".cm-tmp/1.2/curl.txt"}]}
        self.assertEqual(self.check(report("test", "sonnet", obj), "test", str(self.cwd)), [])
        obj["cleanup_done"] = False
        self.assertIn("`evidence_path` .cm-tmp/1.2/curl.txt does not exist", self.check(report("test", "sonnet", obj), "test", str(self.cwd)))
        obj["cleanup_done"] = True
        (kept.parent / "network.txt").write_text("token: ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8\n", encoding="utf-8")
        self.assertTrue(any("secret-scan found a secret" in line for line in self.check(report("test", "sonnet", obj), "test", str(self.cwd))))
        self.assertIn("`gate` must be `GREEN` or `RED`", self.check(report("test", "sonnet", {"status": "completed", "gate": "green"}), "test", str(self.cwd)))

    def test_implement_completed_with_no_commit_in_this_spawn(self):
        env = {**os.environ, "GIT_AUTHOR_DATE": "2026-11-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-11-01T00:00:00Z"}
        for args in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "old"]):
            subprocess.run(["git", "-C", str(self.cwd), *args], check=True, env=env, capture_output=True)
        text = report("implement", "sonnet", IMPLEMENT)
        late = 1_800_000_000
        self.assertTrue(any("no commit made in this spawn" in line for line in self.check(text, "implement", str(self.cwd), started=late)))
        self.assertEqual(self.check(text, "implement", str(self.cwd), started=1_700_000_000), [])
        self.assertEqual(self.check(text, "implement", str(self.cwd)), [])

    def test_scout_returns_the_raw_object(self):
        fenced = "[scout · model: sonnet]\n```json\n" + json.dumps(SCOUT) + "\n```"
        self.assertTrue(any("one raw JSON object" in line for line in self.check(fenced, "scout", str(self.cwd))))
        bare = dict(SCOUT, handoff={"understanding": ""})
        self.assertTrue(any("`handoff` lacks: files_touched_or_referenced" in line for line in self.check("[scout · model: sonnet]\n" + json.dumps(bare), "scout", str(self.cwd))))

    def test_status_values_come_from_the_agent_file(self):
        model, statuses = load_checker().agent_facts("devops")
        self.assertEqual(model, "opus")
        self.assertIn("needs_approval", statuses)
        self.assertEqual(load_checker().agent_facts("nobody"), ("", []))

    def test_brief_facts_read_the_first_user_message_and_the_tool_calls(self):
        checker = load_checker()
        path = write_transcript(self.cwd / "t.jsonl", BRIEF_WITH_REFS, ["Read", "mcp__kindly-serper__web_search"], meta_first=True)
        self.assertEqual(checker.brief_facts(str(path)), (["research-cache/tool-x-hooks.md"], True))
        path = write_transcript(self.cwd / "u.jsonl", 'cache_refs: ["research-cache/a-b.md", "../x.md"]', ["Read", "Grep"])
        self.assertEqual(checker.brief_facts(str(path)), (["research-cache/a-b.md"], False))
        self.assertEqual(checker.brief_facts(str(self.cwd / "absent.jsonl")), ([], False))
        self.assertEqual(checker.brief_facts(None), ([], False))


class Cli(unittest.TestCase):
    def test_exit_codes_and_last_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            good, bad = Path(tmp) / "good.md", Path(tmp) / "bad.md"
            good.write_text(report("brainstorm", "opus", {"status": "completed"}), encoding="utf-8")
            bad.write_text("Here is my report.\n", encoding="utf-8")
            run = lambda *a: subprocess.run([sys.executable, str(SCRIPT), *a], capture_output=True, text=True, timeout=30)
            res = run(str(good))
            self.assertEqual((res.returncode, res.stdout), (0, "return-check: brainstorm: 0 problems\n"))
            self.assertEqual(run(str(bad)).returncode, 2)
            res = run(str(bad), "--agent", "test")
            self.assertEqual(res.returncode, 1)
            self.assertEqual(res.stdout.splitlines()[-1], "return-check: test: 3 problems")
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run(str(Path(tmp) / "absent.md")).returncode, 2)


class Hook(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="agent-hub-return-hook-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()

    def env(self, **env_extra):
        env = {**os.environ, "AGENT_HUB_STATE_DIR": str(self.tmp), "CLAUDE_PLUGIN_ROOT": str(PLUGIN)}
        for key in ("AGENT_HUB_MOMENTS", "AGENT_HUB_BLOCKS", "CLAUDE_PLUGIN_OPTION_MOMENT_HOOKS", "CLAUDE_PLUGIN_OPTION_HOOK_BLOCKS"):
            env.pop(key, None)
        env.update(env_extra)
        return env

    def payload(self, text, agent="a1", role="brainstorm", active=False, transcript=None):
        data = {"session_id": "s1", "agent_id": agent, "agent_type": "agent-hub:" + role, "cwd": str(self.tmp),
                "last_assistant_message": text, "stop_hook_active": active}
        if transcript:
            data["agent_transcript_path"] = str(transcript)
        return data

    def stop(self, text, agent="a1", role="brainstorm", active=False, transcript=None, **env_extra):
        return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(self.payload(text, agent, role, active, transcript)),
                              capture_output=True, text=True, env=self.env(**env_extra), timeout=30)

    def test_a_conforming_message_passes_silently(self):
        res = self.stop(report("brainstorm", "opus", {"status": "completed"}))
        self.assertEqual((res.returncode, res.stdout, res.stderr), (0, "", ""))

    def test_two_refusals_name_what_is_missing_then_the_message_goes_through_marked(self):
        for active in (False, True):
            res = self.stop("All done, see above.", active=active)
            self.assertEqual(res.returncode, 2)
            self.assertIn("- line 1 must be exactly `[brainstorm · model: opus]`", res.stderr)
            self.assertIn("- section `## Understanding` is missing", res.stderr)
            self.assertEqual(res.stdout, "")
        third = self.stop("All done, see above.", active=True)
        self.assertEqual(third.returncode, 0)
        out = json.loads(third.stdout)
        self.assertIn("the brainstorm agent returned with 3 unfixed problems", out["systemMessage"])
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SubagentStop")
        fourth = self.stop("All done, see above.", active=True)
        self.assertEqual((fourth.returncode, fourth.stdout), (0, ""))

    def test_a_fixed_message_after_one_refusal_passes(self):
        self.assertEqual(self.stop("no shape").returncode, 2)
        self.assertEqual(self.stop(report("brainstorm", "opus", {"status": "completed"}), active=True).returncode, 0)

    def test_stop_hook_active_with_no_recorded_block_counts_as_one(self):
        self.assertEqual(self.stop("no shape", agent="lost", active=True).returncode, 2)
        self.assertEqual(self.stop("no shape", agent="lost", active=True).returncode, 0)

    def test_counts_are_per_spawn(self):
        for agent in ("a1", "a2"):
            self.assertEqual(self.stop("no shape", agent=agent).returncode, 2)

    def test_concurrent_stops_of_one_spawn_refuse_at_most_twice(self):
        wrapper = ("import os, runpy, sys, time\ngo = sys.argv[1]\nwhile not os.path.exists(go): time.sleep(0.0005)\n"
                   "sys.argv = [%r]\nrunpy.run_path(%r, run_name='__main__')" % (str(HOOK), str(HOOK)))
        for round_no in range(5):
            go = self.tmp / ("go%d" % round_no)
            data = json.dumps(self.payload("no shape", agent="race%d" % round_no))
            procs = [subprocess.Popen([sys.executable, "-c", wrapper, str(go)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True, env=self.env()) for _ in range(6)]
            for proc in procs:
                proc.stdin.write(data)
                proc.stdin.close()
            time.sleep(0.3)
            go.write_text("go")
            codes = []
            for proc in procs:
                proc.stdout.read()
                proc.stderr.read()
                codes.append(proc.wait(timeout=30))
            self.assertEqual(sorted(codes), [0, 0, 0, 0, 2, 2], "round %d" % round_no)

    def test_switches_and_failures_let_everything_through(self):
        self.assertEqual(self.stop("no shape", AGENT_HUB_MOMENTS="0").returncode, 0)
        res = self.stop("no shape", agent="b1", AGENT_HUB_BLOCKS="0")
        self.assertEqual(res.returncode, 0)
        self.assertIn("unfixed problems", res.stdout)
        self.assertEqual(self.stop("no shape", agent="b2", CLAUDE_PLUGIN_OPTION_HOOK_BLOCKS="off").returncode, 0)
        self.assertEqual(self.stop("no shape", agent="b3", AGENT_HUB_STATE_DIR="/dev/null/nope").returncode, 0)
        self.assertEqual(self.stop("no shape", role="unknown-role").returncode, 0)
        self.assertEqual(self.stop("", agent="b4").returncode, 0)
        res = subprocess.run([sys.executable, str(HOOK)], input="not json", capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0)

    def test_the_model_word_is_read_from_the_transcript(self):
        transcript = self.tmp / "agent.jsonl"
        transcript.write_text(json.dumps({"type": "user", "timestamp": "2026-11-23T01:00:00.000Z"}) + "\n"
                              + json.dumps({"type": "assistant", "message": {"model": "claude-opus-4-8", "id": "m1"}}) + "\n", encoding="utf-8")
        checker = load_checker()
        model, started = checker.transcript_facts(str(transcript))
        self.assertEqual(model, "opus")
        self.assertEqual(int(started), 1795395600)
        self.assertEqual(checker.transcript_facts(str(self.tmp / "absent.jsonl")), (None, None))

    def test_a_scout_that_searched_past_its_cache_refs_and_lists_none_is_sent_back(self):
        searched = write_transcript(self.tmp / "s.jsonl", BRIEF_WITH_REFS, ["Read", "WebSearch"])
        none_used = "[scout · model: sonnet]\n" + json.dumps(SCOUT)
        res = self.stop(none_used, agent="s1", role="scout", transcript=searched)
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("`cache_used[]` names none", res.stderr)
        self.assertIn("research-cache/tool-x-hooks.md", res.stderr)
        used = "[scout · model: sonnet]\n" + json.dumps(dict(SCOUT, cache_used=["research-cache/tool-x-hooks.md"]))
        self.assertEqual(self.stop(used, agent="s2", role="scout", transcript=searched).returncode, 0)
        for brief, tools, agent in ((BRIEF_WITH_REFS, ["Read"], "s3"), ('"cache_refs": []', ["WebSearch"], "s4"), ("no refs at all", ["WebFetch"], "s5")):
            path = write_transcript(self.tmp / (agent + ".jsonl"), brief, tools)
            self.assertEqual(self.stop(none_used, agent=agent, role="scout", transcript=path).returncode, 0, agent)

    def test_hooks_json_runs_it_on_agent_hub_subagents_only(self):
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]["SubagentStop"]
        self.assertEqual([(g["matcher"], [h["command"] for h in g["hooks"]]) for g in hooks],
                         [("^agent-hub:", ['python3 "${CLAUDE_PLUGIN_ROOT}/hooks/return_check.py"'])])


if __name__ == "__main__":
    unittest.main()
