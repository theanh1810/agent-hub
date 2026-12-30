#!/usr/bin/env python3
"""feature: one record per feature, from the confirmed done items to the close.

usage: feature.py confirm DOCS_DIR                   print the done items, milestones and waivers with the code the user confirms
       feature.py check DOCS_DIR [--stage ready|closed]   one `FAIL <id> <reason>` line per gap; exit 0 only when none
       feature.py link DOCS_DIR [--lane L] [--repo R --branch B --pr N --commit SHA] [--cases|--tests|--review PATH] [--dev PATH]
                  [--handover REPO=SHA] [--asked ID=WORDS] [--waive ID=REASON] [--absorbed-by SLUG]
       feature.py status [ROOT]                      one line per feature that is not closed
       feature.py close DOCS_DIR                     check the closed stage, then print the closing code; the user's message closes
  DOCS_DIR  `<workspace root>/docs/ba/<slug>`. The record is `.agent-hub/docs/<slug>/feature.yaml`; a waiver there is
            `waivers[] {what: <id>, reason}` and counts only after the user confirmed a text that shows it.
The confirmations are written by hooks/env_approve.py from the user's own message, under `<config dir>/agent-hub/confirm/`."""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # python3 -I leaves the script folder off sys.path
import _paths
import docs_check as C
import docs_manifest as M
import project_registry as R
sys.path.append(str(Path(__file__).resolve().parent.parent / 'hooks'))
from docs_gate import CHECKED, LANES   # docs_gate imports this module only inside its functions

if _paths.lib_path().is_dir():
    sys.path.insert(0, str(_paths.lib_path()))
import yaml

PHRASES = {'done': 'ch\u1ed1t done', 'close': 'ch\u1ed1t \u0111\u00f3ng'}   # what the user types before the code
MILESTONES = ('merged', 'tried-on-dev')
EVIDENCE = ('cases', 'tests', 'review')
WHEN_THEN = re.compile(r'\bkhi\b[\s\S]+\bth\u00ec\b', re.I)
VAGUE = re.compile(r'(?<!\w)(nhanh|\u0111\u1eb9p|\u1ed5n|m\u01b0\u1ee3t|t\u1ed1t)(?!\w)', re.I)
MEASURED = re.compile(r'\d|["\u201c\u201d\']|v\u00ed d\u1ee5', re.I)   # a number or a named example
SHA = re.compile(r'\b[0-9a-f]{7,40}\b')
DATE = re.compile(r'\d{4}-\d{2}-\d{2}')


def nfc(value):
    return unicodedata.normalize('NFC', str(value or '')).strip()


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()


def ai_folder(root, slug):
    return Path(root) / '.agent-hub' / 'docs' / slug


def docs_dir_of(root, slug):
    return Path(root) / 'docs' / 'ba' / slug


def rows(data, key):
    """-> the dicts of a list under key"""
    value = (data or {}).get(key)
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def mapping(data, key):
    value = (data or {}).get(key)
    return value if isinstance(value, dict) else {}


def load_record(root, slug):
    """-> feature.yaml as a dict, {} when absent; ValueError when it cannot be read, so it is never replaced blind"""
    path = ai_folder(root, slug) / 'feature.yaml'
    if not path.is_file():
        return {}
    data = C.read_yaml(path)
    if data is None:
        raise ValueError(f'{path}: cannot be read as a YAML mapping, fix it first')
    return data


def save_record(root, slug, record):
    path = ai_folder(root, slug) / 'feature.yaml'
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name('.feature.yaml.tmp')
    temp.write_text(yaml.safe_dump(record, sort_keys=False, allow_unicode=True), encoding='utf-8')
    os.replace(temp, path)


def waivers(record):
    """-> {what: reason} of the waivers that have both"""
    return {nfc(w.get('what')): nfc(w.get('reason')) for w in rows(record, 'waivers') if nfc(w.get('what')) and nfc(w.get('reason'))}


# ---- done items and the user's confirmation --------------------------------

def done_items(root, slug):
    """-> (live acceptance items, live requirement ids) of yeu-cau.yaml"""
    data = C.read_yaml(ai_folder(root, slug) / 'yeu-cau.yaml') or {}
    live = lambda key: [r for r in rows(data, key) if not C.is_dropped(r)]
    items = [{'id': nfc(a.get('id')), 'text': nfc(a.get('text')), 'how': nfc(a.get('how')),
              'covers': [nfc(c) for c in a.get('covers') or []]} for a in live('acceptance')]
    return items, [nfc(r.get('id')) for r in live('requirements')]


