#!/usr/bin/env python3
"""keep_awake.py (SubagentStart on agent-hub agents): the Mac does not sleep while a hub agent runs.

Each spawn starts `caffeinate -s -t LIMIT_S` detached and ends the one started before it, so one runs per machine and it
ends by itself LIMIT_S after the last spawn. -s holds on mains power only; a closed lid may still sleep. A process is
ended only while ps still shows the start time and command recorded for it, so a reused pid or another caffeinate is
never touched. No caffeinate, or any fault: nothing happens, with no output.
"""
import json
import os
import shutil
import signal
import subprocess
import sys

try:
    import fcntl
except ImportError:  # Windows, which has no caffeinate either
    fcntl = None

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _state  # noqa: E402

LIMIT_S = 3600
PS_TIMEOUT_S = 2


def identity(pid):
    """Start time and command line of a live process as ps prints them, '' when there is none."""
    env = dict(os.environ, LC_ALL="C", TZ="UTC")
    done = subprocess.run(["ps", "-o", "lstart=,command=", "-p", str(pid)], capture_output=True, text=True,
                          env=env, timeout=PS_TIMEOUT_S)
    return done.stdout.strip()


def renew(caffeinate):
    record = os.path.join(_state.state_dir(), "keep-awake.json")
    lock = os.open(record + ".lock", os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        if fcntl:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)  # held: another spawn is renewing right now
        old = _state.load(record)
        pid, known = old.get("pid"), old.get("identity")
        # type(), not isinstance: True is an int, and kill() reads 0 and negative pids as whole process groups
        stale = type(pid) is int and pid > 1 and known and identity(pid) == known   # asked first: ps may hang
        new = subprocess.Popen([caffeinate, "-s", "-t", str(LIMIT_S)], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            who = identity(new.pid)
            if not who:
                raise OSError("ps shows no process %d" % new.pid)
            _state.save(record, {"pid": new.pid, "identity": who})
        except BaseException:  # unrecorded, no later spawn could end it
            new.terminate()
            raise
        if stale:
            os.kill(pid, signal.SIGTERM)
    finally:
        os.close(lock)


def main():
    try:
        caffeinate = shutil.which("caffeinate")
        if caffeinate:
            renew(caffeinate)
    except Exception:  # a fault here must never block, delay or fail a spawn
        return


if __name__ == "__main__":
    main()
