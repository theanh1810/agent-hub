#!/usr/bin/env python3
"""project.py init NAME --repo PATH [--repo PATH ...] [--base-branch B] [--root DIR] [--scaffold] [--bridge]
project.py add-repo NAME [--repo PATH ...] [--base-branch B] [--root DIR] [--scaffold] [--bridge]
project.py own REPO

init and add-repo build the parent project folder DIR/NAME (DIR defaults to ~/Code): openspec/, docs/, one symlink per repo, named after
the repo folder and pointing at its real path (a repo that already sits there gets none), plus .agent-hub/project.json
{name, docs, repos: {folder: {path, base_branch}}}, and register the parent so a physical repo path finds it
(project_registry.project_for). A worktree given to --repo counts as its main checkout; a repo of another project, or one the project folder
would sit in, is refused. add-repo without --repo needs --scaffold or --bridge. --scaffold writes the hub's AGENTS.md and a CLAUDE.md link to it. --bridge links CLAUDE.local.md in the
main checkout of every repo of the project to the hub's AGENTS.md and lists it in .git/info/exclude. own records a repo that keeps its own
documents and refuses a repo of a project. A repo is never moved, no tracked file changes and no existing file is overwritten. Every check runs before the first write: a
refusal prints the reason on stderr, exits 1 and leaves nothing behind. Exit 0 on success, 2 on bad arguments."""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # python3 -I leaves the script folder off sys.path
import project_registry as R

NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*')
TEMPLATE = Path(__file__).resolve().parents[1] / 'templates' / 'project' / 'AGENTS.md'
HUB_DIRS = ('openspec', 'docs')
HUB_TEXT, HUB_LINK = 'AGENTS.md', 'CLAUDE.md'   # HUB_LINK is a relative link to HUB_TEXT: Claude does not load an import from outside the start folder
BRIDGE = 'CLAUDE.local.md'


class Refused(Exception):
    pass


def git(repo, *args):
    r = subprocess.run(['git', '-C', repo, *args], capture_output=True, text=True, timeout=15)
    return r.stdout.strip() if r.returncode == 0 else ''


def base_branch_of(repo):
    """-> the branch origin/HEAD names, else the branch checked out now"""
    return git(repo, 'symbolic-ref', '--short', 'refs/remotes/origin/HEAD').removeprefix('origin/') or git(repo, 'symbolic-ref', '--short', 'HEAD')


def checkout_of(given):
    """-> the main checkout of the repo at the given path, which may be a worktree of it; raises Refused when it is not a git repo"""
    folders = R.git_folders(given) if os.path.exists(os.path.join(given, '.git')) else None
    if folders is None:
        raise Refused(f'{given}: not a git repo')
    return R.main_checkout(folders)


def plan_repos(parent, repos, known, base_branch):
    """-> [(folder, main checkout, base branch)] for the repos to add

    Raises Refused on a bad repo, a repeated folder name, a parent inside the repo, a repo of another project or a clash in parent."""
    rows = []
    hub = R.real(parent)
    for given in repos:
        real = checkout_of(given)
        folder = os.path.basename(real)
        if folder in known or any(folder == r[0] for r in rows):
            raise Refused(f'{folder}: two repos would share this folder name in the parent')
        if R.inside(hub, real):
            raise Refused(f'{parent}: inside the repo {real}; use another project name, or `project own {real}`')
        other = R.project_for(real)
        if other and R.real(other) != hub:
            raise Refused(f'{real}: already in the project {other}')
        entry = os.path.join(parent, folder)
        if os.path.lexists(entry) and R.real(entry) != real:
            raise Refused(f'{entry}: already exists and is neither {real} nor a link to it')
        rows.append((folder, real, base_branch or base_branch_of(real) or 'main'))
    return rows


def check_hub(parent, scaffold):
    """raises Refused when a file sits where a hub folder goes, or scaffold would meet an existing instruction file"""
    for name in HUB_DIRS:
        path = os.path.join(parent, name)
        if os.path.lexists(path) and not os.path.isdir(path):
            raise Refused(f'{path}: exists and is not a folder')
    for name in (HUB_TEXT, HUB_LINK) if scaffold else ():
        path = os.path.join(parent, name)
        if os.path.lexists(path):
            raise Refused(f'{path}: already exists, --scaffold never overwrites')


def plan_bridges(parent, repo_paths, scaffold):
    """-> {main checkout: its exclude file} of the repos that need a bridge; raises Refused when a bridge cannot be written untracked"""
    target = os.path.join(parent, HUB_TEXT)
    if not scaffold and not os.path.isfile(target):
        raise Refused(f'{target}: missing, nothing to bridge to; add --scaffold')
    bridges = {}
    for repo in repo_paths:
        folders = R.git_folders(repo)
        if folders is None:
            raise Refused(f'{repo}: not a git repo')
        main_checkout = R.main_checkout(folders)
        if R.inside(main_checkout, R.real(parent)):   # it already loads the hub files from the folder above
            print(f'bridge: {main_checkout} sits in the project, no bridge needed')
            continue
        bridge = os.path.join(main_checkout, BRIDGE)
        if git(main_checkout, 'ls-files', '--', BRIDGE):
            raise Refused(f'{bridge}: tracked by the repo, a bridge would change it')
        if os.path.lexists(bridge) and not (os.path.islink(bridge) and os.readlink(bridge) == target):
            raise Refused(f'{bridge}: already exists, --bridge never overwrites')
        bridges[main_checkout] = os.path.join(folders[1], 'info', 'exclude')
    return bridges


