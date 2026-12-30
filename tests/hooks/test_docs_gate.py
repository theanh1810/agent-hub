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
from unittest import mock

PLUGIN = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub"
SCRIPT = PLUGIN / "hooks" / "docs_gate.py"
sys.path.insert(0, str(PLUGIN / "scripts"))
import docs_manifest as M  # noqa: E402
import feature as F  # noqa: E402

PDF = b"%PDF-1.4\nfixture\n"
BRAINSTORM, IMPLEMENT, BA_USER = "agent-hub:brainstorm", "agent-hub:implement", "agent-hub-ba:ba-user"
EXEMPT = ("L0", "L1", "L2-direct", "L-inv", "L-ops", "hotfix")
REQUIREMENTS = "title: T\nrequirements:\n  - {id: R1, text: a}\n"
DONE_ITEMS = "acceptance:\n  - {id: A1, text: 'Khi a th\u00ec b', covers: [R1], how: h}\n"


def confirm_done(cfg, root, slug="demo"):
    """gives the set of root clear done items and stores the user's confirmation of them"""
    path = Path(root) / ".agent-hub" / "docs" / slug / "yeu-cau.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.is_file() else REQUIREMENTS
    path.write_text(text if "acceptance:" in text else text + DONE_ITEMS, encoding="utf-8")
    with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(cfg)}):
        assert F.confirmed_by_user("done", F.offer(Path(root), slug, "done"))


def make_ready(root, slug="chg", lane="L2"):
    """a docs set of root that passes `feature check --stage ready`"""
    root = Path(root)
    ai = root / ".agent-hub" / "docs" / slug
    ai.mkdir(parents=True, exist_ok=True)
    (ai / "yeu-cau.yaml").write_text(REQUIREMENTS + DONE_ITEMS, encoding="utf-8")
    (ai / "ban-giao.yaml").write_text("answers_version: 1\nitems:\n  - {id: R1, status: done, note: x}\n"
                                      "  - {id: A1, status: done, note: y}\n", encoding="utf-8")
    manifest = {"slug": slug, "docs": {}}
    for doc, answers in (("yeu-cau", None), ("ban-giao", {"yeu-cau": 1})):
        pdf = root / "docs" / "ba" / slug / f"{doc}.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(PDF)
        M.bump(manifest, doc, file=f"docs/ba/{slug}/{doc}.pdf", source=f".agent-hub/docs/{slug}/{doc}.yaml",
               pdf_sha=hashlib.sha256(PDF).hexdigest(), source_sha="s", input_sha=M.sha256_file(ai / f"{doc}.yaml"),
               note="first", date="2026-12-01", answers=answers)
    M.save(root, slug, manifest)
    record = ["lane: %s" % lane, "evidence:"]
    for name in ("cases", "tests", "review"):
        (root / f"{slug}-{name}.md").write_text(name, encoding="utf-8")
        record.append(f"  {name}: {slug}-{name}.md")
    (ai / "feature.yaml").write_text("\n".join(record) + "\n", encoding="utf-8")


class GateCase(unittest.TestCase):
    slug = "demo"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="docs-gate-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cfg = self.root / "cfg"
        self.ws = self.root / "ws"
        self.ws.mkdir()

    def write(self, rel, text):
        (self.ws / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.ws / rel).write_text(text)

    def write_sources(self, slug=None):
        """the YAML sources of a docs set, no PDF"""
        slug = slug or self.slug
        self.write(f".agent-hub/docs/{slug}/yeu-cau.yaml", "title: T\nrequirements:\n  - {id: R1, text: a}\n")
        self.write(f".agent-hub/docs/{slug}/ban-giao.yaml", "items:\n  - {id: R1}\n")

    def build_docs(self, docs=("yeu-cau",), slug=None):
        slug = slug or self.slug
        manifest = {"slug": slug, "docs": {}}
        for doc in docs:
            rel = f"docs/ba/{slug}/{doc}.pdf"
            (self.ws / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.ws / rel).write_bytes(PDF)
            M.bump(manifest, doc, file=rel, source=f".agent-hub/docs/{slug}/{doc}.yaml", pdf_sha=hashlib.sha256(PDF).hexdigest(),
                   source_sha="s", note="first", date="2026-12-01", answers=None if doc == "yeu-cau" else {"yeu-cau": 1})
        M.save(self.ws, slug, manifest)

    def run_hook(self, payload, raw=None):
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(self.cfg))
        p = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, cwd=self.ws, env=env,
                           input=raw if raw is not None else json.dumps(payload))
        out = p.stdout.strip()
        res = json.loads(out)["hookSpecificOutput"] if out else None
        res = res or {}
        return p.returncode, res.get("permissionDecision"), res.get("permissionDecisionReason") or res.get("additionalContext", "")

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
        confirm_done(self.cfg, self.ws)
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
        confirm_done(self.cfg, self.ws)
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


