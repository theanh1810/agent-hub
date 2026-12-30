"""scripts/feature.py: `agent-hub feature` confirm, check, link, status, close and the clarity check of the done items."""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub"
sys.path.insert(0, str(ROOT / "scripts"))
import docs_manifest as M  # noqa: E402
import feature as F  # noqa: E402
import yaml  # noqa: E402

PDF = b"%PDF-1.4\nfixture\n"
ITEM = "  - {id: A1, text: 'Khi mở bản đồ thì thấy ghim', covers: [R1], how: 'mở màn hình bản đồ'}\n"
YEU_CAU = "title: T\nrequirements:\n  - {id: R1, text: a}\nacceptance:\n" + ITEM
BAN_GIAO = "answers_version: 1\nitems:\n  - {id: R1, status: done, note: x}\n  - {id: A1, status: done, note: y}\n"


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


class Fixture(unittest.TestCase):
    slug = "demo"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="feature-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root, self.repo = base / "hub", base / "app"
        patch = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(base / "cfg")})
        patch.start()
        self.addCleanup(patch.stop)
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit = self.make_commit("feat\n\nRefs: demo")
        self.git("update-ref", "refs/remotes/origin/main", self.commit)
        self.project()
        self.ai = self.root / ".agent-hub" / "docs" / self.slug
        self.docs = self.root / "docs" / "ba" / self.slug
        write(self.ai / "yeu-cau.yaml", YEU_CAU)
        write(self.ai / "ban-giao.yaml", BAN_GIAO)
        self.manifest = {"slug": self.slug, "docs": {}}
        self.add("yeu-cau")
        self.add("ban-giao", answers={"yeu-cau": 1})
        for name in ("cases", "tests", "review"):
            write(self.root / f"docs/reviews/{name}.md", name)
        write(self.root / "docs/reviews/dev.md", f"2026-12-20 tried on dev at {self.commit}\n")
        self.record = {
            "lane": "L2",
            "code": [{"repo": "app", "branch": "feat/x", "merge_commit": self.commit}],
            "evidence": {n: f"docs/reviews/{n}.md" for n in ("cases", "tests", "review")},
            "milestones": [{"id": "tried-on-dev", "evidence": "docs/reviews/dev.md"}],
            "handover_covers": {"app": self.commit},
        }
        self.save_record()

    def git(self, *args):
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t",
                   GIT_COMMITTER_EMAIL="t@example.com", GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()

    def make_commit(self, message):
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.git("rev-parse", "HEAD")

    def project(self, **more):
        data = {"name": "hub", "repos": {"app": {"path": str(self.repo), "base_branch": "main"}}, **more}
        write(self.root / ".agent-hub" / "project.json", json.dumps(data))

    def add(self, doc, answers=None):
        rel = f"docs/ba/{self.slug}/{doc}.pdf"
        source = f".agent-hub/docs/{self.slug}/{doc}.yaml"
        write(self.root / rel, PDF)
        template = ROOT / "templates" / "docs" / f"{doc}.html"
        sha = hashlib.sha256((self.root / source).read_bytes() + template.read_bytes()
                             + json.dumps(answers or {}, sort_keys=True).encode()).hexdigest()
        M.bump(self.manifest, doc, file=rel, source=source, pdf_sha=hashlib.sha256(PDF).hexdigest(), source_sha=sha,
               note="first", date="2026-12-01", answers=answers)
        M.save(self.root, self.slug, self.manifest)

    def save_record(self):
        write(self.ai / "feature.yaml", yaml.safe_dump(self.record, sort_keys=False, allow_unicode=True))

    def saved(self):
        return yaml.safe_load((self.ai / "feature.yaml").read_text(encoding="utf-8"))

    def run_cmd(self, *args):
        out = []
        code = F.main([args[0], str(self.docs), *args[1:]], out=out.append)
        return code, "\n".join(out)

    def code_of(self, text, phrase):
        found = re.search(phrase + r" ([0-9a-f]{8})", text)
        self.assertIsNotNone(found, text)
        return found.group(1)

    def confirm_done(self):
        rc, text = self.run_cmd("confirm")
        self.assertEqual(rc, 0, text)
        return F.confirmed_by_user("done", self.code_of(text, "chốt done"))


