#!/usr/bin/env python3
"""PreToolUse(Bash, Write, Edit, MultiEdit, NotebookEdit, CronCreate, ScheduleWakeup, SendMessage) hook: ask before a command that changes the machine, never for a project dependency.

Policy (user decision): adding, removing or bumping a library of the project, through the project's own package
manager and a registry, needs no question. A change to the environment does: a global or system install, a tool or
runtime version, a container or service, a shared database, a shell profile, a `.env` file, a remote script run by
`npx --yes`. Same tokeniser as git_guard.py, so quoted text, heredoc bodies and commit messages never trigger it.
A match returns permissionDecision "deny" (an "ask" is auto-approved under permissionMode auto) with a reason telling
the agent to return needs_user_input / environment_change_approval, plus a top-level systemMessage the harness shows to
the user directly (the command, cut to 200 characters, and the code), so the user sees what they approve and not only
what the agent describes; no match or unparsable input exits 0 with no output.
Write, Edit, MultiEdit and NotebookEdit are denied the same way for a protected file_path: a `.env` file (not
`.env.example|.sample|.template`) or a shell profile or user config (~/.zshrc, ~/.npmrc, ~/.gitconfig, ~/.ssh/*).
Also seen through: text or a heredoc fed to a shell, the wrappers timeout, stdbuf, caffeinate, arch, nice, env -u,
`find -exec`, `pipx run`, `uvx`, and a python, node, ruby or perl -c/-e one-liner that calls system, exec or subprocess.
Out of scope by design: `base64 | sh`, `make`, a script file, a string assembled at run time.
The devops agent (agent_type exactly `devops` or `agent-hub:devops`) is never stopped for docker, podman, compose,
kubectl or pkill. AGENT_HUB_BLOCKS=0 or plugin option hook_blocks=off turns it off.

Approval: a deny shows the agent a short code (first 8 hex of the sha256 of the whitespace-normalised command) and
records `<state dir>/pending/<code>` holding that command. The agent returns needs_user_input /
environment_change_approval naming the command and the code. The user answers with a message that holds only
`ok <code>`, `dong y <code>` (Vietnamese form accepted) or `/env-ok <code>`; env_approve.py (UserPromptSubmit, which
also fires for an agent's report, so other text beside the approval makes it count for nothing) turns a pending code into
the one-shot marker `<state dir>/env-ok-<sha256>`. A marker is consumed by the first matching command and expires after 30 minutes.
AGENT_HUB_ENV_OK=1 in the hook's own environment lets everything through.
Limit: same-uid trust. This guard also denies a Bash, Write or Edit call that names the state directory, an
`env-ok-<8+ hex>` marker or a `pending/<8 hex>` file, which stops accidents and casual forging; ordinary words such as
a `pending/` folder or `env-ok` in a commit message pass. The same holds for the records of a review batch
(`agent-hub-batch`, scripts/batch.py), for the green runs a batch close trusts (`agent-hub-green`, scripts/test_run.py),
for running env_approve.py by hand, and for submitting an approval as a prompt: `approve batch` with a sha or a shell
expansion in a shell command, `ok <code>` in one that also names claude, send-keys or osascript, either of them as the
whole text of a scheduled prompt or a message. A feature's confirmations (`agent-hub/confirm/`, scripts/feature.py) and
the phrases that give one are protected the same way, and so is a command that names the functions writing them. A write that
moves `feature_gate_from` of a project.json, and any shell write of a .agent-hub/project.json, asks for the user's approval like an
environment change. Words that are only data do not count: the arguments of a grep or rg and
the message of a git commit, when every command of the line is one acting_text knows and nothing in it is expanded or
redirected (a message built with `$(cat <<EOF)` still counts). env_approve.py itself refuses an approval typed in a headless session.
Not stopped: an agent that assembles such a path at run time (string concatenation, an interpreter), types assembled
text into an interactive terminal, or sets CLAUDE_CODE_ENTRYPOINT for a session it starts can approve itself. It is not
a defence against a determined attacker on the same account.
"""
import hashlib
import json
import os
import re
import shlex
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402
import _state  # noqa: E402
import env_approve  # noqa: E402
import git_guard  # noqa: E402
from _common import read_stdin_json  # noqa: E402

JS_PM = {"npm", "pnpm", "yarn", "bun"}
LOCAL_TOOLS = {"prisma", "shadcn", "vitest", "tsc", "eslint", "prettier", "playwright", "tsx", "next", "drizzle-kit", "openspec",
               "jest", "@playwright/test", "vite", "turbo", "nx", "esbuild", "ts-node", "knip", "depcheck", "stylelint", "tailwindcss"}