class RootAndSpellingTests(GateCase):
    """The F1 table (cwd x path form) and the lane spellings, with CODE_ROOT set to the temporary folder."""

    def setUp(self):
        super().setUp()
        self.code = self.root / "code"
        (self.code / "openspec").mkdir(parents=True)   # CODE_ROOT itself holds openspec/, as on the reported machine
        self.ws = self.code / "app"
        (self.ws / "openspec" / "changes" / "c").mkdir(parents=True)
        (self.ws / "openspec" / "changes" / "c" / "design.yaml").write_text("requirements_doc_version: 1\n")
        self.outside = self.root / "outside"
        self.outside.mkdir()
        self.build_docs(("yeu-cau", "ke-hoach"))
        confirm_done(self.cfg, self.ws)
        env = mock.patch.dict(os.environ, {"CODE_ROOT": str(self.code)})
        env.start()
        self.addCleanup(env.stop)

    def gate(self, cwd, docs_dir, plan_dir=None, agent=BRAINSTORM, lane_line="lane: L3"):
        brief = "%s\ndocs_dir: %s\n%sDo it." % (lane_line, docs_dir, "plan_dir: %s\n" % plan_dir if plan_dir else "")
        return self.run_hook({"tool_name": "Agent", "cwd": str(cwd), "tool_input": {"subagent_type": agent, "description": "d", "prompt": brief}})

    def test_relative_docs_dir_from_a_repo_without_openspec_resolves_to_that_repo(self):
        plain = self.code / "hub"
        plain.mkdir()
        self.ws = plain
        self.build_docs()
        self.assertEqual(self.gate(plain, "docs/ba/demo")[:2], (0, None))

    def test_relative_docs_dir_from_a_repo_with_openspec_is_allowed(self):
        self.assertEqual(self.gate(self.ws, "docs/ba/demo", "openspec/changes/c", IMPLEMENT)[:2], (0, None))

    def test_absolute_docs_dir_from_outside_is_allowed(self):
        self.assertEqual(self.gate(self.outside, self.ws / "docs/ba/demo")[:2], (0, None))

    def test_relative_plan_dir_resolves_from_the_session_root_not_the_docs_root(self):
        docs = self.ws / "docs/ba/demo"
        self.ws = self.code / "other"
        (self.ws / "openspec" / "changes" / "d").mkdir(parents=True)
        (self.ws / "openspec" / "changes" / "d" / "design.yaml").write_text("requirements_doc_version: 1\n")
        self.assertEqual(self.gate(self.ws, docs, "openspec/changes/d", IMPLEMENT)[:2], (0, None))

    def test_relative_plan_dir_falls_back_to_the_docs_root(self):
        self.assertEqual(self.gate(self.outside, self.ws / "docs/ba/demo", "openspec/changes/c", IMPLEMENT)[:2], (0, None))

    def test_both_absolute_paths_are_allowed(self):
        self.assertEqual(self.gate(self.outside, self.ws / "docs/ba/demo", self.ws / "openspec/changes/c", IMPLEMENT)[:2], (0, None))

    def test_a_refusal_prints_the_absolute_folder_searched(self):
        rc, dec, why = self.gate(self.outside, "docs/ba/demo")
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn(str(self.outside / "docs" / "ba" / "demo"), why)

    def test_lane_spellings_are_accepted(self):
        for line in ("lane: `L2`", "**lane:** L2", '"lane": "L2",'):
            with self.subTest(line=line):
                self.assertEqual(self.gate(self.ws, "docs/ba/demo", lane_line=line)[:2], (0, None))


