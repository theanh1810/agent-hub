"""Tests for the version rule of `tools/check.py ruleset`: one version in every plugin.json, equal to the newest released CHANGELOG entry."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CHECK = Path(__file__).resolve().parents[2] / "tools" / "check.py"
spec = importlib.util.spec_from_file_location("agent_hub_check_versions", CHECK)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

LOG = "# Changelog\n\n## 0.3.0 - 2026-12-30\n\n- new\n\n## 0.2.25 - 2026-12-29\n\n- old\n"


class Versions(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.repo = Path(t.name)

    def problems(self, log=LOG, **versions):
        for name, version in (versions or {"a": "0.3.0", "b": "0.3.0"}).items():
            path = self.repo / "plugins" / name / ".claude-plugin" / "plugin.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"name": name, "version": version}), encoding="utf-8")
        (self.repo / "CHANGELOG.md").write_text(log, encoding="utf-8")
        return check.version_problems(self.repo)

    def test_one_version_matching_the_newest_entry_passes(self):
        self.assertEqual(self.problems(), [])

    def test_an_unreleased_section_is_not_the_newest_entry(self):
        self.assertEqual(self.problems(LOG.replace("## 0.3.0", "## Unreleased\n\n- next\n\n## 0.3.0")), [])

    def test_a_plugin_on_another_version_is_reported(self):
        out = self.problems(a="0.3.0", b="0.2.25")
        self.assertEqual(out, ["plugins/b/.claude-plugin/plugin.json is 0.2.25; the newest CHANGELOG.md entry is 0.3.0"])

    def test_a_bump_without_its_changelog_entry_reports_every_plugin(self):
        self.assertEqual(len(self.problems(a="0.3.1", b="0.3.1")), 2)

    def test_a_changelog_without_a_dated_entry_is_reported(self):
        out = self.problems("# Changelog\n\n## 0.3.0\n\n- new\n")
        self.assertEqual(out, ["CHANGELOG.md has no `## X.Y.Z - YYYY-MM-DD` entry"])

    def test_ruleset_fails_on_a_version_problem(self):
        done = mock.Mock(returncode=0)
        with mock.patch.object(check.subprocess, "run", return_value=done), \
                mock.patch.object(check, "pointer_problems", return_value=[]), \
                mock.patch.object(check, "version_problems", return_value=["x"]), \
                mock.patch("builtins.print") as out:
            self.assertEqual(check.main(["ruleset"]), 1)
        out.assert_called_once_with("FAIL version x")


if __name__ == "__main__":
    unittest.main()
