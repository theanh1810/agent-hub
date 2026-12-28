#!/usr/bin/env python3
"""Read-only per-role cost report over Claude Code transcripts: spawns, tool calls, tokens, waste Bash share,
ceilings, spawn-cap and hook denies, cost per accepted task. Prints counts and hook names, never command text.
Usage: run_cost.py [PATH_OR_GLOB ...] [--days N] [--role ROLE] [--json]"""
import argparse
import glob
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

DEFAULT_GLOBS = ("~/.claude/projects/*/*.jsonl", "~/.claude/projects/*/*/subagents/*.jsonl")
WASTE = re.compile(r"^\s*(grep|sed\s+-n|cat|find)\b")
HOOK_ERR = re.compile(r'PreToolUse:\w+ hook error:(?:\s+(?:\[(?:\w+ ")?(?:[^\]"]*/)?([\w.\-]+)"?\]|([A-Za-z][\w.\-]*):))?')
CAP_DENY = re.compile(r"subagents are already running (?:in this session|on this machine) \(cap")
TASK_ID = re.compile(r"task_id:\s*[\"']?(\d+\.\d+)\b")
FENCE = re.compile(r"```json\s*(\{.*?\})\s*```", re.S)


def find_files(patterns, days):
    seen, out = set(), []
    for pat in patterns:
        pat = os.path.expanduser(pat)
        hits = glob.glob(pat, recursive=True)
        for h in hits:
            p = Path(h)
            found = sorted(p.rglob("*.jsonl")) if p.is_dir() else [p]
            for f in found:
                if f.suffix == ".jsonl" and f not in seen:
                    seen.add(f)
                    out.append(f)
    if days:
        cut = time.time() - days * 86400
        out = [f for f in out if f.stat().st_mtime >= cut]
    return out


def role_of(path):
    if "subagents" not in path.parts:
        return "main"
    try:
        meta = json.loads(path.with_name(path.stem + ".meta.json").read_text())
        return meta.get("agentType") or "unknown"
    except (OSError, ValueError):
        return "unknown"


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def scan(path):
    """One transcript -> counters. Streams the file line by line."""
    s = dict(tokens=dict(zip(("in", "out", "cache_read", "cache_create"), (0, 0, 0, 0))), calls=0, bash=0,
             waste=0, cap=0, hooks={}, status=None, reason="", task=None, assistant=False)
    msgs, tools, user_seen = set(), set(), 0
    last_hand = None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            m = d.get("message") if isinstance(d, dict) else None
            if not isinstance(m, dict):
                continue
            content = m.get("content")
            if d.get("type") == "assistant":
                s["assistant"] = True
                u = m.get("usage")
                if isinstance(u, dict) and m.get("id") not in msgs:
                    msgs.add(m.get("id"))
                    for k, f in (("in", "input_tokens"), ("out", "output_tokens"),
                                 ("cache_read", "cache_read_input_tokens"),
                                 ("cache_create", "cache_creation_input_tokens")):
                        s["tokens"][k] += u.get(f) or 0
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use" and b.get("id") not in tools:
                        tools.add(b.get("id"))
                        s["calls"] += 1
                        if b.get("name") == "Bash":
                            s["bash"] += 1
                            cmd = (b.get("input") or {}).get("command")
                            if isinstance(cmd, str) and WASTE.match(cmd):
                                s["waste"] += 1
                    elif b.get("type") == "text":
                        for blob in FENCE.findall(b.get("text", "")):
                            try:
                                last_hand = json.loads(blob)
                            except ValueError:
                                pass
            elif d.get("type") == "user":
                if s["task"] is None and user_seen < 3 and (isinstance(content, str) or content):
                    user_seen += 1
                    hit = TASK_ID.search(text_of(content))
                    s["task"] = hit.group(1) if hit else None
                for b in content if isinstance(content, list) else []:
                    if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error"):
                        txt = text_of(b.get("content"))
                        hit = HOOK_ERR.search(txt)
                        if hit:
                            name = hit.group(1) or hit.group(2) or "unknown"
                            s["hooks"][name] = s["hooks"].get(name, 0) + 1
                        if CAP_DENY.search(txt):
                            s["cap"] += 1
    if isinstance(last_hand, dict):
        s["status"] = last_hand.get("status")
        s["reason"] = str(last_hand.get("reason") or "")
    return s


