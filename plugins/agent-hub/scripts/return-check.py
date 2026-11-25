#!/usr/bin/env python3
"""return-check.py <file> [--agent <role>] [--cwd <dir>]: check a saved agent return against its shape (agent-hub return-check).

The shape is `rules/core.md § Handoff contract`: line 1 the header, six `##` sections in order, then one fenced
`json` block holding the agent's Output object; scout returns the header and the raw object. The status values
and the model word are read from `agents/<role>.md`, so that file stays the one statement of both.
hooks/return_check.py runs the same problems() on every agent-hub subagent's last message, with what the
spawn's transcript adds (the model that ran, the start time, and for scout the brief's cache_refs).

Exit codes: 0 no problem · 1 problems (one per line, then a count line) · 2 usage error or unreadable file.
"""
import datetime
import json
import os
import re
import subprocess
import sys

ROLES = ("brainstorm", "designer", "devops", "implement", "reviewer", "scout", "test")
SECTIONS = ("## Understanding", "## Files", "## Changes / Plan", "## Validation", "## Risks", "## Next Step")
HANDOFF_KEYS = ("understanding", "files_touched_or_referenced", "changes_or_findings", "validation_done", "risks", "next_step")
HEADER = re.compile(r"\[([a-z-]+) · model: (haiku|sonnet|opus)\]")
FENCED_JSON = re.compile(r"(?msi)^```jsonc?[ \t]*\r?\n(.*?)^```[ \t]*\r?$")   # the same fence scripts/ledger-record.py reads
FAMILY = re.compile(r"haiku|sonnet|opus")
VERDICTS = ("pass", "needs_changes", "blocking")
RAN_OR_NOT = re.compile(r"(?i)\bexit(?:\s+code)?\s*[=:]?\s*\d+|\bnot run\b")
WEB_TOOL = re.compile(r"WebSearch|WebFetch|mcp__kindly|mcp__plugin_context7")   # the tools hooks/hooks.json routes to the cache hook
CACHE_REFS = re.compile(r"cache_refs\"?\s*:\s*(\[[^\]\n]*\])")
CACHE_REF = re.compile(r"research-cache/[a-z0-9][a-z0-9-]*\.md")


def plugin_root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def agent_facts(role, root=None):
    """(model word, [status values]) from agents/<role>.md; ('', []) when the file or the line is missing."""
    try:
        with open(os.path.join(root or plugin_root(), "agents", role + ".md"), encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return "", []
    model = re.search(r"(?m)^model:\s*(\w+)", text)
    output = text[text.find("\n# Output"):] if "\n# Output" in text else text
    status = re.search(r'"status":\s*"([a-z_|]+)"', output)
    return (model.group(1) if model else ""), (status.group(1).split("|") if status else [])


def transcript_facts(path):
    """(model word of the last assistant message, start time as a Unix timestamp); (None, None) for what cannot be read."""
    model = start = None
    try:
        with open(path, "rb") as handle:
            first = handle.readline().decode("utf-8", "replace")
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - 262144))
            tail = handle.read().decode("utf-8", "replace")
    except (OSError, TypeError):
        return None, None
    try:
        stamp = json.loads(first).get("timestamp")
        start = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError, TypeError):
        start = None
    for found in re.finditer(r'"model"\s*:\s*"([^"]+)"', tail):
        family = FAMILY.search(found.group(1))
        if family:
            model = family.group(0)
    return model, start


