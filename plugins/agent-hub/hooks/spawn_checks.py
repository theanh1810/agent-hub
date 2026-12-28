#!/usr/bin/env python3
"""PreToolUse(Agent) hook: the three spawn checks in one process: route check, docs gate, spawn cap.

The first refusal ends the run, so the cap (last) leaves its pending marker only for a spawn every check allows.
A fault in one check does not block the spawn and does not skip the checks after it.
A note of the docs gate is written only when no check refuses, so stdout holds one JSON object.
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


def docs_refusal(payload, notes):
    """-> the deny output of the docs gate, else None, its note for a passing spawn added to notes"""
    why, note = docs_gate.check_agent(payload["tool_input"], payload.get("cwd") or os.getcwd())
    if why:
        return docs_gate.deny(why)
    if note:
        notes.append(docs_gate.warn(note))
    return None


def main():
    utf8_stdio()
    payload = read_stdin_json()
    if payload.get("tool_name") != "Agent" or not isinstance(payload.get("tool_input"), dict):
        return 0
    notes = []
    checks = (lambda: refusal(route_guard.decide, route_guard.deny, payload),
              lambda: docs_refusal(payload, notes),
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
    else:
        sys.stdout.write("".join(note + "\n" for note in notes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
