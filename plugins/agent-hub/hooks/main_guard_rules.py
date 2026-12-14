#!/usr/bin/env python3
"""main_guard_rules.py: is this main-thread tool call one of the known habits G06 forbids? Pure functions; the PreToolUse entry script that uses them comes later.

Threat model: this guard stops the habits and accidents of a well-meaning main thread; it is not a boundary against an adversary.
A call is ALLOWED unless it matches a known violation category; evasion by obscure syntax (computed names, PATH tricks) is out of scope.
Categories: V1 edit outside scratch, memory and plans; V2 shell file write; V3 git or hosting state change; V4 install, process or environment change; V5 test, lint, build or check run; V6 interpreter that writes or executes; V7 running a program main wrote to scratch.

`classify(payload)` returns `(verdict, category, reason)` for a PreToolUse payload of the main thread (no agent_id, no agent_type,
`_state.agent_role`): verdict `allow` or `deny`, category `V1`..`V7`, `ok` or `not_main`. `deny_message(category, reason)` is the one-line text.
`override(payload, env)` is true when the user switched the guard off for this turn: AGENT_HUB_DIRECT=1 in the hook's own
environment, or a direct phrase in the last real user prompt of `transcript_path`. Never a marker file an agent could write.
Beside git_guard.py and runners.py, whose shell splitter and check predicate it shares.
"""
import ast
import json
import os
import re
import sys
import tempfile
import warnings

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _state  # noqa: E402
import git_guard  # noqa: E402
import runners  # noqa: E402

WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
CTX_EXEC = "mcp__plugin_context-mode_context-mode__ctx_execute"
CTX_BATCH = "mcp__plugin_context-mode_context-mode__ctx_batch"
CATEGORIES = {"V1": "edit outside scratch, memory and plans", "V2": "file write", "V3": "git or hosting state change",
              "V4": "install, process or environment change", "V5": "test, lint, build or check run",
              "V6": "interpreter that writes or executes", "V7": "program written to scratch"}
NEXT_STEP = {"V1": "implement", "V2": "implement", "V3": "implement", "V4": "devops", "V5": "test", "V6": "implement", "V7": "test"}
PRIORITY = ["V5", "V3", "V2", "V4", "V6", "V7", "V1"]

PY_NAME = re.compile(r"(?:python|py)\d*(?:\.\d+)*")
SHELL_NAME = re.compile("|".join(sorted(git_guard.SHELLS)))
NODE_NAME = re.compile(r"node|nodejs")
RUBY_NAME = re.compile(r"ruby|perl")
SCRATCH_VARS = {"TMPDIR", "TMP", "TEMP", "TMPD", "TD", "SCRATCH", "SCRATCHPAD", "SCR", "SP"}
NULL_FILES = {"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty", "/dev/fd/1", "/dev/fd/2"}
UNKNOWN_CWD = "/?unknown"
REDIRECT = re.compile(r"^(?:\d*|&)(<>|>>?\|?)(.*)$")
FD_DUP = re.compile(r"\d*>&(?:\d+|-)")
REV_BRACE = re.compile(r"@\{[^}\s]*\}")
VAR_REF = re.compile(r"\$(?:(\w+)|\{(\w+)\})")
FIND_TOKENS = {"{}": "__FB__", "\\;": "__FS__", "\\(": "__LP__", "\\)": "__RP__"}
FIND_ESC = re.compile(r"(?<=\s)(?:\{\}|\\;|\\[()])(?=\s|$)")
FIND_END = {"__FS__", "+"}
QUOTED_STR = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
BACKGROUND = re.compile(r"(?<![&>|<])&\s*(?:$|[;)])")
ASSIGN = re.compile(r"[A-Za-z_]\w*=.*")
DOTENV = re.compile(r"\.env[\w.-]*|[\w-]+\.env")
OUT_FLAG = re.compile(r"-[A-Za-z]*o\S*|--output\S*")
SED_ADDR = re.compile(r"\$|[+~]?\d+(?:~\d+)?")
SED_PLAIN = set("pdDgGhHnNxP=zF{}")
AWK_WRITE = re.compile(r"print[f]?\b[^}]*[>|]")
AWK_REGEX_AFTER = set("{;(,!~&|=<>\n")
SCRATCH_HINT = re.compile(r"/tmp|tmpdir|tempfile|tempdir|mkdtemp|mktemp|scratch|cm-tmp|\$TMP", re.I)
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1[^\n]*\n(.*?)(?:\n[ \t]*\2[ \t]*(?:\n|$)|$)", re.S)   # an unterminated body (a cut-off command) still counts
PY_FLAGS_VALUE = {"-W", "-X"}
XARGS_VALUE = {"-n", "-L", "-P", "-s", "-I", "-d", "-E", "-a"}
XARGS_MUTATE = {"rm", "mv", "cp", "chmod", "chown", "touch", "mkdir", "truncate", "tee", "unlink", "rmdir", "ln"}

GIT_STATE = {"add", "commit", "push", "pull", "merge", "rebase", "reset", "checkout", "switch", "restore", "cherry-pick", "clean", "rm", "mv",
             "revert", "init", "clone", "am", "update-ref", "filter-branch", "gc", "prune"}
GIT_BRANCH_WRITE = re.compile(r"-[dDmMcCfu]|--(?:delete|move|copy|force|set-upstream|unset-upstream|edit-description)\S*")
GIT_BRANCH_READ = {"--show-current", "-a", "-r", "-v", "-vv", "--list", "-l", "--contains", "--merged", "--no-merged", "--all", "--remotes", "--format"}
GIT_CONFIG_READ = {"--get", "--get-all", "--get-regexp", "-l", "--list", "--show-origin", "--show-scope"}
GIT_CONFIG_WRITE = re.compile(r"--(?:unset|unset-all|add|replace-all|edit|rename-section|remove-section)|-e")
GH_WRITE_VERBS = {"create", "merge", "comment", "edit", "close", "review", "reopen", "delete", "ready", "run", "rerun", "cancel", "upload", "set",
                  "rename", "archive", "transfer", "lock", "unlock", "note", "update", "approve", "fork", "login", "logout", "sync", "checkout",
                  "clone", "enable", "disable", "add", "remove", "revoke", "pin", "unpin", "develop"}
GH_API_FIELD = {"-f", "-F", "--field", "--raw-field", "--input"}

NODE_VERBS = {"install", "i", "add", "remove", "rm", "uninstall", "un", "ci", "update", "upgrade", "up", "link", "unlink", "publish", "dedupe",
              "prune", "rebuild", "init", "create"}
INSTALL = {
    "pip": {"install", "uninstall"}, "pip3": {"install", "uninstall"},
    "pipx": {"install", "uninstall", "upgrade", "upgrade-all", "reinstall", "inject", "uninstall-all"},
    "poetry": {"install", "add", "remove", "update", "lock", "publish", "self"},
    "conda": {"install", "remove", "create", "update", "uninstall"}, "mamba": {"install", "remove", "create", "update", "uninstall"},
    "uv": {"add", "remove", "sync", "lock", "venv", "init", "tool"},
    "brew": {"install", "uninstall", "remove", "upgrade", "reinstall", "tap", "untap", "link", "unlink", "update", "cleanup", "services", "autoremove"},
    "apt": {"install", "remove", "purge", "upgrade", "update", "autoremove"}, "apt-get": {"install", "remove", "purge", "upgrade", "update", "autoremove"},
    "dnf": {"install", "remove", "upgrade", "update"}, "yum": {"install", "remove", "upgrade", "update"},
    "cargo": {"install", "uninstall", "add", "remove", "update", "publish", "new", "init", "clean"},
    "go": {"install", "get", "clean"}, "gem": {"install", "uninstall", "update", "cleanup"},
    "bundle": {"install", "update", "add", "remove"}, "composer": {"install", "update", "require", "remove"},
    "pod": {"install", "update", "deintegrate", "repo", "setup", "init"},
    "flutter": {"run", "clean", "create", "install", "upgrade", "downgrade", "precache", "attach", "drive"},
    "dart": {"create", "compile"},
    "helm": {"install", "upgrade", "uninstall", "rollback", "delete"}, "terraform": {"apply", "destroy", "init", "import", "taint"},
    "launchctl": {"load", "unload", "bootstrap", "bootout", "kickstart", "enable", "disable", "start", "stop", "remove", "submit", "kill", "setenv", "unsetenv"},
    "systemctl": {"start", "stop", "restart", "reload", "enable", "disable", "mask", "unmask", "daemon-reload", "kill"},
    "adb": {"install", "uninstall", "push", "reboot", "root", "remount"},
    "fvm": {"use", "install", "remove", "global", "spawn"}, "defaults": {"write", "delete", "import", "rename"},
    "claude": set(), "crontab": set(),
}
CONTAINER_VERBS = {"run", "build", "rm", "rmi", "stop", "start", "restart", "kill", "pull", "push", "create", "commit", "cp", "tag", "load", "save",
                   "import", "export", "prune", "login", "logout", "exec", "buildx", "attach", "pause", "unpause", "rename", "update"}
