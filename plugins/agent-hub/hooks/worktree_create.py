"""WorktreeCreate hook: print the path of an isolated agent worktree.

A git repo gets a real `git worktree` (detached at HEAD, uncommitted work carried over, the env files of the
main checkout linked); anything else gets a plain copy of the source tree, a hub folder is refused.
node_modules is cloned per OS only when every lockfile matches.
"""
import filecmp
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import _common  # noqa: E402
import env_link  # noqa: E402
import project_registry  # noqa: E402
from _paths import config_dir  # noqa: E402

LOCKFILES = ("package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb")
SKIP_DIRS = {".git", "node_modules", "dist", "build", ".next", ".nuxt", "coverage", ".turbo", ".cache", ".gitnexus"}
NOT_CLONED = "worktree-create: node_modules not cloned (%s); run the lockfile install"


def warn(msg):
    sys.stderr.write(msg + "\n")


def worktree_root():
    return config_dir() / "worktrees"


def project_repo(src):
    """-> (parent folder, repo folder name, base branch) when src lies in a repo of a registered parent project, else None."""
    parent = project_registry.project_for(src)
    if not parent:
        return None
    real = project_registry.real(src)
    for folder, repo in ((project_registry.read_project(parent) or {}).get("repos") or {}).items():
        repo_path = repo.get("path") if isinstance(repo, dict) else None
        if isinstance(repo_path, str) and project_registry.inside(real, project_registry.real(repo_path)):
            return parent, folder, repo.get("base_branch") or "main"
    return None


def hub_of(src):
    """-> the parent project whose hub folder holds src, None when src is in a repo of its own"""
    parent = project_registry.project_for(src)
    if not parent or project_repo(src):
        return None
    folders = project_registry.git_folders(src)
    if folders and not project_registry.inside(project_registry.real(parent), folders[0]):
        return None
    return parent


def git(cwd, *args, **kw):
    return subprocess.run(["git", "-C", str(cwd)] + list(args), capture_output=True, **kw)


def is_git_repo(path):
    try:
        return git(path, "rev-parse", "--git-dir").returncode == 0
    except OSError:
        return False


def find_node_modules(root, maxdepth=4):
    """node_modules directories under root, not descending into them, at most maxdepth levels like `find`."""
    found = []
    root = str(root)
    for cur, dirs, _files in os.walk(root):
        depth = 0 if cur == root else cur[len(root):].count(os.sep)
        if "node_modules" in dirs:
            if depth + 1 <= maxdepth:
                found.append(os.path.join(cur, "node_modules"))
            dirs.remove("node_modules")
        if depth + 1 >= maxdepth:
            dirs[:] = []
    return found


def clone_command(src, dst, system=None):
    """The per-OS copy argv, or None where the copy is done in Python (Windows and unknown systems)."""
    import platform
    system = system or platform.system()
    if system == "Darwin":
        return ["cp", "-c", "-R", src, dst]
    if system == "Linux":
        return ["cp", "--reflink=auto", "-R", src, dst]
    return None


def clone_dir(src, dst):
    """Copy one node_modules tree; True on success, False after cleaning a partial copy."""
    argv = clone_command(src, dst)
    try:
        if argv is None:
            shutil.copytree(src, dst, symlinks=True)
        else:
            proc = subprocess.run(argv, capture_output=True, text=True)
            if proc.returncode != 0:
                raise OSError(proc.stderr.strip() or "copy command failed")
        return True
    except (OSError, shutil.Error) as exc:
        warn("worktree-create: %s" % exc)
        shutil.rmtree(dst, ignore_errors=True)
        return False


def lockfiles_match(root, target, modules):
    dirs = {Path(nm).parent for nm in modules} | {Path(root)}
    for d in dirs:
        rel = d.relative_to(root)
        for lf in LOCKFILES:
            a = d / lf
            if a.exists() and not (Path(target) / rel / lf).exists():
                return False
            if a.exists() and not filecmp.cmp(a, Path(target) / rel / lf, shallow=False):
                return False
    return True


