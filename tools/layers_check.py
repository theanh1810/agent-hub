"""layers_check: check CLAUDE.md layer files against the global rules file (ids Gnn, `override: Gnn` lines).
A layer may override a global rule only by id; it may not override an unknown id, restate a global rule without `override:`,
or override a rule under `## Safety`."""
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "agent-hub"
sys.path.insert(0, str(PLUGIN / "hooks"))
import rules_inject as ri  # noqa: E402


def norm(line):
    line = ri.RULE_ID.sub("", line, count=1) if ri.RULE_ID.match(line) else line
    return re.sub(r"\s+", " ", re.sub(r"[`*_>|\-]", " ", line)).strip().lower()


def check_layer(core_text, layer_text, name):
    ids, safety = ri.global_ids(core_text)
    problems, skip = [], set()
    lines = layer_text.splitlines()
    for i, line in enumerate(lines):
        if ri.OVERRIDE.match(line):
            skip.add(i)
            j = i + 1
            while j < len(lines) and lines[j].strip():
                skip.add(j)
                j += 1
    for rids, _ in ri.override_blocks(layer_text):
        for rid in rids:
            if rid not in ids:
                problems.append("%s: override of nonexistent rule %s" % (name, rid))
            elif rid in safety:
                problems.append("%s: override weakens Safety rule %s" % (name, rid))
    text_of = {norm(l): rid for rid, n in ids.items() for l in [core_text.splitlines()[n]] if norm(l)}
    for i, line in enumerate(lines):
        if i in skip or not line.strip():
            continue
        m = ri.RULE_ID.match(line)
        if (m and m.group(1) in ids) or norm(line) in text_of:
            problems.append("%s:%d: restates a global rule without `override:`: %s" % (name, i + 1, line.strip()[:60]))
    return problems


def run(core, layers):
    core_text = Path(core).read_text(encoding="utf-8")
    problems = []
    for f in layers:
        problems += check_layer(core_text, Path(f).read_text(encoding="utf-8"), Path(f).name)
    return problems


def main(argv):
    core, files, i = PLUGIN / "rules" / "core.md", [], 0
    while i < len(argv):
        if argv[i] == "--fixture" and i + 1 < len(argv):
            d = REPO / "tests" / "tools" / "fixtures" / "layers" / argv[i + 1]
            core, files = d / "core.md", sorted(d.glob("*.CLAUDE.md"))
            i += 2
        elif argv[i] == "--core" and i + 1 < len(argv):
            core = Path(argv[i + 1])
            i += 2
        else:
            files.append(argv[i])
            i += 1
    if not files:
        files = sorted((PLUGIN / "refs" / "layers").glob("*.CLAUDE.md"))
    try:
        problems = run(core, files)
    except OSError as exc:
        print("layers: %s" % exc, file=sys.stderr)
        return 2
    for p in problems:
        print("FAIL " + p)
    print("layers: %d file(s), %s" % (len(files), "FAIL" if problems else "ok"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