CONTAINER_GROUP_VERBS = {"rm", "prune", "create", "remove", "pull", "push", "tag", "load", "build", "connect", "disconnect", "inspect_never"}
COMPOSE_VERBS = {"up", "down", "build", "rm", "restart", "stop", "start", "run", "exec", "pull", "push", "kill", "create"}
KUBECTL_WRITE = {"apply", "delete", "exec", "edit", "patch", "scale", "create", "replace", "label", "annotate", "set", "cordon", "uncordon", "drain",
                 "taint", "run", "expose", "cp", "port-forward", "autoscale", "attach", "debug", "rollout"}
KUBECTL_READ_ROLLOUT = {"status", "history"}
SIMCTL_WRITE = {"boot", "shutdown", "install", "uninstall", "launch", "terminate", "erase", "delete", "create", "openurl", "clone", "rename", "keychain", "push"}
NO_LOCAL_SSH = {"ssh", "scp", "sftp", "mosh", "sshpass"}
KILLERS = {"pkill", "killall", "kill"}
DB_SCRIPT = re.compile(r"(?:db[:-](?:migrate|push|seed|reset|drop|deploy|up|down)|migrate|seed)(?:[:-][\w:-]+)?")
DB_FILE = re.compile(r"(?:^|[_.-])(?:migrate|migrations?|seed)(?:[_.-]|$)")
DB_TOOLS = {"prisma", "drizzle-kit", "knex", "sequelize", "sequelize-cli", "alembic", "flyway", "typeorm", "dbmate", "goose"}
DB_VERBS = {"migrate", "push", "deploy", "up", "down", "upgrade", "downgrade", "apply", "rollback", "reset", "seed", "drop"}
KUBECTL_VALUE_FLAGS = {"--context", "-n", "--namespace", "--kubeconfig", "--cluster", "--user", "--server", "-s", "--token", "--as", "--as-group",
                       "--cache-dir", "--certificate-authority", "--tls-server-name", "--request-timeout", "--profile"}
CURL_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
PY_READ_PROGS = {"ls", "cat", "rg"}
PY_READ_GIT = {"status", "log", "diff", "show"}
PY_RUN_NAMES = {"run", "call", "check_output", "check_call", "Popen"}
SCRATCH_ASSIGN = re.compile(r"(?<![\w$])(\w+)=(\S*)")
FOR_LOOP = re.compile(r"\bfor\s+(\w+)\s+in\s+([^;\n]*)")
UNASSIGNED_CWD = "/?unassigned"
SERVER_SCRIPT = re.compile(r"(?:dev|start|serve|watch|preview)(?:[:-][\w:-]+)?")
CHECK_SCRIPT = re.compile(r"(?:probe|test|tests|lint|build|typecheck|type-check|check|tsc|ci|e2e|coverage|verify|analyze|validate)(?:[:-][\w:-]+)?")
CHECK_PROGS = {"pytest", "py.test", "tox", "nox", "vitest", "jest", "mocha", "ava", "cypress", "tsc", "eslint", "prettier", "ruff", "mypy", "pyright",
               "flake8", "pylint", "black", "isort", "shellcheck", "rubocop", "rspec", "phpunit", "golangci-lint", "biome", "stylelint", "bats",
               "ctest", "xcodebuild", "gradle", "gradlew", "mvn", "mvnw", "ant", "bazel", "nosetests", "coverage", "scrub_check.py", "yamllint", "markdownlint"}
CHECK_SUB = {"cargo": {"test", "build", "check", "clippy", "bench", "doc", "fmt"}, "go": {"test", "build", "vet", "fmt"},
             "swift": {"build", "test"}, "dotnet": {"build", "test"}, "dart": {"analyze", "test", "format"},
             "flutter": {"test", "analyze", "build", "format"}, "deno": {"test", "lint", "check", "fmt"}, "playwright": {"test"}, "bun": {"test"}}
CHECK_FILE = re.compile(r"(?:^|[_-])(?:check|checks|test|tests|lint|validate|verify|build|typecheck)(?:[_.-]|$)")
PY_CHECK_MODULES = {"pytest", "unittest", "mypy", "ruff", "black", "flake8", "pylint", "tox", "nose", "coverage", "isort", "pyright", "doctest"}
MAKE_CHECK = {"test", "tests", "build", "check", "lint", "all", "ci", "verify", "typecheck"}
BUILD_TOOLS = {"vite", "next", "nuxt", "astro", "webpack", "rollup", "esbuild", "parcel", "turbo", "nx"}
SERVERS = {"nodemon", "uvicorn", "gunicorn", "http-server", "live-server", "serve", "webpack-dev-server", "hypercorn", "daphne"}

PY_ALWAYS_BAD = {"exec", "eval", "compile", "__import__", "breakpoint"}
PY_WRITE_NAMES = {"system", "popen", "remove", "removedirs", "unlink", "rename", "renames", "replace", "rmdir", "rmtree", "mkdir", "makedirs", "touch",
                  "chmod", "chown", "symlink", "symlink_to", "hardlink_to", "link", "truncate", "copy", "copy2", "copyfile", "copytree", "move",
                  "spawn", "fork", "kill", "write_text", "write_bytes", "open", "Popen", "run", "call", "check_output", "check_call", "getoutput",
                  "getstatusoutput", "startfile", "utime", "mkfifo"}
PY_EXEC = re.compile(r"exec\w*|spawn\w*|posix_spawn\w*|popen\w*|system|fork\w*|kill\w*|startfile")
PY_OS_PATH_OPS = {"remove", "removedirs", "unlink", "rename", "renames", "replace", "rmdir", "mkdir", "makedirs", "symlink", "link", "chmod", "chown",
                  "truncate", "utime", "mkfifo", "lchown"}
PY_SHUTIL_LAST = {"copy", "copy2", "copyfile", "copytree", "copymode", "copystat"}
PY_PATH_WRITE = {"write_text", "write_bytes", "touch", "mkdir", "unlink", "rmdir", "chmod", "symlink_to", "hardlink_to"}
PY_FLAT_WRITE = re.compile(r"open\([^)]*,\s*['\"][wax+]|\.write_text\(|\.write_bytes\(|\bos\.(?:system|remove|rename|unlink|popen)|\bsubprocess\.|\bshutil\.(?:copy|move|rmtree)")
PY_SHUTIL_WRITE = PY_SHUTIL_LAST | {"move", "rmtree", "make_archive", "unpack_archive", "chown"}
DOCKER_EXEC_VALUE = {"-u", "--user", "-e", "--env", "-w", "--workdir", "--env-file"}
SQL_WRITE = re.compile(r"\b(?:insert\s+into|update\s+\w+\s+set|delete\s+from|drop|alter|create|truncate|grant|revoke|dblink_exec|copy\b[^;]*\b(?:to|from)|"
                       r"select\b[^;]*\binto|lo_(?:import|export|unlink|create)|pg_(?:terminate_backend|cancel_backend|stat_reset|reload_conf))\b", re.I)
PY_EXEC_MODULES = {"subprocess", "pty", "multiprocessing", "ctypes"}
PY_OPEN_MODULES = {"io", "codecs", "gzip", "bz2", "lzma", "tarfile"}
NODE_EXEC = re.compile(r"child_process|(?<![\w.$])(?:execSync|execFileSync|spawnSync|execFile|spawn|exec|eval)\s*\(|\bnew\s+Function\b|\bvm\s*\.\s*\w+|process\s*\.\s*kill")
NODE_NAMES = "writeFile|appendFile|copyFile|unlink|createWriteStream|mkdtemp|rmdir|rm|cp|rename|mkdir|symlink|link|chmod|chown|truncate|utimes"
NODE_WRITE = re.compile(r"(?:\.\s*(?:%s)|(?<![\w.$])(?:writeFile|appendFile|copyFile|unlink|createWriteStream|mkdtemp|rmdir))(?:Sync)?\s*\(" % NODE_NAMES)
NODE_CONST = re.compile(r"\b(?:const|let|var)\s+(\w+)\s*=\s*(['\"`])([^'\"`]*)\2")
PERL_WRITE = re.compile(r"\bopen\s*\(?\s*(?:my\s+)?[\w$]+\s*,\s*['\"]\s*(?:>{1,2}|\+<)|\b(?:system|exec|unlink|rename|mkdir|rmdir|rmtree|symlink|link|chmod|chown|truncate|kill|fork)\b|`|\bqx\b|\bFile::(?:Copy|Path)")
RUBY_WRITE = re.compile(r"File\s*\.\s*(?:write|binwrite|delete|rename|unlink|chmod|symlink)|File\s*\.\s*open\([^)]*['\"][wa+]|IO\s*\.\s*(?:write|popen|binwrite)|FileUtils|Open3|\bsystem\b|\bexec\b|\bspawn\b|`|%x|Dir\s*\.\s*(?:mkdir|rmdir)")

