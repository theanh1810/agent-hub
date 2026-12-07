#!/usr/bin/env python3
"""stop_note.py (Stop, main thread): one line to the user, once per session, after a session that edited a file.

The signal is the `wrote` marker hooks/moment.py already claims on every PostToolUse that writes a path, for the
main thread or a subagent (`<session>.<agent>.wrote` in hooks/_state.py's directory): no new hook, no transcript parse.
The line goes out as systemMessage only (shown to the user, never to the model). AGENT_HUB_MOMENTS=0 or plugin option
moment_hooks=off turns the hook off. It always exits 0 and fails open.
"""
import glob
import os
import sys

if sys.version_info < (3, 11):  # the doctor hook reports it; stay silent here
    sys.exit(0)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402
import _state  # noqa: E402

LINE = "agent-hub: did this session hit a pitfall the code cannot show? If so, add one line to the project CLAUDE.md."


def main():
    payload = _common.read_stdin_json()
    if _state.switched_off() or payload.get("stop_hook_active") or "agent_id" in payload or "agent_type" in payload:
        return
    session, _ = _state.spawn_ids(payload)
    if not glob.glob(os.path.join(glob.escape(_state.state_dir()), glob.escape(session) + ".*.wrote")):
        return
    if _state.claim_once(payload, "stop_note"):
        _common.emit("Stop", system_message=LINE)


if __name__ == "__main__":
    _common.utf8_stdio()
    try:
        main()
    except Exception:
        pass  # fail open: a fault here must never touch the session
    sys.exit(0)
