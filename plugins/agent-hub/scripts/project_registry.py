"""The registry: the parent projects (hubs) and the repos that keep their own documents. Finds the parent of a path, including a physical
path inside a symlinked repo or in a git worktree of one. The git layout is read from the .git entry, so no git process starts.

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


def read_for_write(path):
    """-> the JSON object of a file a writer is about to replace, None when there is no file

    Raises ValueError naming the path when the content cannot be read as an object, so a writer never replaces what it could not read."""
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as err:
        raise ValueError(f'{path}: cannot be read ({err}), fix it first') from err
    if not isinstance(data, dict):
        raise ValueError(f'{path}: not a JSON object, fix it first')
    return data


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


def listed(key):
    """-> the strings listed under key in the registry, [] when the registry is absent or corrupt"""
    values = (read_json(registry_file()) or {}).get(key)
    return [v for v in values if isinstance(v, str)] if isinstance(values, list) else []


def registry_for_write(key):
    """-> (the registry, its list under key) for a writer; raises ValueError when replacing the file would lose content"""
    data = read_for_write(registry_file()) or {}
    values = data.get(key, [])
    if not isinstance(values, list):
        raise ValueError(f'{registry_file()}: "{key}" is not a list, fix it first')
    return data, values


def add_once(key, value):
    """adds value to a registry list once, keeping the other lists; raises ValueError on a registry it cannot read"""
    data, values = registry_for_write(key)
    if value not in values:
        write_json(registry_file(), {**data, key: values + [value]})


def listed_name(folder, name):
    """-> the name folder lists for the entry name opens, name itself when that cannot be told"""
    try:
        names = os.listdir(folder)
        if name not in names:
            wanted = os.lstat(os.path.join(folder, name))
            return next((n for n in names if os.path.samestat(os.lstat(os.path.join(folder, n)), wanted)), name)
    except OSError:
        pass
    return name


def spelled(path):
    """-> path made absolute, each name written as on disk (a case-blind file system opens other spellings); no link is followed"""
    drive, rest = os.path.splitdrive(os.path.abspath(path))
    found = drive + os.sep
    for name in filter(None, rest.split(os.sep)):
        found = os.path.join(found, listed_name(found, name))
    return found


def real(path):
    """-> the real path of path as spelled on disk; paths are compared as strings, so every real path comes from here"""
    return spelled(os.path.realpath(path))


def parents():
    """-> the registered parent folders"""
    return [spelled(p) for p in listed('parents')]


def own_repos():
    """-> the main checkouts of the repos that keep their own documents"""
    return [spelled(p) for p in listed('own')]


def register(parent):
    """adds a parent folder to the registry once"""
    add_once('parents', spelled(parent))


def read_line(path):
    """-> the text of a one-line git pointer file, None when it cannot be read"""
    try:
        return Path(path).read_text(encoding='utf-8').strip()
    except (OSError, ValueError):
        return None


def git_folders(path):
    """-> (top folder of the checkout, shared git folder) of the git repo holding path as real paths, None outside a repo"""
    top = real(path)
    while not os.path.exists(os.path.join(top, '.git')):
        if top == os.path.dirname(top):
            return None
        top = os.path.dirname(top)
    git_dir = os.path.join(top, '.git')
    if os.path.isfile(git_dir):   # a worktree or a submodule
        pointer = read_line(git_dir) or ''
        if not pointer.startswith('gitdir:'):
            return None
        git_dir = os.path.join(top, pointer.removeprefix('gitdir:').strip())
    common = read_line(os.path.join(git_dir, 'commondir'))
    return top, real(os.path.join(git_dir, common) if common else git_dir)


def main_checkout(folders):
    """-> the main checkout of a git_folders() result; the top folder itself for a submodule or a bare repo"""
    top, common = folders
    return os.path.dirname(common) if os.path.basename(common) == '.git' else top


def remember_own(path):
    """records that the repo holding path keeps its own documents; raises ValueError outside a git repo"""
    folders = git_folders(path)
    if folders is None:
        raise ValueError(f'{path}: not a git repo')
    add_once('own', main_checkout(folders))


def inside(path, folder):
    """-> True when path is folder or below it; both are real paths"""
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def registered_repos():
    """-> yields (parent folder, real path of one of its repos) for every registered project"""
    for parent in parents():
        for repo in ((read_project(parent) or {}).get('repos') or {}).values():
            repo_path = repo.get('path') if isinstance(repo, dict) else None
            if isinstance(repo_path, str):
                yield parent, real(repo_path)


def project_for(path):
    """-> the parent folder (string) of the project that holds path, None when no project does.

    A walk up from the path as given (logical or physical) finds a parent that is an ancestor; a physical path
    inside a registered repo, or in a worktree sharing its git folder, finds its parent through the registry."""
    start = spelled(path)
    physical = real(path)
    for p in dict.fromkeys((start, physical)):
        while True:
            if os.path.isfile(os.path.join(p, PROJECT_FILE)):
                return p
            if p == os.path.dirname(p):
                break
            p = os.path.dirname(p)
    repos = list(registered_repos())
    for parent, repo_path in repos:
        if inside(physical, repo_path):
            return parent
    mine = git_folders(physical)
    if mine:
        for parent, repo_path in repos:
            if git_folders(repo_path) == (repo_path, mine[1]):
                return parent
    return None
