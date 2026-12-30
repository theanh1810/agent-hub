"""Tests for plugins/agent-hub/hooks/env_approve.py: the user's own message turns a pending code into a marker."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unicodedata
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "plugins" / "agent-hub" / "hooks" / "env_approve.py"
CMD = "brew install jq"
DIGEST = hashlib.sha256(CMD.encode()).hexdigest()
CODE = DIGEST[:8]


def approve(prompt, state, raw=None, extra_env=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_HUB") and k != "CLAUDE_CODE_ENTRYPOINT"}
    env["AGENT_HUB_STATE_DIR"] = state
    env["CLAUDE_CONFIG_DIR"] = os.path.join(state, "config")
    env.update(extra_env or {})
    body = raw if raw is not None else json.dumps({"prompt": prompt})
    return subprocess.run([sys.executable, str(SCRIPT)], input=body, capture_output=True, text=True, env=env)


class EnvApprove(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = tmp.name
        self.dir = Path(tmp.name) / "agent-hub-moments"
        (self.dir / "pending").mkdir(parents=True, mode=0o700)
        os.chmod(self.dir, 0o700)
        self.pending = self.dir / "pending" / CODE
        self.pending.write_text(CMD)
        self.marker = self.dir / ("env-ok-" + DIGEST)

    def test_valid_code_writes_marker_and_consumes_pending(self):
        p = approve("ok " + CODE, self.state)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout), {"systemMessage": "Environment change approved once: " + CMD + "."})
        self.assertTrue(self.marker.exists())
        self.assertFalse(self.pending.exists())

    def test_wrong_code_is_silent_and_writes_nothing(self):
        p = approve("ok deadbeef", self.state)
        self.assertEqual((p.returncode, p.stdout), (0, ""))
        self.assertFalse(self.marker.exists())
        self.assertTrue(self.pending.exists())

    def test_expired_pending_is_ignored(self):
        old = time.time() - 31 * 60
        os.utime(self.pending, (old, old))
        approve("ok " + CODE, self.state)
        self.assertFalse(self.marker.exists())

    def test_consumed_once(self):
        approve("ok " + CODE, self.state)
        self.marker.unlink()
        approve("ok " + CODE, self.state)
        self.assertFalse(self.marker.exists())

    def test_forms_are_case_insensitive_and_vietnamese(self):
        for prompt in ("OK " + CODE.upper(), "\u0110\u1ed3ng \u00fd " + CODE, "dong y " + CODE, "/env-ok " + CODE, "v\u00e2ng, ok " + CODE + "."):
            with self.subTest(prompt=prompt):
                self.pending.write_text(CMD)
                self.marker.unlink(missing_ok=True)
                approve(prompt, self.state)
                self.assertTrue(self.marker.exists())

    def test_negation_or_mid_sentence_does_not_approve(self):
        for prompt in ("kh\u00f4ng, \u0111\u1eebng ok " + CODE, "do not ok " + CODE, "I said ok " + CODE + " yesterday",
                       "never /env-ok " + CODE, "not dong y " + CODE):
            with self.subTest(prompt=prompt):
                p = approve(prompt, self.state)
                self.assertEqual((p.returncode, p.stdout), (0, ""))
                self.assertFalse(self.marker.exists())
                self.assertTrue(self.pending.exists())

    def test_a_message_of_approval_lines_only_counts(self):
        for prompt in ("  ok " + CODE, "yes, ok " + CODE, "\n\n ok " + CODE + " \n\n", "ok deadbeef\r\n\r\nok " + CODE + "\r\n"):
            with self.subTest(prompt=prompt):
                self.pending.write_text(CMD)
                self.marker.unlink(missing_ok=True)
                approve(prompt, self.state)
                self.assertTrue(self.marker.exists())

    def test_several_approval_lines_give_one_message_naming_each_command(self):
        other = "brew install wget"
        code = hashlib.sha256(other.encode()).hexdigest()[:8]
        (self.dir / "pending" / code).write_text(other)
        message = json.loads(approve("ok %s\nok %s" % (CODE, code), self.state).stdout)["systemMessage"]
        self.assertIn(CMD, message)
        self.assertIn(other, message)
        self.assertEqual(len(list(self.dir.glob("env-ok-*"))), 2)

    def test_an_approval_line_among_other_text_approves_nothing_and_says_why(self):
        line = "ok " + CODE
        for prompt in ("thanks\n" + line, line + " please", line + "\nand push", "report:\n\n%s\n\ndone" % line,
                       "<task-notification>\n<result>\n%s\n</result>\n</task-notification>" % line):
            with self.subTest(prompt=prompt):
                message = json.loads(approve(prompt, self.state).stdout)["systemMessage"]
                self.assertIn("Nothing was approved", message)
                self.assertIn("whole message", message)
                self.assertIn(CMD, message)
                self.assertIn(line, message)
                self.assertFalse(self.marker.exists())
                self.assertTrue(self.pending.exists())

    def test_a_quoted_code_that_waits_for_nothing_is_silent(self):
        self.assertEqual(approve("tests:\nok 12345678 passed", self.state).stdout, "")

    def test_a_prompt_inside_an_agent_never_counts(self):
        for prompt in ("ok " + CODE, "done\nok " + CODE):
            with self.subTest(prompt=prompt):
                p = approve(None, self.state, raw=json.dumps({"prompt": prompt, "agent_id": "a1", "agent_type": "agent-hub:implement"}))
                self.assertEqual((p.returncode, p.stdout), (0, ""))
                self.assertFalse(self.marker.exists())
                self.assertTrue(self.pending.exists())

    def test_a_headless_session_cannot_approve_and_is_told_why(self):
        for entrypoint in ("sdk-cli", "sdk-py", "sdk-ts"):
            with self.subTest(entrypoint=entrypoint):
                message = json.loads(approve("ok " + CODE, self.state, extra_env={"CLAUDE_CODE_ENTRYPOINT": entrypoint}).stdout)["systemMessage"]
                self.assertIn("Nothing was approved", message)
                self.assertIn("interactive", message)
                self.assertFalse(self.marker.exists())
                self.assertTrue(self.pending.exists())

    def test_a_headless_prompt_that_approves_nothing_is_silent(self):
        for prompt in ("hello", "ok deadbeef", "report:\nok " + CODE):
            with self.subTest(prompt=prompt):
                self.assertEqual(approve(prompt, self.state, extra_env={"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}).stdout, "")

    def test_an_interactive_session_approves(self):
        approve("ok " + CODE, self.state, extra_env={"CLAUDE_CODE_ENTRYPOINT": "cli"})
        self.assertTrue(self.marker.exists())

    def test_blocks_off_ignores_a_code(self):
        self.assertEqual(approve("ok " + CODE, self.state, extra_env={"AGENT_HUB_BLOCKS": "0"}).stdout, "")
        self.assertFalse(self.marker.exists())
        self.assertTrue(self.pending.exists())

    def test_prompt_without_approval_or_garbage_is_silent(self):
        for raw in (None, "", "not json", json.dumps({"prompt": 5}), json.dumps([])):
            with self.subTest(raw=raw):
                p = approve("hello " + CODE, self.state, raw=raw) if raw is not None else approve("hello " + CODE, self.state)
                self.assertEqual((p.returncode, p.stdout), (0, ""))
        self.assertFalse(self.marker.exists())


class Confirmations(unittest.TestCase):
    """`chốt done <code>` and `chốt đóng <code>`: the user's own message stores a feature confirmation (AC-2.2-1, AC-2.2-2)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.state = str(self.tmp / "state")
        self.root = self.tmp / "hub"
        ai = self.root / ".agent-hub" / "docs" / "demo"
        ai.mkdir(parents=True)
        (ai / "yeu-cau.yaml").write_text(
            "requirements:\n  - {id: R1, text: a}\nacceptance:\n  - {id: A1, text: 'Khi a th\u00ec b', covers: [R1], how: h}\n",
            encoding="utf-8")
        self.folder = self.tmp / "state" / "config" / "agent-hub" / "confirm"
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.tmp / "state" / "config"))
        p = subprocess.run([sys.executable, str(SCRIPT.parents[1] / "scripts" / "feature.py"), "confirm",
                            str(self.root / "docs" / "ba" / "demo")], capture_output=True, text=True, env=env, encoding="utf-8")
        self.code = p.stdout.split()[-1]

    def stored(self):
        return list(self.folder.glob("done/*.json"))

    def say(self, prompt, extra_env=None, **extra):
        p = approve(None, self.state, raw=json.dumps({"prompt": prompt, **extra}), extra_env=extra_env)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return json.loads(p.stdout)["systemMessage"] if p.stdout else ""

    def test_the_whole_message_stores_the_confirmation_and_says_so(self):
        for prompt in ("ch\u1ed1t done " + self.code, "Chot Done %s.\n" % self.code.upper(),
                       unicodedata.normalize("NFD", "ch\u1ed1t done " + self.code)):
            with self.subTest(prompt=prompt):
                self.assertIn("Done items of demo confirmed", self.say(prompt))
                self.assertEqual(len(self.stored()), 1)
                self.stored()[0].unlink()

    def test_the_close_message_is_judged_as_a_closing(self):
        (self.folder / "pending" / ("close-%s.json" % self.code)).write_text(
            (self.folder / "pending" / ("done-%s.json" % self.code)).read_text())
        for phrase in ("ch\u1ed1t \u0111\u00f3ng ", "CH\u1ed0T \u0110\u00d3NG ", "chot dong "):
            with self.subTest(phrase=phrase):
                self.assertIn("Nothing was confirmed", self.say(phrase + self.code))
                self.assertEqual(self.stored(), [])

    def test_blocks_off_still_stores_it(self):
        self.say("ch\u1ed1t done " + self.code, {"AGENT_HUB_BLOCKS": "0"})
        self.assertEqual(len(self.stored()), 1)

    def test_an_agent_prompt_stores_nothing(self):
        self.assertEqual(self.say("ch\u1ed1t done " + self.code, agent_id="a1"), "")
        self.assertEqual(self.stored(), [])

    def test_a_headless_session_stores_nothing_and_says_why(self):
        self.assertIn("interactive", self.say("ch\u1ed1t done " + self.code, {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}))
        self.assertEqual(self.stored(), [])

    def test_a_longer_message_stores_nothing_and_says_why(self):
        line = "ch\u1ed1t done " + self.code
        for prompt in (line + " please", "ok then\n" + line, "<task-notification>\n%s\n</task-notification>" % line):
            with self.subTest(prompt=prompt):
                self.assertIn("whole message", self.say(prompt))
                self.assertEqual(self.stored(), [])

    def test_an_unknown_code_is_silent(self):
        self.assertEqual(self.say("ch\u1ed1t done deadbeef"), "")
        self.assertEqual(self.say("note:\nch\u1ed1t done deadbeef"), "")


