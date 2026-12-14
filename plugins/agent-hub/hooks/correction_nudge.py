#!/usr/bin/env python3
"""UserPromptSubmit hook: when the user's prompt reads as a correction or complaint, nudge main to restate the ask first.

Never blocks: exit 0 always, output is additionalContext only. Skipped for prompts under 3 words, slash commands and
prompts starting with `<` (task notifications, pasted tags). At most one nudge per 3 minutes per session (state in the
agent-hub state dir). AGENT_HUB_NUDGE=0 turns it off; AGENT_HUB_NUDGE_NOW overrides the clock (tests). Fails open.
"""
import os
import re
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402
import _state  # noqa: E402

# Vietnamese forms are \u escapes (source stays ASCII); each has an accented and an unaccented spelling.
COMPLAINT = re.compile(
    r"\b(?:(?:you'?re|you are|that'?s|that is|this is|it'?s|it is) wrong|wrong again|got it wrong|you got .{0,40} wrong|not what i (?:asked|said|meant)|i (?:said|told you|asked)|that'?s not|you (?:misunderstood|ignored|didn'?t))\b"
    r"|\b(?:sai|kh\u00f4ng \u0111\u00fang|khong dung|kh\u00f4ng ph\u1ea3i l\u00e0|khong phai la|hi\u1ec3u sai|hieu sai"
    r"|t\u00f4i \u0111\u00e3 n\u00f3i|toi da noi|\u0111\u00e3 b\u1ea3o|da bao|sao l\u1ea1i|sao lai"
    r"|l\u1ea1i (?:sai|l\u1ed7i|b\u1ecb)|lai (?:sai|loi|bi)|v\u1eabn (?:l\u1ed7i|sai)|van (?:loi|sai)"
    r"|kh\u00f4ng ch\u1ea1y \u0111\u00fang|khong chay dung|ch\u1ea1y sai|chay sai|lan man"
    r"|kh\u00f4ng tu\u00e2n th\u1ee7|khong tuan thu)\b", re.I)
NUDGE = ("The user is correcting or complaining. Before any tool call, restate in 1-2 short lines in the reply language "
         "what you understood they want and what you got wrong; if the ask is ambiguous, ask once (AskUserQuestion) instead of acting.")
MIN_WORDS = 3
DEBOUNCE_S = 180


def looks_like_complaint(prompt):
    text = unicodedata.normalize("NFC", prompt).strip()
    if len(text.split()) < MIN_WORDS or text[0] in "/<":
        return False
    return COMPLAINT.search(text) is not None


def debounced(session, now):
    """True when this session was nudged under DEBOUNCE_S ago; otherwise records `now` and returns False."""
    path = os.path.join(_state.state_dir(), "nudge-%s" % session)
    try:
        with open(path, encoding="utf-8") as fh:
            if now - float(fh.read()) < DEBOUNCE_S:
                return True
    except (OSError, ValueError):
        pass
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(repr(now))
    return False


def main():
    try:
        if os.environ.get("AGENT_HUB_NUDGE", "").strip() == "0":
            return 0
        payload = _common.read_stdin_json()
        prompt = payload.get("prompt")
        session = payload.get("session_id")
        if not isinstance(prompt, str) or not isinstance(session, str) or not _state.SAFE_ID.fullmatch(session):
            return 0
        if looks_like_complaint(prompt) and not debounced(session, float(os.environ.get("AGENT_HUB_NUDGE_NOW") or time.time())):
            _common.emit("UserPromptSubmit", NUDGE)
    except Exception as exc:
        sys.stderr.write("agent-hub correction_nudge: %s\n" % exc)
    return 0


if __name__ == "__main__":
    _common.utf8_stdio()
    sys.exit(main())
