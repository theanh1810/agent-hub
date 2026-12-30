#!/usr/bin/env python3
"""docs_check: the docs gate checks D1-D10 and `clean` (refs/docs-catalogue.md, refs/artifact-layout.md).

usage: docs_check.py check DOCS_DIR --stage start|plan|pre-end|end [--plan-dir DIR]
       docs_check.py clean ROOT [--apply] [--whole-workspace]
  DOCS_DIR  the folder of one docs set, `<workspace root>/docs/ba/<slug>`; a relative one resolves from the project root; --plan-dir `openspec/changes/<id>` (L3) turns on D5 and H3
  check     one `FAIL <id> <reason>` line per failure; exit 0 only when none, 1 otherwise. Stages before `end` ask for each doc's
            source (yeu-cau.yaml, plan.vi.md for ke-hoach) or a sound built PDF; `end` asks for the PDFs, ke-hoach too when --plan-dir holds plan.vi.md
  clean     lists `WOULD REMOVE <path>` for each removable path and removes nothing; with --apply it removes exactly those.
            Removable are only the files the hub generated, by exact name: `.cm-tmp/docs-build-<slug>-<doc>/<doc>.html|pdf`
            and the manifest temp `.agent-hub/docs/<slug>/.docs-*.tmp`. Any other non-allowlisted file prints
            `KEEP unknown <path>` and stays: by default those of `.cm-tmp/docs-build-*`, `docs/ba/<managed slug>/` and
            `.agent-hub/docs/<slug>/`, with --whole-workspace those of the whole root. A git-tracked file prints
            `KEEP tracked <path>`, a docs/ba folder with no manifest `KEEP unmanaged <path>`, a git state that cannot be read
            `KEEP unknown` with nothing removed; a symlink to a folder, `.worktrees/` and `.git` are never entered."""
import argparse
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # python3 -I leaves the script folder off sys.path
import _paths
import docs_manifest as M
import plan_paths

if _paths.lib_path().is_dir():
    sys.path.insert(0, str(_paths.lib_path()))
import yaml

STAGES = ('start', 'plan', 'pre-end', 'end')
MAX_PDF_BYTES = 10 * 1024 * 1024
SOURCES = {'yeu-cau': 'yeu-cau.yaml', 'ban-giao': 'ban-giao.yaml'}
PDFS = {f'{d}.pdf' for d in M.DOCS}
AI_FILES = ('docs.yaml', 'feature.yaml', *SOURCES.values())   # what .agent-hub/docs/<slug>/ may hold
# the only names clean may remove: what docs_build writes in its work folder and docs_manifest.save's mkstemp file
GENERATED = re.compile(rf'\.cm-tmp/docs-build-[^/]+-({"|".join(M.DOCS)})/\1\.(html|pdf)|\.agent-hub/docs/[^/]+/\.docs-[a-z0-9_]{{8}}\.tmp')
REFS = Path(__file__).resolve().parents[1] / 'refs' / 'artifact-layout.md'
ALLOW_SECTIONS = ('Where writing is allowed', 'Parent project and worktrees')
DROPPED = '(b\u1ecf)'   # a dropped requirement or item keeps its row with this prefix
SKIP_DIRS = ('.git', '.worktrees', 'node_modules')
PROTECTED_NAMES = ('CLAUDE.md', 'AGENTS.md')   # a workspace root may carry these untracked: never listed
PROTECTED_PREFIXES = ('openspec/', 'docs/brainstorm/', '.claude/')   # the spec layer, the inbox row's extra files, local settings
OPEN_BOX = re.compile(r'^[ \t]*[-*] \[ \] .*$', re.M)
PARTIAL_MARK = re.compile(r'\(partial:\s*[^\s)][^)]*\)')   # an open box that may be archived; the note must say something


def split_docs_dir(docs_dir):
    """-> (workspace root, slug) of `<root>/docs/ba/<slug>`; ValueError for any other shape"""
    p = Path(os.path.abspath(docs_dir))
    if p.parent.name != 'ba' or p.parent.parent.name != 'docs':
        raise ValueError(f'not a docs folder (expected <root>/docs/ba/<slug>): {docs_dir}')
    return p.parents[2], p.name


