#!/usr/bin/env python3
"""ledger-record: write one review-and-test pass into errors.yaml from the agents' returned JSON.

usage: ledger-record.py --errors FILE --round N --input RETURN.json [--input ...]
                        [--source review-test] [--failure-docs DIR] [--close-resolved]
       ledger-record.py --self-test

Each --input holds one reviewer or test return: the JSON object, with or without the header line before it.
The script appends round N to FILE (created with `meta.error_loop_count: 0` when absent): one entry per finding
and per failed case, its text verbatim, its severity mapped (blocking, warning, suggestion become critical, major,
minor; a failed planned case is major unless test tagged it), and every minor entry also listed under
`analysis.deferred_errors[]`. Earlier rounds keep every byte, with one exception: with --close-resolved, on a pass
that is not red, each earlier open entry named in a fix entry's `resolves[]` gains `closed_in: N`.
stdout: one JSON line {"round", "verdict", "critical", "major", "minor", "entry_ids", "closed"}; status on stderr.
`analysis` of a red round and `meta` stay with brainstorm mode=error-batch.

Exit 0 round written (any verdict) · 2 usage error or an unreadable input · 3 FILE has a shape this script does
not append to (round N already there, or `errors:` is not the last top-level key). Nothing is written on 2 or 3.
"""
import argparse
import json
import os
import re
import sys
import tempfile

SEVERITY = {'blocking': 'critical', 'warning': 'major', 'suggestion': 'minor',
            'critical': 'critical', 'major': 'major', 'minor': 'minor'}
CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x85  ]')
NEW_FILE = 'meta:\n  error_loop_count: 0\nerrors:\n'
MINOR_REASON = 'minor: filed by agent-hub ledger, not fixed in this run'


class Shape(Exception):
    """The errors file cannot take an appended round."""


def quoted(value):
    """A JSON string is a valid YAML double-quoted scalar."""
    return json.dumps(CONTROL.sub(' ', str(value)), ensure_ascii=False)


def load_return(path):
    raw = open(path, encoding='utf-8').read()
    start = raw.find('{')
    if start < 0:
        raise ValueError(f'{path}: no JSON object')
    obj, _ = json.JSONDecoder().raw_decode(raw[start:])
    if not isinstance(obj, dict):
        raise ValueError(f'{path}: the return is not a JSON object')
    return obj


def entries_of(ret, docs_dir):
    """[(source, evidence, severity, location, text)] for one reviewer or test return."""
    out = []
    if 'verdict' in ret or 'review_file' in ret:
        source = 'reviewer-' + str(ret.get('mode') or 'task')
        evidence = ret.get('review_file') or ''
        for f in ret.get('findings') or []:
            lines = [str(f.get('description') or '').strip('\n')]
            lines += [f'{k}: {f[k]}' for k in ('location', 'rule', 'recommendation', 'confidence', 'repro') if f.get(k)]
            out.append((source, evidence, SEVERITY.get(f.get('severity'), 'major'), f.get('location') or '', '\n'.join(lines)))
        for line in ret.get('minor') or []:
            out.append((source, evidence, 'minor', str(line).split(' — ')[0].strip(), str(line)))
        return out
    flows = {f.get('test_case_id'): f for f in ret.get('flow_results') or []}

    def doc_or(case_id, fallback):
        path = os.path.join(docs_dir, f'{case_id}.md') if docs_dir else ''
        return (path, open(path, encoding='utf-8').read()) if path and os.path.isfile(path) else ('', fallback)

    for case_id in ret.get('failed_test_case_ids') or []:
        flow = flows.get(case_id) or {'test_case_id': case_id}
        evidence, text = doc_or(case_id, json.dumps(flow, ensure_ascii=False))
        out.append(('test', evidence, SEVERITY.get(flow.get('severity'), 'major'), str(case_id), text))
    for case in ret.get('exploratory_cases') or []:
        if case.get('status') == 'fail':
            evidence, text = doc_or(case.get('id'), f"{case.get('id')}: {case.get('oracle')}")
            out.append(('test-explore', evidence, SEVERITY.get(case.get('severity'), 'major'), str(case.get('id')), text))
    for finding in ret.get('fidelity_findings') or []:
        out.append(('test', finding.get('source_ref') or '', 'major', str(finding.get('screen') or ''), json.dumps(finding, ensure_ascii=False)))
    return out


