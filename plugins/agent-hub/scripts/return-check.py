#!/usr/bin/env python3
"""return-check.py <file> [--agent <role>] [--cwd <dir>] [--model <word>] [--tasks <tasks.md> --task <id>]: check a saved agent return against its shape (agent-hub return-check).

The shape is `rules/core.md § Handoff contract`: line 1 the header, six `##` sections in order, then one fenced
`json` block holding the agent's Output object; scout returns the header and the raw object. The status values
are read from `agents/<role>.md`. The header model word is a closed vocabulary (haiku|sonnet|opus|unknown); `--model` or the hook's transcript model must equal it (`unknown` is always accepted).
hooks/return_check.py runs the same problems() on every agent-hub subagent's last message, with the model that
ran (read from the spawn's transcript).

A check that needs a file never blocks on a path it cannot find: a relative path is read under the payload cwd, a
subagent's shell resets to the session cwd while its work may sit in another repo, so a relative path that is not
there is unverifiable and passes; an absolute path is always checked.

With `--tasks` and `--task`, the kinds the task's `kinds:` line marks n/a pass the by_kind check without a waiver and
print as `by_kind_na`. An implement return with status in_progress and reason soft_ceiling or hard_ceiling is flagged
when `extra.test_results` is non-null: a ceiling stop runs no gate, so it reports null.

Exit codes: 0 no problem · 1 problems (one per line, then a count line) · 2 usage error, unreadable file or an internal error.
"""
import json
import os
import re
import subprocess
import sys

ROLES = ("brainstorm", "designer", "devops", "implement", "research", "reviewer", "scout", "test")
SECTIONS = ("## Understanding", "## Files", "## Changes / Plan", "## Validation", "## Risks", "## Next Step")
HANDOFF_KEYS = ("understanding", "files_touched_or_referenced", "changes_or_findings", "validation_done", "risks", "next_step")
HEADER = re.compile(r"\[([a-z-]+) · model: ([\w./-]+)\]")
PROXY_WORD = re.compile(r"(gemini|gpt|astra|cx/|ag/)[\w./-]*")   # model words an astra route can show; honoured only when ANTHROPIC_BASE_URL is set
JSON_OPEN = re.compile(r"(?i)```jsonc?[ \t]*\r?")   # the fence lines scripts/ledger-record.py reads
FENCE_CLOSE = re.compile(r"```[ \t]*\r?")
FAMILY = re.compile(r"haiku|sonnet|opus")
KINDS = "happy|edge|error|fallback|timeout|retry|security|partial_failure|concurrency|migration"   # = cases.md § Kinds
VERDICTS = ("pass", "needs_changes", "blocking")
SCHEMA_STATES = ("confirmed", "not_confirmed", "no_migrations")   # = refs/roles/devops/output.md § Output object


def plugin_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def agent_facts(role, root=None):
    """[status values] from agents/<role>.md; [] when the file or the line is missing."""
    try:
        with open(os.path.join(root or plugin_root(), "agents", role + ".md"), encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return []
    output = text[text.find("\n# Output"):] if "\n# Output" in text else text
    status = re.search(r'"status":\s*"([a-z_|]+)"', output)
    return status.group(1).split("|") if status else []


def transcript_facts(path):
    """The model word (haiku|sonnet|opus) of the last assistant message in the transcript tail; None for what cannot be read.
    Only `message.model` of a `type == "assistant"` entry counts, never a "model" a tool result happens to carry."""
    model = None
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - 262144))
            tail = handle.read().decode("utf-8", "replace")
    except (OSError, TypeError):
        return None
    for line in tail.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        message = entry.get("message") if isinstance(entry, dict) and entry.get("type") == "assistant" else None
        family = FAMILY.search(str(message.get("model") or "")) if isinstance(message, dict) else None
        if family:
            model = family.group(0)
    return model


def last_json_block(body):
    """Text of the last closed fenced json block of body, None when there is none; one linear pass (an unclosed fence costs nothing)."""
    lines, last, start = body.split("\n"), None, None
    for n, line in enumerate(lines):
        if start is None:
            start = n + 1 if JSON_OPEN.fullmatch(line) else None
        elif FENCE_CLOSE.fullmatch(line):
            last, start = "".join(text + "\n" for text in lines[start:n]), None
    return last