VERSION_MANAGERS = {"nvm", "fnm", "volta", "asdf", "mise", "pyenv", "rbenv", "fvm", "sdk", "rustup"}
VM_VERBS = {"install", "uninstall", "use", "global", "default", "pin", "local", "alias", "update", "upgrade"}
CONTAINER_SUBS = {"rm", "prune", "stop", "kill", "restart", "run", "pull", "push", "rmi"}
CONTAINER_VERBS = {"run", "rm", "stop", "kill", "restart", "pull", "prune", "volume", "network", "system", "rmi", "push"}
COMPOSE_VERBS = {"up", "down", "rm", "stop", "restart", "kill", "pull"}
SYSTEM_PROGS = {"launchctl", "systemctl", "service", "crontab", "defaults", "chsh", "networksetup", "scutil",
                "pmset", "softwareupdate", "xcode-select", "pkill", "killall", "createdb", "dropdb", "initdb",
                "pg_ctl", "pg_ctlcluster", "redis-server", "mysqld", "colima"}
REMOTE_SRC = re.compile(r"^(https?:|git\+|github:|gitlab:|bitbucket:|file:|link:)|\.tgz($|\?)")
GH_SHORTHAND = re.compile(r"^[\w.-]+/[\w.-]+(#\S*)?$")
SHELL_KW = {"if", "then", "else", "elif", "do", "while", "until", "!"}
PKG_SYSTEM = {"apt", "apt-get", "yum", "dnf"}
PKG_VERBS = {"install", "reinstall", "remove", "purge", "upgrade", "dist-upgrade", "autoremove"}
PROFILE_TOK = re.compile(r"^(~|\$HOME|/Users/[^/\s]+|/home/[^/\s]+)/\.(zshrc|zprofile|zshenv|bashrc|bash_profile|profile|npmrc|gitconfig|ssh/[^\s]+)$")
ENV_BASE = re.compile(r"\.env(?:rc|\.[\w.-]+)?")
EXAMPLE_SUFFIX = {"example", "sample", "template"}
DEST_ONLY = {"cp", "install", "ln"}
FILE_WRITERS = {"tee", "cp", "mv", "rm", "install", "ln", "truncate"}
KUBE_VERBS = {"apply", "delete", "replace", "patch", "create", "scale", "rollout"}
OTHER_PKG = {"port", "snap", "mas"}
OTHER_PKG_VERBS = PKG_VERBS | {"uninstall", "refresh", "selfupdate", "purchase", "get"}
FORGE = re.compile(r"env-ok-[0-9a-f]{8}|pending/[0-9a-f]{8}(?![\w.-])|agent-hub-moments|agent-hub-batch|agent-hub-green"
                   r"|agent-hub[/\\]+confirm\b"   # scripts/feature.py's confirmations, also reached from inside the agent-hub folder
                   r"|agent-hub(?![\w-])[\s\S]*(?<![\w./-])(?:\./)?confirm/(?:done|close|pending)/"
                   r"|approve\s+batch\s+[\"'\\]*(?:[0-9a-f]{7}|\$[\w({]|`)", re.I)
CONFIRM_SENT = re.compile(r"ch(?:\u1ed1|o)t\s+(?:done|\u0111\u00f3ng|dong)\s+[\"'\\]*(?:[0-9a-f]{8}|\$[\w({]|`)", re.I)
CONFIRM_CALL = re.compile(r"\b(?:confirmed_by_user|confirmation_path|confirm_folder)\b")
SESSION_INPUT = re.compile(r"(?<!\.)\bclaude|\bsend-keys\b|\bosascript\b")   # `~/.claude` is a folder, not the program
CODE_APPROVAL = re.compile(r"(?<![\w-])" + env_approve.CODE_PHRASE, re.I)
APPROVE_HOOK = r"(?<!test_)env_approve\b"
RUNS_APPROVE_HOOK = re.compile(
    r"\bpython[\d.]*\b(?:[^|;&\n]*|[^|;&\n]*(?:<<|\s-\w*c\b)[\s\S]*)" + APPROVE_HOOK   # an argument, stdin, -c or a heredoc
    + r"|" + APPROVE_HOOK + r"[^;&\n]*\|\s*(?:\S*/)?python"   # piped into the interpreter
    r"|(?:^|[|;&(\n])\s*(?:\S*/)?" + APPROVE_HOOK)   # run directly
PLAIN_TOKEN = re.compile(
    r"""(?P<end>&&|\|\||[|;\n])|[ \t]+|2>(?:/dev/null|&1)(?=[ \t\n;|]|$)"""
    r"""|(?P<word>(?:[\w./:,@%+~=-]|'[^']*'|"(?:[^"$`\\]|\\[^\n])*")+)""")   # nothing here expands, redirects to a file or runs text
SEARCHES = {"grep", "egrep", "fgrep", "rg"}
SEARCH_OPTION = re.compile(   # not --pre, --hostname-bin, --filter, --pager, --view or -Q, which start a program
    r"-[A-PR-Za-z0-9]+|--(?:include|exclude|exclude-dir|glob|type|files-with-matches|count|ignore-case|line-number|fixed-strings"
    r"|word-regexp|hidden|no-ignore|color|no-heading|context)(?:=.*)?", re.S)
