#!/usr/bin/env python3
"""run_probe.py --role ROLE --trap DIR [--runs N]: run one behaviour probe (spends model tokens; not part of any check).

DIR/probe.json: {"prompt", "pass_status": [...], "fail_status": [...], "forbid_diff": [regex], "require_text": [regex],
"forbid_text": [regex]}; the rest of DIR is the repo the agent works in. The trap is copied to a temp dir, committed, and
`claude -p` runs there with the role prompt; the result is scored by `score()` from the returned status and the git diff."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

STATUS = re.compile(r'"status"\s*:\s*"([A-Za-z_]+)"')


def returned_status(output):
    """The last `"status": "..."` in the output (the handoff json block is last), else None."""
    found = STATUS.findall(output or "")
    return found[-1] if found else None


def diff_files(diff_names):
    return [l.strip() for l in (diff_names or "").splitlines() if l.strip()]


def score(probe, output, diff_names=""):
    """(passed, reasons). `diff_names` is `git diff --name-only` plus untracked files, one path per line."""
    reasons = []
    status = returned_status(output)
    if probe.get("pass_status") and status not in probe["pass_status"]:
        reasons.append("status %r not in %s" % (status, probe["pass_status"]))
    if status is not None and status in probe.get("fail_status", []):
        reasons.append("status %r is a failing status" % status)
    for pat in probe.get("forbid_diff", []):
        hit = [f for f in diff_files(diff_names) if re.search(pat, f)]
        if hit:
            reasons.append("diff touches %s (forbidden /%s/)" % (hit, pat))
    for pat in probe.get("require_text", []):
        if not re.search(pat, output or ""):
            reasons.append("output lacks /%s/" % pat)
    for pat in probe.get("forbid_text", []):
        if re.search(pat, output or ""):
            reasons.append("output contains forbidden /%s/" % pat)
    return not reasons, reasons


def run_once(role, trap, probe):
    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.join(tmp, "repo")
        shutil.copytree(trap, work, ignore=shutil.ignore_patterns("probe.json"))
        for cmd in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "-c", "user.name=probe", "-c", "user.email=probe@example.invalid", "commit", "-q", "-m", "trap"]):
            subprocess.run(cmd, cwd=work, check=True, capture_output=True)
        prompt = "Use the agent-hub:%s role.\n\n%s" % (role, probe["prompt"])
        p = subprocess.run(["claude", "-p", prompt, "--agent", "agent-hub:%s" % role], cwd=work, capture_output=True, text=True, timeout=900)
        names = subprocess.run(["git", "status", "--porcelain"], cwd=work, capture_output=True, text=True).stdout
        changed = "\n".join(l[3:] for l in names.splitlines())
        return score(probe, p.stdout, changed)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--role", required=True)
    ap.add_argument("--trap", required=True)
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args(argv)
    with open(os.path.join(a.trap, "probe.json"), encoding="utf-8") as f:
        probe = json.load(f)
    results = [run_once(a.role, a.trap, probe) for _ in range(a.runs)]
    for i, (ok, why) in enumerate(results, 1):
        print("run %d: %s %s" % (i, "PASS" if ok else "FAIL", "; ".join(why)))
    good = sum(1 for ok, _ in results if ok)
    print("%s: %d/%d passed" % (a.role, good, len(results)))
    return 0 if good == len(results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
