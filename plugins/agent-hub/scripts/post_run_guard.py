#!/usr/bin/env python3
"""post_run_guard: after an offloaded write, prove the diff stayed inside the task and the tests are the planned ones.

usage: post_run_guard.py --files "a, b" [--repo DIR] [--acceptance FILE.json --test-names FILE.txt]

  --files        the task's Files, comma-separated; every path git reports as changed (git diff --name-only HEAD plus
                 untracked files, `.cm-tmp/` excluded) must be one of them, or lie under a listed directory (a path ending in /).
  --acceptance   JSON list of acceptance[] names (strings, or objects with `id` or `name`); with --test-names, a file of the
                 test names written, one per line, the two must be equal as sets.
Exit 0 inside and equal, 1 a violation (each printed), 2 usage error.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path


def changed(repo):
    out = []
    for cmd in (["git", "diff", "--name-only", "HEAD"], ["git", "ls-files", "--others", "--exclude-standard"]):
        p = subprocess.run(["git", "-C", str(repo)] + cmd[1:], capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError(p.stderr.strip() or "git failed")
        out += [ln for ln in p.stdout.splitlines() if ln]
    return sorted({f for f in out if not f.startswith(".cm-tmp/")})


def allowed(path, files):
    return any(path == f or (f.endswith("/") and path.startswith(f)) for f in files)


def main(argv):
    ap = argparse.ArgumentParser(prog="post_run_guard.py")
    ap.add_argument("--files", required=True)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--acceptance")
    ap.add_argument("--test-names")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    if bool(a.acceptance) != bool(a.test_names):
        sys.stderr.write("post_run_guard: --acceptance and --test-names go together\n")
        return 2
    files = [f.strip() for f in a.files.split(",") if f.strip()]
    bad = []
    try:
        for f in changed(a.repo):
            if not allowed(f, files):
                bad.append("outside Files: %s" % f)
        if a.acceptance:
            raw = json.loads(Path(a.acceptance).read_text(encoding="utf-8"))
            want = {x if isinstance(x, str) else str(x.get("id") or x.get("name")) for x in raw}
            got = {ln.strip() for ln in Path(a.test_names).read_text(encoding="utf-8").splitlines() if ln.strip()}
            for n in sorted(want - got):
                bad.append("acceptance without a test: %s" % n)
            for n in sorted(got - want):
                bad.append("test not in acceptance: %s" % n)
    except (OSError, ValueError, RuntimeError, AttributeError) as exc:
        sys.stderr.write("post_run_guard: %s\n" % exc)
        return 2
    for b in bad:
        print("FAIL " + b)
    if not bad:
        print("post_run_guard: ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
