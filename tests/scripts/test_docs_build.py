"""scripts/docs_build.py renders a human doc to a PDF through Chrome and versions it in docs.yaml; Chrome is a stub here."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub"
SCRIPT = ROOT / "scripts" / "docs_build.py"
CLI = ROOT / "scripts" / "docs.py"
sys.path.insert(0, str(ROOT / "scripts"))
import docs_check as D  # noqa: E402
import docs_manifest as M  # noqa: E402

YEU_CAU = """title: Báo cáo doanh thu
summary: Xuất báo cáo doanh thu theo tháng.
requirements:
  - {id: R1, text: Xuất file CSV}
acceptance:
  - {id: A1, text: File có đủ cột, covers: [R1]}
out_of_scope: [Biểu đồ]
open_questions: []
"""
BAN_GIAO = """answers_version: 1
items:
  - {id: R1, status: done, note: Đã xuất}
how_to_check: [Mở báo cáo tháng 10]
limits: []
"""
PLAN = """# Kế hoạch báo cáo

Đoạn mở đầu với `code` và **đậm**.

| Mã | Việc |
|----|------|
| T1 | Viết hàm |

```
python3 run.py
```
"""
STUB_OK = """#!/bin/sh
for a; do
  case "$a" in
    --print-to-pdf=*) out="${a#--print-to-pdf=}" ;;
    file://*) src="${a#file://}" ;;
  esac
