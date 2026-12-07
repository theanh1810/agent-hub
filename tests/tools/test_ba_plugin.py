"""Tests for the sixth plugin agent-hub-ba: manifest, agent shape, language and size of its files, and build_ba.py."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLUGINS = REPO / "plugins"
BA = PLUGINS / "agent-hub-ba"
TEMPLATES = BA / "templates" / "ba"
BUILD = BA / "scripts" / "build_ba.py"
VIET = re.compile("[" + chr(0xC0) + "-" + chr(0x1EF9) + "]")
QREF = re.compile(r"\bQ[0-9]+\b")
HEADINGS = ["Role", "Inputs", "Workflow", "Gates", "Output", "Forbidden", "References"]


def manifest(name):
    return json.loads((PLUGINS / name / ".claude-plugin" / "plugin.json").read_text())


def run_build(work, out, chrome):
    env = dict(os.environ, BA_CHROME=chrome)
    return subprocess.run([sys.executable, "-B", "-I", str(BUILD), "--work", str(work), "--out", str(out)],
                          capture_output=True, text=True, env=env)


class ManifestTest(unittest.TestCase):
    def test_plugin_json_fields(self):
        m = manifest("agent-hub-ba")
        self.assertEqual(m["name"], "agent-hub-ba")
        self.assertEqual(m["version"], manifest("agent-hub")["version"])
        self.assertEqual(m["dependencies"], ["agent-hub", "agent-hub-diagrams"])

    def test_marketplace_lists_the_plugin(self):
        market = json.loads((REPO / ".claude-plugin" / "marketplace.json").read_text())
        self.assertIn("agent-hub-ba", [p["name"] for p in market["plugins"]])


class AgentShapeTest(unittest.TestCase):
    def test_frontmatter_and_seven_headings(self):
        text = (BA / "agents" / "ba-user.md").read_text()
        self.assertTrue(text.startswith("---\n"))
        head = text.split("---", 2)[1]
        self.assertRegex(head, r"(?m)^name:\s*ba-user\s*$")
        self.assertRegex(head, r"(?m)^tools:")
        self.assertEqual(re.findall(r"(?m)^# (.+)$", text), HEADINGS)

    def test_english_files_have_no_vietnamese_or_decision_cite(self):
        for rel in ("agents/ba-user.md", "commands/ba.md", "scripts/build_ba.py"):
            text = (BA / rel).read_text()
            self.assertIsNone(VIET.search(text), rel)
            self.assertIsNone(QREF.search(text), rel)


class TemplatesTest(unittest.TestCase):
    def test_no_external_url_and_size_cap(self):
        for p in TEMPLATES.iterdir():
            self.assertLessEqual(p.stat().st_size, 60 * 1024, p.name)
            self.assertIsNone(re.search(r"https?://", p.read_text()), p.name)


class BuildScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.work, self.out = self.tmp / "work", self.tmp / "out"
        self.work.mkdir()
        shutil.copyfile(TEMPLATES / "sample-data.json", self.work / "data.json")
        self.missing = str(self.tmp / "no-chrome")

    def test_skip_run_builds_html_and_keeps_two_files(self):
        r = run_build(self.work, self.out, self.missing)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        summary = json.loads(r.stdout)
        self.assertEqual(summary["status"], "completed")
        self.assertEqual(summary["pdf"], "skipped: no Chrome, PDF not built")
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["ba-ky-thuat.html", "tai-lieu-nghiep-vu.html"])
        self.assertLessEqual((self.out / "tai-lieu-nghiep-vu.html").stat().st_size, 5_000_000)
        drawings = json.loads((self.work / "data.json").read_text())["drawings"]
        self.assertEqual(summary["drawings"]["count"], len(drawings))

    def test_stale_pdf_is_deleted_on_a_skip_run(self):
        self.out.mkdir()
        (self.out / "ba-ky-thuat.pdf").write_bytes(b"%PDF-1.4 stale")
        r = run_build(self.work, self.out, self.missing)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        names = sorted(p.name for p in self.out.iterdir())
        self.assertNotIn("ba-ky-thuat.pdf", names)
        self.assertEqual(len(names), 2)

    def test_pdf_run_yields_pdf_within_cap_when_chrome_exists(self):
        chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        if not os.access(chrome, os.X_OK):
            self.skipTest("no Chrome on this machine")
        r = run_build(self.work, self.out, chrome)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        pdf = self.out / "ba-ky-thuat.pdf"
        self.assertEqual(pdf.read_bytes()[:5], b"%PDF-")
        self.assertLessEqual(pdf.stat().st_size, 10_000_000)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["ba-ky-thuat.pdf", "tai-lieu-nghiep-vu.html"])

    def test_missing_data_key_fails(self):
        data = json.loads((self.work / "data.json").read_text())
        del data["journeys"]
        (self.work / "data.json").write_text(json.dumps(data))
        r = run_build(self.work, self.out, self.missing)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(json.loads(r.stdout)["reason"], "bad_input")


if __name__ == "__main__":
    unittest.main()
