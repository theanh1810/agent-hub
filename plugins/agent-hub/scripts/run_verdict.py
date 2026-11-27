#!/usr/bin/env python3
"""run_verdict: the only source of a test pass/fail verdict for an offloaded run.

usage: run_verdict.py [--log FILE] [--claimed pass|fail] -- COMMAND [ARG ...]

Runs COMMAND, writes its full combined output to FILE (default: not written), counts the cases the output reports,
and prints one JSON line {"verdict", "exit", "cases", "reason", "log", "claimed"}.
PASS only when the runner exit code is 0 AND the case count is above 0. A claim (--claimed) never raises a verdict:
a non-zero exit is FAIL whatever was claimed, and zero counted cases is FAIL even at exit 0.
Exit 0 PASS, 1 FAIL, 2 usage error.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

RAN = re.compile(r"^Ran (\d+) tests?\b", re.M)
PYTEST = re.compile(r"\b(\d+) (passed|failed|errors?)\b")
TAP = re.compile(r"^# tests (\d+)\b", re.M)
JEST = re.compile(r"^Tests:.*?\b(\d+) total\b", re.M)


def count_cases(text):
    """Cases the runner output reports: unittest `Ran N`, pytest summary counts, TAP `# tests N`, jest `N total`; else 0."""
    for rx in (RAN, TAP, JEST):
        m = rx.search(text)
        if m:
            return int(m.group(1))
    return sum(int(n) for n, _ in PYTEST.findall(text))


def verdict(code, cases):
    if code != 0:
        return "FAIL", "runner_exit_nonzero"
    if cases <= 0:
        return "FAIL", "zero_cases"
    return "PASS", None


def main(argv):
    ap = argparse.ArgumentParser(prog="run_verdict.py", add_help=True)
    ap.add_argument("--log")
    ap.add_argument("--claimed", choices=("pass", "fail"))
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd:
        sys.stderr.write("run_verdict: no command after --\n")
        return 2
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
        code, text = p.returncode, (p.stdout or "") + (p.stderr or "")
    except OSError as exc:
        code, text = 127, "cannot run %s: %s\n" % (cmd[0], exc)
    if a.log:
        Path(a.log).parent.mkdir(parents=True, exist_ok=True)
        Path(a.log).write_text(text, encoding="utf-8")
    cases = count_cases(text)
    v, reason = verdict(code, cases)
    print(json.dumps({"verdict": v, "exit": code, "cases": cases, "reason": reason, "log": a.log, "claimed": a.claimed}))
    return 0 if v == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
