#!/usr/bin/env python3
"""batch: the commits made before their review, and the point up to which they are reviewed.

usage: agent-hub batch status   count the commits carrying the line `Review: batch` that no closed point covers;
                                `due` at 5 commits or when one is 24 hours old
       agent-hub batch close    close the batch at HEAD: needs a clean tree, a green `agent-hub test full` of this tree
                                in the last 24 hours, and the user's own message `approve batch <sha of HEAD>`

The commits carry the mark themselves; no list of them is kept. Records live in `<git common dir>/agent-hub-batch/`:
`approve-<sha>`, written only by hooks/env_approve.py, and `closed-<sha>`, written only here. A closed point covers its
commit and every ancestor of it. A close that lacks the Approve leaves `<config dir>/agent-hub-batch/pending-<hash>`, the
repository and its HEAD, so the user can answer from any session; it only says where to look and is never an Approve.
hooks/env_guard.py denies an agent's call that names either folder.
Exit 0 done, 1 refused or unsure, 2 usage.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import _paths

FOLDER = "agent-hub-batch"
MARK = re.compile(r"^[ \t]*review:[ \t]*batch[ \t\r]*$", re.I | re.M)
FULL_SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
DUE_COMMITS = 5
DUE_SECONDS = 24 * 3600
REQUEST_SECONDS = 24 * 3600


class BatchError(Exception):
    """The state of the batch cannot be told, or a condition for closing it is missing."""


def git(repo, *args):
    try:
        done = subprocess.run(["git", "--no-replace-objects", *args], cwd=str(repo), capture_output=True)
    except OSError as err:
        raise BatchError("cannot run git in %s: %s" % (repo, err)) from err
    if done.returncode != 0:
        raise BatchError("git %s failed: %s" % (args[0], done.stderr.decode("utf-8", "replace").strip()))
    return os.fsdecode(done.stdout)


def head_of(repo):
    return git(repo, "rev-parse", "--verify", "HEAD^{commit}").strip()


def record_folder(repo):
    """The record folder of the repository, one for all its worktrees; it may not exist yet."""
    return Path(repo, git(repo, "rev-parse", "--git-common-dir").rstrip("\n")).resolve() / FOLDER


def valid_record(path, sha):
    """True when the record at path is readable and names sha itself."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("head") == sha


