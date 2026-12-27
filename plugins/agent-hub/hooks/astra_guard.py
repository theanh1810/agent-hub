#!/usr/bin/env python3
"""PreToolUse hook (Bash, Edit, Write, MultiEdit): fence the agents named astra-* (offloaded to the 9router proxy).

Every agent type (the main thread has none) is refused `freeze release` and a write of a release record of freeze.py
(`released-words.txt`, `.cm-tmp/<id>/stores.txt`). Also two rows for other roles: implement and devops may not write a path listed in `.cm-tmp/*/frozen-tests.txt`
(`agent-hub freeze`; a missing or unreadable list allows), looked up under the cwd and under every folder at or above a
path the call names, so a list in the edited file's repo or worktree counts from a session opened above it. The
reviewer writes only under .cm-tmp/ and its review artifacts (refs/artifact-layout.md).
AGENT_HUB_BLOCKS=0 turns these rows off.

The astra rows act only when the hook input's `agent_type` is `astra-*` or `<plugin>:astra-*`. For an astra agent they deny:
  Bash: rm -rf (any -r with -f), git push/reset/checkout, sudo, ssh, curl -X POST, and a write (redirect, tee, sed -i,
        cp, mv, rm, touch, mkdir) whose target is outside .cm-tmp/ and the task Files.
  Edit/Write/MultiEdit/NotebookEdit: file_path outside .cm-tmp/ and the task Files.
The task Files are the lines of `.cm-tmp/astra-files.txt` (written by the main thread from the task's Files before the
spawn) plus the fresh per-task lists `.cm-tmp/astra-files-<id>.txt`; a missing file means only `.cm-tmp/` is writable. Unparsable input or a shell the tokenizer rejects exits 0 silently.
"""
import fnmatch
import glob
import json
import os
import re
import shlex
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import read_stdin_json, utf8_stdio  # noqa: E402
from _state import blocks_off  # noqa: E402
from commit_tests_guard import LITERAL_HEREDOC  # noqa: E402
from git_guard import GOPT_ARG, segments, split_lines  # noqa: E402

SEP = re.compile(r"[;&|(){}\n]+")
WRAP = {"env", "command", "exec", "time", "nohup", "xargs"}
FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
LIST_FILE = ".cm-tmp/astra-files.txt"
FROZEN_ROLES = {"implement", "devops"}
# the capture keeps `(` and `)`: a subshell's `cd` ends with it
SUBSHELL_SEP = re.compile(r"([()])|[;&|{}\n]+")
READ_ONLY = {"grep", "rg", "cat", "head", "tail", "less", "wc", "ls"}


def is_astra(agent_type):
    return isinstance(agent_type, str) and agent_type.split(":")[-1].startswith("astra-")


def list_files(cwd):
    """The shared list plus every per-task list (`.cm-tmp/astra-files-<id>.txt`) younger than 10 minutes."""
    out = [os.path.join(cwd, LIST_FILE)]
    for f in glob.glob(os.path.join(cwd, ".cm-tmp", "astra-files-*.txt")):
        try:
            if time.time() - os.path.getmtime(f) <= 600:
                out.append(f)
        except OSError:
            pass
    return out


def task_files(cwd):
    base = os.path.realpath(cwd)
    found = set()
    for lst in list_files(cwd):
        try:
            with open(lst, encoding="utf-8") as fh:
                found |= {os.path.realpath(os.path.join(cwd, ln.strip())) for ln in fh if ln.strip()}
        except OSError:
            continue
    return {p for p in found if p == base or p.startswith(base + os.sep)}


def writable(path, cwd, files):
    full = os.path.realpath(path if os.path.isabs(path) else os.path.join(cwd, path))
    if full in {os.path.realpath(f) for f in list_files(cwd)} or os.path.basename(full).startswith("astra-files"):
        return False
    root = os.path.join(os.path.realpath(cwd), ".cm-tmp") + os.sep
    return full.startswith(root) or full in files