class NestedWorkspaceTests(GateCase):
    """A repo below the artifact root keeps its own docs manifest."""

    def setUp(self):
        super().setUp()
        self.code = self.root / "code"
        self.outer = self.code / "ws"
        self.app = self.outer / "app"
        self.app.mkdir(parents=True)
        env = mock.patch.dict(os.environ, {"CODE_ROOT": str(self.code)})
        env.start()
        self.addCleanup(env.stop)

    def from_app(self, tool, tool_input):
        return self.run_hook({"tool_name": tool, "cwd": str(self.app), "tool_input": tool_input})

    def spawn_from_app(self):
        return self.from_app("Agent", {"subagent_type": BRAINSTORM, "description": "d",
                                       "prompt": "lane: L2\ndocs_dir: docs/ba/demo\nDo it."})

    def test_docs_beside_the_manifest_in_the_nested_repo_are_allowed(self):
        self.ws = self.app
        self.build_docs()
        self.assertEqual(self.spawn_from_app()[:2], (0, None))

    def test_no_manifest_anywhere_is_denied_at_the_artifact_root(self):
        rc, dec, why = self.spawn_from_app()
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn(str(self.outer / "docs" / "ba" / "demo"), why)

    def test_docs_at_the_artifact_root_are_allowed_from_the_nested_repo(self):
        self.ws = self.outer
        self.build_docs()
        self.assertEqual(self.spawn_from_app()[:2], (0, None))

    def test_archive_checks_the_manifest_of_the_nested_repo(self):
        self.ws = self.app
        self.build_docs(slug="chg")
        rc, dec, why = self.from_app("Bash", {"command": "openspec archive chg --yes"})
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("ban-giao", why)