def clarity(items, requirements):
    """-> (failures, warnings) of the done items; meaning is judged by a person, never here"""
    if not items:
        return ['yeu-cau.yaml has no acceptance item'], []
    failures, warnings = [], []
    for item in items:
        name = item['id']
        if not item['covers']:
            failures.append(f'{name} has no covers')
        if not item['how']:
            failures.append(f'{name} has no how (the way it is verified)')
        if not WHEN_THEN.search(item['text']):
            failures.append(f'{name} is not in the "Khi ... th\u00ec ..." form')
        vague = VAGUE.search(item['text'])
        if vague and not MEASURED.search(item['text']):
            warnings.append(f'WARN {name} says "{vague.group(1)}" with no number or named example')
    covered = {c for item in items for c in item['covers']}
    failures += [f'{r} is covered by no acceptance item' for r in requirements if r not in covered]
    return failures, warnings


def shown(root, slug, kind):
    """-> what the user confirms: the done items, milestones and waivers; at close also what the record proves"""
    record = load_record(root, slug)
    data = {'items': done_items(root, slug)[0], 'lane': record.get('lane'), 'milestones': list(MILESTONES), 'waivers': waivers(record)}
    if kind == 'close':
        data['record'] = {k: record.get(k) for k in ('lane', 'code', 'evidence', 'milestones', 'handover_covers', 'absorbed_by')}
    return data


def confirm_folder():
    return _paths.config_dir() / 'agent-hub' / 'confirm'


def confirmation_path(root, slug, kind):
    key = hashlib.sha256(f'{R.real(str(root))}\0{slug}'.encode('utf-8')).hexdigest()[:32]
    return confirm_folder() / kind / f'{key}.json'


def confirmation(root, slug, kind):
    return R.read_json(confirmation_path(root, slug, kind))


def offer(root, slug, kind):
    """-> the code of the present text, remembered so the hook can find the docs set the user means"""
    code = digest(shown(root, slug, kind))[:8]
    R.write_json(confirm_folder() / 'pending' / f'{kind}-{code}.json', {'root': str(root), 'slug': slug})
    return code


def confirmed_by_user(kind, code):
    """Called only from the hook on the user's own message -> the text shown to the user, None for a code nobody asked for.
    The code is computed again from the files, so a change after it was printed confirms nothing"""
    pending = R.read_json(confirm_folder() / 'pending' / f'{kind}-{code}.json')
    if not pending:
        return None
    root, slug = pending['root'], pending['slug']
    data = shown(root, slug, kind)
    full = digest(data)
    verb = 'confirm' if kind == 'done' else 'close'
    again = f'Nothing was confirmed for {slug}: %s. Run `agent-hub feature {verb} {docs_dir_of(root, slug)}` again.'
    if full[:8] != code:
        return again % 'it changed since that code'
    if kind == 'close':
        gaps = problems(root, slug, 'closed')
        if gaps:
            return again % ('; '.join(gaps[:6]))
    R.write_json(confirmation_path(root, slug, kind),
                 {'digest': full, 'lane': data['lane'], 'waivers': data['waivers'], 'date': datetime.date.today().isoformat(), 'root': root, 'slug': slug})
    if kind == 'done':
        return f'Done items of {slug} confirmed ({len(data["items"])} items).'
    record = load_record(root, slug)
    record['closed'] = datetime.date.today().isoformat()
    save_record(root, slug, record)
    return f'Feature {slug} closed.'


def exempt_lane(root, slug):
    """-> True when the recorded lane needs no feature check; a lane changed after the user confirmed the done items does not"""
    lane = load_record(root, slug).get('lane')
    if lane not in LANES or lane in CHECKED:
        return False
    stored = confirmation(root, slug, 'done')
    return not stored or stored.get('lane') == lane


def gate_from(root):
    """-> `feature_gate_from` of the project as a date, None when absent, malformed or in the future"""
    try:
        since = datetime.date.fromisoformat(str((R.read_project(root) or {}).get('feature_gate_from')))
    except ValueError:
        return None
    return since if since <= datetime.date.today() else None


def legacy(root, slug):
    """-> True for a set started before the gate date"""
    since = gate_from(root)
    history = M.load(root, slug)['docs'].get('yeu-cau', {}).get('history') or []
    return bool(since and history and str(history[0].get('date')) < since.isoformat())