DIRECT = re.compile(r"\bl[\u00e0a]m tr[\u1ef1u]c ti[\u1ebfe]p\b|\bt[\u1ef1u] l[\u00e0a]m lu[\u00f4o]n\b|\bdo it directly\b|\bjust do it\b", re.I)
NEGATION = re.compile(r"\b(?:\u0111[\u1eebu]ng|kh[\u00f4o]ng|ch[\u01b0u]a|don'?t|do not|never|not|cannot|can'?t|without)\b", re.I)
SENTENCE = re.compile(r"[.!?;,:\n]+")
STRONG = re.compile(r"[.!?;\n]+")
RESTRICT = re.compile(r"\b(?:nh[\u01b0u]ng|but|except|however|tuy nhi(?:\u00ea|e)n)\b", re.I)
QUOTED = re.compile(r"\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d|`[^`\n]*`|(?<!\w)'[^'\n]*'(?!\w)|^[ \t]*>.*$", re.M)
SYSTEM_REMINDER = re.compile(r"<system-reminder>.*?(?:</system-reminder>|$)", re.S)
COMMAND_PROMPT = re.compile(r"^\s*<command-")
HARNESS_PROMPT = re.compile(r"^\s*<(?:task-notification|user-prompt-submit-hook)")   # the harness spoke: the scan goes on past it
USER_ACTION = re.compile(r"^\s*(?:<(?:local-command|bash-)|\[Request interrupted)")   # the user acted after the phrase: it is no longer the latest word
TAIL_BYTES = (1 << 20, 8 << 20)

def _allowed_roots(env):
    home = os.path.expanduser("~")
    roots = [os.path.realpath(tempfile.gettempdir()), "/tmp", "/private/tmp", "/var/folders", "/private/var/folders",
             os.path.join(home, ".claude", "plans"), os.path.join(home, ".claude", "logs"), os.path.join(home, ".claude-backups")]
    return roots + ([os.path.realpath(env["TMPDIR"])] if env.get("TMPDIR") else [])


def _memory_path(full):
    """True for a file under `<home>/.claude/projects/<project>/memory/`, anchored at the start of the path."""
    base = os.path.join(os.path.expanduser("~"), ".claude", "projects") + os.sep
    rel = full[len(base):].split(os.sep) if full.startswith(base) else []
    return len(rel) >= 3 and rel[1] == "memory"


def allowed_write_path(path, cwd="", env=None):
    """True for scratch (temp dirs, a `.cm-tmp` directory), the harness memory directories and the plan directory."""
    env = os.environ if env is None else env
    if not isinstance(path, str) or not path:
        return False
    path = os.path.expanduser(path)
    if "$" in path:   # a variable is never expanded here: its value in the shell is not the hook's
        return False
    full = os.path.normpath(path if os.path.isabs(path) else os.path.join(cwd or os.getcwd(), path))
    parts = full.split(os.sep)
    if ".cm-tmp" in parts or _memory_path(full):
        return True
    return any(full == r or full.startswith(r.rstrip("/") + "/") for r in _allowed_roots(env))


def _ok_path(path, cwd, env):
    """True when writing `path` is fine: scratch, a null device, or a variable whose value this guard cannot see (not a verdict on it)."""
    if not path or path in NULL_FILES or "<masked>" in path:
        return True
    path = re.sub(r"^\$\{?HOME\}?(?=/|$)", "~", path)
    m = re.match(r"\$\{?(\w+)", path)
    if m:
        return m.group(1) in SCRATCH_VARS
    if "$" in path or "`" in path:
        prefix = re.split(r"[$`]", path, 1)[0]
        return not prefix or allowed_write_path(prefix + "x", cwd, env)
    if cwd == UNKNOWN_CWD and not os.path.isabs(os.path.expanduser(path)):
        return True
    return allowed_write_path(path, cwd, env)


def _short(text):
    return " ".join(str(text).split())[:60]


def _redirect_targets(seg):
    out = []
    for i, tok in enumerate(seg):
        m = REDIRECT.match(tok)
        if m:
            out.append(m.group(2) or (seg[i + 1] if i + 1 < len(seg) else ""))
    return out


def _git(args):
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in git_guard.GOPT_ARG else 1
    sub, rest = (args[i], args[i + 1:]) if i < len(args) else ("", [])
    pos = [a for a in rest if not a.startswith("-")]
    if any(a == "--output" or a.startswith("--output=") for a in rest):
        return "V2", "git %s --output" % sub
    if sub == "apply":
        return None if {"--check", "--stat", "--numstat", "--summary"} & set(rest) else ("V2", "git apply")
    hit = None
    if sub in GIT_STATE:
        hit = True
    elif sub == "stash":
        hit = pos[:1] not in (["list"], ["show"])
    elif sub == "worktree":
        hit = pos[:1] != ["list"]
    elif sub == "submodule":
        hit = pos[:1] in (["add"], ["update"], ["init"], ["sync"], ["deinit"])
    elif sub == "branch":
        hit = any(GIT_BRANCH_WRITE.fullmatch(a) for a in rest) or (bool(pos) and not any(a in GIT_BRANCH_READ or a.startswith("--format") for a in rest))
    elif sub == "tag":
        hit = any(re.fullmatch(r"-[dasfmuF]|--(?:delete|annotate|sign|force|message|file|local-user)\S*", a) for a in rest) or (
            bool(pos) and not any(a in ("-l", "--list", "--contains", "--merged") for a in rest))
    elif sub == "remote":
        hit = pos[:1] in (["add"], ["set-url"], ["remove"], ["rm"], ["rename"], ["prune"], ["set-head"], ["set-branches"])
    elif sub == "config":
        hit = bool(GIT_CONFIG_WRITE.fullmatch(next((a for a in rest if GIT_CONFIG_WRITE.fullmatch(a)), ""))) or (
            not GIT_CONFIG_READ & set(rest) and len(pos) >= 2)
    elif sub == "fetch":
        hit = any(":" in a for a in pos)
    elif sub == "reflog":
        hit = pos[:1] in (["expire"], ["delete"])
    elif sub == "symbolic-ref":
        hit = len(pos) >= 2
    return ("V3", "git " + sub) if hit else None


def _gh(prog, args, pos):
    if prog == "gh" and pos[:1] == ["api"] or (prog == "glab" and pos[:1] == ["api"]):
        methods, fields = [], False
        for k, a in enumerate(args):
            base = a.split("=", 1)[0]
            if base in ("-X", "--method"):
                methods.append(a.split("=", 1)[1] if "=" in a else (args[k + 1] if k + 1 < len(args) else ""))
            elif re.fullmatch(r"-X.+", a):
                methods.append(a[2:])
            elif base in GH_API_FIELD or re.match(r"-[fF].", a):
                fields = True
        return None if not fields and all(m.upper() == "GET" for m in methods) else ("V3", prog + " api write")
    if len(pos) >= 2 and pos[1] in GH_WRITE_VERBS and pos[0] != "auth" or pos[:2] in (["auth", "login"], ["auth", "logout"], ["auth", "refresh"]):
        return "V3", "%s %s" % (prog, " ".join(pos[:2]))
    return None


def _node_script(pos):
    """The package script a node package manager would run (`run X`, `X`), or ''."""
    if pos[:1] in (["run"], ["run-script"]):
        return pos[1] if len(pos) > 1 else ""
    return next((p for p in pos[:3] if CHECK_SCRIPT.fullmatch(p) or SERVER_SCRIPT.fullmatch(p) or DB_SCRIPT.fullmatch(p)), "")


def _script_of(args):
    """The first script file argument of an interpreter command line (None for `-c`, `-e`, `-m`)."""
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-c", "-e", "-p", "-m", "--eval", "--print"):
            return None
        if a in PY_FLAGS_VALUE or a in ("-r", "--require"):
            i += 2
        elif a.startswith("-") and a != "-":
            i += 1
        else:
            return a
    return None


def _runs_check(prog, args, pos):
    """The runner's name when this command is a test, lint, type check, build or project check; V5."""
    sub = pos[0] if pos else ""
    if prog == "claude" and pos[:2] == ["plugin", "validate"]:
        return "claude plugin validate"
    if prog == "xcrun":
        rest, k = list(args), 0
        while k < len(rest) and rest[k].startswith("-"):
            k += 2 if rest[k] in ("-sdk", "--sdk", "-toolchain", "--toolchain") else 1
        rest = rest[k:]
        if rest[:1] in (["xcodebuild"], ["swift"]):
            return _runs_check(rest[0], rest[1:], [a for a in rest[1:] if not a.startswith("-")])
        return None
    if prog in CHECK_PROGS:
        if prog == "xcodebuild" and any(a in ("-showBuildSettings", "-list", "-version", "-showsdks") for a in args):
            return None
        if prog in ("gradle", "gradlew") and sub in ("tasks", "dependencies", "properties", "help", "projects"):
            return None
        return prog
    if prog in ("npm", "pnpm", "yarn", "bun", "npx", "bunx"):
        if prog == "bun" and sub == "test":
            return "bun test"
        if sub in ("exec", "dlx", "x") or prog in ("npx", "bunx"):
            return None
        script = _node_script(pos)
        return "%s run %s" % (prog, script) if CHECK_SCRIPT.fullmatch(script) else None
    if prog in CHECK_SUB and sub in CHECK_SUB[prog]:
        return "%s %s" % (prog, sub)
    if prog == "make" and any(p in MAKE_CHECK for p in pos):
        return "make"
    if prog == "agent-hub" and (sub == "check" or pos[:2] == ["cache", "lint"]):
        return "agent-hub " + " ".join(pos[:2])
    if prog == "openspec" and sub == "validate":
        return "openspec validate"
    if prog in BUILD_TOOLS and sub == "build":
        return prog + " build"
    if PY_NAME.fullmatch(prog) and "-m" in args and args.index("-m") + 1 < len(args) and args[args.index("-m") + 1].split(".")[0] in PY_CHECK_MODULES:
        return "python -m " + args[args.index("-m") + 1]
    if PY_NAME.fullmatch(prog) or SHELL_NAME.fullmatch(prog) or NODE_NAME.fullmatch(prog) or RUBY_NAME.fullmatch(prog):
        script = _script_of(args)
        if script and (CHECK_FILE.search(os.path.basename(script)) or os.path.splitext(os.path.basename(script))[0] in CHECK_PROGS):
            return os.path.basename(script)
    return None


