#!/usr/bin/env python3
"""moment.py <PreToolUse|PostToolUse|PostToolUseFailure|SessionStart>: deliver a rule at the moment it applies.

Reads hooks/moments.json. Each moment fires once per spawn and injects one or more rule slices
(scripts/rule-slice.py) or a one-line note as additionalContext.

Three points may refuse a call, for an agent-hub:implement spawn only. The two baseline points do so at most `max_blocks` times
per spawn, after which the call goes through with a warning (a systemMessage for the user, one line for the model):
  baseline  a write to a code file of the session's project (`CLAUDE_PROJECT_DIR` and the call's `cwd`: their git root
            and its worktrees; a registered hub adds its repos and theirs) before a test runner finished in this spawn. A certain
            write: a write tool, or in a shell command a redirect, tee, `sed -i` or a script's write call. A runner counts as the command
            word of a shell segment (`runners.runs_tests`), not as text, and only a test run: lint, build, type
            check, `agent-hub check`, `--version` and `--collect-only` calls do not open it. One that never ran (the
            shell's own `command not found` for the runner, a launch failure, exit 126/127 with no test summary) does
            not count; a red run does. A spawn that read `.cm-tmp/*/progress.yaml` (the Read tool, or `cat`, `head`,
            `less`, `sed -n` of it: a resume from a ceiling stop) is exempt: it gets
            the text once as a note.
  baseline-guess  as baseline, with its own count, for a shell command that only may write: not known as read-only and
            naming such a file (of `cp`, only its destination counts).
  commit    every time, and on a fault of the check too: a `git commit` that does not show both a `Refs:` and a `Review: batch` line
            (an unmarked commit would pass the push gate of git_guard.py unreviewed), that is on the base branch or on no branch, or
            that takes a migration or a changed or deleted test file of HEAD. A commit the text does not show (a message the shell
            builds, a branch change in the same call, an amend, `git revert` and the like) is refused with what to write instead.
            Not seen: a script file or make that commits, and the commits `git merge` and `git rebase` make.
AGENT_HUB_BLOCKS=0 or plugin option hook_blocks=off turns them into notes; AGENT_HUB_MOMENTS=0 or plugin
option moment_hooks=off turns this hook off.

A moment with role `*` reaches the main thread and every `agent-hub:` agent, not another plugin's subagent.
A subagent's own compaction does not re-arm its notes: only SessionStart(compact) of the main thread advances
the generation, so a subagent that compacts mid-spawn is not told a second time.
Shell writes are seen from the command text only (redirects, tee, sed -i, a python or node heredoc's write call);
a write a script makes by other means is not.

Every fact is a marker file of hooks/_state.py (claim, claimed, claim_once, take_block), never a load-then-save:
the hooks of parallel tool calls run at once, and a marker, made by one O_EXCL create, cannot be lost to a
concurrent writer. A PreToolUse hook also fires for a call that permissions then deny, so PreToolUse makes only
"this note was delivered" and "this call was refused". What needs the call to have run (a test command
finished, a write happened, the call number) is made on PostToolUse and PostToolUseFailure.

Always exits 0. A refusal is a `permissionDecision: deny` envelope on stdout. Any failure outside the commit point ends with
no output, so it never blocks or changes a call.
"""
import importlib.util
import json
import os
import re
import sys

if sys.version_info < (3, 11):  # the doctor hook reports it; stay silent here
    sys.exit(0)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import _common  # noqa: E402
import _state  # noqa: E402
import git_guard  # noqa: E402
import runners  # noqa: E402

CODE = r"\.(?:tsx?|mts|cts|jsx?|mjs|cjs|py|rs|go|java|rb|php|sh|css|scss|vue|svelte|swift|kt|c|cpp|h|html|sql)$"
BASELINE_CODE = r"\.(?:tsx?|mts|cts|jsx?|mjs|cjs|py|rs|go|java|rb|php|sh|vue|svelte|swift|kt|c|cpp|h)$"   # CODE minus what no recognised runner tests
UI = r"\.(?:tsx|jsx|vue|svelte|css|scss|html)$"
NAMED = {"CODE": CODE, "UI": UI}
TEMPORARY = re.compile(r"(?:^|/)(?:tmp|\.cm-tmp|scratchpad|claude-backups)/|^/var/folders/|^/private/|\$\{?TMP")
PROGRESS = re.compile(r"(?:^|/)\.cm-tmp/[^/]+/progress\.yaml$")
QUOTED_HEREDOC = re.compile(r"\$\(\s*cat\s+<<-?\s*(['\"])\w+\1")
WEB_TOOL = re.compile(r"WebSearch|WebFetch|mcp__kindly|mcp__plugin_context7")
WRITE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
VARIABLE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
ASSIGNMENT = re.compile(r"(?m)(?:^|[;&|]|\b(?:export|local)[ \t])[ \t]*([A-Za-z_]\w*)=(\"[^\"]*\"|'[^']*'|[^\s;&|<>()]*)")
MESSAGE_ELSEWHERE = {"-F", "--file", "-C", "-c", "--reuse-message", "--reedit-message", "--fixup", "--squash", "-t", "--template", "--no-edit"}
REFS_LINE = re.compile(r"(?m)^\s*Refs:[ \t]*\S")
MAX_GENERATIONS = 64   # compactions counted per spawn; past it the main thread's notes stop re-arming
# For the baseline point: a command outside these lists that names a code file of the project counts as writing it.
READERS = {"cat", "head", "tail", "less", "more", "grep", "egrep", "fgrep", "rg", "ag", "fd", "bat", "ls", "tree", "stat", "file", "du", "wc", "nl",
           "cut", "tr", "uniq", "column", "comm", "paste", "diff", "cmp", "jq", "echo", "printf", "pwd", "which", "type", "basename", "dirname",
           "realpath", "readlink", "md5", "md5sum", "shasum", "sha256sum", "od", "xxd", "hexdump", "strings", "test", "[", "[[", "true", "false",
           "for", "case", "done", "fi", "esac", "read", "export", "set", "local", "unset", "wait", "sleep", "mypy", "flake8", "pylint",
           "agent-hub", "gitnexus", "tac", "sha1sum", "sha512sum", "cksum", "codegraph"}