def secret_hits(paths):
    """First output line of secret-scan over paths when it reports a hit (exit 1), else ''; exit 2 (unreadable path, scan error) is no hit."""
    script = os.path.join(plugin_root(), "scripts", "secret-scan.py")
    try:
        res = subprocess.run([sys.executable, script, *paths], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return ""
    lines = (res.stdout or res.stderr).strip().splitlines()
    return (lines[0] if lines else "exit 1") if res.returncode == 1 else ""


PROXIED_ROLES = ("test",)   # the role that can run on an astra route


def header_problems(line, role, model):
    model = (model or "").strip().lower()
    if model == "unknown":
        model = ""
    found = HEADER.fullmatch(line.strip())
    want = "[%s · model: %s]" % (role, model or "<haiku|sonnet|opus|unknown>")
    if not found or found.group(1) != role:
        return ["line 1 must be exactly `%s`" % want]
    word = found.group(2)
    if role in PROXIED_ROLES and os.environ.get("ANTHROPIC_BASE_URL") and PROXY_WORD.fullmatch(word):
        return []
    if role == "test" and word == "haiku":   # a haiku spawn of test (`refs/effort-routing.md § Test model chain`): G29 gives the actual model word
        return []
    if word not in ("haiku", "sonnet", "opus", "unknown") or (model and word not in (model, "unknown")):
        return ["line 1 must be exactly `%s`" % want]
    return []


def locate(path, cwd):
    """The path to check, or None when it cannot be checked: an absolute path as is, a relative one only where it exists under cwd."""
    if os.path.isabs(path):
        return path
    found = os.path.join(cwd, path) if cwd else ""
    return found if found and os.path.exists(found) else None


def review_path(named, cwd):
    """The regular file a `review_file` value names, or None when it cannot be checked. The value may carry a suffix
    (` ## Round 1`, `:12`, ` § Round 1`): when the whole path is not a file, retry up to the first space, `:` or `§`."""
    cited = named.split(" ## ")[0].strip()
    for candidate in (cited, re.split(r"[\s:§]", cited, maxsplit=1)[0]):
        path = locate(candidate, cwd) if candidate else None
        if path and os.path.isfile(path):
            return path
    return None


def run_folder(task_id, cwd):
    """The task's own `.cm-tmp/<task_id>` folder when its real path lies directly inside the real `<cwd>/.cm-tmp`, else None."""
    if not cwd or not isinstance(task_id, str) or not task_id or "/" in task_id or ".." in task_id:
        return None
    parent = os.path.join(os.path.realpath(cwd), ".cm-tmp")
    real = os.path.realpath(os.path.join(parent, task_id))
    return real if os.path.dirname(real) == parent and os.path.isdir(real) else None


def na_kinds(tasks_path, task_id):
    """The kinds a task's `kinds: n/a <kind>[,<kind>...] — <reason>` line lists, [] when the file, the task or the line is missing."""
    try:
        with open(tasks_path, encoding="utf-8") as handle:
            lines = handle.read().split("\n")
    except OSError:
        return []
    start = next((i for i, ln in enumerate(lines) if re.match(r"- \[.\] %s(?:\s|$)" % re.escape(task_id), ln)), None)
    if start is None:
        return []
    for ln in lines[start + 1:]:
        if ln.strip() and not ln[0].isspace():
            break
        found = re.match(r"\s+kinds:[ \t]*n/a(.*)$", ln)
        if found:
            kinds, sep, _ = found.group(1).partition("—")
            if not sep:
                return []
            return [k for k in re.split(r"[\s,]+", kinds) if k in KINDS.split("|")]
    return []


def by_kind_problems(by_kind, na=()):
    """`by_kind` holds every kind with integer pass/fail/skip/waived; a kind with no case run needs waived > 0, or a `kinds: n/a` line (`na`)."""
    if not isinstance(by_kind, dict):
        return ["`by_kind` must list every kind of cases.md § Kinds with `pass`, `fail`, `skip`, `waived`"]
    out = []
    for k in KINDS.split("|"):
        if k in na:
            continue
        v = by_kind.get(k)
        n = [v.get(f) for f in ("pass", "fail", "skip", "waived")] if isinstance(v, dict) else None
        if not n or not all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in n):
            out.append("`by_kind.%s` must hold integer `pass`, `fail`, `skip`, `waived`" % k)
        elif sum(n[:3]) == 0 and n[3] == 0:
            out.append("`by_kind.%s` has no case and no waiver: write the case or the waiver with its reason" % k)
    return out


TESTED_LAYERS = ("unit", "integration", "e2e_ui", "device")


def norm(value):
    return "_".join(str(value).lower().split()) if value is not None else ""


