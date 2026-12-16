"""Tests for hooks/docs_gate.py: the lane rule and the docs check on brainstorm, implement, ba-user end and `openspec archive`.

Every case runs the hook by subprocess in a temporary workspace with CLAUDE_CONFIG_DIR=<tmp>/cfg and the hook JSON on stdin (unittest and pytest).
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub"
SCRIPT = PLUGIN / "hooks" / "docs_gate.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import docs_manifest as M  # noqa: E402

PDF = b"%PDF-1.4\nfixture\n"
BRAINSTORM, IMPLEMENT, BA_USER = "agent-hub:brainstorm", "agent-hub:implement", "agent-hub-ba:ba-user"
EXEMPT = ("L0", "L1", "L2-direct", "L-inv", "L-ops", "hotfix")


class GateCase(unittest.TestCase):
    slug = "demo"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="docs-gate-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cfg = self.root / "cfg"
        self.ws = self.root / "ws"
        self.ws.mkdir()

    def build_docs(self, docs=("yeu-cau",), slug=None):
        slug = slug or self.slug
        manifest = {"slug": slug, "docs": {}}
        for doc in docs:
            rel = f"docs/ba/{slug}/{doc}.pdf"
            (self.ws / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.ws / rel).write_bytes(PDF)
            M.bump(manifest, doc, file=rel, source=f".agent-hub/docs/{slug}/{doc}.yaml", pdf_sha=hashlib.sha256(PDF).hexdigest(),
                   source_sha="s", note="first", date="2026-12-01", answers=None)
        M.save(self.ws, slug, manifest)

    def run_hook(self, payload, raw=None):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.cfg))
        p = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, cwd=self.ws, env=env,
                           input=raw if raw is not None else json.dumps(payload))
        out = p.stdout.strip()
        res = json.loads(out)["hookSpecificOutput"] if out else None
        return p.returncode, (res["permissionDecision"] if res else None), (res["permissionDecisionReason"] if res else "")

    def spawn(self, agent, prompt):
        return self.run_hook({"tool_name": "Agent", "tool_input": {"subagent_type": agent, "description": "d", "prompt": prompt},
                              "cwd": str(self.ws)})

    def bash(self, command):
        return self.run_hook({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(self.ws)})


class LaneRuleTests(GateCase):
    def test_missing_lane_line_is_denied_for_each_gated_spawn(self):
        for agent, extra in ((BRAINSTORM, ""), (IMPLEMENT, ""), (BA_USER, "mode: end\n")):
            rc, dec, why = self.spawn(agent, extra + "docs_dir: docs/ba/demo\nDo it.")
            self.assertEqual((rc, dec), (0, "deny"), agent)
            self.assertIn("no lane: line", why)

    def test_unknown_lane_value_is_denied(self):
        rc, dec, why = self.spawn(BRAINSTORM, "lane: L9\nDo it.")
        self.assertEqual(dec, "deny")
        self.assertIn("unknown lane 'L9'", why)

    def test_exempt_lanes_pass_without_docs_for_each_gated_spawn(self):
        for lane in EXEMPT:
            for agent, extra in ((BRAINSTORM, ""), (IMPLEMENT, ""), (BA_USER, "mode: end\n")):
                self.assertEqual(self.spawn(agent, "lane: %s\n%sDo it." % (lane, extra))[:2], (0, None), (lane, agent))

    def test_hotfix_true_skips_the_docs_check(self):
        self.assertEqual(self.spawn(BRAINSTORM, "lane: L2\nhotfix: true\nDo it.")[:2], (0, None))

    def test_ba_user_start_and_other_agents_are_not_gated(self):
        self.assertEqual(self.spawn(BA_USER, "mode: start\nDo it.")[:2], (0, None))
        self.assertEqual(self.spawn("agent-hub:reviewer", "Do it.")[:2], (0, None))


class DocsCheckTests(GateCase):
    def test_checked_lane_without_docs_dir_denied(self):
        for lane in ("L2", "L-cfg", "L3"):
            rc, dec, why = self.spawn(BRAINSTORM, "lane: %s\nDo it." % lane)
            self.assertEqual(dec, "deny", lane)
            self.assertIn("docs_dir", why)

    def test_brainstorm_denied_without_pdf_and_allowed_with_it(self):
        brief = "lane: L-cfg\ndocs_dir: docs/ba/demo\nDo it."
        rc, dec, why = self.spawn(BRAINSTORM, brief)
        self.assertEqual(dec, "deny")
        self.assertIn("FAIL D1", why)
        self.build_docs()
        self.assertEqual(self.spawn(BRAINSTORM, brief)[:2], (0, None))

    def test_a_session_cwd_below_the_openspec_folder_checks_the_docs_of_that_workspace(self):
        self.build_docs()
        (self.ws / "openspec").mkdir()
        (self.ws / "backend").mkdir()
        brief = "lane: L2\ndocs_dir: docs/ba/demo\nDo it."
        rc, dec, why = self.run_hook({"tool_name": "Agent", "cwd": str(self.ws / "backend"),
                                      "tool_input": {"subagent_type": IMPLEMENT, "description": "d", "prompt": brief}})
        self.assertEqual((rc, dec, why), (0, None, ""))

    def test_implement_in_l3_needs_ke_hoach(self):
        self.build_docs()
        brief = "lane: L3\ndocs_dir: docs/ba/demo\nplan_dir: openspec/changes/c\nDo it."
        rc, dec, why = self.spawn(IMPLEMENT, brief)
        self.assertEqual(dec, "deny")
        self.assertIn("ke-hoach", why)

    def test_implement_in_l3_without_a_plan_dir_line_is_denied(self):
        self.build_docs()
        rc, dec, why = self.spawn(IMPLEMENT, "lane: L3\ndocs_dir: docs/ba/demo\nDo it.")
        self.assertEqual(dec, "deny")
        self.assertIn("plan_dir", why)

    def test_implement_l2_passes_with_yeu_cau(self):
        self.build_docs()
        self.assertEqual(self.spawn(IMPLEMENT, "lane: L2\ndocs_dir: docs/ba/demo\nDo it.")[:2], (0, None))

    def test_after_approve_implement_checks_stage_end(self):
        self.build_docs()
        rc, dec, why = self.spawn(IMPLEMENT, "lane: L2\ndocs_dir: docs/ba/demo\nafter_approve: true\nDo it.")
        self.assertEqual(dec, "deny")
        self.assertIn("ban-giao", why)

    def test_ba_user_end_checks_stage_pre_end(self):
        brief = "lane: L2\nmode: end\ndocs_dir: docs/ba/demo\nDo it."
        self.assertEqual(self.spawn(BA_USER, brief)[1], "deny")
        self.build_docs()
        self.assertEqual(self.spawn(BA_USER, brief)[:2], (0, None))

    def test_docs_dir_outside_the_docs_shape_denied(self):
        rc, dec, why = self.spawn(BRAINSTORM, "lane: L2\ndocs_dir: somewhere/else\nDo it.")
        self.assertEqual(dec, "deny")
        self.assertIn("not a docs folder", why)


class ArchiveTests(GateCase):
    def test_archive_denied_when_ban_giao_missing(self):
        self.build_docs(slug="chg")
        rc, dec, why = self.bash("openspec archive chg --yes")
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("ban-giao", why)

    def test_archive_without_a_manifest_for_the_change_is_allowed(self):
        self.assertEqual(self.bash("openspec archive other --yes")[:2], (0, None))
        self.assertEqual(self.bash("openspec archive")[:2], (0, None))

    def test_other_bash_commands_pass(self):
        self.assertEqual(self.bash("ls; openspec validate chg")[:2], (0, None))


class FailOpenTests(GateCase):
    def test_garbage_stdin_exits_zero_with_no_output(self):
        self.assertEqual(self.run_hook(None, raw="{not json"), (0, None, ""))

    def test_missing_tool_input_exits_zero(self):
        self.assertEqual(self.run_hook({"tool_name": "Agent"})[:2], (0, None))


if __name__ == "__main__":
    unittest.main()
