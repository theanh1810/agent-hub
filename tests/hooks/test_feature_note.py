"""hooks/feature_note.py: one line at session start for each feature that is merged and not closed (unittest and pytest)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "hooks"
SCRIPT = HOOKS / "feature_note.py"
SLUG = "1hub-new-map"


class FeatureNote(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="feature-note-")
        self.addCleanup(tmp.cleanup)
        top = Path(tmp.name).resolve()
        self.hub, self.repo = top / "hub", top / "hub" / "app"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(top), CLAUDE_CONFIG_DIR=str(top / "cfg"), GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="t",
                        GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
        (self.hub / ".agent-hub").mkdir(parents=True)
        project = {"repos": {"app": {"path": str(self.repo), "base_branch": "main"}}}
        (self.hub / ".agent-hub" / "project.json").write_text(json.dumps(project), encoding="utf-8")
        self.git("init", "-q", "-b", "main", str(self.repo), at=top)

    def git(self, *args, at=None):
        subprocess.run(["git", *args], cwd=str(at or self.repo), env=self.env, check=True, capture_output=True)

    def merge(self, message):
        self.git("commit", "-q", "--allow-empty", "-m", message)
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def feature(self, slug=SLUG):
        folder = self.hub / ".agent-hub" / "docs" / slug
        folder.mkdir(parents=True)
        (folder / "yeu-cau.yaml").write_text("title: T\n", encoding="utf-8")

    def run_hook(self, raw=None):
        stdin = json.dumps({"hook_event_name": "SessionStart", "source": "startup", "cwd": str(self.repo)}) if raw is None else raw
        p = subprocess.run([sys.executable, str(SCRIPT)], input=stdin, capture_output=True, text=True, env=self.env, cwd=str(self.repo))
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else None

    def test_a_merged_open_feature_is_named_with_what_is_missing(self):   # AC-3.3-1
        self.feature()
        self.merge("feat: map\n\nRefs: %s / 1.1" % SLUG)
        out = self.run_hook()
        text = out["systemMessage"]
        self.assertEqual(len(text.splitlines()), 1)
        for word in (SLUG, "missing", "tried-on-dev"):
            self.assertIn(word, text)
        self.assertIn(SLUG, out["hookSpecificOutput"]["additionalContext"])

    def test_nothing_is_printed_when_no_merged_feature_is_open(self):
        self.merge("chore: start")
        self.assertIsNone(self.run_hook())
        self.feature()
        self.assertIsNone(self.run_hook())   # merge unknown

    def test_bad_input_is_silent(self):
        self.assertIsNone(self.run_hook(raw="{not json"))

    def test_hooks_json_runs_it_at_session_start(self):
        groups = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]["SessionStart"]
        found = [g for g in groups for h in g["hooks"] if "feature_note.py" in h["command"]]
        self.assertEqual([g["matcher"] for g in found], ["startup|clear|compact"])


if __name__ == "__main__":
    unittest.main()
