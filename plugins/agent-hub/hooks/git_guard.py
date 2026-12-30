#!/usr/bin/env python3
"""PreToolUse(Bash) hook: ask before a destructive git command (port of git-guard.sh), refuse an agent's plain `git worktree add`
and an agent's push or merge of unreviewed work.

The command is tokenised with shlex, so quoted text, heredoc bodies and commit
messages never trigger it. A destructive match returns permissionDecision "ask" with a reason; `git worktree add`
from an agent returns "deny" and names `agent-hub worktree`, in the user's own session it passes; no match or
unparsable input exits 0 with no output.

The batch gate (`batch_refusal`) denies an agent, never the user's own session: a push, or a merge into the base branch, of a
range holding a commit marked `Review: batch` that no closed batch covers (scripts/batch.py), and any merge of a spike/*
branch.

The record gate (`record_gaps`) denies an agent a pull or merge request, a merge into the base branch or a push to it, in a
registered project (not `docs: off`) or a repo that keeps its own documents, until every feature its commits name with
`Refs: <slug>` passes `feature check --stage ready` (batch evidence closed) or has an exempt lane; work naming no record passes
only when each commit is small or `hotfix`, and work of `hotfix` commits alone passes whatever it names. Merge commits are not
judged for size or `hotfix`; a reset is not judged.

A pull, rebase, cherry-pick, fetch refspec, forced branch move, `gh pr create|merge` or `glab mr create|merge` counts as
what it does. When the command text does not show the repository, the branch or the commits, it is denied with the reason.
What the base branch of the remote already has is not leaving, so it is not counted.
Not seen: a script file, make or a package script that pushes; a program name the shell builds; a command run over ssh; a push through an API client other
than `gh api`; `git bundle` and `git format-patch`; a mark removed by rewriting the commit; a hand-made remote-tracking ref.
"""
import importlib.util
import json
import os
import re
import shlex
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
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

