#!/usr/bin/env python3
"""PreToolUse hook (Bash, Edit, Write, MultiEdit): fence the agents named astra-* (offloaded to the 9router proxy).

Also two rows for other roles: implement and devops may not write a path listed in `.cm-tmp/*/frozen-tests.txt`
(`agent-hub freeze`; a missing or unreadable list allows), and the reviewer writes only under .cm-tmp/ and its review artifacts (refs/artifact-layout.md).
AGENT_HUB_BLOCKS=0 turns both rows off.

Acts only when the hook input's `agent_type` is `astra-*` or `<plugin>:astra-*`; every other agent, and the main
thread (no agent_type), is ignored with no output. For an astra agent it denies:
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

SEP = re.compile(r"[;&|(){}\n]+")
WRAP = {"env", "command", "exec", "time", "nohup", "xargs"}
FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
LIST_FILE = ".cm-tmp/astra-files.txt"
FROZEN_ROLES = {"implement", "devops"}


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


def write_targets(cmd, cwd=".", tree=None, names=()):
    """Every path a Bash command writes, removes or restores, by the same tokeniser as check_bash.

    A list passed as `tree` also receives the paths whose whole subtree the command can remove or overwrite
    (rm, mv, rmdir, cp, git rm, git restore, git checkout --, find -delete), for the ancestor check. A find with a
    filter (`-name`, `-path`, `-type`, ...) counts only when a filter value matches one of `names` (frozen paths and folders)."""
    out = []
    for seg in SEP.split(cmd.replace("\n", ";")):
        try:
            words = shlex.split(seg.strip(), comments=True)
        except ValueError:
            continue
        for k, w in enumerate(words):
            m = re.match(r"^\d?>>?(.*)$", w)
            if m and not w.startswith(">&"):
                tgt = m.group(1) or (words[k + 1] if k + 1 < len(words) else "")
                if tgt and not tgt.startswith("&") and tgt != "/dev/null":
                    out.append(tgt)
        words = [w for w in words if not re.match(r"^\d?>", w)]
        mark = len(out)
        out += targets(words)
        i = 0
        while i < len(words) and (words[i] in WRAP or re.match(r"^\w+=", words[i])):
            i += 1
        if i >= len(words):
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
            mark = len(out)
            if plain[:1] in (["rm"], ["restore"], ["mv"]):
                out += plain[1:]
            elif plain[:1] == ["checkout"] and "--" in words:
                out += words[words.index("--") + 1:]
            elif plain[:1] == ["apply"]:
                out += [q for a in plain[1:] for q in diff_paths(os.path.join(cwd, a))]
                mark = len(out)
            if tree is not None:
                tree += out[mark:]
        elif cmd0 == "patch":
            out += plain + [q for a in plain for q in diff_paths(os.path.join(cwd, a))]
        elif cmd0 == "perl" and any(re.match(r"^-\w*i", a) for a in args):
            out += plain
        elif cmd0 == "ed":
            out += plain
        elif cmd0 == "dd":
            out += [a[3:] for a in args if a.startswith("of=")]
    return out


def frozen_dirs(cwd):
    """The `.cm-tmp/<id>` folders that hold a frozen list, and `.cm-tmp` itself when there is one."""
    lists = glob.glob(os.path.join(cwd, ".cm-tmp", "*", "frozen-tests.txt"))
    return {os.path.realpath(os.path.dirname(f)) for f in lists} | ({os.path.realpath(os.path.join(cwd, ".cm-tmp"))} if lists else set())


def frozen_paths(cwd):
    """Real paths listed in `.cm-tmp/*/frozen-tests.txt`; a missing or unreadable list contributes nothing (fail open)."""
    found = set()
    for lst in glob.glob(os.path.join(cwd, ".cm-tmp", "*", "frozen-tests.txt")):
        try:
            with open(lst, encoding="utf-8") as fh:
                found |= {os.path.realpath(os.path.join(cwd, ln.rstrip("\n").split("  ", 1)[1])) for ln in fh if "  " in ln}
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
# concatenation, `ln -sf` over a frozen file, `cat d | git apply`. `agent-hub freeze check --restore` and
# test-integrity.py are the net that catches what the guard misses.
FROZEN_DIR = re.compile(r"^\.cm-tmp/[^/]+/frozen[^/]*(?:/|$)")
FREEZE_RELEASE = re.compile(r"(?:\bagent-hub\s+freeze|\bfreeze\.py)\b[^;&|\n]*\brelease\b")
INTERPRETER = re.compile(r"\b(?:python[\d.]*|node|ruby|perl)\b[^;|&\n]*\s-\w*[ce]\b")


def fenced(role, tool, ti, cwd):
    """Deny reason for implement and devops (a frozen test) or the reviewer (a write outside .cm-tmp/ and its review files), else None."""
    cmd = ti.get("command") if tool == "Bash" and isinstance(ti.get("command"), str) else ""
    if cmd and role != "reviewer" and FREEZE_RELEASE.search(cmd):
        return "agent-hub frozen test: `freeze release` is the main thread's, after the user's words (G17); return needs_user_input, reason frozen_test_change"
    if cmd:
        tree = []
        base = os.path.realpath(cwd)
        names = set()
        for f in frozen_paths(cwd):
            rel = os.path.relpath(f, base).replace(os.sep, "/")
            names |= {rel, "./" + rel, "*/" + rel, os.path.basename(f)} | set(rel.split("/")[:-1])
        paths = write_targets(cmd, cwd, tree, names)
    elif tool in FILE_TOOLS and isinstance(ti.get("file_path") or ti.get("notebook_path"), str):
        paths = [ti.get("file_path") or ti.get("notebook_path")]
        tree = []
    else:
        return None
    base = os.path.realpath(cwd)

    def named_in(cmd):
        return next((n for f in frozen_paths(cwd) for n in (f, os.path.basename(f)) if n in cmd or os.path.relpath(f, base) in cmd), None)

    if role == "reviewer":
        bad = next((p for p in paths if not reviewer_ok(p, cwd)), None)
        if not bad and cmd and re.search(r"\bgit\s+stash\b", cmd):
            bad = "git stash"
        if not bad and cmd and INTERPRETER.search(cmd):
            bad = named_in(cmd)
        return "agent-hub reviewer guard: a reviewer writes only under .cm-tmp/ and its review files, not %s" % bad if bad else None
    frozen = frozen_paths(cwd)
    kept = frozen | frozen_dirs(cwd)

    def real(p):
        return os.path.realpath(p if os.path.isabs(p) else os.path.join(cwd, p))

    def hit(p):
        full = real(p)
        return full in frozen or bool(FROZEN_DIR.match(os.path.relpath(full, base).replace(os.sep, "/")))

    def ancestor(p):
        full = real(p)
        return any(k == full or k.startswith(full + os.sep) for k in kept)

    def sweep(p):
        return role == "devops" and os.path.dirname(real(p)) == os.path.join(base, ".cm-tmp")

    bad = next((p for p in paths if hit(p)), None)
    holder = None if bad else next((p for p in tree if ancestor(p) and not sweep(p)), None)
    if not bad and not holder and cmd and INTERPRETER.search(cmd):
        bad = named_in(cmd)
    if holder:
        if os.path.relpath(real(holder), base).replace(os.sep, "/").startswith(".cm-tmp/"):
            return ("agent-hub frozen test: %s holds the frozen list; deleting `.cm-tmp/<id>` is the closeout sweep of the after_approve spawn (devops), "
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
    if role in FROZEN_ROLES or role == "reviewer":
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
