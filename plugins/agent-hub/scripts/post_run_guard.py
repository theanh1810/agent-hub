#!/usr/bin/env python3
"""post_run_guard: after an offloaded write, prove the diff stayed inside the task and the tests are the planned ones.

usage: post_run_guard.py --files "a, b" [--repo DIR] [--base TREE-ISH] [--acceptance FILE.json --test-names FILE.txt]

  --files        the task's Files, comma-separated; every path git reports as changed (git diff --name-only HEAD plus
                 untracked files, `.cm-tmp/` excluded) must be one of them, or lie under a listed directory (a path ending in /).
  --base         the tree-ish the diff is taken against, default HEAD; a tracked path counts as changed when it differs from
                 it, an untracked one when it is missing from it or its content differs (a wave's tree hash, so the work
                 of earlier waves, not committed yet, is not the task's).
  --acceptance   JSON list of acceptance[] names (strings, or objects with `id` or `name`); with --test-names, a file of the
                 test names written, one per line, the two must be equal as sets.
Exit 0 inside and equal, 1 a violation (each printed), 2 usage error.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path


def git_out(repo, *args):
    p = subprocess.run(["git", "-c", "core.quotePath=false", "-C", str(repo)] + list(args), capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr.strip() or "git failed")
    return p.stdout.strip()


def changed(repo, base="HEAD"):
    untracked = git_out(repo, "ls-files", "--others", "--exclude-standard").splitlines()
    out = [f for f in git_out(repo, "diff", "--name-only", base).splitlines() if f not in untracked]
    for f in untracked:
        p = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "-q", "%s:%s" % (base, f)],
                           capture_output=True, text=True)
        if p.returncode != 0 or p.stdout.strip() != git_out(repo, "hash-object", "--", f):
            out.append(f)
    return sorted({f for f in out if f and not f.startswith(".cm-tmp/")})


def allowed(path, files):
    return any(path == f or (f.endswith("/") and path.startswith(f)) for f in files)


def main(argv):
    ap = argparse.ArgumentParser(prog="post_run_guard.py")
    ap.add_argument("--files", required=True)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base", default="HEAD")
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
        for f in changed(a.repo, a.base):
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