GIT_READERS = {"status", "diff", "log", "show", "blame", "grep", "ls-files", "ls-tree", "rev-parse", "rev-list", "cat-file", "merge-base", "branch",
               "describe", "shortlog", "reflog", "config", "remote", "check-ignore", "check-attr", "name-rev", "for-each-ref", "worktree", "add",
               "commit", "tag", "fetch", "push", "hash-object"}
GH_READERS = {"diff", "view", "list", "status", "checks"}   # `gh <noun> <one of these>`
FIXING = {"--fix", "--unsafe-fixes", "--write", "format"}   # a linter or checker given one of these rewrites files
QUOTED_OR_COMMENT = re.compile(r"\\.|'[^']*'|\"(?:[^\"\\]|\\.)*\"|(?<![^\s;&|(])#[^\n]*", re.S)
SEPARATOR = re.compile(r"(\|\||&&|(?<!>)\||(?<![<>|&])&(?![>&])|[;\n()])")

BASELINE_REFUSAL = ("agent-hub: this spawn has not run the baseline tests yet. `agents/implement.md` Workflow step 5: run `git status --porcelain`, "
                    "then the project's tests, before the first edit; a red baseline is `needs_user_input` quoting the first failure.")
COMMIT_REFUSAL = ("agent-hub: commit refused: %s. An implement spawn commits only a tweak (`refs/roles/implement/close-task.md § Tweak close`): on its feature "
                  "branch, with `Refs: <change> / <task ids>` and `Review: batch` each on its own line of the message. Any other change is not yours to "
                  "commit: return the file list.")
BASELINE_WARNING = "agent-hub: an implement spawn edited code with no baseline test run (refused %d times, then let through)."
BASELINE_RISK = "agent-hub: this code edit went through without the baseline test run; state that under `## Risks` of your return."
GUESS_WARNING = ("agent-hub: an implement spawn may have edited code with no baseline test run (a command naming a code file was refused %d times, "
                 "then let through).")
GUESS_RISK = "agent-hub: this command may have edited code without the baseline test run; if it did, state that under `## Risks` of your return."
COMMIT_MAKERS = {"commit-tree", "revert", "am", "cherry-pick"}   # they commit without the message rules
MIGRATION = re.compile(r"(?:^|/)(?:migrations?|migrate|alembic|flyway|liquibase)/|(?:^|/)[vVuU]\d[\w.]*__[^/]*$|(?:^|/)\d{3,}[^/]*\.sql$")
OTHER_TEST = re.compile(r"(?:Tests?|Spec|_spec)\.\w+$")   # XTest.java, x_spec.rb: beside the names test-integrity.py knows

def load_config():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "moments.json"), encoding="utf-8") as handle:
        return json.load(handle)


def load_script(name):
    """A module of scripts/ whose file name holds a hyphen."""
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), _common.plugin_root() / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def expand(text, values):
    """`text` with each `$name` or `${name}` found in `values` replaced; the others stay as written."""
    return VARIABLE.sub(lambda found: values.get(found.group(1) or found.group(2), found.group(0)), text)


def assigned_values(shell):
    """{name: value} of the plain `NAME=value` assignments of a command (heredoc bodies blanked), quoted text skipped."""
    quoted = quoted_spans(shell)
    values = {}
    for found in ASSIGNMENT.finditer(shell):
        if not any(a < found.start(1) < b for a, b in quoted):
            values[found.group(1)] = expand(found.group(2).strip("\"'"), values)
    return values