def denial(why):
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": "agent-hub astra guard: %s. An astra agent may only run its test or write command and write under .cm-tmp/ or the task Files." % why,
    }}, ensure_ascii=False)


def targets(words):
    """Paths a segment writes, by command; [] when it writes nothing we model."""
    i = 0
    while i < len(words) and (words[i] in WRAP or "=" in words[i].split("/")[0] and not words[i].startswith("-")):
        i += 1
    if i >= len(words):
        return []
    cmd, args = os.path.basename(words[i]), words[i + 1:]
    plain = [a for a in args if not a.startswith("-")]
    if cmd in ("tee", "touch", "mkdir", "rm", "mv", "rmdir", "truncate"):
        return plain
    if cmd == "cp" or cmd == "install":
        return plain[-1:]
    if cmd == "sed" and any(a == "-i" or a.startswith("-i") or a == "--in-place" for a in args):
        return plain[1:]
    return []


def check_bash(cmd, cwd, files):
    """Reason string to deny, or None."""
    for part in re.split(r"\n", cmd):
        for seg in SEP.split(part):
            seg = seg.strip()
            if not seg:
                continue
            try:
                words = shlex.split(seg, comments=True)
            except ValueError:
                continue
            # output redirections (token form `>file`, `> file`, `>>file`)
            for k, w in enumerate(words):
                m = re.match(r"^\d?>>?(.*)$", w)
                if m and not w.startswith(">&"):
                    tgt = m.group(1) or (words[k + 1] if k + 1 < len(words) else "")
                    if tgt and not tgt.startswith("&") and tgt != "/dev/null" and not writable(tgt, cwd, files):
                        return "write to %s is outside .cm-tmp/ and the task Files" % tgt
            words = [w for w in words if not re.match(r"^\d?>", w)]
            i = 0
            while i < len(words) and (words[i] in WRAP or re.match(r"^\w+=", words[i])):
                i += 1
            if i >= len(words):
                continue
            cmd0, args = os.path.basename(words[i]), words[i + 1:]
            if cmd0 == "sudo":
                return "sudo"
            if cmd0 == "ssh":
                return "ssh"
            if cmd0 == "rm":
                flags = "".join(a.lstrip("-") for a in args if a.startswith("-") and not a.startswith("--"))
                longs = {a for a in args if a.startswith("--")}
                if ("r" in flags or "R" in flags or "--recursive" in longs) and ("f" in flags or "--force" in longs):
                    return "rm -rf"
            if cmd0 == "git":
                sub = next((a for a in args if not a.startswith("-")), "")
                if sub in ("push", "reset", "checkout"):
                    return "git %s" % sub
            if cmd0 == "curl":
                for k, a in enumerate(args):
                    if (a in ("-X", "--request") and k + 1 < len(args) and args[k + 1].upper() == "POST") \
                            or re.fullmatch(r"-X\s*POST", a, re.I) or a.upper() == "--REQUEST=POST":
                        return "curl -X POST"
            for t in targets(words):
                if not writable(t, cwd, files):
                    return "write to %s is outside .cm-tmp/ and the task Files" % t
    return None


