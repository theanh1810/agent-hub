#!/usr/bin/env python3
"""rules_inject.py <event> <n> [--lang CODE]: print chunk n of rules/core.md: the main view on SessionStart, the subagent view on SubagentStart
and on a SessionStart that fires inside an agent-hub subagent (its own compaction); another plugin's subagent gets nothing."""
import sys

if sys.version_info < (3, 11):  # the doctor hook reports it; stay silent here
    sys.exit(0)

import os
import re

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402

MAX_CHARS = 9500  # under the 10,000-character additionalContext cap per chunk
MAX_CHUNKS = {"SessionStart": 2, "SubagentStart": 1}
VIEW_OF = {"SessionStart": "main", "SubagentStart": "subagent"}

DIRECT_DIRECTIVE = """SESSION DIRECTIVE - DIRECT MODE: started with AGENT_HUB_DIRECT=1. Standing instruction: work directly, no agents (the routing override). Do not spawn fleet agents, do not use the Workflow tool. Safety, the reply language and validation rules still apply."""

LEAN_DIRECTIVE = """SESSION DIRECTIVE - LEAN MODE: started with AGENT_HUB_LEAN=1 (an account with less usage). Same lanes, gates and safety rules; model and effort per spawn follow refs/effort-routing.md section Lean mode. Do not use the Workflow tool, no second opinion unless the user asks, no add-on spawn the lane does not require."""

FENCE_LINE = re.compile(r"(?ms)^<!-- main-only:begin -->\n.*?^<!-- main-only:end -->\n")
FENCE_INLINE = re.compile(r"(?s)<!-- main-only:begin -->.*?<!-- main-only:end -->")
MARK_LINE = re.compile(r"(?m)^<!-- main-only:(?:begin|end) -->\n")
MARK_INLINE = re.compile(r"<!-- main-only:(?:begin|end) -->")
CODE_LINE = re.compile(r"(?ms)^<!-- code-only:begin -->\n.*?^<!-- code-only:end -->\n")
CODE_INLINE = re.compile(r"(?s)<!-- code-only:begin -->.*?<!-- code-only:end -->")
CODE_MARK = re.compile(r"(?m)^<!-- code-only:(?:begin|end) -->\n|<!-- code-only:(?:begin|end) -->")
# Roles that never edit code: their subagent view drops the code-only lines (the store match step).
LITE_ROLES = {"brainstorm", "designer", "research", "reviewer", "scout", "test"}


def view_text(text, view):
    """The main view keeps every row and drops the fence markers; the subagent view also drops each main-only block."""
    if view in ("subagent", "subagent-lite"):
        text = FENCE_INLINE.sub("", FENCE_LINE.sub("", text))
    if view == "subagent-lite":
        text = CODE_INLINE.sub("", CODE_LINE.sub("", text))
    text = CODE_MARK.sub("", text)
    return MARK_INLINE.sub("", MARK_LINE.sub("", text)) if view == "main" else re.sub(r"\n{3,}", "\n\n", text)


def split_sections(text):
    """Split at lines starting with '# ' or '## '; text before the first heading is its own section."""
    return [p for p in re.split(r"(?m)^(?=#{1,2} )", text) if p]


def pack(sections, first_budget=MAX_CHARS, budget=MAX_CHARS):
    """Greedy-pack sections in order; a section is never split. Chunk 1 has first_budget."""
    chunks, cur = [], ""
    for sec in sections:
        limit = first_budget if not chunks else budget
        if cur and len(cur) + len(sec) > limit:
            chunks.append(cur)
            cur = ""
        cur += sec
    if cur:
        chunks.append(cur)
    return chunks


RULE_ID = re.compile(r"^[\s>*\-|\[`(]*\**(G\d{2})\b")
OVERRIDE = re.compile(r"(?i)^\s*override:\s*(G\d{2}(?:\s*,\s*G\d{2})*)\s*$")


def claude_chain(cwd):
    """CLAUDE.md files from cwd upward, nearest first; sibling directories are never visited."""
    out, d = [], os.path.abspath(cwd)
    while True:
        f = os.path.join(d, "CLAUDE.md")
        if os.path.isfile(f):
            out.append(f)
        parent = os.path.dirname(d)
        if parent == d:
            return out
        d = parent


def override_blocks(text):
    """[(ids, block)]: an `override: Gnn[, Gmm]` line plus the lines after it up to the next blank line."""
    blocks, lines, i = [], text.splitlines(), 0
    while i < len(lines):
        m = OVERRIDE.match(lines[i])
        if not m:
            i += 1
            continue
        j = i + 1
        while j < len(lines) and lines[j].strip():
            j += 1
        blocks.append(([x.strip().upper() for x in m.group(1).split(",")], "\n".join(lines[i + 1:j])))
        i = j
    return blocks


def global_ids(core_text):
    """({id: line index}, {ids under '## Safety'}) of a rules text."""
    ids, safety, section = {}, set(), ""
    for n, line in enumerate(core_text.splitlines()):
        if line.startswith("#"):
            section = line.lstrip("# ").strip().lower()
            continue
        m = RULE_ID.match(line)
        if m:
            ids[m.group(1)] = n
            if section == "safety":
                safety.add(m.group(1))
    return ids, safety