def quoted_spans(shell):
    return [(q.start(), q.end()) for q in re.finditer(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", shell)]


def script_writes(code):
    """Paths the text of a python or node script opens for writing."""
    return (re.findall(r"open\(\s*[rf]?['\"]([^'\"]+)['\"]\s*,\s*['\"][wa]b?\+?['\"]", code)
            + re.findall(r"Path\(\s*[rf]?['\"]([^'\"]+)['\"]\s*\)\.write_(?:text|bytes)\(", code)
            + re.findall(r"writeFileSync\(\s*['\"]([^'\"]+)['\"]", code))


def blank_heredocs(command):
    """(`command` with each heredoc body blanked, same length; [(position, paths written)] of its python or node bodies)."""
    shell, scripts = command, []
    for found in HEREDOC.finditer(command):
        head = command[command.rfind("\n", 0, found.start()) + 1:found.start()]
        body = found.group(3)
        if re.search(r"\b(?:python3?|node)\b", head):
            scripts.append((found.start(), script_writes(body)))
        shell = shell[:found.start(3)] + " " * len(body) + shell[found.end(3):]
    return shell, scripts


def bash_write_targets(command):
    """Paths a shell command writes, as far as its text shows: redirects, tee, sed -i, and a python heredoc's open(..., 'w') or write_text.
    A variable the command itself assigns is resolved; any other stays in the path."""
    shell, scripts = blank_heredocs(command)
    targets = [path for _, paths in scripts for path in paths]
    quoted = quoted_spans(shell)
    for found in re.finditer(r"(?<![0-9&>=-])>>?\s*([^\s&|;<>()]+)", shell):
        if not any(a < found.start() < b for a, b in quoted):
            targets.append(found.group(1))
    targets += re.findall(r"\btee\s+(?:-a\s+)?([^\s|;&]+)", shell)
    targets += re.findall(r"\bsed\s+(?:-[a-zA-Z]*\s+)*-i[^\n|;&]*?([^\s|;&]+)\s*(?=$|\n|;|&&|\|)", shell)
    values = assigned_values(shell)
    paths = [expand(t.replace('"', "").replace("'", ""), values) for t in targets if not t.startswith("&")]
    return [p for p in paths if p and p not in ("/dev/null", "/dev/stderr", "/dev/stdout")]


def only_reads(words):
    """True when this command is known not to rewrite a file it names. A test or check run is one of them."""
    name, args = os.path.basename(words[0]), words[1:]
    if runners.INERT.intersection(args):
        return True
    if name == "git":
        at = 0
        while at < len(args) and args[at].startswith("-"):
            at += 2 if args[at] in git_guard.GOPT_ARG else 1
        return args[at:at + 1] != [] and args[at] in GIT_READERS and not any(a.startswith("--output") for a in args)
    if name == "find":
        if any(a == "-delete" or a.startswith("-fprint") for a in args):
            return False
        return all(only_reads(args[at + 1:]) for at, a in enumerate(args[:-1]) if a in ("-exec", "-execdir", "-ok", "-okdir"))
    if name == "sed":
        return not any(re.match(r"-[nErsz]*i|--in-place", a) for a in args)
    if name == "sort":
        return not any(a.startswith(("-o", "--output")) or re.fullmatch(r"-[a-zA-Z]*o", a) for a in args)
    if name in ("ast-grep", "sg"):
        return not any(a in ("--update-all", "--interactive") or re.fullmatch(r"-[a-zA-Z]*[Ui][a-zA-Z]*", a) for a in args)
    if name == "gh":
        return args[1:2] != [] and args[1] in GH_READERS
    if name == "tar":
        return tar_only_reads(args)
    if runners.PYTHON.fullmatch(name) and runners.python_module(args) in ("py_compile", "compileall"):
        return True
    if name in ("awk", "yq"):
        return not {"-i", "--inplace"}.intersection(args)
    if (name in git_guard.SHELLS and "-n" in args) or ("--check" in args and not {"--fix", "--write"}.intersection(args)):
        return True
    return name in READERS or (runners.is_runner(words, broad=True) and not FIXING.intersection(args))


def tar_only_reads(args):
    """True for a tar create or list: the files it names are read. Extracting or `--remove-files` changes them."""
    modes = "".join(a.lstrip("-") for at, a in enumerate(args) if re.fullmatch(r"-[a-zA-Z]+", a) or (at == 0 and not a.startswith("-")))
    if "x" in modes or {"--extract", "--get", "--remove-files"}.intersection(args):
        return False
    return bool(set(modes) & set("ct") or {"--create", "--list"}.intersection(args))


def command_words(words):
    """The command of a shell segment behind wrappers and `rtk [proxy]`; [] for a `command -v` or `-V` lookup."""
    rest = runners.unwrap(words)
    if rest[:1] in (["-v"], ["-V"]) and len(rest) < len(words) and words[-len(rest) - 1] == "command":
        return []
    if rest and os.path.basename(rest[0]) == "rtk":
        return command_words(rest[2 if rest[1:2] == ["proxy"] else 1:])
    return rest


def copy_destinations(folder, args):
    """The paths a `cp` writes: its destination, or, into a folder, the destination joined with each source's name."""
    operands, target, rest = [], None, iter(args)
    for arg in rest:
        option = re.match(r"(?:-[a-su-zA-SU-Z]*t|--target-directory(?:=|$))(.*)", arg)
        if re.match(r"\d*[<>]", arg):   # a redirect, taken by `bash_write_targets`; a bare `>` takes the next word
            if re.fullmatch(r"\d*[<>]+", arg):
                next(rest, None)
        elif option:
            target = option.group(1) or next(rest, None)
        elif not arg.startswith("-"):
            operands.append(arg)
    if target is None:
        if len(operands) < 2:
            return []
        *operands, target = operands
        where = resolve(folder, target)
        unknown = "$" in target and not re.search(BASELINE_CODE, target)
        if not (len(operands) > 1 or target.endswith("/") or unknown or (where and os.path.isdir(where))):
            return [target]
    return [os.path.join(target, os.path.basename(source.rstrip("/"))) for source in operands]


def resolve(base, path):
    """`path` as an absolute path seen from `base`, or None when the text does not say where it is."""
    path = os.path.expanduser(path)
    if "$" in path or "`" in path or not (os.path.isabs(path) or base):
        return None
    return os.path.normpath(os.path.join(base or os.sep, path))


def shell_writes(command, cwd, depth=0):
    """[(folder it is relative to, path, certain)] a shell command may write. Certain: what `bash_write_targets` sees, a
    script's write call and the files of `sed -i` or `tee`. Guessed: each file named by another command not known as
    read-only. `cd`, `git -C` and subshells move the folder; None is a folder the text does not show."""
    shell, scripts = blank_heredocs(command)
    shell = QUOTED_OR_COMMENT.sub(lambda m: " " * len(m.group(0)) if m.group(0).startswith("#") else m.group(0), shell)
    mask = QUOTED_OR_COMMENT.sub(lambda m: "q" * len(m.group(0)), shell)
    values = {"HOME": os.path.expanduser("~"), **assigned_values(shell)}
    cuts = [(0, 0, "")] + [(m.start(), m.end(), m.group(1)) for m in SEPARATOR.finditer(mask)]
    folders, writes = [cwd], []
    for (_, start, separator), (end, _, _) in zip(cuts, cuts[1:] + [(len(shell), 0, "")]):
        if separator == "(":
            folders.append(folders[-1])
        elif separator == ")" and len(folders) > 1:
            folders.pop()
        piece = shell[start:end]
        writes += [(folders[-1], expand(path, values), True) for path in bash_write_targets(piece)]
        writes += [(folders[-1], path, True) for at, paths in scripts if start <= at < end for path in paths]
        for words in git_guard.segments(re.sub(r"\$\{(\w+)\}", r"$\1", expand(piece, values))):
            words = command_words(words)
            while words and words[0].startswith("-"):   # options of a wrapper such as `xargs -0`
                words = words[1:]
            if not words:
                continue
            name, args, folder = os.path.basename(words[0]), words[1:], folders[-1]
            if name in ("cd", "pushd", "popd"):
                where = [a for a in args if a == "-" or not a.startswith("-")]
                folders[-1] = None if name == "popd" or where[:1] == ["-"] else resolve(folder, where[0] if where else "~")
                continue
            if depth < 3 and name in git_guard.SHELLS:
                for at, arg in enumerate(args[:-1]):
                    if re.fullmatch(r"-[a-z]*c", arg):
                        writes += shell_writes(args[at + 1], folder, depth + 1)
            for at, arg in enumerate(args[:-1]):
                if arg in ("-c", "-e") and (runners.PYTHON.fullmatch(name) or name == "node"):
                    writes += [(folder, path, True) for path in script_writes(args[at + 1])]
                elif arg == "-C" and name == "git":
                    folder = resolve(folder, args[at + 1])
            if only_reads(words):
                continue
            if name == "cp":
                writes += [(folder, path, False) for path in copy_destinations(folder, args)]
                continue
            for word in args:
                value = re.sub(r"^\d*[<>]+", "", word).split("=", 1)[-1]
                if value and "://" not in value and not re.search(r"\s", value):
                    writes.append((folder, value, name in ("sed", "tee")))
    if depth < 3:
        for inner in git_guard.split_lines(command)[1]:   # `$( )` inside double quotes is run too
            writes += shell_writes(inner, cwd, depth + 1)
    return writes


def git_place(folder):
    """(working tree root, shared git folder) of the repository holding `folder`, read from disk, or None."""
    from project_registry import real
    while True:
        marker = os.path.join(folder, ".git")
        if os.path.isdir(marker):
            return folder, real(marker)
        if os.path.isfile(marker):   # a worktree or submodule
            with open(marker, encoding="utf-8") as handle:
                store = os.path.normpath(os.path.join(folder, handle.readline().partition("gitdir:")[2].strip()))
            if os.path.basename(os.path.dirname(store)) == "worktrees":
                store = os.path.dirname(os.path.dirname(store))
            return folder, real(store)
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder = parent


def session_project(cwd):
    """([root folders], {shared git folders}) of the session: `CLAUDE_PROJECT_DIR`, and the repository `cwd` is in.
    A root that is a registered hub brings in the repos the hub lists."""
    import project_registry   # loaded only for a call that writes code
    declared = os.environ.get("CLAUDE_PROJECT_DIR")
    roots, stores = [], set()
    for folder, primary in ((declared, True), (cwd, not declared)):
        if not folder:
            continue
        place = git_place(folder)
        if place:
            stores.add(place[1])
        if place or primary:
            root = place[0] if place else folder
            roots += [os.path.normpath(root), project_registry.real(root)]
    hubs = {project_registry.real(root) for root in roots}
    for hub, repo in project_registry.registered_repos():
        if project_registry.real(hub) in hubs:
            roots.append(repo)
            place = git_place(repo)
            if place and place[0] == repo:   # not the whole repository around a listed subfolder
                stores.add(place[1])
    return roots, stores


def in_project(path, project):
    """True when `path` is under a root of the session or in a worktree of its repository; True too when either is unknown."""
    roots, stores = project
    if path is None or not roots:
        return True
    from project_registry import real
    physical = real(path)
    if any(p == root or p.startswith(os.path.join(root, "")) for root in roots for p in (path, physical)):
        return True
    place = git_place(os.path.dirname(physical))
    return bool(place) and place[1] in stores


def baseline_point(payload, targets):
    """'baseline' when the call writes a code file of the session's project, 'baseline-guess' when it only may, else None."""
    cwd = payload.get("cwd") or None
    if payload.get("tool_name") == "Bash":
        writes = shell_writes((payload.get("tool_input") or {}).get("command") or "", cwd)
    else:
        writes = [(cwd, path, True) for path in targets]
    code = [(base, path, certain) for base, path, certain in writes if re.search(BASELINE_CODE, path) and not is_temporary(path)]
    if not code:
        return None
    project = session_project(cwd)
    found = {certain for base, path, certain in code if in_project(resolve(base, path), project)}
    return ("baseline" if True in found else "baseline-guess") if found else None


def git_calls(command, depth=0):
    """[(subcommand, arguments after it)] for each real git invocation: quoted text, heredoc bodies and comments are not commands."""
    lines, substitutions = git_guard.split_lines(command)
    calls = []
    if depth < 3:
        for inner in substitutions:
            calls += git_calls(inner, depth + 1)
    for line in lines:
        for segment in git_guard.segments(line):
            at = 0
            while at < len(segment) and (re.fullmatch(r"\w+=.*", segment[at]) or segment[at] in git_guard.WRAP):
                at += 1
            if at >= len(segment) or os.path.basename(segment[at]) != "git":
                continue
            args, i = segment[at + 1:], 0
            while i < len(args) and args[i].startswith("-"):
                i += 2 if args[i] in git_guard.GOPT_ARG else 1
            if i < len(args):
                calls.append((args[i], args[i + 1:]))
    return calls




def shell_expands(command):
    """True when the command text has a `$name`, `${`, `$(` or backtick outside single quotes: a value built by the shell."""
    quote, at = None, 0
    while at < len(command):
        char = command[at]
        if quote == "'":
            quote = None if char == "'" else quote
        elif char == "\\":
            at += 1
        elif char == "`" or (char == "$" and re.match(r"[\w({]", command[at + 1:at + 2] or " ")):
            return True
        elif char in "'\"":
            quote = None if quote == char else (quote or char)
        at += 1
    return False


def single_quoted(message, command):
    """True when the command passes this message as a `-m`/`--message` value in single quotes: the text itself, whatever else the command does with `$`."""
    return bool(re.search(r"(?:-[a-zA-Z]*m\s*|--message[=\s]\s*)'" + re.escape(message) + "'", command))


def commit_state(command):
    """None when the command makes no commit; else 'refs', 'no-refs', or 'unread' when the message is not in the command
    (`-F`, no `-m`, or a `-m` value the shell builds: `$MSG`, `$(cat f)`, a backtick). A quoted-heredoc `$(cat <<'EOF'` and a value
    the command single-quotes are the text itself, whatever else the command expands."""
    verdict = None
    for subcommand, args in git_calls(command):
        if subcommand != "commit":
            continue
        messages, i = [], 0
        while i < len(args):
            arg = args[i]
            if arg in MESSAGE_ELSEWHERE or arg.startswith(("--file=", "--fixup=", "--squash=", "--reuse-message=", "--template=")):
                return "unread"
            if arg.startswith("--message="):
                messages.append(arg.split("=", 1)[1])
            elif (arg == "--message" or re.fullmatch(r"-[a-zA-Z]*m", arg)) and i + 1 < len(args):
                messages.append(args[i + 1])
                i += 1
            i += 1
        built = [m for m in messages if re.search(r"[$`]", m) and not QUOTED_HEREDOC.match(m) and not single_quoted(m, command)]
        if not messages or (built and shell_expands(command)):
            return "unread"
        verdict = "refs" if REFS_LINE.search("\n\n".join(messages)) and verdict != "no-refs" else "no-refs"
    return verdict


def read_commit(args, command, folder):
    """(message, takes_more) of one `git commit`: takes_more when it commits files beyond the index. git_guard.Unclear when the
    message is not in the text or in a readable file."""
    parts, takes_more, rest = [], False, iter(git_guard.without_redirects(args))
    for arg in rest:
        name, _, value = arg.partition("=")
        if name == "--amend" or name in MESSAGE_ELSEWHERE - {"-F", "--file"}:
            raise git_guard.Unclear("`%s` does not show the message; make a new commit with `-m` or `-F <file>`" % name)
        if name in ("-F", "--file") or re.fullmatch(r"-[a-zA-Z]*F", arg):
            parts.append(message_file(value or next(rest, ""), command, folder))
        elif name == "--message" or re.fullmatch(r"-[a-zA-Z]*m", arg):
            text = value or next(rest, "")
            if re.search(r"[$`]", text) and not QUOTED_HEREDOC.match(text) and not single_quoted(text, command) and shell_expands(command):
                raise git_guard.Unclear("the shell builds the message; write it out in single quotes or a quoted heredoc")
            parts.append(text)
        elif arg in ("--author", "--date", "--cleanup", "--trailer"):
            next(rest, None)
        takes_more = (takes_more or not arg.startswith("-") or name in ("--all", "--include", "--only", "--patch", "--interactive", "--pathspec-from-file")
                      or bool(re.match(r"-[a-zA-Z]*[aiop]", arg) and not re.match(r"-[qsnv]*m", arg)))
    if not parts:
        raise git_guard.Unclear("the command shows no message; pass it with `-m` or `-F <file>`")
    return "\n\n".join(parts), takes_more


def message_file(name, command, folder):
    """The text `git commit -F <name>` reads."""
    if name == "-":
        bodies = HEREDOC.findall(command)
        if len(bodies) != 1 or (not bodies[0][0] and re.search(r"[$`]", bodies[0][2])):
            raise git_guard.Unclear("the message on stdin is not one quoted heredoc")
        return bodies[0][2]
    path = git_guard.joined(folder, name)
    if not path or not os.path.isfile(path) or bash_write_targets(command):
        raise git_guard.Unclear("the message file is not there yet; write it in an earlier call, then commit")
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def guarded_paths(folder, whole_tree):
    """The migrations, and the test files of HEAD changed or deleted, in the index (with `whole_tree`, in the working tree too)."""
    import batch
    import main_guard_rules
    integrity = load_script("test-integrity")
    top = batch.git(folder, "rev-parse", "--show-toplevel").rstrip("\n")
    fields = batch.git(top, "diff", "--cached", "--name-status", "--no-renames", "-z", "HEAD").split("\0")
    changed = {path: status for status, path in zip(fields[::2], fields[1::2])}
    if whole_tree:
        entries = batch.git(top, "status", "--porcelain", "--no-renames", "-uall", "-z").split("\0")
        changed.update({entry[3:]: "A" if entry[:2] == "??" else "M" for entry in entries if entry and entry[3:] not in changed})
    found = []
    for path, status in sorted(changed.items()):
        folders, base = path.split("/")[:-1], os.path.basename(path)
        if MIGRATION.search(path) or main_guard_rules.DB_FILE.search(base):
            found.append("%s (migration)" % path)
        elif status != "A" and (integrity.is_test(path) or OTHER_TEST.search(base)
                                or (integrity.TEST_DIRS.intersection(folders) and not base.endswith(".md"))):
            found.append("%s (existing test)" % path)
    return found


def judge_commit(command, cwd):
    """Raises git_guard.Unclear or Refused when an implement spawn may not make the commit this command makes."""
    import batch
    earlier, commits = [], []
    for folder, program, args in git_guard.calls(command, cwd):
        sub, rest = (args + [""])[0], args[1:]
        if program == "opaque" and re.search(r"\bgit\b.*\bcommit\b", sub, re.S):
            raise git_guard.Unclear("the command builds or hides a commit; write `git commit` as a plain command")
        if program != "git":
            continue
        stops = {"--abort", "--quit"}   # `-n` is --no-verify for am, and `--skip` goes on committing the rest
        if sub in ("cherry-pick", "revert"):
            stops |= {"-n", "--no-commit"}
        if sub in COMMIT_MAKERS and not stops.intersection(rest):
            raise git_guard.Refused("`git %s` makes a commit without the two lines" % sub)
        if sub == "commit":
            commits.append(folder)
        elif not commits and sub not in ("add", "status", "diff", "log", "show", "rev-parse", "ls-files") and rest != ["--show-current"]:
            earlier.append("git " + sub)
        if sub == "add" and any(re.match(r"--force|-[a-zA-Z]*f", a) for a in rest):
            earlier.append("git add --force")
    written = [args for sub, args in git_calls(command) if sub == "commit"]
    if not commits and not written:
        return
    if len(commits) != 1 or len(written) != 1:
        raise git_guard.Unclear("write one plain `git commit` per call")
    if earlier:
        raise git_guard.Unclear("run `%s` in an earlier call, then commit" % earlier[0])
    folder = commits[0]
    if not folder or not os.path.isdir(folder):
        raise git_guard.Unclear("the command does not show an existing repository; write its path out")
    message, takes_more = read_commit(written[0], command, folder)
    missing = [line for line, there in (("`Refs:`", REFS_LINE.search(message)), ("`Review: batch`", batch.MARK.search(message))) if not there]
    if missing:
        raise git_guard.Refused("the message has no %s line" % " and no ".join(missing))
    batch.git(folder, "rev-parse", "--verify", "HEAD^{commit}")
    repo = git_guard.Repo(folder)
    if repo.branch is None:
        raise git_guard.Refused("no branch is checked out")
    if repo.is_base(repo.branch):
        raise git_guard.Refused("`%s` is the base branch%s" % (repo.branch, "" if repo.known_base else ", or cannot be told from it"))
    adds = any(sub == "add" for sub, _ in git_calls(command))
    guarded = guarded_paths(folder, takes_more or adds)
    if guarded:
        raise git_guard.Refused("it would take %s%s, which is reviewed before it is committed%s" % (
            ", ".join(guarded[:5]), " and %d more" % (len(guarded) - 5) if guarded[5:] else "",
            "; to leave a file out, stage the others by name in an earlier call and commit without paths" if takes_more or adds else ""))


def commit_refusal(payload):
    """The reason this call's commit is refused, or None. A fault in the check refuses a command that names a commit."""
    command = (payload.get("tool_input") or {}).get("command") or ""
    if payload.get("tool_name") != "Bash" or not re.search(r"\bgit\b", re.sub(r"[\\'\"]", "", command)):
        return None
    try:
        judge_commit(command, payload.get("cwd") or os.getcwd())
    except (git_guard.Refused, git_guard.Unclear) as why:
        return COMMIT_REFUSAL % why
    except Exception as err:
        if re.search(r"\bcommit\b", command):
            return COMMIT_REFUSAL % ("the check failed (%s)" % err)
    return None


def is_temporary(path):
    return bool(TEMPORARY.search(path))


def targets_of(payload):
    """Paths the call writes (write tools and shell writes), temporary paths left out."""
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input") or {}
    if tool in WRITE_TOOLS:
        found = [tool_input.get("file_path") or tool_input.get("notebook_path") or ""]
    elif tool == "Bash":
        found = bash_write_targets(tool_input.get("command") or "")
    else:
        found = []
    return [p for p in found if isinstance(p, str) and p and not is_temporary(p)]


def touched_text(payload):
    """Every path or command text of the call, for a `touch` moment."""
    tool_input = payload.get("tool_input") or {}
    return " ".join(str(tool_input.get(k) or "") for k in ("file_path", "path", "command", "pattern"))


def role_matches(moment, role):
    roles = moment.get("roles") or []
    return ("*" in roles and bool(role)) or role in roles


def pattern_of(moment, key="match"):
    raw = moment.get(key)
    return re.compile(NAMED.get(raw, raw)) if raw else None


def call_number(payload, last):
    """The number of the call this event closes, 1-based: the lowest `call-<n>` marker this process wins, so two
    concurrent hooks never share a number. None past `last`, where counting stops."""
    for number in range(1, last + 1):
        if _state.claim(payload, "call-%d" % number):
            return number
    return None


def generation(payload):
    """How many compactions this spawn has had; a moment's marker carries it, so a compaction re-arms every note."""
    count = 0
    while count < MAX_GENERATIONS and _state.claimed(payload, "compact-%d" % count):
        count += 1
    return count


def applies(moment, event, payload, role, facts):
    """True when the moment's trigger holds for this call."""
    kind, tool = moment.get("on"), payload.get("tool_name")
    if not role_matches(moment, role):
        return False
    match, excluded = pattern_of(moment), pattern_of(moment, "not_match")
    command = (payload.get("tool_input") or {}).get("command") or ""
    if event == "PreToolUse":
        if kind == "write":
            paths = facts["targets"]
            if moment.get("match") == "DOC":
                paths = [p for p in paths if not re.search(CODE, p) and not p.startswith(("$", "`"))]   # an unknown folder is mostly scratch
                return bool(paths)
            return any(match.search(p) and not (excluded and excluded.search(p)) for p in paths)
        if kind == "touch":
            return bool(match.search(touched_text(payload)))
        if kind == "bash":
            return tool == "Bash" and bool(match.search(command))
        if kind == "commit":
            return tool == "Bash" and facts["commit"] is not None
        if kind == "web":
            return bool(WEB_TOOL.match(tool or ""))
        return False
    if kind == "calls":
        return facts["call"] is not None and facts["call"] == moment.get("at")
    if kind == "fail" and event == "PostToolUseFailure" and tool == "Bash":
        if moment.get("after_write") and not facts["wrote"]:
            return False
        return not moment.get("match") or bool(runners.runs_checks(command) if moment["match"] == "TEST" else match.search(command))   # broad on purpose: a lint or build failure after an edit is red too
    return False


def render(moment, slicer):
    """The text a moment injects: its slices, each under a `[file § heading]` line, then its note. '' when a slice is missing."""
    parts = []
    for spec in moment.get("slices") or []:
        try:
            body = slicer.slice_text(str(_common.plugin_root()), spec)
        except Exception:
            return ""
        parts.append("[%s]\n%s" % (spec.replace("#", " § "), body))
    if moment.get("note"):
        parts.append(moment["note"] + "\n")
    return "\n".join(parts)


def deny(reason):
    sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                         "permissionDecisionReason": reason}}, ensure_ascii=False) + "\n")