def done_problem(root, slug):
    """-> why implement may not start on this set, None when the done items are confirmed as they stand"""
    if legacy(root, slug):
        return None
    how = (f'run `agent-hub feature confirm {docs_dir_of(root, slug)}`, show the user its text, and wait for the user to type '
           f'`{PHRASES["done"]} <code>` as the whole message')
    failures = clarity(*done_items(root, slug))[0]
    if failures:
        return f'the done items of {slug} are not clear ({"; ".join(failures[:6])}); fix them, then {how}'
    stored = confirmation(root, slug, 'done')
    if not stored:
        return f'the done items of {slug} are not confirmed; {how}'
    if stored.get('digest') != digest(shown(root, slug, 'done')):
        return f'the done items, milestones or waivers of {slug} changed since the user confirmed them; {how}'
    return None


# ---- git -------------------------------------------------------------------

def git(repo, *args):
    """-> the output of `git -C repo ...`, None when it fails"""
    try:
        done = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def project_repos(root):
    """-> {name: (path, base branch or None)} of the project, else the root itself"""
    listed = (R.read_project(root) or {}).get('repos')
    if not isinstance(listed, dict):
        return {'.': (str(root), None)}
    return {name: (repo['path'], repo.get('base_branch')) for name, repo in listed.items()
            if isinstance(repo, dict) and isinstance(repo.get('path'), str)}


def repo_of(root, name):
    """-> (path, base branch) of a code[] repo: a project repo name, else a folder"""
    path, base = project_repos(root).get(name) or (os.path.join(str(root), str(name or '.')), None)
    if not base:
        head = git(path, 'symbolic-ref', '--short', 'refs/remotes/origin/HEAD')
        base = head.split('/', 1)[1] if head else 'main'
    return path, base


def contains(repo, commit, tip):
    """-> True when commit is tip or one of its ancestors"""
    return bool(commit) and git(repo, 'merge-base', '--is-ancestor', str(commit), str(tip)) is not None


def on_base(root, entry):
    path, base = repo_of(root, entry.get('repo'))
    return contains(path, entry.get('merge_commit'), f'origin/{base}')


def merged(root, slug, record):
    """-> True when a recorded commit or a `Refs: <slug>` commit is on a base branch; False only says it is not known"""
    if any(on_base(root, entry) for entry in rows(record, 'code')):
        return True
    refs = r'^Refs: %s( */.*)?$' % re.sub(r'([.^$*+?()\[\]{}|\\])', r'\\\1', slug)   # `Refs: <slug>`, alone or before ` / <task ids>`
    for name in project_repos(root):
        path, base = repo_of(root, name)
        if git(path, 'log', f'origin/{base}', '-n1', '--format=%H', '-E', f'--grep={refs}'):
            return True
    return False


def change_date(change):
    """-> the ISO date a change started: its first commit, else `created:` of its .openspec.yaml; None when neither shows it"""
    dates = git(change, 'log', '--format=%as', '--', '.')
    if dates:
        return dates.split()[-1]
    meta = Path(change) / '.openspec.yaml'
    created = str(((C.read_yaml(meta) if meta.is_file() else None) or {}).get('created'))
    return created if DATE.fullmatch(created) else None


def gate_side(root, change):
    """-> 'before' or 'after' the gate date of the project, None when the gate date or the change date is not known"""
    since = gate_from(root)
    started = change_date(change) if since and change else None
    if not started:
        return None
    return 'before' if started < since.isoformat() else 'after'


# ---- checks ----------------------------------------------------------------

def filled(root, value):
    path = Path(root) / str(value or '')
    return bool(value) and path.is_file() and path.stat().st_size > 0


def batch_closed(root, record):
    """-> True when every recorded commit lies under a closed review batch"""
    import batch
    code = rows(record, 'code')
    for entry in code:
        path = repo_of(root, entry.get('repo'))[0]
        try:
            points = batch.closed_points(path)
        except batch.BatchError:
            return False
        if not any(contains(path, entry.get('merge_commit'), point) for point in points):
            return False
    return bool(code)


def change_of(root, slug):
    """-> the openspec change folder of the slug, live or archived, under the root or one of its repos"""
    for base in (str(root), *(path for path, _ in project_repos(root).values())):
        found = C.find_source(base, f'openspec/changes/{slug}/tasks.md')
        if found:
            return found.parent
    return None


def stamp_problem(change):
    spec = importlib.util.spec_from_file_location('plan_check', Path(__file__).resolve().parent / 'plan-check.py')
    plan_check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plan_check)
    return next((detail for number, passed, detail in plan_check.run_checks(change, stamped=True) if number == 4 and not passed), None)