def from_project_root(docs_dir):
    """-> docs_dir, a relative one joined to the project root of the current folder and not to the folder itself;
    ValueError in a repo nobody has given a place for documents"""
    if os.path.isabs(docs_dir):
        return docs_dir
    root = plan_paths.artifact_root(os.getcwd())
    if root == plan_paths.UNDECIDED:
        raise ValueError(f'no place for documents yet: {docs_dir} is relative and this repo is in no project; register it with '
                         '`agent-hub project add-repo`, keep its documents with `agent-hub project own`, or pass an absolute folder')
    return os.path.join(root, docs_dir)


def required_docs(root, stage, plan_dir):
    """-> the docs a stage must find"""
    if stage == 'end':
        planned = plan_dir and (Path(root) / plan_dir / 'plan.vi.md').is_file()
        return ['yeu-cau', 'ban-giao', *(['ke-hoach'] if planned else [])]
    if stage == 'plan' and plan_dir:
        return ['yeu-cau', 'ke-hoach']
    return ['yeu-cau']


def read_yaml(path):
    try:
        data = yaml.safe_load(Path(path).read_text(encoding='utf-8'))
    except (OSError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


def ids_of(data):
    """-> the R and A ids of a yeu-cau source"""
    out = [r.get('id') for r in (data.get('requirements') or []) if isinstance(r, dict)]
    out += [a.get('id') for a in (data.get('acceptance') or []) if isinstance(a, dict)]
    return [i for i in out if isinstance(i, str)]


def check_pdf(root, slug, doc, entry):
    """D1 and D2 of one doc -> list of (id, reason)"""
    rel = (entry or {}).get('file') or f'docs/ba/{slug}/{doc}.pdf'
    pdf = Path(root) / rel
    if not pdf.is_file():
        return [('D1', f'{doc}: {rel} is missing')]
    out = []
    size = pdf.stat().st_size
    if pdf.read_bytes()[:5] != b'%PDF-':
        out.append(('D1', f'{doc}: {rel} does not start with %PDF-'))
    if size > MAX_PDF_BYTES:
        out.append(('D1', f'{doc}: {rel} is {size} bytes, over {MAX_PDF_BYTES}'))
    if not entry or not entry.get('sha256'):
        out.append(('D2', f'{doc}: no manifest sha256 for {rel}'))
    elif M.sha256_file(pdf) != entry['sha256']:
        out.append(('D2', f'{doc}: {rel} differs from the manifest sha256 (stale or edited by hand; rebuild with agent-hub docs build)'))
    return out


def default_source(slug, doc, plan_dir):
    """-> where the source of a doc is when its manifest entry names none"""
    return f'{plan_dir}/plan.vi.md' if doc == 'ke-hoach' else f'.agent-hub/docs/{slug}/{doc}.yaml'


def find_source(root, rel):
    """-> the source file of a doc, also after `openspec archive` moved its change folder; None when there is none"""
    path = Path(root) / rel
    if path.is_file():
        return path
    change = path.parent
    if change.parent.name != 'changes':
        return None
    moved = re.compile(r'(\d{4}-\d{2}-\d{2}-)?' + re.escape(change.name))
    found = sorted(p / path.name for p in (change.parent / 'archive').glob('*') if moved.fullmatch(p.name) and (p / path.name).is_file())
    return found[-1] if found else None


def check_fresh(root, slug, doc, entry, plan_dir):
    """D8 of one built doc: its source is still what the PDF was built from -> list of (id, reason)"""
    history = (entry or {}).get('history')
    if not history:
        return []   # D3 reports it
    rel = entry.get('source') or default_source(slug, doc, plan_dir)
    source = find_source(root, rel)
    if source is None:
        return [('D8', f'{doc}: source {rel} is missing, so nothing says the PDF is current')]
    last = history[-1]
    if last.get('input_sha256'):
        current = M.sha256_file(source) == last['input_sha256']
    else:   # built before input_sha256 was stored: the same inputs with today's template
        current = M.build_sha(source, doc, entry.get('answers') or {}) == last.get('source_sha256')
    return [] if current else [('D8', f'{doc}: {rel} is not what the PDF was built from; rebuild with agent-hub docs build')]


def check_source(root, slug, doc, entry, plan_dir):
    """D1 of one doc before its PDF is due: its source is there, or its PDF is already built -> list of (id, reason)"""
    if not check_pdf(root, slug, doc, entry):
        return []
    rel = (entry or {}).get('source') or default_source(slug, doc, plan_dir)
    path = Path(root) / rel
    found = path.is_file() and path.stat().st_size if doc == 'ke-hoach' else read_yaml(path)
    return [] if found else [('D1', f'{doc}: source {rel} is missing, unreadable or empty')]


def open_tasks(tasks_md):
    """-> the open task boxes of a tasks.md that carry no `(partial: <note>)` mark"""
    text = Path(tasks_md).read_text(encoding='utf-8')
    return [line.strip() for line in OPEN_BOX.findall(text) if not PARTIAL_MARK.search(line)]


def check_history(slug, doc, entry):
    """D3 of one doc -> list of (id, reason)"""
    history = (entry or {}).get('history')
    if not isinstance(history, list) or not history:
        return [('D3', f'{doc}: history is empty (docs/ba/{slug}/{doc}.pdf has no manifest entry or no versions)')]
    out, versions = [], []
    for h in history:
        if not isinstance(h, dict) or not isinstance(h.get('version'), int):
            return [('D3', f'{doc}: a history row has no integer version')]
        versions.append(h['version'])
        if not str(h.get('note') or '').strip():
            out.append(('D3', f'{doc}: version {h["version"]} has an empty note'))
    if any(b <= a for a, b in zip(versions, versions[1:])):
        out.append(('D3', f'{doc}: history versions do not strictly increase: {versions}'))
    if versions[-1] != entry.get('version'):
        out.append(('D3', f'{doc}: last history version {versions[-1]} is not version {entry.get("version")}'))
    dates = [str(h.get('date')) for h in history]
    if any(b < a for a, b in zip(dates, dates[1:])):
        out.append(('D3', f'{doc}: history dates decrease: {dates}'))
    return out


def check_answers(doc, entry, yc_entry):
    """D4 of one H2 or H3 -> list of (id, reason)"""
    if not yc_entry:
        return []
    answered = ((entry or {}).get('answers') or {}).get('yeu-cau')
    if not M.still_answers(yc_entry, answered):
        return [('D4', f'{doc} answers yeu-cau version {answered}, yeu-cau is at version {yc_entry.get("version")}')]
    return []


def check_design(root, plan_dir, yc_entry):
    """D5 -> list of (id, reason); the version is compared once yeu-cau has one"""
    data = read_yaml(Path(root) / plan_dir / 'design.yaml')
    if data is None:
        return [('D5', f'{plan_dir}/design.yaml is missing or unreadable')]
    if yc_entry and not M.still_answers(yc_entry, data.get('requirements_doc_version')):
        return [('D5', f'design.yaml requirements_doc_version {data.get("requirements_doc_version")} is not yeu-cau version {yc_entry.get("version")}')]
    return []


def check_rows(root, docs):
    """D6 -> list of (id, reason): every R and A id of yeu-cau has a row in ban-giao"""
    yc = read_yaml(Path(root) / ((docs.get('yeu-cau') or {}).get('source') or ''))
    bg = read_yaml(Path(root) / ((docs.get('ban-giao') or {}).get('source') or ''))
    if yc is None or bg is None:
        return [('D6', 'yeu-cau or ban-giao source is missing or unreadable')]
    rows = {i.get('id') for i in (bg.get('items') or []) if isinstance(i, dict)}
    missing = [i for i in ids_of(yc) if i not in rows]
    return [('D6', f'ban-giao has no row for {", ".join(missing)}')] if missing else []


def is_dropped(row):
    """-> True for a requirement or item that was dropped: its row stays with this prefix"""
    return unicodedata.normalize('NFC', str(row.get('text') or '')).strip().startswith(DROPPED)


def check_status(root, slug, docs):
    """D9 -> list of (id, reason): each R and A row of ban-giao is done with a note, or feature.yaml waives it with a reason"""
    yc = read_yaml(Path(root) / ((docs.get('yeu-cau') or {}).get('source') or ''))
    bg = read_yaml(Path(root) / ((docs.get('ban-giao') or {}).get('source') or ''))
    if yc is None or bg is None:
        return []   # D6 reports it
    waivers = (read_yaml(Path(root) / '.agent-hub' / 'docs' / slug / 'feature.yaml') or {}).get('waivers')
    waived = {w.get('what') for w in (waivers if isinstance(waivers, list) else [])
              if isinstance(w, dict) and str(w.get('reason') or '').strip()}
    dropped = {r.get('id') for key in ('requirements', 'acceptance') for r in yc.get(key) or [] if isinstance(r, dict) and is_dropped(r)}
    wanted = set(ids_of(yc)) - waived - dropped
    bad = [i['id'] for i in (bg.get('items') or []) if isinstance(i, dict) and i.get('id') in wanted
           and (i.get('status') != 'done' or not str(i.get('note') or '').strip())]
    return [('D9', f'ban-giao rows not done with a note and not waived: {", ".join(bad)}')] if bad else []


def other_sets(root, slug):
    """-> the folders under or above root that hold a set of this slug, besides root's own two"""
    root = Path(os.path.abspath(root))
    own = (root / '.agent-hub' / 'docs' / slug, root / 'docs' / 'ba' / slug)
    found = [p / '.agent-hub' / 'docs' / slug for p in root.parents]
    shown = []
    for base, dirs, _ in os.walk(root):
        # a linked worktree (`.git` is a file) and the scratch folders hold copies, not sets
        dirs[:] = sorted(d for d in dirs if d not in (*SKIP_DIRS, '.cm-tmp') and not os.path.isfile(os.path.join(base, d, '.git')))
        found.append(Path(base) / '.agent-hub' / 'docs' / slug)
        shown.append(Path(base) / 'docs' / 'ba' / slug)
    found = [p for p in found if any((p / name).is_file() for name in AI_FILES)]
    found += [p for p in shown if any((p / name).is_file() for name in PDFS)]
    return [p for p in found if p not in own]


def check_single(root, slug):
    """D10 -> list of (id, reason): a duplicate, nested or misplaced set"""
    own = Path(os.path.abspath(root)) / '.agent-hub' / 'docs' / slug
    return [('D10', f'{slug} has another set at {p} beside {own}') for p in other_sets(root, slug)]


def check_allowlist(root, slug):
    """D7 -> list of (id, reason)"""
    root, out = Path(root), []
    shown = root / 'docs' / 'ba' / slug
    if shown.is_dir():
        out += [('D7', f'docs/ba/{slug}/{p.name} is not a catalogue PDF') for p in sorted(shown.iterdir())
                if not p.name.startswith('.') and p.name not in PDFS]
    ai = root / '.agent-hub' / 'docs' / slug
    if ai.is_dir():
        out += [('D7', f'.agent-hub/docs/{slug}/{p.name} is not the manifest, the feature record or a source')
                for p in sorted(ai.iterdir())
                if not p.name.startswith('.') and p.name not in AI_FILES]
    # the exact folders docs_build makes: a `docs-build-{slug}-*` glob would also take the build of slug `{slug}-x`
    out += [('D7', f'.cm-tmp/docs-build-{slug}-{doc} is a leftover of a docs build')
            for doc in M.DOCS if (root / '.cm-tmp' / f'docs-build-{slug}-{doc}').exists()]
    return out


def check_docs(root, slug, stage, plan_dir=None):
    """-> the list of `FAIL <id> <reason>` lines of a stage; empty means the stage passes"""
    docs = M.load(root, slug)['docs']
    needed = required_docs(root, stage, plan_dir)
    found = []
    for doc in needed:
        found += (check_pdf(root, slug, doc, docs.get(doc)) if stage == 'end'
                  else check_source(root, slug, doc, docs.get(doc), plan_dir))
    for doc in M.DOCS:
        if doc in docs or (stage == 'end' and doc in needed):
            found += check_history(slug, doc, docs.get(doc))
    if stage in ('plan', 'end'):
        for doc in ('ke-hoach', 'ban-giao'):
            if (stage == 'end' and (doc in needed or doc in docs)) or (doc in needed and doc in docs):
                found += check_answers(doc, docs.get(doc), docs.get('yeu-cau'))
    if stage == 'plan' and plan_dir:
        found += check_design(root, plan_dir, docs.get('yeu-cau'))
    if stage == 'end':
        found += check_rows(root, docs)
        found += check_status(root, slug, docs)
        found += check_single(root, slug)
        for doc in M.DOCS:
            if doc in docs:
                found += check_fresh(root, slug, doc, docs[doc], plan_dir)
    found += check_allowlist(root, slug)
    return [f'FAIL {i} {r}' for i, r in found]


# ---- clean ----------------------------------------------------------------

def table_paths(text, section):
    """-> the first backticked item of each row of the table in a `## section` of artifact-layout.md"""
    m = re.search(r'^## ' + re.escape(section) + r'\n(.*?)(?=^## |\Z)', text, re.M | re.S)
    out = []
    for line in (m.group(1) if m else '').splitlines():
        cells = line.split('|')
        item = re.search(r'`([^`]+)`', cells[1]) if line.startswith('|') and len(cells) > 2 else None
        if item:
            out.append(item.group(1))
    return out


def pattern(path):
    """-> compiled regex of one allowlist path; `{x}` and `<x>` match one segment, a trailing `/` a whole subtree"""
    parts = re.split(r'(\{[^}]*\}|<[^>]*>)', path)
    body = ''.join('[^/]+' if p.startswith(('{', '<')) else re.escape(p) for p in parts)
    return re.compile(body.rstrip('/') + '/.*' if path.endswith('/') else body)


def allowlist(refs=REFS):
    """-> compiled patterns of both tables; rows rooted in `~`, a sub-repo or a plan folder are not workspace paths"""
    text = Path(refs).read_text(encoding='utf-8')
    return [pattern(path) for section in ALLOW_SECTIONS for path in table_paths(text, section)
            if not path.startswith(('~', '<Claude', '{sub_repo}', '{plan_dir}'))]


def classify(rel, patterns, managed):
    """-> 'ok', 'unmanaged', 'remove' (generated by the hub) or 'unknown' for a workspace-relative file path"""
    parts = rel.split('/')
    if GENERATED.fullmatch(rel):
        return 'remove'
    if rel.startswith('.cm-tmp/docs-build-'):
        return 'unknown'
    if rel.startswith(PROTECTED_PREFIXES) or parts[-1] in PROTECTED_NAMES or parts[0].startswith('.git'):
        return 'ok'
    if parts[:2] == ['docs', 'ba'] and len(parts) > 3:
        if parts[2] not in managed:
            return 'unmanaged'
        return 'ok' if len(parts) == 4 and parts[3] in PDFS else 'unknown'
    if parts[:2] == ['.agent-hub', 'docs'] and len(parts) > 3:
        return 'ok' if len(parts) == 4 and parts[3] in AI_FILES else 'unknown'
    return 'ok' if any(p.fullmatch(rel) for p in patterns) else 'unknown'


def git_run(root, *args):
    """-> the finished `git -C root ...` process; RuntimeError when git cannot be run"""
    try:
        return subprocess.run(['git', '-C', str(root), *args], capture_output=True, timeout=60, env={**os.environ, 'LC_ALL': 'C'})
    except (OSError, subprocess.SubprocessError) as e:
        raise RuntimeError(f'git cannot be run: {e}')


def in_git(root):
    """-> True when root is inside a git work tree, False when it is in none; RuntimeError when git cannot say (the caller deletes nothing)"""
    top = git_run(root, 'rev-parse', '--show-toplevel')
    if top.returncode == 0:
        return True
    if b'not a git repository' in top.stderr:
        return False
    raise RuntimeError('git rev-parse failed: ' + top.stderr.decode(errors='replace').strip())


def _fold(path):
    return unicodedata.normalize('NFC', path).casefold()


def _config_true(root, key):
    """-> True when the git setting is on or cannot be read (a doubt), False when it is off or unset"""
    r = git_run(root, 'config', '--type=bool', '--get', key)
    if r.returncode == 1 and not r.stderr.strip():
        return False
    return r.stdout.strip() != b'false'


def tracked_index(root):
    """-> (paths, skip_pathspec) built from ONE `git ls-files -z`, or None when git cannot list (every file is then kept).
    paths holds each index path raw and in its NFC+casefold form. skip_pathspec is True only when core.ignorecase and
    core.precomposeunicode are both off or unset: then git matches names byte for byte, so a name absent from paths is
    truly untracked and the per-file pathspec check is a wasted spawn; with either on, git matches loosely and we keep asking"""
    r = git_run(root, 'ls-files', '-z')
    if r.returncode != 0:
        return None
    paths = set()
    for raw in r.stdout.split(b'\0'):
        if raw:
            p = raw.decode('utf-8', 'surrogateescape')
            paths.update((p, _fold(p)))
    return paths, not (_config_true(root, 'core.ignorecase') or _config_true(root, 'core.precomposeunicode'))


def is_tracked(root, rel, index):
    """-> False only when the path is truly untracked; True on a match or on any doubt or git error (keep).
    First the once-built set (raw, then NFC+casefold, so a decomposed index entry or a case-only rename is found);
    on a miss the git pathspec check, unless the set says git matches byte for byte (see tracked_index)"""
    if index is None:
        return True
    paths, skip_pathspec = index
    if rel in paths or _fold(rel) in paths:
        return True
    if skip_pathspec:
        return False
    r = git_run(root, 'ls-files', '--error-unmatch', '-z', '--', ':(icase,literal)' + rel)
    return not (r.returncode != 0 and b'did not match any file' in r.stderr)


def in_artefact_area(rel):
    """-> True for a path under the folders the docs flow writes: a build temp, a docs/ba set, an AI set"""
    parts = rel.split('/')
    return rel.startswith('.cm-tmp/docs-build-') or (parts[:2] in (['docs', 'ba'], ['.agent-hub', 'docs']) and len(parts) > 3)


def walk(root):
    """yields the relative path of each file outside a repo, `.git`, `.worktrees` and any symlinked folder"""
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not os.path.islink(os.path.join(base, d))
                         and not os.path.exists(os.path.join(base, d, '.git')))
        rel_base = os.path.relpath(base, root)
        for f in sorted(files):
            yield (f if rel_base == '.' else f'{rel_base}/{f}').replace(os.sep, '/')


