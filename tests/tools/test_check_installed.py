"""Tests for `tools/check.py installed`: read-only drift report of the repo plugin tree against the installed cache copy."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

CHECK = Path(__file__).resolve().parents[2] / "tools" / "check.py"
spec = importlib.util.spec_from_file_location("agent_hub_check_installed", CHECK)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def put(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class Installed(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name)
        self.repo, self.cache = root / "repo", root / "cache"
        put(self.repo / ".claude-plugin" / "plugin.json", json.dumps({"name": "demo", "version": "1.0.0"}))
        put(self.repo / "a.py", "a\n")
        put(self.repo / "sub" / "b.md", "b\n")
        self.inst = self.cache / "demo" / "1.0.0"
        for f in ("a.py", "sub/b.md", ".claude-plugin/plugin.json"):
            put(self.inst / f, (self.repo / f).read_text(encoding="utf-8"))

    def test_identical_copy_has_no_drift(self):
        put(self.inst / "LICENSE", "x")          # added by packaging
        put(self.inst / ".in_use" / "1", "")     # runtime marker
        put(self.inst / "__pycache__" / "a.pyc", "x")
        self.assertEqual(check.installed_drift(self.repo, self.cache), (self.inst, []))

    def test_differs_and_missing_files_are_reported(self):
        put(self.repo / "a.py", "changed\n")
        put(self.repo / "new.py", "n\n")
        put(self.inst / "stale.py", "s\n")
        inst, lines = check.installed_drift(self.repo, self.cache)
        self.assertEqual(inst, self.inst)
        self.assertEqual(lines, ["demo 1.0.0: only in repo: new.py", "demo 1.0.0: only in installed: stale.py",
                                 "demo 1.0.0: differs: a.py"])

    def test_version_not_installed(self):
        put(self.repo / ".claude-plugin" / "plugin.json", json.dumps({"name": "demo", "version": "2.0.0"}))
        inst, lines = check.installed_drift(self.repo, self.cache)
        self.assertIsNone(inst)
        self.assertEqual(lines, ["demo: repo 2.0.0 is not installed (installed: 1.0.0)"])

    def test_check_never_writes(self):
        put(self.repo / "a.py", "changed\n")
        before = {p: p.read_bytes() for p in self.cache.rglob("*") if p.is_file()}
        check.installed_drift(self.repo, self.cache)
        self.assertEqual(before, {p: p.read_bytes() for p in self.cache.rglob("*") if p.is_file()})


if __name__ == "__main__":
    unittest.main()
