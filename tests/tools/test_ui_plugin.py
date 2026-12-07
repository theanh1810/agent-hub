"""Tests for the seventh plugin agent-hub-ui: manifest fields, the ui-ux-pro-max skill and its header, and refs that call it by name."""
import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLUGINS = REPO / "plugins"
UI = PLUGINS / "agent-hub-ui"
SKILL = UI / "skills" / "ui-ux-pro-max"
REFS = ("agents/designer.md", "refs/toolset.md", "skills/design-ui/SKILL.md")


def manifest(name):
    return json.loads((PLUGINS / name / ".claude-plugin" / "plugin.json").read_text())


def core(rel):
    return (PLUGINS / "agent-hub" / rel).read_text()


class UiPluginTest(unittest.TestCase):
    def test_plugin_json_fields(self):
        m = manifest("agent-hub-ui")
        self.assertEqual(m["name"], "agent-hub-ui")
        self.assertEqual(m["dependencies"], ["agent-hub"])
        self.assertEqual(m["version"], manifest("agent-hub")["version"])
        self.assertIn("skills/ui-ux-pro-max/LICENSE", m["license"])

    def test_marketplace_lists_the_plugin(self):
        market = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text())
        self.assertIn("agent-hub-ui", [p["name"] for p in market["plugins"]])

    def test_skill_has_frontmatter_name_and_header(self):
        text = (SKILL / "SKILL.md").read_text()
        self.assertTrue(text.startswith("---\n"))
        self.assertRegex(text.split("---", 2)[1], r"(?m)^name:\s*ui-ux-pro-max\s*$")
        self.assertIn("Tier 3 reference under agent-hub.", text.split("---", 2)[2].lstrip().splitlines()[0])

    def test_skill_carries_licence_notes_data_and_scripts(self):
        for rel in ("LICENSE", "references/agent-hub.md", "data/styles.csv", "scripts/search.py", "scripts/core.py"):
            self.assertTrue((SKILL / rel).is_file(), rel)
        self.assertFalse((SKILL / "scripts" / "tests").exists())

    def test_no_symlinks_in_the_plugin(self):
        self.assertEqual([str(p) for p in UI.rglob("*") if p.is_symlink()], [])

    def test_no_repo_licence_at_plugin_root(self):
        self.assertEqual([p.name for p in UI.iterdir() if p.name.upper().startswith("LICENSE")], [])

    def test_refs_call_the_namespaced_skill(self):
        for rel in REFS:
            text = core(rel)
            self.assertIn("agent-hub-ui:ui-ux-pro-max", text, rel)
            self.assertNotIn(".claude/skills/ui-ux-pro-max", text, rel)
        self.assertIn("skipped: plugin agent-hub-ui not installed", core("agents/designer.md"))


if __name__ == "__main__":
    unittest.main()
