#!/usr/bin/env python3
"""return_check.py (SubagentStop, agent-hub agents): refuse a final message that is not in the return shape.

Checks `last_assistant_message` with scripts/return-check.py. On a problem it exits 2 with one stderr line per
problem, which keeps the subagent running to fix its message. It does so at most `limits.max_blocks` times per spawn
(hooks/moments.json, the cap hooks/moment.py also reads): each
refusal claims a slot marker (hooks/_state.py take_block, one O_EXCL create each), so concurrent stop hooks of one
spawn can never be granted more. `stop_hook_active` claims the first slot, so a re-entry with no recorded refusal
counts as one. After that, or with AGENT_HUB_BLOCKS=0 / plugin option hook_blocks=off, the message goes through
and the hook says so once (systemMessage and additionalContext), so the unfixed problems are visible outside the
subagent. AGENT_HUB_MOMENTS=0 or plugin option moment_hooks=off turns the hook off.

Exit codes: 0 conforming, let through, off, or any failure of this hook (it fails open) · 2 refused, problems on stderr.
"""
import importlib.util
import json
import os
import sys

if sys.version_info < (3, 11):  # the doctor hook reports it; stay silent here
    sys.exit(0)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402
import _state  # noqa: E402

POINT = "return"


def max_blocks():
    """`limits.max_blocks` of hooks/moments.json: one cap for every blocking point (hooks/moment.py reads the same key)."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "moments.json"), encoding="utf-8") as handle:
        return int((json.load(handle).get("limits") or {}).get("max_blocks", 2))


def load_checker():
    spec = importlib.util.spec_from_file_location("return_check_script", _common.plugin_root() / "scripts" / "return-check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    payload = _common.read_stdin_json()
    if _state.switched_off():
        return 0
    role = _state.agent_role(payload)
    text = payload.get("last_assistant_message")
    checker = load_checker()
    if role not in checker.ROLES or not isinstance(text, str) or not text.strip():
        return 0
    transcript = payload.get("agent_transcript_path")
    model, started = checker.transcript_facts(transcript)
    brief = checker.brief_facts(transcript) if role == "scout" else None
    found = checker.problems(text, role, payload.get("cwd"), model, started, str(_common.plugin_root()), brief)
    if not found:
        return 0
    if payload.get("stop_hook_active"):   # a re-entry: if no refusal of ours made slot 0 (state lost, another hook blocked), it counts as spent
        _state.claim(payload, "block-%s-0" % POINT)
    if not _state.blocks_off() and _state.take_block(payload, POINT, max_blocks()):
        sys.stderr.write("agent-hub return-check: your final message is not in the return shape of `rules/core.md § Handoff contract`. "
                         "Fix exactly these and send the whole message again:\n" + "".join("- %s\n" % line for line in found))
        return 2
    if _state.claim_once(payload, "warned-" + POINT):
        note = "agent-hub return-check: the %s agent returned with %d unfixed problems: %s" % (role, len(found), "; ".join(found))
        _common.emit("SubagentStop", note[:2000], note[:2000])
    return 0


if __name__ == "__main__":
    _common.utf8_stdio()
    try:
        code = main()
    except Exception:
        code = 0  # fail open: a fault here must never trap a subagent
    sys.exit(code)