def write_record(path, sha, **more):
    """Write the record in one rename, so a reader never sees a partial one."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=str(path.parent), prefix=".new-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump({"head": sha, "time": int(time.time()), **more}, out)
        os.replace(temp, path)
    except OSError:
        Path(temp).unlink(missing_ok=True)
        raise


def request_path(top):
    """Where the pending request of the work tree at top lives: one per work tree, so a newer one replaces it."""
    return _paths.config_dir() / FOLDER / ("pending-" + hashlib.sha256(os.fsencode(top)).hexdigest()[:16])


def requests_for(sha_prefix):
    """[(path, repository, head)] of the pending requests that name sha_prefix; anything unusable is left out."""
    found = []
    for path in sorted(request_path("").parent.glob("pending-*")):
        try:
            fresh = time.time() - path.stat().st_mtime < REQUEST_SECONDS
            data = json.loads(path.read_text(encoding="utf-8"))
            repo, head = data["repo"], data["head"]
            # an unprintable name could disguise the repository in the message the user reads
            if fresh and FULL_SHA.fullmatch(head) and head.startswith(sha_prefix) and os.path.isabs(repo) and repo.isprintable():
                found.append((path, repo, head))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return found


def closed_points(repo):
    """The closed commits still in the repository; one that is gone covers nothing a range can hold."""
    folder = record_folder(repo)
    try:
        names = sorted(os.listdir(folder))
    except FileNotFoundError:
        return []
    except OSError as err:
        raise BatchError("cannot read %s: %s" % (folder, err)) from err
    points = []
    for name in names:
        kind, _, sha = name.partition("-")
        if kind != "closed":
            continue
        if not FULL_SHA.fullmatch(sha) or not valid_record(folder / name, sha):
            raise BatchError("malformed closed-point record: %s" % (folder / name))
        try:
            points.append(git(repo, "rev-parse", "--verify", "--quiet", sha + "^{commit}").strip())
        except BatchError:
            continue
    return points


def marked_commits(repo, rev_range):
    """[(sha, time)] of the marked commits of rev_range outside every closed point, newest first."""
    listing = git(repo, "rev-list", "--format=%at %ct%n%B%x00", "--not", *closed_points(repo), "--not",
                  "--end-of-options", rev_range, "--")
    found = []
    for entry in listing.split("\0"):
        if not entry.strip():
            continue
        header, times, message = entry.lstrip("\n").split("\n", 2)
        if MARK.search(message):
            # an amend or a rebase renews the committer date only
            found.append((header.split()[1], min(int(t) for t in times.split())))
    return found


def unclosed(repo, rev_range="HEAD"):
    """Shas of the commits of rev_range marked `Review: batch` that no closed point covers, newest first.

    BatchError when that cannot be told: no repository, an unknown range, an unreadable or malformed record."""
    return [sha for sha, _ in marked_commits(repo, rev_range)]


def status_line(commits, now):
    age = max([now - when for _, when in commits], default=0)
    due = len(commits) >= DUE_COMMITS or age >= DUE_SECONDS
    oldest = ", oldest %dh%02dm" % (age // 3600, age % 3600 // 60) if commits else ""
    return "%s: %d commits marked `Review: batch` since the last closed point%s" % ("due" if due else "not due", len(commits), oldest)


def dirty_paths(top):
    """Paths that differ from HEAD, untracked ones included; the logs of `agent-hub test` left out."""
    import test_run
    listing = git(top, "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all", "--", ".",
                  ":(exclude,glob)**/%s/**" % test_run.SCRATCH)
    return [entry[3:] for entry in listing.split("\0") if entry]


def full_run_key(root, top):
    """The key under which test_run.full stores a green run of root; a difference from it only makes close refuse."""
    import test_run
    if test_run.package_root(root, root) is not None:
        return test_run.reuse_key(root, top, test_run.full_command(root, top))
    folders = test_run.python_folders(root, test_run.python_test_files(root, top))
    command = [*test_run.UNITTEST, "discover", "-p", "test_*.py", *(str(f.relative_to(root)) for f in folders)]
    interpreter = subprocess.run(["python3", "-I", "-c", "import sys; print(sys.version, sys.prefix)"], capture_output=True, text=True).stdout
    return test_run.reuse_key(root, top, command, interpreter)


def full_run_is_green(root, top):
    """True when `agent-hub test full` at root is stored green for the present tree and would be reused."""
    import test_run
    try:
        entry = record_folder(top).parent / "agent-hub-green" / full_run_key(root, top)
        return 0 <= time.time() - entry.stat().st_mtime < test_run.REUSE_SECONDS
    except (test_run.Unsupported, OSError, ValueError):
        return False


def packages_above(folder, top):
    """The package folders from folder up to top, nearest first; without one, the Python test root `agent-hub test` uses."""
    import test_run
    packages = [d for d in test_run.upwards(folder, top) if test_run.package_root(d, d) is not None]
    if packages:
        return packages
    present = next(d for d in (folder, *folder.parents) if d.is_dir())   # a commit may have deleted the folder
    python_root = test_run.python_root(present, top)
    return [python_root] if python_root else []


def require_green(cwd, top, commits):
    """BatchError unless the package at cwd, and one at or above every file the commits changed, has a green full run.

    A changed Python file with no root at or above it is refused too while the repository holds Python tests."""
    import test_run
    names = set()
    for sha in commits:
        names |= set(git(top, "diff-tree", "-r", "-m", "--root", "--no-commit-id", "--no-renames", "--name-only", "-z", sha).split("\0"))
    names.discard("")
    unrooted = sorted(n for n in names if n.endswith(".py") and not packages_above((top / n).parent, top))
    if unrooted and test_run.python_test_files(top, top):
        raise BatchError("no full run can be proved for %s: no test root at or above it, while the repository holds Python tests" % unrooted[0])
    folders = {cwd} | {(top / name).parent for name in names}
    chains = {tuple(packages_above(folder, top)) for folder in folders} - {()}
    if not chains:
        raise BatchError("no full run can be proved: `agent-hub test full` knows no test runner for %s" % top)
    green = {root: full_run_is_green(root, top) for root in set().union(*chains)}
    for chain in sorted(chains):
        if not any(green[root] for root in chain):
            raise BatchError("no green full run of the present tree: run `agent-hub test full` in %s" % chain[0])


def close(cwd):
    """Record HEAD as closed when every condition holds -> the message to print; BatchError names the missing one."""
    top = Path(git(cwd, "rev-parse", "--show-toplevel").rstrip("\n")).resolve()
    head = head_of(top)
    commits = unclosed(top, head)
    if not commits:
        return "nothing to close: no commit marked `Review: batch` since the last closed point"
    folder = record_folder(top)
    approval = folder / ("approve-" + head)
    request = request_path(top)
    if not valid_record(approval, head):
        try:
            write_record(request, head, repo=str(top))
            where = "in any interactive Claude Code session"
        except OSError as err:
            where = "in a session opened there (no request could be left for other sessions: %s)" % err
        raise BatchError("no Approve for the present HEAD of %s; only the user can give it, by typing %s, as the whole message: "
                         "approve batch %s" % (top, where, head[:12]))
    request.unlink(missing_ok=True)
    dirty = dirty_paths(top)
    if dirty:
        raise BatchError("the tree differs from HEAD, so no run of it proves HEAD: %s" % ", ".join(dirty[:5]))
    require_green(cwd, top, commits)
    if head_of(top) != head or dirty_paths(top):
        raise BatchError("the tree changed during the check; run it again")
    write_record(folder / ("closed-" + head), head)
    approval.unlink(missing_ok=True)
    return "closed at %s: %d commits" % (head[:12], len(commits))


def main(argv):
    parser = argparse.ArgumentParser(prog="agent-hub batch", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("status", "close"))
    args = parser.parse_args(argv)
    cwd = Path.cwd().resolve()
    try:
        print(status_line(marked_commits(cwd, "HEAD"), time.time()) if args.action == "status" else close(cwd))
    except (BatchError, OSError) as err:
        print("agent-hub batch: %s" % err, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
