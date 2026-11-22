#!/usr/bin/env python3
"""cache_index.py <SubagentStart|PreToolUse>: put the research cache index in front of an agent before it searches.

SubagentStart: for agent-hub:scout and agent-hub:brainstorm, every spawn.
PreToolUse (web and docs tools): for every other caller, the main thread included, once per spawn.
Advisory only. Always exits 0: any failure, a missing cache directory or an empty index ends with no output.
"""
import importlib.util
import os
import sys

if sys.version_info < (3, 11):  # the doctor hook reports it; stay silent here
    sys.exit(0)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402
import _state  # noqa: E402

AT_START = ("scout", "brainstorm")   # these get the index when they start, before any call


def load_cache_module():
    path = _common.plugin_root() / "scripts" / "research-cache.py"
    spec = importlib.util.spec_from_file_location("research_cache", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv):
    event = argv[0] if argv else ""
    payload = _common.read_stdin_json()
    if event not in ("SubagentStart", "PreToolUse") or _state.switched_off():
        return
    role = _state.agent_role(payload)
    if (event == "SubagentStart") != (role in AT_START):
        return
    cache = load_cache_module()
    root = cache.cache_dir()
    if not cache.is_real_dir(root):
        return
    text = cache.serve_text(root, cache.today())
    if not text:
        return
    if event == "PreToolUse":
        path = _state.state_file(payload)
        state = _state.load(path)
        if not _state.first_time(state, "research-cache"):
            return
        _state.save(path, state)
        _state.prune_sometimes()
    _common.emit(event, text)


if __name__ == "__main__":
    _common.utf8_stdio()
    try:
        main(sys.argv[1:])
    except Exception:
        pass  # advisory: a fault here must leave the spawn or the tool call untouched
    sys.exit(0)