def _sed_skip(sc, i, brackets=False):
    """Index past the delimited part whose delimiter is sc[i], or -1 when it is not closed (or a `[...]` holds the delimiter)."""
    d, i = sc[i], i + 1
    while i < len(sc) and sc[i] != d:
        if brackets and sc[i] == "[":
            end = sc.find("]", i + 2)
            if end < 0 or d in sc[i:end]:
                return -1
            i = end
        i += 2 if sc[i] == "\\" else 1
    return i + 1 if i < len(sc) else -1


def _sed_addr(sc, i):
    """Index past one address (`$`, a number, `first~step`, `+N`, `/re/` or `\\cREc` with I/M flags) at sc[i], i when none, -1 when unclosed."""
    if i < len(sc) and sc[i] in "/\\":
        j = _sed_skip(sc, i + (sc[i] == "\\"), True)
        while 0 < j < len(sc) and sc[j] in "IM":
            j += 1
        return j
    m = SED_ADDR.match(sc, i)
    return m.end() if m else i


def _sed_writes(sc):
    """True when a sed script has a w, W, e, r or R command in any addressing form, or cannot be parsed (a conservative tokenizer)."""
    n, i = len(sc), 0
    while True:
        while i < n and sc[i] in " \t\n;{}":
            i += 1
        if i >= n:
            return False
        while True:
            j = _sed_addr(sc, i)
            if j < 0:
                return True
            if j > i:
                i = j
                while i < n and sc[i] in " \t":
                    i += 1
                if i < n and sc[i] == ",":
                    i += 1
                    while i < n and sc[i] in " \t":
                        i += 1
                    continue
            break
        while i < n and sc[i] in " \t!":
            i += 1
        if i >= n:
            return True
        c, i = sc[i], i + 1
        if c in "wWerR":
            return True
        if c in "sy":
            if i >= n:
                return True
            j = _sed_skip(sc, i, c == "s")
            j = _sed_skip(sc, j - 1) if j > 0 else -1
            if j < 0:
                return True
            i = j
            if c == "s":
                k = i
                while k < n and sc[k].isalnum():
                    k += 1
                if re.search(r"[we]", sc[i:k]):
                    return True
                i = k
        elif c in "aic":
            while i < n and sc[i] != "\n":
                i += 2 if sc[i] == "\\" else 1
        elif c in ":btT":
            while i < n and sc[i] not in ";\n":
                i += 1
        elif c in "lLqQ":
            while i < n and sc[i].isdigit():
                i += 1
        elif c == "#":
            while i < n and sc[i] != "\n":
                i += 1
        elif c not in SED_PLAIN:
            return True



def _sed(args, cwd, env):
    scripts, files, inplace, has_e, i = [], [], False, False, 0
    while i < len(args):
        a = args[i]
        if a in ("-l", "--line-length"):
            i += 1
        elif a.startswith("--expression="):
            scripts.append(a.split("=", 1)[1])
            has_e = True
        elif a in ("-e", "--expression") or re.fullmatch(r"-[A-Za-z]*e", a):
            scripts.append(args[i + 1] if i + 1 < len(args) else "")
            has_e = True
            inplace = inplace or bool(re.fullmatch(r"-[A-Za-z]*i[A-Za-z]*", a))
            i += 1
        elif a in ("-f", "--file") or a.startswith("--file="):
            has_e = True
            i += 1 if a in ("-f", "--file") else 0
        elif a.startswith("--in-place") or re.fullmatch(r"-[A-Za-z]*i\S*", a):
            inplace = True
            i += a == "-i" and args[i + 1:i + 2] == [""]   # the BSD empty backup suffix is not the script
        elif a.startswith("-") and a != "-":
            pass
        elif not has_e and not scripts:
            scripts.append(a)
        elif a:
            files.append(a)
        i += 1
    if inplace and not (files and all(_ok_path(f, cwd, env) for f in files)):
        return "V2", "sed -i"
    if not inplace and any(_sed_writes(re.sub(r"\$\{\w+\}", "1", sc)) for sc in scripts if "$(" not in sc and "`" not in sc):
        return "V2", "sed w/e command"
    return None


def _awk_bare(prog):
    """The program with its string literals emptied and regex literals blanked, so a `|` or `>` inside them is not read as a redirect;
    unchanged when a quote or a regex is left open."""
    out, i, prev = [], 0, ""
    while i < len(prog):
        ch = prog[i]
        if ch in "\"/" and (ch == '"' or prev == "" or prev in AWK_REGEX_AFTER):
            j = i + 1
            while j < len(prog) and prog[j] != ch:
                j += 2 if prog[j] == "\\" else 1
            if j >= len(prog):
                return prog
            out.append(ch * 2)
            i, prev = j + 1, ch
            continue
        out.append(ch)
        if not ch.isspace():
            prev = ch
        i += 1
    return "".join(out)


def _awk(args, cwd, env):
    i, prog = 0, None
    while i < len(args):
        a = args[i]
        if a in ("-F", "-v", "-f", "--file"):
            i += 2
            continue
        if a.startswith("-i") or a.startswith("--include"):
            return "V2", "awk " + a
        if not a.startswith("-") or a == "-":
            prog = a
            break
        i += 1
    if prog is None:
        return None
    if AWK_WRITE.search(_awk_bare(prog)) and not SCRATCH_HINT.search(prog):
        return "V2", "awk print redirect"
    return ("V6", "awk system()") if re.search(r"system\s*\(", prog) else None