def deferred_ids(node):
    """-> the id (or text) of every entry of every `deferred_errors` list of an errors.yaml"""
    if isinstance(node, list):
        return [i for child in node for i in deferred_ids(child)]
    if not isinstance(node, dict):
        return []
    own = node.get('deferred_errors')
    found = [str(e.get('id') or '') if isinstance(e, dict) else str(e) for e in own] if isinstance(own, list) else []
    return found + [i for key, child in node.items() if key != 'deferred_errors' for i in deferred_ids(child)]


def l3_problems(change, waived, stage):
    """-> [(id, reason)] of the change folder of an L3 feature"""
    if change is None:
        return [('change', 'no openspec change folder carries this slug')]
    out = []
    boxes = C.open_tasks(change / 'tasks.md')
    if boxes:
        out.append(('tasks', f'{len(boxes)} open box(es) without (partial: <note>): {"; ".join(boxes[:3])}'))
    archived = change.parent.name == 'archive'
    stamp = None if archived else stamp_problem(change)   # an archived change was judged before its archive
    if stamp:
        out.append(('stamp', stamp))
    if 'cases' not in waived and not filled(change, 'cases.md'):
        out.append(('cases', f'{change / "cases.md"} is missing or empty'))
    if stage == 'closed':
        if not archived:
            out.append(('archive', f'{change} is not archived'))
        errors = change / 'errors.yaml'
        ids = deferred_ids(C.read_yaml(errors)) if errors.is_file() else []
        backlog = change.parents[2 if not archived else 3] / 'docs' / 'deferred-backlog.md'
        text = backlog.read_text(encoding='utf-8') if backlog.is_file() else None
        lost = [i for i in ids if text is None or i not in text]
        if lost:
            out.append(('backlog', f'{backlog} lacks the deferred entries: {", ".join(lost[:6]) or "no id"}'))
    return out


def tried_problem(root, record):
    """-> why the dev milestone is not proven, None when a dated result file names a commit holding each merged change"""
    evidence = next((m.get('evidence') for m in rows(record, 'milestones') if m.get('id') == 'tried-on-dev'), None)
    if not filled(root, evidence):
        return 'no dev result file is recorded (feature link --dev <file>)'
    text = (Path(root) / evidence).read_text(encoding='utf-8', errors='replace')
    if not (DATE.search(text) or DATE.search(str(evidence))):
        return f'{evidence} has no date'
    tried = SHA.findall(text)
    for entry in rows(record, 'code'):
        path = repo_of(root, entry.get('repo'))[0]
        if not any(contains(path, entry.get('merge_commit'), sha) for sha in tried):
            return f'{evidence} names no tried commit of {entry.get("repo")} that holds {entry.get("merge_commit")}'
    return None


def closed_problems(root, slug, record, waived):
    """-> [(id, reason)] of what close asks beyond ready"""
    out = []
    code = rows(record, 'code')
    if 'merged' not in waived:
        unmerged = [f'{e.get("repo")} {e.get("merge_commit")}' for e in code if not on_base(root, e)]
        if unmerged or not code:
            out.append(('merged', f'not on the base branch: {", ".join(unmerged)}' if unmerged else 'no commit is recorded'))
    if 'tried-on-dev' not in waived:
        why = tried_problem(root, record)
        if why:
            out.append(('tried-on-dev', why))
    if 'handover' not in waived:
        covers = mapping(record, 'handover_covers')
        behind = [str(e.get('repo')) for e in code
                  if not contains(repo_of(root, e.get('repo'))[0], e.get('merge_commit'), covers.get(e.get('repo')))]
        if behind:
            out.append(('handover', f'handover_covers does not hold the merged commit of {", ".join(behind)}'))
    if not legacy(root, slug):
        stored = confirmation(root, slug, 'done')
        if not stored or stored.get('digest') != digest(shown(root, slug, 'done')):
            out.append(('confirm', 'the user has not confirmed the done items as they stand (feature confirm)'))
    return out


