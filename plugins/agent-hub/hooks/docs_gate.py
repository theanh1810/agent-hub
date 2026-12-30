#!/usr/bin/env python3
"""PreToolUse hook: the docs gate (refs/docs-catalogue.md § Lanes and steps).

Agent spawns it reads: `agent-hub:brainstorm` (docs check stage start), `agent-hub:implement` (stage plan; stage end with
`after_approve: true`) and `agent-hub-ba:ba-user` with `mode: end` (stage pre-end). Bash: `openspec archive <id>` (refused while
openspec/changes/<id>/tasks.md has an open box with no `(partial: <note>)` mark; then refused until the set is ready: stage end
plus `feature check --stage ready`, as for `after_approve: true`; a set whose lane needs no feature check (`feature.exempt_lane`)
passes. With no docs set (manifest or yeu-cau.yaml) it is refused only where feature records judge the repo and the change is
dated (first commit, else `.openspec.yaml` `created:`) on or after `feature_gate_from`; otherwise it warns.A fault in the check denies and says why). Every archive of the call is checked, in the folder `cd` leaves it in (a call that starts
with `cd $(git rev-parse --show-toplevel)` runs at the top of the checkout of cwd); one whose folder the text does not show is
refused. The `docs` key of a registered project's project.json: `required` (default, also for any other value) checks every stage, `end-only` only stage end, `off` none (open task boxes are refused all the same). Brief lines: `lane:`, `docs_dir:`, `plan_dir:`, `mode:`,
`after_approve:`, `hotfix:` (one `key: value` per line, as hooks/route_guard.py; bold, backticked and JSON forms are read too).
In a registered project a relative `docs_dir` and the archive's docs folder sit under the project folder only; a set of the same name in
one of its repos is named, not used. Elsewhere they sit under the nearest folder, from cwd up to plan_paths.artifact_root(cwd), that holds
their .agent-hub/docs/<slug>/docs.yaml or yeu-cau.yaml, else under artifact_root. A repo nobody has given a place for documents is refused with the
commands that decide it, unless an absolute `docs_dir` passes. A relative `plan_dir` resolves from artifact_root, else from the folder
holding docs_dir. `openspec archive` from a repo with no place for documents is allowed with a warning.

Every such brief carries a `lane:` line (L0, L1, L2-direct, L2, L-cfg, L3, L-inv, L-ops, hotfix, tweak or spike); a missing or unknown value is
denied. L0, L1, L2-direct, L-inv, L-ops, hotfix, tweak, spike and `hotfix: true` skip the docs check. L2, L-cfg and L3 run `docs_check.check_docs`
in-process and deny with its FAIL lines. An implement spawn of those lanes is also denied until the user confirmed the done items
of the set as they stand (scripts/feature.py `done_problem`), with `docs: end-only` too and not with `off` or `after_approve`;
a fault in that check denies and says why. Unparsable input, an unreadable manifest or any other internal error exits 0 with
no output.
"""
import json
import os
import re
import shlex
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from _common import read_stdin_json, utf8_stdio  # noqa: E402

LANES = ("L0", "L1", "L2-direct", "L2", "L-cfg", "L3", "L-inv", "L-ops", "hotfix", "tweak", "spike")
CHECKED = ("L2", "L-cfg", "L3")
ARCHIVE = re.compile(r"(?:^|[;&|(]\s*|\s)openspec\s+archive\b([^;&|\n]*)")
CD_TOPLEVEL = re.compile(r"""\s*cd[ \t]+("?)\$\([ \t]*git[ \t]+rev-parse[ \t]+--show-toplevel[ \t]*\)\1(?=[ \t]*(?:&&|;|\n))""")
GATED = {"agent-hub:brainstorm": "start", "agent-hub:implement": "plan", "agent-hub-ba:ba-user": "pre-end"}


def line_value(prompt, key):
    mark = r"""[*`"']*"""
    pattern = r"(?m)^[ \t]*" + mark + re.escape(key) + mark + r""":[ \t*`"']*([^\s*`"']+)"""
    m = re.search(pattern, prompt)
    return m.group(1).rstrip(",") if m else None


def deny(why):
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": "agent-hub docs gate: " + why}}, ensure_ascii=False)


def workspace(cwd):
    import plan_paths
    return plan_paths.artifact_root(cwd)


def docs_setting(cwd):
    """-> "off", "end-only" or "required": the docs key of the project.json of the project that holds cwd"""
    import project_registry
    parent = project_registry.project_for(cwd)
    value = (project_registry.read_project(parent) or {}).get("docs") if parent else None
    return value if value in ("off", "end-only") else "required"