def _py_str(node, known):
    """The string a path expression builds from literals, names assigned once, `+`, `/`, f-strings, `Path(...)` and `os.path.join`, else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return known.get(node.id)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Div)):
        left, right = _py_str(node.left, known), _py_str(node.right, known)
        return None if left is None or right is None else left + ("/" if isinstance(node.op, ast.Div) else "") + right
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            part = _py_str(v.value if isinstance(v, ast.FormattedValue) else v, known)
            if part is None:
                return None
            parts.append(part)
        return "".join(parts)
    if isinstance(node, ast.Call) and node.args and not node.keywords:
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        parts = [_py_str(a, known) for a in node.args]
        if None in parts:
            return None
        if name in ("Path", "str", "PurePath"):
            return "/".join(parts)
        if name == "join":
            return "/".join(parts)
    return None


def _py_target_ok(node, known, cwd, env):
    """True when a path expression is scratch, or cannot be resolved but names a temp location."""
    built = _py_str(node, known)
    if built is not None:
        return _ok_path(built, cwd, env)
    return bool(SCRATCH_HINT.search(ast.unparse(node)))


def _py_open_bad(call, known, cwd, env):
    kws = {k.arg: k.value for k in call.keywords}
    mode = call.args[1] if len(call.args) > 1 else kws.get("mode")
    if not (isinstance(mode, ast.Constant) and isinstance(mode.value, str) and set(mode.value) & set("wax+")):
        return False
    path = call.args[0] if call.args else kws.get("file")
    return path is None or not _py_target_ok(path, known, cwd, env)


def _py_read_cmd(call):
    """True when a subprocess call runs a literal read command (git status|log|diff|show, ls, cat, rg), never through a shell."""
    if not call.args or any(k.arg == "shell" for k in call.keywords) or not isinstance(call.args[0], (ast.List, ast.Tuple)):
        return False
    words = [e.value if isinstance(e, ast.Constant) and isinstance(e.value, str) else None for e in call.args[0].elts]
    if not words or None in words or any(w.startswith("--output") for w in words):
        return False
    if os.path.basename(words[0]) in PY_READ_PROGS:
        return True
    if words[0] != "git":
        return False
    k = 1
    while k < len(words) and words[k].startswith("-"):
        k += 2 if words[k] in ("-C", "-c") else 1
    return k < len(words) and words[k] in PY_READ_GIT


def _py_call(n, known, mods, names, cwd, env):
    f, args = n.func, n.args
    recv = None
    if isinstance(f, ast.Name):
        mod, attr = names.get(f.id, ("", f.id))
    elif isinstance(f, ast.Attribute):
        attr, recv = f.attr, f.value
        root = recv
        while isinstance(root, ast.Attribute):
            root = root.value
        mod = mods.get(root.id, "") if isinstance(root, ast.Name) else ""
    else:
        return None
    if not mod and isinstance(f, ast.Name):
        if attr in PY_ALWAYS_BAD:
            return attr
        if attr in ("getattr", "setattr", "delattr"):
            name = args[1] if len(args) > 1 else None
            if not (isinstance(name, ast.Constant) and isinstance(name.value, str)) or name.value in PY_WRITE_NAMES or PY_EXEC.fullmatch(name.value):
                return "dynamic " + attr
        if attr == "open" and _py_open_bad(n, known, cwd, env):
            return "open for writing"
        return None
    if mod in PY_EXEC_MODULES:
        if mod == "subprocess" and attr in PY_RUN_NAMES and _py_read_cmd(n):
            return None
        return mod + "." + attr
    if mod == "importlib" or attr in ("import_module", "__import__"):
        return "dynamic import"
    if attr in ("attrgetter", "methodcaller", "itemgetter"):
        if any(isinstance(a, ast.Constant) and isinstance(a.value, str) and (a.value in PY_WRITE_NAMES or PY_EXEC.fullmatch(a.value)) for a in args):
            return "operator." + attr
    if mod == "os" and (PY_EXEC.fullmatch(attr) or attr in PY_OS_PATH_OPS):
        if PY_EXEC.fullmatch(attr) or not all(_py_target_ok(a, known, cwd, env) for a in args):
            return "os." + attr
        return None
    if mod == "shutil" and attr in PY_SHUTIL_WRITE:
        targets = args[-1:] if attr in PY_SHUTIL_LAST else args
        return None if all(_py_target_ok(a, known, cwd, env) for a in targets) else "shutil." + attr
    if attr == "open" and mod in PY_OPEN_MODULES:
        return "open for writing" if _py_open_bad(n, known, cwd, env) else None
    if attr == "open" and recv is not None and not mod:   # `Path(...).open('w')`
        mode = args[0] if args else None
        if isinstance(mode, ast.Constant) and isinstance(mode.value, str) and set(mode.value) & set("wax+"):
            return None if _py_target_ok(recv, known, cwd, env) else "Path.open for writing"
        return None
    if recv is not None and not mod:
        method = attr in PY_PATH_WRITE or (attr in ("rename", "replace") and len(args) == 1 and not n.keywords)
        if method and not _py_target_ok(recv, known, cwd, env):
            return "Path." + attr
    return None


def _py_violation(code, cwd, env):
    """A short reason when the Python source finds a write or exec call outside scratch, else None (reading and printing pass)."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(code)
    except (SyntaxError, ValueError):   # a flattened or truncated snippet: a visible write is still a write
        return "unparsed write" if PY_FLAT_WRITE.search(code) and not SCRATCH_HINT.search(code) else None
    nodes = list(ast.walk(tree))
    bound = [n.id for n in nodes if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)]
    known, mods, names = {}, {}, {}
    for st in tree.body:
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name) and bound.count(st.targets[0].id) == 1:
            value = _py_str(st.value, known)
            if value is not None:
                known[st.targets[0].id] = value
    for n in nodes:
        if isinstance(n, ast.Import):
            for a in n.names:
                mods[a.asname or a.name.split(".")[0]] = a.name.split(".")[0]
        elif isinstance(n, ast.ImportFrom) and n.module:
            for a in n.names:
                names[a.asname or a.name] = (n.module.split(".")[0], a.name)
    for n in nodes:
        if isinstance(n, ast.Call):
            why = _py_call(n, known, mods, names, cwd, env)
            if why:
                return why
    return None


def _node_violation(code, cwd, env):
    if NODE_EXEC.search(code):
        return "node exec"
    consts = {m.group(1): m.group(3) for m in NODE_CONST.finditer(code)}
    for m in NODE_WRITE.finditer(code):
        rest = code[m.end():m.end() + 160]
        lit = re.match(r"\s*(['\"`])([^'\"`]*)\1", rest)
        ident = re.match(r"\s*([A-Za-z_$][\w$]*)\s*[,)]", rest)
        target = lit.group(2) if lit else consts.get(ident.group(1)) if ident else None
        if target is None:
            if not SCRATCH_HINT.search(rest.split(",", 1)[0]):
                return "node write"
        elif "${" in target or not _ok_path(target, cwd, env):
            if not (SCRATCH_HINT.search(target) and "${" in target):
                return "node write"
    return None


def _ruby_violation(code, cwd, env):
    pattern = PERL_WRITE if re.search(r"\$\w|\bmy\b|;\s*$", code) and not re.search(r"\bputs\b|\bFile\.", code) else RUBY_WRITE
    return "perl/ruby write" if pattern.search(code) and not (SCRATCH_HINT.search(code) and not re.search(r"system|exec|`|popen|spawn", code)) else None


def _script_bodies(raw, interp):
    """The bodies of the heredocs fed to a command matching `interp` (the command word before each `<<`), else []."""
    out = []
    for m in HEREDOC.finditer(raw):
        before = re.sub(r"\d*>&\d+|&>", " ", raw[raw.rfind("\n", 0, m.start()) + 1:m.start()])
        words = re.split(r"&&|\|\||[;&|({]", before)[-1].split()
        while words and ASSIGN.fullmatch(words[0]):
            words = words[1:]
        if words and interp.fullmatch(os.path.basename(words[0])):
            out.append(m.group(3))
    flat = re.search(r"<<-?[ \t]*(['\"]?)(\w+)\1[ \t]+(.*)$", raw, re.S) if not out else None   # a command flattened to one line
    if flat:
        words = re.split(r"&&|\|\||[;&|({]", raw[:flat.start()])[-1].split()
        while words and ASSIGN.fullmatch(words[0]):
            words = words[1:]
        if words and interp.fullmatch(os.path.basename(words[0])):
            out.append(re.sub(r"\s+%s\s*$" % re.escape(flat.group(2)), "", flat.group(3)))
    return out


def _read_script(path, cwd):
    try:
        with open(os.path.join(cwd or os.getcwd(), os.path.expanduser(path)), encoding="utf-8", errors="replace") as fh:
            return fh.read(1 << 20)
    except OSError:
        return None


def _interp(prog, args, raw, cwd, env):
    """V6 or V7 for python, node, perl and ruby: inline code and heredocs are inspected; a script file is read and inspected, and one under
    scratch that cannot be read is denied (main running what it just wrote)."""
    check, codes, script, i = None, [], None, 0
    if PY_NAME.fullmatch(prog):
        check, interp = _py_violation, PY_NAME
    elif NODE_NAME.fullmatch(prog):
        check, interp = _node_violation, NODE_NAME
    else:
        check, interp = _ruby_violation, RUBY_NAME
    while i < len(args):
        a = args[i]
        if a in ("-c", "-e", "-p", "--eval", "--print") and i + 1 < len(args):
            codes = [args[i + 1]]
            break
        if a == "-m":
            return None
        if a == "-" or a.startswith("<<"):
            codes = _script_bodies(raw, interp)
            break
        if a in PY_FLAGS_VALUE or a in ("-r", "--require"):
            i += 2
        elif a.startswith("-"):
            i += 1
        else:
            script = a
            break
    else:
        codes = _script_bodies(raw, interp)
    if script is not None:
        if os.path.isabs(script) and not allowed_write_path(script, cwd, env) and not script.startswith((cwd or os.getcwd()).rstrip("/") + "/"):
            return None
        body = _read_script(script, cwd)
        if body is None:
            return ("V7", "runs %s" % _short(script)) if allowed_write_path(script, cwd, env) else None
        codes = [body]
    for code in codes:
        why = check(code, cwd, env)
        if why:
            return "V6", "%s: %s" % (prog, why)
    return None


def _remote_write(prog, args):
    """True for a curl or wget call that sends data or uses a write method (a GET with -G passes)."""
    if prog == "wget":
        return any(a.startswith(("--post-data", "--post-file", "--body-data", "--body-file")) or (
            a.startswith("--method") and (a.split("=", 1)[1] if "=" in a else (args[k + 1] if k + 1 < len(args) else "")).upper() in CURL_METHODS)
            for k, a in enumerate(args))
    data, get = False, any(a in ("-G", "--get") or re.fullmatch(r"-[A-Za-z]*G[A-Za-z]*", a) for a in args)
    for k, a in enumerate(args):
        method = args[k + 1] if a in ("-X", "--request") and k + 1 < len(args) else a.split("=", 1)[1] if a.startswith("--request=") else a[2:] if re.fullmatch(r"-X\w+", a) else ""
        if method.upper() in CURL_METHODS or a in ("-F", "--form", "-T", "--upload-file", "--json") or a.startswith(("--form=", "--form-string", "--upload-file=", "--json=")) or re.fullmatch(r"-[FT][^-].*", a):
            return True
        data = data or a == "-d" or a.startswith("--data") or bool(re.fullmatch(r"-[A-Za-z]*d.*", a)) and not a.startswith("--")
    return data and not get


def _out_values(args):
    """The file arguments of `-o X`, `-oX`, `--output X` and `--output=X`."""
    out = []
    for k, a in enumerate(args):
        if a in ("-o", "--output"):
            out.append(args[k + 1] if k + 1 < len(args) else "")
        elif a.startswith("--output="):
            out.append(a.split("=", 1)[1])
        elif re.fullmatch(r"-o[^-].*", a):
            out.append(a[2:])
    return out