class ArchiveTests(GateCase):
    def test_archive_denied_when_ban_giao_missing(self):
        self.build_docs(slug="chg")
        rc, dec, why = self.bash("openspec archive chg --yes")
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("ban-giao", why)

    def commit_change(self, change, date):
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
                   GIT_COMMITTER_EMAIL="t@example.com", GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_DATE=date + "T10:00:00",
                   GIT_COMMITTER_DATE=date + "T10:00:00")
        self.write("openspec/changes/%s/proposal.md" % change, change)
        for args in (("init", "-q"), ("add", "openspec"), ("commit", "-q", "-m", change)):
            subprocess.run(["git", "-C", str(self.ws), *args], check=True, capture_output=True, env=env)

    def test_archive_with_no_set_outside_the_record_gate_only_warns(self):
        rc, dec, warning = self.bash("openspec archive other --yes")
        self.assertEqual((rc, dec), (0, None))
        self.assertIn("no docs set", warning)

    def test_an_exempt_record_with_no_set_is_archived(self):
        self.write(".agent-hub/project.json", "{}")
        for lane in ("hotfix", "tweak"):
            with self.subTest(lane=lane):
                self.write(".agent-hub/docs/chg/feature.yaml", "lane: %s\n" % lane)
                self.assertEqual(self.bash("openspec archive chg --yes"), (0, None, ""))
        self.write(".agent-hub/docs/chg/feature.yaml", ": [")
        self.assertEqual(self.bash("openspec archive chg --yes")[1], "deny")

    def test_a_change_older_than_the_gate_is_archived_with_a_warning(self):
        self.commit_change("old", "2026-12-01")
        self.commit_change("new", "2026-12-20")
        self.write(".agent-hub/project.json", '{"feature_gate_from": "2026-12-16"}')
        rc, dec, warning = self.bash("openspec archive old --yes")
        self.assertEqual((rc, dec), (0, None))
        self.assertIn("no docs set", warning)
        self.assertEqual(self.bash("openspec archive new --yes")[1], "deny")

    def test_a_change_older_than_the_gate_needs_its_documents_but_no_record(self):
        self.commit_change("chg", "2026-12-01")
        self.write(".agent-hub/project.json", '{"feature_gate_from": "2026-12-16"}')
        make_ready(self.ws)
        (self.ws / ".agent-hub/docs/chg/feature.yaml").unlink()
        self.assertEqual(self.bash("openspec archive chg --yes")[:2], (0, None))
        (self.ws / "docs/ba/chg/ban-giao.pdf").unlink()
        self.assertEqual(self.bash("openspec archive chg --yes")[1], "deny")

    def created(self, change, date):
        """a change of a hub that is not under git: only its .openspec.yaml dates it"""
        self.write("openspec/changes/%s/.openspec.yaml" % change, "schema: spec-driven\ncreated: %s\n" % date)

    def test_without_git_the_created_date_of_the_change_decides(self):
        self.write(".agent-hub/project.json", '{"feature_gate_from": "2026-12-16"}')
        self.created("old", "2026-12-01")
        self.created("new", "2026-12-20")
        self.assertEqual(self.bash("openspec archive old --yes")[:2], (0, None))
        self.assertEqual(self.bash("openspec archive new --yes")[1], "deny")

    def test_no_gate_date_or_no_change_date_only_warns(self):
        self.created("chg", "2026-12-20")
        for settings in ("{}", '{"feature_gate_from": "9999-01-01"}'):
            with self.subTest(settings=settings):
                self.write(".agent-hub/project.json", settings)
                rc, dec, warning = self.bash("openspec archive chg --yes")
                self.assertEqual((rc, dec), (0, None))
                self.assertIn("no docs set", warning)
        self.write(".agent-hub/project.json", '{"feature_gate_from": "2026-12-16"}')
        self.write("openspec/changes/undated/proposal.md", "x")
        rc, dec, warning = self.bash("openspec archive undated --yes")
        self.assertEqual((rc, dec), (0, None))
        self.assertIn("no docs set", warning)

    def test_archive_of_a_change_with_no_docs_set_is_denied(self):   # AC-3.1-1
        self.write(".agent-hub/project.json", '{"feature_gate_from": "2026-12-16"}')
        self.created("other", "2026-12-20")
        rc, dec, why = self.bash("openspec archive other --yes")
        self.assertIn("agent-hub feature link %s --lane <lane>" % (self.ws / "docs" / "ba" / "other"), why)
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn(str(self.ws / ".agent-hub" / "docs" / "other" / "docs.yaml"), why)
        self.assertEqual(self.bash("openspec archive"), (0, None, ""))

    def test_archive_of_a_complete_record_is_allowed(self):   # AC-3.1-2
        make_ready(self.ws)
        self.assertEqual(self.bash("openspec archive chg --yes"), (0, None, ""))

    def test_archive_needs_the_ready_record_beyond_the_documents(self):
        make_ready(self.ws)
        (self.ws / "chg-review.md").write_text("")
        rc, dec, why = self.bash("openspec archive chg --yes")
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("FAIL review", why)

    def test_a_hotfix_record_is_never_stopped(self):
        self.write(".agent-hub/docs/chg/yeu-cau.yaml", REQUIREMENTS)
        self.write(".agent-hub/docs/chg/feature.yaml", "lane: hotfix\n")
        self.assertEqual(self.bash("openspec archive chg --yes")[:2], (0, None))

    def test_a_fault_in_the_ready_check_refuses_and_says_why(self):
        make_ready(self.ws)
        self.write(".agent-hub/docs/chg/feature.yaml", ": [")
        rc, dec, why = self.bash("openspec archive chg --yes")
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("feature.yaml", why)

    def test_the_change_folder_of_the_checkout_is_the_one_judged(self):
        make_ready(self.ws, lane="L3")
        self.write(".agent-hub/project.json", "{}")
        self.write("sub/openspec/changes/chg/tasks.md", "- [x] 1.1 done\n")
        rc, dec, why = self.run_hook({"tool_name": "Bash", "cwd": str(self.ws / "sub"),
                                      "tool_input": {"command": "openspec archive chg --yes"}})
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("FAIL cases", why)
        self.assertNotIn("FAIL change", why)

    def test_after_approve_needs_the_ready_record(self):
        make_ready(self.ws)
        brief = "lane: L2\ndocs_dir: docs/ba/chg\nafter_approve: true\nDo it."
        self.assertEqual(self.spawn(IMPLEMENT, brief), (0, None, ""))
        (self.ws / "chg-tests.md").unlink()
        rc, dec, why = self.spawn(IMPLEMENT, brief)
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("FAIL tests", why)

    def test_other_bash_commands_pass(self):
        self.assertEqual(self.bash("ls; openspec validate chg")[:2], (0, None))