def text_of(content):
    """The text of a transcript message content: a string, or the text blocks of a list."""
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def brief_facts(path):
    """(the research-cache files the brief's `cache_refs` names, whether the spawn called a web or docs tool), read from
    the transcript: the brief is the first user line that is not meta (as docs/changes/rule-delivery/lib.py reads it), a
    web call is an assistant tool_use whose name WEB_TOOL matches. ([], False) for what cannot be read."""
    refs, searched, brief_seen = [], False, False
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict):
                    continue
                message = entry.get("message") if isinstance(entry.get("message"), dict) else {}
                if entry.get("type") == "user" and not brief_seen and not entry.get("isMeta"):
                    brief_seen = True
                    found = CACHE_REFS.search(text_of(message.get("content")))
                    if found:
                        try:
                            listed = json.loads(found.group(1))
                        except ValueError:
                            listed = []
                        refs = [r for r in listed if isinstance(r, str) and CACHE_REF.fullmatch(r)]
                elif entry.get("type") == "assistant" and isinstance(message.get("content"), list):
                    searched = searched or any(isinstance(b, dict) and b.get("type") == "tool_use" and WEB_TOOL.match(str(b.get("name") or ""))
                                               for b in message["content"])
    except (OSError, TypeError):
        return [], False
    return refs, searched


