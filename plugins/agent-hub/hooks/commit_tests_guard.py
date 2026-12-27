#!/usr/bin/env python3
"""PreToolUse(Bash) hook: refuse an agent's `git commit` when the working tree or the index weakens the tests of HEAD.

Runs scripts/test-integrity.py --base HEAD, with and without --index, in the repo the commit targets (`cd`, `git -C`,
`bash -c`). A deleted or skipped test, or a file with fewer tests or assertions, denies the commit unless `agent-hub
freeze release` recorded the user's words for that version of the file in `<repo>/.cm-tmp/<id>/released-words.txt`.
The check reads the tree before the command runs, so a call may run only `cd`, `git add`, read-only git and the shell
commands of READ_ONLY_SHELL, none redirected to a file, before its commit. The main thread (no agent_type) is left alone.
A fault in the check allows the commit and says so. AGENT_HUB_BLOCKS=0 or plugin option hook_blocks=off turns it off.
"""
import glob
import json
import os
import re
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402
import _state  # noqa: E402
import git_guard  # noqa: E402
import runners  # noqa: E402

WEAKENED = re.compile(r"^(?:deleted|fewer tests|fewer assertions|new skip marker): (.+?)(?: \(\d+ -> \d+\))?$")
CHECK_TIMEOUT_S = 20
RELEASE = re.compile(r"^## ([0-9a-f]{40,64}|-) (.+)$")
# a heredoc with a quoted tag is literal text: a backtick or $( ) in a commit message runs nothing
LITERAL_HEREDOC = re.compile(r"<<-?[ \t]*(['\"])(\w+)\1([^\n]*)(?:\n(?![ \t]*\2[ \t]*(?:\n|$))[^\n]*)*\n[ \t]*\2[ \t]*(?=\n|$)")
HARMLESS_REDIRECT = re.compile(r"\d*>&[\d-]|(?:&|\d*)>>?[ \t]*/dev/null(?![\w/.])")
READ_ONLY_SHELL = {"echo", "printf", "cat", "true", "test", "[", "ls", "pwd", "head", "tail", "grep", "wc", "set", "export", "exit"}
READ_ONLY_GIT = {"status", "diff", "log", "show", "rev-parse", "ls-files"}
CLOSERS = {"fi", "done", "esac"}


def closing(line, start, opener):
    """The index of the `)` or backtick that ends the substitution starting at `start`."""
    if opener == "`":
        end = line.find("`", start)
        return len(line) if end < 0 else end
    depth = 1
    for i in range(start, len(line)):
        depth += (line[i] == "(") - (line[i] == ")")
        if not depth:
            return i
    return len(line)


def commands(text, depth=0):
    """(text, writes a file) of each simple command, in the order they run: a substitution before the command holding it.
    ("(", None) and (")", None) mark where a subshell or substitution starts and ends."""
    out = []
    for line in git_guard.split_lines(text)[0] if depth <= 3 else []:
        line = HARMLESS_REDIRECT.sub(" ", line)
        current, quote, writes, i = [], None, False, 0

        def end_command():
            nonlocal current, writes
            if "".join(current).strip() or writes:
                out.append(("".join(current), writes))
            current, writes = [], False

        while i < len(line):
            char, step = line[i], 1
            if quote != "'" and char == "\\":
                step = 2
            elif quote != "'" and (char == "`" or (line.startswith(("$(", "<("), i) and not line.startswith("$((", i))):
                start = i + (1 if char == "`" else 2)
                stop = closing(line, start, char)
                out += [("(", None), *commands(line[start:stop], depth + 1)]
                if stop < len(line):   # a substitution left open ends at a later `)`
                    out.append((")", None))
                current.append("_")
                i = stop + 1
                continue
            elif quote:
                quote = None if char == quote else quote
            elif char in "'\"":
                quote = char
            elif line.startswith("${", i):
                stop = line.find("}", i)
                step = 1 if stop < 0 else stop + 1 - i
            elif char in ";&|()\n" or (char in "{}" and line[i - 1:i] in ("", " ", ";") and line[i + 1:i + 2] in ("", " ", ";")):
                end_command()
                if char in "()":
                    out.append((char, None))
                i += 1
                continue
            elif char == ">":
                writes = True
            current.append(line[i:i + step])
            i += step
        end_command()
    return out


