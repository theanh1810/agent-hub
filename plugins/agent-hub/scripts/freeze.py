#!/usr/bin/env python3
"""freeze.py add|list|check|release <id> ... [--root DIR] (agent-hub freeze): the frozen test list of a run.

`<id>` is the plan id, or the task id of a run with no plan: the list is `.cm-tmp/<id>/frozen-tests.txt` (`sha256  path`
lines) and each file's copy sits under `.cm-tmp/<id>/frozen/`, both at the git root of the frozen file (--root when it
is in no git tree); paths in a list are relative to that folder. `--root/.cm-tmp/<id>/stores.txt` names the other git
roots, so `list` and `check` work from a folder above the repo. hooks/astra_guard.py denies implement and devops writes
to a listed path.
  add <id> <paths...>                       freeze these files as they are now
  list <id>                                 print the list
  check <id> [--restore] [--require]        exit 1 when a file differs or is gone; --restore copies the frozen copies back;
                                            --require also exits 1 when the list is missing or empty
  release <id> --words FILE <paths...>      unfreeze with the user's words (kept in released-words.txt, one heading
                                            `## <HEAD blob sha, or -> <path>` per file); the user's yes only
`release` must be the first argument (`freeze release <id> ...`); anywhere else it is refused (exit 2), so the write
guard can match the word. `release` is the main thread's: --words proves nothing alone, main passes the file holding the user's own words
(G17); the write guard denies `freeze release` to implement and devops. Words already recorded under another id are
refused: each change needs the user's own words.
Exit codes: 0 ok · 1 a frozen file differs, or a path is not frozen · 2 usage error.
"""
import argparse
import glob
import hashlib
import os
import re
import shutil
import subprocess
import sys


def entries(folder):
    try:
        with open(os.path.join(folder, "frozen-tests.txt"), encoding="utf-8") as fh:
            return [tuple(ln.rstrip("\n").split("  ", 1)) for ln in fh if "  " in ln]
    except OSError:
        return []


def save(folder, rows):
    with open(os.path.join(folder, "frozen-tests.txt"), "w", encoding="utf-8") as fh:
        fh.writelines("%s  %s\n" % row for row in sorted(rows))


def digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def git_root(path):
    """The nearest folder at or above `path` holding `.git` (a folder, or the file of a worktree), else None."""
    here = os.path.realpath(path)
    while not os.path.exists(os.path.join(here, ".git")):
        up = os.path.dirname(here)
        if up == here:
            return None
        here = up
    return here


def locate(root, raw):
    """(store folder, path relative to it) of a file under --root."""
    full = os.path.realpath(os.path.join(root, raw))
    base = os.path.realpath(root)
    if not full.startswith(base + os.sep):
        raise SystemExit("freeze: %s is outside the repo root" % raw)
    store = git_root(os.path.dirname(full)) or base
    return store, os.path.relpath(full, store).replace(os.sep, "/")


def pointed(root, cid):
    """The stores named by the `stores.txt` of the ids matching `cid` under root."""
    out = []
    for f in glob.glob(os.path.join(glob.escape(root), ".cm-tmp", cid, "stores.txt")):
        try:
            with open(f, encoding="utf-8") as fh:
                out += [ln.strip() for ln in fh if ln.strip()]
        except OSError:
            continue
    return out


def head_blob(store, path):
    """The blob of `path` in HEAD of the repo at `store`, `-` when HEAD has no such file."""
    run = subprocess.run(["git", "rev-parse", "-q", "--verify", "HEAD:" + path], cwd=store, capture_output=True, text=True)
    return run.stdout.strip() if run.returncode == 0 else "-"


def reused(words, cid, roots):
    """The other id that already recorded exactly these words, else None."""
    block = re.compile(r"(?m)^## .*\n" + re.escape(words) + r"\n\n(?=## |\Z)")
    for store in roots:
        for f in glob.glob(os.path.join(glob.escape(store), ".cm-tmp", "*", "released-words.txt")):
            other = os.path.basename(os.path.dirname(f))
            try:
                with open(f, encoding="utf-8") as fh:
                    if other != cid and block.search(fh.read()):
                        return other
            except OSError:
                continue
    return None