def problems(root, slug, stage='ready', change=None, leaving=False):
    """-> the `FAIL <id> <reason>` lines of a feature at a stage; empty means it passes. The closing message is not judged here.
    `change` names the openspec change folder of the checkout at hand; without it, the one under the root or its repos.
    Evidence `batch` needs every recorded commit under a closed batch; an L2 run is judged ready before its change commit, so
    there it passes until the work is `leaving` for the base branch"""
    record = load_record(root, slug)
    waived = waivers(record)
    lane = record.get('lane')
    change = (Path(change) if change else change_of(root, slug)) if lane == 'L3' else None
    documents = (R.read_project(root) or {}).get('docs') != 'off'
    lines, found = [], []
    if not lane:
        found.append(('lane', 'no lane is recorded (feature link --lane <lane>)'))
    elif lane not in LANES:
        found.append(('lane', f'unknown lane {lane} (allowed: {", ".join(LANES)})'))
    confirmed_lane = (confirmation(root, slug, 'done') or {}).get('lane') if stage == 'ready' else None
    if confirmed_lane and confirmed_lane != lane:
        found.append(('lane', f'the user confirmed lane {confirmed_lane}, the record says {lane} (feature confirm)'))
    if documents:
        lines = C.check_docs(root, slug, 'end', str(change) if change else None)
        if lane == 'L3' and 'ke-hoach' not in M.load(root, slug)['docs'] and not any('ke-hoach' in line for line in lines):
            found.append(('D1', 'ke-hoach: it was never built'))
        for name in EVIDENCE:
            value = mapping(record, 'evidence').get(name)
            if name in waived or (name == 'cases' and lane == 'L3') or filled(root, value):
                continue
            pending = lane == 'L2' and stage == 'ready' and not leaving
            if value == 'batch' and (pending or batch_closed(root, record)):
                continue
            found.append((name, f'evidence.{name} of feature.yaml names no file with content ({value or "not recorded"})'))
    if lane == 'L3':
        found += l3_problems(change, waived, stage)
    if stage == 'closed':
        found += closed_problems(root, slug, record, waived)
    elif waived:   # at close the closing message shows them; before it, only an earlier confirmation makes them count
        confirmed = [(confirmation(root, slug, kind) or {}).get('waivers') or {} for kind in PHRASES]
        if not any(waived.items() <= seen.items() for seen in confirmed):
            found.append(('waivers', 'the user has not confirmed: %s (feature confirm)' % ', '.join(sorted(waived))))
    return lines + [f'FAIL {i} {why}' for i, why in found]


def ready_lines(root, slug, change=None, leaving=False):
    """-> the FAIL lines that hold a set back from its archive or the base branch. An exempt lane has none; a legacy set, or a
    change older than the gate date, is asked for its documents of stage end only"""
    if exempt_lane(root, slug):
        return []
    change = change or change_of(root, slug)
    change = str(change) if change else None
    lines = C.check_docs(root, slug, 'end', change)
    if not (legacy(root, slug) or gate_side(root, change) == 'before'):
        lines += problems(root, slug, change=change, leaving=leaving)
    return list(dict.fromkeys(lines))


def status_lines(root):
    """-> one line per feature of the workspace that is not closed by the user's message"""
    out = []
    base = Path(root) / '.agent-hub' / 'docs'
    for folder in sorted(base.iterdir()) if base.is_dir() else []:
        slug = folder.name
        if not any((folder / name).is_file() for name in ('yeu-cau.yaml', 'feature.yaml')):
            continue
        try:
            record = load_record(root, slug)
            if record.get('closed') and confirmation(root, slug, 'close'):
                continue
            is_merged = merged(root, slug, record)
            line = f'{slug}: {"merged" if is_merged else "merge unknown"}'
            line += ', legacy' if legacy(root, slug) else ''
            line += f', absorbed by {record["absorbed_by"]}' if record.get('absorbed_by') else ''
            if is_merged:
                missing = dict.fromkeys(gap.split()[1] for gap in problems(root, slug, 'closed'))
                line += f'; missing: {", ".join(missing) or "the closing message"}'
        except Exception as err:   # one broken set must not hide the others
            line = f'{slug}: cannot be read ({err})'
        out.append(line)
    return out


# ---- commands --------------------------------------------------------------

def text_of(data):
    """-> the lines of what is confirmed"""
    lines = []
    for item in data['items']:
        lines.append(f'{item["id"]} [{", ".join(item["covers"])}] {item["text"]}')
        lines.append(f'    how: {item["how"]}')
    lines.append(f'Lane: {data["lane"] or "not recorded"}')
    lines.append('Milestones: ' + ', '.join(data['milestones']))
    lines += [f'Waived: {what} ({reason})' for what, reason in data['waivers'].items()] or ['Waived: nothing']
    return lines