def pct(vals, q):
    vals = sorted(vals)
    return vals[min(len(vals) - 1, int(q * len(vals)))] if vals else 0


def aggregate(files, role_filter=None):
    """(per-role stats, number of transcripts skipped for holding no assistant entry)."""
    roles, skipped = {}, 0
    for f in files:
        role = role_of(f)
        if role_filter and role != role_filter:
            continue
        s = scan(f)
        if not s["assistant"]:
            skipped += 1
            continue
        r = roles.setdefault(role, dict(spawns=0, calls=[], bash_calls=0, waste_bash=0, tokens=dict.fromkeys(
            ("in", "out", "cache_read", "cache_create"), 0), ceilings=0, in_progress=0, spawn_cap_denies=0,
            hook_denies={}, tasks={}))
        r["spawns"] += 1
        r["calls"].append(s["calls"])
        r["bash_calls"] += s["bash"]
        r["waste_bash"] += s["waste"]
        r["spawn_cap_denies"] += s["cap"]
        for k, v in s["tokens"].items():
            r["tokens"][k] += v
        for k, v in s["hooks"].items():
            r["hook_denies"][k] = r["hook_denies"].get(k, 0) + v
        if role != "main" and s["status"] == "in_progress":
            r["in_progress"] += 1
            r["ceilings"] += "ceiling" in s["reason"]
        if s["task"]:
            t = r["tasks"].setdefault(s["task"], dict(tokens=0, accepted=False))
            t["tokens"] += sum(s["tokens"].values())
            t["accepted"] = t["accepted"] or s["status"] == "completed"
    out = {}
    for role, r in roles.items():
        acc = [t["tokens"] for t in r["tasks"].values() if t["accepted"]]
        out[role] = dict(
            spawns=r["spawns"],
            tool_calls=dict(total=sum(r["calls"]), median=statistics.median(r["calls"]), p90=pct(r["calls"], 0.9)),
            tokens=r["tokens"], bash_calls=r["bash_calls"], waste_bash=r["waste_bash"], ceilings=r["ceilings"],
            in_progress=r["in_progress"], spawn_cap_denies=r["spawn_cap_denies"], hook_denies=r["hook_denies"],
            accepted_tasks=len(acc), cost_per_accepted=round(sum(acc) / len(acc)) if acc else None)
    return out, skipped


def table(data, skipped=0):
    head = ("role", "spawns", "calls med/p90", "tok in", "tok out", "cache rd", "cache wr", "waste%", "ceil",
            "cap deny", "cost/task")
    rows = [head]
    for role, d in sorted(data.items()):
        t = d["tokens"]
        waste = f"{100 * d['waste_bash'] // d['bash_calls']}%" if d["bash_calls"] else "-"
        cost = d["cost_per_accepted"] if d["cost_per_accepted"] is not None else "n/a"
        rows.append((role, d["spawns"], f"{d['tool_calls']['median']:g}/{d['tool_calls']['p90']}", t["in"],
                     t["out"], t["cache_read"], t["cache_create"], waste, d["ceilings"], d["spawn_cap_denies"], cost))
    w = [max(len(str(r[i])) for r in rows) for i in range(len(head))]
    lines = ["  ".join(str(c).ljust(w[i]) for i, c in enumerate(r)) for r in rows]
    for role, d in sorted(data.items()):
        if d["hook_denies"]:
            lines.append(f"hook denies {role}: " + ", ".join(f"{k}={v}" for k, v in sorted(d["hook_denies"].items())))
    lines.append(f"files skipped: {skipped}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("paths", nargs="*", help="transcript files, directories or globs")
    ap.add_argument("--days", type=int, help="only files modified in the last N days")
    ap.add_argument("--role", help="only this role ('main' for the main thread)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    data, skipped = aggregate(find_files(a.paths or DEFAULT_GLOBS, a.days), a.role)
    print(json.dumps(dict(data, skipped_files=skipped), indent=2, sort_keys=True) if a.json else table(data, skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
