"""A completed test return with a gate carries by_kind: every kind of the enum, each run (pass+fail+skip) or waived (scripts/return-check.py)."""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "scripts" / "return-check.py"
spec = importlib.util.spec_from_file_location("return_check", SCRIPT)
RC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RC)

KINDS = "happy edge error fallback timeout retry security partial_failure concurrency migration".split()


def by_kind(**over):
    out = {k: {"pass": 1, "fail": 0, "skip": 0, "waived": 0} for k in KINDS}
    out.update(over)
    return out


def problems(**extra):
    obj = {"gate": "GREEN", "commands": [{"cmd": "x", "exit": 0, "evidence_path": "e.txt"}], "task_id": "1.1"}
    obj.update(extra)
    return [p for p in RC.role_problems("test", obj, "/nonexistent-cwd") if "by_kind" in p]


class ByKind(unittest.TestCase):
    def test_missing_by_kind_fails(self):
        self.assertTrue(problems())

    def test_complete_by_kind_passes(self):
        self.assertEqual(problems(by_kind=by_kind()), [])

    def test_kind_with_no_case_and_no_waiver_fails(self):
        out = problems(by_kind=by_kind(migration={"pass": 0, "fail": 0, "skip": 0, "waived": 0}))
        self.assertTrue(any("migration" in p for p in out))

    def test_waived_kind_passes(self):
        self.assertEqual(problems(by_kind=by_kind(migration={"pass": 0, "fail": 0, "skip": 0, "waived": 1})), [])

    def test_missing_key_fails(self):
        bk = by_kind()
        del bk["retry"]
        self.assertTrue(any("retry" in p for p in problems(by_kind=bk)))


