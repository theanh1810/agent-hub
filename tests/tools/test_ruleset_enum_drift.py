"""check-ruleset `case_kind_enum_agrees`: the kind enum of cases.md equals the copies in the CASE-LIST template, case-lint.py and return-check.py."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CHECK = "case_kind_enum_agrees"
ENUM = "happy|edge|error|fallback|timeout|retry|security|partial_failure|concurrency|migration"
FILES = {
    "refs/roles/test/cases.md": "Every case carries `kind: %s`, each drawing on x.\n",
    "templates/test/CASE-LIST-template.md": "kind is one of `kind: %s`.\n",
    "scripts/case-lint.py": 'KINDS = "%s"\n',
    "scripts/return-check.py": 'KINDS = "%s"\n',
}


def run(root):
    env = {k: v for k, v in os.environ.items() if k != "WP_DONE"}
    p = subprocess.run(["bash", str(root / "tools" / "check-ruleset.sh")], env=env, cwd=root, capture_output=True, text=True, encoding="utf-8")
    return next((l for l in p.stdout.splitlines() if re.match(r"^(PASS|FAIL|PENDING)\b.*\b%s\b" % CHECK, l)), "")


class EnumDrift(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="wd-enum-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "tools").mkdir()
        shutil.copy(REPO / "tools" / "check-ruleset.sh", self.root / "tools" / "check-ruleset.sh")
        (self.root / "tools" / "v2-manifest.tsv").write_text("", encoding="utf-8")
        for rel, tpl in FILES.items():
            p = self.root / "plugins" / "agent-hub" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(tpl % ENUM, encoding="utf-8")

    def test_equal_copies_pass(self):
        self.assertTrue(run(self.root).startswith("PASS"), run(self.root))

    def test_one_drifted_copy_fails(self):
        p = self.root / "plugins" / "agent-hub" / "scripts" / "case-lint.py"
        p.write_text('KINDS = "%s"\n' % ENUM.replace("|migration", ""), encoding="utf-8")
        self.assertTrue(run(self.root).startswith("FAIL"), run(self.root))

    def test_a_missing_copy_fails(self):
        (self.root / "plugins" / "agent-hub" / "templates" / "test" / "CASE-LIST-template.md").unlink()
        self.assertTrue(run(self.root).startswith("FAIL"), run(self.root))


if __name__ == "__main__":
    unittest.main()