class ConfirmTests(Fixture):
    def test_an_item_without_how_gets_no_code(self):   # AC-2.1-1
        write(self.ai / "yeu-cau.yaml", YEU_CAU.replace(", how: 'mở màn hình bản đồ'", ""))
        rc, text = self.run_cmd("confirm")
        self.assertEqual(rc, 1)
        self.assertIn("A1", text)
        self.assertIn("how", text)
        self.assertNotRegex(text, r"chốt done [0-9a-f]{8}")

    def test_clarity_needs_covers_the_khi_thi_form_and_an_item_per_requirement(self):
        bad = ("title: T\nrequirements:\n  - {id: R1, text: a}\n  - {id: R2, text: b}\n  - {id: R3, text: '(bỏ) c'}\nacceptance:\n"
               "  - {id: A1, text: 'thấy ghim', how: h}\n")
        write(self.ai / "yeu-cau.yaml", bad)
        rc, text = self.run_cmd("confirm")
        self.assertEqual(rc, 1)
        for needle in ("A1 has no covers", "Khi", "R1", "R2"):
            self.assertIn(needle, text)
        self.assertNotIn("R3", text)

    def test_a_vague_word_with_no_number_warns_and_still_gives_a_code(self):
        write(self.ai / "yeu-cau.yaml", YEU_CAU.replace("thấy ghim", "bản đồ tải nhanh"))
        rc, text = self.run_cmd("confirm")
        self.assertEqual(rc, 0, text)
        self.assertIn("WARN A1", text)
        write(self.ai / "yeu-cau.yaml", YEU_CAU.replace("thấy ghim", "bản đồ tải nhanh dưới 2 giây"))
        self.assertNotIn("WARN", self.run_cmd("confirm")[1])

    def test_the_text_shows_items_milestones_and_waivers(self):
        self.record["waivers"] = [{"what": "tried-on-dev", "reason": "không có môi trường dev"}]
        self.save_record()
        rc, text = self.run_cmd("confirm")
        self.assertEqual(rc, 0, text)
        for needle in ("A1", "mở màn hình bản đồ", "merged", "tried-on-dev", "không có môi trường dev"):
            self.assertIn(needle, text)

    def test_a_changed_item_is_no_longer_confirmed(self):
        self.assertIsNotNone(F.done_problem(self.root, self.slug))
        self.confirm_done()
        self.assertIsNone(F.done_problem(self.root, self.slug))
        write(self.ai / "yeu-cau.yaml", YEU_CAU.replace("thấy ghim", "thấy 3 ghim"))
        self.assertIn("feature confirm", F.done_problem(self.root, self.slug))

    def test_a_code_printed_before_a_change_confirms_nothing(self):
        code = self.code_of(self.run_cmd("confirm")[1], "chốt done")
        write(self.ai / "yeu-cau.yaml", YEU_CAU.replace("thấy ghim", "thấy 3 ghim"))
        self.assertIn("Nothing was confirmed", F.confirmed_by_user("done", code))
        self.assertIsNotNone(F.done_problem(self.root, self.slug))