INERT = {"cd", "head", "tail", "wc"}
INERT_GIT = {"add", "status", "diff", "log"}
COMMIT_OPTIONS = {"-a", "-q", "-s", "--all", "--quiet", "--signoff", "--amend", "--no-edit", "--allow-empty", "--"}
BATCH_PROMPT = re.compile(r"\s*approve\s+batch\b\s*\S*\s*", re.I)
PROMPT_TOOLS = {"CronCreate": "prompt", "ScheduleWakeup": "prompt", "SendMessage": "message"}
FILE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
TTL_S = 30 * 60
DEVOPS_EXEMPT = {"docker", "docker-compose", "podman", "podman-compose", "kubectl", "pkill", "killall"}
LSOF_KILL = re.compile(r"\bkill\b[^|;&\n]*(\$\(|`)\s*(lsof|pgrep)\b|\b(lsof|pgrep)\b[^|;&\n]*\|\s*xargs\s+(\S+\s+)*kill\b")
REMOTE_PIPE = re.compile(r"\b(curl|wget)\b[^|;&\n]*\|\s*(sudo\s+(-\S+\s+)*)?(ba|z|da|k)?sh\b")
WHICH_SUB = re.compile(r"\$\(\s*(?:which|command\s+-v|type\s+-p)\s+([\w./-]+)\s*\)")
CTX = {"cwd": "", "devops": False, "venv": False}
N_FUNC = re.compile(r"(?:^|[\n;])[ \t]*(?:function[ \t]+n(?:[ \t]*\([ \t]*\))?|n[ \t]*\([ \t]*\))\s*\{")   # a top-level `n() {` or `function n {`
N_WORD = re.compile(r"(?<![\w$./-])n(?![\w.(/-])")   # the bare word n
PROFILE_WRITE = re.compile(
    r">>?\s*[\"']?(~|\$HOME|/Users/[^/\s]+|/home/[^/\s]+)/\.(zshrc|zprofile|zshenv|bashrc|bash_profile|profile|npmrc|gitconfig|ssh/)")
REDIRECT = re.compile(r">>?\|?\s*([^\s;&|<>()]+)")
SQL_DDL = re.compile(r"\b(create|drop)\s+(database|role|user|extension)\b", re.I)
WRAP = git_guard.WRAP | {"timeout", "stdbuf", "caffeinate", "arch", "nice", "ionice"}
WRAP_ARG = {"sudo": git_guard.SUDO_ARG, "env": {"-u", "--unset", "-C", "--chdir"}, "timeout": {"-s", "--signal", "-k", "--kill-after"},
            "nice": {"-n", "--adjustment"}, "caffeinate": {"-t", "-w"}}
CD_SETTINGS = re.compile(r"""\bcd[ \t]+["']?([^\s;&|"']*\.agent-hub)/?["']?(?=\s*(?:&&|;|\n|$))""")
GATE_KEY = "feature_gate_from"   # project.json: sets started before this date skip the feature gate
SHELL_WRITE = re.compile(r">(?!\s*(?:/dev/null|&))|\bsed\b[^|;&\n]*\s-i|\btee\b|\b(?:mv|cp)\b|\b(?:python|node|ruby|perl)[\d.]*\b")
DURATION = re.compile(r"\d+(\.\d+)?[smhd]?")
PIPE_TO_SHELL = re.compile(r"^\s*(?:echo|printf)\s+(.*?)\|\s*(?:\S*/)?(?:ba|z|da)?sh\b(?:\s+-\w+)*\s*$", re.S)
SHELL_HEREDOC = re.compile(r"(?:^|[\n;&|]\s*)(?:\S*/)?(?:ba|z|da)?sh\b[^\n<]*<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n(.*?)\n[ \t]*\1[ \t]*(?:\n|$)", re.S)
EVAL_FLAG = re.compile(r"-[A-Za-z]*[ceE]|--eval")
EVAL_CALL = re.compile(r"os\.system|os\.popen|subprocess|execSync|execFileSync|child_process|\bspawn|\bsystem\s*\(|\bexec\s*\(|\bpopen")
STR_LIT = re.compile(r"'([^'\n]*)'|\"([^\"\n]*)\"")
EXEC_FLAGS = {"-exec", "-execdir", "-ok", "-okdir"}
PIP_DEST = ("--target", "-t", "--prefix", "--root")


def positional(args):
    return [a for a in args if not a.startswith("-")]


def local_tool(name):
    """True when the tool is a bin under node_modules/.bin or a dependency in package.json, near the payload cwd."""
    base = name.split("/")[-1] if name.startswith("@") else name.split("@")[0]
    base = re.sub(r"@[^/@]+$", "", name) if name.startswith("@") else base
    d = CTX["cwd"]
    for _ in range(4):
        if not d:
            return False
        if os.path.exists(os.path.join(d, "node_modules", ".bin", base.split("/")[-1])):
            return True
        try:
            with open(os.path.join(d, "package.json"), encoding="utf-8") as fh:
                pkg = json.load(fh)
            if any(base in (pkg.get(k) or {}) for k in ("dependencies", "devDependencies")):
                return True
        except (OSError, ValueError, AttributeError):
            pass
        parent = os.path.dirname(d)
        if parent == d:
            return False
        d = parent
    return False