def reads_progress(command):
    """True when a shell segment of `command` is `cat`, `head`, `less` or `sed -n` of a `.cm-tmp/<task>/progress.yaml`."""
    lines, _ = git_guard.split_lines(command)
    for line in lines:
        for words in git_guard.segments(line):
            words = runners.unwrap(words)
            name = os.path.basename(words[0]) if words else ""
            if name in ("cat", "head", "less") or (name == "sed" and "-n" in words):
                if any(PROGRESS.search(w) for w in words[1:]):
                    return True
    return False


def exempting(payload):
    """True when this call marks the spawn as continuing, which has no baseline run of its own: a Read of
    `.cm-tmp/<task>/progress.yaml`, by the tool or by `cat` (resume from a ceiling stop, `refs/turn-budget.md`)."""
    tool, tool_input = payload.get("tool_name"), payload.get("tool_input") or {}
    if tool == "Read":
        return bool(PROGRESS.search(str(tool_input.get("file_path") or "")))
    if tool == "Bash":
        return reads_progress(str(tool_input.get("command") or ""))
    return False


def refusal(payload, role, facts, limit):
    """(reason, note, warned). A reason refuses the call; a note is text delivered once instead (blocks off, or an exempt
    spawn); `warned` is (systemMessage, model line) once the limit is spent. Implement spawns only."""
    if role != "implement":
        return None, None, None
    checks = []
    point = None if _state.claimed(payload, "tests-ran") else baseline_point(payload, facts["targets"])
    if point:
        texts = (BASELINE_WARNING, BASELINE_RISK) if point == "baseline" else (GUESS_WARNING, GUESS_RISK)
        checks.append((point, BASELINE_REFUSAL + " Then repeat this call.", *texts))
    for point, reason, warning, risk in checks:
        if _state.blocks_off() or _state.claimed(payload, "exempt"):
            note = "note-" + point.removesuffix("-guess")   # both baseline points say the same text: once
            return None, (reason.replace(" Then repeat this call.", "") if _state.claim_once(payload, note) else None), None
        if _state.take_block(payload, point, limit):
            return reason, None, None
        if _state.claim_once(payload, "warned-" + point):
            return None, None, (warning % limit, risk)
    return None, None, None