class CheckTests(Fixture):
    def test_a_complete_record_passes(self):
        rc, text = self.run_cmd("check")
        self.assertEqual((rc, text), (0, "PASS feature demo stage ready"))

    def test_each_missing_part_of_the_mandatory_set_is_named(self):   # AC-2.1-4
        for doc in ("yeu-cau", "ban-giao"):
            with self.subTest(doc):
                pdf = self.docs / f"{doc}.pdf"
                pdf.unlink()
                rc, text = self.run_cmd("check")
                self.assertEqual(rc, 1)
                self.assertRegex(text, rf"FAIL D1 {doc}")
                pdf.write_bytes(PDF)
        for name in ("cases", "tests", "review"):
            with self.subTest(name):
                path = self.root / f"docs/reviews/{name}.md"
                path.write_text("")
                rc, text = self.run_cmd("check")
                self.assertEqual(rc, 1)
                self.assertIn(f"FAIL {name}", text)
                path.write_text(name)

    def test_l3_needs_ke_hoach_stamp_cases_and_ticked_boxes(self):
        self.record["lane"] = "L3"
        self.save_record()
        self.assertIn("FAIL change", self.run_cmd("check")[1])
        write(self.root / "openspec/changes/demo/tasks.md", "## Wave 1\n\n- [ ] 1.1 open\n")
        rc, text = self.run_cmd("check")
        self.assertEqual(rc, 1)
        for needle in ("FAIL D1 ke-hoach", "FAIL tasks", "FAIL stamp", "FAIL cases"):
            self.assertIn(needle, text)

    def test_an_unconfirmed_waiver_does_not_count(self):
        self.record["waivers"] = [{"what": "review", "reason": "no reviewer"}]
        del self.record["evidence"]["review"]
        self.save_record()
        rc, text = self.run_cmd("check")
        self.assertEqual(rc, 1)
        self.assertIn("FAIL waivers", text)
        self.confirm_done()
        self.assertEqual(self.run_cmd("check")[0], 0)

    def test_docs_off_skips_the_document_checks(self):
        self.project(docs="off")
        (self.docs / "ban-giao.pdf").unlink()
        (self.root / "docs/reviews/tests.md").unlink()
        self.assertEqual(self.run_cmd("check")[0], 0)


class LinkTests(Fixture):
    def test_link_writes_the_record_and_waivers_as_what_and_reason(self):
        (self.ai / "feature.yaml").unlink()
        rc, text = self.run_cmd("link", "--lane", "L2", "--repo", "app", "--branch", "feat/x", "--pr", "7", "--commit", self.commit,
                                "--tests", "docs/reviews/tests.md", "--dev", "docs/reviews/dev.md", "--handover", f"app={self.commit}",
                                "--asked", "A1=giữ", "--waive", "review=no reviewer", "--absorbed-by", "other")
        self.assertEqual(rc, 0, text)
        record = self.saved()
        self.assertEqual(record["code"], [{"repo": "app", "branch": "feat/x", "pr": "7", "merge_commit": self.commit}])
        self.assertEqual(record["waivers"], [{"what": "review", "reason": "no reviewer"}])
        self.assertEqual(record["milestones"], [{"id": "tried-on-dev", "evidence": "docs/reviews/dev.md"}])
        self.assertEqual(record["asked"], [{"id": "A1", "words": "giữ"}])
        self.assertEqual((record["lane"], record["absorbed_by"], record["evidence"]), ("L2", "other", {"tests": "docs/reviews/tests.md"}))

    def test_an_unreadable_record_is_not_replaced(self):
        write(self.ai / "feature.yaml", "a: [")
        rc, text = self.run_cmd("link", "--lane", "L2")
        self.assertEqual(rc, 1)
        self.assertEqual((self.ai / "feature.yaml").read_text(), "a: [")


class LaneAndGateDateTests(Fixture):
    def test_link_takes_only_a_known_lane(self):
        with self.assertRaises(SystemExit), mock.patch("sys.stderr"):
            self.run_cmd("link", "--lane", "hot-fix")
        self.record["lane"] = "quick"
        self.save_record()
        self.assertIn("FAIL lane", self.run_cmd("check")[1])

    def test_the_lane_is_part_of_what_the_user_confirms(self):
        self.assertIn("Lane: L2", self.run_cmd("confirm")[1])
        self.confirm_done()
        self.record["lane"] = "hotfix"
        self.save_record()
        self.assertIn("changed since", F.done_problem(self.root, self.slug))
        self.assertFalse(F.exempt_lane(self.root, self.slug))

    def test_a_lane_changed_after_the_user_confirmed_fails_ready(self):
        self.confirm_done()
        self.assertEqual(self.run_cmd("check")[0], 0)
        self.record["lane"] = "L-cfg"
        self.save_record()
        rc, text = self.run_cmd("check")
        self.assertEqual(rc, 1)
        self.assertIn("FAIL lane", text)

    def test_a_gate_date_in_the_future_or_malformed_makes_nothing_legacy(self):
        for since in ("9999-01-01", "zzzz"):
            with self.subTest(since=since):
                self.project(feature_gate_from=since)
                self.assertFalse(F.legacy(self.root, self.slug))


