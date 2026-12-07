"""Tests for the fifth plugin agent-hub-diagrams: manifest fields, skills, commands, and refs that call the plugin skills by name."""
import json
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLUGINS = REPO / "plugins"
DIAGRAMS = PLUGINS / "agent-hub-diagrams"
NAMES = ("agent-hub", "agent-hub-auditor", "agent-hub-integrations", "agent-hub-local-services", "agent-hub-diagrams", "agent-hub-ba", "agent-hub-ui")
COMMANDS = ("doctor", "export-diagram", "import-drawio", "import-excalidraw", "import-mermaid", "import-plantuml", "profile")
REFS = ("diagram.md", "architecture-export.md", "toolset.md")


def manifest(name):
    return json.loads((PLUGINS / name / ".claude-plugin" / "plugin.json").read_text())


def ref(name):
    return (PLUGINS / "agent-hub" / "refs" / name).read_text()


class DiagramsPluginTest(unittest.TestCase):
    def test_plugin_json_fields(self):
        m = manifest("agent-hub-diagrams")
        self.assertEqual(m["name"], "agent-hub-diagrams")
        self.assertEqual(m["dependencies"], ["agent-hub"])
        self.assertEqual(m["version"], manifest("agent-hub")["version"])

    def test_all_seven_plugins_share_one_version(self):
        self.assertEqual({manifest(n)["version"] for n in NAMES}, {manifest("agent-hub")["version"]})

    def test_marketplace_lists_the_seven_plugins(self):
        market = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text())
        self.assertEqual([p["name"] for p in market["plugins"]], list(NAMES))
        for p in market["plugins"]:
            self.assertTrue((REPO / p["source"] / ".claude-plugin" / "plugin.json").is_file(), p["name"])

    def test_both_skills_have_frontmatter_name(self):
        for skill in ("archify", "diagram-design"):
            text = (DIAGRAMS / "skills" / skill / "SKILL.md").read_text()
            self.assertTrue(text.startswith("---\n"), skill)
            head = text.split("---", 2)[1]
            self.assertRegex(head, r"(?m)^name:\s*%s\s*$" % skill)

    def test_seven_commands_exist(self):
        for c in COMMANDS:
            self.assertTrue((DIAGRAMS / "commands" / f"{c}.md").is_file(), c)

    def test_fleet_notes_in_both_skills(self):
        for skill in ("archify", "diagram-design"):
            self.assertTrue((DIAGRAMS / "skills" / skill / "references" / "agent-hub.md").is_file(), skill)

    def test_no_commons_clause_licence_at_plugin_root(self):
        self.assertEqual([p.name for p in DIAGRAMS.iterdir() if p.name.upper().startswith("LICENSE")], [])

    def test_refs_hold_no_user_skill_path(self):
        for name in REFS:
            text = ref(name)
            for stale in (".claude/skills/archify", ".claude/skills/diagram-design"):
                self.assertNotIn(stale, text, name)

    def test_refs_call_the_namespaced_skills(self):
        self.assertIn("agent-hub-diagrams:diagram-design", ref("diagram.md"))
        self.assertIn("agent-hub-diagrams:archify", ref("architecture-export.md"))
        toolset = ref("toolset.md")
        self.assertIn("agent-hub-diagrams:diagram-design", toolset)
        self.assertIn("agent-hub-diagrams:archify", toolset)
        for name in ("diagram.md", "architecture-export.md"):
            self.assertIn("skipped: plugin agent-hub-diagrams not installed", ref(name), name)


if __name__ == "__main__":
    unittest.main()
