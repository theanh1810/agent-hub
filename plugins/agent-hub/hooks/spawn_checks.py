#!/usr/bin/env python3
"""PreToolUse(Agent) hook: the three spawn checks in one process: route check, docs gate, spawn cap.

The first refusal ends the run, so the cap (last) leaves its pending marker only for a spawn every check allows.
A fault in one check does not block the spawn and does not skip the checks after it.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import docs_gate  # noqa: E402
import route_guard  # noqa: E402
import spawn_cap  # noqa: E402
from _common import read_stdin_json, utf8_stdio  # noqa: E402


def refusal(decide, deny, payload):
    """-> the deny output of a route or docs check, else None"""
    why = decide(payload["tool_input"], payload.get("cwd") or os.getcwd())
    return deny(why) if why else None


def main():
    utf8_stdio()
    payload = read_stdin_json()
    if payload.get("tool_name") != "Agent" or not isinstance(payload.get("tool_input"), dict):
        return 0
    checks = (lambda: refusal(route_guard.decide, route_guard.deny, payload),
              lambda: refusal(docs_gate.decide_agent, docs_gate.deny, payload),
              lambda: spawn_cap.decide(payload))
    for check in checks:
        try:
            out = check()
        except Exception as error:  # a fault here must never block or change a tool call
            sys.stderr.write("agent-hub spawn checks: %s\n" % error)
            continue
        if out:
            sys.stdout.write(out + "\n")
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())
