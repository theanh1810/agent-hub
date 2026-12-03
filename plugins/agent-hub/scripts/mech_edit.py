#!/usr/bin/env python3
"""mech_edit: apply mechanical edits only when the file is the one the plan saw and the change is the size it said.

usage: mech_edit.py SPEC.json

SPEC.json: {"edits": [{"file": "path", "sha256": "<hex of the file bytes now>", "old": "text", "new": "text", "count": N}, ...]}
Every edit is checked first: the sha256 of the file must equal `sha256` (the preimage), `old` must occur exactly `count` times
(count >= 1), and a file appears once. Any mismatch refuses the whole spec and writes nothing. Then each file is
rewritten with every `old` replaced by `new`. No fuzzy matching, no retry, no guess.
Exit 0 applied, 1 refused (preimage, count or duplicate file), 2 usage error.
"""
import hashlib
import json
import sys
from pathlib import Path


def main(argv):
    if len(argv) != 1:
        sys.stderr.write(__doc__.split("\n\n")[0] + "\n")
        return 2
    try:
        edits = json.loads(Path(argv[0]).read_text(encoding="utf-8"))["edits"]
        for e in edits:
            if not (isinstance(e["file"], str) and isinstance(e["sha256"], str) and isinstance(e["old"], str)
                    and isinstance(e["new"], str) and isinstance(e["count"], int) and e["old"] and e["count"] >= 1):
                raise ValueError("bad edit entry")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.stderr.write("mech_edit: bad spec: %s\n" % exc)
        return 2
    seen, planned = set(), []
    for e in edits:
        p = Path(e["file"])
        if str(p) in seen:
            sys.stderr.write("mech_edit: refused, %s appears twice\n" % p)
            return 1
        seen.add(str(p))
        try:
            raw = p.read_bytes()
        except OSError as exc:
            sys.stderr.write("mech_edit: refused, cannot read %s: %s\n" % (p, exc))
            return 1
        if hashlib.sha256(raw).hexdigest() != e["sha256"]:
            sys.stderr.write("mech_edit: refused, preimage sha256 of %s differs\n" % p)
            return 1
        text = raw.decode("utf-8", errors="strict")
        n = text.count(e["old"])
        if n != e["count"]:
            sys.stderr.write("mech_edit: refused, %s has %d occurrences, spec says count %d\n" % (p, n, e["count"]))
            return 1
        planned.append((p, text.replace(e["old"], e["new"])))
    for p, text in planned:
        p.write_text(text, encoding="utf-8")
        print("mech_edit: edited %s" % p)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
