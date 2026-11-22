import json
import os
import sys
from pathlib import Path

BASE = Path("data").resolve()


def flagged_argv():
    name = sys.argv[1]
    # ruleid: agent-hub-path-trust-python
    with open(BASE / name) as fh:
        return fh.read()


def flagged_json(raw):
    target = Path(json.loads(raw)["path"])
    # ruleid: agent-hub-path-trust-python
    target.write_text("x")


def flagged_lexical_only():
    target = BASE / os.environ["NAME"]
    target.relative_to(BASE)
    # ruleid: agent-hub-path-trust-python
    target.unlink()


def clean_resolved():
    target = (BASE / sys.argv[1]).resolve()
    target.relative_to(BASE)
    # ok: agent-hub-path-trust-python
    with open(target) as fh:
        return fh.read()


def clean_is_relative_to(raw):
    target = (BASE / json.loads(raw)["path"]).resolve()
    if not target.is_relative_to(BASE):
        raise ValueError("outside base")
    # ok: agent-hub-path-trust-python
    target.write_text("x")