def clean(root, apply=False, refs=REFS, out=print, whole_workspace=False):
    """lists, and with apply removes, the untracked files the hub generated; -> the list of removable relative paths.
    Every other leftover is only listed: by default those of the artefact area, with whole_workspace (the explicit
    `--whole-workspace`) those of the whole root. A tracked file is never removed; when git cannot say, nothing is"""
    root = Path(root)
    patterns = allowlist(refs)
    try:
        git_tree = in_git(root)
    except RuntimeError as e:
        out(f'KEEP unknown {root} ({e})')
        return []
    guarded = not whole_workspace
    ba = root / 'docs' / 'ba'
    managed = {p.name for p in ba.iterdir() if p.is_dir() and (root / '.agent-hub' / 'docs' / p.name / 'docs.yaml').is_file()} if ba.is_dir() else set()
    removable, unmanaged = [], set()
    index = tracked_index(root) if git_tree else None
    for rel in walk(root):
        verdict = classify(rel, patterns, managed)
        if verdict == 'unmanaged':
            folder = '/'.join(rel.split('/')[:3])
            if folder not in unmanaged:
                unmanaged.add(folder)
                out(f'KEEP unmanaged {folder}')
        elif verdict in ('remove', 'unknown'):
            if not (not guarded or in_artefact_area(rel)):
                continue
            if git_tree and is_tracked(root, rel, index):
                out(f'KEEP tracked {rel}')
            elif verdict == 'unknown':
                out(f'KEEP unknown {rel}')
            else:
                removable.append(rel)
    for rel in removable:
        if not apply:
            out(f'WOULD REMOVE {rel}')
            continue
        os.remove(root / rel)
        out(f'REMOVED {rel}')
        parent = (root / rel).parent
        while parent != root and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
    return removable


def main(argv=None):
    ap = argparse.ArgumentParser(prog='docs_check.py', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check')
    c.add_argument('docs_dir')
    c.add_argument('--stage', required=True, choices=STAGES)
    c.add_argument('--plan-dir')
    k = sub.add_parser('clean')
    k.add_argument('root')
    k.add_argument('--apply', action='store_true')
    k.add_argument('--whole-workspace', action='store_true')
    args = ap.parse_args(argv)
    if args.cmd == 'clean':
        if not Path(args.root).is_dir():
            print(f'FAIL not a folder: {args.root}', file=sys.stderr)
            return 2
        try:
            clean(args.root, args.apply, whole_workspace=args.whole_workspace)
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            print(f'FAIL {e}', file=sys.stderr)
            return 1
        return 0
    try:
        root, slug = split_docs_dir(from_project_root(args.docs_dir))
    except ValueError as e:
        print(f'FAIL {e}', file=sys.stderr)
        return 2
    failures = check_docs(root, slug, args.stage, args.plan_dir)
    for line in failures:
        print(line)
    if not failures:
        print(f'PASS docs {slug} stage {args.stage}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
