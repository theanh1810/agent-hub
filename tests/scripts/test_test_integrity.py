"""Tests for scripts/test-integrity.py and scripts/freeze.py: the test-integrity gate and the frozen-test list."""
import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "scripts"
PY_OK = "def test_a():\n    assert 1 == 1\n\n\ndef test_b():\n    assert 2 == 2\n    assert 3 == 3\n"
JS_OK = "describe('x', () => {\n  it('a', () => { expect(1).toBe(1); });\n  test('b', () => { expect(2).toBe(2); });\n});\n"


def run(script, *args, cwd=None):
    p = subprocess.run([sys.executable, str(SCRIPTS / script), *args], capture_output=True, text=True, cwd=cwd)
    return p.returncode, p.stdout + p.stderr


class Base(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.tmp = Path(self._d.name)
        self.base, self.root = self.tmp / "base", self.tmp / "root"
        self.base.mkdir()
        self.root.mkdir()

    def tearDown(self):
        self._d.cleanup()

    def put(self, rel, text, both=True, base_only=False):
        for d in ((self.base,) if base_only else (self.base, self.root) if both else (self.root,)):
            p = d / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)

    def check(self, *extra):
        return run("test-integrity.py", "--base-dir", str(self.base), "--root", str(self.root), *extra)


class TestIntegrity(Base):
    def test_clean_run_exits_zero(self):
        self.put("tests/test_a.py", PY_OK)
        self.assertEqual(self.check()[0], 0)

    def test_deleted_test_file_flagged(self):
        self.put("tests/test_a.py", PY_OK, base_only=True)
        rc, out = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("deleted: tests/test_a.py", out)

    def test_test_count_drop_flagged(self):
        self.put("tests/test_a.py", PY_OK, base_only=True)
        self.put("tests/test_a.py", "def test_a():\n    assert 1 == 1\n    assert 2 == 2\n    assert 3 == 3\n", both=False)
        rc, out = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("fewer tests: tests/test_a.py", out)

    def test_assertion_count_drop_flagged(self):
        self.put("tests/test_a.py", PY_OK, base_only=True)
        self.put("tests/test_a.py", "def test_a():\n    assert 1 == 1\n\n\ndef test_b():\n    pass\n", both=False)
        rc, out = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("fewer assertions: tests/test_a.py", out)

    def test_skip_marker_added_flagged(self):
        self.put("tests/test_a.py", PY_OK, base_only=True)
        self.put("tests/test_a.py", "import pytest\n\n@pytest.mark.skip\n" + PY_OK, both=False)
        rc, out = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("new skip marker: tests/test_a.py", out)

    def test_only_marker_flagged(self):
        self.put("web/a.test.js", JS_OK, base_only=True)
        self.put("web/a.test.js", JS_OK.replace("it('a'", "it.only('a'"), both=False)
        rc, out = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("new skip marker: web/a.test.js", out)

    def test_js_counts_compare_it_and_expect(self):
        self.put("web/a.test.js", JS_OK, base_only=True)
        self.put("web/a.test.js", "it('a', () => { expect(1).toBe(1); });\n", both=False)
        rc, out = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("fewer tests: web/a.test.js", out)

    def test_snapshot_change_flagged(self):
        self.put("web/__snapshots__/a.snap", "exports[`a`] = 1;\n", base_only=True)
        self.put("web/__snapshots__/a.snap", "exports[`a`] = 2;\n", both=False)
        rc, out = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("snapshot changed: web/__snapshots__/a.snap", out)

    def test_unknown_language_reported(self):
        self.put("t/a_test.rb", "x\n", base_only=True)
        self.put("t/a_test.rb", "y\n", both=False)
        rc, out = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("unsupported: t/a_test.rb", out)

    def test_new_tests_alone_pass(self):
        self.put("tests/test_a.py", PY_OK)
        self.put("tests/test_new.py", PY_OK, both=False)
        self.assertEqual(self.check()[0], 0)

    def test_frozen_hash_mismatch_flagged(self):
        self.put("tests/test_a.py", PY_OK)
        frozen = self.tmp / "frozen.txt"
        frozen.write_text("%s  tests/test_a.py\n" % hashlib.sha256(b"other").hexdigest())
        rc, out = self.check("--frozen", str(frozen))
        self.assertEqual(rc, 1)
        self.assertIn("frozen changed: tests/test_a.py", out)

    def test_never_prints_file_content(self):
        self.put("tests/test_a.py", "def test_secret_zzz():\n    assert 'hunter2zzz'\n", base_only=True)
        self.assertNotIn("zzz", self.check()[1])

    def test_git_head_baseline(self):
        self.put("tests/test_a.py", PY_OK, both=False)
        g = ["git", "-c", "user.email=a@b", "-c", "user.name=n"]
        for cmd in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
            subprocess.run(g + cmd, cwd=self.root, check=True, capture_output=True)
        (self.root / "tests" / "test_a.py").unlink()
        rc, out = run("test-integrity.py", "--base", "HEAD", "--root", str(self.root))
        self.assertEqual(rc, 1)
        self.assertIn("deleted: tests/test_a.py", out)

    def repo(self, files):
        for rel, text in files.items():
            self.put(rel, text, both=False)
        g = ["git", "-c", "user.email=a@b", "-c", "user.name=n"]
        for cmd in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
            subprocess.run(g + cmd, cwd=self.root, check=True, capture_output=True)

    def against_head(self, *extra):
        return run("test-integrity.py", "--base", "HEAD", "--root", str(self.root), *extra)

    def mv(self, old, new):
        (self.root / new).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "mv", old, new], cwd=self.root, check=True, capture_output=True)

    def test_moved_file_without_test_names_is_not_a_delete(self):
        each = "test.each([1])('v %s', (v) => { expect(v).toBeTruthy() })\n"
        self.repo({"tests/helpers.py": "x = 1\n", "tests/util.py": "y = 2\n", "src/t.test.js": each})
        self.mv("tests/helpers.py", "tests/test_utils.py")
        self.mv("tests/util.py", "tests/sub/util.py")
        (self.root / "tests" / "sub" / "util.py").write_text("y = 3\n")
        self.mv("src/t.test.js", "src/u.test.js")
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True, capture_output=True)
        for extra in ((), ("--index",)):
            with self.subTest(extra=extra):
                rc, out = self.against_head(*extra)
                self.assertEqual(rc, 0, out)
        (self.root / "tests" / "sub" / "util.py").rename(self.root / "tests" / "sub" / "other.py")
        (self.root / "tests" / "sub" / "other.py").write_text("y = 4\n")
        self.assertIn("deleted: tests/util.py", self.against_head()[1])

    def test_unchanged_non_ascii_test_file_is_clean(self):
        self.repo({"tests/test_\u00e9t\u00e9.py": PY_OK})
        for extra in ((), ("--index",)):
            with self.subTest(extra=extra):
                rc, out = self.against_head(*extra)
                self.assertEqual(rc, 0, out)

    def test_index_flag_judges_what_is_staged(self):
        self.repo({"tests/test_a.py": PY_OK})
        (self.root / "tests" / "test_a.py").write_text("def test_a():\n    assert 1\n")
        self.assertEqual(self.against_head("--index")[0], 0)
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True, capture_output=True)
        (self.root / "tests" / "test_a.py").write_text(PY_OK)
        self.assertEqual(self.against_head()[0], 0)
        rc, out = self.against_head("--index")
        self.assertEqual(rc, 1, out)
        self.assertIn("fewer tests: tests/test_a.py", out)

    def test_missing_baseline_exits_two(self):
        self.assertEqual(run("test-integrity.py", "--base", "no-such-ref-zz", "--root", str(self.root))[0], 2)
        self.assertEqual(run("test-integrity.py", "--base-dir", str(self.tmp / "nope"), "--root", str(self.root))[0], 2)

    def test_moved_test_file_accounted_when_names_reappear(self):
        self.put("tests/test_a.py", PY_OK, base_only=True)
        self.put("tests/sub/test_moved.py", PY_OK, both=False)
        rc, out = self.check()
        self.assertEqual((rc, "deleted" in out), (0, False), out)
        self.put("tests/test_b.py", PY_OK.replace("test_b", "test_c"), base_only=True)
        self.assertEqual(self.check()[0], 1)

    def test_emptied_replacement_is_deleted_not_moved(self):
        self.put("tests/test_old.py", "def test_alpha():\n    assert 1\n\n\ndef test_beta():\n    assert 2\n    assert 3\n", base_only=True)
        self.put("tests/test_x.py", "def test_alpha():\n    pass\n\n\ndef test_beta():\n    pass\n", both=False)
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn("deleted: tests/test_old.py", out)

    def test_names_elsewhere_unchanged_do_not_count_as_moved(self):
        self.put("tests/test_old.py", PY_OK, base_only=True)
        self.put("tests/test_same.py", PY_OK)
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn("deleted: tests/test_old.py", out)

    def test_names_a_file_already_had_do_not_make_a_delete_a_move(self):
        self.put("web/Foo.test.js", JS_OK, base_only=True)
        self.put("web/Bar.test.js", JS_OK, base_only=True)
        self.put("web/Bar.test.js", "// touched\n" + JS_OK, both=False)
        rc, out = self.check()
        self.assertEqual(rc, 1, out)
        self.assertIn("deleted: web/Foo.test.js", out)

    def test_tests_merged_into_a_file_with_one_same_title_are_moved(self):
        self.put("web/Foo.test.js", JS_OK, base_only=True)
        own = "it('a', () => { expect(9).toBe(9); });\n"
        self.put("web/Bar.test.js", own, base_only=True)
        self.put("web/Bar.test.js", own + JS_OK, both=False)
        rc, out = self.check()
        self.assertEqual(rc, 0, out)
        self.assertIn("moved: web/Foo.test.js", out)

    def test_deleting_a_blank_file_is_not_a_problem(self):
        self.put("tests/unit/__init__.py", "", base_only=True)
        rc, out = self.check()
        self.assertEqual(rc, 0, out)

    def test_freeze_release_must_be_first_argument(self):
        words = self.tmp / "w.txt"
        words.write_text("the user said yes\n")
        self.put("tests/test_a.py", PY_OK, both=False)
        self.assertEqual(run("freeze.py", "add", "p1", "tests/test_a.py", "--root", str(self.root))[0], 0)
        rc, out = run("freeze.py", "--root", str(self.root), "release", "p1", "--words", str(words), "x")
        self.assertEqual(rc, 2, out)
        self.assertIn("first argument", out)
        rc, out = run("freeze.py", "release", "p1", "--root", str(self.root), "--words", str(words), "x")
        self.assertEqual(rc, 1, out)
        self.assertIn("not frozen: x", out)

    def test_helper_files_under_test_dirs_are_test_files(self):
        for rel in ("tests/helpers.py", "web/__tests__/util.ts", "spec/support.rb.js"):
            with self.subTest(rel=rel):
                self.put(rel, "x = 1\n", base_only=True)
                rc, out = self.check()
                self.assertEqual(rc, 1)
                self.assertIn("deleted: %s" % rel, out)
                (self.base / rel).unlink()

    def test_usage_error_exits_two(self):
        self.assertEqual(run("test-integrity.py")[0], 2)

    def test_dart_widget_bloc_and_golden_tests_are_counted(self):
        for n, opening in enumerate(("testWidgets(", "blocTest(", "blocTest<CounterBloc, List<int>>(", "testGoldens(")):
            with self.subTest(opening=opening):
                rel = "test/w%d_test.dart" % n
                self.put(rel, "%s'a', f);\n%s'b', f);\n" % (opening, opening), base_only=True)
                self.put(rel, "%s'a', f);\n" % opening, both=False)
                rc, out = self.check()
                self.assertEqual(rc, 1, out)
                self.assertIn("fewer tests: %s (2 -> 1)" % rel, out)
                (self.base / rel).unlink()
                (self.root / rel).unlink()

    def test_dart_expect_later_and_verify_are_assertions(self):
        rel = "test/a_test.dart"
        self.put(rel, "test('a', () { expectLater(s, emits(1)); verify(() => m.f()); });\n", base_only=True)
        self.put(rel, "test('a', () {});\n", both=False)
        rc, out = self.check()
        self.assertEqual(rc, 1)
        self.assertIn("fewer assertions: %s (2 -> 0)" % rel, out)

    def test_moved_dart_widget_tests_are_recognised_by_name(self):
        body = "testWidgets('shows the list', (t) async { expect(1, 1); });\nblocTest<B, int>('emits one', verify: (b) {});\n"
        self.put("test/old_test.dart", body, base_only=True)
        self.put("test/sub/new_test.dart", body, both=False)
        rc, out = self.check()
        self.assertEqual(rc, 0, out)
        self.assertIn("moved: test/old_test.dart", out)

    def test_agent_hub_subcommand_runs_the_script(self):
        self.put("tests/test_a.py", PY_OK, base_only=True)
        rc, out = run("../bin/agent-hub", "test-integrity", "--base-dir", str(self.base), "--root", str(self.root))
        self.assertEqual(rc, 1, out)
        self.assertIn("deleted: tests/test_a.py", out)