def clone_modules(root, target):
    modules = find_node_modules(root)
    if not lockfiles_match(root, target, modules):
        warn(NOT_CLONED % "lockfile differs")
        return
    for nm in modules:
        if os.path.islink(nm):   # copied as a link it would be shared live
            warn(NOT_CLONED % "it is a symlink")
            continue
        rel = os.path.relpath(nm, root)
        dst = Path(target) / rel
        if not dst.parent.is_dir() or dst.exists():
            continue
        if not clone_dir(nm, str(dst)):
            warn(NOT_CLONED % "copy failed")


def sweep_markers_and_cap(base, name, project, marker_of=None, hint=None):
    """Delete orphan markers, then refuse (return False) when the cap of live worktrees is reached.

    marker_of(folder name) is the completion marker of a worktree (default: base/.<name>.complete, whose orphans are deleted);
    hint is the command printed with the refusal (default: worktree-sweep.py)."""
    if marker_of is None:
        for m in base.glob(".*.complete"):
            if not (base / m.name[1:-len(".complete")]).is_dir():
                m.unlink(missing_ok=True)

        def marker_of(folder):
            return base / ("." + folder + ".complete")
    raw = os.environ.get("CLAUDE_WORKTREE_CAP", "3")
    if raw.isdigit():
        cap = int(raw)
    else:
        warn("worktree-create: CLAUDE_WORKTREE_CAP=%s is not a whole number; using 3" % raw)
        cap = 3
    live = [d for d in sorted(base.iterdir())
            if d.is_dir() and d.name != name and (d / ".git").exists() and marker_of(d.name).exists()]
    if len(live) >= cap:
        warn("worktree-create: refusing a new worktree, %d exist (cap %d):" % (len(live), cap))
        for d in live:
            warn("  %s" % d)
        warn(hint or "run: python3 %s --apply --repo %s --orphans %s"
             % (_common.plugin_root() / "scripts" / "worktree-sweep.py", project, base))
        return False
    return True


def carry_uncommitted(root, target):
    patch = git(root, "diff", "HEAD", "--binary").stdout
    if patch:
        res = git(target, "apply", "--whitespace=nowarn", input=patch)
        if res.returncode != 0:
            warn("worktree-create: could not apply uncommitted tracked changes; worktree is at HEAD.")
    listing = git(root, "ls-files", "--others", "--exclude-standard", "-z").stdout
    for raw in listing.split(b"\0"):
        if not raw:
            continue
        f = os.fsdecode(raw)
        if env_link.is_env(f):
            warn("worktree-create: %s is not git-ignored, so it is neither copied nor linked" % f)
            continue
        if f.endswith("/"):
            warn("worktree-create: skipped untracked directory %s" % f)
            continue
        try:
            dst = Path(target) / f
            dst.parent.mkdir(parents=True, exist_ok=True)
            src = Path(root) / f
            if src.is_symlink() and src.name == "node_modules":   # a folder-only ignore rule leaves the link untracked
                warn("worktree-create: skipped untracked symlink %s" % f)
                continue
            if src.is_symlink():
                os.symlink(os.readlink(src), dst)
            else:
                shutil.copy2(src, dst)
        except OSError:
            warn("worktree-create: could not copy untracked %s" % f)


def link_env_files(root, target):
    """Link the env files of the main checkout of root into target; a failure is reported and the worktree stays usable."""
    folders = project_registry.git_folders(root)
    if folders is None:
        return
    try:
        _linked, failed = env_link.link_env(project_registry.main_checkout(folders), target)
    except OSError as exc:
        warn("worktree-create: env files not linked (%s)" % exc)
        return
    for rel in failed:
        warn("worktree-create: could not link %s" % rel)