def apply_layers(core_text, cwd, warn=None):
    """Drop each global rule a CLAUDE.md layer overrides (nearest layer wins) and append the override content.
    An unknown id, or an id under Safety, is ignored with a warning: a lower layer cannot weaken Safety."""
    warn = warn or (lambda m: sys.stderr.write("rules_inject: %s\n" % m))
    ids, safety = global_ids(core_text)
    taken, dropped, added = set(), set(), []
    for f in claude_chain(cwd):
        try:
            blocks = override_blocks(open(f, encoding="utf-8").read())
        except OSError:
            continue
        for rids, body in blocks:
            ok = []
            for rid in rids:
                if rid not in ids:
                    warn("override of unknown rule %s in %s ignored" % (rid, f))
                elif rid in safety:
                    warn("override of Safety rule %s in %s ignored" % (rid, f))
                elif rid not in taken:
                    ok.append(rid)
            if ok:
                taken.update(ok)
                dropped.update(ok)
                added.append(body)
    if not dropped:
        return core_text
    kept = [l for n, l in enumerate(core_text.splitlines(True)) if n not in {ids[r] for r in dropped}]
    return "".join(kept).rstrip("\n") + "\n\n## Layer overrides\n\n" + "\n\n".join(b for b in added if b) + "\n"


def fill(text, root, lang):
    return text.replace("{{AGENT_HUB_ROOT}}", str(root).replace("\\", "/")).replace("{{REPLY_LANGUAGE}}", lang)


def render(core_text, root, lang, view):
    """The core as one string for a view ('main' or 'subagent'), placeholders filled."""
    return view_text(fill(core_text, root, lang), view)


def role_index(root, kind):
    """The must-know index of a role (rules/index/<role>.md), or '' when the role has none or the file is unreadable."""
    role = kind.split(":")[-1] if isinstance(kind, str) else ""
    if not re.fullmatch(r"[a-z][a-z-]*", role):
        return ""
    try:
        return (root / "rules" / "index" / (role + ".md")).read_text(encoding="utf-8").rstrip("\n") + "\n"
    except OSError:
        return ""


def build_chunks(core_text, root, lang, view="main", cwd=None, index=""):
    """Chunks of a view, then the role index as a last section. Chunk 1 reserves room for the direct directive so every start shares boundaries."""
    if cwd:
        core_text = apply_layers(core_text, cwd)
    reserve = len(DIRECT_DIRECTIVE) + 2
    sections = split_sections(render(core_text, root, lang, view))
    if index:
        sections.append(("\n" if not sections[-1].endswith("\n\n") else "") + index)
    return pack(sections, MAX_CHARS - reserve, MAX_CHARS)


def parse_args(argv):
    lang_arg, pos, i = None, [], 0
    while i < len(argv):
        if argv[i] == "--lang":
            lang_arg = argv[i + 1] if i + 1 < len(argv) else None
            i += 2
            continue
        pos.append(argv[i])
        i += 1
    event = pos[0] if pos else ""
    n = int(pos[1]) if len(pos) > 1 and pos[1].isdigit() else 0
    return event, n, lang_arg


def in_subagent(payload):
    """True when the hook input names an agent (agent_id or agent_type, Claude Code 2.1.69+) or the transcript is a subagent's."""
    if not isinstance(payload, dict):
        return False
    if payload.get("agent_id") or payload.get("agent_type"):
        return True
    return "/subagents/" in str(payload.get("transcript_path") or "").replace("\\", "/")


def is_astra(kind):
    """astra-run and astra-write carry their own contract; the generic core would conflict with it."""
    return isinstance(kind, str) and kind.split(":")[-1].startswith("astra-")


def sub_view_of(kind):
    return "subagent-lite" if isinstance(kind, str) and kind.split(":")[-1] in LITE_ROLES else "subagent"


def view_of(event, payload):
    """The view an event gets; None prints nothing. SessionStart(compact) also fires inside a subagent that compacted:
    an agent-hub subagent (or one whose type is not given) gets its own view back, never the main one."""
    kind = payload.get("agent_type") if isinstance(payload, dict) else None
    if is_astra(kind):
        return None
    if event == "SubagentStart":
        return sub_view_of(kind)
    if event != "SessionStart" or not in_subagent(payload):
        return VIEW_OF[event]
    return sub_view_of(kind) if not isinstance(kind, str) or not kind or kind.startswith("agent-hub:") else None


def main(argv):
    event, n, lang_arg = parse_args(argv)
    data = _common.read_stdin_json()
    if event not in ("SessionStart", "SubagentStart") or n < 1:
        sys.stderr.write("rules_inject: usage: rules_inject.py <SessionStart|SubagentStart> <n>\n")
        return 0
    root = _common.plugin_root()
    try:
        core = (root / "rules" / "core.md").read_text(encoding="utf-8")
    except OSError as exc:
        sys.stderr.write("rules_inject: cannot read core.md: %s\n" % exc)
        return 0
    view = view_of(event, data)
    if view is None:
        return 0
    index = role_index(root, data.get("agent_type")) if event == "SubagentStart" and isinstance(data, dict) else ""
    chunks = build_chunks(core, root.as_posix(), _common.reply_language(lang_arg), view,
                          (data.get("cwd") if isinstance(data, dict) else None) or os.getcwd(), index)
    if n > len(chunks):
        return 0
    body = chunks[n - 1]
    if view == "main" and n == 1:
        direct = os.environ.get("AGENT_HUB_DIRECT") == "1"
        body = (DIRECT_DIRECTIVE + "\n\n" + body) if direct else body
        if os.environ.get("AGENT_HUB_LEAN") == "1":
            body = LEAN_DIRECTIVE + "\n\n" + body
    limit = MAX_CHUNKS["SubagentStart" if view.startswith("subagent") else event]
    msg = "agent-hub: rules exceed %d hook chunks; some rules were not loaded" % limit if n == 1 and len(chunks) > limit else None
    _common.emit(event, body, msg)
    return 0


if __name__ == "__main__":
    _common.utf8_stdio()
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as exc:  # never a blocking exit
        sys.stderr.write("rules_inject: %s: %s\n" % (type(exc).__name__, exc))
        sys.exit(0)
