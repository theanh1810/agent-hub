#!/usr/bin/env python3
"""PreToolUse hook: deny the main thread's habit violations (rules/core.md G06, G07); subagent calls pass untouched.

The verdict comes from `main_guard_rules.decide`. AGENT_HUB_MAIN_GUARD picks the mode: `deny` (default; an unknown value also
denies), `log` (allow, append one JSON line to ~/.claude/agent-hub/main_guard.log) or `off`. AGENT_HUB_BLOCKS=0 or plugin option
hook_blocks=off turns the guard off too. Any internal error or unparsable input fails open: exit 0 and one stderr line.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402
import _state  # noqa: E402
import main_guard_rules  # noqa: E402
from _common import read_stdin_json  # noqa: E402

LOG_NAME = "main_guard.log"
COMMAND_CAP = 200


def shown_command(payload):
    """The text a log line records for the call: the command, the edited path, or the interpreter code."""
    args = payload.get("tool_input")
    args = args if isinstance(args, dict) else {}
    for key in ("command", "file_path", "notebook_path", "code"):
        if isinstance(args.get(key), str):
            return args[key][:COMMAND_CAP]
    return ""


def log_violation(payload, category):
    folder = os.path.join(os.path.expanduser("~"), ".claude", "agent-hub")
    os.makedirs(folder, exist_ok=True)
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "category": category, "tool": payload.get("tool_name"), "command": shown_command(payload)}
    with open(os.path.join(folder, LOG_NAME), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(line, ensure_ascii=False) + "\n")


def deny(reason):
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}, ensure_ascii=False)


def main():
    mode = os.environ.get("AGENT_HUB_MAIN_GUARD", "deny").strip().lower()
    if mode == "off" or _state.blocks_off():
        return 0
    payload = read_stdin_json()
    try:
        verdict, category, reason = main_guard_rules.decide(payload)
        if verdict != "deny":
            return 0
        if mode == "log":
            log_violation(payload, category)
            return 0
        sys.stdout.write(deny(main_guard_rules.deny_message(category, reason)) + "\n")
    except Exception as exc:
        sys.stderr.write("agent-hub main_guard: failing open: %s\n" % exc)
    return 0


if __name__ == "__main__":
    _common.utf8_stdio()
    sys.exit(main())
