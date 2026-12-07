#!/usr/bin/env python3
"""PreToolUse(Agent) hook: route a spawn by the task's `Exec:` key and guard astra-* spawns.

Reads `task_id:` from the spawn prompt and looks the task up in the open change folders' tasks.md
(`openspec/changes/*/tasks.md`, never archive; a `plan_dir:` line in the prompt narrows it). Denies:
  - `implement` for a task with `Exec: astra` (use astra-write) and `astra-write` for a task with `Exec: sonnet` (use implement);
  - any `model` override on an `astra-*` spawn (the proxy routes on the frontmatter model; a foreign model name is a 400);
  - an `astra-*` spawn with no `.cm-tmp/astra-files.txt` (task Files, written by the main thread) or one older than 10 minutes;
  - an `astra-*` spawn while the proxy is down (env ANTHROPIC_BASE_URL absent in the hook's env, or GET
    http://127.0.0.1:${ASTRA_PROXY_PORT:-47821}/_astra/health not 200; ASTRA_HEALTH_URL overrides the whole URL). The deny names the matching Claude
    role to spawn instead: the work is never refused, only re-routed (astra-run -> test, astra-write -> implement).
No tasks.md, no task_id or an unknown task: the Exec checks pass (prose routing only); the model and proxy checks still apply.
Unparsable input exits 0 with no output.
"""
import glob
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import read_stdin_json, utf8_stdio  # noqa: E402

DEFAULT_PORT = "47821"
FALLBACK = {"astra-run": "agent-hub:test", "astra-write": "agent-hub:implement"}
TASK_ID = re.compile(r"(?m)^\s*task_id:\s*[\"']?(\d+\.\d+)\b")
PLAN_DIR = re.compile(r"(?m)^\s*plan_dir:\s*[\"']?([^\s\"']+)")


def short(name):
    return (name or "").split(":")[-1]


def find_exec(prompt, cwd):
    """Exec value of the prompt's task, or None when it cannot be found unambiguously."""
    m = TASK_ID.search(prompt)
    if not m:
        return None
    tid = m.group(1)
    pm = PLAN_DIR.search(prompt)
    if pm:
        d = pm.group(1) if os.path.isabs(pm.group(1)) else os.path.join(cwd, pm.group(1))
        files = [os.path.join(d, "tasks.md")]
    else:
        files = [f for f in glob.glob(os.path.join(cwd, "openspec", "changes", "*", "tasks.md"))
                 if os.sep + "archive" + os.sep not in f]
    found = set()
    for f in files:
        try:
            lines = open(f, encoding="utf-8").read().splitlines()
        except OSError:
            continue
        inside = False
        for line in lines:
            t = re.match(r"^- \[[ xX]\] (\d+\.\d+)\b", line)
            if t:
                inside = t.group(1) == tid
                continue
            k = re.match(r"^\s+Exec:[ \t]*(\S+)", line)
            if inside and k:
                found.add(k.group(1))
    return found.pop() if len(found) == 1 else None


def health_url(env):
    """ASTRA_HEALTH_URL, else the health URL on ASTRA_PROXY_PORT (digits only; anything else is the default port)."""
    port = env.get("ASTRA_PROXY_PORT") or ""
    if not (port.isascii() and port.isdigit()):
        port = DEFAULT_PORT
    return env.get("ASTRA_HEALTH_URL") or "http://127.0.0.1:%s/_astra/health" % port


def proxy_up():
    if not os.environ.get("ANTHROPIC_BASE_URL"):
        return False
    try:
        with urllib.request.urlopen(health_url(os.environ), timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def deny(why):
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": "agent-hub route guard: " + why}}, ensure_ascii=False)


def decide(ti, cwd):
    sub = short(ti.get("subagent_type"))
    prompt = ti.get("prompt") if isinstance(ti.get("prompt"), str) else ""
    ex = find_exec(prompt, cwd)
    if sub == "implement" and ex == "astra":
        return "this task is `Exec: astra`; spawn agent-hub:astra-write, not implement"
    if sub == "astra-write" and ex == "sonnet":
        return "this task is `Exec: sonnet` (logic stays on Claude); spawn agent-hub:implement, not astra-write"
    if sub.startswith("astra-"):
        if ti.get("model"):
            return "an astra-* spawn takes no `model` override (the frontmatter model is what the proxy routes); drop `model`"
        if not proxy_up():
            alt = FALLBACK.get(sub, "agent-hub:implement")
            return "the astra proxy is down (no ANTHROPIC_BASE_URL or health not 200); spawn %s instead, the same work on Claude" % alt
        tm = TASK_ID.search(prompt)
        per_task = os.path.join(cwd, ".cm-tmp", "astra-files-%s.txt" % tm.group(1)) if tm else ""
        try:
            age = time.time() - os.path.getmtime(per_task if per_task and os.path.exists(per_task)
                                                 else os.path.join(cwd, ".cm-tmp", "astra-files.txt"))
        except OSError:
            return "`.cm-tmp/astra-files.txt` is missing; the main thread writes the task Files there (one path per line) before an astra spawn"
        if age > 600:
            return "`.cm-tmp/astra-files.txt` is older than 10 minutes; rewrite it from this task's Files, then spawn"
    return None


def main():
    utf8_stdio()
    data = read_stdin_json()
    ti = data.get("tool_input")
    if data.get("tool_name") != "Agent" or not isinstance(ti, dict):
        return 0
    why = decide(ti, data.get("cwd") or os.getcwd())
    if why:
        sys.stdout.write(deny(why) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