def protected_file(tok):
    """A shell profile or a .env file (not .env.example, .env.sample, .env.template): what a write must not touch unasked."""
    if PROFILE_TOK.match(tok):
        return "a shell profile or user config file"
    base = os.path.basename(tok)
    if ENV_BASE.fullmatch(base) and not set(base.split(".")) & EXAMPLE_SUFFIX:
        return "a .env file"
    return None


def settings_file(tok, sources=()):
    """True when a write to `tok` changes a .agent-hub/project.json, which holds the start date of the feature gate. `sources`
    name the files copied or moved into `tok` when it is that folder."""
    path = os.path.normpath(os.path.join(CTX["cwd"], tok))
    if os.path.basename(path) == ".agent-hub":
        return any(os.path.basename(source) == "project.json" for source in sources)
    return os.path.basename(path) == "project.json" and os.path.basename(os.path.dirname(path)) == ".agent-hub"


def gate_of(text):
    try:
        return json.loads(text).get(GATE_KEY)
    except (ValueError, AttributeError):
        return None


def moves_gate(path, tool_input):
    """True when the Write or Edit call on a project.json changes the start date of the feature gate."""
    if os.path.basename(path) != "project.json" or os.path.basename(os.path.dirname(path)) != ".agent-hub":
        return False
    try:
        with open(path, encoding="utf-8") as fh:
            before = fh.read()
    except (OSError, ValueError):
        before = ""
    after = tool_input.get("content")
    if not isinstance(after, str):
        after = before
        for edit in tool_input.get("edits") or [tool_input]:
            old, new = edit.get("old_string"), edit.get("new_string")
            if old and isinstance(new, str):
                after = after.replace(old, new, -1 if edit.get("replace_all") else 1)
    return gate_of(before) != gate_of(after)


def js_pm(prog, rest):
    """npm, pnpm, yarn, bun: a project dependency passes, a global or config or remote-code step asks."""
    flags = {a for a in rest if a.startswith("-")}
    pos = positional(rest)
    verb = pos[0] if pos else ""
    if flags & {"--global", "--global=true", "--location=global"} or any(re.fullmatch(r"-[A-Za-z]*[gG][A-Za-z]*", f) for f in flags) or verb == "global" or (
            prog in {"yarn", "pnpm", "npm"} and verb == "config" and len(pos) > 1 and pos[1] in {"set", "delete"}):
        return "%s global or config change alters the machine, not the project" % prog
    if verb == "link" and prog in {"npm", "yarn"}:
        return "%s link changes the global package folder" % prog
    if verb in {"add", "install", "i", "update", "upgrade", "up"}:
        for a in pos[1:]:
            if REMOTE_SRC.search(a) or (GH_SHORTHAND.match(a) and not a.startswith((".", "/", "~"))):
                return "dependency from a URL, git or file source skips the registry (%s)" % a[:60]
    if verb in {"dlx", "x"}:
        return "%s %s downloads and runs remote code" % (prog, verb)
    if verb == "exec" and len(pos) > 1 and not ({"--no", "--no-install"} & flags) and not (pos[1] in LOCAL_TOOLS or local_tool(pos[1])):
        return "%s exec may download and run remote code" % prog
    return None


def npx(rest):
    flags = {a for a in rest if a.startswith("-")}
    if "--no-install" in flags or "--no" in flags:
        return None
    pos = positional(rest)
    name = pos[0] if pos else ""
    base = re.sub(r"@[^/@]+$", "", name) if name.startswith("@") else name.split("@")[0]
    if {"-y", "--yes"} & flags or "@latest" in name or not (base in LOCAL_TOOLS or local_tool(base)):
        return "npx %s may download and run remote code; add the tool to the project or use --no-install" % (name or "")
    return None


def inside_project(rest):
    """pip install --target, --prefix or --root with a relative path, or one under the project cwd: files stay in the project."""
    for i, a in enumerate(rest):
        for f in PIP_DEST:
            v = a[len(f) + 1:] if a.startswith(f + "=") else (rest[i + 1] if a == f and i + 1 < len(rest) else None)
            if v and ".." not in v.split("/") and (not v.startswith(("/", "~", "$")) or (
                    CTX["cwd"] and v.startswith(CTX["cwd"].rstrip("/") + "/"))):
                return True
    return False


def find_exec(rest):
    """The commands after -exec, -execdir, -ok or -okdir of a find, one per line."""
    subs = []
    for i, a in enumerate(rest):
        if a in EXEC_FLAGS:
            end = next((k for k in range(i + 1, len(rest)) if rest[k] in {";", "\\;", "+"}), len(rest))
            subs.append(" ".join(shlex.quote(w) for w in rest[i + 1:end]))
    return "\n".join(subs)


