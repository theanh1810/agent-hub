#!/usr/bin/env python3
"""UserPromptSubmit hook: turn the user's own approval message into a one-shot marker for env_guard.py.

UserPromptSubmit fires for text the user typed, and also for a background agent's report, another session's message and a
scheduled prompt; the payload names no source. So an approval must be the whole prompt: a report or message that quotes
one never counts, a prompt inside an agent (agent_id) is ignored, and env_guard.py denies an agent's call that would
submit one. A headless session (`claude -p` or the SDK: CLAUDE_CODE_ENTRYPOINT starts with `sdk`) approves nothing, since
an agent can start one: a prompt that would approve there gets a systemMessage saying so, any other prompt none.
A prompt of approval lines only, each `ok <code>`, `dong y <code>`, its accented Vietnamese form or `/env-ok <code>`
(case-insensitive, code = 8 hex chars shown by the guard's deny; an affirmation word such as `yes,` may precede it, blank
space and blank lines are allowed), writes `<state dir>/env-ok-<sha256 of the stored command>` for each code whose
`<state dir>/pending/<code>` file is fresh and deletes that file, then prints a systemMessage (shown to the user) naming the
commands it approved. When a line of a prompt with other text starts with such a phrase and its code is pending, the
systemMessage says why nothing was approved. Anything else is silent; any error exits 0 with no output.
`approve batch <sha>` records the user's Approve of a review batch (scripts/batch.py) in the repository at the payload cwd
when the sha is its HEAD, else in the one repository where a refused `agent-hub batch close` left a request for that sha.
A request only locates the repository: its HEAD must still be that commit, and the systemMessage names the repository. The
sha is the HEAD in full, or a prefix of 7 or more characters that no other object of the repository shares; anything else
is refused with a systemMessage. It is recorded with AGENT_HUB_BLOCKS=0 too, because git_guard.py asks for it either way.
`ch\u1ed1t done <code>` and `ch\u1ed1t \u0111\u00f3ng <code>` (or unaccented) as the whole prompt confirm a feature's done items or close
it (scripts/feature.py), under the same rules: not from an agent or a headless session, and with AGENT_HUB_BLOCKS=0 too.
Limit: same-uid trust. This stops accidents and casual forging, not a determined attacker on the same account, who can
set CLAUDE_CODE_ENTRYPOINT.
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

CODE_PHRASE = r"(?:/env-ok|ok|dong[ \t]+y|\u0111\u1ed3ng[ \t]+\u00fd)[ \t]+([0-9a-f]{8})\b"
APPROVAL = re.compile(
    r"^[ \t]*(?:(?:v\u00e2ng|d\u1ea1|\u1eeb|yes|yeah|please)[ \t]*[,.!:-]?[ \t]*)?" + CODE_PHRASE, re.I | re.M)
LINE_END = re.compile(r"[ \t]*[.!]?\s*")
BATCH_APPROVAL = re.compile(r"\s*approve[ \t]+batch\b[ \t]*(\S*)\s*", re.I)
SHA_PREFIX = re.compile(r"[0-9a-f]{7,64}")
CONFIRM_PHRASE = r"ch(?:\u1ed1|o)t[ \t]+(done|\u0111\u00f3ng|dong)[ \t]+([0-9a-f]{8})\b"
CONFIRMATION = re.compile(r"\s*" + CONFIRM_PHRASE + r"[ \t]*[.!]?\s*", re.I)
CONFIRM_LINE = re.compile(r"^[ \t]*" + CONFIRM_PHRASE, re.I | re.M)
TTL_S = 30 * 60
HEADLESS_REFUSAL = ("Nothing was approved: a session run by `claude -p` or the SDK cannot approve. "
                    "Type the same message in an interactive Claude Code session.")


def quoted_codes(prompt):
    """The codes of every line that starts with an approval phrase, whatever else the prompt holds."""
    return list(dict.fromkeys(code.lower() for code in APPROVAL.findall(unicodedata.normalize("NFC", prompt))))


def only_approvals(prompt):
    """True when the prompt is approval lines and blank lines, and at least one approval."""
    lines = [line for line in unicodedata.normalize("NFC", prompt).splitlines() if line.strip()]
    matches = [APPROVAL.match(line) for line in lines]
    return bool(lines) and all(m and LINE_END.fullmatch(line, m.end()) for m, line in zip(matches, lines))


def pending_path(code):
    return os.path.join(_state.state_dir(), "pending", code)


def pending_command(code):
    """The command waiting under code, or None; an expired one is deleted."""
    path = pending_path(code)
    try:
        if time.time() - os.stat(path).st_mtime > TTL_S:
            os.unlink(path)
            return None
        with open(path, encoding="utf-8") as fh:
            return " ".join(fh.read().split())
    except OSError:
        return None


def approve(waiting):
    """Turn each pending code of {code: command} into its one-shot marker; return the message for the user."""
    for code, cmd in waiting.items():
        os.unlink(pending_path(code))
        digest = hashlib.sha256(cmd.encode("utf-8")).hexdigest()
        with open(os.path.join(_state.state_dir(), "env-ok-" + digest), "w", encoding="utf-8") as fh:
            fh.write(code)
    return "\n".join("Environment change approved once: %s." % cmd[:200] for cmd in waiting.values())


def refusal(waiting):
    """The message for the user when approval lines came with other text."""
    return "\n".join(["Nothing was approved: an approval counts only when it is the whole message, and this one holds other text."]
                     + ["To allow `%s` once, send a message holding only: ok %s" % (cmd[:200], code) for code, cmd in waiting.items()])


def requested_repo(batch, sha, cwd, here):
    """(repository, its git folder, request files) of the one pending request for sha; BatchError when there is not exactly one."""
    requests = batch.requests_for(sha)
    if not requests:
        if here:
            raise batch.BatchError("`%s` is not the present HEAD of %s, and no `agent-hub batch close` asked for it; to approve "
                                   "that HEAD type: approve batch %s" % (sha, cwd, here[:12]))
        raise batch.BatchError("no `agent-hub batch close` asked for an Approve of `%s`; run it in the repository first" % sha)
    folders = {}
    for path, repo, head in requests:
        if batch.head_of(repo) != head:
            raise batch.BatchError("HEAD of %s moved since `agent-hub batch close` asked for %s; run it there again" % (repo, head[:12]))
        folders.setdefault(batch.record_folder(repo), []).append((path, repo))
    if len(folders) > 1:
        raise batch.BatchError("more than one repository waits at `%s`: %s; type it in a session opened in the one you mean"
                               % (sha, ", ".join(found[0][1] for found in folders.values())))
    (folder, found), = folders.items()
    return found[0][1], folder.parent, [path for path, _ in found]


def approve_batch(sha, cwd):
    """Record the Approve when sha names the present HEAD of the repository at cwd, or of the one whose `batch close`
    asked for it; return the message for the user."""
    sys.path.insert(0, str(_common.plugin_root() / "scripts"))
    import batch
    try:
        if not SHA_PREFIX.fullmatch(sha):
            raise batch.BatchError("`%s` is not a commit sha of 7 or more characters" % sha[:64])
        try:
            here = batch.head_of(cwd) if isinstance(cwd, str) and cwd else ""
        except batch.BatchError:
            here = ""
        repo, name, spent = cwd, cwd, []
        if not here.startswith(sha):
            repo, git_folder, spent = requested_repo(batch, sha, cwd, here)
            name = "%s (git folder %s)" % (repo, git_folder)   # a `.git` file can point a harmless name at another repository
        head = batch.head_of(repo)
        if batch.git(repo, "rev-parse", "--disambiguate=" + sha).split() != [head]:
            raise batch.BatchError("`%s` names more than one object of %s; type: approve batch %s" % (sha, repo, head))
        batch.write_record(batch.record_folder(repo) / ("approve-" + head), head)
        for path in spent:
            path.unlink(missing_ok=True)
    except (batch.BatchError, OSError) as err:
        return "Batch approval not recorded: %s" % err
    return "Batch approved at %s in %s." % (head[:12], name)


def headless():
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")


def confirm_kind(word):
    return "done" if word.lower() == "done" else "close"


def confirm_feature(prompt):
    """Act on a `ch\u1ed1t done` or `ch\u1ed1t \u0111\u00f3ng` phrase whose code waits; return the message for the user, or None."""
    text = unicodedata.normalize("NFC", prompt)
    named = [(confirm_kind(word), code.lower()) for word, code in CONFIRM_LINE.findall(text)]
    if not named:
        return None
    try:
        sys.path.insert(0, str(_common.plugin_root() / "scripts"))
        import feature
        waiting = [(kind, code) for kind, code in named
                   if (feature.confirm_folder() / "pending" / ("%s-%s.json" % (kind, code))).is_file()]
        if not waiting:
            return None
        if not CONFIRMATION.fullmatch(text):
            return ("Nothing was confirmed: a confirmation counts only when it is the whole message, and this one holds "
                    "other text. Send the phrase and its code alone.")
        if headless():
            return HEADLESS_REFUSAL
        return feature.confirmed_by_user(*waiting[0])
    except Exception as err:   # the user typed a confirmation: say that it was not stored
        return "Nothing was confirmed: %s: %s" % (type(err).__name__, err)


def approve_codes(prompt):
    """Act on the pending codes a prompt names; return the message for the user, or None."""
    waiting = {code: cmd for code in quoted_codes(prompt) if (cmd := pending_command(code)) is not None}
    if not waiting:
        return None
    if headless():
        return HEADLESS_REFUSAL if only_approvals(prompt) else None
    return (approve if only_approvals(prompt) else refusal)(waiting)


def main():
    try:
        data = read_stdin_json()
        prompt = data.get("prompt")
        if not isinstance(prompt, str) or "agent_id" in data:
            return 0
        batch_approval = BATCH_APPROVAL.fullmatch(prompt)
        if batch_approval:
            message = HEADLESS_REFUSAL if headless() else approve_batch(batch_approval.group(1).lower(), data.get("cwd"))
        else:
            message = confirm_feature(prompt) or (None if _state.blocks_off() else approve_codes(prompt))
        if message:
            sys.stdout.write(_common.envelope("UserPromptSubmit", system_message=message) + "\n")
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    _common.utf8_stdio()
    sys.exit(main())
