#!/usr/bin/env python3
"""check_cites: a docs-mode document states only facts it can point at.

usage: check_cites.py DOC.md [--root DIR]

A fact line is a markdown bullet (`- ` or `* `) outside a fenced code block. Each one must cite at least one `path:LINE` or
`path:START-END`, the path relative to --root (default: the current directory), inside it, naming a file that exists with at
least that many lines. Headings and prose are not fact lines. Whether the cited line supports the claim is not checked here:
the reviewer samples three facts by hand.
Exit 0 every fact line cites a real line, 1 a violation (printed as doc:line: problem), 2 usage error.
"""
import argparse
import re
import sys
from pathlib import Path

CITE = re.compile(r"([\w][\w./@+-]*\.\w+|\.\.?/[\w./@+-]+):(\d+)(?:-(\d+))?")
BULLET = re.compile(r"^\s*[-*] ")


def main(argv):
    ap = argparse.ArgumentParser(prog="check_cites.py")
    ap.add_argument("doc")
    ap.add_argument("--root", default=".")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    try:
        lines = Path(a.doc).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        sys.stderr.write("check_cites: %s\n" % exc)
        return 2
    root = Path(a.root).resolve()
    sizes, bad, fenced = {}, [], False
    name = Path(a.doc).name
    for n, line in enumerate(lines, 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced or not BULLET.match(line):
            continue
        cites = CITE.findall(line)
        if not cites:
            bad.append("%s:%d: fact line has no file:line cite" % (name, n))
            continue
        for path, start, end in cites:
            target = (root / path).resolve()
            if root != target and root not in target.parents:
                bad.append("%s:%d: cite %s leaves the root" % (name, n, path))
                continue
            if str(target) not in sizes:
                try:
                    sizes[str(target)] = len(target.read_text(encoding="utf-8", errors="replace").splitlines())
                except OSError:
                    sizes[str(target)] = None
            size, last = sizes[str(target)], int(end or start)
            if size is None:
                bad.append("%s:%d: cited file %s does not exist" % (name, n, path))
            elif int(start) < 1 or last < int(start) or last > size:
                bad.append("%s:%d: cite %s:%s has no such line (file has %d)" % (name, n, path, end and start + "-" + end or start, size))
    for b in bad:
        print(b)
    if not bad:
        print("check_cites: ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