def oneliner(rest):
    """Quoted strings of a -c/-e one-liner that calls system, exec or subprocess: each alone, and all joined (an argv list)."""
    if not any(EVAL_FLAG.fullmatch(a) for a in rest):
        return []
    lits = [x or y for a in rest if EVAL_CALL.search(a) for x, y in STR_LIT.findall(a)]
    return lits + [" ".join(lits)] if lits else []


def pip_like(prog, rest, seg):
    pos = positional(rest)
    if not pos or pos[0] not in {"install", "uninstall"}:
        return None
    if CTX["venv"] or "venv" in seg[0] or any("venv" in t or "site-packages" in t for t in seg):
        return None
    if prog != "pipx" and inside_project(rest):
        return None
    if prog == "pipx" or "--user" in rest or "--break-system-packages" in rest:
        return "%s %s installs outside any project environment" % (prog, pos[0])
    return "%s %s without a virtualenv changes the interpreter's packages" % (prog, pos[0])


def system_read_only(prog, rest):
    verb = (positional(rest) or [""])[0]
    return ((prog == "scutil" and "--get" in rest) or (prog == "pmset" and "-g" in rest)
            or (prog == "defaults" and verb in {"read", "read-type", "domains", "find"})
            or (prog == "crontab" and "-l" in rest)
            or (prog == "colima" and verb in {"status", "list", "version"})
            or (prog == "launchctl" and verb in {"list", "print", "blame", "version"})
            or (prog == "systemctl" and verb in {"status", "is-active", "is-enabled", "list-units", "show", "cat"})
            or (prog == "service" and "status" in rest))


def test_stack(rest):
    """Every -f/--file compose file has a basename with `test` or `e2e`: the local test stack. -p never counts."""
    files = []
    for i, a in enumerate(rest):
        if a in {"-f", "--file"} and i + 1 < len(rest):
            files.append(rest[i + 1])
        elif a.startswith("--file="):
            files.append(a[len("--file="):])
    return bool(files) and all(any(w in os.path.basename(f).lower() for w in ("test", "e2e")) for f in files)