def _curl(args, cwd, env):
    if _remote_write("curl", args):
        return "V4", "curl write"
    i, remote = 0, False
    while i < len(args):
        a = args[i]
        out = None
        if a in ("-o", "--output", "--output-dir"):
            out = args[i + 1] if i + 1 < len(args) else ""
            i += 1
        elif a.startswith("--output=") or a.startswith("-o") and not a.startswith("--") and len(a) > 2 and "-" not in a[2:]:
            out = a.split("=", 1)[1] if "=" in a else a[2:]
        elif re.fullmatch(r"-[A-Za-z]+", a) and a[-1] == "o":
            out = args[i + 1] if i + 1 < len(args) else ""
            i += 1
        elif a in ("-O", "--remote-name", "-J") or re.fullmatch(r"-[A-Za-z]*O[A-Za-z]*", a):
            remote = True
        if out is not None and out != "-" and not _ok_path(out, cwd, env):
            return "V2", "curl -o " + _short(out)
        i += 1
    return ("V2", "curl -O") if remote and not _ok_path("x", cwd, env) else None


def _wget(args, cwd, env):
    if _remote_write("wget", args):
        return "V4", "wget write"
    out = [args[k + 1] for k, a in enumerate(args[:-1]) if a in ("-O", "--output-document", "-P", "--directory-prefix")]
    out += [a[2:] for a in args if a.startswith("-O") and len(a) > 2 or a.startswith("-P") and len(a) > 2]
    if "--spider" in args:
        return None
    if out:
        return None if all(o == "-" or _ok_path(o, cwd, env) for o in out) else ("V2", "wget -O")
    return None if _ok_path("x", cwd, env) else ("V2", "wget")


def _file_write(prog, args, pos, cwd, env):
    ok = lambda p: _ok_path(p, cwd, env)  # noqa: E731
    pos = [p for p in pos if p]
    if prog == "cp":
        targets = [args[k + 1] for k, a in enumerate(args[:-1]) if a in ("-t", "--target-directory")] or pos[-1:]
        return None if not pos or all(ok(t) for t in targets) else ("V2", "cp")
    if prog == "rsync":
        return None if "--dry-run" in args or "-n" in args or not pos or ok(pos[-1]) else ("V2", "rsync")
    if prog in ("chmod", "chown", "chgrp"):
        pos = pos[1:]
    if prog == "truncate":
        pos = [p for p in pos if not p.isdigit()]
    if prog == "dd":
        return None if all(ok(a[3:]) for a in args if a.startswith("of=")) else ("V2", "dd of=")
    if prog == "tee":
        return None if all(ok(p) for p in pos) else ("V2", "tee")
    return None if all(ok(p) for p in pos) else ("V2", prog)


def _env_change(prog, args, pos):
    """V4 reason for an install, a container, cluster or service change, a kill or a server start, else None."""
    sub, sub2 = (pos[0] if pos else ""), (pos[1] if len(pos) > 1 else "")
    if prog == "kubectl":
        kpos, skip = [], False
        for a in args:
            if skip or a in KUBECTL_VALUE_FLAGS:
                skip = not skip
            elif not a.startswith("-"):
                kpos.append(a)
        sub, sub2 = (kpos[0] if kpos else ""), (kpos[1] if len(kpos) > 1 else "")
    if prog in ("npm", "pnpm", "yarn", "bun"):
        if sub in NODE_VERBS or (prog == "yarn" and not pos):
            return "%s %s" % (prog, sub or "install")
        script = _node_script(pos)
        return "%s run %s" % (prog, script) if SERVER_SCRIPT.fullmatch(script) or DB_SCRIPT.fullmatch(script) else None
    if prog in ("docker", "podman", "docker-compose", "podman-compose"):
        if sub == "context" and sub2 in ("use", "create", "rm", "remove", "update", "import"):
            return "%s context %s" % (prog, sub2)
        if prog.endswith("compose") or sub == "compose":
            verb = sub if prog.endswith("compose") else sub2
            return "%s compose %s" % (prog, verb) if verb in COMPOSE_VERBS else None
        if (sub in CONTAINER_VERBS and sub != "exec") or (sub in ("image", "container", "volume", "network", "system", "builder") and sub2 in CONTAINER_GROUP_VERBS):
            return "%s %s" % (prog, sub)
        return None
    if prog == "kubectl":
        if sub == "config":
            return "kubectl config" if sub2.startswith(("use", "set", "delete", "rename")) else None
        if sub == "rollout":
            return None if sub2 in KUBECTL_READ_ROLLOUT else "kubectl rollout"
        return "kubectl " + sub if sub in KUBECTL_WRITE else None
    if prog == "xcrun":
        if sub == "simctl" and sub2 == "spawn" and (pos[3:5] in (["launchctl", "remove"], ["launchctl", "unload"], ["launchctl", "load"], ["launchctl", "kickstart"]) or pos[3:4] and pos[3] in git_guard.SHELLS):
            return "simctl spawn " + pos[3]
        if sub == "simctl" and sub2 == "runtime" and pos[2:3] in (["delete"], ["add"]):
            return "simctl runtime " + pos[2]
        if sub == "xctrace" and sub2 == "record":
            return "xctrace record"
        return "simctl " + sub2 if sub == "simctl" and sub2 in SIMCTL_WRITE else None
    if prog in DB_TOOLS:
        db = sub in DB_VERBS or sub.startswith(("migrate", "db:migrate", "seed", "db:seed")) or (prog == "prisma" and sub == "db" and sub2 in ("push", "seed", "execute"))
        if prog == "prisma" and sub == "migrate":
            db = sub2 not in ("status", "diff", "help")
        return "%s %s" % (prog, sub) if db else None
    if prog == "psql" and (any(a in ("-f", "--file") or a.startswith("--file=") or re.fullmatch(r"-[A-Za-z]*f\S*", a) for a in args) or SQL_WRITE.search(" ".join(args))):
        return "psql write"
    if prog == "sqlite3" and "-readonly" not in args and SQL_WRITE.search(" ".join(args)):
        return "sqlite3 write"
    if prog == "openspec" and sub == "init":
        return "openspec " + sub
    if (prog == "ifconfig" and any(a in ("up", "down", "alias", "delete", "mtu") for a in args[1:])) or (prog == "ipconfig" and sub == "set") or (
            prog == "route" and any(a in ("add", "delete", "change", "flush") for a in args)) or (
            prog == "networksetup" and args[:1] and args[0].startswith(("-set", "-create", "-remove", "-add", "-delete", "-rename", "-duplicate"))) or (
            prog == "scutil" and "--set" in args):
        return prog + " change"
    if prog == "claude":
        write = (sub == "plugin" and sub2 in ("install", "update", "uninstall", "remove", "enable", "disable")) or (
            sub == "plugin" and sub2 == "marketplace" and (pos[2:3] or [""])[0] in ("add", "remove", "update")) or (
            sub == "mcp" and sub2 in ("add", "remove", "add-json"))
        return "claude " + sub if write else None
    if prog == "uv" and sub == "pip":
        return "uv pip " + sub2 if sub2 in ("install", "uninstall", "sync", "compile") else None
    if prog in ("flutter", "dart") and sub == "pub":
        return "%s pub %s" % (prog, sub2) if sub2 in ("add", "get", "upgrade", "remove", "downgrade", "publish", "cache") else None
    if prog in INSTALL and sub in INSTALL[prog]:
        return "%s %s" % (prog, sub)
    if PY_NAME.fullmatch(prog) and "-m" in args and args.index("-m") + 1 < len(args):
        module = args[args.index("-m") + 1]
        after = [a for a in args[args.index("-m") + 2:] if not a.startswith("-")]
        if module == "http.server" or (module in ("pip", "pipx") and after[:1] in (["install"], ["uninstall"])):
            return "python -m " + module
    if prog in KILLERS:
        return None if prog == "kill" and args[:1] == ["-0"] else prog
    if prog in NO_LOCAL_SSH:
        return prog
    if prog in SERVERS or (prog in BUILD_TOOLS and (not pos or sub in ("dev", "start", "serve", "preview"))) or (
            prog == "flutter" and sub == "run") or (prog in ("rails", "php") and (sub in ("s", "server") or "-S" in args)) or (
            prog == "flask" and sub == "run") or (prog == "expo" and sub == "start"):
        return "server " + prog
    return None


def _docker_exec(args, cwd, env, depth):
    """`docker exec`: a shell with no code, or a command that writes, is V4; a read command (psql select, ls) passes."""
    k = args.index("exec") + 1
    while k < len(args) and args[k].startswith("-"):
        k += 2 if args[k] in DOCKER_EXEC_VALUE else 1
    inner = args[k + 1:]
    if not inner:
        return "V4", "docker exec"
    if SQL_WRITE.search(" ".join(inner)) or any(a in ("-f", "--file") or a.startswith("--file=") for a in inner):
        return "V4", "docker exec write"
    if inner[0] in git_guard.SHELLS:
        code = next((inner[j + 1] for j, a in enumerate(inner[:-1]) if re.fullmatch(r"-[A-Za-z]*c", a)), None)
        return classify_command(code, cwd, env, depth + 1) if code else ("V4", "docker exec shell")
    return _segment(inner, cwd, env, "", depth + 1, redir=False) if depth < 6 else None