def archive_copy(src, target, tracked=()):
    """Copy the source tree without build output and without env files, except those of tracked (absolute paths)."""
    by_name = shutil.ignore_patterns(*SKIP_DIRS)

    def ignore(folder, names):
        left_out = by_name(folder, names)
        for n in names:
            path = os.path.join(folder, n)
            if env_link.is_env(n) and path not in tracked and (os.path.islink(path) or not os.path.isdir(path)):
                warn("worktree-create: env file %s is not copied" % os.path.relpath(path, src))
                left_out.add(n)
        return left_out

    Path(target).mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, target, dirs_exist_ok=True, symlinks=True, ignore=ignore)


def mark_done(done, info):
    """Record the worktree as complete: the project marker file with its details, or the empty .complete file."""
    if info is None:
        done.touch()
    else:
        project_registry.write_json(done, info)


def main():
    src = Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    payload = _common.read_stdin_json()
    raw = payload.get("name")
    if raw:
        name = _common.worktree_name(raw)
        if name is None:
            warn("worktree-create: refusing unsafe name '%s'" % raw)
            return 1
    else:
        name = "agent-%s-%d" % (time.strftime("%Y%m%d-%H%M%S"), os.getpid())
    hub = hub_of(src)
    if hub:
        repos = (project_registry.read_project(hub) or {}).get("repos") or {}
        warn("worktree-create: %s is a hub folder, not a repo; name a repo and ask from inside it: %s"
             % (src, ", ".join(sorted(repos)) or "none is registered"))
        return 1
    proj = project_repo(src)
    if proj:
        parent, folder, base_branch = proj
        base = Path(parent) / ".worktrees"
        folder_name = "%s--%s" % (folder, name)
        markers = Path(parent) / ".agent-hub" / "worktrees"
        done = markers / (folder_name + ".json")
        info = {"repo": folder, "path": str(base / folder_name), "branch": None, "base_branch": base_branch,
                "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "session_id": payload.get("session_id")}
        hint = "run: python3 %s --apply --project %s" % (_common.plugin_root() / "scripts" / "worktree-reap.py", parent)
        cap_args = (lambda d: markers / (d + ".json"), hint)
    else:
        base = worktree_root()
        folder_name = name
        done = base / ("." + name + ".complete")
        info = None
        cap_args = ()
    target = base / folder_name
    if base.is_dir() and not sweep_markers_and_cap(base, folder_name, src, *cap_args):
        return 1
    base.mkdir(parents=True, exist_ok=True)
    if Path(os.path.realpath(target)).parent != Path(os.path.realpath(base)):
        warn("worktree-create: refusing unsafe name '%s'" % raw)
        return 1
    if target.is_dir():
        if done.exists():
            print(target)
            return 0
        warn("worktree target exists and is incomplete: %s; remove it by hand after checking it (git worktree remove %s)"
             % (target, target))
        return 1

    root = None
    tracked = set()
    if is_git_repo(src):
        root = Path(git(src, "rev-parse", "--show-toplevel", text=True).stdout.strip())
        add = git(root, "worktree", "add", "-q", "--detach", str(target), "HEAD", text=True)
        if add.returncode == 0:
            carry_uncommitted(root, target)
            clone_modules(root, target)
            link_env_files(root, target)
            if info is not None:
                info["created_head"] = git(target, "rev-parse", "HEAD", text=True).stdout.strip() or None
            mark_done(done, info)
            print(target)
            return 0
        warn("worktree-create: git worktree add failed (sandbox or permissions?); falling back to a copy.")

    if root:
        try:
            tracked = {os.path.normpath(os.path.join(str(root), rel)) for rel in env_link.tracked_env(root)}
        except OSError as exc:
            warn("worktree-create: no worktree made, env files cannot be told apart (%s)" % exc)
            return 1
    archive_copy(os.path.realpath(src) if root else src, target, tracked)
    if root and Path(os.path.realpath(src)) == Path(os.path.realpath(root)):
        link_env_files(root, target)
    mark_done(done, info)
    print(target)
    return 0


if __name__ == "__main__":
    _common.utf8_stdio()
    sys.exit(main())