def git_repo(path):
    """-> path as a fresh git repo"""
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True, capture_output=True)
    return path


class RepoCase(GateCase):
    """Git repos under a temporary CODE_ROOT, spawns made from inside one."""

    def setUp(self):
        super().setUp()
        self.code = self.root / "code"
        self.code.mkdir()
        env = mock.patch.dict(os.environ, {"CODE_ROOT": str(self.code)})
        env.start()
        self.addCleanup(env.stop)
        self.repo = git_repo(self.code / "api")

    def build_at(self, folder, slug=None):
        self.ws = folder
        self.build_docs(slug=slug)

    def spawn_at(self, cwd, docs_dir="docs/ba/demo"):
        brief = "lane: L2\ndocs_dir: %s\nDo it." % docs_dir
        return self.run_hook({"tool_name": "Agent", "cwd": str(cwd),
                              "tool_input": {"subagent_type": BRAINSTORM, "description": "d", "prompt": brief}})


class RegisteredProjectTests(RepoCase):
    def setUp(self):
        super().setUp()
        self.hub = self.code / "shop"
        (self.hub / ".agent-hub").mkdir(parents=True)
        (self.hub / ".agent-hub" / "project.json").write_text(json.dumps({"repos": {"api": {"path": str(self.repo)}}}))
        (self.cfg / "agent-hub").mkdir(parents=True)
        (self.cfg / "agent-hub" / "projects.json").write_text(json.dumps({"parents": [str(self.hub)]}))
        self.ws = self.code

    def test_gate_names_stray_set(self):
        self.build_at(self.hub)
        self.build_at(self.repo)
        rc, dec, note = self.spawn_at(self.repo)
        self.assertEqual((rc, dec), (0, None))
        self.assertIn(str(self.repo / "docs" / "ba" / "demo"), note)

    def test_a_set_only_in_a_repo_does_not_count_and_is_named(self):
        self.build_at(self.repo)
        rc, dec, why = self.spawn_at(self.repo)
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("searched %s" % (self.hub / "docs" / "ba" / "demo"), why)
        self.assertIn(str(self.repo / "docs" / "ba" / "demo"), why)

    def test_a_stray_set_in_a_sibling_repo_is_named_from_the_hub_folder(self):
        self.build_at(self.hub)
        self.build_at(self.repo)
        self.assertIn(str(self.repo / "docs" / "ba" / "demo"), self.spawn_at(self.hub)[2])

    def test_a_hub_set_alone_passes_without_a_note(self):
        self.build_at(self.hub)
        self.assertEqual(self.spawn_at(self.repo), (0, None, ""))

    def test_archive_checks_the_hub_and_names_the_stray_set(self):
        self.build_at(self.repo, slug="chg")
        (self.hub / ".agent-hub" / "project.json").write_text(json.dumps({"repos": {"api": {"path": str(self.repo)}},
                                                                          "feature_gate_from": "2026-12-16"}))
        change = self.hub / "openspec" / "changes" / "chg"
        change.mkdir(parents=True)
        (change / ".openspec.yaml").write_text("created: 2026-12-20\n")
        rc, dec, warning = self.run_hook({"tool_name": "Bash", "cwd": str(self.repo), "tool_input": {"command": "openspec archive chg"}})
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn(str(self.hub / ".agent-hub" / "docs" / "chg" / "docs.yaml"), warning)
        self.assertIn(str(self.repo / "docs" / "ba" / "chg"), warning)


