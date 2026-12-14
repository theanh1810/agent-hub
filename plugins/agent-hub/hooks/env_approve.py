#!/usr/bin/env python3
"""UserPromptSubmit hook: turn the user's own approval message into a one-shot marker for env_guard.py.

UserPromptSubmit fires only for text the user typed, never for an agent's tool call. A prompt holding `ok <code>`,
`dong y <code>`, its accented Vietnamese form or `/env-ok <code>` (case-insensitive, code = 8 hex chars shown by the guard's deny)
whose `<state dir>/pending/<code>` file is fresh writes `<state dir>/env-ok-<sha256 of the stored command>` and deletes
the pending file, then prints a systemMessage (shown to the user) naming the command it approved. The phrase counts only
at the start of the prompt or of a line (an affirmation word such as `yes,` may precede it), so `do not ok <code>` and
`khong, dung ok <code>` approve nothing. Anything else is silent; any error exits 0 with no output.
Limit: same-uid trust. This stops accidents and casual forging, not a determined attacker on the same account.
"""
import hashlib
import os
import re
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402
import _state  # noqa: E402
from _common import read_stdin_json  # noqa: E402

APPROVAL = re.compile(
    r"^[ \t]*(?:(?:v\u00e2ng|d\u1ea1|\u1eeb|yes|yeah|please)[ \t]*[,.!:-]?[ \t]*)?"
    r"(?:/env-ok|ok|dong[ \t]+y|\u0111\u1ed3ng[ \t]+\u00fd)[ \t]+([0-9a-f]{8})\b", re.I | re.M)
TTL_S = 30 * 60


def approve(prompt):
    """Write a marker for each fresh pending code in the prompt; return the commands approved."""
    approved = []
    folder = os.path.join(_state.state_dir(), "pending")
    for code in APPROVAL.findall(unicodedata.normalize("NFC", prompt)):
        path = os.path.join(folder, code.lower())
        try:
            if time.time() - os.stat(path).st_mtime > TTL_S:
                os.unlink(path)
                continue
            with open(path, encoding="utf-8") as fh:
                cmd = fh.read()
            os.unlink(path)
        except OSError:
            continue
        digest = hashlib.sha256(" ".join(cmd.split()).encode("utf-8")).hexdigest()
        with open(os.path.join(_state.state_dir(), "env-ok-" + digest), "w", encoding="utf-8") as fh:
            fh.write(code.lower())
        approved.append(" ".join(cmd.split()))
    return approved


def main():
    try:
        if _state.blocks_off():
            return 0
        prompt = read_stdin_json().get("prompt")
        if isinstance(prompt, str) and prompt:
            for cmd in approve(prompt):
                sys.stdout.write(_common.envelope("UserPromptSubmit", system_message="Environment change approved once: %s." % cmd[:200]) + "\n")
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    _common.utf8_stdio()
    sys.exit(main())
