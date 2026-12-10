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
        self.assertEqual(sorted(p.name for p in (BA / "templates").iterdir()), ["ban-giao-template.md", "yeu-cau-template.md"])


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
    def test_two_layouts_and_fixed_phrases(self):
        text = (BA / "refs" / "document.md").read_text()
        self.assertIn("yeu-cau.md", text)
        self.assertIn("ban-giao.md", text)
        for key in ("none_stated", "no_outcome", "note_start", "note_end"):
            self.assertIn(f"`{key}`", text)

    def test_templates_carry_the_ids_and_phrases(self):
        start = (BA / "templates" / "yeu-cau-template.md").read_text()
        end = (BA / "templates" / "ban-giao-template.md").read_text()
        for needle in ("R1", "A1", "Việc đang mở", "Khách chưa nói", "chưa phân tích, chưa ước lượng"):
            self.assertIn(needle, start)
        for needle in ("R1", "A1", "Chưa có thông tin", "không kiểm tra lại", "Kết quả kiểm thử"):
            self.assertIn(needle, end)

    def test_brainstorm_reads_the_requirements_doc(self):
        agent = (PLUGINS / "agent-hub" / "agents" / "brainstorm.md").read_text()
        intake = (PLUGINS / "agent-hub" / "refs" / "roles" / "brainstorm" / "intake.md").read_text()
        self.assertIn("requirements_doc", agent)
        self.assertIn("requirements_doc", intake)


if __name__ == "__main__":
    unittest.main()