def write_scaffold(parent, name, folders):
    """writes the hub AGENTS.md from the template, one table row per repo folder, and the CLAUDE.md link to it"""
    rows = '\n'.join(f'| `{folder}` | | |' for folder in folders)
    text = TEMPLATE.read_text(encoding='utf-8').replace('{name}', name).replace('{repos}', rows)
    with open(os.path.join(parent, HUB_TEXT), 'x', encoding='utf-8') as f:
        f.write(text)
    os.symlink(HUB_TEXT, os.path.join(parent, HUB_LINK))


def exclude_bridge(exclude):
    """appends the bridge to a repo's exclude file once, keeping what is there"""
    path = Path(exclude)
    line = f'/{BRIDGE}'.encode()
    data = path.read_bytes() if path.exists() else b''
    if line in data.splitlines():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('ab') as f:
        f.write((b'\n' if data and not data.endswith(b'\n') else b'') + line + b'\n')


def write_bridges(parent, bridges):
    """excludes, then links, the bridge of each main checkout"""
    for main_checkout, exclude in bridges.items():
        exclude_bridge(exclude)
        bridge = os.path.join(main_checkout, BRIDGE)
        if not os.path.lexists(bridge):
            os.symlink(os.path.join(parent, HUB_TEXT), bridge)
        print(f'bridge: {bridge} -> {os.path.join(parent, HUB_TEXT)}')


def link_and_record(parent, name, rows, project):
    """creates the hub folders and links, writes project.json and registers the parent"""
    for hub_dir in HUB_DIRS:
        os.makedirs(os.path.join(parent, hub_dir), exist_ok=True)
    for folder, real, _ in rows:
        entry = os.path.join(parent, folder)
        if not os.path.lexists(entry):
            os.symlink(real, entry)
    repos = {**project['repos'], **{folder: {'path': real, 'base_branch': branch} for folder, real, branch in rows}}
    R.write_json(os.path.join(parent, R.PROJECT_FILE), {**project, 'name': name, 'repos': repos})
    R.register(parent)


def read_hub(parent):
    """-> the project.json of parent, None when there is none; raises Refused on a repo map that cannot be kept, ValueError on an unreadable file"""
    path = os.path.join(parent, R.PROJECT_FILE)
    project = R.read_for_write(path)
    if project is not None:
        repos = project.get('repos')
        if not (isinstance(repos, dict) and all(isinstance(r, dict) and isinstance(r.get('path'), str) for r in repos.values())):
            raise Refused(f'{path}: "repos" is not a map of folder to an object with a "path", fix it first')
    return project


def own(repo):
    """records that the repo holding the path keeps its own documents, unless a project holds it"""
    folders = R.git_folders(repo)
    hub = R.project_for(R.main_checkout(folders)) if folders else None
    if hub:
        raise Refused(f'{repo}: belongs to the project {hub}, which holds its documents')
    R.remember_own(repo)
    print(f'own: {R.main_checkout(R.git_folders(repo))} keeps its own documents')


def run(a):
    if a.cmd == 'own':
        own(a.repo)
        return
    if not NAME.fullmatch(a.name):
        raise Refused(f'{a.name}: not a project folder name')
    parent = R.spelled(os.path.join(os.path.expanduser(a.root) if a.root else str(Path.home() / 'Code'), a.name))
    existing = read_hub(parent)
    R.registry_for_write('parents')   # register() runs after the first write, so an unreadable registry has to stop here
    if a.cmd == 'init' and existing is not None:
        raise Refused(f'{parent}: already a project, use add-repo')
    if a.cmd == 'add-repo' and existing is None:
        raise Refused(f'{parent}: no project here, use init')
    project = existing or {'name': a.name, 'docs': 'required', 'repos': {}}
    rows = plan_repos(parent, a.repo, project['repos'], a.base_branch)
    repo_paths = {**{folder: repo['path'] for folder, repo in project['repos'].items()}, **{folder: real for folder, real, _ in rows}}
    check_hub(parent, a.scaffold)
    bridges = plan_bridges(parent, repo_paths.values(), a.scaffold) if a.bridge else {}
    os.makedirs(parent, exist_ok=True)
    link_and_record(parent, a.name, rows, project)
    for folder, real, branch in rows:
        print(f'{a.cmd}: {os.path.join(parent, folder)} -> {real} (base {branch})')
    if a.scaffold:
        write_scaffold(parent, a.name, repo_paths)
        print(f'scaffold: {os.path.join(parent, HUB_TEXT)}')
    elif rows and os.path.isfile(os.path.join(parent, HUB_TEXT)):
        added = ', '.join(f'`{folder}`' for folder, _, _ in rows)
        print(f'note: add a row for {added} to the repo table of {os.path.join(parent, HUB_TEXT)}, it is not edited here')
    write_bridges(parent, bridges)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='project.py', description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    for cmd in ('init', 'add-repo'):
        sp = sub.add_parser(cmd)
        sp.add_argument('name')
        sp.add_argument('--repo', action='append', required=cmd == 'init', default=[], metavar='PATH')
        sp.add_argument('--base-branch', help='default: the branch origin/HEAD names, else the one checked out')
        sp.add_argument('--root', help='folder holding the parent project folders (default ~/Code)')
        sp.add_argument('--scaffold', action='store_true', help="write the hub's AGENTS.md and CLAUDE.md")
        sp.add_argument('--bridge', action='store_true', help=f'link {BRIDGE} of each repo to the hub AGENTS.md, untracked')
    sub.add_parser('own').add_argument('repo', metavar='REPO')
    a = ap.parse_args(argv)
    if a.cmd == 'add-repo' and not (a.repo or a.scaffold or a.bridge):
        ap.error('add-repo needs --repo, --scaffold or --bridge')
    try:
        run(a)
    except (Refused, ValueError) as e:
        print(f'project: {e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
