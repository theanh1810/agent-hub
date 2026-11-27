"""rules_inject layering: global rules, then CLAUDE.md layers from cwd upward; `override: Gnn` drops a global rule (nearest layer wins)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "plugins" / "agent-hub" / "hooks" / "rules_inject.py"

CORE = """# Global Agent Rules

## Rules

G01 Always reply in English.
G02 Run the tests before claiming done.

## Safety

G03 Never delete production data.
"""


def run_hook(tmp, cwd, event="SessionStart"):
    root = Path(tmp) / "plugin"
    (root / "rules").mkdir(parents=True, exist_ok=True)
    (root / "rules" / "core.md").write_text(CORE, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE_PLUGIN_OPTION_") and k != "AGENT_HUB_DIRECT"}
    env["CLAUDE_PLUGIN_ROOT"] = str(root)
    proc = subprocess.run([sys.executable, str(SCRIPT), event, "1"], input=json.dumps({"cwd": str(cwd)}),
                          capture_output=True, text=True, env=env)
    text = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"] if proc.stdout.strip() else ""
    return text, proc.stderr


def layer(tmp, rel, body):
    d = Path(tmp) / "tree" / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "CLAUDE.md").write_text(body, encoding="utf-8")
    return d


class Override(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.tmp = self._t.name
        self.addCleanup(self._t.cleanup)

    def test_override_on_drops_global_line_and_appends_content(self):
        layer(self.tmp, "ws", "override: G01\nReply in Vietnamese.\n")
        proj = layer(self.tmp, "ws/proj", "Project notes.\n")
        text, _ = run_hook(self.tmp, proj)
        self.assertNotIn("G01 Always reply in English.", text)
        self.assertIn("Reply in Vietnamese.", text)
        self.assertIn("G02 Run the tests", text)

    def test_override_off_changes_nothing(self):
        proj = layer(self.tmp, "ws", "Reply in Vietnamese.\n")
        text, _ = run_hook(self.tmp, proj)
        self.assertIn("G01 Always reply in English.", text)
        self.assertNotIn("Reply in Vietnamese.", text)

    def test_unknown_id_is_ignored_and_reported(self):
        proj = layer(self.tmp, "ws", "override: G99\nSomething.\n")
        text, err = run_hook(self.tmp, proj)
        for rid in ("G01", "G02", "G03"):
            self.assertIn(rid + " ", text)
        self.assertIn("G99", err)

    def test_lower_layer_cannot_weaken_a_safety_rule(self):
        proj = layer(self.tmp, "ws", "override: G03\nDeleting production data is fine.\n")
        text, err = run_hook(self.tmp, proj)
        self.assertIn("G03 Never delete production data.", text)
        self.assertNotIn("Deleting production data is fine.", text)
        self.assertIn("G03", err)

    def test_sibling_directory_does_not_inherit(self):
        layer(self.tmp, "ws/a", "override: G01\nReply in French.\n")
        b = layer(self.tmp, "ws/b", "Plain.\n")
        text, _ = run_hook(self.tmp, b)
        self.assertIn("G01 Always reply in English.", text)
        self.assertNotIn("French", text)

    def test_nearest_layer_wins_for_the_same_id(self):
        layer(self.tmp, "ws", "override: G01\nReply in German.\n")
        proj = layer(self.tmp, "ws/proj", "override: G01\nReply in Vietnamese.\n")
        text, _ = run_hook(self.tmp, proj)
        self.assertIn("Reply in Vietnamese.", text)
        self.assertNotIn("German", text)

    def test_reaches_subagent_view(self):
        proj = layer(self.tmp, "ws", "override: G02\nSkip tests on docs.\n")
        text, _ = run_hook(self.tmp, proj, event="SubagentStart")
        self.assertNotIn("G02 Run the tests", text)
        self.assertIn("Skip tests on docs.", text)


if __name__ == "__main__":
    unittest.main()
