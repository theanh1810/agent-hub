#!/usr/bin/env python3
"""PreToolUse(Bash) hook: ask before a destructive git command (port of git-guard.sh), refuse an agent's plain `git worktree add`.

The command is tokenised with shlex, so quoted text, heredoc bodies and commit
messages never trigger it. A destructive match returns permissionDecision "ask" with a reason; `git worktree add`
from an agent returns "deny" and names `agent-hub worktree`, in the user's own session it passes; no match or
unparsable input exits 0 with no output.
"""
import importlib.util
import json
import os
import re
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402
import _state  # noqa: E402
from _common import read_stdin_json  # noqa: E402

SEP = {";", "&&", "||", "|", "&", "|&", "(", ")", "{", "}", "\n"}
WRAP = {"sudo", "env", "command", "exec", "time", "nohup", "xargs"}
SHELLS = {"bash", "sh", "zsh", "dash"}
GOPT_ARG = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!"}   # a command may follow one directly
# "$(cat <<'TAG' ... TAG )": a quoted tag makes the body plain data; as a message it becomes one inert word
CAT_HEREDOC = re.compile(r"""\$\(\s*cat\s+<<-?\s*(['"])(\w+)\1[ \t]*\n(?:(?![ \t]*\2[ \t]*\n).*\n)*?[ \t]*\2[ \t]*\n\s*\)""")
# the command so far ends in the opening quote of a message option; any other quoted word may be run as code
MESSAGE_VALUE = re.compile(r"""(?<!\S)(?:-[A-Za-z]*m|-[bdnt]|--(?:message|body|title|notes|description))(?:\s+|=)?"$""")
SLOTS_RUN = importlib.util.find_spec("fcntl") is not None   # `agent-hub worktree` needs it, so not on Windows
WORKTREE_ADD = ("plain git worktree add is refused: it skips the limit of 3 worktrees per repo and their cleanup. "
                "Use `agent-hub worktree new <branch> [--repo PATH]` (it prints the worktree path), "
                "`agent-hub worktree release [slot]` when the branch is merged, `agent-hub worktree list` to see them")

def split_lines(text, inert=None):
    """Split on unquoted newlines; drop heredoc bodies and unquoted # comments; collect $( ) and backtick bodies.
    Returns (lines, subs). Quote state carries across newlines, so a quoted "<<X" never swallows later lines.
    A match of the `inert` pattern becomes one word when it is the quoted message of git commit/tag, gh or glab;
    left out, a reader of commit messages still gets the text."""
    lines, subs = [], []
    cur, q, i, n = [], None, 0, len(text)
    tag, pending = None, []
    def flush():
        nonlocal cur, tag, pending
        line = "".join(cur); cur = []
        lines.append(line)
        if pending:
            tag, pending = pending[0], []
    while i < n:
        c = text[i]
        if tag is not None and not cur and q is None:
            j = text.find("\n", i)
            j = n if j < 0 else j
            if text[i:j].strip() == tag:
                tag = None
            i = j + 1
            continue
        m = inert.match(text, i) if inert and q == '"' else None
        if m and takes_message("".join(cur)):
            cur.append("$_"); i = m.end()
            continue
        if q == "'":
            cur.append(c)
            if c == "'":
                q = None
        elif c == "\\" and i + 1 < n:
            cur.append(c + text[i + 1]); i += 2; continue
        elif q == '"' and c == '"':
            q = None; cur.append(c)
        elif q is None and c in "'\"":
            q = c; cur.append(c)
        elif q is None and c == "#" and (not cur or cur[-1] in " \t;&|("):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        elif c == "\n" and q is None:
            flush()
        elif q is None and text.startswith("<<", i) and not text.startswith("<<<", i) and re.match(r"<<-?\s*['\"]?\w+", text[i:]):
            m = re.match(r"<<-?\s*['\"]?(\w+)['\"]?", text[i:])
            pending.append(m.group(1)); cur.append(m.group(0)); i += len(m.group(0)); continue
        else:
            cur.append(c)
            if c == "$" and i + 1 < n and text[i + 1] == "(":
                d, j = 1, i + 2
                while j < n and d:
                    d += (text[j] == "(") - (text[j] == ")")
                    j += 1
                subs.append(text[i + 2:j - 1])
            elif c == "`":
                j = text.find("`", i + 1)
                if j > 0:
                    subs.append(text[i + 1:j])
        i += 1
    flush()
    return lines, subs

def segments(line):
    lex = shlex.shlex(line, posix=True, punctuation_chars=";&|(){}")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    seg, segs = [], []
    try:
        for t in lex:
            if t in SEP or re.fullmatch(r"[;&|(){}]+", t):
                segs.append(seg); seg = []
            else:
                seg.append(t)
    except ValueError:
        pass
    segs.append(seg)
    return [s for s in segs if s]

