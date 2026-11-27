"""Unit tests for tools/measure/load_audit.py (fixture trees under a temp dir)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools" / "measure"))
import load_audit as la  # noqa: E402

CORE = "# Global Agent Rules\nG01 Open a ref only when a row points to it.\n## Four principles\nG02 Think.\n## Ask, never guess (HARD)\nG16 Ask.\n"
BODIES = {
    "implement": "# Role\nHonour binding_scope. Red baseline: stop. Read the pattern_reference first. Commit with a Refs: line.\n",
    "reviewer": "# Role\nEvery finding names a file:line and a fix. Review blind to the plan.\n",
    "test": "# Role\nRead-only. Judge the body, not only the status.\n",
    "devops": "# Role\nRead SERVER-INFO. Verified rollback. Rows with needs_approval wait.\n",
    "scout": "# Role\nH2: run a positive control.\n",
    "brainstorm": "# Role\nClarify gate. Evidence as file:line. Stop at the Approval gate.\n",
    "designer": "# Role\nAmbiguity returns needs_user_input.\n",
}


def tree(tmp, core=CORE, bodies=None, fronts=None):
    root = Path(tmp)
    (root / "rules").mkdir()
    (root / "agents").mkdir()
    (root / "rules" / "core.md").write_text(core, encoding="utf-8")
    for role, body in (bodies or BODIES).items():
        front = (fronts or {}).get(role, "name: %s\nmodel: sonnet\ntools: Read" % role)
        (root / "agents" / (role + ".md")).write_text("---\n%s\n---\n%s" % (front, body), encoding="utf-8")
    return str(root)


class LoadAudit(unittest.TestCase):
    def test_good_tree_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            fails, warns, _ = la.audit(tree(tmp))
            self.assertEqual((fails, warns), ([], []))

    def test_over_budget_core_fails(self):
        big = CORE + "G99 " + ("word " * 2100) + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            fails, _, _ = la.audit(tree(tmp, core=big))
            self.assertTrue(any("hard limit" in f for f in fails), fails)

    def test_between_target_and_hard_limit_warns(self):
        mid = CORE + "G99 " + ("word " * 1500) + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            fails, warns, _ = la.audit(tree(tmp, core=mid))
            self.assertEqual(fails, [])
            self.assertTrue(any("target" in w for w in warns), warns)

    def test_main_view_over_budget_fails(self):
        big = CORE + "<!-- main-only:begin -->\nG98 " + ("word " * 3100) + "\n<!-- main-only:end -->\n"
        with tempfile.TemporaryDirectory() as tmp:
            fails, _, _ = la.audit(tree(tmp, core=big))
            self.assertTrue(any(f.startswith("main view") for f in fails), fails)

    def test_missing_fingerprint_fails(self):
        bodies = dict(BODIES, implement="# Role\nHonour binding_scope. Red baseline: stop. Commit with a Refs: line.\n")
        with tempfile.TemporaryDirectory() as tmp:
            fails, _, _ = la.audit(tree(tmp, bodies=bodies))
            self.assertEqual(len(fails), 1)
            self.assertIn("implement", fails[0])
            self.assertIn("pattern_reference", fails[0])

    def test_fingerprint_may_come_from_the_rules_view(self):
        core = CORE + "G50 Briefs name binding_scope, baseline and pattern_reference; commits carry Refs: lines.\n"
        bodies = dict(BODIES, implement="# Role\nShort.\n")
        with tempfile.TemporaryDirectory() as tmp:
            fails, _, _ = la.audit(tree(tmp, core=core, bodies=bodies))
            self.assertEqual(fails, [])

    def test_duplicate_line_warns_not_fails(self):
        dup = "Every finding names its rule, its location and its fix, or it is not reported at all here."
        bodies = dict(BODIES, reviewer=BODIES["reviewer"] + dup + "\n", test=BODIES["test"] + dup.upper() + "\n")
        with tempfile.TemporaryDirectory() as tmp:
            fails, warns, _ = la.audit(tree(tmp, bodies=bodies))
            self.assertEqual(fails, [])
            self.assertTrue(any("duplicate line" in w and "reviewer.md" in w and "test.md" in w for w in warns), warns)

    def test_frontmatter_lint_warns(self):
        fronts = {"designer": "name: designer\nmemory: user\ntools: Read, Skill"}
        with tempfile.TemporaryDirectory() as tmp:
            fails, warns, _ = la.audit(tree(tmp, fronts=fronts))
            self.assertEqual(fails, [])
            self.assertTrue(any("designer: frontmatter sets memory" in w for w in warns), warns)
            self.assertTrue(any("designer: Skill in tools" in w for w in warns), warns)

    def test_skill_tool_with_a_needing_body_is_quiet(self):
        fronts = {"designer": "name: designer\ntools: Read, Skill"}
        bodies = dict(BODIES, designer=BODIES["designer"] + "Load skills/design-ui before a UI brief.\n")
        with tempfile.TemporaryDirectory() as tmp:
            _, warns, _ = la.audit(tree(tmp, fronts=fronts, bodies=bodies))
            self.assertEqual(warns, [])

    def test_astra_agents_are_skipped(self):
        bodies = dict(BODIES, **{"astra-run": "# Role\nnothing\n"})
        with tempfile.TemporaryDirectory() as tmp:
            fails, _, info = la.audit(tree(tmp, bodies=bodies))
            self.assertEqual(fails, [])
            self.assertFalse(any(i.startswith("astra") for i in info))

    def test_strip_frontmatter_and_tokens(self):
        front, body = la.split_front("---\nname: a\n---\nbody\n")
        self.assertEqual((front, body), ("name: a", "body\n"))
        self.assertEqual(la.tokens("x" * 400), 100)


if __name__ == "__main__":
    unittest.main()