def literal(text, indent):
    """` |2-` block scalar holding text verbatim (line ends normalised, control characters dropped)."""
    text = CONTROL.sub('', text.replace('\r\n', '\n').replace('\r', '\n')).strip('\n')
    if not text.strip():
        return ' ""'
    pad = ' ' * indent
    return ' |2-\n' + '\n'.join(pad + line if line else '' for line in text.split('\n'))


def render_round(number, source, verdict, entries, base):
    b = ' ' * base
    out = [f'{b}- round: {number}', f'{b}  round_source: {source}', f'{b}  verdict: {verdict}',
           f'{b}  entries:' + ('' if entries else ' []')]
    deferred = []
    for entry_id, (src, evidence, severity, location, text) in entries:
        out += [f'{b}    - id: {entry_id}', f'{b}      source: {src}', f'{b}      evidence: {quoted(evidence)}',
                f'{b}      severity: {severity}', f'{b}      text:' + literal(text, base + 8)]
        if severity == 'minor':
            deferred.append(f'{b}      - {{id: {quoted(entry_id)}, severity: minor, source: {quoted(src)}, '
                            f'location: {quoted(location)}, reason: {quoted(MINOR_REASON)}, round: {number}}}')
    out += [f'{b}  analysis:', f'{b}    groups: []', f'{b}    fix_list: []',
            f'{b}    deferred_errors:' + ('' if deferred else ' []'), *deferred, f'{b}  user_decisions: []']
    return '\n'.join(out) + '\n'


def read_existing(path, number):
    """(text ending in a newline, indent of `- round:`); raises Shape when a round cannot be appended."""
    if not os.path.exists(path):
        return NEW_FILE, 2
    text = open(path, encoding='utf-8').read()
    tops = re.findall(r'(?m)^([A-Za-z_][\w-]*):', text)
    head = re.search(r'(?m)^errors:[ \t]*(\[\s*\])?[ \t]*$', text)
    if not tops or tops[-1] != 'errors' or not head:
        raise Shape('`errors:` is not the last top-level key')
    if head.group(1):
        text = text[:head.start()] + 'errors:\n' + text[head.end():].lstrip('\n')
    first = re.search(r'(?m)^( *)- round:', text[head.start():])
    base = len(first.group(1)) if first else 2
    if re.search(rf'(?m)^ {{{base}}}- round: {number}[ \t]*$', text):
        raise Shape(f'round {number} is already recorded')
    return (text if text.endswith('\n') else text + '\n'), base


def close_resolved(text, number):
    """Add `closed_in: number` to each open entry an earlier fix entry resolves. Returns (text, closed ids)."""
    lines = text.split('\n')
    resolved = set()
    for m in re.finditer(r'resolves:[ \t]*\[([^\]]*)\]', text):
        resolved |= {x.strip().strip('"\'') for x in m.group(1).split(',') if x.strip()}
    for i, line in enumerate(lines):
        if re.match(r'^\s*(?:- )?resolves:\s*$', line):
            j = i + 1
            while j < len(lines) and (item := re.match(r'^\s*-\s+["\']?(E\d+-\d+)["\']?\s*$', lines[j])):
                resolved.add(item.group(1))
                j += 1
    out, closed = [], []
    for i, line in enumerate(lines):
        out.append(line)
        m = re.match(r'^( *)- id: ["\']?(E\d+-\d+)["\']?\s*(#.*)?$', line)
        if not m or m.group(2) not in resolved:
            continue
        key = m.group(1) + '  '
        j, has = i + 1, False
        while j < len(lines) and (lines[j].startswith(key) or not lines[j].strip()):
            has = has or lines[j].startswith(key + 'closed_in:')
            j += 1
        if not has:
            out.append(f'{key}closed_in: {number}')
            closed.append(m.group(2))
    return '\n'.join(out), closed


