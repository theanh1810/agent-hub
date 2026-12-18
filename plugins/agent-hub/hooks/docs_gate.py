#!/usr/bin/env python3
"""PreToolUse hook: the docs gate (refs/docs-catalogue.md § Lanes and steps).

Agent spawns it reads: `agent-hub:brainstorm` (docs check stage start), `agent-hub:implement` (stage plan; stage end with
`after_approve: true`) and `agent-hub-ba:ba-user` with `mode: end` (stage pre-end). Bash: `openspec archive <id>` (stage end,
only when `.agent-hub/docs/<id>/docs.yaml` exists for that change id). Brief lines: `lane:`, `docs_dir:`, `plan_dir:`, `mode:`,
`after_approve:`, `hotfix:` (one `key: value` per line, as hooks/route_guard.py).

Every such brief carries a `lane:` line (L0, L1, L2-direct, L2, L-cfg, L3, L-inv, L-ops or hotfix); a missing or unknown value is
denied. L0, L1, L2-direct, L-inv, L-ops, hotfix and `hotfix: true` skip the docs check. L2, L-cfg and L3 run `docs_check.check_docs`
in-process and deny with its FAIL lines. Unparsable input, an unreadable manifest or any internal error exits 0 with no output.
"""
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import read_stdin_json, utf8_stdio  # noqa: E402

LANES = ("L0", "L1", "L2-direct", "L2", "L-cfg", "L3", "L-inv", "L-ops", "hotfix")
CHECKED = ("L2", "L-cfg", "L3")
GATED = {"agent-hub:brainstorm": "start", "agent-hub:implement": "plan", "agent-hub-ba:ba-user": "pre-end"}


def line_value(prompt, key):
    m = re.search(r"(?m)^\s*%s:\s*[\"']?([^\s\"']+)" % re.escape(key), prompt)
    return m.group(1) if m else None


def deny(why):
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": "agent-hub docs gate: " + why}}, ensure_ascii=False)


def workspace(cwd):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import plan_paths
    import project_registry
    try:
        return project_registry.project_for(cwd) or plan_paths.workspace_root(cwd)
    except ValueError:
        return cwd


def run_check(root, docs_dir, stage, plan_dir):
    """-> a deny reason, or None when the docs stage passes"""
    import docs_check
    base, slug = docs_check.split_docs_dir(docs_dir if os.path.isabs(docs_dir) else os.path.join(root, docs_dir))
    failures = docs_check.check_docs(base, slug, stage, plan_dir)
    if failures:
        return "docs stage %s failed for %s: %s" % (stage, slug, "; ".join(failures[:6]))
    return None


def decide_agent(ti, cwd):
    sub = ti.get("subagent_type")
    stage = GATED.get(sub)
    prompt = ti.get("prompt") if isinstance(ti.get("prompt"), str) else ""
    if stage is None or (sub == "agent-hub-ba:ba-user" and line_value(prompt, "mode") != "end"):
        return None
    lane = line_value(prompt, "lane")
    if lane is None:
        return "brief has no lane: line (every brainstorm/implement/ba-user end brief declares its lane)"
    if lane not in LANES:
        return "unknown lane '%s' (allowed: %s)" % (lane, ", ".join(LANES))
    if lane not in CHECKED or (line_value(prompt, "hotfix") or "").lower() == "true":
        return None
    docs_dir = line_value(prompt, "docs_dir")
    if docs_dir is None:
        return "lane %s requires docs but the brief has no docs_dir: line (docs/ba/{slug})" % lane
    if sub == "agent-hub:implement" and (line_value(prompt, "after_approve") or "").lower() == "true":
        stage = "end"
    plan_dir = line_value(prompt, "plan_dir") if stage == "plan" else None
    if stage == "plan" and lane == "L3" and plan_dir is None:
        return "lane L3 at stage plan requires the plan_dir: line (openspec/changes/{id}); its ke-hoach is required"
    try:
        return run_check(workspace(cwd), docs_dir, stage, plan_dir)
    except ValueError as exc:
        return str(exc)


def decide_bash(command, cwd):
    m = re.search(r"(?:^|[;&|(]\s*|\s)openspec\s+archive\b([^;&|\n]*)", command)
    if not m:
        return None
    ids = [t for t in m.group(1).split() if not t.startswith("-")]
    if not ids:
        return None
    root = workspace(cwd)
    if not (Path(root) / ".agent-hub" / "docs" / ids[0] / "docs.yaml").is_file():
        return None
    return run_check(root, os.path.join("docs", "ba", ids[0]), "end", None)


def main():
    utf8_stdio()
    try:
        data = read_stdin_json()
        ti = data.get("tool_input")
        if not isinstance(ti, dict):
            return 0
        cwd = data.get("cwd") or os.getcwd()
        tool = data.get("tool_name")
        if tool == "Agent":
            why = decide_agent(ti, cwd)
        elif tool == "Bash" and isinstance(ti.get("command"), str):
            why = decide_bash(ti["command"], cwd)
        else:
            return 0
        if why:
            sys.stdout.write(deny(why) + "\n")
    except Exception:  # a fault here must never block or change a tool call
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