def _unwrap(prog, args):
    """The word list a wrapper command runs, or None when `prog` is not a wrapper."""
    if prog in ("time", "nice", "builtin", "exec", "corepack"):
        rest = list(args)
    elif prog == "command" or (prog == "fvm" and args[:1] in (["flutter"], ["dart"])):
        rest = list(args)
    elif prog == "caffeinate":
        rest, k = list(args), 0
        while k < len(rest) and rest[k].startswith("-"):
            k += 2 if rest[k] in ("-t", "-w") else 1
        return rest[k:]
    elif prog == "timeout":
        rest, skip = [], 0
        for k, a in enumerate(args):
            if a in ("-k", "-s", "--kill-after", "--signal"):
                skip = k + 2
            if k >= skip and not a.startswith("-"):
                rest = args[k + 1:]
                break
        return rest
    elif prog == "env":
        rest, k = list(args), 0
        while k < len(rest) and (rest[k].startswith("-") or ASSIGN.fullmatch(rest[k])):
            k += 2 if rest[k] in ("-u", "-C", "-S") else 1
        return rest[k:]
    elif prog == "xargs":
        k = 0
        while k < len(args) and args[k].startswith("-"):
            k += 2 if args[k] in XARGS_VALUE else 1
        return args[k:]
    else:
        return None
    while rest and rest[0].startswith("-"):
        rest = rest[1:]
    return rest


def _find(args, cwd, env, depth, redir):
    """A find expression; `-delete` and `-fprint` write, `-exec <cmd> {} ;` passes when <cmd> passes the same rules as typed alone."""
    i = 0
    while i < len(args):
        if args[i] == "-exec":
            j = i + 1
            while j < len(args) and args[j] not in FIND_END:
                j += 1
            hit = _segment(args[i + 1:j], cwd, env, depth=depth + 1, redir=False) if j > i + 1 else None
            if hit:
                return hit
            i = j
        elif args[i] in ("-delete", "-fprint", "-fprint0", "-fprintf", "-fls") or args[i] in ("-execdir", "-ok", "-okdir"):
            return "V2", "find " + args[i]
        i += 1
    return None


def _after_cd(seg, cur):
    """The directory after this segment: the target of a literal `cd`, the unknown directory after a computed one, else unchanged."""
    words = [t for t in seg if not REDIRECT.match(t)]
    while words and (ASSIGN.fullmatch(words[0]) or words[0] in runners.KEYWORDS):
        words = words[1:]
    if words[:1] != ["cd"]:
        return cur
    pos = [a for a in words[1:] if not a.startswith("-")]
    var = re.match(r"\$\{?(\w+)", pos[0]) if len(pos) == 1 else None
    if var and var.group(1) not in SCRATCH_VARS:
        return UNASSIGNED_CWD
    if len(pos) != 1 or re.search(r"[$`]", pos[0]) or re.match(r"~[^/]", pos[0]):
        return UNKNOWN_CWD
    target = os.path.expanduser(pos[0])
    return target if os.path.isabs(target) else os.path.normpath(os.path.join(cur, target))


def _shell(args, raw, cwd, env, depth):
    """A shell: `-c` code and heredoc bodies are classified as commands; a script under scratch is V7."""
    i = 0
    while i < len(args):
        a = args[i]
        if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", a) and i + 1 < len(args):
            return classify_command(args[i + 1], cwd, env, depth + 1)
        if a.startswith("-"):
            i += 1
            continue
        if a.startswith("<<"):
            break
        return ("V7", "runs " + _short(a)) if allowed_write_path(a, cwd, env) else None
    hits = [classify_command(body, cwd, env, depth + 1) for body in _script_bodies(raw, SHELL_NAME)]
    return _worst([h for h in hits if h])


def _scratch_exec(path, cwd, env):
    return allowed_write_path(path, cwd, env) and not DOTENV.fullmatch(os.path.basename(path))


def _segment(seg, cwd, env, raw="", depth=0, redir=True):
    """None when the main thread may run this segment, else (category, reason)."""
    i = 0
    while i < len(seg) and ASSIGN.fullmatch(seg[i]):
        i += 1
    if redir:
        for target in _redirect_targets(seg):
            if not _ok_path(target, cwd, env):
                return "V2", "redirect to " + _short(target)
    words, skip = [], False
    for w in seg[i:]:
        m = REDIRECT.match(w)
        if skip or m:
            skip = bool(m) and not m.group(2)
        else:
            words.append(w)
    while words and (words[0] in runners.KEYWORDS or ASSIGN.fullmatch(words[0])):
        words = words[1:]
    if not words or words[0].startswith("-"):
        return None
    prog, args = words[0], words[1:]
    if "/" in prog:
        interp = PY_NAME.fullmatch(os.path.basename(prog)) or NODE_NAME.fullmatch(os.path.basename(prog))
        if not interp and (_scratch_exec(prog, cwd, env) or (prog.startswith("./") and cwd and allowed_write_path(os.path.join(cwd, "x"), cwd, env))):
            return "V7", "runs " + _short(prog)
        prog = os.path.basename(prog)
    pos = [a for a in args if not a.startswith("-")]
    for a in args:
        if re.match(r"--(?:print-to-pdf|screenshot)=", a) and not _ok_path(a.split("=", 1)[1], cwd, env):
            return "V2", "browser output " + _short(a)
    if args[-1:] in (["--help"], ["--version"]):
        return None
    if prog in (".", "source"):
        f = os.path.expanduser(args[0]) if args else ""
        return ("V7", "%s %s" % (prog, _short(f))) if f and _scratch_exec(f, cwd, env) else None
    if prog == "command" and args[:1] in (["-v"], ["-V"]):
        return None
    if prog == "perl" and len(args) >= 3 and args[0] == "-e" and re.fullmatch(r"alarm \d+; exec @ARGV", args[1]):
        return _segment(args[2:], cwd, env, raw, depth + 1, redir=False) if depth < 6 else None
    why = _runs_check(prog, args, pos)
    if why:
        return "V5", why
    if PY_NAME.fullmatch(prog) or NODE_NAME.fullmatch(prog) or RUBY_NAME.fullmatch(prog) or SHELL_NAME.fullmatch(prog) or prog in ("tsx", "ts-node", "deno", "bun"):
        script = _script_of([a for a in args if a != "run"])
        if script and DB_FILE.search(os.path.basename(script)):
            return "V4", "database script " + _short(script)
    if prog in ("tsx", "ts-node", "deno", "bun") and _script_of([a for a in args if a != "run"]):
        script = _script_of([a for a in args if a != "run"])
        if allowed_write_path(script, cwd, env):
            return "V7", "runs " + _short(script)
    if prog == "open" and "-a" in args:
        return "V4", "open -a"
    if prog == "xcrun" and pos[:1] == ["devicectl"] and (pos[2:3] in (["install"], ["uninstall"]) or pos[2:4] in (["process", "launch"], ["process", "terminate"])):
        return "V4", "devicectl " + " ".join(pos[2:4])
    if prog == "xcrun" and pos[:2] == ["simctl", "io"] and pos[3:4] in (["screenshot"], ["recordVideo"]) and len(pos) > 4 and not _ok_path(pos[-1], cwd, env):
        return "V2", "simctl io " + pos[3]
    if prog == "xcrun" and pos[:3] == ["devicectl", "device", "copy"]:
        dest = next((args[k + 1] for k, a in enumerate(args[:-1]) if a == "--destination"), "")
        if pos[3:4] == ["to"]:
            return "V4", "devicectl copy to"
        if pos[3:4] == ["from"] and not _ok_path(dest, cwd, env):
            return "V2", "devicectl copy from"
    if prog in ("npm", "pnpm", "yarn") and pos[:1] == ["version"] and (len(pos) > 1 or prog == "yarn" and args[1:]):
        return "V3", prog + " version"
    if prog in ("psql", "mysql", "sqlite3", "docker", "podman") and any(
            (t == "<" and seg[k + 1:k + 2] and seg[k + 1].endswith(".sql")) or (re.fullmatch(r"<[^<].*\.sql", t) is not None) for k, t in enumerate(seg)):
        return "V4", prog + " < sql file"
    if prog in ("tree", "base64", "qlmanage", "psql") and any(not _ok_path(o, cwd, env) for o in _out_values(args)):
        return "V2", prog + " output"
    if prog == "uniq" and len(pos) >= 2 and not _ok_path(pos[-1], cwd, env):
        return "V2", "uniq output"
    if prog in ("docker", "podman") and pos[:1] == ["exec"]:
        return _docker_exec(args, cwd, env, depth)
    if prog in ("sudo", "nohup"):
        return "V4", prog
    inner = _unwrap(prog, args)
    if inner is not None:
        hit = _segment(inner, cwd, env, raw, depth + 1, redir=False) if inner and depth < 6 else None
        if not hit and prog == "xargs" and inner[:1] and inner[0] in XARGS_MUTATE and not any(
                _ok_path(a, cwd, env) and not a.startswith("-") and a for a in inner[1:]):
            return "V2", "xargs " + inner[0]
        return hit
    if prog in ("npx", "bunx", "npm", "pnpm", "yarn", "bun") and (prog in ("npx", "bunx") or pos[:1] in (["exec"], ["dlx"], ["x"])):
        rest = args if prog in ("npx", "bunx") else args[args.index(pos[0]) + 1:]
        rest = [a for a in rest if a != "--"]
        while rest and rest[0].startswith("-"):
            rest = rest[2:] if rest[0] in ("-p", "--package") else rest[1:]
        return _segment(rest, cwd, env, raw, depth + 1, redir=False) if rest and depth < 6 else None
    why = _env_change(prog, args, pos)
    if why:
        return "V4", why
    if prog in git_guard.SHELLS:
        return _shell(args, raw, cwd, env, depth)
    if prog == "git":
        return _git(args)
    if prog in ("gh", "glab"):
        return _gh(prog, args, pos)
    if prog == "find":
        return _find(args, cwd, env, depth, redir)
    if prog == "sed":
        return _sed(args, cwd, env)
    if prog in ("awk", "gawk"):
        return _awk(args, cwd, env)
    if PY_NAME.fullmatch(prog) or NODE_NAME.fullmatch(prog) or RUBY_NAME.fullmatch(prog):
        if prog == "perl" or prog == "ruby":
            if any(re.fullmatch(r"-[A-Za-z]*i\S*", a) for a in args[:3]):
                files = [a for a in args[args.index("-e") + 2:] if not a.startswith("-")] if "-e" in args else []
                if not (files and all(_ok_path(f, cwd, env) for f in files)):
                    return "V2", prog + " -i"
        return _interp(prog, args, raw, cwd, env)
    if prog == "curl":
        return _curl(args, cwd, env)
    if prog == "wget":
        return _wget(args, cwd, env)
    if prog in ("ed", "ex"):
        return "V2", prog
    if prog == "patch":
        return None if "--dry-run" in args else ("V2", "patch")
    if prog in ("sort", "tree") and any(OUT_FLAG.fullmatch(a) for a in args) and prog == "sort":
        return None if all(_ok_path(a, cwd, env) for a in args if not a.startswith("-")) else ("V2", "sort -o")
    if prog in ("cp", "mv", "rm", "mkdir", "touch", "ln", "install", "truncate", "dd", "rsync", "chmod", "chown", "chgrp", "rmdir", "tee", "unlink", "mkfifo", "shred"):
        return _file_write(prog, args, pos, cwd, env)
    if prog == "screencapture" and args:
        return None if _ok_path(args[-1], cwd, env) else ("V2", "screencapture")
    return None


