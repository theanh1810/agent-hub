#!/usr/bin/env python3
"""feature_note.py (SessionStart, main thread): one line per feature of the workspace that is merged and not closed, naming what
`agent-hub feature close` still asks for. Shown to the user and to the model; nothing is printed when there is none. A feature
whose merge is unknown is left to `agent-hub feature status`. It always exits 0 and fails open.
"""
import os
import sys
from pathlib import Path

if sys.version_info < (3, 11):  # the doctor hook reports it; stay silent here
    sys.exit(0)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, str(Path(__file__).resolve().parent.parent / "scripts"))
import _common  # noqa: E402

MAX_LINES = 10


def main():
    cwd = _common.read_stdin_json().get("cwd") or os.getcwd()
    import plan_paths
    root = plan_paths.artifact_root(cwd)
    if root == plan_paths.UNDECIDED or not os.path.isdir(os.path.join(root, ".agent-hub", "docs")):
        return
    import feature
    merged = [line for line in feature.status_lines(root) if line.partition(": ")[2].startswith("merged")]
    if not merged:
        return
    lines = ["agent-hub: not closed yet, %s" % line for line in merged[:MAX_LINES]]
    if len(merged) > MAX_LINES:
        lines.append("agent-hub: %d more (`agent-hub feature status`)" % (len(merged) - MAX_LINES))
    text = "\n".join(lines)
    _common.emit("SessionStart", context=text, system_message=text)


if __name__ == "__main__":
    _common.utf8_stdio()
    try:
        main()
    except Exception:
        pass  # fail open: a fault here must never touch the session
    sys.exit(0)
