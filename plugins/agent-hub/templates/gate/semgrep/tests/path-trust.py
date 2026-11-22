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


def flagged_reads_and_dirs():
    target = Path(sys.argv[1])
    # ruleid: agent-hub-path-trust-python
    target.read_text()
    # ruleid: agent-hub-path-trust-python
    target.read_bytes()
    # ruleid: agent-hub-path-trust-python
    target.mkdir()
    # ruleid: agent-hub-path-trust-python
    os.makedirs(sys.argv[1])
    # ruleid: agent-hub-path-trust-python
    os.mkdir(sys.argv[1])
    # ruleid: agent-hub-path-trust-python
    target.replace(BASE / "kept")


def clean_reads_and_dirs():
    target = (BASE / sys.argv[1]).resolve()
    target.relative_to(BASE)
    # ok: agent-hub-path-trust-python
    target.read_text()
    # ok: agent-hub-path-trust-python
    target.read_bytes()
    # ok: agent-hub-path-trust-python
    target.mkdir()
    # ok: agent-hub-path-trust-python
    os.makedirs(target)
    # ok: agent-hub-path-trust-python
    os.mkdir(target)
    # ok: agent-hub-path-trust-python
    target.replace(BASE / "kept")


def clean_str_replace():
    # ok: agent-hub-path-trust-python
    return os.environ.get("PATHS", "").replace(":", ",")


def flagged_rename_destination():
    # ruleid: agent-hub-path-trust-python
    Path(BASE / "a").replace(sys.argv[1])
    # ruleid: agent-hub-path-trust-python
    Path(BASE / "a").rename(os.environ["DEST"])


def clean_rename_destination():
    dest = (BASE / sys.argv[1]).resolve()
    dest.relative_to(BASE)
    # ok: agent-hub-path-trust-python
    Path(BASE / "a").replace(dest)
    # ok: agent-hub-path-trust-python
    Path(BASE / "a").rename(dest)


def clean_dataframe_rename(frame):
    mapping = json.loads(sys.argv[1])
    # ok: agent-hub-path-trust-python
    return frame.rename(mapping)


def flagged_rename_destination_of_a_path_variable():
    source = BASE / "a"
    # ruleid: agent-hub-path-trust-python
    source.rename(os.environ["DEST"])
