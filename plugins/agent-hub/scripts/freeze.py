#!/usr/bin/env python3
"""freeze.py add|list|check|release <id> ... [--root DIR] (agent-hub freeze): the frozen test list of a run.

`<id>` is the plan id, or the task id of a run with no plan: the list is `.cm-tmp/<id>/frozen-tests.txt` (`sha256  path`
lines) and each file's copy sits under `.cm-tmp/<id>/frozen/`. hooks/astra_guard.py denies implement and devops writes
to a listed path.
  add <id> <paths...>                       freeze these files as they are now
  list <id>                                 print the list
  check <id> [--restore] [--require]        exit 1 when a file differs or is gone; --restore copies the frozen copies back;
                                            --require also exits 1 when the list is missing or empty
  release <id> --words FILE <paths...>      unfreeze with the user's words (kept in released-words.txt); the user's yes only
`release` must be the first argument (`freeze release <id> ...`); anywhere else it is refused (exit 2), so the write
guard can match the word. `release` is the main thread's: --words proves nothing alone, main passes the file holding the user's own words
(G17); the write guard denies `freeze release` to implement and devops.
Exit codes: 0 ok · 1 a frozen file differs, or a path is not frozen · 2 usage error.
"""
import argparse
import hashlib
import os
import shutil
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


def rel_path(root, raw):
    full = os.path.realpath(os.path.join(root, raw))
    base = os.path.realpath(root)
    if not full.startswith(base + os.sep):
        raise SystemExit("freeze: %s is outside the repo root" % raw)
    return os.path.relpath(full, base).replace(os.sep, "/")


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
    folder = os.path.join(a.root, ".cm-tmp", a.id)
    rows = dict((p, h) for h, p in entries(folder))
    try:
        paths = [rel_path(a.root, p) for p in a.paths]
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        return 2
    if a.action == "list":
        print("\n".join("%s  %s" % (h, p) for p, h in sorted(rows.items())))
        return 0
    if a.action == "add":
        if not paths or not all(os.path.isfile(os.path.join(a.root, p)) for p in paths):
            print("freeze add: name existing files", file=sys.stderr)
            return 2
        os.makedirs(folder, exist_ok=True)
        for p in paths:
            rows[p] = digest(os.path.join(a.root, p))
            dest = os.path.join(folder, "frozen", p)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copyfile(os.path.join(a.root, p), dest)
        save(folder, [(h, p) for p, h in rows.items()])
        return 0
    if a.action == "check":
        if a.require and not rows:
            print("no frozen list: %s" % a.id)
            return 1
        bad = 0
        for p, h in sorted(rows.items()):
            if os.path.isabs(p) or ".." in p.split("/"):
                print("refused: %s" % p)
                bad += 1
                continue
            full = os.path.join(a.root, p)
            if not os.path.isfile(full) or digest(full) != h:
                print("differs: %s" % p)
                bad += 1
                if a.restore:
                    copy = os.path.join(folder, "frozen", p)
                    if not os.path.isfile(copy) or digest(copy) != h:
                        print("copy differs: %s" % p)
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
    missing = [p for p in paths if p not in rows]
    for p in paths:
        rows.pop(p, None)
        try:
            os.remove(os.path.join(folder, "frozen", p))
        except OSError:
            pass
    save(folder, [(h, p) for p, h in rows.items()])
    with open(os.path.join(folder, "released-words.txt"), "a", encoding="utf-8") as fh:
        fh.write("## %s\n%s\n\n" % (", ".join(paths), words))
    for p in missing:
        print("not frozen: %s" % p)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