def subcommand_index(args):
    """Index of the subcommand in the tokens after `git`, past the global options."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in GOPT_ARG else 1
    return i

def check(args):
    """args: tokens after `git`. Returns a reason or None."""
    i = subcommand_index(args)
    if i >= len(args):
        return None
    sub, rest = args[i], args[i + 1:]
    flags = [a for a in rest if a.startswith("-")]
    short = "".join(a[1:] for a in flags if not a.startswith("--"))
    if SLOTS_RUN and sub == "worktree" and rest[:1] == ["add"]:
        return WORKTREE_ADD
    if sub == "push" and (any(a == "--force" or a.startswith("--force-with-lease") for a in flags)
                          or "f" in short or any(a.startswith("+") for a in rest)):
        return "force push rewrites shared history"
    if sub == "reset" and "--hard" in flags:
        return "reset --hard discards uncommitted work"
    if sub == "clean" and ("--force" in flags or "f" in short):
        return "clean -f deletes untracked files for good"
    if sub == "branch" and ("D" in short or (("--force" in flags or "f" in short)
                                              and ("--delete" in flags or "d" in short))):
        return "branch -D deletes a branch even when unmerged"
    if sub == "checkout" and "." in rest:
        return "checkout . discards all working-tree changes"
    if sub == "restore" and "." in rest:
        staged = "--staged" in flags or "S" in short
        worktree = "--worktree" in flags or "W" in short
        if not staged or worktree:
            return "restore . discards all working-tree changes"
    return None

SUDO_ARG = {"-u", "-g", "-h", "-p", "-r", "-t", "-U", "-C", "-D", "-R"}

def program_index(seg):
    """Index of the program word of a segment, past assignments, wrappers, shell keywords and their options."""
    j = 0
    while j < len(seg):
        t = seg[j]
        if re.fullmatch(r"\w+=.*", t) or t in WRAP or t in KEYWORDS:
            j += 1
        elif t.startswith("-") and j > 0:
            j += 2 if (seg[0] == "sudo" or seg[j - 1] == "sudo" or seg[j - 1].startswith("-")) and t in SUDO_ARG else 1
        else:
            break
    return j

def takes_message(before):
    """True when the quote that ends `before` opens the message of git commit/tag or of a gh or glab command."""
    if not MESSAGE_VALUE.search(before):
        return False
    segs = segments(before[:-1].replace("\\\n", " "))
    if not segs:
        return False
    seg = segs[-1]
    j = program_index(seg)
    if j >= len(seg):
        return False
    prog, rest = os.path.basename(seg[j]), seg[j + 1:]
    if prog in ("gh", "glab"):
        return True
    i = subcommand_index(rest)
    return prog == "git" and rest[i:i + 1] in (["commit"], ["tag"])

def scan(text, depth=0):
    """Yields the reason of every guarded command in text."""
    if depth > 3:
        return
    lines, subs = split_lines(text, inert=CAT_HEREDOC)
    for sub in subs:
        yield from scan(sub, depth + 1)
    for line in lines:
        for seg in segments(line):
            j = program_index(seg)
            if j >= len(seg):
                continue
            prog = os.path.basename(seg[j])
            rest = seg[j + 1:]
            if prog == "git":
                why = check(rest)
                if why:
                    yield why
            elif prog in SHELLS:
                k = next((x for x, a in enumerate(rest) if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", a)), None)
                if k is not None and k + 1 < len(rest):
                    yield from scan(rest[k + 1], depth + 1)
            elif prog == "eval":
                yield from scan(" ".join(rest), depth + 1)


def envelope(decision, reason):
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": "agent-hub git guard: %s." % reason,
    }}, ensure_ascii=False)


def main():
    data = read_stdin_json()
    tool_input = data.get("tool_input")
    cmd = tool_input.get("command") if isinstance(tool_input, dict) else ""
    if not isinstance(cmd, str) or not cmd:
        return 0
    try:
        whys = list(scan(cmd))
    except Exception:
        return 0
    if _state.agent_role(data) == _state.MAIN_AGENT:   # only agents are refused
        whys = [why for why in whys if why != WORKTREE_ADD]
    if WORKTREE_ADD in whys:   # a refusal outranks a question about another part of the command
        sys.stdout.write(envelope("deny", WORKTREE_ADD) + "\n")
    elif whys:
        sys.stdout.write(envelope("ask", whys[0] + ". Approve only if you meant to do this") + "\n")
    return 0


if __name__ == "__main__":
    _common.utf8_stdio()
    sys.exit(main())
