#!/usr/bin/env python3
"""runners.py: is this shell command a test run, and did it run at all? Pure functions, no state, no I/O.

`runs_tests(command)` is true when a real shell segment of the command (quoted text, heredoc bodies and comments are not
segments) has a test runner as its command word; `never_ran(payload)` reads a Bash hook payload and says the launch failed.
Used by moment.py (the baseline gate); beside git_guard.py, whose shell splitter it shares.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import git_guard  # noqa: E402

PYTHON = re.compile(r"(?:python|py)\d*(?:\.\d+)*")
SCRIPT = re.compile(r"(?:^|/)(?:test[^/]*\.(?:sh|py)|run[-_]tests?[^/]*|gate\.sh|tools/check\.py)$")
LAUNCHERS = {"uv": {"run"}, "poetry": {"run"}, "pipenv": {"run"}, "pdm": {"run"}, "hatch": {"run"}, "rye": {"run"}, "bundle": {"exec"},
             "pnpm": {"exec", "dlx"}, "yarn": {"exec", "dlx"}, "npm": {"exec"}, "bun": {"x"}}
VALUE_OPTIONS = {"--with", "-p", "--python", "--directory", "--project", "--package", "-w", "--workspace", "--filter", "-C", "--cwd", "--prefix",
                 "-f", "--file", "--config"}
DIRECT = {"pytest", "py.test", "tox", "nox", "phpunit", "rspec", "ctest", "jest", "vitest", "mocha", "bats", "shellcheck", "eslint", "ruff"}
PACKAGE_SCRIPTS = {"test", "t", "tst", "lint", "build", "typecheck"}   # `npm run <one of these>`, or `npm <one of these>`
TEST_SUBCOMMAND = {"deno": "test", "go": "test", "dotnet": "test", "swift": "test", "flutter": "test", "dart": "test", "mix": "test",
                   "bazel": "test", "bazelisk": "test"}
GRADLE_TASK = re.compile(r"(?:[\w-]*:)*(?:test|check)")
NOT_RUN = re.compile(r"command not found|No module named '?(?:pytest|unittest)\b|not recognized as|\bExit code 127\b")
EXIT_KEYS = ("exit_code", "exitCode", "returncode", "return_code")


def tail(args):
    """The arguments from the first positional one on: leading options, and the value of a value-taking option, dropped."""
    skip = False
    for at, arg in enumerate(args):
        if skip:
            skip = False
        elif arg.startswith("-"):
            skip = arg in VALUE_OPTIONS
        elif not arg.startswith("+"):
            return args[at:]
    return []


def positional(args):
    """The positional arguments: options, their values and `+toolchain` words dropped."""
    found, skip = [], False
    for arg in args:
        if skip:
            skip = False
        elif arg.startswith("-"):
            skip = arg in VALUE_OPTIONS
        elif not arg.startswith("+"):
            found.append(arg)
    return found


def python_runs_tests(args):
    for at, arg in enumerate(args):
        if arg == "-m":
            return at + 1 < len(args) and args[at + 1] in ("pytest", "unittest", "tox", "nox")
        if arg.startswith("-m") and arg[2:] in ("pytest", "unittest"):
            return True
        if not arg.startswith("-"):
            return bool(SCRIPT.search(arg))
    return False


def is_runner(words, depth=0):
    """True when this shell segment's command word runs tests, a check or a build: pytest, `npm test`, `cargo test`, ./test.sh, ..."""
    at = 0
    while at < len(words) and (re.fullmatch(r"\w+=.*", words[at]) or words[at] in git_guard.WRAP):
        at += 1
    words = words[at:]
    if not words or depth > 4:
        return False
    name, args = os.path.basename(words[0]), words[1:]
    if name in ("npx", "bunx", "pnpx"):
        return is_runner(tail(args), depth + 1)
    if name in LAUNCHERS and tail(args)[:1] and tail(args)[0] in LAUNCHERS[name]:
        return is_runner(tail(tail(args)[1:]), depth + 1)
    if name in git_guard.SHELLS:
        if "-c" in args[:-1]:
            return runs_tests(args[args.index("-c") + 1], depth + 1)
        return any(SCRIPT.search(a) for a in positional(args)[:1])
    if PYTHON.fullmatch(name):
        return python_runs_tests(args)
    if SCRIPT.search(words[0]) or name in DIRECT:
        return True
    pos = positional(args)
    sub = pos[0] if pos else ""
    if name in ("npm", "pnpm", "yarn", "bun", "composer"):
        if sub in ("run", "run-script"):
            sub = pos[1] if len(pos) > 1 else ""
        return sub in (PACKAGE_SCRIPTS if name != "composer" else {"test"}) or sub in DIRECT
    if name in TEST_SUBCOMMAND:
        return sub == TEST_SUBCOMMAND[name]
    if name == "playwright":
        return sub == "test"
    if name == "tsc":
        return any(a in ("--noEmit", "-p", "--build") for a in args)
    if name == "agent-hub":
        return sub == "check"
    if name == "node":
        return "--test" in args
    if name == "cargo":
        return sub in ("test", "check", "clippy") or (sub == "nextest" and pos[1:2] == ["run"])
    if name in ("gradle", "gradlew", "gradlew.bat"):
        return any(GRADLE_TASK.fullmatch(a) for a in pos)
    if name in ("mvn", "mvnw"):
        return any(a in ("test", "verify") for a in pos)
    if name == "rake":
        return not pos or bool(re.match(r"(?:test|spec|default)\b", sub))
    if name == "xcodebuild":
        return any(a in ("test", "test-without-building") for a in args)
    if name == "php":
        return pos[:2] == ["artisan", "test"]
    if name in ("make", "gmake"):
        targets = [a for a in pos if not a.isdigit() and "=" not in a]
        return not targets or targets[0] in ("test", "tests", "check")
    return False


def runs_tests(command, depth=0):
    """True when a real shell segment of `command` runs a test runner, a check or a build; a runner named only in text does not count."""
    lines, substitutions = git_guard.split_lines(command)
    if depth < 3 and any(runs_tests(inner, depth + 1) for inner in substitutions):
        return True
    return any(is_runner(segment, depth) for line in lines for segment in git_guard.segments(line))


def never_ran(payload):
    """True when the tool output the hook payload carries says the command did not run: not found, no module, exit 127.
    Reads whatever fields this harness provides (`tool_response`, `error`, ...), as strings or nested objects."""
    texts, code = [], []

    def walk(value, depth=0):
        if isinstance(value, str):
            texts.append(value)
        elif isinstance(value, dict) and depth < 4:
            for key, inner in value.items():
                if key in EXIT_KEYS:
                    code.append(inner)
                else:
                    walk(inner, depth + 1)
        elif isinstance(value, list) and depth < 4:
            for inner in value:
                walk(inner, depth + 1)

    for key in ("tool_response", "tool_output", "error", "stderr", "stdout", "output"):
        walk(payload.get(key))
    return any(NOT_RUN.search(text) for text in texts) or any(c in (127, "127") for c in code)