class Freeze(Base):
    def fz(self, *args):
        return run("freeze.py", *args, "--root", str(self.root))

    def test_add_list_check_release(self):
        self.put("tests/test_a.py", PY_OK, both=False)
        self.assertEqual(self.fz("add", "r1", "tests/test_a.py")[0], 0)
        folder = self.root / ".cm-tmp" / "r1"
        self.assertIn("tests/test_a.py", (folder / "frozen-tests.txt").read_text())
        self.assertTrue((folder / "frozen" / "tests" / "test_a.py").is_file())
        self.assertIn("tests/test_a.py", self.fz("list", "r1")[1])
        self.assertEqual(self.fz("check", "r1")[0], 0)
        (self.root / "tests" / "test_a.py").write_text("def test_a():\n    pass\n")
        rc, out = self.fz("check", "r1")
        self.assertEqual(rc, 1)
        self.assertIn("differs: tests/test_a.py", out)
        self.assertEqual(self.fz("check", "r1", "--restore")[0], 1)
        self.assertEqual((self.root / "tests" / "test_a.py").read_text(), PY_OK)
        self.assertEqual(self.fz("check", "r1")[0], 0)

    def test_release_needs_words(self):
        self.put("tests/test_a.py", PY_OK, both=False)
        self.fz("add", "r1", "tests/test_a.py")
        self.assertEqual(self.fz("release", "r1", "tests/test_a.py")[0], 2)
        empty = self.tmp / "w.txt"
        empty.write_text("  \n")
        self.assertEqual(self.fz("release", "r1", "--words", str(empty), "tests/test_a.py")[0], 2)
        words = self.tmp / "words.txt"
        words.write_text("yes, change that test\n")
        self.assertEqual(self.fz("release", "r1", "--words", str(words), "tests/test_a.py")[0], 0)
        self.assertNotIn("tests/test_a.py", (self.root / ".cm-tmp" / "r1" / "frozen-tests.txt").read_text())
        self.assertIn("yes, change that test", (self.root / ".cm-tmp" / "r1" / "released-words.txt").read_text())

    def test_restore_refuses_tampered_copy_and_dotdot_paths(self):
        self.put("tests/test_a.py", PY_OK, both=False)
        self.fz("add", "r1", "tests/test_a.py")
        folder = self.root / ".cm-tmp" / "r1"
        (folder / "frozen" / "tests" / "test_a.py").write_text("tampered\n")
        (self.root / "tests" / "test_a.py").write_text("changed\n")
        rc, out = self.fz("check", "r1", "--restore")
        self.assertEqual(rc, 1)
        self.assertIn("copy differs", out)
        self.assertEqual((self.root / "tests" / "test_a.py").read_text(), "changed\n")
        (folder / "frozen-tests.txt").write_text("%s  ../outside.py\n" % ("0" * 64))
        rc, out = self.fz("check", "r1", "--restore")
        self.assertEqual(rc, 1)
        self.assertIn("refused", out)
        self.assertFalse((self.root.parent / "outside.py").exists())

    def test_add_outside_root_refused(self):
        self.assertEqual(self.fz("add", "r1", "../x.py")[0], 2)

    def test_check_after_release_passes(self):
        self.put("tests/test_a.py", PY_OK, both=False)
        self.fz("add", "r1", "tests/test_a.py")
        (self.root / "tests" / "test_a.py").write_text("changed\n")
        words = self.tmp / "words.txt"
        words.write_text("ok\n")
        self.fz("release", "r1", "--words", str(words), "tests/test_a.py")
        self.assertEqual(self.fz("check", "r1")[0], 0)

    def test_check_require_fails_closed_on_missing_or_empty_list(self):
        self.assertEqual(self.fz("check", "r1")[0], 0)
        rc, out = self.fz("check", "r1", "--require")
        self.assertEqual(rc, 1)
        self.assertIn("no frozen list: r1", out)
        folder = self.root / ".cm-tmp" / "r1"
        folder.mkdir(parents=True)
        (folder / "frozen-tests.txt").write_text("")
        self.assertEqual(self.fz("check", "r1")[0], 0)
        self.assertEqual(self.fz("check", "r1", "--require")[0], 1)

    def test_check_require_passes_on_clean_list(self):
        self.put("tests/test_a.py", PY_OK, both=False)
        self.fz("add", "r1", "tests/test_a.py")
        self.assertEqual(self.fz("check", "r1", "--require")[0], 0)
        (self.root / "tests" / "test_a.py").write_text("changed\n")
        self.assertEqual(self.fz("check", "r1", "--require")[0], 1)


if __name__ == "__main__":
    unittest.main()
