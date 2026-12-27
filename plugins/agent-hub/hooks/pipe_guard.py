#!/usr/bin/env python3
"""PreToolUse(Bash) hook: deny a test, lint, build or check run piped into a filter (tail, head, grep, sed, awk, ...).

`cmd | tail` exits with tail's status, so a red suite looks green. A shell segment that
`runners.is_runner` (broad) or the project's own checker scripts (check*.py, scrub_check.py, tools/check*) runs, followed
by `|` or `|&` into a filter, is denied unless `set -o pipefail` / `setopt pipefail` came earlier (also `bash -o pipefail -c`).
Asking such a script for `--help` as its first argument is not a check run. The deny reason shows the correct form. Same tokeniser as git_guard.py, so quoted text, heredoc bodies and comments never trigger it. Applies to every role. AGENT_HUB_BLOCKS=0 or plugin option
hook_blocks=off turns it off; no match or unparsable input exits 0 with no output.
"""
import json
import os
import re
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402
import _state  # noqa: E402
import git_guard  # noqa: E402
import runners  # noqa: E402
from _common import read_stdin_json  # noqa: E402

FILTERS = {"tail", "head", "grep", "egrep", "fgrep", "sed", "awk", "gawk", "less", "cut", "tee", "wc", "sort", "uniq", "cat"}
CHECK_SCRIPT = re.compile(r"(?:^|/)(?:scrub_check|check[\w.-]*)\.(?:py|sh)$")   # check.py, scrub_check.py, tools/check-ruleset.sh
PIPES = {"|", "|&"}
OPENERS = {"if", "while", "until", "for"}
CLOSERS = {"fi", "done"}
LEADS = {"then", "do", "else", "!"}


def pipelines(line):
    """The line as a list of pipelines, each a list of segments (token lists), in order. `2>&1` stays one token."""
    lex = shlex.shlex(line, posix=True, punctuation_chars=";&|(){}")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    tokens = []
    try:
        tokens.extend(lex)
    except ValueError:
        pass
    out, pipeline, seg, starts = [], [], [], []
    at, closed = 0, False
    while at < len(tokens):
        tok = tokens[at]
        at += 1
        if closed and re.match(r"[\d&]*>", tok):   # `{ ...; } 2>&1 | tail`: a redirect of the group is not a command
            if re.fullmatch(r"[\d&]*>>?", tok):
                at += 2 if at < len(tokens) and tokens[at] == "&" else 1
            continue
        closed = bool(re.fullmatch(r"[)}]+", tok))
        if tok in OPENERS and (not seg or seg[-1] in LEADS):
            starts.append(len(out))
        elif tok in CLOSERS and not seg:
            start = starts.pop() if starts else len(out)
            following = tokens[at] if at < len(tokens) else ""
            if following in PIPES or re.fullmatch(r"[)}]+", following):   # `if pytest; then :; fi | tail`: a check inside feeds the pipe
                seg = _compound_check(out[start:]) or [tok]
                continue
        if tok == "&" and seg and seg[-1].endswith(">") and at < len(tokens):
            seg[-1] += "&" + tokens[at]
            at += 1
        elif tok == "&" and at < len(tokens) and tokens[at].startswith(">"):
            seg.append("&" + tokens[at])
            at += 1
        elif tok in PIPES or re.fullmatch(r"[)}]+", tok):
            if not seg and not pipeline and out and tok not in PIPES:
                seg = list(out[-1][-1])   # `{ pytest; } | tail`: the group's last command feeds the pipe
            pipeline.append(seg)
            seg = []
        elif re.fullmatch(r"[;&|(){}]+", tok):
            pipeline.append(seg)
            out.append([s for s in pipeline if s])
            pipeline, seg = [], []
        else:
            seg.append(tok)
    pipeline.append(seg)
    out.append([s for s in pipeline if s])
    return [p for p in out if p]


def _compound_check(groups):
    """The first check command among the segments of a finished if/while/until/for, else None."""
    for pipeline in groups:
        for segment in pipeline:
            words = list(segment)
            while words and words[0] in runners.KEYWORDS:
                words.pop(0)
            if words and is_check(words):
                return words
    return None


def is_check(segment):
    if runners.is_runner(segment, 0, True):
        return True
    words = runners.unwrap(segment)
    if not words:
        return False
    name = os.path.basename(words[0])
    at = [0]
    if runners.PYTHON.fullmatch(name) or name in git_guard.SHELLS:
        at += [i for i, a in enumerate(words) if i and not a.startswith("-")][:1]
    # help only as the script's first argument: a script may ignore it anywhere later and run its checks
    return any(CHECK_SCRIPT.search(words[i]) and words[i + 1:i + 2] not in (["--help"], ["-h"]) for i in at)


def is_filter(segment):
    words = runners.unwrap(segment)
    return bool(words) and os.path.basename(words[0]) in FILTERS


def scan(text, pipefail=False, depth=0):
    """The check command that is piped into a filter (cut to 120 characters), or None."""
    if depth > 3:
        return None
    lines, substitutions = git_guard.split_lines(text)
    for inner in substitutions:
        why = scan(inner, pipefail, depth + 1)
        if why:
            return why
    for line in lines:
        for pipeline in pipelines(line):
            for at, segment in enumerate(pipeline):
                words = runners.unwrap(segment)
                if not words:
                    continue
                name, args = os.path.basename(words[0]), words[1:]
                if name in ("set", "setopt") and "pipefail" in args:
                    pipefail = "+o" not in args
                elif name in git_guard.SHELLS and "-c" in args[:-1]:
                    cut = args.index("-c")
                    why = scan(args[cut + 1], pipefail or "pipefail" in args[:cut], depth + 1)
                    if why:
                        return why
                if not pipefail and at + 1 < len(pipeline) and is_check(segment) and is_filter(pipeline[at + 1]):
                    return " ".join(words)[:120]
    return None


def deny(shown):
    reason = ("agent-hub pipe guard: `%s` is piped into a filter, so the exit code you read is the filter's and a red run "
              "looks green. Run it as `<cmd> > $TMPDIR/run.log 2>&1; echo \"exit $?\"`, then read the log (tail or grep "
              "the file). `$?` after a pipe is the last command's and the per-stage status is `${PIPESTATUS[0]}` in bash, `$pipestatus[1]` in zsh; `set -o pipefail` earlier in "
              "the same command also allows a pipe." % shown)
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}, ensure_ascii=False)


def main():
    if _state.blocks_off():
        return 0
    data = read_stdin_json()
    tool_input = data.get("tool_input")
    cmd = tool_input.get("command") if isinstance(tool_input, dict) else ""
    if not isinstance(cmd, str) or not cmd:
        return 0
    try:
        shown = scan(cmd)
    except Exception:
        return 0
    if shown:
        sys.stdout.write(deny(shown) + "\n")
    return 0


if __name__ == "__main__":
    _common.utf8_stdio()
    sys.exit(main())