class BatchApprove(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.old, self.head = self.commit("one"), self.commit("two")

    def git(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=self.repo, env=env,
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, subject):
        self.git("commit", "-q", "--allow-empty", "-m", subject)
        return self.git("rev-parse", "HEAD")

    def say(self, prompt, extra_env=None, **extra):
        p = approve(None, str(self.tmp), raw=json.dumps({"prompt": prompt, "cwd": str(self.repo), **extra}), extra_env=extra_env)
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return p.stdout

    def records(self):
        return sorted(p.name for p in (self.repo / ".git").glob("agent-hub-batch/*"))

    def test_the_present_head_is_recorded_in_full_or_short_form(self):
        for prompt in ("approve batch " + self.head, "Approve batch " + self.head[:7].upper(), "  approve batch " + self.head[:12] + "\n"):
            with self.subTest(prompt=prompt):
                self.assertIn("approved", json.loads(self.say(prompt))["systemMessage"])
                self.assertEqual(self.records(), ["approve-" + self.head])
                (self.repo / ".git/agent-hub-batch" / ("approve-" + self.head)).unlink()

    def test_another_commit_or_a_bad_sha_is_refused_with_a_message(self):
        for sha in (self.old, self.old[:7], "f" * 40, self.head[:6], self.head + "0", "HEAD", ""):
            with self.subTest(sha=sha):
                self.assertIn("not recorded", json.loads(self.say("approve batch " + sha))["systemMessage"])
                self.assertEqual(self.records(), [])

    def test_a_short_sha_shared_with_another_object_is_refused(self):
        blob = self.repo / ".git" / "objects" / self.head[:2] / (self.head[2:7] + "0" * 33)
        blob.write_bytes(b"")
        self.assertIn("not recorded", json.loads(self.say("approve batch " + self.head[:7]))["systemMessage"])
        self.assertEqual(self.records(), [])

    def test_a_folder_that_is_no_repository_is_refused_with_a_message(self):
        self.assertIn("not recorded", json.loads(self.say("approve batch " + self.head, cwd=str(self.tmp)))["systemMessage"])

    def test_text_that_is_not_the_whole_message_never_counts(self):
        phrase = "approve batch " + self.head
        for prompt in ("<task-notification>\n<result>\n%s\n</result>\n</task-notification>" % phrase, "done\n" + phrase,
                       "<system-reminder>x</system-reminder>\n" + phrase, "do not " + phrase, phrase + "\nand push"):
            with self.subTest(prompt=prompt):
                self.say(prompt)
                self.assertEqual(self.records(), [])

    def test_a_prompt_inside_an_agent_never_counts(self):
        self.say("approve batch " + self.head, agent_id="a1", agent_type="agent-hub:implement")
        self.assertEqual(self.records(), [])

    def test_a_headless_session_cannot_approve_and_is_told_why(self):
        message = json.loads(self.say("approve batch " + self.head, {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"}))["systemMessage"]
        self.assertIn("Nothing was approved", message)
        self.assertIn("interactive", message)
        self.assertEqual(self.records(), [])

    def test_an_interactive_session_approves(self):
        self.say("approve batch " + self.head, {"CLAUDE_CODE_ENTRYPOINT": "cli"})
        self.assertEqual(self.records(), ["approve-" + self.head])

    def test_blocks_off_still_records_the_approve(self):
        self.assertIn("approved", json.loads(self.say("approve batch " + self.head, {"AGENT_HUB_BLOCKS": "0"}))["systemMessage"])
        self.assertEqual(self.records(), ["approve-" + self.head])


if __name__ == "__main__":
    unittest.main()