class UndecidedRepoTests(RepoCase):
    def assert_asks(self, why):
        self.assertIn("agent-hub project add-repo", why)
        self.assertIn("agent-hub project init", why)
        self.assertIn("agent-hub project own %s" % self.repo, why)

    def test_gate_asks_once_for_undecided_repo(self):
        rc, dec, why = self.spawn_at(self.repo)
        self.assertEqual((rc, dec), (0, "deny"))
        self.assert_asks(why)
        (self.cfg / "agent-hub").mkdir(parents=True)
        (self.cfg / "agent-hub" / "projects.json").write_text(json.dumps({"own": [str(self.repo)]}))
        self.assertNotIn("project own", self.spawn_at(self.repo)[2])
        self.build_at(self.repo)
        self.assertEqual(self.spawn_at(self.repo), (0, None, ""))

    def test_an_absolute_docs_dir_without_documents_also_asks(self):
        rc, dec, why = self.spawn_at(self.repo, self.repo / "docs" / "ba" / "demo")
        self.assertEqual((rc, dec), (0, "deny"))
        self.assert_asks(why)
        self.assertIn("FAIL D1", why)

    def test_an_absolute_docs_dir_with_its_manifest_keeps_working(self):
        elsewhere = self.root / "elsewhere"
        self.build_at(elsewhere)
        self.assertEqual(self.spawn_at(self.repo, elsewhere / "docs" / "ba" / "demo"), (0, None, ""))

    def test_archive_from_an_undecided_repo_warns_with_both_commands(self):
        rc, dec, warning = self.run_hook({"tool_name": "Bash", "cwd": str(self.repo), "tool_input": {"command": "openspec archive chg"}})
        self.assertEqual((rc, dec), (0, None))
        self.assert_asks(warning)


