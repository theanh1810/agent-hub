#!/usr/bin/env python3
"""worktree-reap.py [--apply] [--project PARENT] [--local-only] [--budget SECONDS]

Judges every worktree marked in <parent>/.agent-hub/worktrees/*.json of a parent project and prints "PASS remove <path>" or
"KEEP <path>: <reason>" per marker, then "removed N | kept M" ("would remove N | kept M" without --apply). Removes only with --apply, only a worktree that passes all five
conditions, with a plain `git worktree remove` (no force option of any kind); then drops its marker. The branch is kept.

Conditions, first failure wins, every unknown keeps: (1) git still lists the worktree, (2) it is clean (worktree-sweep.py
condition_dirty) and not fresh (under 24 h old and still at the creation HEAD the marker records), (3) its HEAD is merged: an ancestor of the base branch or origin/<base branch>, or, unless --local-only, a merged
PR in `gh pr list --state merged` has that head commit (a squash merge is only seen this way), (4) no process has its cwd inside
and no transcript of that folder changed in the last 15 minutes, (5) git agrees to remove it.
--budget stops judging after that many seconds (the rest print KEEP budget). Exit 0, or 2 on bad arguments."""
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))   # python3 -I leaves the script folder off sys.path
import project_registry as R
from _paths import config_dir

TRANSCRIPT_WINDOW = 15 * 60   # seconds
FRESH_WINDOW = 24 * 3600      # a worktree still at its creation HEAD is kept this long
GH_TIMEOUT = 10


def load_sweep():
    spec = importlib.util.spec_from_file_location('worktree_sweep', HERE / 'worktree-sweep.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sweep = load_sweep()


def git(repo, *args):
    return sweep.run(['git', '-C', str(repo)] + list(args))


def listed(repo, wt):
    out = git(repo, 'worktree', 'list', '--porcelain')
    if out.returncode != 0:
        return False
    paths = [os.path.realpath(line[9:]) for line in out.stdout.splitlines() if line.startswith('worktree ')]
    return wt in paths[1:]   # the first entry is the main worktree


def merged_in_gh(repo, head):
    """-> True/False from gh, None when gh is absent, slow or fails (unknown)."""
    try:
        out = subprocess.run(['gh', 'pr', 'list', '--state', 'merged', '--limit', '200', '--json', 'headRefName,headRefOid'],
                             cwd=str(repo), capture_output=True, text=True, timeout=GH_TIMEOUT)
        if out.returncode != 0:
            return None
        return any(pr.get('headRefOid') == head for pr in json.loads(out.stdout))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def condition_merged(repo, wt, base, local_only):
    head = git(wt, 'rev-parse', 'HEAD')
    if head.returncode != 0:
        return 'merged-unknown:no HEAD'
    head = head.stdout.strip()
    for ref in (base, 'origin/' + base):
        if git(repo, 'merge-base', '--is-ancestor', head, ref).returncode == 0:
            return None
    if local_only:
        return 'not-merged:local check only'
    seen = merged_in_gh(repo, head)
    if seen is None:
        return 'merged-unknown:gh unavailable'
    return None if seen else 'not-merged'


def transcript_dir(wt):
    """-> the transcript folder of a worktree (every character outside A-Za-z0-9 becomes `-`, so the name is computed, never
    decoded), or None when it is missing but a folder starting with the computed name exists: the encoding is then in doubt"""
    root = config_dir() / 'projects'
    folder = root / re.sub(r'[^A-Za-z0-9]', '-', wt)
    if not folder.is_dir() and root.is_dir():
        try:
            if any(d.name.startswith(folder.name) for d in root.iterdir()):
                return None
        except OSError:
            return None
    return folder


def condition_transcript(wt):
    folder = transcript_dir(wt)
    if folder is None:
        return 'transcript-unknown'
    now = time.time()
    try:
        for f in folder.rglob('*'):
            if f.is_file() and now - f.stat().st_mtime < TRANSCRIPT_WINDOW:
                return f'recent-transcript:{f.name}'
    except OSError:
        return 'transcript-unknown'
    return None


def condition_fresh(wt, info):
    """-> 'fresh' while the worktree is under a day old and still at the HEAD it was created at; markers without the field pass"""
    created_head = info.get('created_head')
    if not created_head:
        return None
    try:
        age = time.time() - time.mktime(time.strptime(str(info.get('created')), '%Y-%m-%dT%H:%M:%S'))
    except (ValueError, OverflowError):
        return 'fresh'   # a creation HEAD with no readable date: unknown keeps
    head = git(wt, 'rev-parse', 'HEAD')
    if head.returncode == 0 and head.stdout.strip() == created_head and age < FRESH_WINDOW:
        return 'fresh'
    return None


def judge(parent, marker, local_only):
    """-> (path, reason or None, repo, real worktree path)"""
    info = R.read_json(marker) or {}
    path = info.get('path') or ''
    repo = (((R.read_project(parent) or {}).get('repos') or {}).get(info.get('repo')) or {}).get('path')
    if not path or not repo:
        return path or str(marker), 'marker-unreadable', None, None
    wt = os.path.realpath(path)
    repo = os.path.realpath(repo)
    try:
        if not os.path.isdir(wt) or not listed(repo, wt):
            return path, 'not-listed', repo, wt
        reason = sweep.condition_dirty(wt, repo, [])
        reason = reason or condition_fresh(wt, info)
        reason = reason or condition_merged(repo, wt, info.get('base_branch') or 'main', local_only)
        reason = reason or sweep.condition_in_use(wt) or condition_transcript(wt)
    except sweep.Timeout as exc:
        reason = f'timeout:{exc}'
    return path, reason, repo, wt


def main(argv=None):
    ap = argparse.ArgumentParser(prog='worktree-reap.py')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--project')
    ap.add_argument('--local-only', action='store_true')
    ap.add_argument('--budget', type=float)
    a = ap.parse_args(argv)
    parent = a.project or R.project_for(os.getcwd())
    if not parent or R.read_project(parent) is None:
        print('worktree-reap: no parent project found', file=sys.stderr)
        return 2
    started = time.time()
    removed = kept = 0
    for marker in sorted((Path(parent) / '.agent-hub' / 'worktrees').glob('*.json')):
        if a.budget is not None and time.time() - started > a.budget:
            print(f'KEEP {marker}: budget')
            kept += 1
            continue
        path, reason, repo, wt = judge(parent, marker, a.local_only)
        if reason is None and a.apply:
            try:
                done = git(repo, 'worktree', 'remove', wt)
            except sweep.Timeout as exc:
                reason = f'timeout:{exc}'
            else:
                if done.returncode != 0:
                    reason = 'git-refused'
        if reason is None:
            print(f'PASS remove {path}')
            removed += 1
            if a.apply:
                marker.unlink(missing_ok=True)
        else:
            print(f'KEEP {path}: {reason}')
            kept += 1
    print(f'{"removed" if a.apply else "would remove"} {removed} | kept {kept}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