def green_problems(obj):
    """A `GREEN` test return must say what ran and what did not, and a UI change cannot be green with its e2e not run."""
    tested, not_tested = obj.get("tested"), obj.get("not_tested")
    if not isinstance(tested, dict) or not isinstance(not_tested, list):
        return ["`GREEN` needs `tested` (layer -> run, passed, failed, not_run) and `not_tested` ([{what, why}])"]
    out = []
    ran = {}
    for layer in TESTED_LAYERS:
        v = tested.get(layer)
        n = [v.get(f) for f in ("run", "passed", "failed", "not_run")] if isinstance(v, dict) else None
        if not n or not all(isinstance(x, int) and not isinstance(x, bool) and x >= 0 for x in n):
            out.append("`tested.%s` must hold integer `run`, `passed`, `failed`, `not_run`" % layer)
        else:
            ran[layer] = n[0]
    cases = [c for c in obj.get("case_results") or [] if isinstance(c, dict)]
    mode = norm(obj.get("mode"))
    if mode not in ("browser", "mobile", "characterization", "script"):
        out.append("`GREEN` needs `mode` of browser, mobile, characterization or script")
    ui = mode in ("browser", "mobile", "web", "device") or any("e2e" in norm(c.get("layer")) for c in cases)
    layer = "device" if mode in ("mobile", "device") else "e2e_ui"
    v = tested.get(layer)
    if ui and layer in ran:
        if not (v["run"] > 0 and v["passed"] > 0 and v["failed"] == 0 and v["run"] == v["passed"] + v["failed"] + v["not_run"]):
            out.append("`GREEN` on a UI change needs `tested.%s` with run > 0, passed > 0, failed 0 and run = passed + failed + not_run: the gate is RED or `needs_user_input`" % layer)
    if any(isinstance(x, dict) and isinstance(x.get("failed"), int) and x["failed"] >= 1 for x in tested.values()) or any(norm(c.get("result")) in ("fail", "failed") for c in cases):
        out.append("`GREEN` with a failed case")
    by_kind = obj.get("by_kind") if isinstance(obj.get("by_kind"), dict) else {}
    done = sum(v.get(f, 0) for v in by_kind.values() if isinstance(v, dict) for f in ("pass", "fail") if isinstance(v.get(f), int))
    if any(isinstance(v, dict) and isinstance(v.get("fail"), int) and v["fail"] >= 1 for v in by_kind.values()):
        out.append("`GREEN` with a failed case kind")
    if by_kind and done == 0:
        out.append("`GREEN` with every case kind skipped: no case ran")
    return out


TEST_PATH = re.compile(r"^(?=.*\.(?:py|js|jsx|ts|tsx|go|dart|rb|java|kt|swift|sh|bats)$).*?(?:(?:^|/)(?:tests?|__tests__|spec)/|(?:^|/)test_[^/]*$|_test\.\w+$|\.(?:test|spec)\.\w+$)")


