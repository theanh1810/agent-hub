#!/usr/bin/env python3
"""PreToolUse hook (Bash): enforce research rule R1 (no repo content leaves the machine) for the `research` agent.

Acts only when the hook input's `agent_type` is `research` or `<plugin>:research`; every other agent, and the main thread
(no agent_type), is ignored with no output. A Bash command that runs a network client (curl, wget, nc, ssh, a python/node
one-liner that opens a URL, ...) is denied when it also reads local content: command substitution, `@file`/upload/stdin
redirect/pipe-in, or a path in the working tree, under `~`, `/Users/`, `/home/`, or naming a secret file. Paths under
`.cm-tmp/` and the research cache are fine. A command with no network client is never blocked.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import read_stdin_json, utf8_stdio  # noqa: E402

MAX_LEN = 20000
CLIENT = r"(?:curl|wget|nc|ncat|socat|ssh|scp|rsync|ftp|telnet|rclone)"
DNS_NAMES = r"(?:nslookup|dig|host|ping|traceroute|mtr|whois)"
NETWORK = re.compile(
    r"(?<![\w.-])" + CLIENT + r"(?![\w.-])|openssl\s+s_client|(?<![\w.-])aws\s+s3\s+(?:cp|sync)(?![\w.-])"
    r"|(?<![\w.-])gsutil\s+cp(?![\w.-])")
DNS = re.compile(r"(?:^|[;&|(\n`]|\bsudo\s|\bxargs\s)\s*" + DNS_NAMES + r"(?![\w.-])")
DNS_ANYWHERE = re.compile(r"(?<![\w.-])" + DNS_NAMES + r"(?![\w.-])")
INTERP = re.compile(r"(?<![\w.-])(?:python3?|node|php|ruby|perl)(?![\w.-])")
NET_USE = re.compile(r"urllib|urlopen|requests|http\.client|https?://|fetch\(|net/http|Net::HTTP|HTTP::Tiny|LWP|socket|XMLHttpRequest")
FILE_READ = re.compile(r"(?<!\w)open\(|readFileSync|file_get_contents\(|\bfs\.|read_text|File\.read")
SHELL_WRAP = re.compile(r"(?<![\w.-])(?:ba|z|da|k|c)?sh\s+-\w*c(?!\w)|(?<![\w.-])eval(?![\w.-])")
PIPED_IN = re.compile(r"\|\s*(?:xargs\s+)?(?:\S*/)?(?:" + CLIENT + "|" + DNS_NAMES + r")(?![\w.-])")
SUBST = re.compile(r"\$\(|`|\$\{")
LOCAL_READ = re.compile(r"=[@<]|--upload-file|--body-file|(?<!\S)-[A-Za-z]*T(?!\w)|(?<!\S)(?:-K|--config)(?![\w-])")
FILE_FLAG = re.compile(
    r"(?<!\S)(?:-[A-Za-z]*[dF]|--(?:data[\w-]*|json|variable|form[\w-]*|url-query))[ =]*['\"]?[^\s'\"@]*@")
OUT_FLAG = re.compile(r"(?<!\S)(?:-[A-Za-z]*o\s*|--output(?:-document)?(?:=|\s+))([^\s;&|<>]+)")
REDIRECT = re.compile(r"(?<![<>])\d?>>?(?!&)\s*([^\s;&|<>]+)")
QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'")
SEGMENT = re.compile(r"[|;&\n]")
SEGMENT_COMMANDS = frozenset(("git", "gh", "npm", "ping", "xargs", "wget"))
SENSITIVE = re.compile(r"^~|/Users/|/home/|\.env\b|id_rsa|credentials|\.npmrc|\.netrc|secret|token|\.git/", re.I)
URL = re.compile(r"(?<!\w)\w+://[^\s'\"]*")
TOKEN = re.compile(r"[^\s'\"=@<>|;&()`$+,]+")


def is_research(agent_type):
    return isinstance(agent_type, str) and agent_type.split(":")[-1] == "research"


def normalise(command):
    """Undo cheap quoting tricks: backslash-newline, empty quote pairs, a backslash before a letter or space."""
    command = command.replace("\\\n", "")
    while True:
        shorter = command.replace('""', "").replace("''", "")
        if shorter == command:
            break
        command = shorter
    return re.sub(r"\\(?=[A-Za-z ])", "", command)


def safe_dir(path):
    return bool({".cm-tmp", "research-cache"} & set(os.path.normpath(path).split("/")))


def local_path(token, cwd):
    """True when token is a path R1 protects: a sensitive name, or inside the working tree."""
    if safe_dir(token):
        return False
    if SENSITIVE.search(token):
        return True
    root = os.path.realpath(cwd)
    full = os.path.realpath(token if os.path.isabs(token) else os.path.join(cwd, token))
    if full != root and not full.startswith(root + os.sep):
        return False
    return os.path.isabs(token) or token.startswith(("./", "../")) or os.path.exists(full)


def bad_output(target):
    target = target.strip("'\"")
    return not (target in ("-", "/dev/null") or safe_dir(target))


def segment_check(norm, network):
    """(deny reason or ''): rules that need the words of one simple command."""
    for seg in SEGMENT.split(norm):
        words = [w.strip("()\"'") for w in seg.split()]
        for i, word in enumerate(words):
            name = os.path.basename(word)
            if name not in SEGMENT_COMMANDS:
                continue
            rest = words[i + 1:]
            if name == "git" and rest[:1] == ["push"]:
                return "git push sends repository content to a remote"
            if name == "git" and rest[:1] == ["remote"] and any("://" in w or re.match(r"[\w.-]+@[\w.-]+:", w) for w in rest):
                return "git remote pointing at an outside URL"
            if name == "gh" and rest[:2] == ["gist", "create"]:
                return "gh gist create publishes local content"
            if name == "npm" and rest[:1] == ["publish"]:
                return "npm publish uploads local content"
            if not network:
                continue
            if name == "ping" and any(w.startswith("-p") for w in rest):
                return "ping -p carries a payload"
            if name == "xargs" and any(w in ("-a", "--arg-file") or w.startswith("--arg-file=") for w in rest):
                return "xargs reads its arguments from a file"
            if name == "wget":
                for j, w in enumerate(rest):
                    path = None
                    if w.startswith(("--input-file=", "--post-file=")):
                        path = w.split("=", 1)[1]
                    elif w in ("--input-file", "--post-file") or re.fullmatch(r"-[A-Za-z]*i", w):
                        path = rest[j + 1] if j + 1 < len(rest) else ""
                    if path is not None and not safe_dir(path.strip("'\"")):
                        return "wget reads a file outside .cm-tmp (%s)" % w
    return ""


def check(command, cwd):
    """(allow, reason): deny a network-client command that sends or reads local content."""
    if len(command) > MAX_LEN:
        return False, "command longer than %d characters" % MAX_LEN
    norm = normalise(command)
    text = URL.sub(" ", norm)
    wrapped = bool(SHELL_WRAP.search(norm))
    dns = bool((DNS_ANYWHERE if wrapped else DNS).search(norm))
    interp = bool(INTERP.search(norm) and NET_USE.search(norm))
    network = bool(NETWORK.search(text)) or dns or interp
    why = segment_check(norm, network)
    if why:
        return False, why
    if not network:
        return True, ""
    if SUBST.search(norm):
        return False, "network client combined with command substitution"
    if PIPED_IN.search(text):
        return False, "output of another command piped into a network client"
    if LOCAL_READ.search(text) or FILE_FLAG.search(text):
        return False, "network client combined with @file, config file, upload or form file"
    if interp and FILE_READ.search(norm):
        return False, "interpreter one-liner reads a local file and uses the network"
    # a quoted `<` or `>` is data, except inside `sh -c "..."` where it is still shell syntax
    plain = text if wrapped else URL.sub(" ", QUOTED.sub(lambda m: '""' if re.search(r"[<>]", m.group()) else m.group(), norm))
    if "<" in plain:
        return False, "network client combined with a stdin redirect"
    targets = OUT_FLAG.findall(plain) + REDIRECT.findall(plain)
    for target in targets:
        if bad_output(target):
            return False, "network client writing to %s, outside .cm-tmp/" % target
    for token in TOKEN.findall(text):
        if local_path(token, cwd):
            return False, "network client combined with local path %s" % token
    return True, ""


def denial(why):
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": "agent-hub research egress guard (R1, no repo content leaves the machine): %s. "
                                    "Fetch only a plain URL; save output under .cm-tmp/." % why,
    }}, ensure_ascii=False)


def main():
    utf8_stdio()
    data = read_stdin_json()
    if not is_research(data.get("agent_type")) or data.get("tool_name") != "Bash":
        return 0
    ti = data.get("tool_input")
    if not isinstance(ti, dict) or not isinstance(ti.get("command"), str):
        return 0
    allow, why = check(ti["command"], data.get("cwd") or os.getcwd())
    if not allow:
        sys.stdout.write(denial(why) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
