#!/usr/bin/env python3
"""spawn_cap.py (PreToolUse on Agent): caps on subagents in flight per session and per machine, so parallel agents
cannot overflow RAM.

In flight = a subagent transcript (`<projects>/<project>/<session>/subagents/agent-*.jsonl`, <projects> two levels above
the payload's transcript_path) that is not finished and was written in the last ACTIVE_S seconds, or TOOL_S seconds while
a tool call in it has no result; plus spawns this hook let through in the last PENDING_S seconds whose transcript does not
exist yet (marker files in the hooks state directory). Finished = a SubagentHandback call, an end_turn or a user
interrupt at the end. Nothing needs a stop event, so a missed stop never locks a session.
hooks/spawn_checks.py calls decide() after the route check and the docs gate allow, so a spawn they refuse leaves no marker.
The session cap is AGENT_HUB_SPAWN_CAP (default 3), the machine cap AGENT_HUB_SPAWN_CAP_TOTAL (default 8); below 1 or
unparsable = default. A spawn over either is denied with a message; any fault, and AGENT_HUB_BLOCKS=0, allow the call.
"""
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _state  # noqa: E402

DEFAULT_CAP = 3
DEFAULT_TOTAL_CAP = 8
ACTIVE_S = 120
TOOL_S = 660  # above the longest foreground tool call (600 s), which writes nothing while it runs
PENDING_S = 30
PRUNE_S = 600
TAIL_B = 262144


def cap(variable, default):
    try:
        value = int(os.environ.get(variable, ""))
    except ValueError:
        return default
    return value if value >= 1 else default


def birth(info):
    return getattr(info, "st_birthtime", info.st_mtime)


def tail_records(name, size):
    """The conversation records in the last TAIL_B bytes; attachments, API logs and unparsable lines are left out.
    A long tool result can fill that window, so it grows, up to 16 * TAIL_B, until it holds an assistant record."""
    window = TAIL_B
    with open(name, "rb") as handle:
        while True:
            handle.seek(max(0, size - window))
            records = []
            for line in handle.read().split(b"\n"):
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict) and record.get("type") in (None, "user", "assistant"):
                    records.append(record)
            if (window >= size or window >= 16 * TAIL_B
                    or any(record.get("type") == "assistant" for record in records)):
                return records
            window *= 4


def parts(record):
    """The content blocks of a record; a plain string is one text block."""
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [part for part in content if isinstance(part, dict)] if isinstance(content, list) else []


def finished(records):
    """True when the last two records hold the SubagentHandback call, or the last one ends the turn or is a user
    interrupt. A resumed agent appends newer records, so it counts again. No readable record counts as running."""
    if any(part.get("type") == "tool_use" and part.get("name") == "SubagentHandback"
           for record in records[-2:] for part in parts(record)):
        return True
    if not records:
        return False
    last = records[-1]
    if last.get("type") == "assistant":
        message = last.get("message")
        return isinstance(message, dict) and message.get("stop_reason") in ("end_turn", "stop_sequence")
    return last.get("type") == "user" and any(
        str(part.get("text", "")).startswith("[Request interrupted") for part in parts(last))


def waiting_on_tool(records):
    """True when some tool_use has no tool_result yet; parallel calls are answered one record at a time."""
    called, answered = set(), set()
    for record in records:
        for part in parts(record):
            if part.get("type") == "tool_use" and record.get("type") == "assistant":
                called.add(part.get("id"))
            elif part.get("type") == "tool_result":
                answered.add(part.get("tool_use_id"))
    return bool(called - answered)


def in_flight(name, info, now):
    idle = now - info.st_mtime
    if idle > TOOL_S:
        return False
    try:
        records = tail_records(name, info.st_size)
    except OSError:
        return False
    return not finished(records) and (idle <= ACTIVE_S or waiting_on_tool(records))


def transcripts_by_session(payload, session, now):
    """{session id: [count in flight, count created within PENDING_S]} over every subagent transcript of the machine.
    A transcript created within PENDING_S matches a spawn marker whether or not its agent has already finished."""
    path = payload.get("transcript_path")
    if not isinstance(path, str) or not path.endswith(".jsonl"):
        return {}
    own = path[:-len(".jsonl")]
    projects = os.path.dirname(os.path.dirname(path))
    counts = {}
    for name in glob.glob(glob.escape(projects) + "/*/*/subagents/agent-*.jsonl"):
        try:
            info = os.stat(name)
        except OSError:
            continue
        folder = os.path.dirname(os.path.dirname(name))
        count = counts.setdefault(session if folder == own else os.path.basename(folder), [0, 0])
        count[0] += in_flight(name, info, now)
        count[1] += now - birth(info) <= PENDING_S
    return counts


def deny(running, where, limit, variable):
    reason = ("agent-hub: %d subagents are already running %s (cap %d, set by %s) to keep RAM in check. Wait for one to "
              "finish before spawning the next; raise it with %s in the env block of ~/.claude/settings.json."
              % (running, where, limit, variable, variable))
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": reason}}, ensure_ascii=False)


def decide(payload):
    """-> the deny output for a spawn over the cap, else None after leaving its pending marker"""
    try:
        if not isinstance(payload, dict) or payload.get("tool_name") != "Agent" or _state.blocks_off():
            return
        session = payload.get("session_id")
        if not isinstance(session, str) or not _state.SAFE_ID.fullmatch(session):
            return
        directory, now = _state.state_dir(), time.time()
        mine = os.path.join(directory, "spawncap-%s-%d-%d" % (session, time.time_ns(), os.getpid()))
        os.close(os.open(mine, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600))
        pending = {}
        for name in os.listdir(directory):
            if not name.startswith("spawncap-"):
                continue
            path = os.path.join(directory, name)
            try:
                age = now - os.stat(path).st_mtime
                if age > PRUNE_S:
                    os.unlink(path)
                elif path != mine and age <= PENDING_S:
                    owner = name[len("spawncap-"):].rsplit("-", 2)[0]
                    pending[owner] = pending.get(owner, 0) + 1
            except OSError:
                continue
        counts = transcripts_by_session(payload, session, now)
        running = {}
        for owner in set(counts) | set(pending):
            active, fresh = counts.get(owner, (0, 0))
            running[owner] = active + max(0, pending.get(owner, 0) - fresh)
        for count, where, variable, default in (
                (running.get(session, 0), "in this session", "AGENT_HUB_SPAWN_CAP", DEFAULT_CAP),
                (sum(running.values()), "on this machine", "AGENT_HUB_SPAWN_CAP_TOTAL", DEFAULT_TOTAL_CAP)):
            limit = cap(variable, default)
            if count >= limit:
                os.unlink(mine)
                return deny(count, where, limit, variable)
    except Exception:  # a fault here must never block or change a tool call
        return


def main():
    try:
        out = decide(json.loads(sys.stdin.read() or "null"))
    except Exception:  # a fault here must never block or change a tool call
        return
    if out:
        sys.stdout.write(out + "\n")


if __name__ == "__main__":
    main()
