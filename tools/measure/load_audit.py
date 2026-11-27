#!/usr/bin/env python3
"""Load audit: what each role has in its always-loaded context, as a ruleset check (stdlib only; tokens = chars / 4).

Per role the always-loaded text is the rules view the hook injects (rules_inject.render with the role's view) plus the
agent body with its frontmatter stripped. Checks:
  FAIL  subagent core view above 2,000 tokens (1,500 is the target: WARN); main view above 3,000 tokens
  FAIL  a critical-rule fingerprint of a role missing from that always-loaded text
  WARN  a normalised line of 80+ characters present in two of {core, agent bodies}
  WARN  `memory:` set in an agent frontmatter, or `Skill` in `tools` with no skill the body needs
astra-* agents get no core and are skipped. Usage: load_audit.py [PLUGIN_ROOT]; exit 1 on any FAIL."""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DEFAULT_ROOT = os.path.join(REPO, "plugins", "agent-hub")

CORE_TARGET, CORE_FAIL, MAIN_FAIL = 1500, 2000, 3000
DUP_MIN = 80

FINGERPRINTS = {
    "implement": [r"binding_scope", r"baseline", r"pattern_reference", r"Refs:"],
    "reviewer": [r"file:line", r"\bfix\b", r"blind"],
    "test": [r"Read-only", r"\bbody\b"],
    "devops": [r"SERVER-INFO", r"rollback", r"needs_approval"],
    "scout": [r"H2|positive control"],
    "brainstorm": [r"Clarify", r"file:line", r"Approval"],
    "designer": [r"needs_user_input"],
}

FRONT = re.compile(r"\A---\n(.*?)\n---\n?", re.S)


def split_front(text):
    m = FRONT.match(text)
    return (m.group(1), text[m.end():]) if m else ("", text)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def tokens(text):
    return len(text) // 4


def norm(line):
    return re.sub(r"[^a-z0-9]+", " ", line.lower()).strip()


def load_rules_inject(root):
    hooks = os.path.join(root, "hooks")
    if not os.path.isfile(os.path.join(hooks, "rules_inject.py")):
        hooks = os.path.join(DEFAULT_ROOT, "hooks")
    sys.path.insert(0, hooks)
    try:
        import rules_inject
    finally:
        sys.path.remove(hooks)
    return rules_inject


def front_fields(front):
    """(keys set, tools list) of a flat frontmatter block, no yaml needed."""
    keys, tools = set(), []
    for line in front.splitlines():
        m = re.match(r"([A-Za-z_]+):\s*(.*)$", line)
        if m:
            keys.add(m.group(1))
            if m.group(1) == "tools":
                tools = [t.strip() for t in m.group(2).split(",") if t.strip()]
    return keys, tools


def skill_needed(body):
    return bool(re.search(r"skills/[\w-]+|Skill tool|`Skill`|Skill\(", body))


def audit(root=DEFAULT_ROOT):
    """(fails, warns, info): lists of strings."""
    fails, warns, info = [], [], []
    core_path = os.path.join(root, "rules", "core.md")
    try:
        core = read(core_path)
    except OSError as exc:
        return ["cannot read rules/core.md: %s" % exc], warns, info
    if sys.version_info < (3, 11):
        return fails, ["python < 3.11: rules_inject cannot load, audit skipped"], info
    ri = load_rules_inject(root)
    rt = os.path.join(os.sep, "r" * 59)  # an installed cache path is about 60 characters
    main_tok = tokens(ri.render(core, rt, "en", "main"))
    info.append("main view %d tokens (fail > %d)" % (main_tok, MAIN_FAIL))
    if main_tok > MAIN_FAIL:
        fails.append("main view %d tokens > %d" % (main_tok, MAIN_FAIL))
    agents_dir = os.path.join(root, "agents")
    bodies = {}
    for name in sorted(os.listdir(agents_dir)) if os.path.isdir(agents_dir) else []:
        if not name.endswith(".md"):
            continue
        role = name[:-3]
        front, body = split_front(read(os.path.join(agents_dir, name)))
        if role.startswith("astra-"):
            continue
        bodies[role] = body
        view = ri.sub_view_of(role)
        rules = ri.render(core, rt, "en", view)
        ct = tokens(rules)
        info.append("%s: core %d + body %d tokens" % (role, ct, tokens(body)))
        if ct > CORE_FAIL:
            fails.append("%s: core view %d tokens > hard limit %d" % (role, ct, CORE_FAIL))
        elif ct > CORE_TARGET:
            warns.append("%s: core view %d tokens > target %d" % (role, ct, CORE_TARGET))
        loaded = rules + "\n" + body
        for pat in FINGERPRINTS.get(role, []):
            if not re.search(pat, loaded):
                fails.append("%s: fingerprint /%s/ missing from rules view + agent body" % (role, pat))
        keys, tools = front_fields(front)
        if "memory" in keys:
            warns.append("%s: frontmatter sets memory:" % role)
        if "Skill" in tools and not skill_needed(body):
            warns.append("%s: Skill in tools but no skill the body needs" % role)
    seen = {}
    sources = [("core.md", core)] + [("agents/%s.md" % r, b) for r, b in bodies.items()]
    for fname, text in sources:
        for line in set(norm(l) for l in text.splitlines()):
            if len(line) >= DUP_MIN:
                seen.setdefault(line, set()).add(fname)
    for line, files in sorted(seen.items()):
        if len(files) > 1:
            warns.append("duplicate line in %s: %s..." % (", ".join(sorted(files)), line[:50]))
    return fails, warns, info


def main(argv):
    root = argv[0] if argv else DEFAULT_ROOT
    fails, warns, info = audit(root)
    for l in info:
        print("INFO " + l)
    for l in warns:
        print("WARN " + l)
    for l in fails:
        print("FAIL " + l)
    print("load_audit: %d FAIL, %d WARN" % (len(fails), len(warns)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