class BatchRunTests(Fixture):
    """A run reviewed with its batch is judged ready before its change commit; leaving for the base branch needs the closed batch."""

    def pending(self, lane="L2"):
        self.record.update(lane=lane, code=[], evidence=dict.fromkeys(F.EVIDENCE, "batch"))
        self.save_record()

    def failed(self, **how):
        return [line.split()[1] for line in F.problems(self.root, self.slug, **how)]

    def test_batch_evidence_passes_before_the_commit_of_an_l2_run(self):
        self.pending()
        self.assertEqual(self.failed(), [])

    def test_leaving_needs_a_recorded_commit_under_a_closed_batch(self):
        self.pending()
        self.assertEqual(self.failed(leaving=True), list(F.EVIDENCE))
        self.record["code"] = [{"repo": "app", "merge_commit": self.commit}]
        self.save_record()
        self.assertEqual(self.failed(leaving=True), list(F.EVIDENCE))
        write(self.repo / ".git" / "agent-hub-batch" / f"closed-{self.commit}", json.dumps({"head": self.commit, "time": 0}))
        self.assertEqual(self.failed(leaving=True), [])

    def test_a_lane_reviewed_before_its_commit_gets_no_pending_evidence(self):
        self.pending("L-cfg")
        self.assertEqual(self.failed(), list(F.EVIDENCE))


class CloseTests(Fixture):
    def test_no_dev_result_names_the_milestone(self):   # AC-2.1-2
        del self.record["milestones"]
        self.save_record()
        self.confirm_done()
        rc, text = self.run_cmd("close")
        self.assertEqual(rc, 1)
        self.assertIn("tried-on-dev", text)
        self.assertNotIn("closed", self.saved())

    def test_the_closing_message_writes_closed(self):   # AC-2.1-3: no production release is asked for
        self.confirm_done()
        rc, text = self.run_cmd("close")
        self.assertEqual(rc, 0, text)
        self.assertNotIn("closed", self.saved())
        message = F.confirmed_by_user("close", self.code_of(text, "chốt đóng"))
        self.assertIn("demo", message)
        self.assertRegex(str(self.saved()["closed"]), r"^\d{4}-\d{2}-\d{2}$")
        self.assertNotIn("demo", "\n".join(F.status_lines(self.root)))

    def test_close_needs_the_start_confirmation_unless_the_set_is_legacy(self):
        rc, text = self.run_cmd("close")
        self.assertEqual(rc, 1)
        self.assertIn("FAIL confirm", text)
        self.project(feature_gate_from="2026-12-16")
        self.assertEqual(self.run_cmd("close")[0], 0)

    def test_close_needs_the_merge_and_a_handover_of_the_merged_commit(self):
        self.confirm_done()
        later = self.make_commit("not merged")
        self.record["code"][0]["merge_commit"] = later
        self.save_record()
        rc, text = self.run_cmd("close")
        self.assertEqual(rc, 1)
        for needle in ("FAIL merged", "FAIL handover", "FAIL tried-on-dev"):
            self.assertIn(needle, text)

    def test_a_closed_line_without_the_closing_message_is_still_open(self):
        self.record["closed"] = "2026-12-01"
        self.save_record()
        self.assertIn("demo", "\n".join(F.status_lines(self.root)))


class StatusTests(Fixture):
    def test_a_refs_commit_on_the_base_branch_means_merged(self):
        self.record["code"] = []
        self.save_record()
        self.assertIn("demo: merged", "\n".join(F.status_lines(self.root)))

    def test_no_recorded_commit_is_merge_unknown_never_not_merged(self):   # AC-3.3-2
        write(self.root / ".agent-hub/docs/other/yeu-cau.yaml", YEU_CAU)
        text = "\n".join(F.status_lines(self.root))
        self.assertIn("other: merge unknown", text)
        self.assertNotIn("not merged", text)


if __name__ == "__main__":
    unittest.main()
