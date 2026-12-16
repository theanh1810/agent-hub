#!/usr/bin/env python3
"""project.py init NAME --repo PATH [--repo PATH ...] [--base-branch B] [--root DIR]
project.py add-repo NAME --repo PATH [--repo PATH ...] [--base-branch B] [--root DIR]

Builds the parent project folder DIR/NAME (DIR defaults to ~/Code): one symlink per repo, named after the repo folder and pointing at
its real path, plus .agent-hub/project.json {name, docs, repos: {folder: {path, base_branch}}}, and registers the parent so a physical
repo path finds it (project_registry.project_for). A repo is never moved or changed. Every check runs before the first write: a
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


class Refused(Exception):
    pass


def git(repo, *args):
    r = subprocess.run(['git', '-C', repo, *args], capture_output=True, text=True, timeout=15)
    return r.stdout.strip() if r.returncode == 0 else ''


def base_branch_of(repo):
    """-> the branch origin/HEAD names, else the branch checked out now"""
    return git(repo, 'symbolic-ref', '--short', 'refs/remotes/origin/HEAD').removeprefix('origin/') or git(repo, 'symbolic-ref', '--short', 'HEAD')


def plan_repos(parent, repos, known, base_branch):
    """-> [(folder, real path, base branch)] for the repos to add; raises Refused on a bad repo, a repeated folder name or a clash in parent"""
    rows = []
    for given in repos:
        real = os.path.realpath(given)
        if not os.path.exists(os.path.join(real, '.git')):
            raise Refused(f'{given}: not a git repo')
        folder = os.path.basename(real)
        if folder in known or any(folder == r[0] for r in rows):
            raise Refused(f'{folder}: two repos would share this folder name in the parent')
        entry = os.path.join(parent, folder)
        if os.path.lexists(entry) and not (os.path.islink(entry) and os.path.realpath(entry) == real):
            raise Refused(f'{entry}: already exists and is not a link to {real}')
        rows.append((folder, real, base_branch or base_branch_of(real) or 'main'))
    return rows


def link_and_record(parent, name, rows, project):
    """creates the links, writes project.json and registers the parent"""
    for folder, real, _ in rows:
        entry = os.path.join(parent, folder)
        if not os.path.islink(entry):
            os.symlink(real, entry)
    repos = {**project['repos'], **{folder: {'path': real, 'base_branch': branch} for folder, real, branch in rows}}
    R.write_json(os.path.join(parent, R.PROJECT_FILE), {**project, 'name': name, 'repos': repos})
    R.register(parent)


def run(a):
    if not NAME.fullmatch(a.name):
        raise Refused(f'{a.name}: not a project folder name')
    parent = os.path.join(os.path.abspath(os.path.expanduser(a.root)) if a.root else str(Path.home() / 'Code'), a.name)
    existing = R.read_project(parent)
    if a.cmd == 'init' and existing is not None:
        raise Refused(f'{parent}: already a project, use add-repo')
    if a.cmd == 'add-repo' and existing is None:
        raise Refused(f'{parent}: no project here, use init')
    project = existing or {'name': a.name, 'docs': 'required', 'repos': {}}
    rows = plan_repos(parent, a.repo, project['repos'], a.base_branch)
    os.makedirs(parent, exist_ok=True)
    link_and_record(parent, a.name, rows, project)
    for folder, real, branch in rows:
        print(f'{a.cmd}: {os.path.join(parent, folder)} -> {real} (base {branch})')


def main(argv=None):
    ap = argparse.ArgumentParser(prog='project.py', description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    for cmd in ('init', 'add-repo'):
        sp = sub.add_parser(cmd)
        sp.add_argument('name')
        sp.add_argument('--repo', action='append', required=True, metavar='PATH')
        sp.add_argument('--base-branch', help='default: the branch origin/HEAD names, else the one checked out')
        sp.add_argument('--root', help='folder holding the parent project folders (default ~/Code)')
    try:
        run(ap.parse_args(argv))
    except Refused as e:
        print(f'project: {e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