def diff_paths(path):
    """Paths a patch file names on its `+++` lines (the files `patch` and `git apply` write)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return [m.group(1) for m in re.finditer(r"(?m)^\+\+\+ (?:b/)?(\S+)", fh.read(1 << 20))]
    except OSError:
        return []


FIND_FILTERS = {"-name", "-iname", "-path", "-ipath", "-wholename", "-regex", "-iregex", "-type", "-newer"}
FIND_PATTERNS = FIND_FILTERS - {"-type", "-newer"}


def filter_names_frozen(args, names):
    """True when a `-name`/`-path`/`-regex` value of a find matches a frozen path, its folder or a name of it."""
    for k, a in enumerate(args[:-1]):
        if a in FIND_PATTERNS and any(fnmatch.fnmatchcase(n, args[k + 1]) or args[k + 1] in n for n in names):
            return True
    return False


def write_targets(cmd, cwd=".", tree=None, names=(), folders=None):
    """Every path a Bash command writes, removes or restores, by the same tokeniser as check_bash.

    A list passed as `tree` also receives the paths whose whole subtree the command can remove or overwrite
    (rm, mv, rmdir, cp, git rm, git restore, git checkout --, find -delete), for the ancestor check. A find with a
    filter (`-name`, `-path`, `-type`, ...) counts only when a filter value matches one of `names` (frozen paths and folders).
    Paths are joined to the folder `cd` or `git -C` moved to; a list passed as `folders` receives each folder `cd` reached."""
    out = []
    here, outer = "", []
    for seg in SUBSHELL_SEP.split(cmd):
        if seg == "(":
            outer.append(here)
        elif seg == ")" and outer:
            here = outer.pop()
        if seg is None or seg in ("(", ")"):
            continue
        try:
            words = shlex.split(seg.strip(), comments=True)
        except ValueError:
            continue
        for k, w in enumerate(words):
            m = re.match(r"^\d?>>?(.*)$", w)
            if m and not w.startswith(">&"):
                tgt = m.group(1) or (words[k + 1] if k + 1 < len(words) else "")
                if tgt and not tgt.startswith("&") and tgt != "/dev/null":
                    out.append(os.path.join(here, tgt))
        words = [w for w in words if not re.match(r"^\d?>", w)]
        mark, swept = len(out), len(tree) if tree is not None else 0
        out += targets(words)
        folder, i = here, 0
        while i < len(words) and (words[i] in WRAP or re.match(r"^\w+=", words[i])):
            i += 1
        if i >= len(words):
            out[mark:] = [os.path.join(here, p) for p in out[mark:]]
            continue
        cmd0, args = os.path.basename(words[i]), words[i + 1:]
        plain = [a for a in args if not a.startswith("-")]
        if tree is not None and cmd0 in ("rm", "mv", "rmdir", "cp", "install"):
            tree += out[mark:]
        if cmd0 == "find" and ("-delete" in args or "-exec" in args):
            roots = []
            for a in args:
                if a.startswith("-") or a in ("(", "!"):
                    break
                roots.append(a)
            if not any(a in FIND_FILTERS for a in args) or filter_names_frozen(args, names):
                out += roots
                if tree is not None:
                    tree += roots
        if cmd0 == "git":
            k = 0
            while k < len(args) and args[k].startswith("-"):
                if args[k] == "-C" and k + 1 < len(args):
                    folder = os.path.join(folder, args[k + 1])
                k += 2 if args[k] in GOPT_ARG else 1
            plain = [a for a in args[k:] if not a.startswith("-")]
            start = len(out)
            if plain[:1] in (["rm"], ["restore"], ["mv"]):
                out += plain[1:]
            elif plain[:1] == ["checkout"] and "--" in args:
                out += args[args.index("--") + 1:]
            elif plain[:1] == ["apply"]:
                out += [q for a in plain[1:] for q in diff_paths(os.path.join(cwd, folder, a))]
                start = len(out)
            if tree is not None:
                tree += out[start:]
        elif cmd0 == "patch":
            out += plain + [q for a in plain for q in diff_paths(os.path.join(cwd, here, a))]
        elif cmd0 == "perl" and any(re.match(r"^-\w*i", a) for a in args):
            out += plain
        elif cmd0 == "ed":
            out += plain
        elif cmd0 == "dd":
            out += [a[3:] for a in args if a.startswith("of=")]
        out[mark:] = [os.path.join(folder, p) for p in out[mark:]]
        if tree is not None:
            tree[swept:] = [os.path.join(folder, p) for p in tree[swept:]]
        if cmd0 in ("cp", "mv", "install") and len(plain) > 1:
            dest = os.path.join(here, plain[-1])
            if dest.endswith("/") or os.path.isdir(os.path.join(cwd, dest)):
                out += [os.path.join(dest, os.path.basename(src.rstrip("/"))) for src in plain[:-1]]
        elif cmd0 in ("cd", "pushd") and plain and not re.search(r"[$`]", plain[0]):
            here = os.path.join(here, os.path.expanduser(plain[0]))
            if folders is not None:
                folders.append(here)
    return out


def lookup_bases(cwd, names):
    """The cwd, plus every folder at or above a named path that holds `.cm-tmp/`."""
    bases = [os.path.realpath(cwd)]
    for name in names:
        here = os.path.realpath(os.path.join(cwd, name))
        while True:
            if here not in bases and os.path.isdir(os.path.join(here, ".cm-tmp")):
                bases.append(here)
            up = os.path.dirname(here)
            if up == here:
                break
            here = up
    return bases


def frozen_lists(base):
    return glob.glob(os.path.join(glob.escape(base), ".cm-tmp", "*", "frozen-tests.txt"))


def frozen_dirs(bases):
    """The `.cm-tmp/<id>` folders that hold a frozen list, and their `.cm-tmp` itself."""
    lists = [f for base in bases for f in frozen_lists(base)]
    return {os.path.realpath(d) for f in lists for d in (os.path.dirname(f), os.path.dirname(os.path.dirname(f)))}


def frozen_paths(bases):
    """Real paths listed in `.cm-tmp/*/frozen-tests.txt` of each base, relative to it; a missing or unreadable list
    contributes nothing (fail open)."""
    found = set()
    for base in bases:
        for lst in frozen_lists(base):
            try:
                with open(lst, encoding="utf-8") as fh:
                    found |= {os.path.realpath(os.path.join(base, ln.rstrip("\n").split("  ", 1)[1])) for ln in fh if "  " in ln}
            except (OSError, ValueError):
                continue
    return found


REVIEW_PATHS = re.compile(
    r"^(?:\.cm-tmp/.*"
    r"|openspec/changes/[^/]+/(?:review\.md|evidence/.*)"
    r"|docs/reviews/.*"
    r"|docs/changes/(?:.+/)?(?:review\.md|independent\.md|record\.md|reviews/.*|evidence/.*|assets/.*))$")


def workspace_roots(cwd):
    """The cwd plus up to 3 parents that hold `.cm-tmp/` or `openspec/` (the workspace root above a sub-repo)."""
    here = os.path.realpath(cwd)
    roots = [here]
    for _ in range(3):
        up = os.path.dirname(roots[-1])
        if up == roots[-1]:
            break
        if os.path.isdir(os.path.join(up, ".cm-tmp")) or os.path.isdir(os.path.join(up, "openspec")):
            roots.append(up)
        else:
            break
    return roots


def reviewer_ok(path, cwd):
    full = os.path.realpath(path if os.path.isabs(path) else os.path.join(cwd, path))
    roots = workspace_roots(cwd)
    for root in roots:
        if full.startswith(root + os.sep) and REVIEW_PATHS.match(os.path.relpath(full, root).replace(os.sep, "/")):
            return True
    temp = {os.path.realpath(tempfile.gettempdir()), os.path.realpath("/tmp")}
    return any(full.startswith(t + os.sep) for t in temp) and not any(full.startswith(r + os.sep) for r in roots)


# Known limits (heuristics): obfuscated or stdin forms pass, such as a heredoc interpreter, a path built by string
# concatenation, `ln -sf` over a frozen file, `cat d | git apply`, a script file that commits or releases, a path or a
# `cd` target taken from a variable (the folder then stays). `agent-hub freeze check --restore` and
# test-integrity.py are the net that catches what the guard misses.
FROZEN_DIR = re.compile(r"^\.cm-tmp/[^/]+/frozen[^/]*(?:/|$)")
# the release records freeze.py keeps: commit_tests_guard.py trusts the first, `list` and `check` follow the second
RELEASE_RECORD = re.compile(r"(?:^|/)(?:released-words\.txt|\.cm-tmp/[^/]+/stores\.txt)$")
FREEZE_RELEASE = re.compile(r"(?:\bagent-hub\s+freeze|\bfreeze\.py)\b[^;&|\n]*\brelease\b")
INTERPRETER = re.compile(r"\b(?:python[\d.]*|node|ruby|perl)\b[^;|&\n]*\s-\w*[ce]\b")
RECORD_NAME = re.compile(r"released-words\.txt|\.cm-tmp/[^\s'\"]*stores\.txt")
COMMIT_HEREDOC_LEAD = re.compile(r"\bgit\b[^;&|()\n]*\bcommit\b[^;&|()\n]*(?:\$\(\s*cat\s+)?$")
TEXT_ONLY_GIT = {"commit", "log", "grep"}   # their arguments are text: they run no command from them


def without_commit_message(cmd):
    """The command without the body of a quoted-tag heredoc that only feeds a `git commit` message."""
    def strip(match):
        lead = match.string[:match.start()].rsplit("\n", 1)[-1]
        rest = match.group(3)
        return rest if COMMIT_HEREDOC_LEAD.search(lead) and "|" not in rest else match.group(0)

    return LITERAL_HEREDOC.sub(strip, cmd)


def git_subcommand(args):
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in GOPT_ARG else 1
    return args[i] if i < len(args) else ""


def releases(cmd, depth=0):
    """True when a command of the line, or of its `$( )`, runs `freeze release` and is not one that only reads."""
    lines, subs = split_lines(cmd)
    for seg in (seg for line in lines for seg in segments(line)):
        i = 0
        while i < len(seg) and (seg[i] in WRAP or re.match(r"^\w+=", seg[i])):
            i += 1
        if i >= len(seg) or os.path.basename(seg[i]) in READ_ONLY:
            continue
        if os.path.basename(seg[i]) == "git" and git_subcommand(seg[i + 1:]) in TEXT_ONLY_GIT:
            continue
        if FREEZE_RELEASE.search(" ".join(seg)):
            return True
    return depth < 3 and any(releases(sub, depth + 1) for sub in subs)


def fenced(role, tool, ti, cwd):
    """Deny reason for any agent (a release record, `freeze release`), implement and devops (a frozen test) or the
    reviewer (a write outside .cm-tmp/ and its review files), else None."""
    cmd = ti.get("command") if tool == "Bash" and isinstance(ti.get("command"), str) else ""
    cmd = without_commit_message(cmd.replace("\\\n", "")).replace(">|", ">")
    if releases(cmd):
        return "agent-hub frozen test: `freeze release` is the main thread's, after the user's words (G17); return needs_user_input, reason frozen_test_change"
    target = ti.get("file_path") or ti.get("notebook_path")
    if cmd:
        try:
            words = shlex.split(cmd, comments=True)
        except ValueError:
            words = cmd.split()
        reached = []
        found = write_targets(cmd, cwd, folders=reached)
        bases = lookup_bases(cwd, [re.sub(r"^\d?>>?|^of=", "", w) for w in words if not w.startswith("-")] + found + reached)
    elif tool in FILE_TOOLS and isinstance(target, str):
        bases = lookup_bases(cwd, [target])
    else:
        return None
    frozen = frozen_paths(bases)
    if cmd:
        tree = []
        base = os.path.realpath(cwd)
        names = set()
        for f in frozen:
            rel = os.path.relpath(f, base).replace(os.sep, "/")
            names |= {rel, "./" + rel, "*/" + rel, os.path.basename(f)} | set(rel.split("/")[:-1])
        paths = write_targets(cmd, cwd, tree, names)
    else:
        paths = [target]
        tree = []
    base = os.path.realpath(cwd)

    def named_in(cmd):
        return next((n for f in frozen for n in (f, os.path.basename(f)) if n in cmd or os.path.relpath(f, base) in cmd), None)

    def real(p):
        return os.path.realpath(p if os.path.isabs(p) else os.path.join(cwd, p))

    record = next((p for p in paths if RELEASE_RECORD.search(real(p).replace(os.sep, "/"))), None)
    if not record and cmd and INTERPRETER.search(cmd):
        named = RECORD_NAME.search(cmd)
        record = named.group(0) if named else None
    if record:
        return ("agent-hub frozen test: %s is a release record that only `agent-hub freeze` writes. Return needs_user_input, "
                "reason frozen_test_change; `freeze release` is the main thread's, after the user's words (G17). "
                "To read it, use `cat` or `grep` without an interpreter." % record)
    if role == "reviewer":
        bad = next((p for p in paths if not reviewer_ok(p, cwd)), None)
        if not bad and cmd and re.search(r"\bgit\s+stash\b", cmd):
            bad = "git stash"
        if not bad and cmd and INTERPRETER.search(cmd):
            bad = named_in(cmd)
        return "agent-hub reviewer guard: a reviewer writes only under .cm-tmp/ and its review files, not %s" % bad if bad else None
    if role not in FROZEN_ROLES:
        return None
    kept = frozen | frozen_dirs(bases)

    def hit(p):
        full = real(p)
        return full in frozen or any(FROZEN_DIR.match(os.path.relpath(full, b).replace(os.sep, "/")) for b in bases)

    def ancestor(p):
        full = real(p)
        return any(k == full or k.startswith(full + os.sep) for k in kept)

    def sweep(p):
        return role == "devops" and any(os.path.dirname(real(p)) == os.path.join(b, ".cm-tmp") for b in bases)

    bad = next((p for p in paths if hit(p)), None)
    holder = None if bad else next((p for p in tree if ancestor(p) and not sweep(p)), None)
    if not bad and not holder and cmd and INTERPRETER.search(cmd):
        bad = named_in(cmd)
    if holder:
        if any(os.path.relpath(real(holder), b).replace(os.sep, "/").startswith(".cm-tmp/") for b in bases):
            return ("agent-hub frozen test: %s holds the frozen list; deleting `.cm-tmp/<id>` is the closeout sweep of closeout step 10, "
                    "not this task's." % holder)
        return ("agent-hub frozen test: %s holds frozen tests and this command can overwrite or delete them. Name only the files you changed; "
                "restore frozen ones with `agent-hub freeze check <id> --restore`. Only the user's yes (G17) lets main run `agent-hub freeze release`." % holder)
    if bad:
        return ("agent-hub frozen test: %s is frozen. Return needs_user_input, reason frozen_test_change, naming the file and why; "
                "only the user's yes (G17, skipping or adding a test case) lets main run `agent-hub freeze release`." % bad)
    return None


def main():
    utf8_stdio()
    data = read_stdin_json()
    agent = data.get("agent_type")
    role = agent.split(":")[-1] if isinstance(agent, str) else ""
    if role:
        ti = data.get("tool_input")
        if isinstance(ti, dict) and not blocks_off():
            why = fenced(role, data.get("tool_name"), ti, data.get("cwd") or os.getcwd())
            if why:
                sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": why}}, ensure_ascii=False) + "\n")
                return 0
    if not is_astra(agent):
        return 0
    tool, ti = data.get("tool_name"), data.get("tool_input")
    if not isinstance(ti, dict):
        return 0
    cwd = data.get("cwd") or os.getcwd()
    files = task_files(cwd)
    why = None
    if tool == "Bash" and isinstance(ti.get("command"), str):
        why = check_bash(ti["command"], cwd, files)
    elif tool in FILE_TOOLS:
        path = ti.get("file_path") or ti.get("notebook_path")
        if isinstance(path, str) and not writable(path, cwd, files):
            why = "write to %s is outside .cm-tmp/ and the task Files" % path
    if why:
        sys.stdout.write(denial(why) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
