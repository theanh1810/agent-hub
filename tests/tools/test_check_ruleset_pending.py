"""The PENDING rule of tools/check-ruleset.sh (j1-rulings section 3), run on a throwaway repo.

The script is copied into a temp repo whose manifest names one package (Q) that has not landed, so no real tree is
read. Check `test_modes_in_description` declares package H as a need and fails on an empty plugin."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "tools" / "check-ruleset.sh"
CHECK = "test_modes_in_description"


def run(root, done=None):
    env = {k: v for k, v in os.environ.items() if k != "WP_DONE"}
    if done is not None:
        env["WP_DONE"] = done
    p = subprocess.run(["bash", str(root / "tools" / "check-ruleset.sh")], env=env, cwd=root,
                       capture_output=True, text=True, encoding="utf-8")
    return p.returncode, p.stdout


def line_of(out, name):
    return next(l for l in out.splitlines() if re.match(r"^(PASS|FAIL|PENDING)\b.*?\b%s\b" % name, l))


class PendingRule(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="wd-pend-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "tools").mkdir()
        shutil.copy(SCRIPT, self.root / "tools" / "check-ruleset.sh")
        (self.root / "plugins" / "agent-hub" / "rules").mkdir(parents=True)
        (self.root / "tools" / "v2-manifest.tsv").write_text(
            "plugins/agent-hub/agents/implement.md\tNEW\tx\tH\n"
            "plugins/agent-hub/agents/test.md\tNEW\tx\tH\n", encoding="utf-8")

    def test_unlanded_need_prints_pending(self):
        code, out = run(self.root)
        self.assertRegex(line_of(out, CHECK), r"^PENDING H\b")
        self.assertNotIn("FATAL", out)

    def test_wp_done_all_makes_the_same_failure_fail(self):
        code, out = run(self.root, "ALL")
        self.assertRegex(line_of(out, CHECK), r"^FAIL\b")
        self.assertEqual(code, 1)
        self.assertNotIn("PENDING", out)
        n = len(re.findall(r"^(?:PASS|FAIL)\b", out, re.M))
        self.assertRegex(out.strip().splitlines()[-1], r"^\d+/%d checks passed$" % n)

    def test_listed_package_is_landed(self):
        code, out = run(self.root, "H")
        self.assertRegex(line_of(out, CHECK), r"^FAIL\b")

    def test_rows_on_disk_count_as_landed_when_wp_done_unset(self):
        for name in ("implement", "test"):
            p = self.root / "plugins" / "agent-hub" / "agents" / f"{name}.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("---\nname: x\n---\n", encoding="utf-8")
        code, out = run(self.root)
        self.assertRegex(line_of(out, CHECK), r"^FAIL\b")


if __name__ == "__main__":
    unittest.main()
