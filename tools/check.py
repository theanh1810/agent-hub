#!/usr/bin/env python3
"""check: the package repo's one check command.

usage: tools/check.py ruleset           run tools/check-ruleset.sh over plugins/agent-hub (needs bash; Windows: Git Bash or WSL), then the dead-pointer check over every plugin and the one-version check of plugin.json and CHANGELOG.md
       tools/check.py plan PLAN [args]  the Exec rule (every task names Exec: sonnet|astra; astra never covers business logic), then the plugin's plan-check.py; --exec-only stops after the Exec rule
       tools/check.py plan-render PLAN  plan.vi.md carries design.yaml's id, Files, Covers and Test, one block per task
       tools/check.py installed [--cache DIR] [PLUGIN...]  read-only: compare each plugin's files with the installed cache copy of the same version (default cache ~/.claude/plugins/cache/agent-hub); exit 1 on drift
       tools/check.py layers [--fixture NAME] [--core FILE] [FILES]  check CLAUDE.md layers (tools/layers_check.py)
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLUGIN = REPO / "plugins" / "agent-hub"


TASK_LINE = re.compile(r"^- \[[ xX]\] (\d+\.\d+)\b")
KEY_LINE = re.compile(r"^\s+(Files|Covers|Exec):[ \t]*(.*?)\s*$")
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]*$|\.(test|spec)\.[A-Za-z]+$|_test\.[A-Za-z]+$")


def _csv(value):
    return [v.strip() for v in value.split(",") if v.strip()]


def exec_problems(text):
    """Exec-rule problems of a tasks.md text: a task with no or an unknown Exec, or `Exec: astra` whose Covers names
    scenarios (business logic) while some Files path is not a test file. `Covers: none` or an all-test Files list is allowed."""
    tasks, cur = {}, None
    for line in text.splitlines():
        m = TASK_LINE.match(line)
        if m:
            cur = tasks.setdefault(m.group(1), {})
            continue
        k = KEY_LINE.match(line)
        if k and cur is not None:
            cur[k.group(1)] = k.group(2)
    out = []
    for tid, t in tasks.items():
        ex = t.get("Exec", "").strip()
        if ex not in ("sonnet", "astra"):
            out.append("task %s: Exec is %s (need `Exec: sonnet` or `Exec: astra`)" % (tid, "missing" if not ex else "`%s`" % ex))
        elif ex == "astra":
            covers, files = _csv(t.get("Covers", "")), _csv(t.get("Files", ""))
            if covers and covers != ["none"] and not (files and all(TEST_PATH.search(f) for f in files)):
                out.append("task %s: Exec: astra but Covers names business logic (%s); use Exec: sonnet" % (tid, ", ".join(covers)))
    return out


def _plan_exec(argv):
    """Run the Exec rule over the change folder named in argv; an exit code, or None to go on to plan-check."""
    folder = next((a for a in argv if not a.startswith("-")), None)
    tasks = Path(folder) / "tasks.md" if folder else None
    if tasks is None or not tasks.is_file():
        return None
    problems = exec_problems(tasks.read_text(encoding="utf-8"))
    for p in problems:
        print("FAIL exec " + p)
    if problems:
        return 1
    return 0 if "--exec-only" in argv else None


def render_problems(folder):
    """Drift between design.yaml `tasks:` (id, files, covers, test) and the blocks of plan.vi.md; None when design.yaml has no tasks."""
    sys.path.insert(0, str(PLUGIN / "lib"))
    import yaml
    design = yaml.safe_load((folder / "design.yaml").read_text(encoding="utf-8")) or {}
    want = design.get("tasks") if isinstance(design, dict) else None
    if not isinstance(want, list) or not want:
        return None
    parts = re.split(r"(?m)^### (?=\d+\.\d+\b)", (folder / "plan.vi.md").read_text(encoding="utf-8"))[1:]
    blocks, out = {}, []
    for part in parts:
        tid = re.match(r"(\d+\.\d+)", part).group(1)
        if tid in blocks:
            out.append("task %s: more than one block in plan.vi.md" % tid)
        blocks.setdefault(tid, part)
    ids = [str(t.get("id")) for t in want]
    for tid in sorted(set(blocks) - set(ids)):
        out.append("task %s: block in plan.vi.md, not in design.yaml" % tid)
    for t in want:
        tid = str(t.get("id"))
        b = blocks.get(tid)
        if b is None:
            out.append("task %s: no block in plan.vi.md" % tid)
            continue
        m = re.search(r"(?ms)^#### File s\S+ s\S+\s*\n(.*?)(?=^#### |\Z)", b)
        got_files = sorted(re.findall(r"(?m)^\s*[-*]\s+`?([^`\n]+?)`?\s*$", m.group(1))) if m else []
        want_files = sorted(map(str, t.get("files") or []))
        if got_files != want_files:
            out.append("task %s: Files differ (plan.vi.md %s, design.yaml %s)" % (tid, got_files, want_files))
        for key, field in (("Covers", "covers"), ("Test", "test")):
            km = re.search(r"(?m)^%s:[ \t]*(.*?)\s*$" % key, b)
            got = sorted(_csv(km.group(1))) if km else None
            exp = sorted(map(str, t.get(field) or [])) or (["none"] if key == "Covers" else [])
            if got != exp:
                out.append("task %s: %s differs (plan.vi.md %s, design.yaml %s)" % (tid, key, got, exp))
    return out


def _plan_render(argv):
    folder = Path(argv[0]) if argv else None
    if folder is None or not (folder / "plan.vi.md").is_file() or not (folder / "design.yaml").is_file():
        print("check plan-render: give a change folder holding plan.vi.md and design.yaml", file=sys.stderr)
        return 2
    problems = render_problems(folder)
    if problems is None:
        print("check plan-render: design.yaml has no tasks: list", file=sys.stderr)
        return 2
    for p in problems:
        print("FAIL render " + p)
    if not problems:
        print("plan-render: ok")
    return 1 if problems else 0


SKIP_PARTS = {"__pycache__", ".DS_Store", ".pytest_cache", ".in_use"}
PACKAGE_ADDED = {"LICENSE", "THIRD_PARTY_NOTICES.md"}   # tools/package.py puts these in every installed plugin


def _tree_hashes(root):
    import hashlib
    out = {}
    for f in sorted(Path(root).rglob("*")):
        rel = f.relative_to(root)
        if f.is_file() and not (SKIP_PARTS & set(rel.parts)) and f.suffix != ".pyc" and rel.as_posix() not in PACKAGE_ADDED:
            out[rel.as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()[:12]
    return out


def installed_drift(plugin_dir, cache_root):
    """-> (installed dir or None, [drift line]) for one plugin: the repo tree against cache/<name>/<repo version>/."""
    import json
    meta = json.loads((Path(plugin_dir) / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    name, version = meta["name"], meta["version"]
    base = Path(cache_root) / name
    inst = base / version
    if not inst.is_dir():
        have = sorted(d.name for d in base.iterdir() if d.is_dir()) if base.is_dir() else []
        return None, ["%s: repo %s is not installed (installed: %s)" % (name, version, ", ".join(have) or "none")]
    repo, cache = _tree_hashes(plugin_dir), _tree_hashes(inst)
    lines = ["%s %s: only in repo: %s" % (name, version, f) for f in sorted(set(repo) - set(cache))]
    lines += ["%s %s: only in installed: %s" % (name, version, f) for f in sorted(set(cache) - set(repo))]
    lines += ["%s %s: differs: %s" % (name, version, f) for f in sorted(set(repo) & set(cache)) if repo[f] != cache[f]]
    return inst, lines


def _installed(argv):
    cache = Path.home() / ".claude" / "plugins" / "cache" / "agent-hub"
    names = []
    it = iter(argv)
    for a in it:
        if a == "--cache":
            cache = Path(next(it, ""))
        else:
            names.append(a)
    drift = 0
    for d in sorted((REPO / "plugins").iterdir()):
        if not (d / ".claude-plugin" / "plugin.json").is_file() or (names and d.name not in names):
            continue
        inst, lines = installed_drift(d, cache)
        for line in lines:
            print("DRIFT " + line)
        drift += len(lines)
        if inst is not None and not lines:
            print("ok %s: installed copy %s matches the repo" % (d.name, inst))
    return 1 if drift else 0


SECTION_POINTER = re.compile(r"([~A-Za-z0-9_./-]+\.md)`?[ \t]*§[ \t]*(?=\S)")
GATE_STEP_POINTER = re.compile(r"Final gate, steps? (\d+)")


def _owned_lines(text):
    """(line number, line) outside vendored blocks: upstream text cannot be edited to satisfy a check."""
    vendored = False
    for number, line in enumerate(text.splitlines(), 1):
        marker = re.match(r"\s*<!--\s*vendored:(begin|end)\b", line)
        if marker:
            vendored = marker.group(1) == "begin"
        elif not vendored:
            yield number, line


def _has_section(headings, cited):
    number = re.match(r"\d+(?:\.\d+)*", cited)
    if number:
        return any(re.match(re.escape(number.group(0)) + r"(?!\.?\d)", h) for h in headings)
    names = headings + [re.sub(r"^\d+(?:\.\d+)*\.?[ \t]+", "", h) for h in headings]
    for end in range(len(cited), 0, -1):
        if end < len(cited) and cited[end - 1].isalnum() and cited[end].isalnum():
            continue
        name = cited[:end].strip().rstrip(".,;:*—-").strip()
        if name and any(h.startswith(name) and not h[len(name):len(name) + 1].isalnum() for h in names):
            return True
    return False


def pointer_problems(repo):
    """Dead pointers check-ruleset.sh does not read: numbered sections and `Final gate, step N` in every plugin,
    named `file.md § Section` pointers in every plugin but agent-hub (the script owns those)."""
    plugins = Path(repo) / "plugins"
    core = plugins / "agent-hub"
    docs = sorted(plugins.rglob("*.md"))
    text = {d: d.read_text(encoding="utf-8", errors="replace") for d in docs}
    gates = text.get(core / "refs" / "gates.md", "")
    final_gate = re.search(r"(?ms)^## Final gate\b.*?(?=^## |\Z)", gates)
    out = []
    for doc in docs:
        plugin = plugins / doc.relative_to(plugins).parts[0]
        for number, line in _owned_lines(text[doc]):
            where = "%s:%d" % (doc.relative_to(repo).as_posix(), number)
            for m in GATE_STEP_POINTER.finditer(line):
                if not (final_gate and re.search(r"(?m)^%s\. " % m.group(1), final_gate.group(0))):
                    out.append("%s -> refs/gates.md § Final gate has no step %s" % (where, m.group(1)))
            for m in SECTION_POINTER.finditer(line):
                ref, cited = m.group(1), line[m.end():].split("§")[0].replace("**", "").strip()
                if not cited or (plugin == core and not cited[0].isdigit()):
                    continue
                target = next((p for p in (plugin / ref, core / ref, doc.parent / ref) if p.is_file()), None)
                if target is None:
                    same = [d for d in docs if d.name == Path(ref).name]
                    target = same[0] if len(same) == 1 else None
                if target is None:
                    continue  # a product-repo file or CLAUDE.md, not a file of this package
                headings = [h.replace("**", "") for h in
                            re.findall(r"(?m)^#{1,6}[ \t]+(.+?)[ \t]*$", target.read_text(encoding="utf-8", errors="replace"))]
                if not _has_section(headings, cited):
                    out.append("%s -> %s has no section %s" % (where, ref, cited[:48]))
    return out


def version_problems(repo):
    """Every plugin.json carries the version of the newest dated CHANGELOG.md entry; an `## Unreleased` section is not one."""
    repo = Path(repo)
    log = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    entry = re.search(r"(?m)^## (\d+\.\d+\.\d+) - \d{4}-\d{2}-\d{2}[ \t]*$", log)
    if not entry:
        return ["CHANGELOG.md has no `## X.Y.Z - YYYY-MM-DD` entry"]
    out = []
    for path in sorted(repo.glob("plugins/*/.claude-plugin/plugin.json")):
        version = json.loads(path.read_text(encoding="utf-8")).get("version")
        if version != entry.group(1):
            out.append("%s is %s; the newest CHANGELOG.md entry is %s" % (path.relative_to(repo).as_posix(), version, entry.group(1)))
    return out


def main(argv):
    if argv[:1] == ["installed"]:
        return _installed(argv[1:])
    if argv[:1] == ["plan-render"]:
        return _plan_render(argv[1:])
    if argv[:1] == ["plan"]:
        rc = _plan_exec(argv[1:])
        if rc is not None:
            return rc
        argv = [a for a in argv if a != "--exec-only"]
    if not argv or argv[0] in ("-h", "--help") or argv[0] not in ("ruleset", "plan", "layers"):
        print(__doc__.strip(), file=sys.stderr if argv and argv[0] not in ("-h", "--help") else sys.stdout)
        return 2 if not argv or argv[0] not in ("-h", "--help") else 0
    if argv[0] == "layers":
        return subprocess.run([sys.executable, str(REPO / "tools" / "layers_check.py")] + argv[1:]).returncode
    env = dict(os.environ, PYTHONPATH=str(PLUGIN / "lib") + os.pathsep + os.environ.get("PYTHONPATH", ""))
    if argv[0] == "ruleset":
        cmd = ["bash", str(REPO / "tools" / "check-ruleset.sh")] + argv[1:]
    else:
        cmd = [sys.executable, str(PLUGIN / "scripts" / "plan-check.py")] + argv[1:]
    rc = subprocess.run(cmd, env=env).returncode
    if argv == ["ruleset"]:  # a custom plugin root names one tree; the pointers span all of them
        dead = pointer_problems(REPO)
        for line in dead:
            print("FAIL pointer " + line)
        versions = version_problems(REPO)
        for line in versions:
            print("FAIL version " + line)
        rc = rc or int(bool(dead or versions))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