def events(text, cwd, depth=0):
    """("commit", folder) for each `git commit`, ("other", command) for each command that may change files before one."""
    out, outer = [], []
    for command, writes in commands(text):
        if writes is None:   # a `cd` inside a subshell ends with it
            if command == "(":
                outer.append(cwd)
            elif outer:
                cwd = outer.pop()
            continue
        try:
            words = shlex.split(command)
        except ValueError:
            words = command.split()
        words = runners.unwrap(words)
        if words[:1] == ["rtk"]:
            words = words[1:]
        name, args = os.path.basename(words[0]) if words else "", words[1:]
        allowed = not words or name == "cd" or name in READ_ONLY_SHELL or name in CLOSERS
        flag = next((i for i, a in enumerate(args) if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", a)), None)
        if name == "cd" and args:
            cwd = os.path.join(cwd, os.path.expanduser(args[-1]))
        elif name in git_guard.SHELLS and flag is not None and flag + 1 < len(args) and depth <= 3:
            out += events(args[flag + 1], cwd, depth + 1)
            allowed = True
        elif name == "git":
            where, i = cwd, 0
            while i < len(args) and args[i].startswith("-"):
                if args[i] == "-C" and i + 1 < len(args):
                    where = os.path.join(where, args[i + 1])
                i += 2 if args[i] in git_guard.GOPT_ARG else 1
            sub, rest = args[i:i + 1], args[i + 1:]
            if sub == ["commit"]:   # its own redirect (`> log`) is not a change made before it
                out.append(("commit", where))
                continue
            allowed = (sub == ["add"] or (sub == ["branch"] and rest == ["--show-current"])
                       or (bool(sub) and sub[0] in READ_ONLY_GIT and not any(a.startswith("--output") for a in rest)))
        if writes or not allowed:
            out.append(("other", command.strip()))
    return out


def git(repo, *args):
    return subprocess.run(["git", "--literal-pathspecs", *args], cwd=repo, capture_output=True, text=True, timeout=CHECK_TIMEOUT_S)


def released(repo):
    """The paths whose version in HEAD is the one `agent-hub freeze release` recorded the user's words for."""
    out = set()
    for record in glob.glob(os.path.join(glob.escape(repo), ".cm-tmp", "*", "released-words.txt")):
        with open(record, encoding="utf-8", errors="replace") as fh:
            for match in filter(None, (RELEASE.match(line.rstrip("\n")) for line in fh)):
                blob, path = match.groups()
                head = git(repo, "rev-parse", "-q", "--verify", "HEAD:" + path)
                if blob == (head.stdout.strip() if head.returncode == 0 else "-"):
                    out.add(path)
    return out


def integrity(repo, *extra):
    """(path, line) for each weakening test-integrity reports. RuntimeError when the check itself fails."""
    script = str(_common.plugin_root() / "scripts" / "test-integrity.py")
    run = subprocess.run([sys.executable, script, "--base", "HEAD", "--root", repo, *extra], capture_output=True, text=True,
                         timeout=CHECK_TIMEOUT_S)
    lines = run.stdout.splitlines()
    if run.returncode == 0:
        return []
    if run.returncode != 1 or not lines or not lines[-1].endswith("problem(s)"):
        raise RuntimeError("test-integrity exit %d" % run.returncode)
    return [(m.group(1), line) for line in lines for m in [WEAKENED.match(line)] if m]


def weakened(repo):
    """The lines that block a commit in this repo: the working tree's, then those only the index has, marked (staged)."""
    found = integrity(repo)
    seen = {line for _, line in found}
    found += [(path, line + " (staged)") for path, line in integrity(repo, "--index") if line not in seen]
    free = released(repo) if found else set()
    return [line for path, line in found if path not in free]


def deny_reason(repo, problems):
    staged = [p for p in problems if p.endswith(" (staged)")]
    advice, stage = "Restore them, or", ""
    if len(staged) == len(problems):
        advice = ("The working tree is fine; only the index is behind: `git add` the file, or the new file that replaces it, "
                  "in an earlier call, then commit. Otherwise")
    elif staged:
        stage = " A (staged) line is in the index: `git add` the restored file in an earlier call, then commit."
    return ("agent-hub test guard: this commit weakens the tests of %s:\n%s\n%s return needs_user_input, "
            "reason test_change, naming each file and why.%s Only after the user's words does the main thread run "
            "`agent-hub freeze release <id> --words <file> <paths> --root %s` (`not frozen` in its output is expected "
            "for a file never frozen; the words are still recorded)." % (repo, "\n".join(problems), advice, stage, repo))


def check(command, cwd):
    """The deny reason, or None."""
    found = events(LITERAL_HEREDOC.sub(r"\3", command), cwd)
    commits = [i for i, (kind, _) in enumerate(found) if kind == "commit"]
    repos, missing = [], []
    for i in commits:
        folder = found[i][1]
        if not os.path.isdir(folder):
            missing.append(folder)
            continue
        top = git(folder, "rev-parse", "--show-toplevel")
        if top.returncode == 0 and git(folder, "rev-parse", "--verify", "-q", "HEAD").returncode == 0:
            repos.append(top.stdout.strip())
    early = [value for kind, value in found[:commits[-1]] if kind == "other"] if repos else []
    if early:
        return ("agent-hub test guard: `%s` runs before the commit in the same call, so the tests cannot be checked: "
                "run it in an earlier call, then commit alone." % early[0])
    for repo in dict.fromkeys(repos):
        problems = weakened(repo)
        if problems:
            return deny_reason(repo, problems)
    if missing:
        raise RuntimeError("commit folder not found: %s" % ", ".join(missing))
    return None


def main():
    _common.utf8_stdio()
    if _state.blocks_off():
        return 0
    data = _common.read_stdin_json()
    tool_input = data.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else ""
    if _state.agent_role(data) == _state.MAIN_AGENT or not isinstance(command, str) or "commit" not in command:
        return 0
    try:
        reason = check(command, data.get("cwd") or os.getcwd())
    except Exception as exc:
        _common.emit("PreToolUse", system_message="agent-hub test guard: tests not checked before this commit (%s)" % exc)
        return 0
    if reason:
        sys.stdout.write(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }}, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