def has_set(docs_dir):
    """-> True when the docs folder has its manifest or its requirements source; ValueError for any other shape than <root>/docs/ba/<slug>"""
    import docs_check
    base, slug = docs_check.split_docs_dir(docs_dir)
    ai = base / ".agent-hub" / "docs" / slug
    return (ai / "docs.yaml").is_file() or (ai / "yeu-cau.yaml").is_file()


def nearest_docs(cwd, root, docs_dir):
    """-> docs_dir under the nearest folder from cwd up to root that holds its set, else under root"""
    import project_registry
    start, stop = Path(project_registry.real(cwd)), Path(project_registry.real(root))
    chain = [start, *start.parents]
    for folder in chain[:chain.index(stop)] if stop in chain else [start]:
        candidate = os.path.join(folder, docs_dir)
        if has_set(candidate):
            return candidate
    return os.path.join(root, docs_dir)


def stray_sets(cwd, hub, docs_dir):
    """-> the folders of this docs set that have documents outside the project folder: in one of its repos, or from cwd up to the
    top of its checkout (a worktree)"""
    import docs_check
    import project_registry
    chosen, slug = docs_check.split_docs_dir(os.path.join(hub, docs_dir))
    here = project_registry.real(cwd)
    checkout = project_registry.git_folders(here)
    top = checkout[0] if checkout else here
    folders = [str(f) for f in (Path(here), *Path(here).parents) if project_registry.inside(str(f), top)]
    folders += [repo for parent, repo in project_registry.registered_repos() if project_registry.real(parent) == project_registry.real(hub)]
    skip = {project_registry.real(hub), project_registry.real(chosen)}
    found = [os.path.join(f, "docs", "ba", slug) for f in dict.fromkeys(folders) if project_registry.real(f) not in skip]
    return [f for f in found if has_set(f)]


def place_docs(cwd, root, docs_dir):
    """-> (the docs folder to check, a note naming the stray sets of a registered project, or "")"""
    import project_registry
    if project_registry.project_for(cwd) is None:
        return (docs_dir if os.path.isabs(docs_dir) else nearest_docs(cwd, root, docs_dir)), ""
    chosen = os.path.join(root, docs_dir)
    strays = stray_sets(cwd, root, chosen)
    note = "stray docs set not used (documents of this project live in %s): %s" % (root, ", ".join(strays)) if strays else ""
    return chosen, note


def undecided_repo(cwd):
    """-> (top folder of the checkout, the deny text naming the commands that give this repo a place for documents)"""
    import project_registry
    folders = project_registry.git_folders(cwd)
    repo = project_registry.main_checkout(folders)
    return folders[0], (
        "no place for documents yet: %s is in no project. Ask the user once, then run either "
        "`agent-hub project add-repo <name> --repo %s` (`agent-hub project init` for a new project) or `agent-hub project own %s` "
        "(the repo keeps its documents); the answer is remembered" % (repo, repo, repo))


def run_check(root, docs_dir, stage, plan_dir):
    """-> a deny reason, or None when the docs stage passes"""
    import docs_check
    base, slug = docs_check.split_docs_dir(docs_dir if os.path.isabs(docs_dir) else os.path.join(root, docs_dir))
    failures = docs_check.check_docs(base, slug, stage, plan_dir)
    if failures:
        searched = os.path.join(str(base), "docs", "ba", slug)
        return "docs stage %s failed for %s (searched %s): %s" % (stage, slug, searched, "; ".join(failures[:6]))
    return None


def ready_problem(docs_dir, change):
    """-> why the set is not ready (documents of stage end, then its feature record), None when it is or its lane is exempt.
    `change` is the openspec change folder at hand. A fault in this check refuses too"""
    try:
        import docs_check
        import feature
        base, slug = docs_check.split_docs_dir(docs_dir)
        lines = feature.ready_lines(base, slug, change if change and os.path.isdir(change) else None)
    except Exception as exc:
        return "the ready check failed: %s: %s" % (type(exc).__name__, exc)
    if not lines:
        return None
    searched = os.path.join(str(base), "docs", "ba", slug)
    return "docs stage end failed for %s (searched %s): %s" % (slug, searched, "; ".join(lines[:8]))


def done_items_problem(root, docs_dir):
    """-> why implement may not start: the done items are unclear, unconfirmed or changed. A fault in this check refuses too"""
    try:
        import docs_check
        import feature
        return feature.done_problem(*docs_check.split_docs_dir(os.path.join(root, docs_dir)))
    except Exception as exc:
        return "the done items check failed: %s: %s" % (type(exc).__name__, exc)


