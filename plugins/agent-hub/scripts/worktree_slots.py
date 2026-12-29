#!/usr/bin/env python3
"""agent-hub worktree new <branch> | release [slot] | release --merged [--budget SECONDS] | database <project> | database-env [NAME ...] [--none] | list   [--repo PATH]

At most 3 fixed worktrees ("slots") per repo, in <hub>/.worktrees/<repo>--<n> for a repo of a registered project, else in the
worktree root of the config dir. `new` takes a free clean slot (or makes one), switches it to <branch>, links the env files of the
main checkout and installs dependencies when the lockfiles changed; it prints the slot path. `release` frees a merged clean slot and
drops the task database its record names. Nothing is removed, no branch is deleted and uncommitted or unmerged work is kept;
a release that names a clean spike/* slot frees it unmerged, its branch keeping the commits.
`database <project>`, run inside a slot, creates the slot's own task database with task-db.sh and records it.
`database-env` declares, once per repo, the variables that name its database (--none: it has no database), which
`agent-hub test` then points at the slot's database; with neither it prints them. Default: DATABASE_URL DIRECT_URL.
`release --merged` does that for every taken slot of the repo, or of every repo of its project: it also keeps a slot that is in use
or was just taken, keeps on any error, and starts no further slot after --budget seconds.
`list` and `release` name on stderr, and never delete, the untracked symlinks in the checkouts of the repo that are broken or lead into
another worktree (`release`: into the released slot); a link inside an untracked folder is not seen.
A slot is named by number, folder name, path or branch; `release` without one takes the slot of the current folder.
Exit 0, 1 refused or failed (the reason is on stderr), 2 on bad arguments."""
import argparse
import fcntl
import hashlib
import importlib.util
import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))   # python3 -I leaves the script folder off sys.path
sys.path.insert(0, str(HERE.parent / 'hooks'))
import env_link  # noqa: E402
import project_registry as R  # noqa: E402
import worktree_create as hook  # noqa: E402