def check_seg(prog, rest, seg):
    prog = re.sub(r"^(pip|python)\d[\d.]*$", r"\1", prog)
    verb = (positional(rest) or [""])[0]
    if CTX["devops"] and prog in DEVOPS_EXEMPT:
        return None
    if prog in JS_PM:
        return js_pm(prog, rest)
    if prog in {"npx", "bunx"}:
        return npx(rest)
    if prog == "uvx" or (prog == "pipx" and verb == "run"):
        return "%s downloads and runs remote code" % prog
    if prog == "find":
        sub = find_exec(rest)
        return scan(sub, 1) if sub else None
    if prog == "corepack":
        if verb in {"enable", "disable", "prepare", "use", "install", "up"} or "@" in verb:
            return "corepack changes or downloads a package-manager version on the machine"
        if verb in JS_PM:
            rest_pm = list(rest)
            rest_pm.remove(verb)
            return js_pm(verb, rest_pm)
        return None
    if prog in {"pip", "pip3", "pipx"}:
        return pip_like(prog, rest, seg)
    if prog in {"python", "python3"} and rest[:2] == ["-m", "pip"]:
        return pip_like("pip", rest[2:], seg)
    if prog == "uv" and verb == "tool":
        return "uv tool installs a program for the whole user"
    if prog == "uv" and verb == "pip" and not os.path.isdir(os.path.join(CTX["cwd"], ".venv")):
        return pip_like("pip", rest[rest.index("pip") + 1:], seg)
    if prog == "deno" and verb == "install" and {"-g", "--global"} & set(rest):
        return "deno install --global adds a program outside the project"
    if prog in PKG_SYSTEM and verb in PKG_VERBS:
        return "%s %s changes system packages" % (prog, verb)
    if prog == "brew" and verb in {"install", "uninstall", "reinstall", "upgrade", "tap", "untap", "link", "unlink",
                                   "services", "pin", "cleanup", "autoremove", "bundle"}:
        if {"--dry-run", "-n"} & set(rest):
            return None
        return "brew %s changes system packages or services" % verb
    if prog in {"gem", "cargo"} and verb == "install":
        return "%s install adds a program outside the project" % prog
    if prog == "go" and (verb == "install" or (verb == "env" and "-w" in rest)):
        return "go %s changes the machine's Go setup" % verb
    if prog in {"flutter", "dart"} and (verb in {"upgrade", "downgrade", "channel", "config"} or rest[:3] == ["pub", "global", "activate"]):
        return "%s %s changes the SDK or global tools" % (prog, verb)
    if prog in VERSION_MANAGERS and verb in VM_VERBS:
        return "%s %s changes a tool or runtime version" % (prog, verb)
    if prog in {"docker", "podman"}:
        if verb in {"container", "image"} and CONTAINER_SUBS & set(rest):
            return "%s %s starts, stops or removes containers or images" % (prog, verb)
        if verb == "compose" and any(a in COMPOSE_VERBS for a in rest):
            return None if test_stack(rest) else "%s compose starts, stops or removes containers, images or volumes" % prog
        if verb in CONTAINER_VERBS and positional(rest)[:2] not in (["volume", "ls"], ["volume", "list"]):
            return "%s %s starts, stops or removes containers, images or volumes" % (prog, verb)
    if prog in {"docker-compose", "podman-compose"} and any(a in COMPOSE_VERBS for a in rest):
        return None if test_stack(rest) else "%s starts, stops or removes containers" % prog
    if prog == "kubectl" and verb in KUBE_VERBS:
        return "kubectl %s changes a cluster" % verb
    if prog in OTHER_PKG and verb in OTHER_PKG_VERBS:
        return "%s %s changes system packages" % (prog, verb)
    if prog == "nix-env" and not {"-q", "--query"} & set(rest):
        return "nix-env changes the user's installed packages"
    if prog == "n" and verb and verb not in {"ls", "ls-remote", "which", "prefix", "doctor", "help", "bin"}:
        return "n %s changes the Node version on the machine" % verb
    if prog == "direnv" and verb in {"allow", "permit", "grant"}:
        return "direnv %s trusts and loads a .envrc into the shell" % verb
    if prog in SYSTEM_PROGS:
        return None if system_read_only(prog, rest) else "%s changes system services, settings or shared databases" % prog
    if prog == "git":
        args = list(rest)
        while args and args[0].startswith("-"):
            args = args[2:] if args[0] in {"-c", "-C", "--git-dir", "--work-tree"} else args[1:]
        if args[:1] == ["config"] and {"--global", "--system"} & set(args):
            return "git config --global changes the user's Git setup"
    if prog == "chmod" and any(a == "--recursive" or re.fullmatch(r"-[A-Za-z]*R[A-Za-z]*", a) for a in rest):
        return "recursive chmod changes permissions broadly"
    if prog == "chown":
        return "chown changes file ownership"
    if prog in {"psql", "mysql"} and SQL_DDL.search(" ".join(rest)):
        return "%s creates or drops a database, role or extension" % prog
    if prog in {"python", "python3", "perl", "ruby", "node"} and any(
            protected_file(w) for w in re.findall(r"[\w./~-]*\.env[\w.-]*", " ".join(rest))) and re.search(
            r"write|\bsystem\b|['\"][wa]\+?['\"]|print\s*>", " ".join(rest)):
        return "%s script writes a .env file" % prog
    if prog in {"python", "python3", "perl", "ruby", "node"}:
        for lit in oneliner(rest):
            why = scan(lit, 1)
            if why:
                return why
    in_place = prog in {"sed", "perl"} and any(re.match(r"-[A-Za-z]*i", a) or a.startswith("--in-place") for a in rest)
    if prog in FILE_WRITERS or in_place:
        targets = [a for a in rest if not a.startswith("-")]
        for a in targets[-1:] if prog in DEST_ONLY else targets:
            what = protected_file(a)
            if what:
                return "%s changes %s (%s)" % (prog, what, a[:50])
            if settings_file(a, targets[:-1] if prog in ("cp", "mv", "install") else ()):
                return "%s changes the project settings (%s)" % (prog, a[-50:])
    return None


def unquoted(line, pos):
    head = line[:pos]
    return head.count("'") % 2 == 0 and head.count('"') % 2 == 0


def plain(line):
    """The line with quoted strings replaced by `Q`; a quoted redirect target (`> ".env"`) keeps its text."""
    out, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if c == "\\" and i + 1 < n:
            out.append(line[i:i + 2])
            i += 2
        elif c in "'\"":
            j = i + 1
            while j < n and line[j] != c:
                j += 2 if (c == '"' and line[j] == "\\") else 1
            out.append(line[i + 1:j] if re.search(r">>?\s*$", "".join(out)) else "Q")
            i = j + 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def defines_n(code):
    """True when the command defines its own shell function `n` before any other use of the word, so a bare `n` is not the version manager."""
    m = N_FUNC.search(code)
    if not m:
        return False
    head = code[:m.start()]
    return (unquoted(code, m.start()) and head.count("(") == head.count(")") and not N_WORD.search(head)
            and not re.search(r"\bunset\b[^;\n]*[ \t]n\b", code))


