"""Tests for the plugin agent-hub-ba: manifest, agent shape, language, and the record-only boundary of ba-user."""
import json
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLUGINS = REPO / "plugins"
BA = PLUGINS / "agent-hub-ba"
VIET = re.compile("[" + chr(0xC0) + "-" + chr(0x1EF9) + "]")
QREF = re.compile(r"\bQ[0-9]+\b")
HEADINGS = ["Role", "Inputs", "Workflow", "Gates", "Output", "Forbidden", "References"]


def manifest(name):
    return json.loads((PLUGINS / name / ".claude-plugin" / "plugin.json").read_text())


def frontmatter(text):
    return text.split("---", 2)[1]


class ManifestTest(unittest.TestCase):
    def test_plugin_json_fields(self):
        m = manifest("agent-hub-ba")
        self.assertEqual(m["name"], "agent-hub-ba")
        self.assertEqual(m["version"], manifest("agent-hub")["version"])
        self.assertEqual(m["dependencies"], ["agent-hub"])

    def test_marketplace_lists_the_plugin(self):
        market = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text())
        self.assertIn("agent-hub-ba", [p["name"] for p in market["plugins"]])

    def test_no_build_pipeline_left(self):
        self.assertFalse((BA / "scripts").exists())
        self.assertFalse((BA / "templates").exists())


class AgentShapeTest(unittest.TestCase):
    def setUp(self):
        self.text = (BA / "agents" / "ba-user.md").read_text()

    def test_frontmatter_and_seven_headings(self):
        self.assertTrue(self.text.startswith("---\n"))
        head = frontmatter(self.text)
        self.assertRegex(head, r"(?m)^name:\s*ba-user\s*$")
        self.assertRegex(head, r"(?m)^tools:")
        self.assertEqual(re.findall(r"(?m)^# (.+)$", self.text), HEADINGS)

    def test_record_only_tools(self):
        head = frontmatter(self.text)
        tools = re.search(r"(?m)^tools:\s*(.+)$", head).group(1)
        self.assertEqual([t.strip() for t in tools.split(",")], ["Read", "Glob", "Write"])
        for banned in ("Bash", "Grep", "Skill"):
            self.assertNotRegex(tools, banned)

    def test_both_modes_named(self):
        self.assertIn("`start`", self.text)
        self.assertIn("`end`", self.text)

    def test_english_files_have_no_vietnamese_or_decision_cite(self):
        for rel in ("agents/ba-user.md", "commands/ba.md"):
            text = (BA / rel).read_text()
            self.assertIsNone(VIET.search(text), rel)
            self.assertIsNone(QREF.search(text), rel)


class DocumentRefTest(unittest.TestCase):
    def test_two_yaml_sources_and_fixed_phrases(self):
        text = (BA / "refs" / "document.md").read_text()
        self.assertIn("yeu-cau.yaml", text)
        self.assertIn("ban-giao.yaml", text)
        for key in ("none_stated", "no_outcome"):
            self.assertIn(f"`{key}`", text)
        for key in ("note_start", "note_end"):
            self.assertNotIn(f"`{key}`", text)

    def test_schemas_carry_the_ids_and_phrases(self):
        text = (BA / "refs" / "document.md").read_text()
        for needle in ("requirements:", "acceptance:", "open_questions:", "out_of_scope:", "answers_version:",
                       "items:", "how_to_check:", "limits:", "R1", "A1", "Khách chưa nói", "Chưa có thông tin"):
            self.assertIn(needle, text)

    def test_brainstorm_reads_the_requirements_doc(self):
        agent = (PLUGINS / "agent-hub" / "agents" / "brainstorm.md").read_text()
        intake = (PLUGINS / "agent-hub" / "refs" / "roles" / "brainstorm" / "intake.md").read_text()
        self.assertIn("requirements_doc", agent)
        self.assertIn("requirements_doc", intake)


if __name__ == "__main__":
    unittest.main()
