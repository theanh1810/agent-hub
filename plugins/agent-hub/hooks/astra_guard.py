#!/usr/bin/env python3
"""PreToolUse hook (Bash, Edit, Write, MultiEdit): fence the agents named astra-* (offloaded to the 9router proxy).

Acts only when the hook input's `agent_type` is `astra-*` or `<plugin>:astra-*`; every other agent, and the main
thread (no agent_type), is ignored with no output. For an astra agent it denies:
  Bash: rm -rf (any -r with -f), git push/reset/checkout, sudo, ssh, curl -X POST, and a write (redirect, tee, sed -i,
        cp, mv, rm, touch, mkdir) whose target is outside .cm-tmp/ and the task Files.
  Edit/Write/MultiEdit/NotebookEdit: file_path outside .cm-tmp/ and the task Files.
The task Files are the lines of `.cm-tmp/astra-files.txt` (written by the main thread from the task's Files before the
spawn) plus the fresh per-task lists `.cm-tmp/astra-files-<id>.txt`; a missing file means only `.cm-tmp/` is writable. Unparsable input or a shell the tokenizer rejects exits 0 silently.
"""
import glob
import json
import os
import re
import shlex
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import read_stdin_json, utf8_stdio  # noqa: E402

SEP = re.compile(r"[;&|(){}\n]+")
WRAP = {"env", "command", "exec", "time", "nohup", "xargs"}
FILE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
LIST_FILE = ".cm-tmp/astra-files.txt"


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


def main():
    utf8_stdio()
    data = read_stdin_json()
    if not is_astra(data.get("agent_type")):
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
