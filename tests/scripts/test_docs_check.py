"""scripts/docs_check.py: the docs gate checks D1-D7 per stage and `clean` against the artifact-layout allowlist."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub"
sys.path.insert(0, str(ROOT / "scripts"))
import docs_check as C  # noqa: E402
import docs_manifest as M  # noqa: E402

PDF = b"%PDF-1.4\nfixture\n"
YEU_CAU = "title: T\nsummary: S\nrequirements:\n  - {id: R1, text: a}\nacceptance:\n  - {id: A1, text: b, covers: [R1]}\n"
LEFTOVER = ".cm-tmp/docs-build-demo-yeu-cau/yeu-cau.html"   # a file the hub generates, so clean may remove it
BAN_GIAO = "answers_version: 1\nitems:\n  - {id: R1, status: done, note: x}\n  - {id: A1, status: done, note: y}\n"


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


class Fixture(unittest.TestCase):
    slug = "demo"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="docs-check-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.docs = self.root / "docs" / "ba" / self.slug
        write(self.root / f".agent-hub/docs/{self.slug}/yeu-cau.yaml", YEU_CAU)
        write(self.root / f".agent-hub/docs/{self.slug}/ban-giao.yaml", BAN_GIAO)
        self.manifest = {"slug": self.slug, "docs": {}}
        self.add("yeu-cau")
        self.add("ban-giao", answers={"yeu-cau": 1})
        self.save()

    def add(self, doc, answers=None, pdf=PDF, source=None):
        """a version as an earlier release recorded it: no input_sha256, source_sha256 over source, template and answers"""
        rel = f"docs/ba/{self.slug}/{doc}.pdf"
        source = source or f".agent-hub/docs/{self.slug}/{doc}.yaml"
        write(self.root / rel, pdf)
        src, template = self.root / source, ROOT / "templates" / "docs" / f"{doc}.html"
        data = (src.read_bytes() if src.is_file() else b"") + template.read_bytes() + json.dumps(answers or {}, sort_keys=True).encode()
        M.bump(self.manifest, doc, file=rel, source=source, pdf_sha=hashlib.sha256(pdf).hexdigest(),
               source_sha=hashlib.sha256(data).hexdigest(), note="first", date="2026-12-01", answers=answers)

    def save(self):
        M.save(self.root, self.slug, self.manifest)

    def check(self, stage, plan_dir=None):
        return C.check_docs(self.root, self.slug, stage, plan_dir)

    def failing(self, stage, check_id, plan_dir=None):
        got = self.check(stage, plan_dir)
        self.assertTrue(any(line.startswith(f"FAIL {check_id} ") for line in got), got)
        return got


class StageChecksTests(Fixture):
    def test_clean_fixture_passes_every_stage(self):
        for stage in C.STAGES:
            self.assertEqual(self.check(stage), [], stage)

    def test_d1_missing_pdf(self):
        (self.docs / "yeu-cau.pdf").unlink()
        self.failing("end", "D1")

    def test_d1_not_a_pdf(self):
        write(self.docs / "yeu-cau.pdf", b"<html>")
        self.failing("end", "D1")

    def test_d1_over_ten_megabytes(self):
        write(self.docs / "yeu-cau.pdf", b"%PDF-" + b"0" * C.MAX_PDF_BYTES)
        self.failing("end", "D1")

    def test_d2_pdf_edited_after_the_build(self):
        write(self.docs / "yeu-cau.pdf", PDF + b"hand edit")
        self.failing("end", "D2")

    def test_d2_manifest_without_sha(self):
        self.manifest["docs"]["yeu-cau"]["sha256"] = ""
        self.save()
        self.failing("end", "D2")

    def test_d3_history_not_increasing(self):
        h = self.manifest["docs"]["yeu-cau"]["history"]
        h.append({"version": 1, "date": "2026-12-02", "note": "again"})
        self.manifest["docs"]["yeu-cau"]["version"] = 1
        self.save()
        self.failing("start", "D3")

    def test_d3_last_version_differs_from_version(self):
        self.manifest["docs"]["yeu-cau"]["version"] = 5
        self.save()
        self.failing("start", "D3")

    def test_d3_date_decreases(self):
        e = self.manifest["docs"]["yeu-cau"]
        e["history"].append({"version": 2, "date": "2026-11-30", "note": "later but dated earlier"})
        e["version"] = 2
        self.save()
        self.failing("start", "D3")

    def test_d3_empty_note(self):
        self.manifest["docs"]["yeu-cau"]["history"][0]["note"] = "  "
        self.save()
        self.failing("start", "D3")

    def test_d4_ban_giao_answers_an_older_requirements_version(self):
        self.add("yeu-cau")   # yeu-cau is at version 2 now
        self.save()
        self.failing("end", "D4")

    def test_d4_ke_hoach_answers_an_older_requirements_version(self):
        self.add("ke-hoach", answers={"yeu-cau": 7}, source="openspec/changes/x/plan.vi.md")
        write(self.root / "openspec/changes/x/design.yaml", "requirements_doc_version: 1\n")
        self.save()
        self.failing("plan", "D4", plan_dir="openspec/changes/x")

    def test_d5_design_yaml_names_another_version(self):
        self.add("ke-hoach", answers={"yeu-cau": 1}, source="openspec/changes/x/plan.vi.md")
        write(self.root / "openspec/changes/x/design.yaml", "requirements_doc_version: 3\n")
        self.save()
        self.failing("plan", "D5", plan_dir="openspec/changes/x")

    def test_plan_stage_with_ke_hoach_and_matching_design_passes(self):
        self.add("ke-hoach", answers={"yeu-cau": 1}, source="openspec/changes/x/plan.vi.md")
        write(self.root / "openspec/changes/x/design.yaml", "requirements_doc_version: 1\n")
        self.save()
        self.assertEqual(self.check("plan", "openspec/changes/x"), [])

    def test_d5_is_not_checked_without_a_plan_dir(self):
        self.assertEqual(self.check("plan"), [])

    def test_d6_ban_giao_misses_a_row(self):
        write(self.root / f".agent-hub/docs/{self.slug}/ban-giao.yaml", "answers_version: 1\nitems:\n  - {id: R1, status: done, note: x}\n")
        got = self.failing("end", "D6")
        self.assertIn("A1", got[0])

    def test_d6_does_not_fire_before_the_end_stage(self):
        write(self.root / f".agent-hub/docs/{self.slug}/ban-giao.yaml", "items: []\n")
        self.assertEqual(self.check("pre-end"), [])

    def test_d7_a_markdown_copy_beside_the_pdf(self):
        write(self.docs / "yeu-cau.md", "x")
        self.failing("start", "D7")

    def test_d7_a_stray_file_in_the_ai_folder(self):
        write(self.root / f".agent-hub/docs/{self.slug}/notes.txt", "x")
        self.failing("start", "D7")

    def test_d7_a_build_temp_left_behind(self):
        write(self.root / ".cm-tmp/docs-build-demo-yeu-cau/yeu-cau.html", "x")
        self.failing("start", "D7")

    def test_d7_ignores_dotfiles_in_both_folders(self):
        write(self.docs / ".DS_Store", "x")
        write(self.root / f".agent-hub/docs/{self.slug}/.DS_Store", "x")
        self.assertEqual(self.check("start"), [])

    def test_d7_ignores_the_build_temp_of_another_slug(self):
        write(self.root / ".cm-tmp/docs-build-other-yeu-cau/yeu-cau.html", "x")
        write(self.root / ".cm-tmp/docs-build-demo-two-yeu-cau/yeu-cau.html", "x")
        self.assertEqual(self.check("start"), [])

    def test_d7_an_unknown_pdf_beside_the_catalogue_ones(self):
        write(self.docs / "extra.pdf", PDF)
        self.failing("start", "D7")

    def test_end_stage_needs_ban_giao_but_start_does_not(self):
        (self.docs / "ban-giao.pdf").unlink()
        self.assertEqual(self.check("start"), [])
        self.failing("end", "D1")

    def test_a_missing_manifest_fails_d1_or_d2_not_a_crash(self):
        (self.root / f".agent-hub/docs/{self.slug}/docs.yaml").unlink()
        self.assertTrue(self.check("end"))

    def test_missing_manifest_messages_name_the_pdf_with_its_slug_folder(self):
        (self.root / f".agent-hub/docs/{self.slug}/docs.yaml").unlink()
        (self.docs / "yeu-cau.pdf").unlink()
        got = self.check("end")
        self.assertTrue(any(l.startswith("FAIL D1 ") and "docs/ba/demo/yeu-cau.pdf" in l for l in got), got)
        self.assertTrue(any(l.startswith("FAIL D3 ") and "docs/ba/demo/yeu-cau.pdf" in l for l in got), got)


class FreshnessTests(Fixture):
    """D8: the PDF was built from the source as it is now"""

    plan = "openspec/changes/x/plan.vi.md"

    def built_plan(self):
        write(self.root / self.plan, "# plan\n")
        self.add("ke-hoach", answers={"yeu-cau": 1}, source=self.plan)
        self.save()

    def archive_change(self):
        target = self.root / "openspec/changes/archive/2026-12-02-x"
        target.parent.mkdir(parents=True)
        os.rename(self.root / "openspec/changes/x", target)
        return target / "plan.vi.md"

    def d8(self, stage="end"):
        return [line for line in self.check(stage) if line.startswith("FAIL D8 ")]

    def test_a_source_edited_after_the_build_names_the_document(self):
        write(self.root / f".agent-hub/docs/{self.slug}/ban-giao.yaml", BAN_GIAO.replace("note: x", "note: edited"))
        got = self.d8()
        self.assertEqual(len(got), 1, got)
        self.assertIn("ban-giao", got[0])

    def test_an_old_manifest_with_an_unchanged_source_passes(self):
        self.assertNotIn("input_sha256", self.manifest["docs"]["ban-giao"]["history"][-1])
        self.assertEqual(self.d8(), [])

    def test_input_sha256_is_compared_with_the_source_alone(self):
        last = self.manifest["docs"]["ban-giao"]["history"][-1]
        last["source_sha256"] = "built with an older template"
        last["input_sha256"] = hashlib.sha256(BAN_GIAO.encode()).hexdigest()
        self.save()
        self.assertEqual(self.d8(), [])

    def test_is_not_checked_before_the_end(self):
        write(self.root / f".agent-hub/docs/{self.slug}/ban-giao.yaml", BAN_GIAO.replace("note: x", "note: edited"))
        self.assertEqual(self.d8("pre-end"), [])

    def test_a_source_that_is_gone_fails(self):
        self.built_plan()
        (self.root / self.plan).unlink()
        self.assertIn("ke-hoach", self.d8()[0])

    def test_the_plan_is_found_after_its_change_was_archived(self):
        self.built_plan()
        moved = self.archive_change()
        self.assertEqual(self.d8(), [])
        write(moved, "# plan, edited\n")
        self.assertIn("ke-hoach", self.d8()[0])

    def test_the_archived_change_of_a_longer_name_is_not_taken(self):
        self.built_plan()
        os.rename(self.archive_change().parent, self.root / "openspec/changes/archive/2026-12-02-x-two")
        self.assertIn("missing", self.d8()[0])


class RowStatusTests(Fixture):
    """D9: each R and A row is done with evidence, or waived in feature.yaml"""

    def rows(self, a1):
        write(self.root / f".agent-hub/docs/{self.slug}/ban-giao.yaml",
              f"answers_version: 1\nitems:\n  - {{id: R1, status: done, note: x}}\n  - {a1}\n")

    def waive(self, text):
        write(self.root / f".agent-hub/docs/{self.slug}/feature.yaml", text)

    def d9(self, stage="end"):
        return [line for line in self.check(stage) if line.startswith("FAIL D9 ")]

    def test_a_row_that_is_not_done_names_its_id(self):
        for row in ("{id: A1, status: not-done, note: y}", "{id: A1, status: partial, note: y}", "{id: A1, note: y}"):
            with self.subTest(row=row):
                self.rows(row)
                got = self.d9()
                self.assertEqual(len(got), 1, got)
                self.assertIn("A1", got[0])
                self.assertNotIn("R1", got[0])

    def test_a_done_row_with_no_evidence_fails(self):
        self.rows("{id: A1, status: done, note: ' '}")
        self.assertIn("A1", self.d9()[0])

    def test_a_waiver_with_a_reason_covers_the_row(self):
        self.rows("{id: A1, status: not-done, note: y}")
        self.waive("waivers:\n  - {what: A1, reason: the user dropped it}\n")
        self.assertEqual(self.d9(), [])

    def test_a_waiver_without_a_reason_or_for_another_id_does_not(self):
        self.rows("{id: A1, status: not-done, note: y}")
        for text in ("waivers:\n  - {what: A1}\n", "waivers:\n  - {what: R1, reason: r}\n", "waivers: none\n", ":\n  - ["):
            with self.subTest(text=text):
                self.waive(text)
                self.assertIn("A1", self.d9()[0])

    def test_a_dropped_item_needs_no_done_row(self):
        path = self.root / f".agent-hub/docs/{self.slug}/yeu-cau.yaml"
        self.rows("{id: A1, status: not-done, note: y}")
        data = C.read_yaml(path)
        for row in data["acceptance"]:
            row["text"] = "(b\u1ecf) " + str(row.get("text", ""))
        write(path, json.dumps(data, ensure_ascii=False))
        self.assertEqual(self.d9(), [])

    def test_is_not_checked_before_the_end(self):
        self.rows("{id: A1, status: not-done, note: y}")
        self.assertEqual(self.d9("pre-end"), [])


class OtherSetTests(Fixture):
    """D10: one slug has one set, at the root it is checked from"""

    def d10(self, stage="end"):
        return [line for line in self.check(stage) if line.startswith("FAIL D10 ")]

    def test_a_nested_set_of_the_same_slug_prints_both_paths(self):
        other = self.root / f"docs/app/.agent-hub/docs/{self.slug}"
        write(other / "yeu-cau.yaml", YEU_CAU)
        got = self.d10()
        self.assertEqual(len(got), 1, got)
        self.assertIn(str(other), got[0])
        self.assertIn(str(self.root / f".agent-hub/docs/{self.slug}"), got[0])

    def test_a_shown_folder_of_the_same_slug_in_a_repo_fails(self):
        (self.root / "api/.git").mkdir(parents=True)
        write(self.root / f"api/docs/ba/{self.slug}/ban-giao.pdf", PDF)
        self.assertIn(str(self.root / f"api/docs/ba/{self.slug}"), self.d10()[0])

    def test_a_set_checked_from_inside_another_one_fails(self):
        inner = self.root / "docs/app"
        write(inner / f".agent-hub/docs/{self.slug}/yeu-cau.yaml", YEU_CAU)
        got = [line for line in C.check_docs(inner, self.slug, "end") if line.startswith("FAIL D10 ")]
        self.assertEqual(len(got), 1, got)
        self.assertIn(str(self.root / f".agent-hub/docs/{self.slug}"), got[0])

    def test_other_slugs_empty_folders_and_copies_in_skipped_folders_pass(self):
        write(self.root / ".agent-hub/docs/demo-two/yeu-cau.yaml", YEU_CAU)
        (self.root / f"api/.agent-hub/docs/{self.slug}").mkdir(parents=True)
        for skipped in (".worktrees/w", ".cm-tmp/t", "node_modules/n", "linked"):
            write(self.root / skipped / f".agent-hub/docs/{self.slug}/yeu-cau.yaml", YEU_CAU)
        write(self.root / "linked/.git", "gitdir: elsewhere\n")
        self.assertEqual(self.d10(), [])

    def test_is_not_checked_before_the_end(self):
        write(self.root / f"api/.agent-hub/docs/{self.slug}/yeu-cau.yaml", YEU_CAU)
        self.assertEqual(self.d10("pre-end"), [])


class FeatureRecordTests(Fixture):
    def test_feature_yaml_is_an_allowed_file_of_a_set(self):
        rel = f".agent-hub/docs/{self.slug}/feature.yaml"
        write(self.root / rel, "lane: L2\n")
        self.assertEqual(self.check("end"), [])
        lines = []
        C.clean(self.root, out=lines.append)
        self.assertNotIn(f"KEEP unknown {rel}", lines)


class UntilEndTests(Fixture):
    """Before the end a stage asks for the source of each doc, not its PDF."""

    def unbuild(self):
        (self.root / f".agent-hub/docs/{self.slug}/docs.yaml").unlink()
        for doc in ("yeu-cau", "ban-giao"):
            (self.docs / f"{doc}.pdf").unlink()

    def test_yaml_source_alone_passes_every_stage_but_the_end(self):
        self.unbuild()
        for stage in ("start", "plan", "pre-end"):
            self.assertEqual(self.check(stage), [], stage)
        self.failing("end", "D1")

    def test_a_missing_or_empty_source_fails_the_start(self):
        self.unbuild()
        source = self.root / f".agent-hub/docs/{self.slug}/yeu-cau.yaml"
        for text in ("", "{}\n", "- a\n", ":\n  - ["):
            with self.subTest(text=text):
                write(source, text)
                self.failing("start", "D1")
        source.unlink()
        self.failing("start", "D1")

    def test_a_planned_change_needs_its_plan_text_and_design_at_plan(self):
        self.unbuild()
        self.failing("plan", "D1", plan_dir="openspec/changes/x")
        write(self.root / "openspec/changes/x/plan.vi.md", "# plan\n")
        self.failing("plan", "D5", plan_dir="openspec/changes/x")
        write(self.root / "openspec/changes/x/design.yaml", "requirements_doc_version: 1\n")
        self.assertEqual(self.check("plan", "openspec/changes/x"), [])

    def test_the_end_of_a_planned_change_needs_the_ke_hoach_pdf(self):
        write(self.root / "openspec/changes/x/plan.vi.md", "# plan\n")
        got = self.failing("end", "D1", plan_dir="openspec/changes/x")
        self.assertIn("ke-hoach", got[0])

    def test_open_tasks_skips_ticked_and_partial_boxes(self):
        tasks = self.root / "tasks.md"
        write(tasks, "- [x] 1.1 a\n  - [ ] 1.2 b\n- [ ] 1.3 c (partial: waits (vendor))\n- [ ] 1.4 d (partial:)\n* [ ] 1.5 e\n")
        self.assertEqual(C.open_tasks(tasks), ["- [ ] 1.2 b", "- [ ] 1.4 d (partial:)", "* [ ] 1.5 e"])


class CheckCliTests(Fixture):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "docs.py"), *args], capture_output=True, text=True)

    def test_exit_0_on_the_passing_set_and_1_on_a_failing_one(self):
        ok = self.run_cli("check", str(self.docs), "--stage", "end")
        self.assertEqual((ok.returncode, ok.stdout.split()[0]), (0, "PASS"))
        (self.docs / "yeu-cau.pdf").unlink()
        bad = self.run_cli("check", str(self.docs), "--stage", "end")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("FAIL D1", bad.stdout)

    def test_a_folder_that_is_not_a_docs_set_is_exit_2(self):
        self.assertEqual(self.run_cli("check", str(self.root), "--stage", "start").returncode, 2)

    def test_unknown_stage_is_exit_2(self):
        self.assertEqual(self.run_cli("check", str(self.docs), "--stage", "later").returncode, 2)

    def test_build_without_a_note_on_a_changed_source_is_exit_2(self):
        write(self.root / f".agent-hub/docs/{self.slug}/yeu-cau.yaml", YEU_CAU + "out_of_scope: [x]\n")
        r = self.run_cli("build", "--docs-dir", str(self.docs), "--doc", "yeu-cau")
        self.assertEqual(r.returncode, 2, r.stderr)


def tree(root):
    """-> {relative path: sha256} of every file and symlink under root"""
    out = {}
    for base, _, files in os.walk(root):
        for f in files:
            p = Path(base) / f
            out[str(p.relative_to(root))] = hashlib.sha256(os.readlink(p).encode() if p.is_symlink() else p.read_bytes()).hexdigest()
    return out


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


class RelativeDocsDirTests(Fixture):
    """a relative docs dir names a folder of the project, wherever inside the project the command runs"""

    def setUp(self):
        super().setUp()
        (self.root / "openspec").mkdir()
        self.sub = self.root / "api" / "src"
        self.sub.mkdir(parents=True)

    def cli(self, *args):
        env = dict(os.environ, CODE_ROOT=str(self.root / "no-code"), CLAUDE_CONFIG_DIR=str(self.root / "no-config"))
        return subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "docs.py"), *args],
                              capture_output=True, text=True, cwd=self.sub, env=env)

    def test_check_resolves_a_relative_docs_dir_from_the_project_root(self):
        r = self.cli("check", f"docs/ba/{self.slug}", "--stage", "start")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_clean_resolves_a_relative_docs_dir_from_the_project_root_and_keeps_other_files(self):
        write(self.root / LEFTOVER, "x")
        mine = self.root / ".cm-tmp/docs-build-demo-yeu-cau/notes.txt"
        write(mine, "mine")
        r = self.cli("clean", "--docs-dir", f"docs/ba/{self.slug}", "--apply")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.root / LEFTOVER).exists())
        self.assertTrue(mine.is_file())


class CleanTests(Fixture):
    def setUp(self):
        super().setUp()
        write(self.root / "qa/shot.png", b"x")
        write(self.root / "docs/changes/adhoc/2026-12-01-demo/record.md", "ok")
        write(self.root / ".cm-tmp/some-task/log.txt", "ok")
        write(self.root / "openspec/changes/x/proposal.md", "ok")

    def run_clean(self, apply=False, whole=False):
        return self.run_clean_at(self.root, apply, whole)

    def run_clean_at(self, root, apply=False, whole=False):
        lines = []
        removable = C.clean(root, apply=apply, out=lines.append, whole_workspace=whole)
        return removable, lines

    def test_the_default_in_a_non_git_root_reaches_only_the_artefact_area(self):
        for rel in ("config.local.yml", "docker-compose.yml", "scripts/dev.sh", "secret.cfg"):
            write(self.root / rel, "work")
        write(self.root / LEFTOVER, "x")
        removable, lines = self.run_clean(apply=True)
        self.assertEqual(removable, [LEFTOVER], lines)
        for rel in ("config.local.yml", "docker-compose.yml", "scripts/dev.sh", "secret.cfg", "qa/shot.png"):
            self.assertTrue((self.root / rel).is_file(), rel)

    def test_the_whole_workspace_flag_names_the_unknown_file_and_not_the_allowed_files(self):
        removable, lines = self.run_clean(whole=True)
        self.assertEqual(removable, [])
        self.assertEqual(lines, ["KEEP unknown qa/shot.png"])

    def test_the_whole_workspace_listing_deletes_nothing(self):
        before = tree(self.root)
        self.run_clean(whole=True)
        self.assertEqual(tree(self.root), before)

    def test_the_whole_workspace_flag_never_removes_a_tracked_file(self):
        git(self.root, "init", "-q")
        git(self.root, "add", "qa/shot.png")
        git(self.root, "commit", "-q", "-m", "x")
        write(self.root / LEFTOVER, "x")
        removable, lines = self.run_clean(apply=True, whole=True)
        self.assertEqual(removable, [LEFTOVER], lines)
        self.assertIn("KEEP tracked qa/shot.png", lines)
        self.assertTrue((self.root / "qa/shot.png").is_file())

    def test_a_tracked_file_whose_disk_name_is_decomposed_is_kept(self):
        import unicodedata
        nfc, nfd = (unicodedata.normalize(f, "ghi-ch\u00fa.md") for f in ("NFC", "NFD"))
        write(self.docs / nfc, "tracked")
        git(self.root, "init", "-q")
        git(self.root, "add", "docs/ba/demo/" + nfc)
        git(self.root, "commit", "-q", "-m", "x")
        os.rename(self.docs / nfc, self.docs / nfd)
        if nfc in os.listdir(self.docs):
            self.skipTest("this filesystem keeps the composed name, so the two spellings never differ on disk")
        removable, lines = self.run_clean(apply=True)
        self.assertEqual(removable, [], lines)
        self.assertEqual([l.split()[1] for l in lines], ["tracked"], lines)
        self.assertEqual([n for n in os.listdir(self.docs) if not n.endswith(".pdf")], [nfd])

    def test_a_case_renamed_tracked_file_is_kept(self):
        write(self.docs / "Notes.md", "tracked")
        git(self.root, "init", "-q")
        git(self.root, "config", "core.ignorecase", "true")
        git(self.root, "add", "docs/ba/demo/Notes.md")
        git(self.root, "commit", "-q", "-m", "x")
        os.rename(self.docs / "Notes.md", self.docs / "notes.tmp")
        os.rename(self.docs / "notes.tmp", self.docs / "notes.md")
        if "Notes.md" in os.listdir(self.docs):
            self.skipTest("a case-sensitive filesystem: the rename leaves no case-only difference to test")
        removable, lines = self.run_clean(apply=True)
        self.assertEqual(removable, [], lines)
        self.assertIn("KEEP tracked docs/ba/demo/notes.md", lines)
        self.assertTrue((self.docs / "notes.md").is_file())

    def test_an_nfd_index_entry_is_kept_under_precomposeunicode(self):
        import unicodedata
        nfd = unicodedata.normalize("NFD", "ghi-ch\u00fa.md")
        git(self.root, "init", "-q")
        git(self.root, "config", "core.ignorecase", "false")
        git(self.root, "config", "core.precomposeunicode", "false")  # else update-index composes the name to NFC
        blob = subprocess.run(["git", "-C", str(self.root), "hash-object", "-w", "--stdin"], input=b"tracked",
                              check=True, capture_output=True).stdout.decode().strip()
        git(self.root, "update-index", "--add", "--cacheinfo", f"100644,{blob},docs/ba/demo/{nfd}")
        git(self.root, "config", "core.precomposeunicode", "true")
        write(self.docs / nfd, "tracked")
        if nfd not in os.listdir(self.docs):
            self.skipTest("this filesystem normalises the name away, so no NFD file can exist on disk")
        removable, lines = self.run_clean(apply=True)
        self.assertEqual(removable, [], lines)
        self.assertIn(f"KEEP tracked docs/ba/demo/{nfd}", lines)
        self.assertTrue((self.docs / nfd).is_file())

    def test_the_tracked_set_is_built_once_not_per_candidate(self):
        git(self.root, "init", "-q")
        git(self.root, "config", "core.ignorecase", "false")
        git(self.root, "config", "core.precomposeunicode", "false")
        for i in range(200):
            write(self.root / f".cm-tmp/docs-build-s{i}-yeu-cau/yeu-cau.html", "x")
        calls = []
        real = C.git_run
        C.git_run = lambda root, *a: (calls.append(a), real(root, *a))[1]
        try:
            removable, _ = self.run_clean()
        finally:
            C.git_run = real
        self.assertEqual(len(removable), 200)
        self.assertLess(len(calls), 10, calls[:12])

    def test_a_loose_matching_repo_still_asks_git_for_a_set_miss(self):
        git(self.root, "init", "-q")
        git(self.root, "config", "core.ignorecase", "true")
        write(self.root / LEFTOVER, "x")
        calls = []
        real = C.git_run
        C.git_run = lambda root, *a: (calls.append(a), real(root, *a))[1]
        try:
            removable, _ = self.run_clean()
        finally:
            C.git_run = real
        self.assertEqual(removable, [LEFTOVER])
        self.assertTrue(any("--error-unmatch" in c for c in calls))

    def test_apply_removes_the_leftover_and_its_emptied_folder_only(self):
        write(self.root / LEFTOVER, "x")
        before = tree(self.root)
        self.run_clean(apply=True, whole=True)
        self.assertEqual(tree(self.root), {k: v for k, v in before.items() if k != LEFTOVER})
        self.assertFalse((self.root / LEFTOVER).parent.exists())

    def test_apply_never_removes_a_tracked_file(self):
        git(self.root, "init", "-q")
        git(self.root, "add", "docs/ba/demo/yeu-cau.pdf")
        write(self.docs / "stray.md", "tracked stray")
        git(self.root, "add", "docs/ba/demo/stray.md")
        git(self.root, "commit", "-q", "-m", "x")
        write(self.root / LEFTOVER, "y")
        removable, lines = self.run_clean(apply=True)
        self.assertEqual(removable, [LEFTOVER])
        self.assertIn("KEEP tracked docs/ba/demo/stray.md", lines)
        self.assertTrue((self.docs / "stray.md").is_file())
        self.assertFalse((self.root / LEFTOVER).exists())

    def test_in_a_git_work_tree_untracked_and_ignored_work_survives_apply(self):
        git(self.root, "init", "-q")
        write(self.root / ".gitignore", ".venv/\n.env\n")
        for rel in ("src/new_feature.py", ".env", ".venv/x.py", ".vscode/settings.json", "package-lock.json"):
            write(self.root / rel, "work")
        removable, lines = self.run_clean(apply=True)
        self.assertEqual(removable, [], lines)
        for rel in ("src/new_feature.py", ".env", ".venv/x.py", ".vscode/settings.json", "package-lock.json", "qa/shot.png"):
            self.assertTrue((self.root / rel).is_file(), rel)

    def test_apply_removes_only_hub_generated_files_and_lists_the_rest(self):
        generated = [".agent-hub/docs/demo/.docs-ab12_cd9.tmp", ".cm-tmp/docs-build-demo-yeu-cau/yeu-cau.html",
                     ".cm-tmp/docs-build-demo-yeu-cau/yeu-cau.pdf"]
        by_hand = [".agent-hub/docs/demo/.docs-my-notes.tmp", ".agent-hub/docs/demo/badge-icons/a.svg", ".agent-hub/docs/demo/notes.txt",
                   ".cm-tmp/docs-build-demo-yeu-cau/ban-giao.html", ".cm-tmp/docs-build-demo-yeu-cau/img/logo.png",
                   "docs/ba/demo/.DS_Store", "docs/ba/demo/badge-icons/a.svg", "docs/ba/demo/yeu-cau.md"]
        for rel in generated + by_hand:
            write(self.root / rel, "x")
        for whole in (False, True):
            removable, lines = self.run_clean(apply=True, whole=whole)
            self.assertEqual(removable, [] if whole else generated, lines)
            for rel in by_hand + (["qa/shot.png"] if whole else []):
                self.assertIn(f"KEEP unknown {rel}", lines)
                self.assertTrue((self.root / rel).is_file(), rel)
        for rel in generated:
            self.assertFalse((self.root / rel).exists(), rel)

    def test_in_a_git_work_tree_artefact_litter_is_removed(self):
        git(self.root, "init", "-q")
        write(self.root / LEFTOVER, "x")
        write(self.docs / "yeu-cau.md", "x")
        write(self.root / ".agent-hub/docs/demo/notes.txt", "x")
        write(self.root / "src/new_feature.py", "work")
        removable, _ = self.run_clean(apply=True)
        self.assertEqual(removable, [LEFTOVER])
        self.assertFalse((self.root / LEFTOVER).exists())
        self.assertTrue((self.docs / "yeu-cau.md").is_file())
        self.assertTrue((self.root / "src/new_feature.py").is_file())

    def test_a_root_below_the_git_toplevel_still_keeps_tracked_and_untracked_files(self):
        top = self.root
        pkg = top / "pkg"
        write(pkg / "docs/ba/demo/yeu-cau.pdf", PDF)
        write(pkg / ".agent-hub/docs/demo/docs.yaml", "slug: demo\n")
        write(pkg / "docs/ba/demo/stray.md", "tracked")
        write(pkg / "qa/keep.txt", "tracked")
        git(top, "init", "-q")
        git(top, "add", "pkg")
        git(top, "commit", "-q", "-m", "x")
        write(pkg / "docs/ba/demo/stray.md", "tracked and modified")
        write(pkg / "src/new.py", "work")
        write(pkg / LEFTOVER, "litter")
        removable, lines = self.run_clean_at(pkg, apply=True)
        self.assertEqual(removable, [LEFTOVER], lines)
        self.assertIn("KEEP tracked docs/ba/demo/stray.md", lines)
        for rel in ("docs/ba/demo/stray.md", "qa/keep.txt", "src/new.py"):
            self.assertTrue((pkg / rel).is_file(), rel)

    def test_when_git_cannot_say_nothing_is_removed(self):
        git(self.root, "init", "-q")
        write(self.docs / "yeu-cau.md", "x")
        real = C.git_run
        C.git_run = lambda *a: (_ for _ in ()).throw(RuntimeError("git cannot be run: boom"))
        self.addCleanup(setattr, C, "git_run", real)
        removable, lines = self.run_clean(apply=True)
        self.assertEqual(removable, [])
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("KEEP unknown "), lines)
        self.assertTrue((self.docs / "yeu-cau.md").is_file())

    def test_a_parent_project_folder_keeps_an_untracked_mcp_json_and_env(self):
        write(self.root / ".agent-hub/project.json", "{}")
        write(self.root / ".mcp.json", "{}")
        write(self.root / ".env", "S=1")
        write(self.root / LEFTOVER, "x")
        removable, _ = self.run_clean(apply=True)
        self.assertEqual(removable, [LEFTOVER])
        self.assertTrue((self.root / ".mcp.json").is_file() and (self.root / ".env").is_file())

    def test_a_symlinked_repo_is_not_followed(self):
        other = Path(tempfile.mkdtemp(prefix="docs-check-repo-")).resolve()
        self.addCleanup(lambda: __import__("shutil").rmtree(other, ignore_errors=True))
        write(other / "stray.txt", "x")
        os.symlink(other, self.root / "repo-link")
        removable, _ = self.run_clean(apply=True)
        self.assertNotIn("repo-link/stray.txt", removable)
        self.assertTrue((other / "stray.txt").is_file())

    def test_a_real_repo_folder_and_worktrees_are_not_entered(self):
        (self.root / "repo").mkdir()
        git(self.root / "repo", "init", "-q")
        write(self.root / "repo/stray.txt", "x")
        write(self.root / ".worktrees/repo--a/stray.txt", "x")
        _, lines = self.run_clean(whole=True)
        self.assertEqual(lines, ["KEEP unknown qa/shot.png"])

    def test_an_old_dated_docs_ba_folder_with_no_manifest_is_kept_unmanaged(self):
        write(self.root / "docs/ba/2026-10-01-old/yeu-cau.md", "x")
        write(self.root / "docs/ba/2026-10-01-old/ban-giao.md", "x")
        removable, lines = self.run_clean(apply=True)
        self.assertEqual(lines.count("KEEP unmanaged docs/ba/2026-10-01-old"), 1)
        self.assertTrue((self.root / "docs/ba/2026-10-01-old/yeu-cau.md").is_file())
        self.assertNotIn("docs/ba/2026-10-01-old/yeu-cau.md", removable)

    def test_a_managed_docs_folder_lists_a_markdown_copy_and_keeps_it(self):
        write(self.docs / "yeu-cau.md", "x")
        removable, lines = self.run_clean()
        self.assertEqual(removable, [])
        self.assertEqual(lines, ["KEEP unknown docs/ba/demo/yeu-cau.md"])

    def test_a_build_temp_leftover_is_listed(self):
        write(self.root / ".cm-tmp/docs-build-demo-yeu-cau/yeu-cau.html", "x")
        removable, _ = self.run_clean()
        self.assertIn(".cm-tmp/docs-build-demo-yeu-cau/yeu-cau.html", removable)

    def test_the_cli_lists_first_and_removes_only_with_apply(self):
        cli = [sys.executable, "-I", str(ROOT / "scripts" / "docs.py"), "clean", "--root", str(self.root)]
        listed = subprocess.run(cli, capture_output=True, text=True)
        self.assertEqual((listed.returncode, listed.stdout.strip()), (0, ""))
        listed = subprocess.run(cli + ["--whole-workspace"], capture_output=True, text=True)
        self.assertEqual((listed.returncode, listed.stdout.strip()), (0, "KEEP unknown qa/shot.png"))
        write(self.root / LEFTOVER, "x")
        applied = subprocess.run(cli + ["--apply"], capture_output=True, text=True)
        self.assertEqual((applied.returncode, applied.stdout.strip()), (0, f"REMOVED {LEFTOVER}"))
        self.assertTrue((self.root / "qa/shot.png").is_file())

    def test_the_allowlist_is_read_from_both_tables(self):
        paths = C.table_paths(C.REFS.read_text(encoding="utf-8"), "Where writing is allowed") + \
            C.table_paths(C.REFS.read_text(encoding="utf-8"), "Parent project and worktrees")
        self.assertIn("docs/ba/{slug}/", paths)
        self.assertIn(".agent-hub/project.json", paths)

    def test_no_force_flag_in_the_code(self):
        self.assertNotIn("--force", (ROOT / "scripts" / "docs_check.py").read_text(encoding="utf-8"))
        self.assertNotIn("--force", (ROOT / "scripts" / "docs.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
