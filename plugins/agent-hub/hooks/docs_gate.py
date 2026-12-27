#!/usr/bin/env python3
"""PreToolUse hook: the docs gate (refs/docs-catalogue.md § Lanes and steps).

Agent spawns it reads: `agent-hub:brainstorm` (docs check stage start), `agent-hub:implement` (stage plan; stage end with
`after_approve: true`) and `agent-hub-ba:ba-user` with `mode: end` (stage pre-end). Bash: `openspec archive <id>` (stage end,
only when `.agent-hub/docs/<id>/docs.yaml` exists for that change id). Brief lines: `lane:`, `docs_dir:`, `plan_dir:`, `mode:`,
`after_approve:`, `hotfix:` (one `key: value` per line, as hooks/route_guard.py; bold, backticked and JSON forms are read too).
A relative `docs_dir` and the archive's docs folder sit under the nearest folder, from cwd up to plan_paths.artifact_root(cwd), that
holds their .agent-hub/docs/<slug>/docs.yaml, else under artifact_root. A relative `plan_dir` resolves from artifact_root, else from
the folder holding docs_dir. `openspec archive` of a change with no manifest is allowed with a warning.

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
    mark = r"""[*`"']*"""
    pattern = r"(?m)^[ \t]*" + mark + re.escape(key) + mark + r""":[ \t*`"']*([^\s*`"']+)"""
    m = re.search(pattern, prompt)
    return m.group(1).rstrip(",") if m else None


def deny(why):
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": "agent-hub docs gate: " + why}}, ensure_ascii=False)


def workspace(cwd):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import plan_paths
    return plan_paths.artifact_root(cwd)


def nearest_docs(cwd, root, docs_dir):
    """-> docs_dir under the nearest folder from cwd up to root that holds its manifest, else under root"""
    import docs_check
    start, stop = Path(os.path.realpath(cwd)), Path(os.path.realpath(root))
    chain = [start, *start.parents]
    for folder in chain[:chain.index(stop)] if stop in chain else [start]:
        candidate = os.path.join(folder, docs_dir)
        base, slug = docs_check.split_docs_dir(candidate)
        if (base / ".agent-hub" / "docs" / slug / "docs.yaml").is_file():
            return candidate
    return os.path.join(root, docs_dir)


def run_check(root, docs_dir, stage, plan_dir):
    """-> a deny reason, or None when the docs stage passes"""
    import docs_check
    base, slug = docs_check.split_docs_dir(docs_dir if os.path.isabs(docs_dir) else os.path.join(root, docs_dir))
    failures = docs_check.check_docs(base, slug, stage, plan_dir)
    if failures:
        searched = os.path.join(str(base), "docs", "ba", slug)
        return "docs stage %s failed for %s (searched %s): %s" % (stage, slug, searched, "; ".join(failures[:6]))
    return None


def resolve_plan_dir(plan_dir, root, docs_dir):
    """-> the absolute plan folder: under the session's workspace, else under the workspace that holds docs_dir"""
    own = os.path.join(root, plan_dir)
    if os.path.isdir(own):
        return own
    beside_docs = os.path.join(root, docs_dir, os.pardir, os.pardir, os.pardir, plan_dir)
    return os.path.normpath(beside_docs) if os.path.isdir(beside_docs) else own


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
        root = workspace(cwd)
        if not os.path.isabs(docs_dir):
            docs_dir = nearest_docs(cwd, root, docs_dir)
        if plan_dir:
            plan_dir = resolve_plan_dir(plan_dir, root, docs_dir)
        return run_check(root, docs_dir, stage, plan_dir)
    except ValueError as exc:
        return str(exc)


def warn(text):
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "agent-hub docs gate: " + text}},
                      ensure_ascii=False)


def decide_bash(command, cwd):
    """-> the hook output for an `openspec archive` command: a deny, a warning or None"""
    m = re.search(r"(?:^|[;&|(]\s*|\s)openspec\s+archive\b([^;&|\n]*)", command)
    if not m:
        return None
    ids = [t for t in m.group(1).split() if not t.startswith("-")]
    if not ids:
        return None
    root = workspace(cwd)
    import docs_check
    docs_dir = nearest_docs(cwd, root, os.path.join("docs", "ba", ids[0]))
    base, slug = docs_check.split_docs_dir(docs_dir)
    manifest = base / ".agent-hub" / "docs" / slug / "docs.yaml"
    if not manifest.is_file():
        return warn("docs end check skipped for %s: no manifest at %s" % (ids[0], manifest))
    why = run_check(root, docs_dir, "end", None)
    return deny(why) if why else None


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
            out = deny(why) if why else None
        elif tool == "Bash" and isinstance(ti.get("command"), str):
            out = decide_bash(ti["command"], cwd)
        else:
            return 0
        if out:
            sys.stdout.write(out + "\n")
    except Exception:  # a fault here must never block or change a tool call
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