def resolve_plan_dir(plan_dir, root, docs_dir):
    """-> the absolute plan folder: under the session's workspace, else under the workspace that holds docs_dir"""
    own = os.path.join(root, plan_dir)
    if os.path.isdir(own):
        return own
    beside_docs = os.path.join(root, docs_dir, os.pardir, os.pardir, os.pardir, plan_dir)
    return os.path.normpath(beside_docs) if os.path.isdir(beside_docs) else own


def decide_agent(ti, cwd):
    """-> the deny reason of a spawn, else None"""
    return check_agent(ti, cwd)[0]


def check_agent(ti, cwd):
    """-> (the deny reason or None, a note for a spawn that passes)"""
    sub = ti.get("subagent_type")
    stage = GATED.get(sub)
    prompt = ti.get("prompt") if isinstance(ti.get("prompt"), str) else ""
    if stage is None or (sub == "agent-hub-ba:ba-user" and line_value(prompt, "mode") != "end"):
        return None, ""
    lane = line_value(prompt, "lane")
    if lane is None:
        return "brief has no lane: line (every brainstorm/implement/ba-user end brief declares its lane)", ""
    if lane not in LANES:
        return "unknown lane '%s' (allowed: %s)" % (lane, ", ".join(LANES)), ""
    if lane not in CHECKED or (line_value(prompt, "hotfix") or "").lower() == "true":
        return None, ""
    if sub == "agent-hub:implement" and (line_value(prompt, "after_approve") or "").lower() == "true":
        stage = "end"
    setting = docs_setting(cwd)
    documents_due = setting == "required" or (setting == "end-only" and stage == "end")
    done_items_due = setting != "off" and sub == "agent-hub:implement" and stage == "plan"
    if not (documents_due or done_items_due):
        return None, ""
    docs_dir = line_value(prompt, "docs_dir")
    if docs_dir is None:
        return "lane %s requires docs but the brief has no docs_dir: line (docs/ba/{slug})" % lane, ""
    plan_dir = line_value(prompt, "plan_dir") if documents_due and stage in ("plan", "end") else None
    if documents_due and stage == "plan" and lane == "L3" and plan_dir is None:
        return "lane L3 at stage plan requires the plan_dir: line (openspec/changes/{id}); its ke-hoach is required", ""
    try:
        root, ask = workspace(cwd), ""
        import plan_paths
        if root == plan_paths.UNDECIDED:
            root, ask = undecided_repo(cwd)
            if not os.path.isabs(docs_dir):
                return ask, ""
        docs_dir, note = place_docs(cwd, root, docs_dir)
        if plan_dir:
            plan_dir = resolve_plan_dir(plan_dir, root, docs_dir)
        why = None
        if documents_due and stage == "end":
            why = ready_problem(os.path.join(root, docs_dir), plan_dir)
        elif documents_due:
            why = run_check(root, docs_dir, stage, plan_dir)
        if not why and done_items_due:
            why = done_items_problem(root, docs_dir)
        if why:
            return "; ".join(part for part in (why, ask, note) if part), ""
        return None, note
    except ValueError as exc:
        return str(exc), ""


def warn(text):
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "agent-hub docs gate: " + text}},
                      ensure_ascii=False)


def change_folder(cwd, root, change):
    """-> openspec/changes/<change> of the nearest folder from cwd upwards, else of root; None when there is none"""
    import plan_paths
    import project_registry
    start = Path(project_registry.real(cwd))
    folders = [start, *start.parents] + ([] if root == plan_paths.UNDECIDED else [Path(root)])
    return next((f / "openspec" / "changes" / change for f in folders if (f / "openspec" / "changes" / change).is_dir()), None)


def missing_set(cwd, docs_dir, change_id, change):
    """-> (the deny reason or None, a warning or None) of an archive whose change has no docs set. An exempt lane passes. Only a
    change known to be of the gate date or later, in a workspace with feature records, is denied; any other warns"""
    try:
        import docs_check
        import feature
        import git_guard
        base, slug = docs_check.split_docs_dir(docs_dir)
        if feature.exempt_lane(base, slug):
            return None, None
        gated = git_guard.docs_root(cwd) is not None and feature.gate_side(base, change) == "after"
    except Exception as exc:
        return "the ready check failed: %s: %s" % (type(exc).__name__, exc), None
    why = "%s has no docs set: no manifest at %s" % (change_id, base / ".agent-hub" / "docs" / slug / "docs.yaml")
    if gated:
        return why + (", so it cannot be archived. Write its documents first, or record a lane that needs none: "
                      "`agent-hub feature link %s --lane <lane>`" % docs_dir), None
    return None, why