def named_paths(value):
    """Every string in a nested list or dict value: the paths of `files_touched_or_referenced` or `extra.acceptance.files`."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        value = list(value.values())
    return [p for v in value for p in named_paths(v)] if isinstance(value, list) else []


def integrity_problems(obj, role="implement"):
    """`test_integrity` (test return, or implement's `closeout`) holds the `exit` of scripts/test-integrity.py: non-zero means a test was weakened.
    It is required of a GREEN test return, and of an implement return that has acceptance files or touches a test path."""
    closeout = obj.get("closeout") if isinstance(obj.get("closeout"), dict) else {}
    extra = obj.get("extra") if isinstance(obj.get("extra"), dict) else {}
    out = []
    recorded = obj.get("test_integrity") if obj.get("test_integrity") is not None else closeout.get("test_integrity")
    acceptance = extra.get("acceptance") if isinstance(extra.get("acceptance"), dict) else {}
    tests = named_paths(acceptance.get("files")) + [p for p in named_paths(obj.get("files_touched_or_referenced")) if TEST_PATH.search(p)]
    if recorded is None and ((role == "test" and obj.get("gate") == "GREEN") or (role == "implement" and tests)):
        out.append("`test_integrity` is missing: run `scripts/test-integrity.py` (after `agent-hub freeze check <id> --restore`) and record its `exit` (0 needed for GREEN)")
    for gate in (obj.get("test_integrity"), closeout.get("test_integrity")):
        if gate is None:
            continue
        code = gate.get("exit") if isinstance(gate, dict) else None
        if not isinstance(code, int) or isinstance(code, bool):
            out.append("`test_integrity` must hold the integer `exit` of `scripts/test-integrity.py`")
        elif code:
            out.append("test-integrity exited %d: a test was deleted, skipped, weakened or changed; see its log" % code)
    return out


def finding_problems(findings, cwd):
    """A finding with `test_backed: true` cites the integer `exit_code` of its run and an existing `log_path`."""
    out = []
    for f in findings if isinstance(findings, list) else []:
        if not isinstance(f, dict) or f.get("test_backed") is not True:
            continue
        code, log = f.get("exit_code"), f.get("log_path")
        if not isinstance(code, int) or isinstance(code, bool) or not isinstance(log, str) or not log:
            out.append("a `test_backed` finding needs an integer `exit_code` and a `log_path`")
        elif not (not os.path.isabs(log) and not cwd) and not os.path.isfile(log if os.path.isabs(log) else os.path.join(cwd, log)):
            out.append("`log_path` %s does not exist" % log)
    return out


def deploy_problems(obj):
    """A devops return with `closeout.deployed_sha` says whether the shipped schema was confirmed on the target database."""
    closeout = obj.get("closeout") if isinstance(obj.get("closeout"), dict) else {}
    if not closeout.get("deployed_sha"):
        return []
    check = closeout.get("schema_check") if isinstance(closeout.get("schema_check"), dict) else {}
    state = check.get("state")
    if state not in SCHEMA_STATES:
        return ["a deploy needs `closeout.schema_check.state`: one of %s" % ", ".join(SCHEMA_STATES)]
    if state == "confirmed" and not str(check.get("evidence") or "").strip():
        return ["`closeout.schema_check` is `confirmed` with no `evidence`: cite the applied list you read, or report `not_confirmed`"]
    return []


def role_problems(role, obj, cwd, na=()):
    """Problems of a `completed` return that only its role's rules define."""
    out = []
    extra = obj.get("extra") if isinstance(obj.get("extra"), dict) else {}
    files = extra.get("files_modified")
    if role in ("implement", "test") and obj.get("background_jobs"):
        out.append("`background_jobs` must be empty at handback: stop the job you started, by its task id")
    if role == "implement" and isinstance(files, int) and not isinstance(files, bool) and files > 0:
        if not re.match(r"\S+:\d+", str(obj.get("pattern_reference") or "")):
            out.append("`pattern_reference` must be the `file:line` of the neighbouring code you followed")
        commands = (extra.get("test_results") or {}).get("commands") if isinstance(extra.get("test_results"), dict) else None
        if not commands or not all(isinstance(c, dict) and c.get("cmd") and isinstance(c.get("exit"), int) for c in commands):
            out.append("`extra.test_results.commands[]` must list each test command run after the last edit, with `cmd` and integer `exit`")
    if role in ("implement", "test"):
        out += integrity_problems(obj, role)
    if role == "reviewer":
        if obj.get("verdict") not in VERDICTS:
            out.append("`verdict` must be one of `pass`, `needs_changes`, `blocking`")
        out += finding_problems(obj.get("findings"), cwd)
        named = obj.get("review_file")   # null when the brief made the review read-only
        path = review_path(named, cwd) if isinstance(named, str) else None
        if path:
            try:
                with open(path, encoding="utf-8") as handle:
                    has_round = bool(re.search(r"(?m)^## Round \d+", handle.read()))
            except OSError:
                has_round = False
            if not has_round:
                out.append("`review_file` must name the review file you wrote, and that file must hold a `## Round {n} · {kind}` section")
    if role == "test":
        gate = obj.get("gate")
        if gate not in ("GREEN", "RED"):
            out.append("`gate` must be `GREEN` or `RED`")
        else:
            out += by_kind_problems(obj.get("by_kind"), na)
            if gate == "GREEN":
                out += green_problems(obj)
        commands = obj.get("commands")
        if not commands or not all(isinstance(c, dict) and c.get("cmd") and isinstance(c.get("exit"), int) and c.get("evidence_path") for c in commands):
            out.append("`commands[]` must list each command with `cmd`, integer `exit` and `evidence_path`")
        else:
            kept = []
            run_dir = run_folder(obj.get("task_id"), cwd)
            if run_dir:   # the task's own confined run folder, plus each cited regular file; never a folder shared with other runs
                kept.append(run_dir)
            for c in commands:
                cited = str(c["evidence_path"])
                path = locate(cited, cwd)
                if path and os.path.exists(path):
                    if os.path.isfile(path):
                        kept.append(path)
                elif os.path.isabs(cited) and not (obj.get("cleanup_done") is True and ".cm-tmp/" in cited.replace(os.sep, "/")):
                    out.append("`evidence_path` %s does not exist" % cited)
            hit = secret_hits(sorted(set(kept))) if kept else ""
            if hit:
                out.append("secret-scan found a secret in the evidence (%s): redact the value, then `agent-hub secret-scan <path>` until it exits 0" % hit)
    return out


def problems(text, role, cwd=None, model=None, root=None, na=()):
    """Every way `text` departs from the return shape of `role`; [] when it conforms."""
    statuses = agent_facts(role, root)
    lines = text.strip("\n").split("\n")
    out = header_problems(lines[0] if lines else "", role, model)
    body = "\n".join(lines[1:])
    if role == "scout":
        try:
            obj = json.loads(body)
        except ValueError as exc:
            return out + ["from line 2 the message must be one raw JSON object and nothing else (%s)" % str(exc)[:80]]
        if not isinstance(obj, dict):
            return out + ["from line 2 the message must be one raw JSON object"]
        handoff = obj.get("handoff")
        missing = [k for k in HANDOFF_KEYS if not isinstance(handoff, dict) or k not in handoff]
        if missing:
            out.append("`handoff` lacks: %s" % ", ".join(missing))
    else:
        at = -1
        for heading in SECTIONS:
            found = re.search(r"(?mi)^%s\b" % re.escape(heading), body[at + 1:])   # a prefix, so `## Changes / Plan (findings)` counts
            if not found:
                out.append("section `%s` is missing or out of order (the six, in order: %s)" % (heading, " · ".join(SECTIONS)))
                break
            at += 1 + found.start()
        block = last_json_block(body)
        if block is None:
            return out + ["after the six sections the message must end with one fenced ```json block holding your Output object"]
        try:
            obj = json.loads(block)
        except ValueError as exc:
            return out + ["the fenced json block does not parse as JSON (%s): no comments, no trailing commas" % str(exc)[:80]]
        if not isinstance(obj, dict):
            return out + ["the fenced json block must hold one object"]
    if statuses and obj.get("status") not in statuses:
        out.append("`status` must be one of: %s" % ", ".join(statuses))
    if obj.get("status") == "completed":
        plan_id, task_id = obj.get("plan_id"), obj.get("task_id")
        if role == "test" and not na and cwd and isinstance(plan_id, str) and isinstance(task_id, str) \
                and plan_id and not re.search(r"[/\\]|\.\.", plan_id):   # the hook passes no `na`: read the task's own `kinds: n/a` line
            na = na_kinds(os.path.join(cwd, "openspec", "changes", plan_id, "tasks.md"), task_id)
        out += role_problems(role, obj, cwd, na)
    if role == "devops":   # any status: a run that failed after the deploy still shipped it
        out += deploy_problems(obj)
    extra = obj.get("extra") if isinstance(obj.get("extra"), dict) else {}
    if role == "implement" and obj.get("status") == "in_progress" and obj.get("reason") in ("soft_ceiling", "hard_ceiling") and extra.get("test_results") not in (None, {}):
        out.append("ceiling stop runs no gate: set extra.test_results to null; main thread re-runs the gates")
    return out


def run(argv):
    args, role, cwd, flags = [], None, None, {}
    i = 0
    while i < len(argv):
        if argv[i] in ("--tasks", "--task", "--model") and i + 1 < len(argv):
            flags[argv[i]] = argv[i + 1]
            i += 2
            continue
        if argv[i] in ("--agent", "--cwd") and i + 1 < len(argv):
            role, cwd = (argv[i + 1], cwd) if argv[i] == "--agent" else (role, argv[i + 1])
            i += 2
            continue
        args.append(argv[i])
        i += 1
    if len(args) != 1 or args[0] in ("-h", "--help"):
        print("usage: agent-hub return-check <file> [--agent <role>] [--cwd <dir>] [--model <word>] [--tasks <tasks.md> --task <id>]", file=sys.stdout if args else sys.stderr)
        return 0 if args else 2
    try:
        with open(args[0], encoding="utf-8") as handle:
            text = handle.read()
    except OSError as exc:
        print("agent-hub return-check: %s" % exc, file=sys.stderr)
        return 2
    if not role:
        found = HEADER.match(text.lstrip())
        role = found.group(1) if found else None
    if role not in ROLES:
        print("agent-hub return-check: no agent named on line 1; pass --agent <%s>" % " | ".join(ROLES), file=sys.stderr)
        return 2
    na = na_kinds(flags["--tasks"], flags["--task"]) if "--tasks" in flags and "--task" in flags else []
    found = problems(text, role, cwd or os.getcwd(), flags.get("--model"), na=na)
    for line in found:
        print("- " + line)
    if na:
        print("by_kind_na: %s" % json.dumps(na))
    print("return-check: %s: %d problems" % (role, len(found)))
    return 1 if found else 0


def main(argv):
    try:
        return run(argv)
    except Exception as exc:   # exit 2 is the tool's own error, never 1 (problems found)
        print("agent-hub return-check: internal error: %s: %s" % (type(exc).__name__, str(exc)[:120]), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
