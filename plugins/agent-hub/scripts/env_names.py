#!/usr/bin/env python3
"""env_names.py --base <ref> --plan <file> (agent-hub env-names): new env variable names must be in the plan.

Compares the names in the tracked files of the working tree with those at the merge base of <ref> and HEAD. Only the
files TEMPLATE_FILE and COMPOSE_FILE match are opened, never a real env file, and only names are printed.
Exit codes: 0 every new name is in the plan, or SKIP (no such file) · 1 a new name is not · 2 usage or git error.
"""
import argparse
import os
import re
import subprocess
import sys

# .env.example, env.local.sample, api.env.template
TEMPLATE_FILE = re.compile(r'(?:[\w.-]*\.)?env(?:\.[\w-]+)*\.(?:example|sample|template)')
# docker-compose.yml, compose.prod.yaml: the names they interpolate
COMPOSE_FILE = re.compile(r'(?:docker-)?compose(?:\.[\w-]+)*\.ya?ml')

# `NAME=`, `export NAME=` or a commented-out `# NAME=`; a quoted value is consumed so its lines are not read as names
ASSIGNMENT = re.compile(r'''^[ \t]*(?:\#[ \t\#]*(?:export[ \t]+)?([A-Za-z_]\w*)=(?!=)
                                   |(?:export[ \t]+)?([A-Za-z_]\w*)[ \t]*=(?!=)(?:[ \t]*(?:"(?:\\.|[^"\\])*"|'[^']*'|`[^`]*`))?)''',
                        re.MULTILINE | re.VERBOSE)
# braces only: a bare $word is as likely part of a password; $$ is a literal dollar
INTERPOLATION = re.compile(r'(?<!\$)(?:\$\$)*\$\{([A-Za-z_]\w*)')
# a key pasted into a template: its base64 lines look like assignments
PEM_BLOCK = re.compile(r'-----BEGIN [^\n]*?-----.*?-----END [^\n]*?-----', re.S)


def git(root, *args):
    """-> stdout bytes of a git command; raises OSError when git fails"""
    proc = subprocess.run(['git', '-C', root, *args], capture_output=True)
    if proc.returncode != 0:
        raise OSError('git %s failed: %s' % (args[0], os.fsdecode(proc.stderr).strip()))
    return proc.stdout


def merge_base(root, base):
    """-> the commit where HEAD left base; raises OSError for an unknown base or an unrelated history"""
    git(root, 'rev-parse', '--verify', '--end-of-options', base + '^{commit}')
    try:
        return os.fsdecode(git(root, 'merge-base', '--end-of-options', base, 'HEAD').strip())
    except OSError as err:
        raise OSError('no common history with %s' % base) from err


def listed_names_files(listing):
    """-> the paths of a NUL-separated git listing that may be opened"""
    paths = (os.fsdecode(raw) for raw in listing.split(b'\0') if raw)
    return [p for p in paths
            if TEMPLATE_FILE.fullmatch(os.path.basename(p)) or COMPOSE_FILE.fullmatch(os.path.basename(p))]


def names_in(path, data):
    text = data.decode('utf-8-sig', errors='replace')
    if COMPOSE_FILE.fullmatch(os.path.basename(path)):
        return set(INTERPOLATION.findall(text))
    return {commented or plain for commented, plain in ASSIGNMENT.findall(PEM_BLOCK.sub('', text))}


def base_names(root, commit):
    """-> (names, number of files read) at a commit"""
    paths = listed_names_files(git(root, 'ls-tree', '-r', '-z', '--name-only', commit))
    names = set()
    for path in paths:
        names |= names_in(path, git(root, 'show', '%s:%s' % (commit, path)))
    return names, len(paths)


def tree_names(root):
    """-> (names, number of files read) of the tracked files of the working tree"""
    names, count = set(), 0
    for path in listed_names_files(git(root, 'ls-files', '-z')):
        full = os.path.join(root, path)
        # a link may lead to a real env file
        if os.path.realpath(full) != os.path.normpath(full) or not os.path.isfile(full):
            continue
        with open(full, 'rb') as fh:
            names |= names_in(path, fh.read())
        count += 1
    return names, count


def is_listed(name, plan):
    return re.search(r'(?<!\w)%s(?!\w)' % name, plan) is not None


def main(argv=None):
    parser = argparse.ArgumentParser(prog='env-names', description='New env variable names must be in the plan.')
    parser.add_argument('--base', required=True, help='the base branch or commit')
    parser.add_argument('--plan', required=True, help='the plan file that lists the new names')
    args = parser.parse_args(argv)
    try:
        with open(args.plan, encoding='utf-8', errors='replace') as fh:
            plan = fh.read()
        root = os.path.realpath(os.fsdecode(git('.', 'rev-parse', '--show-toplevel').rstrip(b'\n')))
        commit = merge_base(root, args.base)
        before, files_before = base_names(root, commit)
        now, files_now = tree_names(root)
    except OSError as err:
        print('env-names: %s' % err, file=sys.stderr)
        return 2
    if not files_before and not files_now:
        print('SKIP env-names: no tracked env template or compose file')
        return 0
    missing = sorted(name for name in now - before if not is_listed(name, plan))
    if missing:
        print('env-names: new names not listed in %s:' % args.plan)
        print('\n'.join(missing))
        return 1
    print('env-names: ok, %d new names, all listed' % len(now - before))
    return 0


if __name__ == '__main__':
    sys.exit(main())
