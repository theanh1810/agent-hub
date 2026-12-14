"""Tests for plugins/agent-hub/hooks/correction_nudge.py: a correction or complaint prompt gets one nudge to restate the ask first."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "plugins" / "agent-hub" / "hooks" / "correction_nudge.py"


def run(prompt, state, now=1000.0, raw=None, **env):
    payload = raw if raw is not None else json.dumps({"session_id": "s1", "prompt": prompt})
    full = dict(os.environ, AGENT_HUB_STATE_DIR=state, AGENT_HUB_NUDGE_NOW=str(now))
    full.pop("AGENT_HUB_NUDGE", None)
    full.update(env)
    return subprocess.run([sys.executable, str(SCRIPT)], input=payload, capture_output=True, text=True, env=full, timeout=30, encoding="utf-8")


class CorrectionNudgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = tmp.name

    def assertNudged(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "UserPromptSubmit")
        self.assertIn("restate", out["additionalContext"])

    def assertQuiet(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "")

    def test_english_complaint_nudges(self):
        self.assertNudged(run("that is wrong, not what I asked for", self.state))

    def test_bare_wrong_in_a_task_is_quiet(self):
        self.assertQuiet(run("fix the wrong import in utils please", self.state))

    def test_wrong_with_context_nudges(self):
        self.assertNudged(run("that is wrong, i said X", self.state))

    def test_wrong_again_nudges(self):
        self.assertNudged(run("you are wrong again", self.state))

    def test_unaccented_vietnamese_complaint_nudges(self):
        self.assertNudged(run("ban hieu sai y toi roi", self.state))

    def test_accented_vietnamese_complaint_nudges(self):
        self.assertNudged(run("b\u1ea1n hi\u1ec3u sai \u00fd t\u00f4i r\u1ed3i", self.state))

    def test_accented_again_form_nudges(self):
        self.assertNudged(run("sao l\u1ea1i l\u00e0m th\u1ebf n\u00e0y", self.state))

    def test_bare_khong_phai_is_quiet(self):
        self.assertQuiet(run("khong phai sua toi dua devops sua", self.state))

    def test_bare_accented_khong_phai_is_quiet(self):
        self.assertQuiet(run("kh\u00f4ng ph\u1ea3i s\u1eeda t\u00f4i \u0111\u01b0a devops s\u1eeda", self.state))

    def test_bare_again_is_quiet(self):
        self.assertQuiet(run("try again later please", self.state))

    def test_sao_lai_question_nudges(self):
        self.assertNudged(run("sao lai fail2ban, toi co doi mat khau gi dau", self.state))

    def test_toi_da_noi_nudges(self):
        self.assertNudged(run("toi da noi la khong lam vay", self.state))

    def test_neutral_prompt_is_quiet(self):
        self.assertQuiet(run("add a login page please", self.state))

    def test_slash_command_is_quiet(self):
        self.assertQuiet(run("/review that is wrong again", self.state))

    def test_tag_prefixed_prompt_is_quiet(self):
        self.assertQuiet(run("<task-notification>wrong again</task-notification>", self.state))

    def test_short_prompt_is_quiet(self):
        self.assertQuiet(run("wrong again", self.state))

    def test_second_complaint_within_three_minutes_is_quiet(self):
        self.assertNudged(run("that is wrong, not what I asked", self.state, now=1000))
        self.assertQuiet(run("that is wrong again, not what I asked", self.state, now=1100))

    def test_complaint_after_three_minutes_nudges_again(self):
        self.assertNudged(run("that is wrong, not what I asked", self.state, now=1000))
        self.assertNudged(run("that is wrong again, not what I asked", self.state, now=1181))

    def test_switched_off_is_quiet(self):
        self.assertQuiet(run("that is wrong, not what I asked", self.state, AGENT_HUB_NUDGE="0"))

    def test_bad_json_fails_open(self):
        self.assertQuiet(run("", self.state, raw="{not json"))


if __name__ == "__main__":
    unittest.main()