def check_archive(change_id, cwd):
    """-> (the deny reason or None, a warning or None) of one `openspec archive` run in cwd"""
    root = workspace(cwd)
    import docs_check
    import plan_paths
    change = change_folder(cwd, root, change_id)
    if change and (change / "tasks.md").is_file():
        boxes = docs_check.open_tasks(change / "tasks.md")
        if boxes:
            return ("%s has %d open task box(es): %s. Finish and tick them, or add (partial: <note>) to each line"
                    % (change / "tasks.md", len(boxes), "; ".join(boxes[:6]))), None
    if docs_setting(cwd) == "off":
        return None, None
    if root == plan_paths.UNDECIDED:
        return None, "docs end check skipped for %s: %s" % (change_id, undecided_repo(cwd)[1])
    docs_dir, note = place_docs(cwd, root, os.path.join("docs", "ba", change_id))
    if has_set(docs_dir):
        why, warning = ready_problem(docs_dir, str(change) if change else None), None
    else:
        why, warning = missing_set(cwd, docs_dir, change_id, str(change) if change else None)
    if why:
        return "; ".join(part for part in (why, note) if part), None
    return None, "; ".join(part for part in (warning, note) if part) or None


def archive_ids(words):
    """-> the change ids of the `openspec archive` one command runs: named in its own words, or in the string it hands to a
    shell with -c. Quoted text that only mentions the command is one word, so it does not count."""
    import git_guard
    for i, word in enumerate(words):
        if words[i:i + 2] == ["openspec", "archive"]:
            return [a for a in git_guard.without_redirects(words[i + 2:]) if not a.startswith("-")]
        if os.path.basename(word) in git_guard.SHELLS:
            k = next((k for k in range(i + 1, len(words)) if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", words[k])), None)
            m = ARCHIVE.search(words[k + 1]) if k is not None and k + 1 < len(words) else None
            if m:
                return [t.strip("\"'") for t in m.group(1).split() if not t.startswith("-")]
    return []


def with_toplevel(command, cwd):
    """-> the command with a leading `cd $(git rev-parse --show-toplevel)` written out. Only as the first command: nothing
    before it can have changed the folder, GIT_DIR or what `git` means."""
    import project_registry
    start = CD_TOPLEVEL.match(command)
    checkout = project_registry.git_folders(cwd) if start else None
    if not checkout or (not start.group(1) and re.search(r"[\s*?\[]", checkout[0])):   # unquoted, the shell would split it
        return command
    return "cd " + shlex.quote(checkout[0]) + command[start.end():]


def decide_bash(command, cwd):
    """-> the hook output for the `openspec archive` commands of a Bash call, each judged in the folder it runs in: the first
    deny, else the joined warnings, or None"""
    command = command.replace("\\\n", "")
    if "openspec" not in command or "archive" not in command:
        return None
    import commit_tests_guard
    import git_guard
    folder, outer, warnings = cwd, [], []
    for text, writes in commit_tests_guard.commands(with_toplevel(command, cwd)):
        if writes is None:   # a `cd` inside a subshell ends with it
            if text == "(":
                outer.append(folder)
            elif outer:
                folder = outer.pop()
            continue
        try:
            words = shlex.split(text)
        except ValueError:
            words = text.split()
        words = words[git_guard.program_index(words):]
        if words[:1] and words[0] in ("cd", "pushd", "popd"):
            where = [a for a in git_guard.without_redirects(words[1:]) if a == "-" or not a.startswith("-")]
            folder = git_guard.joined(folder, where[0] if where else "~") if words[0] != "popd" and where[:1] != ["-"] else None
            continue
        ids = archive_ids(words)
        if not ids:
            continue
        if folder is None:
            return deny("cannot tell which folder `openspec archive %s` runs in; write the path out" % ids[0])
        why, warning = check_archive(ids[0], folder)
        if why:
            return deny(why)
        if warning:
            warnings.append(warning)
    return warn("; ".join(warnings)) if warnings else None


def main():
    utf8_stdio()
    try:
        data = read_stdin_json()
        ti = data.get("tool_input")
        if not isinstance(ti, dict):
            return 0
        cwd = data.get("cwd") or os.getcwd()
        tool = data.get("tool_name")
        if tool == "Agent":
            why, note = check_agent(ti, cwd)
            out = deny(why) if why else warn(note) if note else None
        elif tool == "Bash" and isinstance(ti.get("command"), str):
            out = decide_bash(ti["command"], cwd)
        else:
            return 0
        if out:
            sys.stdout.write(out + "\n")
    except Exception:  # a fault here must never block or change a tool call
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
