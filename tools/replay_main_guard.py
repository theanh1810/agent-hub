#!/usr/bin/env python3
"""replay_main_guard.py: run the main-thread guard classifier over recorded main-thread tool calls; print summaries only.

Reads top-level session transcripts (never a `subagents/` directory, never a sidechain line), streams them line by line and
feeds every tool_use to `main_guard_rules.classify` (a default-allow habit guard: categories V1..V7). Prints the total, denied counts per category V1..V7 and the Bash deny share; writes one line per
guarded call to `<out>/replay.tsv` and a random sample of denied Bash commands (120 characters, long tokens masked) to `<out>/denied_sample.tsv` for a human label.
Usage: python3 tools/replay_main_guard.py [--glob PATTERN] [--out DIR] [--sample N]
"""
import argparse
import collections
import glob
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "plugins", "agent-hub", "hooks"))
import main_guard_rules as rules  # noqa: E402

GUARDED = rules.WRITE_TOOLS | {"Bash", rules.CTX_EXEC, rules.CTX_BATCH}
DEFAULT_GLOB = os.path.join(os.path.expanduser("~"), ".claude", "projects", "*", "*.jsonl")


def main_calls(path):
    """Yield (session, payload) for each main-thread tool_use of one transcript."""
    session = os.path.basename(path)[:-6]
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"tool_use"' not in line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            msg = rec.get("message")
            if rec.get("isSidechain") or rec.get("type") != "assistant" or not isinstance(msg, dict) or not isinstance(msg.get("content"), list):
                continue
            for block in msg["content"]:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    yield session, {"tool_name": block.get("name"), "tool_input": block.get("input") or {}, "cwd": rec.get("cwd") or ""}


SECRET = re.compile(r"[A-Za-z0-9+_=-]{32,}")


def _mask(match):
    token = match.group()
    return "<masked>" if re.search(r"\d", token) and re.search(r"[A-Za-z]", token) else token


def flat(text, limit=120):
    """One line, long mixed hex, base64 or token-like words masked (they may be secrets), cut to `limit` characters."""
    return SECRET.sub(_mask, " ".join(str(text).split()))[:limit]


def command_of(payload):
    args = payload["tool_input"]
    if payload["tool_name"] == rules.CTX_BATCH:
        return " ;; ".join(str(c.get("command")) for c in args.get("commands") or [] if isinstance(c, dict))
    return args.get("command") or args.get("code") or ""


def run(pattern, out_dir, sample_size):
    os.makedirs(out_dir, exist_ok=True)
    files = sorted(f for f in glob.glob(pattern) if os.sep + "subagents" + os.sep not in f)
    total, guarded = 0, collections.Counter()
    denied, per_tool = collections.Counter(), collections.Counter()
    rng, reservoir, seen = random.Random(0), [], 0
    with open(os.path.join(out_dir, "replay.tsv"), "w", encoding="utf-8") as tsv:
        tsv.write("session\ttool\tverdict\tcategory\treason\n")
        for path in files:
            for session, payload in main_calls(path):
                total += 1
                if payload["tool_name"] not in GUARDED:
                    continue
                guarded[payload["tool_name"]] += 1
                verdict, category, reason = rules.classify(payload, {})
                tsv.write("\t".join([session, payload["tool_name"], verdict, category, flat(reason)]) + "\n")
                if verdict != "deny":
                    continue
                denied[category] += 1
                per_tool[payload["tool_name"]] += 1
                if payload["tool_name"] != "Bash":
                    continue
                seen += 1
                row = (session, category, flat(reason, 80), flat(command_of(payload)))
                if len(reservoir) < sample_size:
                    reservoir.append(row)
                elif rng.randrange(seen) < sample_size:
                    reservoir[rng.randrange(sample_size)] = row
    with open(os.path.join(out_dir, "denied_sample.tsv"), "w", encoding="utf-8") as tsv:
        tsv.write("session\tcategory\treason\tcommand\tlabel\n")
        for row in reservoir:
            tsv.write("\t".join(row) + "\t\n")
    print("files %d, main tool calls %d, guarded calls %d" % (len(files), total, sum(guarded.values())))
    for tool, n in guarded.most_common():
        print("  guarded %-52s %6d  denied %6d" % (tool, n, per_tool[tool]))
    print("denied by category (total %d):" % sum(denied.values()))
    for category in sorted(set(rules.CATEGORIES) | set(denied)):
        print("  %-12s %6d" % (category, denied[category]))
    bash_guarded = guarded["Bash"]
    print("Bash deny share: %d of %d (%.1f%%)" % (per_tool["Bash"], bash_guarded, 100.0 * per_tool["Bash"] / bash_guarded if bash_guarded else 0.0))
    print("denied Bash sampled: %d of %d" % (len(reservoir), seen))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--glob", default=DEFAULT_GLOB)
    ap.add_argument("--out", default=os.path.join(".cm-tmp", "replay"))
    ap.add_argument("--sample", type=int, default=100)
    opts = ap.parse_args()
    sys.exit(run(opts.glob, opts.out, opts.sample))