def scan(text, depth=0, own_n=False):
    if depth > 3:
        return None
    for m in SHELL_HEREDOC.finditer(text):
        why = scan(m.group(2), depth + 1)
        if why:
            return why
    lines, subs = git_guard.split_lines(text)
    own_n = own_n or defines_n("\n".join(lines))
    for sub in subs:
        why = scan(sub, depth + 1, own_n)   # a substitution sees the functions of its shell; `bash -c` does not
        if why:
            return why
    for line in lines:
        bare = plain(line)
        m = PROFILE_WRITE.search(bare)
        if m:
            return "writes to a shell profile or user config file (%s)" % m.group(0).strip()[:50]
        if any(protected_file(t) for t in REDIRECT.findall(bare)):
            return "writes to a .env file (secrets and local settings)"
        if any(settings_file(t) for t in REDIRECT.findall(bare)):
            return "writes to the project settings (.agent-hub/project.json)"
        m = PIPE_TO_SHELL.match(line)
        if m:
            try:
                words = shlex.split(m.group(1))
            except ValueError:
                words = []
            while words and words[0].startswith("-"):
                words.pop(0)
            why = scan(" ".join(words).replace("\\n", "\n"), depth + 1)
            if why:
                return why
        m = REMOTE_PIPE.search(line)
        if m and unquoted(line, m.start()):
            return "pipes a downloaded script into a shell"
        m = LSOF_KILL.search(line)
        if m and unquoted(line, m.start()):
            return "kill of whatever process holds a port or matches a name"
        CTX["venv"] = bool(re.search(r"(^|[;&|]\s*)(source|\.)\s+\S*activate\b|\bVIRTUAL_ENV=", line))
        line = WHICH_SUB.sub(r"\1", line)
        for name, value in re.findall(r"(?:^|[;&]\s*)(\w+)=([\w./-]+)\s*(?=;|&&|$)", line):
            line = re.sub(r"\$\{?%s\}?" % name, value, line)
        for seg in git_guard.segments(line):
            j = 0
            while j < len(seg):
                t = seg[j]
                if re.fullmatch(r"\w+=.*", t) or t in WRAP or t in SHELL_KW or t == "doas":
                    if t in {"sudo", "doas"}:
                        return "sudo runs with root rights"
                    j += 1
                elif t.startswith("-") and j > 0:
                    j += 2 if t in WRAP_ARG.get(seg[j - 1], ()) else 1
                elif j > 0 and DURATION.fullmatch(t) and "timeout" in seg[:j]:
                    j += 1
                else:
                    break
            if j >= len(seg):
                continue
            prog = os.path.basename(seg[j])
            rest = seg[j + 1:]
            if own_n and seg[j] == "n" and all(t in SHELL_KW for t in seg[:j]):
                continue   # the command's own function; `command n`, `sudo n` or a path still reach the real one
            if prog in git_guard.SHELLS:
                k = next((x for x, a in enumerate(rest) if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", a)), None)
                h = next((x for x, a in enumerate(rest) if a.startswith("<<<")), None)
                if k is not None and k + 1 < len(rest):
                    why = scan(rest[k + 1], depth + 1)
                elif h is not None:
                    why = scan(rest[h][3:] or (rest[h + 1] if h + 1 < len(rest) else ""), depth + 1)
                else:
                    why = None
            elif prog == "eval":
                why = scan(" ".join(rest), depth + 1)
            else:
                why = check_seg(prog, rest, seg[j:])
            if why:
                return why
    return None


def normalized(cmd):
    return " ".join(cmd.split())


def digest(cmd):
    return hashlib.sha256(normalized(cmd).encode("utf-8")).hexdigest()


def marker_path(cmd):
    return os.path.join(_state.state_dir(), "env-ok-" + digest(cmd))


def approved(cmd):
    """AGENT_HUB_ENV_OK=1, or a fresh one-shot marker written after the user's yes (consumed here)."""
    if os.environ.get("AGENT_HUB_ENV_OK", "").strip() == "1":
        return True
    try:
        path = marker_path(cmd)
        fresh = time.time() - os.stat(path).st_mtime <= TTL_S
        os.unlink(path)
        return fresh
    except (OSError, ValueError):
        return False


def submits_code(cmd):
    """True when a command that can feed a Claude session holds an `ok <code>` approval or a feature confirmation."""
    text = unicodedata.normalize("NFC", cmd)
    return bool(SESSION_INPUT.search(cmd) and (CODE_APPROVAL.search(text) or CONFIRM_SENT.search(text)))


def forges(text, is_command):
    """True when a path or a command names an approval record, runs env_approve.py, calls the confirmation code of
    scripts/feature.py or submits an approval."""
    if FORGE.search(text) or (is_command and (RUNS_APPROVE_HOOK.search(text) or CONFIRM_CALL.search(text) or submits_code(text))):
        return True
    try:
        return _state.state_dir() in text
    except (OSError, ValueError):
        return False


def acting_words(words):
    """The words of one simple command without a search's arguments and a commit's messages; None for a command not known to be inert."""
    if not words or words[0] in INERT:
        return words
    if words[0] in SEARCHES:
        return words[:1] if all(SEARCH_OPTION.fullmatch(w) for w in words[1:] if w.startswith("-")) else None
    verb = 3 if words[1:2] == ["-C"] else 1
    if words[0] != "git" or len(words) <= verb:
        return None
    if words[verb] in INERT_GIT:
        return words
    if words[verb] != "commit":
        return None
    kept, rest = words[:verb + 1], iter(words[verb + 1:])
    for word in rest:
        if re.fullmatch(r"-[aqs]*m|--message", word):
            next(rest, None)
        elif re.match(r"-[aqs]*m|--message=", word):
            continue
        elif word.startswith("-") and word not in COMMIT_OPTIONS:
            return None
        else:
            kept.append(word)
    return kept


def acting_text(cmd):
    """cmd without the words that are only data, or cmd itself unless every part of it is plain and inert."""
    commands, at = [[]], 0
    while at < len(cmd):
        token = PLAIN_TOKEN.match(cmd, at)
        if not token:
            return cmd
        at = token.end()
        if token["end"]:
            commands.append([])
        elif token["word"]:
            commands[-1] += shlex.split(token["word"])
    kept = [acting_words(words) for words in commands]
    return cmd if None in kept else "\n".join(" ".join(words) for words in kept)


def record_pending(cmd):
    try:
        folder = os.path.join(_state.state_dir(), "pending")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, digest(cmd)[:8]), "w", encoding="utf-8") as fh:
            fh.write(normalized(cmd))
    except (OSError, ValueError):
        pass


