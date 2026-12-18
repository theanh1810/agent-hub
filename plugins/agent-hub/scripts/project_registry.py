"""The registry of parent projects: finds the parent of a path, including a physical path inside a symlinked repo.

A hook or script that starts in <parent>/<repo-link> sees the physical repo path (os.getcwd, hook cwd and CLAUDE_PROJECT_DIR all resolve the link),
so the parent is found through the repos listed in each registered parent's .agent-hub/project.json."""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # python3 -I leaves the script folder off sys.path
from _paths import config_dir

PROJECT_FILE = '.agent-hub/project.json'


def registry_file():
    """-> Path of the registry, <config dir>/agent-hub/projects.json"""
    return config_dir() / 'agent-hub' / 'projects.json'


def read_json(path):
    """-> the parsed JSON object of a file, None when it is absent, unreadable or not an object"""
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_json(path, data):
    """writes data to path through a temp file in the same folder, so a reader never sees half a file"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + '.')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
            f.write('\n')
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def read_project(parent):
    """-> the project.json of a parent folder as a dict, None when there is none"""
    return read_json(Path(parent) / PROJECT_FILE)


def parents():
    """-> the registered parent folders (strings), [] when the registry is absent or corrupt"""
    listed = (read_json(registry_file()) or {}).get('parents')
    return [p for p in listed if isinstance(p, str)] if isinstance(listed, list) else []


def register(parent):
    """adds a parent folder to the registry once"""
    parent = os.path.abspath(parent)
    known = parents()
    if parent not in known:
        write_json(registry_file(), {'parents': known + [parent]})


def inside(path, folder):
    """-> True when path is folder or below it; both are real paths"""
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def project_for(path):
    """-> the parent folder (string) of the project that holds path, None when no project does.

    A walk up from the path as given (logical or physical) finds a parent that is an ancestor; a physical path
    inside a registered repo finds its parent through the registry."""
    start = os.path.abspath(path)
    real = os.path.realpath(path)
    for p in dict.fromkeys((start, real)):
        while True:
            if os.path.isfile(os.path.join(p, PROJECT_FILE)):
                return p
            if p == os.path.dirname(p):
                break
            p = os.path.dirname(p)
    for parent in parents():
        for repo in ((read_project(parent) or {}).get('repos') or {}).values():
            repo_path = repo.get('path') if isinstance(repo, dict) else None
            if isinstance(repo_path, str) and inside(real, os.path.realpath(repo_path)):
                return parent
    return None