def programs(text, depth=0):
    """Yields (program, arguments) of every command in text, those of `sh -c` and eval included."""
    if depth > 3:
        return
    lines, subs = split_lines(text, inert=CAT_HEREDOC)
    for sub in subs:
        yield from programs(sub, depth + 1)
    for line in lines:
        for seg in segments(line):
            j = program_index(seg)
            if j >= len(seg):
                continue
            prog = os.path.basename(seg[j])
            rest = seg[j + 1:]
            yield prog, rest
            if prog in SHELLS:
                k = next((x for x, a in enumerate(rest) if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", a)), None)
                if k is not None and k + 1 < len(rest):
                    yield from programs(rest[k + 1], depth + 1)
            elif prog == "eval":
                yield from programs(" ".join(rest), depth + 1)


def scan(text):
    """Yields the reason of every guarded command in text."""
    for prog, rest in programs(text):
        why = check(rest) if prog == "git" else None
        if why:
            yield why


# ---- the batch gate ----

HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
REDIRECT = re.compile(r"(?:\d*|&)(?:<<<|<<-?|<>|>>|>\||[<>])(.*)", re.S)
VARIABLE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
REPO_ELSEWHERE = re.compile(r"GIT_(?:DIR|WORK_TREE|COMMON_DIR|INDEX_FILE|NAMESPACE|CONFIG_COUNT|CONFIG_PARAMETERS)=")
CONFIG_ELSEWHERE = re.compile(r"(?:alias|push|remote|branch|url|include|includeif)\.|core\.worktree", re.I)
CURRENT_BRANCH = re.compile(r"\$\(\s*git (?:branch --show-current|rev-parse --abbrev-ref HEAD|symbolic-ref --short HEAD)\s*\)"
                            r"|`git (?:branch --show-current|rev-parse --abbrev-ref HEAD|symbolic-ref --short HEAD)`")
SPIKE = re.compile(r"(?:refs/heads/|refs/remotes/[^/]+/|[^/]+/)?spike/", re.I)
MARK_TEXT = re.compile(r"review:[ \t]*batch", re.I)
# grep of the marked commits: a superset of batch.MARK, only to skip repositories that have none
MARK_GREP = ("-i", "-E", "--grep=^[[:space:]]*review:[[:space:]]*batch")
LEAVES = {"push", "merge", "pull", "rebase", "cherry-pick", "send-pack", "subtree"}   # refused when the repository is not shown
OPAQUE = re.compile(r"\bgit\b[^\n]*\b(?:push|merge|cherry-pick|rebase|send-pack)\b|\b(?:pr|mr)\s+(?:merge|accept|create)\b")
BUILTIN = LEAVES | {"add", "am", "apply", "archive", "bisect", "blame", "branch", "cat-file", "check-ignore", "checkout", "clean", "clone",
                    "commit", "commit-tree", "config", "describe", "diff", "diff-tree", "fetch", "for-each-ref", "format-patch", "gc", "grep",
                    "hash-object", "init", "log", "ls-files", "ls-remote", "ls-tree", "merge-base", "mv", "notes", "reflog", "remote", "reset",
                    "restore", "rev-list", "rev-parse", "revert", "rm", "shortlog", "show", "show-ref", "sparse-checkout", "stash", "status",
                    "submodule", "switch", "symbolic-ref", "tag", "update-index", "update-ref", "version", "worktree"}
ENDS_A_MERGE = {"--abort", "--continue", "--quit", "--skip", "--edit-todo", "--show-current-patch"}
MERGE_VALUE = {"-m", "-F", "--file", "-s", "--strategy", "-X", "--strategy-option", "--into-name", "--cleanup"}
REBASE_VALUE = {"-s", "--strategy", "-X", "--strategy-option", "-x", "--exec", "--onto", "-C"}
PUSH_VALUE = {"-o", "--push-option", "--receive-pack", "--exec", "--repo"}
FETCH_VALUE = {"--depth", "--deepen", "--shallow-since", "--shallow-exclude", "--upload-pack", "-o", "--server-option", "--refmap", "-j", "--jobs"}
FORGE_VALUE = {"-b", "--body", "-F", "--body-file", "-t", "--subject", "-A", "--author-email", "--match-head-commit", "-m", "--message",
               "--squash-message", "--sha"}
LAUNCHERS = {"trap", "watch", "script", "parallel", "flock", "setsid", "caffeinate"}   # they run the command among their arguments
BUILT = "git push or commit"   # stands for a git command the shell builds at run time
MAX_REFS = 60
CLOSE_FIRST = ("Get the batch reviewed first: after the review and a green `agent-hub test full`, the user types `approve batch <sha>` and "
               "`agent-hub batch close` records it (`agent-hub batch status` shows what is open)")


class Unclear(Exception):
    """The command text does not show what a protected command would do."""


def calls(text, cwd, depth=0):
    """[(folder, program, arguments)] of the git, gh and glab commands of text, in the order they run. The folder follows `cd` and
    `git -C`, and is None when the text does not show it; a git alias is replaced by what it runs. Program `opaque`: code of
    another interpreter that runs git, its arguments the text of that code's strings; or BUILT."""
    import env_guard
    import runners
    from commit_tests_guard import LITERAL_HEREDOC, commands
    if depth > 3:
        if OPAQUE.search(text):
            raise Unclear("the command is nested too deep")
        return []
    text = CURRENT_BRANCH.sub("HEAD", text.replace("\\\n", " "))
    bodies = [found.group(3) for found in HEREDOC.finditer(text)]
    found, outer, folder, values, before = [], [], cwd, {"HOME": os.path.expanduser("~")}, []
    for command, writes in commands(LITERAL_HEREDOC.sub(r"\3", text)):
        if writes is None:   # a `cd` inside a subshell ends with it
            if command == "(":
                outer.append((folder, dict(values)))
            elif outer:
                folder, values = outer.pop()
            continue
        try:
            words = shlex.split(command)
        except ValueError:
            words = command.split()
        expanded = [VARIABLE.sub(lambda m: values.get(m.group(1) or m.group(2), m.group(0)), word) for word in words]
        words = (expanded[0].split() if words and words[0].startswith("$") else expanded[:1]) + expanded[1:]
        here = [m.group(1) or after for word, after in zip(words, words[1:] + [""]) for m in [re.fullmatch(r"<<<(.*)", word, re.S)] if m]
        if any(REPO_ELSEWHERE.match(word) for word in words):
            folder = None
        assigned = [word for word in words if re.match(r"\w+=", word)]
        if words and len(assigned) == len(words) - (words[0] in ("export", "local", "readonly")):
            values.update(word.split("=", 1) for word in assigned)
            continue
        piped = "xargs" in words
        while True:   # wrappers of both lists, in any order
            rest = runners.unwrap(words[program_index(words):])
            rest = rest[2 if rest[1:2] == ["proxy"] else 1:] if rest[:1] == ["rtk"] else rest
            if rest == words:
                break
            words = rest
        if piped:
            at = next((i for i, word in enumerate(words) if os.path.basename(word) in ("git", "gh", "glab")), 0)
            words = words[at:] + ["$xargs"]
        if not words:
            continue
        name, args = os.path.basename(words[0]), without_redirects(words[1:])
        if name in ("cd", "pushd", "popd"):
            where = [a for a in args if a == "-" or not a.startswith("-")]
            folder = joined(folder, where[0] if where else "~") if name != "popd" and where[:1] != ["-"] else None
        elif name in SHELLS:
            flag = next((i for i, a in enumerate(args) if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", a)), None)
            if flag is not None and (args[flag + 1:flag + 2] or [""])[0] in ("_", "$"):   # the output of a substitution
                found.append((folder, "opaque", [BUILT]))
            elif flag is not None:
                found += calls(" ".join(args[flag + 1:flag + 2]), folder, depth + 1)
            elif all(a.startswith("-") for a in args):   # it reads its commands from a heredoc, a here-string or a pipe
                for fed in here or bodies + [before]:
                    found += calls(fed if isinstance(fed, str) else " ".join(fed), folder, depth + 1)
        elif name == "eval":
            found += calls(" ".join(args), folder, depth + 1)
        elif name in LAUNCHERS:
            at = next((i for i, a in enumerate(args) if re.search(r"\b(?:git|gh|glab)\b", a)), len(args))
            found += calls(" ".join(args[at:]), folder, depth + 1)
        elif name == "find":
            found += calls(env_guard.find_exec(args), folder, depth + 1)
        elif name in ("node", "ruby", "perl") or runners.PYTHON.fullmatch(name):
            code = args if any(env_guard.EVAL_FLAG.fullmatch(a) for a in args) else bodies
            for script in code:
                strings = " ".join(x or y for x, y in env_guard.STR_LIT.findall(script))
                if env_guard.EVAL_CALL.search(script) and re.search(r"\b(?:git|gh|glab)\b", strings):
                    found.append((folder, "opaque", [strings]))
        elif name == "git":
            found += git_call(folder, args, depth)
        elif name in ("gh", "glab"):
            found.append((folder, name, args))
        before = args if name in ("echo", "printf") else []
    return found


def without_redirects(words):
    kept, rest = [], iter(words)
    for word in rest:
        redirect = REDIRECT.fullmatch(word)
        if not redirect:
            kept.append(word)
        elif not redirect.group(1):
            next(rest, None)
    return kept


def joined(folder, path):
    """`path` seen from `folder`, None when the text does not say where it is."""
    path = os.path.expanduser(path)
    if "$" in path or "`" in path or "_" == path or not (folder or os.path.isabs(path)):
        return None
    return os.path.normpath(os.path.join(folder or os.sep, path))


def git_call(folder, args, depth):
    """The `calls` entries of one git command, its global options applied and an alias replaced by what it runs."""
    at = subcommand_index(args)
    options, sub, rest = args[:at], args[at:at + 1], args[at + 1:]
    if not sub:
        return []
    for option, value in zip(options, options[1:] + [""]):
        if option == "-C":
            folder = joined(folder, value)
        elif option.startswith(("--git-dir", "--work-tree", "--namespace", "--config-env")) or (option == "-c" and CONFIG_ELSEWHERE.match(value)):
            folder = None
    if sub[0] == "_" or "$" in sub[0]:
        return [(folder, "opaque", [BUILT])]
    if sub[0] not in BUILTIN:
        import batch
        try:
            alias = batch.git(folder, "config", "--get", "alias." + sub[0]).strip() if folder else ""
        except batch.BatchError:
            alias = ""
        if alias.startswith("!"):
            return calls(alias[1:] + " " + " ".join(rest), folder, depth + 1)
        if alias:
            return calls("git " + alias + " " + " ".join(shlex.quote(word) for word in rest), folder, depth + 1)
    return [(folder, "git", sub + rest)]


def operands(args, valued=frozenset()):
    """The positional arguments: options and the values of the `valued` ones dropped."""
    kept, rest = [], iter(args)
    for arg in rest:
        if arg == "--":
            return kept + list(rest)
        if arg in valued:
            next(rest, None)
        elif not arg.startswith("-") or arg == "-":
            kept.append(arg)
    return kept


class Repo:
    """A repository as the commands read so far leave it: the branch checked out, the branches and tags made."""

    def __init__(self, folder):
        self.folder, self.made, self.fetched, self.committed = folder, {}, False, False
        self.branch = (self.ask("symbolic-ref", "-q", "--short", "HEAD") or "").strip() or None   # None: detached
        self.head = "HEAD"
        self.known_base, self.bases = self.find_bases()

    def ask(self, *args):
        import batch
        try:
            return batch.git(self.folder, *args)
        except batch.BatchError:
            return None

    def has(self, ref):
        return self.ask("show-ref", "--verify", "--quiet", ref) is not None

    def find_bases(self):
        """(is the base branch known, the names that count as it): the project's own, the one origin/HEAD names, main and master."""
        import worktree_create
        project = worktree_create.project_repo(self.folder)
        remote = (self.ask("symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD") or "").strip().removeprefix("origin/")
        names = [name for name in (project and project[2], remote) if name]
        known = bool(names) or any(self.has("refs/%s/%s" % (kind, name)) for kind in ("heads", "remotes/origin") for name in ("main", "master"))
        return known, names + ["main", "master"]

    def is_base(self, branch):
        """True for a base branch, and for every branch when the base is not known."""
        return branch != "" and (not self.known_base or branch is Unclear or (branch or "").removeprefix("refs/heads/") in self.bases)

    def commit(self, name):
        """The sha that `name` will stand for; Unclear when the text and the repository do not show it."""
        head = re.match(r"(?:HEAD|@)(?=$|[~^])", name)
        if head:
            if self.branch is Unclear:
                raise Unclear("the branch checked out at that point is not shown")
            name = self.head + name[head.end():]
        name = self.made.get(name, name)
        sha = None if name.startswith("-") else self.ask("rev-parse", "--verify", "--quiet", name + "^{commit}")
        if not sha:
            raise Unclear("`%s` names no commit known here" % name)
        return sha.strip()

    def unclosed(self, sha, *published):
        """The open marked commits of sha that the first existing ref of `published` does not have."""
        import batch
        there = next((ref for ref in published if self.has(ref)), None)
        return batch.unclosed(self.folder, "%s..%s" % (there, sha) if there else sha)

    def remote_bases(self, remote):
        return ["refs/remotes/%s/%s" % (remote, name) for name in self.bases]

    def is_spike(self, name, sha):
        """True when `name` is a spike branch, or its commit is the tip of one."""
        full = self.head if name in ("HEAD", "@") and self.head != "HEAD" else name
        full = (self.ask("rev-parse", "--symbolic-full-name", full) or "").strip() or full
        if SPIKE.match(name) or SPIKE.match(full):
            return True
        tips = self.ask("for-each-ref", "--points-at", sha, "--format=%(refname)", "refs/heads", "refs/remotes") or ""
        return any(SPIKE.match(ref) for ref in tips.split()) and not any(
            self.ask("merge-base", "--is-ancestor", sha, ref) is not None
            for ref in ["HEAD", *("refs/heads/" + base for base in self.bases), *self.remote_bases("origin")])

    def open_refs(self, *kinds):
        """The refs under `kinds` (heads, tags) holding open marked commits."""
        roots = ["refs/%s" % kind for kind in kinds]
        flags = {"heads": "--branches", "tags": "--tags"}
        if not (self.ask("rev-list", "-n", "1", *MARK_GREP, *(flags[kind] for kind in kinds)) or "").strip():
            return []
        refs = (self.ask("for-each-ref", "--format=%(refname)", *roots) or "").split()
        if len(refs) > MAX_REFS:
            raise Unclear("the repository has more than %d branches and tags to check; name the one you mean" % MAX_REFS)
        return [ref for ref in refs if self.unclosed(self.commit(ref), *self.remote_bases("origin"))]

    def refuse_open(self, shas, action):
        if shas:
            raise Refused("this %s takes %d commit(s) marked `Review: batch` that no closed batch covers (%s). %s"
                          % (action, len(shas), ", ".join(sha[:12] for sha in shas[:3]), CLOSE_FIRST))

    def enter(self, branch, name, spikes=True, record=True):
        """Refuse when commit `name` may not become part of `branch`."""
        if spikes and SPIKE.match(name):
            raise Refused(SPIKE_MERGE % name)
        sha = self.commit(name)
        if (spikes or self.is_base(branch)) and self.is_spike(name, sha):
            raise Refused(SPIKE_MERGE % name)
        if self.fetched and (name == "FETCH_HEAD" or self.is_base(branch)):
            full = (self.ask("rev-parse", "--symbolic-full-name", name) or "").strip()
            if name == "FETCH_HEAD" or (full.startswith("refs/remotes/") and full.split("/", 3)[-1] not in self.bases):
                raise Unclear("the same command fetches first, so `%s` is not known yet; fetch in an earlier call" % name)
        if self.is_base(branch):
            target = [] if branch in (Unclear, None) else ["refs/heads/%s" % branch.removeprefix("refs/heads/")]
            self.refuse_open(self.unclosed(sha, *target), "merge into the base branch")
            if record:
                self.refuse_unready(sha)

    def refuse_send(self, sha):
        """`refuse_unready` for a push or a pull request, which sends what the commits before it in the command have not made yet."""
        if self.committed and docs_root(self.folder) is not None:
            raise Unclear("the same command commits first, so its commits are not known yet; push in a later call")
        self.refuse_unready(sha)

    def refuse_unready(self, sha):
        """Refuse when a feature that commit `sha` carries to the base branch is not ready. A fault refuses too."""
        try:
            why = record_gaps(self, sha)
        except Exception as err:
            why = "the feature record check failed: %s: %s" % (type(err).__name__, err)
        if why:
            raise Refused(why)


class Refused(Exception):
    """An agent may not run this command."""


SPIKE_MERGE = ("`%s` is a spike branch, or its commit is the tip of one, and a spike is never merged: its result is an answer. Write the "
               "change again on a feature branch (a spike branch with no commit of its own can be deleted)")


# ---- the feature record gate ----

REFS = re.compile(r"(?m)^Refs:[ \t]*([^\s/.][^\s/]*)")
SMALL_FILES = 5   # the bound of the lanes that need no record


def docs_root(folder):
    """The workspace whose feature records judge the repository at folder: its registered project unless `docs: off`, or the repo
    itself when it keeps its documents. None for any other repository."""
    import project_registry
    parent = project_registry.project_for(folder)
    if parent:
        return None if (project_registry.read_project(parent) or {}).get("docs") == "off" else parent
    folders = project_registry.git_folders(folder)
    main = project_registry.main_checkout(folders) if folders else None
    return main if main in project_registry.own_repos() else None


def record_gaps(repo, sha):
    """Why the commits `sha` adds to the base branch may not leave, or None."""
    root = docs_root(repo.folder)
    if root is None:
        return None
    bases = ([ref for ref in repo.remote_bases("origin") if repo.has(ref)]
             or [ref for ref in ("refs/heads/" + name for name in repo.bases) if repo.has(ref)])
    if not bases:
        return None
    import batch
    import docs_check
    import feature
    import project_registry
    log = batch.git(repo.folder, "log", "--format=%x01%P%x02%B%x02", "--name-only", sha, "--not", *dict.fromkeys(bases))
    commits = [entry.split("\x02") for entry in log.split("\x01")[1:]]   # [parents, message, files]
    own = [(message.strip(), [name for name in files.split("\n") if name])   # merge commits left out
           for parents, message, files in commits if len(parents.split()) < 2]
    if all(message.startswith("hotfix") for message, _ in own):
        return None
    records = os.path.join(root, ".agent-hub", "docs")
    named = [slug for slug in dict.fromkeys(REFS.findall("\n".join(message.strip() for _, message, _ in commits)))
             if any(os.path.isfile(os.path.join(records, slug, name)) for name in ("yeu-cau.yaml", "feature.yaml"))]
    if not named:
        largest = max((len(files) for message, files in own if not message.startswith("hotfix")), default=0)
        if largest <= SMALL_FILES:
            return None
        return ("a commit changes %d files and none names a feature record with `Refs: <slug>`. Put `Refs: <slug> / <task ids>` "
                "in a commit message, the slug being its set under %s; commits of up to %d files and `hotfix` commits need none"
                % (largest, records, SMALL_FILES))
    checkout = project_registry.git_folders(repo.folder)[0]
    gaps = []
    for slug in named:
        tasks = docs_check.find_source(checkout, "openspec/changes/%s/tasks.md" % slug)
        lines = feature.ready_lines(root, slug, tasks.parent if tasks else None, leaving=True)
        if lines:
            gaps.append("%s is not ready: %s" % (slug, "; ".join(lines[:8])))
    return ". ".join(gaps) + " (`agent-hub feature check`)" if gaps else None


def option_value(args, *names):
    """The value of the first of the `names` options in args, None when there is none."""
    for at, arg in enumerate(args):
        name, equals, value = arg.partition("=")
        if name in names:
            return value if equals else (args[at + 1:at + 2] or [None])[0]
    return None


def push(repo, args):
    flags = [a for a in args if a.startswith("-")]
    if {"--dry-run", "-n", "--delete", "-d"} & set(flags):
        return
    named = operands(args, PUSH_VALUE)
    named_by_option = next((a.partition("=")[2] or args[at + 1:at + 2][0] for at, a in enumerate(args)
                            if a.startswith("--repo=") or (a == "--repo" and args[at + 1:])), None)
    remote, specs = (named_by_option, named) if named_by_option else (named[0] if named else "origin", named[1:])
    kinds = [kind for kind, names in (("heads", ("--all", "--branches", "--mirror")), ("tags", ("--tags", "--mirror"))) if set(names) & set(flags)]
    if not specs and not kinds:
        specs = ["HEAD"]
        config = repo.ask("config", "--get-regexp", r"^(push\.default|remote\..*\.(push|mirror))$") or ""
        if re.search(r"(?m)^(?:push\.default matching|remote\.)", config):
            kinds = ["heads", "tags"]
        elif re.search(r"(?m)^push\.default (?:upstream|tracking)$", config) and isinstance(repo.branch, str):
            merge = (repo.ask("config", "branch.%s.merge" % repo.branch) or "").strip()
            specs = ["HEAD:" + merge] if merge else specs
    names = iter(specs)
    for spec in names:
        spec = spec.lstrip("+")
        if spec == "tag":
            spec = next(names, "")
        source, colon, target = spec.partition(":")
        if spec == ":" or "*" in source:
            kinds = ["heads", "tags"]
        elif source and not source.startswith("^"):
            sha = repo.commit(source)
            if colon and repo.is_base(target) and repo.is_spike(source, sha):
                raise Refused(SPIKE_MERGE % source)
            repo.refuse_open(repo.unclosed(sha, *repo.remote_bases(remote)), "push")
            into = target if colon else source
            if repo.is_base(repo.branch if into in ("HEAD", "@") else into):
                repo.refuse_send(sha)
    if "heads" in kinds:   # they send the base branch too
        for ref in ["refs/heads/" + base for base in repo.bases]:
            if repo.has(ref):
                repo.refuse_send(repo.commit(ref))
    for ref in repo.open_refs(*kinds) if kinds else []:
        repo.refuse_open(repo.unclosed(repo.commit(ref)), "push")


def move(repo, sub, args):
    """checkout and switch: follow the branch they leave checked out."""
    makes = next((at for at, a in enumerate(args) if re.fullmatch(r"-[a-zA-Z]*[bBcC]|--create|--force-create|--orphan", a)), None)
    if makes is not None:
        name, start = (args[makes + 1:makes + 2] or ["$"])[0], operands(args[makes + 2:])[:1]
        if repo.is_base(name) and start:
            repo.enter(name, start[0])
        head = repo.head if repo.branch is not Unclear else "$"
        repo.branch, repo.head = name, start[0] if start else head
        repo.made[name] = repo.head
        return
    target = operands(args)
    if len(target) != 1 or "--" in args[:-1]:   # it restores files and stays on the branch
        return
    name = target[0]
    if name == "-" or "$" in name or name.startswith("@{"):
        repo.branch, repo.head = Unclear, "$"
    elif name in repo.made or repo.has("refs/heads/" + name):
        repo.branch, repo.head = name, name
    else:
        remote = next((ref for ref in (repo.ask("for-each-ref", "--format=%(refname)", "refs/remotes") or "").split()
                       if ref.split("/", 3)[-1] == name), None)
        if remote or name in repo.bases:
            repo.branch, repo.head = name, remote or name
        elif repo.ask("rev-parse", "--verify", "--quiet", name + "^{commit}"):
            repo.branch, repo.head = None, name
        elif sub == "switch" or repo.fetched:
            repo.branch, repo.head = Unclear, "$"


def pull(repo, args):
    names = operands(args, MERGE_VALUE | FETCH_VALUE)
    if not names[1:]:
        upstream = (repo.ask("rev-parse", "--symbolic-full-name", "@{upstream}") or "").strip()
        if upstream and upstream.split("/", 3)[-1] != repo.branch:
            repo.enter(repo.branch, upstream)
        return
    for name in names[1:]:
        source = name.lstrip("+").partition(":")[0]
        if SPIKE.match(source):
            raise Refused(SPIKE_MERGE % source)
        if repo.is_base(repo.branch) and (source.removeprefix("refs/heads/") not in repo.bases or names[0] == "."):
            tracked = "refs/remotes/%s/%s" % (names[0], source.removeprefix("refs/heads/"))
            repo.enter(repo.branch, tracked if repo.has(tracked) else source)


def follow(repo, sub, args):
    """Refuse one git command, or note what it changes for the commands after it."""
    if ENDS_A_MERGE & set(args):
        return
    if sub == "push":
        push(repo, args)
    elif sub in ("send-pack", "subtree"):
        if sub == "send-pack" or "push" in args or "merge" in args:
            raise Unclear("`git %s` does not show which commits it moves; use `git push` or `git merge`" % sub)
    elif sub == "merge":
        for name in operands(args, MERGE_VALUE) or ["@{upstream}"]:
            repo.enter(repo.branch, name)
    elif sub == "pull":
        pull(repo, args)
        repo.fetched = True
    elif sub == "rebase":
        names = operands(args, REBASE_VALUE)
        onto = [args[at + 1] for at, a in enumerate(args[:-1]) if a == "--onto"] + [a[7:] for a in args if a.startswith("--onto=")]
        if names[1:]:
            move(repo, "checkout", names[1:2])
        for name in names[:1] + onto:
            repo.enter(repo.branch, name)
    elif sub == "cherry-pick":
        for name in operands(args, {"-m", "--mainline", "-s", "--strategy", "-X", "--strategy-option"}):
            for end in filter(None, re.split(r"\.{2,3}", name)[-1:]):
                repo.enter(repo.branch, end)
    elif sub == "fetch":
        for spec in operands(args, FETCH_VALUE)[1:]:
            source, _, target = spec.lstrip("+").partition(":")
            if target and repo.is_base(target) and source.removeprefix("refs/heads/") != target.removeprefix("refs/heads/"):
                repo.enter(target, source)
            if target and args[0] == ".":
                repo.made[target.removeprefix("refs/heads/")] = source
        repo.fetched = True
    elif sub in ("checkout", "switch"):
        move(repo, sub, args)
    elif sub == "reset":
        for name in operands(args)[:1]:
            if name.startswith(("HEAD", "@")) or repo.ask("rev-parse", "--verify", "--quiet", name + "^{commit}"):   # else a path
                if repo.is_base(repo.branch):
                    repo.enter(repo.branch, name, spikes=False, record=False)
                repo.head = repo.commit(name)
                if isinstance(repo.branch, str):
                    repo.made[repo.branch] = repo.head
    elif sub in ("branch", "tag"):
        names = operands(args, {"-m", "-F", "--file", "--message", "-u", "--local-user"} if sub == "tag" else {"-u", "--set-upstream-to"})
        if names and not {"-d", "-D", "--delete", "-l", "--list"} & set(args):
            if sub == "branch" and {"-m", "-M", "-c", "-C", "--move", "--copy"} & set(args):
                names = names[::-1]   # the new name comes last
            if sub == "branch" and names[1:] and repo.is_base(names[0]):
                repo.enter(names[0], names[1])
            repo.made[names[0]] = names[1] if names[1:] else repo.head
    elif sub == "update-ref":
        names = operands(args, {"-m"})
        if names[1:] and names[0].startswith("refs/heads/"):
            if repo.is_base(names[0]):
                repo.enter(names[0], names[1])
            repo.made[names[0].removeprefix("refs/heads/")] = names[1]


def forge(repo, prog, args):
    """gh and glab: opening a pull request sends the branch, merging one brings it into the base."""
    noun, verb, rest = (args + ["", ""])[0], (args + ["", ""])[1], args[2:]
    if noun == "repo" and verb == "create" and "--push" in rest:
        push(repo, [])
    elif noun == "api":
        path = next((a for a in args[1:] if re.search(r"/merges?\b|/git/refs", a)), "")
        method = next((args[at + 1:at + 2] or [""] for at, a in enumerate(args) if a in ("-X", "--method")), None)
        writes = any(a in ("-f", "-F", "--field", "--raw-field", "--input") or re.match(r"-X\w|--method=", a) for a in args)
        if path and (writes or (method and method[0].upper() != "GET")):
            raise Unclear("an API call that merges or moves a branch does not show its commits; use `%s %s merge <branch>`"
                          % (prog, "pr" if prog == "gh" else "mr"))
    elif noun in ("pr", "mr") and verb in ("create", "new", "for"):
        push(repo, [])
        if docs_root(repo.folder) is None:
            return
        head = option_value(rest, *(("--head", "-H") if prog == "gh" else ("--source-branch", "-s")))
        name = head.split(":")[-1] if head else "HEAD"   # a fork head is user:branch
        if head and name not in repo.made:
            name = next((ref for ref in ("refs/heads/" + name, "refs/remotes/origin/" + name) if repo.has(ref)), None)
            if name is None:
                raise Unclear("branch `%s` is not known here; fetch it in an earlier call" % head)
        repo.refuse_send(repo.commit(name))
    elif noun in ("pr", "mr") and verb in ("merge", "accept"):
        if any(re.match(r"(?:-R|--repo)", a) for a in rest):
            raise Unclear("a merge in another repository cannot be checked; run it inside a checkout of that repository, without -R")
        if "--disable-auto" in rest:
            return
        names = operands(rest, FORGE_VALUE)
        name = names[0] if names else repo.branch
        if not isinstance(name, str) or name.lstrip("#!").isdigit() or "://" in name:
            raise Unclear("a pull request number or URL does not show its commits; name its branch: `%s %s merge <branch>`" % (prog, noun))
        if SPIKE.match(name):
            raise Refused(SPIKE_MERGE % name)
        refs = [ref for ref in ("refs/heads/" + name, "refs/remotes/origin/" + name) if repo.has(ref)]
        if not refs:
            raise Unclear("branch `%s` is not known here; fetch it in an earlier call" % name)
        for ref in refs:
            sha = repo.commit(ref)
            if repo.is_spike(ref, sha):
                raise Refused(SPIKE_MERGE % name)
            repo.refuse_open(repo.unclosed(sha, *repo.remote_bases("origin")), "merge into the base branch")
            repo.refuse_unready(sha)


def is_protected(prog, args):
    """True for a command the gate must be able to read."""
    if prog == "git":
        return bool(args) and args[0] in LEAVES and not (args[0] == "pull" and not operands(args[1:])[1:]) and not ENDS_A_MERGE & set(args)
    return prog in ("gh", "glab") and args[0:1] in (["pr"], ["mr"]) and args[1:2] in (["merge"], ["accept"], ["create"])


def may_mark(args, command):
    """True when the message of this `git commit` holds the mark, or is not in the text."""
    texts = [a.partition("=")[2] if a.startswith("--message=") else (re.sub(r"^-[a-zA-Z]*?m", "", a, count=1) or after)
             for a, after in zip(args, args[1:] + [""]) if re.match(r"-[a-zA-Z]*m|--message(?:=|$)", a)]
    built = any("$" in text or text.strip() == "_" for text in texts) and "<<" not in command   # "_": the output of a substitution
    return not texts or built or bool(MARK_TEXT.search(command))


def judge(command, cwd):
    """Raises Refused or Unclear when an agent may not run the command."""
    found = calls(command, cwd)
    seen = judge_calls(found, command)
    switches = any(prog == "git" and args[0] in ("checkout", "switch", "reset") for _, prog, args in found)
    if switches and re.search(r"\|\||[;\n]|(?<![&>])&(?![&>])", command):   # not one `&&` chain: a switch may fail and the rest still run
        judge_calls(found, command, stay=True)
    judge_unread(command, cwd, seen)


def judge_calls(found, command, stay=False):
    """Raises as `judge` for the commands in order; returns the protected ones seen. With `stay` no switch of branch succeeds."""
    import batch
    repos, seen, committed, gathered = {}, set(), False, {}
    for folder, prog, args in found:
        protected = is_protected(prog, args)
        if protected:
            seen.add((prog, args[0]))
        if folder is None or not os.path.isdir(folder):
            if protected:
                raise Unclear("the command does not show an existing repository; write its path out, with `git -C <path>` or `cd <path>`")
            continue
        try:
            key = batch.git(folder, "rev-parse", "--absolute-git-dir").strip()
        except batch.BatchError:
            continue   # not a repository: git itself refuses the command
        repo = repos[key] = repos.get(key) or Repo(folder)
        if prog == "opaque":
            if OPAQUE.search(args[0]) and repo.open_refs("heads"):
                raise Refused("this command builds or hides a push or a merge, and the repository has open `Review: batch` commits. %s" % CLOSE_FIRST)
            continue
        sub, rest = (args + [""])[0], args[1:]
        sends = (prog == "git" and sub == "push") or (prog != "git" and args[1:2] == ["create"])
        if sends and committed:
            raise Unclear("the same command commits first, so its commits are not known yet; push in a later call")
        if sends:
            for name in gathered.get(key, []):
                repo.refuse_open(repo.unclosed(repo.commit(name), *repo.remote_bases("origin")), "push")
        if prog == "git":
            checked_out = repo.branch, repo.head
            follow(repo, sub, rest)
            if stay and sub in ("checkout", "switch", "reset"):
                repo.branch, repo.head = checked_out
            if sub in ("merge", "cherry-pick", "rebase") or (sub == "pull" and "." in rest):
                names = [] if ENDS_A_MERGE & set(rest) else operands(rest, REBASE_VALUE if sub == "rebase" else MERGE_VALUE)
                gathered.setdefault(key, []).extend(re.split(r"\.{2,3}", name)[-1] for name in names if name != ".")
            committed = committed or sub == "am" or (sub == "commit" and may_mark(rest, command))
            repo.committed = repo.committed or sub in ("am", "commit")
        else:
            forge(repo, prog, args)
    return seen


def judge_unread(command, cwd, seen):
    """Raises Unclear for a push or merge that `programs` sees and `calls` could not place, when the repository has open commits."""
    import batch
    unread = {(prog, args[subcommand_index(args):][0]) for prog, args in programs(command)
              if (prog == "git" and is_protected(prog, args[subcommand_index(args):])) or is_protected(prog, args)} - seen
    if unread:
        if not os.path.isdir(cwd):
            raise Unclear("the command does not show an existing repository")
        try:
            batch.git(cwd, "rev-parse", "--absolute-git-dir")
        except batch.BatchError:
            return
        if Repo(cwd).open_refs("heads"):
            raise Unclear("the command builds a push or a merge at run time; write it as a plain command")


def batch_refusal(command, cwd):
    """The reason an agent may not run this command under the batch gate, or None. A fault refuses a protected command."""
    if not re.search(r"\b(?:git|gh|glab)\b", re.sub(r"[\\'\"]", "", command)):
        return None
    try:
        judge(command, cwd)
    except Refused as why:
        return str(why)
    except Unclear as why:
        return "refused because it cannot be checked for unreviewed `Review: batch` commits: %s" % why
    except Exception as err:
        if OPAQUE.search(command):
            return "refused because the check for unreviewed `Review: batch` commits failed: %s" % err
    return None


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
    refusal = WORKTREE_ADD if WORKTREE_ADD in whys else None
    if _state.agent_role(data) == _state.MAIN_AGENT:   # only agents are refused
        whys, refusal = [why for why in whys if why != WORKTREE_ADD], None
    else:
        refusal = refusal or batch_refusal(cmd, data.get("cwd") or os.getcwd())
    if refusal:   # a refusal outranks a question about another part of the command
        sys.stdout.write(envelope("deny", refusal) + "\n")
    elif whys:
        sys.stdout.write(envelope("ask", whys[0] + ". Approve only if you meant to do this") + "\n")
    return 0


if __name__ == "__main__":
    _common.utf8_stdio()
    sys.exit(main())