def write_atomic(path, text):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.ledger-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def record(errors_path, number, inputs, source='review-test', docs_dir=None, close=False):
    found = [e for path in inputs for e in entries_of(load_return(path), docs_dir)]
    entries = [(f'E{number}-{i}', e) for i, e in enumerate(found, 1)]
    count = {s: sum(1 for _, e in entries if e[2] == s) for s in ('critical', 'major', 'minor')}
    verdict = 'red' if count['critical'] or count['major'] else 'yellow' if count['minor'] else 'green'
    text, base = read_existing(errors_path, number)
    closed = []
    if close and verdict != 'red':
        text, closed = close_resolved(text, number)
    write_atomic(errors_path, text + render_round(number, source, verdict, entries, base))
    return {'round': number, 'verdict': verdict, **count, 'entry_ids': [i for i, _ in entries], 'closed': closed}


def self_test():
    with tempfile.TemporaryDirectory() as d:
        def put(name, obj, header=''):
            path = os.path.join(d, name)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(header + json.dumps(obj, ensure_ascii=False))
            return path
        finding = 'path check: uses `startswith`  # not canonical\n  indented "quoted" line\n\nlast: line'
        review = put('review.json', {'mode': 'independent', 'verdict': 'blocking', 'review_file': 'review.md ## Round 1',
                                     'findings': [{'severity': 'blocking', 'description': finding, 'location': 'src/a.rs:10'}],
                                     'minor': ['src/b.rs:2 — unused import — delete it']}, '[reviewer · model: opus]\n')
        test = put('test.json', {'gate': 'RED', 'failed_test_case_ids': ['TC-1-2'],
                                 'flow_results': [{'test_case_id': 'TC-1-2', 'failed_stage': 'submit', 'severity': 'major'}]})
        errors = os.path.join(d, 'plan', 'errors.yaml')
        first = record(errors, 1, [review, test])
        assert (first['verdict'], first['critical'], first['major'], first['minor']) == ('red', 1, 1, 1), first
        body = open(errors, encoding='utf-8').read()
        assert body.startswith(NEW_FILE) and '          path check: uses `startswith`  # not canonical\n' in body, body
        assert body.count('- {id: "E1-2", severity: minor') == 1, body
        fixed = body.replace('    fix_list: []', '    fix_list:\n      - {id: FX-1-1, resolves: [E1-1, E1-3]}', 1)
        with open(errors, 'w', encoding='utf-8') as f:
            f.write(fixed)
        clean = put('clean.json', {'mode': 'independent', 'verdict': 'pass', 'review_file': 'review.md ## Round 2', 'findings': []})
        second = record(errors, 2, [clean], close=True)
        assert (second['verdict'], second['closed']) == ('green', ['E1-1', 'E1-3']), second
        after = open(errors, encoding='utf-8').read()
        assert after.replace('        closed_in: 2\n', '').startswith(fixed) and after.count('closed_in: 2') == 2, after
        try:
            record(errors, 2, [clean])
        except Shape:
            pass
        else:
            raise AssertionError('a repeated round must be refused')
        assert open(errors, encoding='utf-8').read() == after
    print('ledger-record self-test: ok', file=sys.stderr)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--errors')
    ap.add_argument('--round', type=int)
    ap.add_argument('--input', action='append', default=[])
    ap.add_argument('--source', default='review-test')
    ap.add_argument('--failure-docs')
    ap.add_argument('--close-resolved', action='store_true')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.errors or a.round is None or a.round < 1 or not a.input:
        ap.error('--errors, --round (1 or more) and at least one --input are required')
    try:
        result = record(a.errors, a.round, a.input, a.source, a.failure_docs, a.close_resolved)
    except Shape as e:
        print(f'ledger-record: {a.errors}: {e}', file=sys.stderr)
        return 3
    except (OSError, ValueError) as e:
        print(f'ledger-record: {e}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
