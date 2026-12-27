#!/usr/bin/env python3
"""spawn_cap.py (PreToolUse on Agent): cap on subagents in flight per session, so parallel agents cannot overflow RAM.

In flight = subagent transcripts of the session written in the last ACTIVE_S seconds and not ended by a SubagentHandback
call (`<session>/subagents/agent-*.jsonl` beside the main transcript), plus spawns this hook let through in the last PENDING_S seconds whose transcript does not
exist yet (marker files in the hooks state directory). Nothing needs a stop event, so a missed stop never locks the session.
hooks/spawn_checks.py calls decide() after the route check and the docs gate allow, so a spawn they refuse leaves no marker.
The cap is AGENT_HUB_SPAWN_CAP (default 3, below 1 or unparsable = default). A spawn over the cap is denied with a message;
any fault, and AGENT_HUB_BLOCKS=0, allow the call.
"""
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _state  # noqa: E402

DEFAULT_CAP = 3
ACTIVE_S = 120
PENDING_S = 30
PRUNE_S = 600
TAIL_B = 262144


def cap():
    try:
        value = int(os.environ.get("AGENT_HUB_SPAWN_CAP", ""))
    except ValueError:
        return DEFAULT_CAP
    return value if value >= 1 else DEFAULT_CAP


def birth(info):
    return getattr(info, "st_birthtime", info.st_mtime)


def handed_back(line):
    """True when this transcript record is the agent's SubagentHandback call, or the tool_result answering it."""
    try:
        record = json.loads(line)
        content = record["message"]["content"]
    except (ValueError, KeyError, TypeError):
        return False
    return isinstance(content, list) and any(
        isinstance(part, dict) and part.get("type") == "tool_use" and part.get("name") == "SubagentHandback" for part in content)


def finished(name, size):
    """True when the transcript ends with the SubagentHandback call (the last record, or the one before its result).
    A resumed agent appends newer records, so it counts again. An unparsable tail (a record over TAIL_B) counts as running."""
    try:
        with open(name, "rb") as handle:
            handle.seek(max(0, size - TAIL_B))
            lines = [line for line in handle.read().split(b"\n") if line.strip()]
    except OSError:
        return False
    return any(handed_back(line) for line in lines[-2:])


def active_transcripts(payload, now):
    """(count in flight, count created within PENDING_S) of this session's subagent transcripts. A transcript created
    within PENDING_S matches a spawn marker whether or not the agent has already finished; in flight = written to within
    ACTIVE_S and not handed back."""
    path = payload.get("transcript_path")
    if not isinstance(path, str) or not path.endswith(".jsonl"):
        return 0, 0
    active = fresh = 0
    for name in glob.glob(glob.escape(path[:-len(".jsonl")]) + "/subagents/agent-*.jsonl"):
        try:
            info = os.stat(name)
        except OSError:
            continue
        if now - birth(info) <= PENDING_S:
            fresh += 1
        if now - info.st_mtime <= ACTIVE_S and not finished(name, info.st_size):
            active += 1
    return active, fresh


def decide(payload):
    """-> the deny output for a spawn over the cap, else None after leaving its pending marker"""
    try:
        if not isinstance(payload, dict) or payload.get("tool_name") != "Agent" or _state.blocks_off():
            return
        session = payload.get("session_id")
        if not isinstance(session, str) or not _state.SAFE_ID.fullmatch(session):
            return
        directory, now, limit = _state.state_dir(), time.time(), cap()
        mine = os.path.join(directory, "spawncap-%s-%d-%d" % (session, time.time_ns(), os.getpid()))
        os.close(os.open(mine, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600))
        pending = 0
        for name in os.listdir(directory):
            if not name.startswith("spawncap-"):
                continue
            path = os.path.join(directory, name)
            try:
                age = now - os.stat(path).st_mtime
                if age > PRUNE_S:
                    os.unlink(path)
                elif name.startswith("spawncap-%s-" % session) and path != mine and age <= PENDING_S:
                    pending += 1
            except OSError:
                continue
        active, fresh = active_transcripts(payload, now)
        running = active + max(0, pending - fresh)
        if running >= limit:
            os.unlink(mine)
            reason = ("agent-hub: %d subagents are already running in this session (cap %d, set by AGENT_HUB_SPAWN_CAP) to keep "
                      "RAM in check. Wait for one to finish before spawning the next; raise it with AGENT_HUB_SPAWN_CAP in the env block of ~/.claude/settings.json." % (running, limit))
            return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                      "permissionDecisionReason": reason}}, ensure_ascii=False)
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
