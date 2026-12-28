"""Link the env files of a main checkout into a worktree. Only their names are read, from git; their contents are never opened or copied."""
import os
import subprocess
from pathlib import Path

ENV_PATHSPECS = (':(glob)**/*.env', ':(glob)**/.env.*')   # **/*.env matches a file named .env too
TEMPLATE_SUFFIXES = ('.example', '.sample', '.template')
DEPENDENCY_DIRS = {'node_modules', '.venv'}


def is_env(path):
    """-> True when the file name of path is an env file, False for its committed templates"""
    name = os.path.basename(path)
    if name.endswith(TEMPLATE_SUFFIXES):
        return False
    return name.endswith('.env') or name.startswith('.env.')


def listed_env(checkout, *options):
    """-> relative paths of the env files of a checkout that git ls-files lists with options; raises OSError when git fails"""
    proc = subprocess.run(['git', '-C', str(checkout), 'ls-files', '-z', *options, '--', *ENV_PATHSPECS],
                          capture_output=True)
    if proc.returncode != 0:
        raise OSError('git ls-files failed in %s: %s' % (checkout, os.fsdecode(proc.stderr).strip()))
    paths = (os.fsdecode(raw) for raw in proc.stdout.split(b'\0') if raw)
    return [p for p in paths if is_env(p) and not DEPENDENCY_DIRS.intersection(p.split('/')[:-1])]


def env_files(checkout):
    """-> relative paths of the git-ignored env files of a checkout"""
    return listed_env(checkout, '--others', '--ignored', '--exclude-standard')


def tracked_env(checkout):
    """-> relative paths of the env files a checkout tracks"""
    return listed_env(checkout)


def link_env(main, worktree):
    """Links every env file of the main checkout into the worktree, leaving what is already there.

    -> (linked, failed) relative paths; raises OSError when the files of main cannot be listed."""
    linked, failed = [], []
    for rel in env_files(main):
        dst = Path(worktree) / rel
        if os.path.lexists(dst):
            continue
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(os.path.join(os.path.realpath(main), rel), dst)
        except OSError:
            failed.append(rel)
        else:
            linked.append(rel)
    return linked, failed