class UntilEndTests(GateCase):
    """Work starts on the YAML source; the PDFs are due at the end."""

    def test_yaml_enough_until_end(self):
        self.write_sources(slug="chg")
        confirm_done(self.cfg, self.ws, "chg")
        brief = "lane: L2\ndocs_dir: docs/ba/chg\nDo it."
        self.assertEqual(self.spawn(IMPLEMENT, brief), (0, None, ""))
        rc, dec, why = self.bash("openspec archive chg --yes")
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("FAIL D1", why)
        self.assertIn("ban-giao.pdf", why)

    def boxes_only(self):
        """a project with docs off: only the task boxes are judged"""
        self.write(".agent-hub/project.json", '{"docs": "off"}')

    def test_archive_refuses_open_boxes(self):
        self.boxes_only()
        tasks = "openspec/changes/chg/tasks.md"
        self.write(tasks, "- [x] 1.1 done\n- [ ] 1.2 open\n- [ ] 1.3 empty note (partial: )\n")
        rc, dec, why = self.bash("openspec archive chg --yes")
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("1.2 open", why)
        self.assertIn("1.3 empty note", why)
        self.assertNotIn("1.1 done", why)
        self.write(tasks, "- [x] 1.1 done\n- [ ] 1.2 open (partial: the export waits for the vendor)\n")
        self.assertEqual(self.bash("openspec archive chg --yes")[:2], (0, None))

    def test_every_archive_is_checked_in_the_folder_it_runs_in(self):
        self.boxes_only()
        self.write("openspec/changes/chg/tasks.md", "- [ ] 1.2 open\n")
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()

        def from_folder(cwd, command):
            return self.run_hook({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)})

        for cwd, command in ((elsewhere, "cd %s && openspec archive chg --yes" % self.ws),
                             (self.ws, "openspec archive done --yes && openspec archive chg --yes"),
                             (self.ws, "(cd /tmp); openspec archive chg --yes")):
            with self.subTest(command=command):
                rc, dec, why = from_folder(cwd, command)
                self.assertEqual((rc, dec), (0, "deny"))
                self.assertIn("1.2 open", why)
        rc, dec, why = from_folder(self.ws, 'cd "$X" && openspec archive chg --yes')
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("write the path out", why)
        self.assertEqual(from_folder(self.ws, "cd %s && ls" % self.ws), (0, None, ""))

    def test_archive_from_the_top_of_the_checkout_is_judged_there(self):
        self.boxes_only()
        subprocess.run(["git", "init", "-q", str(self.ws)], check=True)
        self.write("openspec/changes/chg/tasks.md", "- [ ] 1.2 open\n")
        self.write("openspec/changes/ready/tasks.md", "- [x] 1.1 done\n")
        self.write("sub/openspec/changes/chg/tasks.md", "- [x] 1.1 done\n")
        self.write("sub/openspec/changes/ready/tasks.md", "- [ ] 1.2 open below\n")

        def from_sub(command, cwd=self.ws / "sub"):
            return self.run_hook({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)})

        for start in ("cd $(git rev-parse --show-toplevel) && ", 'cd "$(git rev-parse --show-toplevel)" && ', "cd $( git rev-parse --show-toplevel );"):
            with self.subTest(start=start):
                rc, dec, why = from_sub(start + "openspec archive chg --yes")
                self.assertEqual((rc, dec), (0, "deny"))
                self.assertIn("1.2 open", why)
                self.assertEqual(from_sub(start + "openspec archive ready --yes")[:2], (0, None))
        for command in ("cd '$(git rev-parse --show-toplevel)' ; openspec archive ready", "cd $(git -C /x rev-parse --show-toplevel) && openspec archive ready",
                        "git() { echo /x; }; cd $(git rev-parse --show-toplevel) && openspec archive ready",
                        "GIT_WORK_TREE=/x; cd $(git rev-parse --show-toplevel) && openspec archive ready",
                        "cd $(git rev-parse --show-toplevel)/$X && openspec archive ready",
                        "cd $(git rev-parse --show-toplevel) && cd $X && openspec archive ready",
                        "cd $(git\nrev-parse --show-toplevel) && openspec archive ready",
                        "cd $(git rev-parse --show-toplevel || echo /x) && openspec archive ready"):
            with self.subTest(command=command):
                self.assertEqual(from_sub(command)[1], "deny")
        outside = self.root / "outside"
        outside.mkdir()
        rc, dec, why = from_sub("cd $(git rev-parse --show-toplevel) && openspec archive ready", outside)
        self.assertEqual(dec, "deny")
        self.assertIn("write the path out", why)

    def test_archive_named_only_in_quoted_text_is_not_an_archive(self):
        self.write("openspec/changes/chg/tasks.md", "- [ ] 1.2 open\n")
        for command in ('cd "$X" && git commit -m "docs: after openspec archive chg"',
                        'cd "$X" && grep -rn "run openspec archive chg" docs',
                        'git commit -m "docs: run openspec archive chg later"'):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), (0, None, ""))

    def test_continued_lines_and_shell_strings_are_still_checked(self):
        self.write("openspec/changes/chg/tasks.md", "- [ ] 1.2 open\n")
        for command in ("openspec archive \\\n  chg --yes", "openspec archive --yes \\\n  chg", "openspec \\\narchive chg",
                        "bash -c 'openspec archive chg'", 'sh -lc "true; openspec archive chg"',
                        'timeout 60 bash -c "openspec archive chg"', "echo `openspec archive chg`",
                        "npx openspec archive chg", 'openspec archive "chg" 2>&1 | tail'):
            with self.subTest(command=command):
                rc, dec, why = self.bash(command)
                self.assertEqual((rc, dec), (0, "deny"))
                self.assertIn("1.2 open", why)

    def test_new_lanes_need_no_docs(self):
        for lane in ("tweak", "spike"):
            for agent, extra in ((BRAINSTORM, ""), (IMPLEMENT, ""), (BA_USER, "mode: end\n")):
                with self.subTest(lane=lane, agent=agent):
                    self.assertEqual(self.spawn(agent, "lane: %s\n%sDo it." % (lane, extra)), (0, None, ""))

    def test_archive_of_a_planned_change_needs_ke_hoach(self):
        self.build_docs(("yeu-cau", "ban-giao"), slug="chg")
        self.write("openspec/changes/chg/plan.vi.md", "# plan\n")
        rc, dec, why = self.bash("openspec archive chg --yes")
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("ke-hoach", why)


