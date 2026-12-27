"""Tests for plugins/agent-hub/hooks/pipe_guard.py: a check run piped into a filter hides its exit code, so it is denied."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "plugins" / "agent-hub" / "hooks" / "pipe_guard.py"

DENIED = [
    "if pytest; then :; fi | tail",
    "while pytest; do :; done | tail",
    "for f in a b; do pytest $f; done | tail",
    "until pytest; do sleep 1; done | tail -3",
    "(for f in a; do pytest; done) | tail",
    "(if pytest; then :; fi) | tail",
    "python3 -m unittest x | tail -5",
    "python3 -B -I -m unittest discover -s tests/hooks -p 'test_*.py' 2>&1 | tail -20",
    "pnpm test 2>&1 | grep FAIL",
    "python3 tools/scrub_check.py | tail -8; echo $?",
    "python3 tools/check.py ruleset | head -40",
    "bash tools/check-ruleset.sh | tail",
    "pytest -x | tail",
    "pytest tests/ 2>&1 | head -50",
    "python -m pytest | grep -v PASSED",
    "vitest run | tail -30",
    "npx vitest run 2>&1 | tail",
    "jest --ci | sed -n 1,20p",
    "npm test | tail -n 15",
    "npm run test:unit 2>&1 | awk '{print $1}'",
    "pnpm test |& tail",
    "yarn test | cut -c1-120",
    "go test ./... | tail",
    "go test ./... 2>&1 | grep -c FAIL",
    "flutter test | head",
    "cargo test | tail -5",
    "cargo test --all 2>&1 | less",
    "pnpm test | tee run.log",
    "cd app && pnpm test 2>&1 | tail",
    "echo start; pytest | tail",
    "pytest | tail && echo done",
    "FOO=1 pytest | tail",
    "timeout 300 pytest | tail",
    "time pytest | tail",
    "bash -c 'pytest | tail'",
    "sh -c \"npm test 2>&1 | grep fail\"",
    "echo $(pytest | tail -1)",
    "(pytest | tail)",
    "pnpm lint | head",
    "pnpm build 2>&1 | tail -20",
    "eslint . | head",
    "ruff check . | tail",
    "tsc --noEmit | head",
    "pytest | tail\nls",
    "python3 tools/check.py | head",
    "python3 tools/check.py --helpers | head",
    "python3 tools/check.py ruleset | grep -- --help",
    "bash tools/check-ruleset.sh plugins/agent-hub --help | head",
    "python3 tools/check.py ruleset -h | head",
    "python3 tools/check.py --help; python3 tools/check.py ruleset | head",
    "ls\npytest 2>&1 | grep -i error",
    "set +o pipefail; pytest | tail",
    "pytest >> run.log | tail",
    "pytest 2>&1 >/dev/null | tail",
    "pytest 1>/tmp/o.log 2>&1 | tail",
    "pytest | wc -l",
    "pytest | sort",
    "pytest | uniq -c",
    "{ pytest; } | tail",
    "{ cd app && pytest; } 2>&1 | tail -5",
    "pytest 2>&1 | cat",
    "pnpm test | cat",
]

ALLOWED = [
    "if true; then :; fi | tail",
    "for f in a b; do echo $f; done | tail",
    "git log | head",
    "{ pytest; ls; } | tail",
    "{ ls; } | cat",
    "git log | cat",
    "git log --oneline | head -20",
    "rg x | head",
    "ls | wc -l",
    "cat file | grep foo | sort | uniq -c",
    "ps aux | grep node",
    "pytest > run.log 2>&1; echo exit=$?",
    "pnpm test > $TMPDIR/t.log 2>&1; echo $?",
    "python3 tools/scrub_check.py > /tmp/s.log 2>&1; echo exit=$?",
    "pytest &> run.log; echo $?",
    "set -o pipefail; pnpm test | tail",
    "set -eo pipefail; pytest | tail",
    "setopt pipefail; pytest 2>&1 | tail",
    "set -o pipefail\npytest | tail",
    "bash -o pipefail -c 'pytest | tail'",
    "bash -c 'set -o pipefail; pytest | tail'",
    "cat <<'EOF'\npytest | tail\nEOF",
    "cat <<EOF > notes.txt\nrun pnpm test | tail\nEOF",
    "echo 'pytest | tail'",
    "echo \"npm test 2>&1 | grep FAIL\"",
    "git commit -m 'run pytest | tail later'",
    "grep -n 'pytest | tail' notes.md",
    "pytest --version | head -1",
    "pytest --help | head",
    "python3 tools/check.py --help | head",
    "python3 tools/scrub_check.py -h | head",
    "bash tools/check-ruleset.sh --help | head",
    "pytest; echo $?",
    "pytest && echo ok | tail",
    "ls tools | grep check",
    "git check-ignore x | head",
    "echo pytest | tail",
    "# pytest | tail",
    "tail -50 run.log",
    "grep FAIL run.log | head",
    "make deploy | tail",
    "npm install | tail",
    "pnpm add left-pad | tail",
]


def run(cmd, env_extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AGENT_HUB_", "CLAUDE_PLUGIN_OPTION_"))}
    env.update(env_extra or {})
    body = {"tool_name": "Bash", "tool_input": {"command": cmd}}
    return subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(body), capture_output=True, text=True, env=env)


class PipeGuard(unittest.TestCase):
    def test_enough_cases(self):
        self.assertGreaterEqual(len(DENIED) + len(ALLOWED), 30)

    def test_piped_check_is_denied_with_the_correct_form(self):
        for cmd in DENIED:
            with self.subTest(cmd=cmd):
                r = run(cmd)
                self.assertEqual(r.returncode, 0, r.stderr)
                out = json.loads(r.stdout)["hookSpecificOutput"]
                self.assertEqual(out["permissionDecision"], "deny")
                reason = out["permissionDecisionReason"]
                self.assertIn('> $TMPDIR/run.log 2>&1; echo "exit $?"', reason)
                self.assertIn("PIPESTATUS", reason)
                self.assertIn("pipefail", reason)

    def test_other_commands_pass_silently(self):
        for cmd in ALLOWED:
            with self.subTest(cmd=cmd):
                r = run(cmd)
                self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)

    def test_blocks_off_lets_it_through(self):
        r = run("pytest | tail", {"AGENT_HUB_BLOCKS": "0"})
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_bad_input_is_ignored(self):
        for raw in ("", "not json", "{}", json.dumps({"tool_input": {"command": 5}}), json.dumps({"tool_input": {"command": "pytest | 'tail"}})):
            with self.subTest(raw=raw):
                r = subprocess.run([sys.executable, str(SCRIPT)], input=raw, capture_output=True, text=True)
                self.assertEqual(r.returncode, 0)

    def test_registered_for_bash(self):
        data = json.loads((REPO / "plugins" / "agent-hub" / "hooks" / "hooks.json").read_text())
        groups = [g for g in data["hooks"]["PreToolUse"] if any("pipe_guard.py" in h["command"] for h in g["hooks"])]
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["matcher"], "Bash")


if __name__ == "__main__":
    unittest.main()
