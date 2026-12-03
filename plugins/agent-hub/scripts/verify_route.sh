#!/bin/sh
# verify_route.sh LOG OFFSET TRANSCRIPT
# Exit 0 only when, in the proxy log after byte OFFSET, the main thread's model went `passthrough`
# AND a subagent's model went `astra-medium`. Exit 1 if either is missing, 2 on bad usage.
# Models come from the session transcript (isSidechain false = main, true = subagent). When the
# transcript carries corr=<id> markers, only log lines with those ids count (match by corr).
[ $# -eq 3 ] || { echo "usage: verify_route.sh LOG OFFSET TRANSCRIPT" >&2; exit 2; }
[ -r "$1" ] && [ -r "$3" ] || { echo "verify_route: unreadable log or transcript" >&2; exit 2; }
case "$2" in ''|*[!0-9]*) echo "verify_route: OFFSET must be a byte count" >&2; exit 2;; esac
exec python3 - "$1" "$2" "$3" <<'PY'
import json, re, sys
log, offset, transcript = sys.argv[1], int(sys.argv[2]), sys.argv[3]
main_models, sub_models, corrs = set(), set(), set()
with open(transcript, encoding="utf-8", errors="replace") as fh:
    for raw in fh:
        corrs.update(re.findall(r"corr=([0-9A-Za-z_-]+)", raw))
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        msg = rec.get("message") if isinstance(rec, dict) else None
        model = msg.get("model") if isinstance(msg, dict) else None
        if rec.get("type") == "assistant" and isinstance(model, str):
            (sub_models if rec.get("isSidechain") else main_models).add(model.lower())
with open(log, "rb") as fh:
    fh.seek(offset)
    lines = fh.read().decode("utf-8", "replace").splitlines()
main_ok = sub_ok = False
for line in lines:
    c = re.search(r"\bcorr=(\S+)", line)
    if corrs and (not c or c.group(1) not in corrs):
        continue
    m = re.search(r'model="([^"]*)"', line)
    model = m.group(1).lower() if m else ""
    toks = line.split()
    if "passthrough" in toks and (not main_models or model in main_models):
        main_ok = True
    if "astra-medium" in toks and (not sub_models or model in sub_models):
        sub_ok = True
print("main passthrough: %s; subagent astra-medium: %s" % ("yes" if main_ok else "MISSING", "yes" if sub_ok else "MISSING"))
sys.exit(0 if main_ok and sub_ok else 1)
PY