def main(argv):
    ap = argparse.ArgumentParser(prog="agent-hub freeze", description=__doc__.split("\n")[0])
    ap.add_argument("action", choices=("add", "list", "check", "release"))
    ap.add_argument("id")
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--root", default=".")
    ap.add_argument("--words")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--require", action="store_true")
    try:
        a = ap.parse_intermixed_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    if a.action == "release" and argv[:1] != ["release"]:
        print("freeze: release must be the first argument", file=sys.stderr)
        return 2
    if not a.id or "/" in a.id or ".." in a.id:
        print("freeze: bad id", file=sys.stderr)
        return 2
    root = os.path.realpath(a.root)
    try:
        paths = [locate(root, p) for p in a.paths]
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        return 2
    stores = list(dict.fromkeys([root, git_root(root) or root, *pointed(root, a.id), *(s for s, _ in paths)]))

    def folder(store):
        return os.path.join(store, ".cm-tmp", a.id)

    def shown(store, p):
        return os.path.relpath(os.path.join(store, p), root).replace(os.sep, "/")

    rows = {s: dict((p, h) for h, p in entries(folder(s))) for s in stores}
    listed = sorted((shown(s, p), s, p, h) for s in stores for p, h in rows[s].items())
    if a.action == "list":
        print("\n".join("%s  %s" % (h, name) for name, _, _, h in listed))
        return 0
    if a.action == "add":
        if not paths or not all(os.path.isfile(os.path.join(s, p)) for s, p in paths):
            print("freeze add: name existing files", file=sys.stderr)
            return 2
        for s, p in paths:
            rows[s][p] = digest(os.path.join(s, p))
            dest = os.path.join(folder(s), "frozen", p)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copyfile(os.path.join(s, p), dest)
        for s in {s for s, _ in paths}:
            save(folder(s), [(h, p) for p, h in rows[s].items()])
        away = sorted({s for s, _ in paths if s != root} - set(pointed(root, a.id)))
        if away:
            os.makedirs(folder(root), exist_ok=True)
            with open(os.path.join(folder(root), "stores.txt"), "a", encoding="utf-8") as fh:
                fh.writelines(s + "\n" for s in away)
        return 0
    if a.action == "check":
        if a.require and not listed:
            print("no frozen list: %s" % a.id)
            return 1
        bad = 0
        for name, s, p, h in listed:
            if os.path.isabs(p) or ".." in p.split("/"):
                print("refused: %s" % p)
                bad += 1
                continue
            full = os.path.join(s, p)
            if not os.path.isfile(full) or digest(full) != h:
                print("differs: %s" % name)
                bad += 1
                if a.restore:
                    copy = os.path.join(folder(s), "frozen", p)
                    if not os.path.isfile(copy) or digest(copy) != h:
                        print("copy differs: %s" % name)
                        continue
                    os.makedirs(os.path.dirname(full), exist_ok=True)
                    shutil.copyfile(copy, full)
        return 1 if bad else 0
    words = ""
    if a.words:
        try:
            with open(a.words, encoding="utf-8") as fh:
                words = fh.read().strip()
        except OSError:
            pass
    if not words or not paths:
        print("freeze release: needs --words FILE with the user's words, and paths", file=sys.stderr)
        return 2
    other = reused(words, a.id, list(dict.fromkeys(stores + pointed(root, "*"))))
    if other:
        print("freeze release: these words are already recorded for %s; ask the user about %s and pass those words" % (other, a.id), file=sys.stderr)
        return 2
    released = {}
    missing = []
    for store, p in paths:
        # a list made before stores moved to the git root holds the path relative to --root
        held = next(((s, q) for s, q in ((store, p), (root, shown(store, p))) if q in rows.get(s, {})), None)
        if held:
            s, q = held
            rows[s].pop(q)
            try:
                os.remove(os.path.join(folder(s), "frozen", q))
            except OSError:
                pass
            save(folder(s), [(h, k) for k, h in rows[s].items()])
        else:
            missing.append(shown(store, p))
        released.setdefault(store, []).append(p)
    for store, names in released.items():
        os.makedirs(folder(store), exist_ok=True)
        with open(os.path.join(folder(store), "released-words.txt"), "a", encoding="utf-8") as fh:
            fh.writelines("## %s %s\n%s\n\n" % (head_blob(store, p), p, words) for p in names)
    for p in missing:
        print("not frozen: %s" % p)
    return 1 if missing else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