class KindsNa(unittest.TestCase):
    def tasks_file(self, kinds_line):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "tasks.md"
        path.write_text("- [ ] 2.1 docs task\n  Files: a.md\n%s  Done when: x\n- [ ] 2.2 other\n  kinds: n/a happy — no\n" % kinds_line, encoding="utf-8")
        return str(path)

    def na_problems(self, na, **extra):
        obj = {"gate": "GREEN", "commands": [{"cmd": "x", "exit": 0, "evidence_path": "e.txt"}], "task_id": "2.1", **extra}
        return [p for p in RC.role_problems("test", obj, "/nonexistent-cwd", na) if "by_kind" in p]

    def test_na_for_ten_kinds_passes_and_is_recorded(self):
        na = RC.na_kinds(self.tasks_file("  kinds: n/a %s — docs only\n" % ", ".join(KINDS)), "2.1")
        self.assertEqual(len(na), 10)
        self.assertEqual(self.na_problems(na, by_kind={}), [])

    def test_same_return_without_flags_has_ten_problems(self):
        self.assertEqual(len(self.na_problems((), by_kind={})), 10)

    def test_kind_not_listed_and_no_waiver_still_fails(self):
        na = RC.na_kinds(self.tasks_file("  kinds: n/a %s — docs only\n" % ",".join(KINDS[:-1])), "2.1")
        out = self.na_problems(na, by_kind={})
        self.assertEqual(len(out), 1)
        self.assertIn("migration", out[0])

    def test_na_line_of_another_task_or_missing_task_is_ignored(self):
        path = self.tasks_file("")
        self.assertEqual(RC.na_kinds(path, "2.1"), [])
        self.assertEqual(RC.na_kinds(path, "9.9"), [])

    def test_hyphen_or_en_dash_separator_gives_no_na_kinds(self):
        for sep in ("-", "–"):
            na = RC.na_kinds(self.tasks_file("  kinds: n/a retry %s no timeout or security path\n" % sep), "2.1")
            self.assertEqual(na, [], sep)

    def test_task_id_matches_exact_token(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "tasks.md"
        path.write_text("- [ ] 1.10 later\n  kinds: n/a retry — x\n- [ ] 1.1 first\n  Files: a.md\n", encoding="utf-8")
        self.assertEqual(RC.na_kinds(str(path), "1.1"), [])
        self.assertEqual(RC.na_kinds(str(path), "1.10"), ["retry"])
        path.write_text("- [ ] 1.1 first\n  kinds: n/a retry — x\n- [ ] 1.10 later\n  kinds: n/a happy — x\n", encoding="utf-8")
        self.assertEqual(RC.na_kinds(str(path), "1.1"), ["retry"])


class Cli(unittest.TestCase):
    def cli(self, *flags, kinds="  kinds: n/a %s — docs only\n" % ",".join(KINDS)):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        tasks = Path(tmp.name) / "tasks.md"
        tasks.write_text("- [ ] 2.1 docs task\n  Files: a.md\n%s" % kinds, encoding="utf-8")
        ret = Path(tmp.name) / "return.md"
        ret.write_text("[test · model: sonnet]\n\n```json\n%s\n```\n" % json.dumps(
            {"status": "completed", "gate": "GREEN", "task_id": "2.1", "by_kind": {},
             "commands": [{"cmd": "x", "exit": 0, "evidence_path": "e.txt"}]}), encoding="utf-8")
        argv = [str(ret), "--agent", "test", "--cwd", tmp.name]
        argv += [a.replace("TASKS", str(tasks)) for a in flags]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = RC.run(argv)
        return code, out.getvalue()

    def by_kind_lines(self, out):
        return [ln for ln in out.splitlines() if "by_kind" in ln and not ln.startswith("by_kind_na")]

    def test_flags_print_by_kind_na_and_clear_by_kind_problems(self):
        code, out = self.cli("--tasks", "TASKS", "--task", "2.1")
        self.assertIn("by_kind_na: ", out)
        self.assertEqual(self.by_kind_lines(out), [])

    def test_without_flags_no_na_line_and_by_kind_problems_stay(self):
        code, out = self.cli()
        self.assertNotIn("by_kind_na:", out)
        self.assertEqual(code, 1)
        self.assertTrue(self.by_kind_lines(out))

    def test_hyphen_kinds_line_gives_no_na_line(self):
        code, out = self.cli("--tasks", "TASKS", "--task", "2.1", kinds="  kinds: n/a retry - no retry path\n")
        self.assertNotIn("by_kind_na:", out)
        self.assertEqual(code, 1)


class HookPath(unittest.TestCase):
    """`problems()` with a cwd and no `na` reads the n/a kinds from openspec/changes/<plan_id>/tasks.md."""

    def count(self, with_tasks=True, plan_id="p1"):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        if with_tasks:
            folder = Path(tmp.name) / "openspec" / "changes" / "p1"
            folder.mkdir(parents=True)
            (folder / "tasks.md").write_text("- [ ] 2.1 docs task\n  kinds: n/a %s — docs only\n" % ", ".join(KINDS), encoding="utf-8")
        text = "[test · model: sonnet]\n\n```json\n%s\n```\n" % json.dumps(
            {"status": "completed", "gate": "GREEN", "plan_id": plan_id, "task_id": "2.1", "by_kind": by_kind(
                **{k: {"pass": 0, "fail": 0, "skip": 0, "waived": 0} for k in KINDS}),
             "commands": [{"cmd": "x", "exit": 0, "evidence_path": "e.txt"}]})
        return len([p for p in RC.problems(text, "test", tmp.name) if "by_kind" in p])

    def test_tasks_file_clears_by_kind_problems(self):
        self.assertEqual(self.count(), 0)

    def test_without_tasks_file_ten_problems(self):
        self.assertEqual(self.count(with_tasks=False), 10)

    def test_plan_id_with_traversal_is_ignored(self):
        self.assertEqual(self.count(plan_id="../x"), 10)


class DeploySchemaCheck(unittest.TestCase):
    def schema(self, closeout, status="completed"):
        obj = {"status": status, "closeout": closeout}
        text = "[devops · model: sonnet]\n" + "\n".join(RC.SECTIONS) + "\n```json\n" + json.dumps(obj) + "\n```\n"
        return [p for p in RC.problems(text, "devops") if "schema_check" in p]

    def test_deploy_requires_schema_check(self):
        sha = {"deployed_sha": "abc1234"}
        for check in (None, {}, {"state": "done", "evidence": "x"}, {"state": "confirmed"}, {"state": "confirmed", "evidence": " "}):
            self.assertTrue(self.schema(dict(sha, schema_check=check)), check)
        self.assertTrue(self.schema(sha))
        self.assertTrue(self.schema(sha, status="failed"))
        for check in ({"state": "confirmed", "evidence": "applied list matches"}, {"state": "not_confirmed", "evidence": ""},
                      {"state": "no_migrations"}):
            self.assertEqual(self.schema(dict(sha, schema_check=check)), [], check)
        for closeout in ({}, {"deployed_sha": None}, {"deployed_sha": ""}, None):
            self.assertEqual(self.schema(closeout), [], closeout)


if __name__ == "__main__":
    unittest.main()
