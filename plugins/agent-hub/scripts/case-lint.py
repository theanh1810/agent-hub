#!/usr/bin/env python3
"""case-lint.py FILE: lint a case list in the shape of templates/test/CASE-LIST-template.md.

Fails on a `kind`, `layer`, `nfr` or `tags` value outside its enum, on a scenario with no `happy` or no `error`
case and no `WAIVE` row for the missing kind, and on a `WAIVE` row without a reason or a `file:line` evidence.
Exit codes: 0 clean · 1 problems (one per line) · 2 usage error or unreadable file.
"""
import re
import sys

KINDS = "happy|edge|error|fallback|timeout|retry|security|partial_failure|concurrency|migration"   # = cases.md § Kinds
LAYERS = "unit|integration|contract|e2e|security|script"
NFR = "performance|load|stress|security|accessibility|compatibility|recovery|localization"
TAGS = "smoke|regression"


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def lint(text):
    out, cases, waived = [], {}, set()
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            continue
        c = cells(line)
        if c[0].lower() == "id" or set("".join(c)) <= set("-: "):
            continue
        if c[0] == "WAIVE" and len(c) >= 5:
            _, scen, kind, reason, ev = c[:5]
            if kind not in KINDS.split("|"):
                out.append("WAIVE %s: kind `%s` not in the enum" % (scen, kind))
            if not reason or not re.search(r"\S+:\d+", ev):
                out.append("WAIVE %s %s: needs a reason and `file:line` evidence" % (scen, kind))
            waived.add((scen, kind))
        elif len(c) >= 6:
            cid, scen, layer, kind, nfr, tags = c[:6]
            for name, val, enum in (("kind", kind, KINDS), ("layer", layer, LAYERS)):
                if val not in enum.split("|"):
                    out.append("%s: %s `%s` not in the enum" % (cid, name, val))
            for name, val, enum in (("nfr", nfr, NFR), ("tags", tags, TAGS)):
                for v in filter(None, re.split(r"[,\s]+", val)):
                    if v not in enum.split("|"):
                        out.append("%s: %s `%s` not in the enum" % (cid, name, v))
            cases.setdefault(scen, set()).add(kind)
    for scen, kinds in cases.items():
        for need in ("happy", "error"):
            if need not in kinds and (scen, need) not in waived:
                out.append("scenario `%s`: no `%s` case and no WAIVE row" % (scen, need))
    return out


def main(argv):
    if len(argv) != 1:
        print("usage: case-lint.py FILE", file=sys.stderr)
        return 2
    try:
        text = open(argv[0], encoding="utf-8").read()
    except OSError as e:
        print("case-lint: %s" % e, file=sys.stderr)
        return 2
    found = lint(text)
    for p in found:
        print("FAIL " + p)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