def load_reap():
    spec = importlib.util.spec_from_file_location('worktree_reap_script', HERE / 'worktree-reap.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


reap = load_reap()
sweep = reap.sweep

SLOTS = (1, 2, 3)
RECORD_SUFFIX = '.slot.json'
REGENERABLE = sweep.REGENERABLE + ('.dart_tool', '.flutter-plugins', '.flutter-plugins-dependencies')
INSTALLS = {   # lockfile -> install from the local cache first
    'pnpm-lock.yaml': ['pnpm', 'install', '--frozen-lockfile', '--prefer-offline'],
    'yarn.lock': ['yarn', 'install', '--frozen-lockfile', '--prefer-offline'],
    'bun.lock': ['bun', 'install', '--frozen-lockfile'],
    'bun.lockb': ['bun', 'install', '--frozen-lockfile'],
    'package-lock.json': ['npm', 'ci', '--prefer-offline'],
    'pubspec.lock': None,   # dart or flutter, by the pubspec
}
# the lock_hash of an install that has not finished, so the next `new` installs again
UNFINISHED = 'unfinished'
# the registry key of the database variables declared per main checkout, and the ones an undeclared repo has
DATABASE_KEY = 'database_env'
DATABASE_VARS = ('DATABASE_URL', 'DIRECT_URL')


class Refused(Exception):
    pass


def git(cwd, *args):
    return sweep.run(['git', '-C', str(cwd), *args])


def git_ok(cwd, *args):
    done = git(cwd, *args)
    if done.returncode != 0:
        raise Refused('git %s failed: %s' % (args[0], done.stderr.strip()))
    return done.stdout


class Repo:
    """The repo holding a path: its main checkout, base branch and where its slots and their records live."""

    def __init__(self, path):
        folders = R.git_folders(path)
        if folders is None:
            raise Refused('%s: not a git repo; in a hub folder pass --repo <one of its repos>' % path)
        self.common = folders[1]
        self.main = R.main_checkout(folders)
        project = hook.project_repo(self.main)
        if project:
            parent, self.prefix, self.base = project
            self.root = Path(parent) / '.worktrees'
            self.records = Path(parent) / '.agent-hub' / 'slots'
        else:
            found = sweep.base_branch(self.main)
            self.base = found.removeprefix('origin/') if found else None
            digest = hashlib.sha256(os.fsencode(self.common)).hexdigest()[:8]
            self.prefix = '%s-%s' % (os.path.basename(self.main), digest)
            self.root = self.records = hook.worktree_root()

    def slot(self, number):
        return Slot(self, number)

    def slots(self):
        return [self.slot(n) for n in SLOTS]

    def base_ref(self):
        for ref in (self.base, self.base and 'origin/' + self.base):
            if ref and git(self.main, 'rev-parse', '--verify', '-q', ref + '^{commit}').returncode == 0:
                return ref
        raise Refused('%s: no base branch found' % self.main)

    @contextmanager
    def locked(self, wait=True):
        """one new or release at a time per repo, so two runs never take the same slot; wait=False refuses a held repo"""
        self.records.mkdir(parents=True, exist_ok=True)
        with open(self.records / ('.%s.lock' % self.prefix), 'a', encoding='utf-8') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            except BlockingIOError:
                raise Refused('%s: another agent-hub worktree run holds this repo' % self.main)
            yield


class Slot:
    def __init__(self, repo, number):
        self.repo = repo
        self.number = number
        self.name = '%s--%d' % (repo.prefix, number)
        self.path = repo.root / self.name
        self.record_file = repo.records / (self.name + RECORD_SUFFIX)

    def record(self):
        return R.read_json(self.record_file)

    def save(self, record):
        R.write_json(self.record_file, record)

    def is_worktree(self):
        return self.path.is_dir() and R.git_folders(self.path) == (R.real(self.path), self.repo.common)

    def branch(self):
        return git(self.path, 'branch', '--show-current').stdout.strip()

    def dirty(self):
        """-> 'dirty:<path>' for work only this slot holds, else None; env files are never opened"""
        out = git(self.path, 'status', '--porcelain', '-z', '--untracked-files=all', '--ignored')
        if out.returncode != 0:
            return 'status-failed'
        for entry in filter(None, out.stdout.split('\0')):
            code, rel = entry[:2], entry[3:].rstrip('/')
            if code not in ('??', '!!'):
                return 'dirty:' + rel
            if rel.startswith('.cm-tmp/test-') and rel.endswith('.log'):   # logs of `agent-hub test`
                continue
            if code == '!!' and sweep.regenerable(rel, REGENERABLE):
                continue
            here, there = os.path.join(self.path, rel), os.path.join(self.repo.main, rel)
            if os.path.islink(here) and os.path.realpath(here) == os.path.realpath(there):
                continue
            if code == '!!' and not env_link.is_env(rel) and sweep.same_bytes(str(self.path), self.repo.main, rel):
                continue
            return 'dirty:' + rel
        return None

    def reusable(self):
        record = self.record()
        if not record or record.get('state') != 'free' or not self.is_worktree() or self.dirty():
            return False
        # a commit no branch holds would be lost by switching away from it
        return bool(git(self.path, 'for-each-ref', '--contains', 'HEAD', 'refs/heads', 'refs/remotes').stdout.strip())

    def describe(self):
        record = self.record() or {}
        if not self.path.is_dir():
            return '%s  %s  missing' % (self.name, self.path)
        if not record or not self.is_worktree():
            return '%s  %s  not a slot of this repo' % (self.name, self.path)
        branch = self.branch()
        line = '%s  %s  %s  %s  %s' % (self.name, self.path, branch or 'detached', record.get('state'), self.dirty() or 'clean')
        if branch.startswith('spike/'):
            line += '  age %dm' % ((time.time() - record.get('taken', time.time())) // 60)
        return line


def pick(repo):
    """-> (the slot to use, True when its worktree has to be made)"""
    slots = repo.slots()
    for slot in slots:
        if slot.reusable():
            return slot, False
    for slot in slots:
        if not os.path.lexists(slot.path):
            return slot, True
    raise Refused('no free clean slot (at most %d per repo):\n%s' % (len(SLOTS), '\n'.join(s.describe() for s in slots)))


def switch(slot, branch):
    exists = any(git(slot.path, 'rev-parse', '--verify', '-q', ref).returncode == 0
                 for ref in ('refs/heads/' + branch, 'refs/remotes/origin/' + branch))
    args = [branch] if exists else ['--no-track', '-c', branch, slot.repo.base_ref()]
    git_ok(slot.path, 'switch', '-q', *args)


def lockfiles(slot):
    """-> the relative paths of the tracked lockfiles of the slot"""
    specs = [':(glob)**/' + name for name in INSTALLS]
    return sorted(filter(None, git_ok(slot.path, 'ls-files', '-z', '--', *specs).split('\0')))


def installed(folder, lockfile):
    return (folder / ('.dart_tool' if lockfile == 'pubspec.lock' else 'node_modules')).is_dir()


def install(folder, lockfile):
    """-> True when the dependencies of the lockfile are installed, the local cache first"""
    if INSTALLS[lockfile]:
        attempts = [INSTALLS[lockfile]]
    else:
        pubspec = folder / 'pubspec.yaml'
        tool = 'flutter' if pubspec.is_file() and 'sdk: flutter' in pubspec.read_text(encoding='utf-8') else 'dart'
        attempts = [[tool, 'pub', 'get', '--offline'], [tool, 'pub', 'get']]
    for command in attempts:
        try:
            if subprocess.run(command, cwd=folder, stdout=sys.stderr).returncode == 0:
                return True
        except OSError as exc:
            hook.warn('worktree: %s: %s' % (command[0], exc))
    return False


def dependencies(slot, record):
    """installs what the lockfiles ask for unless the slot already has it; -> True when nothing failed"""
    found = lockfiles(slot)
    if not found:
        return True
    digest = hashlib.sha256()
    for rel in found:
        digest.update(os.fsencode(rel) + b'\0' + (slot.path / rel).read_bytes())
    wanted, had = digest.hexdigest(), record.get('lock_hash')
    if had is None:
        hook.clone_modules(Path(slot.repo.main), slot.path)
    todo = [rel for rel in found
            if had not in (None, wanted) or not installed((slot.path / rel).parent, os.path.basename(rel))]
    if todo:
        slot.save({**record, 'lock_hash': UNFINISHED})
        for rel in todo:
            if not install((slot.path / rel).parent, os.path.basename(rel)):
                hook.warn('worktree: install failed for %s; the slot is taken, install it by hand' % rel)
                return False
    slot.save({**record, 'lock_hash': wanted})
    return True


def new(repo, branch):
    with repo.locked():
        slot, make = pick(repo)
        if make:
            repo.root.mkdir(parents=True, exist_ok=True)
            git_ok(repo.main, 'worktree', 'add', '-q', '--detach', str(slot.path), repo.base_ref())
            slot.save({'path': str(slot.path), 'state': 'free'})
        switch(slot, branch)
        record = {**slot.record(), 'state': 'taken', 'taken': int(time.time())}
        slot.save(record)
        _linked, failed = env_link.link_env(repo.main, slot.path)
        for rel in failed:
            hook.warn('worktree: could not link %s' % rel)
        ok = dependencies(slot, record)
    print(slot.path)
    return 0 if ok else 1


def find(repo, wanted):
    """-> the slot with a record that wanted names; None means the slot of the current folder"""
    here = R.git_folders(os.getcwd())
    for slot in repo.slots():
        if not slot.record():
            continue
        if wanted is None:
            if here and here[0] == R.real(slot.path):
                return slot
        elif wanted in (str(slot.number), slot.name) or R.real(wanted) == R.real(slot.path) \
                or (slot.is_worktree() and slot.branch() == wanted):
            return slot
    raise Refused('no slot %s' % ('here; name one' if wanted is None else wanted))


def task_db(slot, *args):
    """-> the finished task-db.sh run inside the slot; raises OSError when it cannot start"""
    return sweep.run([sweep.task_db_command(), *args], str(slot.path))


def drop_database(slot, database):
    try:
        done = task_db(slot, 'drop', str(database.get('project')), str(database.get('task')))
    except OSError as exc:
        raise Refused('%s kept: database not dropped (%s)' % (slot.name, exc))
    if done.returncode != 0:
        raise Refused('%s kept: database not dropped (exit %d) %s' % (slot.name, done.returncode, done.stderr.strip()))


def create_database(repo, project):
    """creates the task database of the slot holding the current folder and records it, for release to drop"""
    with repo.locked():
        slot = find(repo, None)
        record = slot.record()
        if record.get('state') != 'taken':
            raise Refused('%s is not taken' % slot.name)
        wanted = {'project': project, 'task': slot.name}
        had = record.get('database')
        if had not in (None, wanted):
            raise Refused('%s already records a database of project %s' % (slot.name, had.get('project')))
        done = task_db(slot, 'create', project, slot.name, '--worktree', str(slot.path))
        if done.returncode != 0:
            raise Refused('%s: database not created (exit %d) %s' % (slot.name, done.returncode, done.stderr.strip()))
        slot.save({**record, 'database': wanted})
    print('%s uses its own database of project %s' % (slot.name, project))
    return 0


def database_vars(repo):
    """-> the variables naming the database of repo: the declared ones ([] for a repo without a database), else DATABASE_VARS"""
    declared = (R.read_json(R.registry_file()) or {}).get(DATABASE_KEY)
    names = declared.get(R.real(repo.main)) if isinstance(declared, dict) else None
    if isinstance(names, list) and all(isinstance(n, str) for n in names):
        return names
    return list(DATABASE_VARS)


def database_env(repo, names, none):
    """declares the database variables of repo when names or none ask for it, then prints the ones in effect"""
    if names or none:
        with repo.locked():
            try:
                data = R.read_for_write(R.registry_file()) or {}
            except ValueError as exc:
                raise Refused(str(exc))
            declared = data.get(DATABASE_KEY, {})
            if not isinstance(declared, dict):
                raise Refused('%s: "%s" is not an object, fix it first' % (R.registry_file(), DATABASE_KEY))
            R.write_json(R.registry_file(), {**data, DATABASE_KEY: {**declared, R.real(repo.main): names}})
    print(' '.join(database_vars(repo)) or 'none')
    return 0


def slot_at(path):
    """-> the recorded slot whose folder is path, else None"""
    repo = Repo(path)
    return next((s for s in repo.slots() if s.record() and R.real(s.path) == R.real(path)), None)


def database_url(slot):
    """-> the address of the database the slot records; a secret, never to be printed or logged"""
    database = slot.record().get('database')
    if not database:
        raise Refused('%s has no test database recorded; inside the slot run `agent-hub worktree database <project>`; '
                      'if this repo has no database, ask the user, then run `agent-hub worktree database-env --none`'
                      % slot.name)
    done = task_db(slot, 'url', str(database.get('project')), str(database.get('task')))
    if done.returncode != 0 or not done.stdout.strip():
        raise Refused('%s: no database address (task-db.sh url exit %d) %s'
                      % (slot.name, done.returncode, done.stderr.strip()))
    return done.stdout.strip()


def busy(slot, record):
    """-> why a taken slot must not be released unasked, else None"""
    if 'taken' not in record or time.time() - record['taken'] < reap.FRESH_WINDOW:
        return 'fresh'
    path = R.real(slot.path)
    return sweep.condition_in_use(path) or reap.condition_transcript(path)


def unmerged(repo, slot):
    """-> why the commits of the slot do not count as merged, else None"""
    if not repo.base:
        return 'no base branch found'
    return reap.condition_merged(repo.main, str(slot.path), repo.base, False)


def report_links(repo, slot=None):
    """warns of the untracked symlinks that are broken or lead into another linked worktree (only into slot when given); keeps them"""
    try:
        main, linked = sweep.linked_worktrees(repo.main)
        targets = [os.path.realpath(slot.path)] if slot else linked
        for root in filter(os.path.isdir, [main or repo.main, *linked]):
            for rel in filter(None, git(root, 'ls-files', '-z', '--others', '--directory').stdout.split('\0')):
                link = os.path.join(root, rel)
                if not os.path.islink(link):
                    continue
                target = os.path.realpath(link)
                into = next((t for t in targets if t != root and R.inside(target, t)), None)
                state = 'is broken' if not os.path.exists(link) else into and 'leads into the worktree %s' % into
                if state:
                    hook.warn('worktree: link %s -> %s %s; kept' % (link, os.readlink(link), state))
    except (sweep.Timeout, OSError) as exc:
        hook.warn('worktree: links not checked: %s' % exc)


def release(repo, wanted, guard=None):
    with repo.locked(wait=guard is None):
        slot = find(repo, wanted)
        record = slot.record()
        if record.get('state') == 'free':
            print('%s is already free' % slot.name)
            return 0
        if not slot.is_worktree():
            raise Refused('%s kept: %s is not a worktree of this repo' % (slot.name, slot.path))
        # a release that names a spike frees it unmerged, as its branch keeps the commits; an unasked one (guard) never does
        named_spike = wanted is not None and guard is None and slot.branch().startswith('spike/')
        reason = slot.dirty() or (guard and guard(slot, record)) or (None if named_spike else unmerged(repo, slot))
        if reason:
            raise Refused('%s kept: %s (%s)' % (slot.name, reason, slot.path))
        # `database` {project, task} is written by create_database
        database = record.pop('database', None)
        if database:
            drop_database(slot, database)
            slot.save(record)
        git_ok(slot.path, 'switch', '-q', '--detach')
        slot.save({**record, 'state': 'free'})
    print('released %s' % slot.name)
    report_links(repo, slot)
    return 0


def release_merged(path, budget):
    """releases what `release` would of the taken slots, never an unsure one; a failure keeps that slot and goes on"""
    started = time.monotonic()
    parent = R.project_for(path)
    project = R.read_project(parent) if parent else None
    paths = [r.get('path') for r in (project.get('repos') or {}).values() if isinstance(r, dict)] if project else [path]
    for found in filter(None, paths):
        try:
            repo = Repo(found)
            taken = [s for s in repo.slots() if (s.record() or {}).get('state') == 'taken'] if repo.base else []
        except (Refused, sweep.Timeout, OSError) as exc:
            print('worktree: KEEP %s: %s' % (found, exc), file=sys.stderr)
            continue
        for slot in taken:
            if budget is not None and time.monotonic() - started >= budget:
                return 0
            try:
                release(repo, str(slot.number), guard=busy)
            except (Refused, sweep.Timeout, OSError) as exc:
                print('worktree: KEEP %s: %s' % (slot.name, exc), file=sys.stderr)
            sys.stdout.flush()   # a caller's timeout must not lose what was released
    return 0


def show(repo):
    lines = [s.describe() for s in repo.slots() if s.record() or os.path.lexists(s.path)]
    print('\n'.join(lines) or 'no slots')
    report_links(repo)
    return 0


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--repo', help='a path in the repo (default: the current folder)')
    ap = argparse.ArgumentParser(prog='agent-hub worktree')
    sub = ap.add_subparsers(dest='action', required=True)
    sub.add_parser('new', parents=[common]).add_argument('branch')
    freeing = sub.add_parser('release', parents=[common])
    freeing.add_argument('slot', nargs='?')
    freeing.add_argument('--merged', action='store_true', help='every merged slot nobody is using')
    freeing.add_argument('--budget', type=float, help='with --merged: seconds after which no further slot is started')
    sub.add_parser('database', parents=[common]).add_argument('project')
    declaring = sub.add_parser('database-env', parents=[common])
    declaring.add_argument('names', nargs='*', metavar='NAME')
    declaring.add_argument('--none', action='store_true', help='the repo has no database')
    sub.add_parser('list', parents=[common])
    a = ap.parse_args(argv)
    if a.action == 'new' and (a.branch.startswith('-') or subprocess.run(
            ['git', 'check-ref-format', 'refs/heads/' + a.branch]).returncode != 0):
        ap.error('not a branch name: %s' % a.branch)
    if a.action == 'release' and a.merged and a.slot:
        ap.error('--merged takes no slot')
    if a.action == 'database-env':
        if a.names and a.none:
            ap.error('--none takes no name')
        bad = [n for n in a.names if not re.fullmatch(r'[A-Za-z_]\w*', n, re.ASCII)]
        if bad:
            ap.error('not a variable name: %s' % ' '.join(bad))
    try:
        if a.action == 'release' and a.merged:
            return release_merged(a.repo or os.getcwd(), a.budget)
        repo = Repo(a.repo or os.getcwd())
        if a.action == 'new':
            return new(repo, a.branch)
        if a.action == 'release':
            return release(repo, a.slot)
        if a.action == 'database':
            return create_database(repo, a.project)
        if a.action == 'database-env':
            return database_env(repo, a.names, a.none)
        return show(repo)
    except Refused as exc:
        print('worktree: %s' % exc, file=sys.stderr)
    except sweep.Timeout as exc:
        print('worktree: timeout: %s' % exc, file=sys.stderr)
    except OSError as exc:
        print('worktree: %s' % exc, file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
