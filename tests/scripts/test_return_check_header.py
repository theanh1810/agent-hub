"""Header model word of scripts/return-check.py: the Claude words always, route words only on a proxied session."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[2] / "plugins" / "agent-hub" / "scripts" / "return-check.py"
spec = importlib.util.spec_from_file_location("return_check", SCRIPT)
RC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RC)


def problems(line, model="sonnet", proxied=False):
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_BASE_URL"}
    if proxied:
        env["ANTHROPIC_BASE_URL"] = "http://127.0.0.1:8000"
    with mock.patch.dict(os.environ, env, clear=True):
        return RC.header_problems(line, "test", model)


class HeaderWord(unittest.TestCase):
    def test_claude_words_pass_with_or_without_proxy(self):
        for proxied in (False, True):
            self.assertEqual(problems("[test · model: sonnet]", proxied=proxied), [])

    def test_wrong_claude_word_fails(self):
        self.assertTrue(problems("[test · model: opus]"))

    def test_test_role_accepts_haiku_with_or_without_proxy(self):
        for proxied in (False, True):
            self.assertEqual(problems("[test · model: haiku]", proxied=proxied), [])

    def test_other_roles_do_not_get_haiku_or_route_words_relaxed(self):
        env = dict(os.environ, ANTHROPIC_BASE_URL="http://127.0.0.1:8000")
        with mock.patch.dict(os.environ, env):
            for role, word in (("reviewer", "gemini-4-neon-medium"), ("implement", "gpt"), ("brainstorm", "gemini")):
                self.assertTrue(RC.header_problems("[%s · model: %s]" % (role, word), role, "opus"))
            self.assertTrue(RC.header_problems("[implement · model: haiku]", "implement", "sonnet"))

    def test_route_words_pass_only_when_proxied(self):
        for word in ("gemini-3-pro", "gpt-5", "astra-high", "cx/gpt-5", "ag/gemini-3"):
            with self.subTest(word=word):
                line = "[test · model: %s]" % word
                self.assertEqual(problems(line, proxied=True), [])
                self.assertTrue(problems(line, proxied=False))

    def test_unknown_word_or_wrong_role_fails_even_proxied(self):
        self.assertTrue(problems("[test · model: llama]", proxied=True))
        self.assertTrue(problems("[scout · model: gemini]", proxied=True))


class ClosedVocabularyAndModel(unittest.TestCase):
    def test_unknown_word_passes_for_any_role(self):
        for model in (None, "sonnet"):
            self.assertEqual(RC.header_problems("[implement · model: unknown]", "implement", model), [])

    def test_word_outside_the_four_fails_with_no_known_model(self):
        self.assertTrue(RC.header_problems("[implement · model: gemini]", "implement", None))

    def test_frontmatter_model_is_not_expected_without_a_real_model(self):
        # agents/research.md pins sonnet, but a header the environment made haiku must pass when no real model is passed
        self.assertFalse([p for p in RC.problems("[research · model: haiku]\n", "research") if p.startswith("line 1")])

    def test_model_flag_mismatch_is_a_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.md"
            path.write_text("[implement · model: opus]\n", encoding="utf-8")
            for model, flagged in (("sonnet", True), ("opus", False)):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    RC.run([str(path), "--agent", "implement", "--model", model])
                self.assertEqual("line 1 must be exactly" in out.getvalue(), flagged, out.getvalue())


SIX = "## Understanding\nx\n## Files\nx\n## Changes / Plan\nx\n## Validation\nx\n## Risks\nx\n## Next Step\nx\n"
KINDS = "happy edge error fallback timeout retry security partial_failure concurrency migration".split()


def layers(e2e_run=0, device_run=0):
    mk = lambda n: {"run": n, "passed": n, "failed": 0, "not_run": 0}
    return {"unit": mk(2), "integration": mk(1), "e2e_ui": mk(e2e_run), "device": mk(device_run)}


def green(**over):
    obj = {"status": "completed", "gate": "GREEN", "task_id": "1.1", "mode": "script", "tested": layers(), "not_tested": [], "test_integrity": {"cmd": "t", "exit": 0},
           "by_kind": {k: {"pass": 1, "fail": 0, "skip": 0, "waived": 0} for k in KINDS},
           "commands": [{"cmd": "x", "exit": 0, "evidence_path": "e.txt"}]}
    obj.update(over)
    return obj


def cli(obj):
    text = "[test · model: sonnet]\n%s```json\n%s\n```\n" % (SIX, json.dumps(obj))
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "ret.md")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_BASE_URL"}
        done = subprocess.run([sys.executable, "-B", "-I", str(SCRIPT), path, "--agent", "test", "--cwd", tmp], capture_output=True, text=True, env=env)
    return done.returncode, done.stdout


class GreenGate(unittest.TestCase):
    ui_unrun = {"mode": "browser", "not_run_test_case_ids": ["TC-UI-1", "TC-UI-2"]}

    def test_green_with_all_ui_cases_not_run_is_a_problem_with_nonzero_exit(self):
        code, out = cli(green(**self.ui_unrun))
        self.assertEqual(code, 1)
        self.assertIn("UI change", out)

    def test_green_without_tested_keys_is_a_problem(self):
        obj = green()
        del obj["tested"], obj["not_tested"]
        self.assertTrue(RC.green_problems(obj))

    def test_green_with_every_kind_skipped_is_a_problem(self):
        skipped = {k: {"pass": 0, "fail": 0, "skip": 1, "waived": 0} for k in KINDS}
        self.assertTrue(any("skipped" in p for p in RC.green_problems(green(by_kind=skipped))))

    def test_legitimate_ui_green_with_e2e_run_is_ok(self):
        obj = green(mode="browser", tested=layers(e2e_run=2), not_run_test_case_ids=["TC-9"])
        self.assertEqual(RC.green_problems(obj), [])
        self.assertEqual(cli(obj)[0], 0)

    def test_script_mode_green_without_a_screen_stays_ok(self):
        self.assertEqual(RC.green_problems(green(not_run_test_case_ids=["TC-3"])), [])
        self.assertEqual(cli(green())[0], 0)

    def test_gaming_attempts_are_problems(self):
        mk = lambda r, p, f, n=0: {"run": r, "passed": p, "failed": f, "not_run": n}
        ui = {"not_run_test_case_ids": ["TC-1"]}
        nomode = green(**ui)
        del nomode["mode"]
        nested = green()
        del nested["gate"]
        nested["extra"] = {"gate": "GREEN"}
        tries = {
            "mode omitted": nomode,
            "mode Browser": green(mode="Browser", **ui),
            "mode web": green(mode="web", **ui),
            "layer E2E": green(case_results=[{"id": "a", "layer": "E2E", "result": "NOT_RUN"}], **ui),
            "result NOT_RUN": green(mode="browser", case_results=[{"id": "a", "layer": "e2e", "result": "NOT_RUN"}]),
            "run 1 passed 0": green(mode="browser", tested=dict(layers(), e2e_ui=mk(1, 0, 0))),
            "sums do not add": green(mode="browser", tested=dict(layers(), e2e_ui=mk(1, 5, 3))),
            "huge counts": green(mode="browser", tested=dict(layers(), e2e_ui=mk(10**9, 10**9, 0, 5))),
            "failed 1": green(tested=dict(layers(), unit=mk(2, 1, 1))),
            "failed case": green(case_results=[{"id": "a", "result": "FAIL"}]),
            "string count": green(mode="browser", tested=dict(layers(), e2e_ui=mk(1, 1, "0"))),
            "negative count": green(tested=dict(layers(), unit=mk(1, 2, -1))),
            "bool count": green(tested=dict(layers(), unit=mk(True, True, False))),
            "mobile with only e2e_ui": green(mode="mobile", tested=layers(e2e_run=2)),
        }
        for name, obj in tries.items():
            with self.subTest(name):
                self.assertTrue(RC.green_problems(obj))
        self.assertEqual(cli(green(gate="green", **self.ui_unrun))[0], 1)
        self.assertEqual(cli(nested)[0], 1)

    def test_legitimate_variants_still_pass(self):
        self.assertEqual(RC.green_problems(green(mode=" Browser ", tested=layers(e2e_run=2))), [])
        self.assertEqual(RC.green_problems(green(mode="mobile", tested=layers(device_run=1))), [])
        self.assertEqual(RC.green_problems(green(mode="characterization")), [])
        self.assertEqual(RC.green_problems(green(case_results=[{"id": "a", "layer": "unit", "result": "pass"}])), [])


class ExpectedModelWord(unittest.TestCase):
    def test_expected_word_is_trimmed_and_lowercased(self):
        self.assertEqual(problems("[test · model: opus]", model="Opus"), [])
        self.assertEqual(problems("[test · model: sonnet]", model=" sonnet"), [])

    def test_unknown_expected_word_accepts_any_header_word(self):
        self.assertEqual(problems("[test · model: sonnet]", model="unknown"), [])

    def test_real_mismatch_still_fails(self):
        self.assertEqual(len(problems("[test · model: sonnet]", model="opus")), 1)


if __name__ == "__main__":
    unittest.main()