def last_commit_time(cwd):
    """Committer time of HEAD in cwd as a Unix timestamp; None when cwd is no git work tree."""
    try:
        res = subprocess.run(["git", "-C", cwd, "log", "-1", "--format=%ct"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return int(res.stdout.strip()) if res.returncode == 0 and res.stdout.strip().isdigit() else None


def secret_hits(paths):
    """First output line of secret-scan over paths when it exits non-zero, else ''."""
    script = os.path.join(plugin_root(), "scripts", "secret-scan.py")
    try:
        res = subprocess.run([sys.executable, script, *paths], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return ""
    lines = (res.stdout or res.stderr).strip().splitlines()
    return (lines[0] if lines else "exit %d" % res.returncode) if res.returncode else ""


def header_problems(line, role, model):
    found = HEADER.fullmatch(line.strip())
    want = "[%s · model: %s]" % (role, model or "<haiku|sonnet|opus>")
    if not found or found.group(1) != role or (model and found.group(2) != model):
        return ["line 1 must be exactly `%s`" % want]
    return []


def role_problems(role, obj, cwd, started, brief):
    """Problems of a `completed` return that only its role's rules define."""
    out = []
    extra = obj.get("extra") if isinstance(obj.get("extra"), dict) else {}
    resolve = lambda p: p if os.path.isabs(p) else os.path.join(cwd or ".", p)
    if role == "implement" and (extra.get("files_modified") or 0) > 0:
        if not re.fullmatch(r"\S+:\d+(?:-\d+)?", str(obj.get("pattern_reference") or "")):
            out.append("`pattern_reference` must be the `file:line` of the neighbouring code you followed")
        commands = (extra.get("test_results") or {}).get("commands") if isinstance(extra.get("test_results"), dict) else None
        if not commands or not all(isinstance(c, dict) and c.get("cmd") and isinstance(c.get("exit"), int) for c in commands):
            out.append("`extra.test_results.commands[]` must list each test command run after the last edit, with `cmd` and integer `exit`")
        committed = last_commit_time(cwd) if cwd and started else None
        if committed is not None and committed < int(started) - 1:
            out.append("status is `completed` with files modified, but HEAD has no commit made in this spawn: commit the task, or return the status that says why not")
    if role == "reviewer":
        if obj.get("verdict") not in VERDICTS:
            out.append("`verdict` must be one of `pass`, `needs_changes`, `blocking`")
        path = str(obj.get("review_file") or "").split(" ## ")[0].strip()
        try:
            with open(resolve(path), encoding="utf-8") as handle:
                has_round = bool(re.search(r"(?m)^## Round \d+", handle.read()))
        except OSError:
            has_round = False
        if not path or not has_round:
            out.append("`review_file` must name the review file you wrote, and that file must hold a `## Round {n} · {kind}` section")
    if role == "test":
        if obj.get("gate") not in ("GREEN", "RED"):
            out.append("`gate` must be `GREEN` or `RED`")
        commands = obj.get("commands")
        if not commands or not all(isinstance(c, dict) and c.get("cmd") and isinstance(c.get("exit"), int) and c.get("evidence_path") for c in commands):
            out.append("`commands[]` must list each command with `cmd`, integer `exit` and `evidence_path`")
        else:
            kept = []
            run_dir = resolve(os.path.join(".cm-tmp", str(obj.get("task_id") or "")))
            if obj.get("task_id") and os.path.isdir(run_dir):
                kept.append(run_dir)
            for c in commands:
                path = resolve(str(c["evidence_path"]))
                folder = os.path.dirname(path)
                if os.path.exists(path):   # the whole evidence folder when the path sits in one, else the one file
                    kept.append(folder if re.search(r"(?:^|/)(?:evidence|\.cm-tmp)(?:/|$)", folder.replace(os.sep, "/")) else path)
                elif not (obj.get("cleanup_done") is True and ".cm-tmp/" in path.replace(os.sep, "/")):
                    out.append("`evidence_path` %s does not exist" % c["evidence_path"])
            hit = secret_hits(sorted(set(kept))) if kept else ""
            if hit:
                out.append("secret-scan found a secret in the evidence (%s): redact the value, then `agent-hub secret-scan <path>` until it exits 0" % hit)
    if role == "scout" and brief:
        refs, searched = brief
        used = obj.get("cache_used")
        if refs and searched and not (isinstance(used, list) and used):
            out.append("your brief carried `cache_refs` (%s) and this spawn called a web or docs tool, but `cache_used[]` names none: "
                       "list each of those entries whose findings you took as they stand (`refs/research-cache.md § Reading an entry`)" % ", ".join(refs[:5]))
    return out


def problems(text, role, cwd=None, model=None, started=None, root=None, brief=None):
    """Every way `text` departs from the return shape of `role`; [] when it conforms. `brief` is brief_facts() of the spawn."""
    file_model, statuses = agent_facts(role, root)
    lines = text.strip("\n").split("\n")
    out = header_problems(lines[0] if lines else "", role, model or file_model)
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
            found = re.search(r"(?m)^%s[ \t]*$" % re.escape(heading), body[at + 1:])
            if not found:
                out.append("section `%s` is missing or out of order (the six, in order: %s)" % (heading, " · ".join(SECTIONS)))
                break
            at += 1 + found.start()
        blocks = FENCED_JSON.findall(body)
        if not blocks:
            return out + ["after the six sections the message must end with one fenced ```json block holding your Output object"]
        try:
            obj = json.loads(blocks[-1])
        except ValueError as exc:
            return out + ["the fenced json block does not parse as JSON (%s): no comments, no trailing commas" % str(exc)[:80]]
        if not isinstance(obj, dict):
            return out + ["the fenced json block must hold one object"]
    if statuses and obj.get("status") not in statuses:
        out.append("`status` must be one of: %s" % ", ".join(statuses))
    if obj.get("status") == "completed":
        out += role_problems(role, obj, cwd, started, brief)
        if role == "devops":
            validation = body.split("## Validation", 1)[-1].split("\n## ", 1)[0]
            if not RAN_OR_NOT.search(validation):
                out.append("`## Validation` must give each check as its command and exit code, or say `not run` and why")
    return out


def main(argv):
    args, role, cwd = [], None, None
    i = 0
    while i < len(argv):
        if argv[i] in ("--agent", "--cwd") and i + 1 < len(argv):
            role, cwd = (argv[i + 1], cwd) if argv[i] == "--agent" else (role, argv[i + 1])
            i += 2
            continue
        args.append(argv[i])
        i += 1
    if len(args) != 1 or args[0] in ("-h", "--help"):
        print("usage: agent-hub return-check <file> [--agent <role>] [--cwd <dir>]", file=sys.stdout if args else sys.stderr)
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
    found = problems(text, role, cwd or os.getcwd())
    for line in found:
        print("- " + line)
    print("return-check: %s: %d problems" % (role, len(found)))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