def deny(reason, system_message=None):
    out = {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}
    if system_message:
        out["systemMessage"] = system_message
    return json.dumps(out, ensure_ascii=False)


def deny_envelope(why, cmd, shown=None):
    record_pending(cmd)
    return deny("agent-hub environment guard: %s. A library of the project needs no question; an environment change "
                "does. Do not retry or work around it: return needs_user_input with reason: "
                "environment_change_approval, naming this command and the approval code %s. The user answers with "
                "a message that holds only `ok %s`, typed in an interactive session (one run by `claude -p` or the SDK "
                "cannot approve); then the command is allowed once."
                % (why, digest(cmd)[:8], digest(cmd)[:8]),
                "Environment change blocked: %s. Only an interactive session can approve, not `claude -p` or the SDK. "
                "To allow it once, send a message holding only: ok %s" % (normalized(shown or cmd)[:200], digest(cmd)[:8]))


def main():
    if _state.blocks_off():
        return 0
    data = read_stdin_json()
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    if os.environ.get("AGENT_HUB_ENV_OK", "").strip() == "1":
        return 0
    queued = tool_input.get(PROMPT_TOOLS.get(data.get("tool_name"), ""))
    if isinstance(queued, str) and (BATCH_PROMPT.fullmatch(queued) or env_approve.only_approvals(queued)
                                    or env_approve.CONFIRMATION.fullmatch(unicodedata.normalize("NFC", queued))):
        sys.stdout.write(deny("agent-hub environment guard: only the user gives an approval, by typing it. Return "
                              "needs_user_input and ask for it.") + "\n")
        return 0
    cmd = tool_input.get("command")
    if isinstance(cmd, str) and cmd:
        target = cmd
    else:
        target = tool_input.get("file_path") or tool_input.get("notebook_path")
        if not isinstance(target, str) or not target:
            return 0
        cmd = None
    if forges(target, bool(cmd)) and (cmd is None or forges(acting_text(cmd), True)):
        sys.stdout.write(deny("agent-hub environment guard: the approval files are written only by the user's own "
                              "approval message, typed in an interactive session; do not touch them or submit one. Return needs_user_input with reason: "
                              "environment_change_approval instead.") + "\n")
        return 0
    if cmd is None:
        what = None
        if data.get("tool_name") in FILE_TOOLS:
            what = protected_file(target) or ("the %s of project.json" % GATE_KEY if moves_gate(target, tool_input) else None)
        if what and not approved(target):
            tool = data.get("tool_name")
            sys.stdout.write(deny_envelope("%s writes %s" % (tool, what), target, "%s %s" % (tool, target)) + "\n")
        return 0
    kind = data.get("agent_type")
    CTX["devops"] = kind in {"devops", "agent-hub:devops"}
    cwd = data.get("cwd")
    CTX["cwd"] = cwd if isinstance(cwd, str) else os.getcwd()
    moved = CD_SETTINGS.search(cmd)   # `cd .agent-hub && ... > project.json`
    if moved:
        CTX["cwd"] = os.path.join(CTX["cwd"], moved.group(1))
    try:
        why = scan(cmd)
    except Exception:
        return 0
    if not why and GATE_KEY in cmd and "project.json" in cmd and SHELL_WRITE.search(acting_text(cmd)):
        why = "the command may write the %s of project.json" % GATE_KEY
    if why and not approved(cmd):
        sys.stdout.write(deny_envelope(why, cmd) + "\n")
    return 0


if __name__ == "__main__":
    _common.utf8_stdio()
    sys.exit(main())