class DocsSettingTests(RepoCase):
    """The docs key of project.json: required, end-only, off."""

    def setUp(self):
        super().setUp()
        self.hub = self.code / "shop"
        (self.cfg / "agent-hub").mkdir(parents=True)
        (self.cfg / "agent-hub" / "projects.json").write_text(json.dumps({"parents": [str(self.hub)]}))
        self.ws = self.hub

    def set_docs(self, value):
        self.write(".agent-hub/project.json", json.dumps({"docs": value, "repos": {"api": {"path": str(self.repo)}}}))

    def implement(self, lines=""):
        return self.run_hook({"tool_name": "Agent", "cwd": str(self.repo), "tool_input": {
            "subagent_type": IMPLEMENT, "description": "d", "prompt": "lane: L2\n%sDo it." % lines}})

    def archive(self):
        return self.run_hook({"tool_name": "Bash", "cwd": str(self.repo), "tool_input": {"command": "openspec archive chg"}})

    def test_required_and_an_unknown_value_still_need_the_source_at_start(self):
        for value in ("required", "of"):
            with self.subTest(value=value):
                self.set_docs(value)
                self.assertEqual(self.implement("docs_dir: docs/ba/chg\n")[1], "deny")

    def test_end_only_checks_no_document_before_the_end_but_still_asks_the_done_items(self):
        self.set_docs("end-only")
        self.assertEqual(self.implement()[1], "deny")
        self.assertIn("feature confirm", self.implement("docs_dir: docs/ba/chg\n")[2])
        confirm_done(self.cfg, self.hub, "chg")
        self.assertEqual(self.implement("docs_dir: docs/ba/chg\n"), (0, None, ""))
        self.assertEqual(self.implement("docs_dir: docs/ba/chg\nafter_approve: true\n")[1], "deny")
        self.write_sources(slug="chg")
        self.assertEqual(self.archive()[1], "deny")

    def test_off_checks_no_docs_but_still_refuses_open_boxes(self):
        self.set_docs("off")
        self.write_sources(slug="chg")
        self.assertEqual(self.implement(), (0, None, ""))
        self.assertEqual(self.implement("after_approve: true\n"), (0, None, ""))
        self.assertEqual(self.archive(), (0, None, ""))
        self.write("openspec/changes/chg/tasks.md", "- [ ] 1.1 open\n")
        self.assertEqual(self.archive()[1], "deny")


class DoneItemsTests(GateCase):
    """implement starts only on done items the user confirmed as they stand (AC-2.3-1, AC-2.3-2)."""

    BRIEF = "lane: %s\ndocs_dir: docs/ba/demo\nDo it."

    def setUp(self):
        super().setUp()
        self.build_docs()

    def assert_refused(self, lane, why_part):
        rc, dec, why = self.spawn(IMPLEMENT, self.BRIEF % lane)
        self.assertEqual((rc, dec), (0, "deny"), why)
        self.assertIn("agent-hub feature confirm %s" % (self.ws / "docs" / "ba" / "demo"), why)
        self.assertIn(why_part, why)

    def test_unconfirmed_items_are_refused(self):
        self.write(".agent-hub/docs/demo/yeu-cau.yaml", REQUIREMENTS + DONE_ITEMS)
        for lane in ("L2", "L-cfg"):
            with self.subTest(lane=lane):
                self.assert_refused(lane, "not confirmed")

    def test_no_items_are_refused(self):
        self.assert_refused("L2", "not clear")

    def test_confirmed_items_pass_until_they_change(self):
        confirm_done(self.cfg, self.ws)
        self.assertEqual(self.spawn(IMPLEMENT, self.BRIEF % "L2"), (0, None, ""))
        self.write(".agent-hub/docs/demo/yeu-cau.yaml", REQUIREMENTS + DONE_ITEMS.replace("how: h", "how: other"))
        self.assert_refused("L2", "changed")

    def test_exempt_briefs_and_brainstorm_are_not_asked(self):
        for lane in ("tweak", "L1", "hotfix"):
            with self.subTest(lane=lane):
                self.assertEqual(self.spawn(IMPLEMENT, self.BRIEF % lane), (0, None, ""))
        self.assertEqual(self.spawn(IMPLEMENT, "lane: L2\nhotfix: true\nDo it."), (0, None, ""))
        self.assertEqual(self.spawn(BRAINSTORM, self.BRIEF % "L2"), (0, None, ""))

    def test_a_fault_in_the_check_refuses_and_says_why(self):
        confirm_done(self.cfg, self.ws)
        self.write(".agent-hub/docs/demo/feature.yaml", ": [")
        rc, dec, why = self.spawn(IMPLEMENT, self.BRIEF % "L2")
        self.assertEqual((rc, dec), (0, "deny"))
        self.assertIn("feature.yaml", why)


class FailOpenTests(GateCase):
    def test_garbage_stdin_exits_zero_with_no_output(self):
        self.assertEqual(self.run_hook(None, raw="{not json"), (0, None, ""))

    def test_missing_tool_input_exits_zero(self):
        self.assertEqual(self.run_hook({"tool_name": "Agent"})[:2], (0, None))


if __name__ == "__main__":
    unittest.main()