def _worst(hits):
    return min(hits, key=lambda h: PRIORITY.index(h[0])) if hits else None


def classify_command(command, cwd="", env=None, depth=0):
    """(category, reason) when the command is a known violation for the main thread, else None."""
    env = os.environ if env is None else env
    if not isinstance(command, str) or depth > 3:
        return None
    found = []
    lines, subs = git_guard.split_lines(HEREDOC.sub(lambda m: m.group(0).replace(m.group(3), "", 1), command))
    found += [h for h in (classify_command(s, cwd, env, depth + 1) for s in subs) if h]
    known, cur = {}, cwd
    scr = {n for n, v in SCRATCH_ASSIGN.findall(command) if SCRATCH_HINT.search(v)}
    for n, words in FOR_LOOP.findall(command):
        if words.split() and all(_ok_path(w, cwd, env) for w in words.split()):
            scr.add(n)
    for line in lines:
        plain = FD_DUP.sub(" ", line)
        bare = QUOTED_STR.sub("''", plain)
        if BACKGROUND.search(bare):
            found.append(("V4", "background process"))
        redir = ">" in bare or "<>" in bare
        line = FIND_ESC.sub(lambda m: FIND_TOKENS[m.group()], REV_BRACE.sub("@REF", plain))
        for seg in git_guard.segments(line):
            local = dict(known)
            for tok in seg:
                if ASSIGN.fullmatch(tok) and not re.search(r"[$`]", tok):
                    local.update([tok.split("=", 1)])
                else:
                    break
            seg = [VAR_REF.sub(lambda m: local.get(m.group(1) or m.group(2), "$TMPDIR" if (m.group(1) or m.group(2)) in scr else m.group(0)), tok) for tok in seg]
            if all(re.fullmatch(r"[A-Za-z_]\w*=[^$`]*", tok) for tok in seg):
                known.update(tok.split("=", 1) for tok in seg)
            hit = _segment(seg, cur, env, command, depth, redir)
            if hit:
                found.append(hit)
            cur = _after_cd(seg, cur)
    return _worst(found)


def deny_message(category, reason):
    """The one-line deny text: the category, what matched and the next step."""
    return "Main guard %s (%s: %s): spawn %s instead, or the user must say it directly (G07)." % (
        category, CATEGORIES.get(category, "violation"), _short(reason), NEXT_STEP.get(category, "implement"))


def _ctx_exec(args, cwd, env):
    lang, code = args.get("language"), args.get("code")
    if lang == "shell":
        return classify_command(code, cwd, env)
    if not isinstance(code, str):
        return None
    why = (_py_violation(code, cwd, env) if lang == "python" else _node_violation(code, cwd, env) if lang in ("javascript", "typescript")
           else _ruby_violation(code, cwd, env) if lang in ("ruby", "perl") else None)
    return ("V6", "ctx_execute %s: %s" % (lang, why)) if why else None


def classify(payload, env=None):
    """(verdict, category, reason) for one PreToolUse payload. No override here; see `decide`."""
    env = os.environ if env is None else env
    if _state.agent_role(payload) != _state.MAIN_AGENT:
        return "allow", "not_main", ""
    tool, args = payload.get("tool_name"), payload.get("tool_input") or {}
    cwd = payload.get("cwd") or ""
    if tool in WRITE_TOOLS:
        path = args.get("notebook_path") if tool == "NotebookEdit" else args.get("file_path")
        if allowed_write_path(path, cwd, env):
            return "allow", "ok", ""
        return "deny", "V1", "%s %s" % (tool, path)
    if tool == "Bash":
        hit = classify_command(args.get("command"), cwd, env)
    elif tool == CTX_EXEC:
        hit = _ctx_exec(args, cwd, env)
    elif tool == CTX_BATCH:
        cmds = [c.get("command") for c in args.get("commands") or [] if isinstance(c, dict)]
        hit = _worst([h for h in (classify_command(c, cwd, env) for c in cmds) if h])
    else:
        return "allow", "ok", ""
    return ("deny", hit[0], hit[1]) if hit else ("allow", "ok", "")


def _plain_content(content):
    return isinstance(content, str) or (isinstance(content, list) and all(isinstance(b, dict) and b.get("type") == "text" for b in content))


def _prompt_text(rec):
    """The text of a real human prompt record, or None when the record is not one (the scan goes on past it)."""
    msg = rec.get("message") if isinstance(rec, dict) else None
    if rec.get("type") != "user" or not isinstance(msg, dict) or any(rec.get(k) for k in ("isMeta", "isSidechain", "isCompactSummary")):
        return None
    if rec.get("toolUseResult"):
        return None
    origin = rec.get("origin")
    if isinstance(origin, dict):
        if origin.get("kind", "human") != "human":
            return None
    elif origin is not None or not _plain_content(msg.get("content")):   # no origin field: human only when plain text or text blocks
        return None
    content = msg.get("content")
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        content = "\n".join(b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
    if not isinstance(content, str):
        return None
    clean = SYSTEM_REMINDER.sub("", content)
    if HARNESS_PROMPT.match(clean) or (clean.strip() == "" and clean != content):
        return None
    return "" if COMMAND_PROMPT.match(clean) or USER_ACTION.match(clean) else clean


def _last_user_prompt(path):
    """The text of the last real human prompt in a transcript tail, or ''. The scan stops at the first one: a slash command, an
    image-only prompt or a newer prompt with no phrase must not fall back to an older prompt that had one."""
    try:
        size = os.path.getsize(path)
        for window in TAIL_BYTES:
            with open(path, "rb") as fh:
                fh.seek(max(0, size - window))
                raw = fh.read().decode("utf-8", "replace").splitlines()
            for line in reversed(raw[1:] if size > window else raw):
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                text = _prompt_text(rec)
                if text is not None:
                    return text
            if size <= window:
                break
    except OSError:
        pass
    return ""


def direct_phrase(text):
    """True when a sentence asks for direct work, outside a quote, with no negation word in its clause and no restricting conjunction
    (but, except, however and their Vietnamese forms) after the phrase in the same sentence."""
    for part in STRONG.split(QUOTED.sub(" ", text or "")):
        m = DIRECT.search(part)
        if m and not RESTRICT.search(part[m.end():]) and any(DIRECT.search(s) and not NEGATION.search(s) for s in SENTENCE.split(part)):
            return True
    return False


def override(payload, env=None):
    """True when the user allowed direct work: AGENT_HUB_DIRECT=1 in this process, or a direct phrase in their last real prompt."""
    env = os.environ if env is None else env
    if env.get("AGENT_HUB_DIRECT", "").strip() == "1":
        return True
    path = payload.get("transcript_path")
    return isinstance(path, str) and direct_phrase(_last_user_prompt(path))


def decide(payload, env=None):
    """`classify`, then the user override: a denied call the user allowed becomes `allow` with category `override`."""
    verdict, category, reason = classify(payload, env)
    if verdict == "deny" and override(payload, env):
        return "allow", "override", reason
    return verdict, category, reason