done
cp "$src" "$STUB_COPY"
printf '%%PDF-1.4\\n' > "$out"
"""
STUB_FAIL = "#!/bin/sh\nexit 1\n"


class DocsBuild(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "ws"
        self.src = self.root / ".agent-hub" / "docs" / "demo"
        self.src.mkdir(parents=True)
        (self.src / "yeu-cau.yaml").write_text(YEU_CAU, encoding="utf-8")
        (self.src / "ban-giao.yaml").write_text(BAN_GIAO, encoding="utf-8")
        (self.root / "plan.vi.md").write_text(PLAN, encoding="utf-8")
        self.copy = Path(self.tmp.name) / "html-copy.html"
        self.chrome = self.stub("chrome-ok", STUB_OK)

    def stub(self, name, body):
        path = Path(self.tmp.name) / name
        path.write_text(body, encoding="utf-8")
        path.chmod(0o755)
        return path

    def run_build(self, doc, *extra, chrome=None):
        env = dict(os.environ, BA_CHROME=str(chrome or self.chrome), STUB_COPY=str(self.copy))
        return subprocess.run([sys.executable, "-I", str(SCRIPT), str(self.root), "demo", doc, *extra],
                              capture_output=True, text=True, env=env)

    def manifest(self):
        return M.load(self.root, "demo")

    def pdf(self, doc):
        return self.root / "docs" / "ba" / "demo" / f"{doc}.pdf"

    def temp_dirs(self):
        return list((self.root / ".cm-tmp").glob("docs-build-*")) if (self.root / ".cm-tmp").exists() else []

    def test_first_build_is_version_one(self):
        r = self.run_build("yeu-cau")
        self.assertEqual(r.returncode, 0, r.stderr)
        entry = self.manifest()["docs"]["yeu-cau"]
        self.assertEqual(entry["version"], 1)
        self.assertEqual(entry["file"], "docs/ba/demo/yeu-cau.pdf")
        self.assertEqual(entry["sha256"], M.sha256_file(self.pdf("yeu-cau")))
        self.assertEqual(len(entry["history"]), 1)
        self.assertEqual(self.pdf("yeu-cau").read_bytes()[:5], b"%PDF-")
        html = self.copy.read_text(encoding="utf-8")
        self.assertIn("Phiên bản 1 · ", html)
        self.assertIn("Lịch sử phiên bản", html)
        self.assertIn("Xuất file CSV", html)

    def test_a_hand_over_source_edited_after_its_build_fails_d8(self):
        self.run_build("yeu-cau")
        self.run_build("ban-giao")
        source = self.src / "ban-giao.yaml"
        self.assertEqual(self.manifest()["docs"]["ban-giao"]["history"][-1]["input_sha256"], M.sha256_file(source))
        self.assertEqual([line for line in D.check_docs(self.root, "demo", "end") if " D8 " in line], [])
        source.write_text(BAN_GIAO.replace("Đã xuất", "Đã sửa"), encoding="utf-8")
        got = [line for line in D.check_docs(self.root, "demo", "end") if line.startswith("FAIL D8 ")]
        self.assertEqual(len(got), 1, got)
        self.assertIn("ban-giao", got[0])

    def test_same_source_does_not_bump_or_touch_the_pdf(self):
        self.run_build("yeu-cau")
        before = self.manifest()
        stat = self.pdf("yeu-cau").stat().st_mtime_ns
        r = self.run_build("yeu-cau", "--note", "nothing changed")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("NOOP", r.stdout)
        self.assertEqual(self.manifest(), before)
        self.assertEqual(self.pdf("yeu-cau").stat().st_mtime_ns, stat)

    def test_changed_source_makes_version_two_with_the_note(self):
        self.run_build("yeu-cau")
        (self.src / "yeu-cau.yaml").write_text(YEU_CAU.replace("Biểu đồ", "Biểu đồ, Email"), encoding="utf-8")
        r = self.run_build("yeu-cau", "--note", "thêm email vào ngoài phạm vi")
        self.assertEqual(r.returncode, 0, r.stderr)
        entry = self.manifest()["docs"]["yeu-cau"]
        self.assertEqual(entry["version"], 2)
        self.assertEqual([h["version"] for h in entry["history"]], [1, 2])
        self.assertEqual(entry["history"][1]["note"], "thêm email vào ngoài phạm vi")
        html = self.copy.read_text(encoding="utf-8")
        self.assertIn("Phiên bản 2 · ", html)
        self.assertIn("thêm email vào ngoài phạm vi", html)

    def test_changed_source_without_note_exits_2_and_changes_nothing(self):
        self.run_build("yeu-cau")
        before = self.manifest()
        pdf_bytes = self.pdf("yeu-cau").read_bytes()
        (self.src / "yeu-cau.yaml").write_text(YEU_CAU + "# edit\nsummary: x\n", encoding="utf-8")
        r = self.run_build("yeu-cau")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.manifest(), before)
        self.assertEqual(self.pdf("yeu-cau").read_bytes(), pdf_bytes)

    def test_no_chrome_exits_1_and_writes_nothing(self):
        r = self.run_build("yeu-cau", chrome=Path(self.tmp.name) / "no-such-chrome")
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAIL no Chrome, PDF not built", r.stdout)
        self.assertFalse(self.pdf("yeu-cau").exists())
        self.assertFalse(M.manifest_path(self.root, "demo").exists())
        self.assertEqual(self.temp_dirs(), [])

    def test_no_chrome_on_a_second_version_leaves_the_manifest_alone(self):
        self.run_build("yeu-cau")
        before, pdf_bytes = self.manifest(), self.pdf("yeu-cau").read_bytes()
        (self.src / "yeu-cau.yaml").write_text(YEU_CAU.replace("CSV", "XLSX"), encoding="utf-8")
        r = self.run_build("yeu-cau", "--note", "đổi định dạng", chrome=Path(self.tmp.name) / "no-such-chrome")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.manifest(), before)
        self.assertEqual(self.pdf("yeu-cau").read_bytes(), pdf_bytes)

    def test_a_hand_made_file_in_the_temp_folder_survives_success_and_failure(self):
        mine = self.root / ".cm-tmp" / "docs-build-demo-yeu-cau" / "img" / "logo.png"
        mine.parent.mkdir(parents=True)
        mine.write_bytes(b"mine")
        for chrome, code in ((self.stub("chrome-fail", STUB_FAIL), 1), (self.chrome, 0)):
            r = self.run_build("yeu-cau", chrome=chrome)
            self.assertEqual(r.returncode, code, r.stderr)
            self.assertEqual(mine.read_bytes(), b"mine")
            self.assertEqual([p.name for p in mine.parents[1].iterdir()], ["img"])

    def test_a_symlink_in_the_temp_folder_is_not_written_through(self):
        mine = self.root / "mine.html"
        mine.write_text("mine", encoding="utf-8")
        work = self.root / ".cm-tmp" / "docs-build-demo-yeu-cau"
        work.mkdir(parents=True)
        (work / "yeu-cau.html").symlink_to(mine)
        r = self.run_build("yeu-cau")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(mine.read_text(encoding="utf-8"), "mine")

    def test_a_symlinked_temp_folder_exits_2_and_is_left_alone(self):
        other = self.root / "other"
        other.mkdir()
        (other / "yeu-cau.html").write_text("mine", encoding="utf-8")
        (self.root / ".cm-tmp").mkdir()
        (self.root / ".cm-tmp" / "docs-build-demo-yeu-cau").symlink_to(other)
        r = self.run_build("yeu-cau")
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn(".cm-tmp/docs-build-demo-yeu-cau", r.stderr)
        self.assertEqual((other / "yeu-cau.html").read_text(encoding="utf-8"), "mine")

    def test_first_build_does_not_overwrite_a_pdf_without_a_manifest_entry(self):
        self.pdf("yeu-cau").parent.mkdir(parents=True)
        self.pdf("yeu-cau").write_bytes(b"%PDF-mine")
        r = self.run_build("yeu-cau")
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("docs/ba/demo/yeu-cau.pdf", r.stderr)
        self.assertEqual(self.pdf("yeu-cau").read_bytes(), b"%PDF-mine")
        self.assertFalse(self.copy.exists())   # nothing was rendered
        self.assertEqual(self.manifest()["docs"], {})

    def test_temp_folder_is_gone_after_success_and_after_a_chrome_failure(self):
        self.assertEqual(self.run_build("yeu-cau").returncode, 0)
        self.assertEqual(self.temp_dirs(), [])
        failing = self.stub("chrome-fail", STUB_FAIL)
        (self.src / "yeu-cau.yaml").write_text(YEU_CAU.replace("CSV", "XLSX"), encoding="utf-8")
        r = self.run_build("yeu-cau", "--note", "đổi", chrome=failing)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(self.temp_dirs(), [])
        self.assertEqual(self.manifest()["docs"]["yeu-cau"]["version"], 1)

    def test_hand_over_records_the_requirements_version_it_answers(self):
        self.run_build("yeu-cau")
        r = self.run_build("ban-giao")
        self.assertEqual(r.returncode, 0, r.stderr)
        entry = self.manifest()["docs"]["ban-giao"]
        self.assertEqual(entry["answers"], {"yeu-cau": 1})
        html = self.copy.read_text(encoding="utf-8")
        self.assertIn("Theo yêu cầu phiên bản 1", html)
        self.assertIn("Xong", html)

    def test_plan_renders_a_table_and_a_fenced_block(self):
        self.run_build("yeu-cau")
        r = self.run_build("ke-hoach", "--source", "plan.vi.md")
        self.assertEqual(r.returncode, 0, r.stderr)
        html = self.copy.read_text(encoding="utf-8")
        self.assertIn("<table>", html)
        self.assertIn("<td>Viết hàm</td>", html)
        self.assertIn("<pre><code>python3 run.py</code></pre>", html)
        self.assertIn("<code>code</code>", html)
        self.assertIn("<strong>đậm</strong>", html)
        entry = self.manifest()["docs"]["ke-hoach"]
        self.assertEqual(entry["source"], "plan.vi.md")
        self.assertEqual(entry["answers"], {"yeu-cau": 1})

    def test_plan_rebuilds_after_yeu_cau_moves_on_though_its_own_source_is_unchanged(self):
        self.run_build("yeu-cau")
        self.run_build("ke-hoach", "--source", "plan.vi.md")
        (self.src / "yeu-cau.yaml").write_text(YEU_CAU.replace("Biểu đồ", "Biểu đồ, Email"), encoding="utf-8")
        self.assertEqual(self.run_build("yeu-cau", "--note", "thêm email").returncode, 0)
        r = self.run_build("ke-hoach", "--source", "plan.vi.md", "--note", "theo yêu cầu bản 2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("NOOP", r.stdout)
        entry = self.manifest()["docs"]["ke-hoach"]
        self.assertEqual((entry["version"], entry["answers"]), (2, {"yeu-cau": 2}))
        again = self.run_build("ke-hoach", "--source", "plan.vi.md", "--note", "x")
        self.assertIn("NOOP", again.stdout)

    def stale_lines(self):
        """the D4 and D5 failures of the plan and end stages, by id"""
        found = D.check_docs(self.root, "demo", "plan", "change") + D.check_docs(self.root, "demo", "end")
        return sorted({line.split()[1] for line in found} & {"D4", "D5"})

    def edit_yeu_cau(self, old, new, *extra):
        source = self.src / "yeu-cau.yaml"
        source.write_text(source.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
        env = dict(os.environ, BA_CHROME=str(self.chrome), STUB_COPY=str(self.copy))
        r = subprocess.run([sys.executable, "-I", str(CLI), "build", "--docs-dir", str(self.pdf("yeu-cau").parent),
                            "--doc", "yeu-cau", "--note", "sửa", *extra], capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_wording_only_names_the_answered_versions_it_exempts(self):
        self.assertEqual(self.run_build("yeu-cau").returncode, 0)
        one = self.edit_yeu_cau("theo tháng.", "theo từng tháng.", "--wording-only")
        self.assertIn("WORDING-ONLY yeu-cau version 2: D4 and D5 still accept an answer to version 1\n", one)
        self.assertNotIn("WORDING-ONLY", self.edit_yeu_cau("Xuất file CSV", "Xuất file Excel"))
        self.assertIn("accept an answer to version 3\n", self.edit_yeu_cau("từng tháng.", "mỗi tháng.", "--wording-only"))
        self.assertIn("accept an answer to version 3, 4\n", self.edit_yeu_cau("mỗi tháng.", "từng tháng.", "--wording-only"))

    def test_wording_only_that_exempts_nothing_says_so(self):
        first = self.run_build("yeu-cau", "--wording-only").stdout
        self.assertIn("WORDING-ONLY yeu-cau version 1: exempts no answered version from D4 and D5\n", first)
        self.assertEqual(self.run_build("ban-giao").returncode, 0)
        source = self.src / "ban-giao.yaml"
        source.write_text(source.read_text(encoding="utf-8") + "# x\n", encoding="utf-8")
        again = self.run_build("ban-giao", "--note", "x", "--wording-only").stdout
        self.assertIn("WORDING-ONLY ban-giao version 2: exempts no answered version from D4 and D5\n", again)

    def test_wording_only_version_keeps_answers_current_until_a_real_change(self):
        (self.root / "change").mkdir()
        (self.root / "change" / "design.yaml").write_text("requirements_doc_version: 1\n", encoding="utf-8")
        self.assertEqual(self.run_build("yeu-cau").returncode, 0)
        self.assertEqual(self.run_build("ban-giao").returncode, 0)
        self.edit_yeu_cau("theo tháng.", "theo từng tháng.", "--wording-only")
        entry = self.manifest()["docs"]["yeu-cau"]
        self.assertEqual(entry["version"], 2)
        self.assertEqual([h.get("wording_only", False) for h in entry["history"]], [False, True])
        self.assertEqual(self.stale_lines(), [])
        self.edit_yeu_cau("Xuất file CSV", "Xuất file Excel")
        self.assertEqual(self.stale_lines(), ["D4", "D5"])
        self.edit_yeu_cau("từng tháng.", "mỗi tháng.", "--wording-only")
        self.assertEqual(self.stale_lines(), ["D4", "D5"])

    def test_plan_without_source_exits_2(self):
        self.assertEqual(self.run_build("ke-hoach").returncode, 2)

    def test_unknown_markup_in_the_plan_is_escaped(self):
        (self.root / "plan.vi.md").write_text("# T\n\n<script>alert(1)</script>\n", encoding="utf-8")
        self.assertEqual(self.run_build("ke-hoach", "--source", "plan.vi.md").returncode, 0)
        html = self.copy.read_text(encoding="utf-8")
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;", html)

    def test_source_without_force_flag(self):
        for name in ("docs_build.py", "docs_manifest.py"):
            self.assertNotIn("--force", (ROOT / "scripts" / name).read_text(encoding="utf-8"))

    def run_cli_relative(self, repo):
        env = dict(os.environ, BA_CHROME=str(self.chrome), STUB_COPY=str(self.copy), CODE_ROOT=self.tmp.name,
                   CLAUDE_CONFIG_DIR=str(Path(self.tmp.name) / "config"))
        return subprocess.run([sys.executable, "-I", str(CLI), "build", "--docs-dir", "docs/ba/demo", "--doc", "yeu-cau"],
                              capture_output=True, text=True, env=env, cwd=repo)

    def test_relative_docs_dir_uses_project_root(self):
        repo = Path(self.tmp.name) / "api"
        repo.mkdir()
        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True, capture_output=True)
        (self.root / ".agent-hub" / "project.json").write_text(json.dumps({"repos": {"api": {"path": str(repo)}}}), encoding="utf-8")
        registry = Path(self.tmp.name) / "config" / "agent-hub" / "projects.json"
        registry.parent.mkdir(parents=True)
        registry.write_text(json.dumps({"parents": [str(self.root)]}), encoding="utf-8")
        r = self.run_cli_relative(repo)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.pdf("yeu-cau").is_file())
        self.assertEqual([p.name for p in repo.iterdir()], [".git"])

    def test_relative_docs_dir_in_an_undecided_repo_writes_nothing(self):
        repo = Path(self.tmp.name) / "api"
        repo.mkdir()
        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True, capture_output=True)
        r = self.run_cli_relative(repo)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("agent-hub project own", r.stderr)
        self.assertEqual([p.name for p in repo.iterdir()], [".git"])


if __name__ == "__main__":
    unittest.main()