def main(argv):
    event = argv[0] if argv else ""
    payload = _common.read_stdin_json()
    if event not in ("PreToolUse", "PostToolUse", "PostToolUseFailure", "SessionStart") or _state.switched_off():
        return
    if event == "SessionStart":   # after a compaction the earlier notes are summarised away: a new generation lets them fire again
        if payload.get("source", "compact") == "compact":
            for count in range(MAX_GENERATIONS):
                if _state.claim(payload, "compact-%d" % count):
                    break
        return
    role = _state.agent_role(payload)
    refused = commit_refusal(payload) if event == "PreToolUse" and role == "implement" else None
    if refused and not _state.blocks_off():
        deny(refused)
        return
    config = load_config()
    limits, moments = config.get("limits") or {}, config.get("moments") or []
    tool, command = payload.get("tool_name"), (payload.get("tool_input") or {}).get("command") or ""
    facts = {"targets": targets_of(payload), "commit": commit_state(command) if tool == "Bash" else None, "call": None, "wrote": False}
    note = warned = None
    if event == "PreToolUse":
        reason, note, warned = refusal(payload, role, facts, int(limits.get("max_blocks", 2)))
        if reason:
            deny(reason)
            return
        if refused and not note and _state.claim_once(payload, "note-commit"):
            note = refused
    else:
        last = max([int(m.get("at") or 0) for m in moments if m.get("on") == "calls" and role_matches(m, role)] or [0])
        facts["call"] = call_number(payload, last) if last else None
        if tool == "Bash" and runners.runs_tests(command) and not runners.never_ran(payload):
            _state.claim(payload, "tests-ran")
        if event == "PostToolUse" and exempting(payload):
            _state.claim(payload, "exempt")
        if event == "PostToolUse" and facts["targets"]:
            _state.claim(payload, "wrote")
        facts["wrote"] = event == "PostToolUseFailure" and _state.claimed(payload, "wrote")
    budget, texts, slicer, era = int(limits.get("max_chars", 9500)), [], None, None
    for line in (note, warned and warned[1]):
        if line:
            texts.append(line + "\n")
            budget -= len(line)
    for moment in moments:
        key = moment.get("id")
        if not key or not applies(moment, event, payload, role, facts):
            continue
        era = generation(payload) if era is None else era
        marker = "moment-%s-%d" % (key, era)
        if _state.claimed(payload, marker):
            continue
        slicer = slicer or load_script("rule-slice")
        text = render(moment, slicer)
        if not text or len(text) > budget:
            continue   # too long for what is left of this call: no marker, so it goes out on the next matching call
        if not _state.claim(payload, marker):
            continue   # a concurrent hook of this spawn delivered it first
        budget -= len(text)
        texts.append(text)
    if texts or warned:
        _common.emit(event, "\n".join(texts) if texts else None, warned and warned[0])
        sys.stdout.flush()
    try:
        _state.prune_sometimes()   # after the output: nothing it raises may cost it
    except Exception:
        pass


if __name__ == "__main__":
    _common.utf8_stdio()
    try:
        main(sys.argv[1:])
    except Exception:
        pass  # a fault here must leave the call untouched
    sys.exit(0)