def cmd_confirm(root, slug, args, out):
    failures, warnings = clarity(*done_items(root, slug))
    for line in [f'FAIL items {f}' for f in failures] + warnings:
        out(line)
    if failures:
        return 1
    for line in text_of(shown(root, slug, 'done')):
        out(line)
    out(f'To confirm, the user types as the whole message: {PHRASES["done"]} {offer(root, slug, "done")}')
    return 0


def cmd_check(root, slug, args, out):
    failures = problems(root, slug, args.stage)
    for line in failures or [f'PASS feature {slug} stage {args.stage}']:
        out(line)
    return 1 if failures else 0


def cmd_close(root, slug, args, out):
    failures = problems(root, slug, 'closed')
    for line in failures:
        out(line)
    if failures:
        return 1
    data = shown(root, slug, 'close')
    for line in text_of(data):
        out(line)
    for key, value in data['record'].items():
        if value:
            out(f'{key}: {json.dumps(value, ensure_ascii=False, default=str)}')
    out(f'To close, the user types as the whole message: {PHRASES["close"]} {offer(root, slug, "close")}')
    return 0


def pair(text):
    key, sep, value = text.partition('=')
    if not sep or not key.strip() or not value.strip():
        raise argparse.ArgumentTypeError(f'expected KEY=VALUE: {text}')
    return key.strip(), value.strip()


def upsert(record, key, new, same):
    """replaces the row of record[key] that matches `same`, else appends new"""
    kept = rows(record, key)
    found = next((row for row in kept if all(row.get(k) == new.get(k) for k in same)), None)
    if found is None:
        kept.append(new)
    else:
        found.update(new)
    record[key] = kept


def cmd_link(root, slug, args, out):
    record = load_record(root, slug)
    if args.lane:
        record['lane'] = args.lane
    code = {'repo': args.repo, 'branch': args.branch, 'pr': args.pr, 'merge_commit': args.commit}
    if args.branch or args.pr or args.commit:
        if not args.repo:
            raise ValueError('--branch, --pr and --commit need --repo')
        upsert(record, 'code', {k: v for k, v in code.items() if v}, ('repo', 'branch') if args.branch else ('repo',))
    for name in EVIDENCE:
        if getattr(args, name):
            record['evidence'] = {**mapping(record, 'evidence'), name: getattr(args, name)}
    if args.dev:
        upsert(record, 'milestones', {'id': 'tried-on-dev', 'evidence': args.dev}, ('id',))
    for repo, commit in args.handover:
        record['handover_covers'] = {**mapping(record, 'handover_covers'), repo: commit}
    for item, words in args.asked:
        upsert(record, 'asked', {'id': item, 'words': words}, ('id',))
    for what, reason in args.waive:
        upsert(record, 'waivers', {'what': what, 'reason': reason}, ('what',))
    if args.absorbed_by:
        record['absorbed_by'] = args.absorbed_by
    save_record(root, slug, record)
    out(f'recorded in {ai_folder(root, slug) / "feature.yaml"}')
    return 0


def parser():
    ap = argparse.ArgumentParser(prog='agent-hub feature', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True, metavar='confirm|check|link|status|close')
    verbs = {name: sub.add_parser(name) for name in ('confirm', 'check', 'link', 'status', 'close')}
    for name, p in verbs.items():
        if name != 'status':
            p.add_argument('docs_dir')
    verbs['status'].add_argument('root', nargs='?')
    verbs['check'].add_argument('--stage', choices=('ready', 'closed'), default='ready')
    link = verbs['link']
    link.add_argument('--lane', choices=LANES)
    for flag in ('--repo', '--branch', '--pr', '--commit', '--dev', '--absorbed-by', *(f'--{n}' for n in EVIDENCE)):
        link.add_argument(flag)
    for flag in ('--handover', '--asked', '--waive'):
        link.add_argument(flag, type=pair, action='append', default=[])
    return ap


def main(argv=None, out=print):
    args = parser().parse_args(argv)
    try:
        if args.cmd == 'status':
            import plan_paths
            root = args.root or plan_paths.artifact_root(os.getcwd())
            for line in status_lines(root) or ['no open feature']:
                out(line)
            return 0
        root, slug = C.split_docs_dir(C.from_project_root(args.docs_dir))
        commands = {'confirm': cmd_confirm, 'check': cmd_check, 'link': cmd_link, 'close': cmd_close}
        return commands[args.cmd](root, slug, args, out)
    except Exception as err:   # a fault in a check refuses and says why, it never passes
        out(f'FAIL {type(err).__name__}: {err}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
