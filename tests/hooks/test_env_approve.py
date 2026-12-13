"""Tests for plugins/agent-hub/hooks/env_approve.py: the user's own message turns a pending code into a marker."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "plugins" / "agent-hub" / "hooks" / "env_approve.py"
CMD = "brew install jq"
DIGEST = hashlib.sha256(CMD.encode()).hexdigest()
CODE = DIGEST[:8]


def approve(prompt, state, raw=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_HUB")}
    env["AGENT_HUB_STATE_DIR"] = state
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

    def test_approval_at_start_of_a_line_counts(self):
        for prompt in ("thanks\nok " + CODE, "ok " + CODE + " please", "  ok " + CODE, "yes, ok " + CODE):
            with self.subTest(prompt=prompt):
                self.pending.write_text(CMD)
                self.marker.unlink(missing_ok=True)
                approve(prompt, self.state)
                self.assertTrue(self.marker.exists())

    def test_prompt_without_approval_or_garbage_is_silent(self):
        for raw in (None, "", "not json", json.dumps({"prompt": 5}), json.dumps([])):
            with self.subTest(raw=raw):
                p = approve("hello " + CODE, self.state, raw=raw) if raw is not None else approve("hello " + CODE, self.state)
                self.assertEqual((p.returncode, p.stdout), (0, ""))
        self.assertFalse(self.marker.exists())


if __name__ == "__main__":
    unittest.main()
