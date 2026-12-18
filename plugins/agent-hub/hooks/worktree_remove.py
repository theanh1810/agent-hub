"""WorktreeRemove hook: remove a worktree this hook family created; refuse any path outside the worktree roots (exit 2).

The roots are ~/.claude/worktrees and <parent>/.worktrees of a project with .agent-hub/project.json. Removal is a plain
`git worktree remove`; when git refuses, the directory stays as it is (exit 1, one stderr line); the closeout worktree sweep (refs/closeout.md step 10) removes it once its work is saved, and reap only a worktree under <parent>/.worktrees with a marker, after the merge."""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _common  # noqa: E402
import project_registry  # noqa: E402
from _paths import config_dir  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd)] + list(args), capture_output=True, text=True)


def refuse(name):
    sys.stderr.write("worktree-remove: refusing unsafe name '%s'; remove it by hand if it is yours.\n" % name)
    return 2


def find_root(folder):
    """-> (root folder, marker_of(name)) when folder is an allowed worktree root, else None."""
    real = os.path.realpath(folder)
    legacy = config_dir() / "worktrees"
    if real == os.path.realpath(legacy):
        return legacy, lambda n: legacy / ("." + n + ".complete")
    parent = os.path.dirname(real)
    if os.path.basename(real) == ".worktrees" and project_registry.read_project(parent) is not None:
        return Path(real), lambda n: Path(parent) / ".agent-hub" / "worktrees" / (n + ".json")
    return None


def pin_head(target, name):
    """Save a HEAD no branch or backup ref contains, so the removal loses nothing."""
    if git(target, "for-each-ref", "--contains", "HEAD", "refs/heads", "refs/backup/wt").stdout.strip():
        return
    sha = git(target, "rev-parse", "HEAD").stdout.strip()
    ref = "refs/backup/wt/" + name
    if git(target, "rev-parse", "-q", "--verify", ref).returncode == 0:
        ref = "%s-%s" % (ref, sha[:7])
    git(target, "update-ref", ref, sha)


def main():
    path = _common.read_stdin_json().get("worktree_path")
    if not path:
        sys.stderr.write("worktree-remove: no worktree_path on stdin\n")
        return 0
    raw = os.path.basename(os.path.normpath(path))
    root = find_root(os.path.dirname(os.path.normpath(path)))
    if root is None:
        return refuse(path)
    base, marker_of = root
    name = _common.worktree_name(raw)
    if name is None or name != raw:
        return refuse(raw)
    marker = marker_of(name)
    target = base / name
    if not os.path.lexists(target):
        marker.unlink(missing_ok=True)
        return 0
    try:
        real_base = Path(os.path.realpath(base))
        real_target = Path(os.path.realpath(target))
    except OSError:
        return refuse(name)
    if real_target == real_base or real_base not in real_target.parents:
        return refuse(name)

    if (target / ".git").exists():
        pin_head(target, name)
        if git(target, "worktree", "remove", str(target)).returncode != 0:
            sys.stderr.write("worktree-remove: git refused to remove %s; it is left as it is, check it by hand "
                             "(git worktree remove %s); the closeout worktree sweep removes it once its work is saved.\n" % (target, target))
            return 1
    else:
        sys.stderr.write("worktree-remove: %s is not a git worktree; it is left as it is, remove it by hand after checking it.\n" % target)
        return 1
    marker.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    _common.utf8_stdio()
    sys.exit(main())
