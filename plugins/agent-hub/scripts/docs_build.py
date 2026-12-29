#!/usr/bin/env python3
"""docs_build: render one human doc (yeu-cau, ban-giao, ke-hoach) to a PDF and record its version in the manifest.

usage: docs_build.py ROOT SLUG DOC [--note TEXT] [--source REL_PATH] [--wording-only]
  ROOT    the workspace root; SLUG the docs folder name; DOC one of yeu-cau, ban-giao, ke-hoach
  --note  the changelog line of a new version (required when the doc already has a version and its source changed)
  --source  source path relative to ROOT (default .agent-hub/docs/SLUG/DOC.yaml; ke-hoach: the plan.vi.md path, required)
  --wording-only  the new version only rewords: what answered the version before it still counts as current (D4, D5);
                  the build prints which answered versions that exempts
Output PDF: ROOT/docs/ba/SLUG/DOC.pdf. Same source and template bytes -> `NOOP`, nothing touched.
Exit: 0 built or no-op; 1 no Chrome or the PDF was not produced; 2 bad usage or source, a PDF with no manifest entry is in the way, or the temp folder is a symlink."""
import argparse
import datetime
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # python3 -I leaves the script folder off sys.path
import _paths
import docs_manifest as M

if _paths.lib_path().is_dir():
    sys.path.insert(0, str(_paths.lib_path()))
import yaml

CHROME_MAC = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
STATUS = {'done': 'Xong', 'partial': 'Một phần', 'not-done': 'Chưa làm'}
LIST_ITEM = re.compile(r'\s*([-*]|\d+\.)\s+(.*)')


class Usage(Exception):
    pass


def find_chrome():
    env = os.environ.get('BA_CHROME')
    if env:
        return env if os.access(env, os.X_OK) else None
    if os.access(CHROME_MAC, os.X_OK):
        return CHROME_MAC
    return shutil.which('google-chrome') or shutil.which('chromium')


def print_pdf(chrome, source, target):
    cmd = [chrome, '--headless=new', '--disable-gpu', '--no-pdf-header-footer',
           f'--print-to-pdf={target}', source.resolve().as_uri()]
    try:
        subprocess.run(cmd, capture_output=True, timeout=120, check=True)
    except (subprocess.SubprocessError, OSError):
        return False
    return target.is_file() and target.read_bytes()[:5] == b'%PDF-'


# ---- HTML fragments -------------------------------------------------------

def esc(text):
    return html.escape(str(text), quote=False)


def inline(text):
    """escaped text with `code` and **bold** spans"""
    out = []
    for i, part in enumerate(re.split(r'`([^`]*)`', str(text))):
        if i % 2:
            out.append(f'<code>{esc(part)}</code>')
        else:
            out.append(re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', esc(part)))
    return ''.join(out)


def table(head, rows):
    th = ''.join(f'<th>{esc(h)}</th>' for h in head)
    tr = ''.join('<tr>' + ''.join(f'<td>{inline(c)}</td>' for c in row) + '</tr>' for row in rows)
    return f'<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>'


def ul(items):
    return '<ul>' + ''.join(f'<li>{inline(i)}</li>' for i in items) + '</ul>'


def section(title, content, rows):
    return f'<h2>{esc(title)}</h2>{content}' if rows else ''


def render_yeu_cau(data):
    parts = [f'<p>{inline(data.get("summary", ""))}</p>']
    reqs = data.get('requirements') or []
    parts.append(section('Yêu cầu', table(['Mã', 'Nội dung'], [(r['id'], r['text']) for r in reqs]), reqs))
    acc = data.get('acceptance') or []
    parts.append(section('Tiêu chí chấp nhận', table(
        ['Mã', 'Nội dung', 'Bao phủ'], [(a['id'], a['text'], ', '.join(a.get('covers') or [])) for a in acc]), acc))
    oos = data.get('out_of_scope') or []
    parts.append(section('Ngoài phạm vi', ul(oos), oos))
    oq = data.get('open_questions') or []
    parts.append(section('Câu hỏi mở', ul(oq), oq))
    return ''.join(parts)


def render_ban_giao(data):
    parts = []
    items = data.get('items') or []
    parts.append(section('Kết quả theo mã', table(
        ['Mã', 'Trạng thái', 'Ghi chú'],
        [(i['id'], STATUS.get(i.get('status'), i.get('status', '')), i.get('note', '')) for i in items]), items))
    check = data.get('how_to_check') or []
    parts.append(section('Cách kiểm tra', ul(check), check))
    limits = data.get('limits') or []
    parts.append(section('Giới hạn', ul(limits), limits))
    return ''.join(parts)


def render_markdown(text):
    """a small Markdown subset: headings, paragraphs, -/1. lists, pipe tables, fenced code; the rest is escaped text"""
    out, para, lines, i = [], [], text.splitlines(), 0

    def flush():
        if para:
            out.append(f'<p>{inline(" ".join(para))}</p>')
            para.clear()

    def cells(line):
        return [c.strip() for c in line.strip().strip('|').split('|')]

    while i < len(lines):
        line = lines[i]
        heading = re.match(r'(#{1,6})\s+(.*)', line)
        item = LIST_ITEM.match(line)
        if line.lstrip().startswith('```'):
            flush()
            i += 1
            code = []
            while i < len(lines) and not lines[i].lstrip().startswith('```'):
                code.append(lines[i])
                i += 1
            out.append(f'<pre><code>{esc(chr(10).join(code))}</code></pre>')
        elif heading:
            flush()
            level = min(len(heading.group(1)) + 1, 6)   # the doc title is the h1
            out.append(f'<h{level}>{inline(heading.group(2))}</h{level}>')
        elif line.lstrip().startswith('|') and i + 1 < len(lines) and re.match(r'\s*\|?\s*:?-{2,}', lines[i + 1]):
            flush()
            head = cells(line)
            i += 2
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith('|'):
                rows.append(cells(lines[i]))
                i += 1
            out.append(table(head, rows))
            continue
        elif item:
            flush()
            tag = 'ol' if item.group(1)[0].isdigit() else 'ul'
            items = []
            while i < len(lines) and LIST_ITEM.match(lines[i]):
                items.append(f'<li>{inline(LIST_ITEM.match(lines[i]).group(2))}</li>')
                i += 1
            out.append(f'<{tag}>{"".join(items)}</{tag}>')
            continue
        elif not line.strip():
            flush()
        else:
            para.append(line.strip())
        i += 1
    flush()
    return ''.join(out)


def history_table(history):
    return table(['Phiên bản', 'Ngày', 'Thay đổi'], [(h['version'], h['date'], h['note']) for h in history])


# ---- build ----------------------------------------------------------------

def read_source(doc, path):
    """-> (title or None, body HTML, answers dict) of a source file"""
    if not path.is_file():
        raise Usage(f'source not found: {path}')
    if doc == 'ke-hoach':
        text = path.read_text(encoding='utf-8')
        m = re.search(r'^#\s+(.+)$', text, re.M)
        return (m.group(1).strip() if m else None), render_markdown(text), {}
    try:
        data = yaml.safe_load(path.read_text(encoding='utf-8'))
    except yaml.YAMLError as e:
        raise Usage(f'source is not valid YAML: {path}: {e}')
    if not isinstance(data, dict):
        raise Usage(f'source is not a mapping: {path}')
    try:
        if doc == 'yeu-cau':
            return data.get('title'), render_yeu_cau(data), {}
        return None, render_ban_giao(data), {'yeu-cau': int(data['answers_version'])}
    except (KeyError, TypeError, ValueError) as e:
        raise Usage(f'source misses a field ({e!r}): {path}')


def remove_work_files(work, doc):
    """remove the two files of one build, then the folder only when that left it empty; a person's file there stays"""
    for name in (f'{doc}.html', f'{doc}.pdf'):
        (work / name).unlink(missing_ok=True)
    if work.is_dir() and not any(work.iterdir()):
        work.rmdir()


def exempted(doc, entry):
    """the answered versions that D4 and D5 still accept beside the current one, as text; they compare yeu-cau only"""
    versions = [str(v) for v in range(1, entry['version']) if M.still_answers(entry, v)] if doc == 'yeu-cau' else []
    if not versions:
        return 'exempts no answered version from D4 and D5'
    return f'D4 and D5 still accept an answer to version {", ".join(versions)}'


def build(root, slug, doc, note, source_rel, wording_only=False):
    root = Path(root)
    template = Path(__file__).resolve().parents[1] / 'templates' / 'docs' / f'{doc}.html'
    source_rel = source_rel or f'.agent-hub/docs/{slug}/{doc}.yaml'
    source = root / source_rel
    title, body, answers = read_source(doc, source)
    manifest = M.load(root, slug)
    entry = manifest['docs'].get(doc)
    if doc == 'ke-hoach':
        yc = manifest['docs'].get('yeu-cau')
        answers = {'yeu-cau': yc['version']} if yc else {}
    # the requirements version a doc answers is part of what it renders: a new yeu-cau version rebuilds ke-hoach and ban-giao
    source_sha = M.sha256_bytes(source.read_bytes() + template.read_bytes() + json.dumps(answers, sort_keys=True).encode())
    pdf_rel = f'docs/ba/{slug}/{doc}.pdf'
    pdf = root / pdf_rel
    if M.unchanged(entry, source_sha) and pdf.is_file():
        print(f'NOOP {doc} version {entry["version"]}')
        return 0
    if not entry and pdf.exists():
        raise Usage(f'{pdf_rel} exists with no manifest entry, the hub will not overwrite it: move or rename it, then build again')
    if entry and not note:
        raise Usage('--note is required: the source changed and the doc already has a version')
    note = note or 'Bản đầu tiên'
    chrome = find_chrome()
    if not chrome:
        print('FAIL no Chrome, PDF not built')
        return 1
    version, today = M.next_version(entry), datetime.date.today().isoformat()
    history = list((entry or {}).get('history') or []) + [{'version': version, 'date': today, 'note': note}]
    meta = f'Phiên bản {version} · {today}'
    if 'yeu-cau' in answers:
        meta += f'<br>Theo yêu cầu phiên bản {answers["yeu-cau"]}'
    page = template.read_text(encoding='utf-8')
    for key, val in (('{{title}}', esc(title or f'{doc} {slug}')), ('{{meta}}', meta), ('{{body}}', body),
                     ('{{history}}', history_table(history))):
        page = page.replace(key, val)
    work = root / '.cm-tmp' / f'docs-build-{slug}-{doc}'
    if work.is_symlink():
        raise Usage(f'.cm-tmp/{work.name} is a symlink, the hub will not write through it: remove the link, then build again')
    try:
        work.mkdir(parents=True, exist_ok=True)
        # a stale temp PDF must not pass as this build's output, and a link left here must not be written through
        for name in (f'{doc}.html', f'{doc}.pdf'):
            (work / name).unlink(missing_ok=True)
        (work / f'{doc}.html').write_text(page, encoding='utf-8')
        if not print_pdf(chrome, work / f'{doc}.html', work / f'{doc}.pdf'):
            print('FAIL Chrome did not produce a PDF')
            return 1
        pdf.parent.mkdir(parents=True, exist_ok=True)
        os.replace(work / f'{doc}.pdf', pdf)
    finally:
        remove_work_files(work, doc)
    entry = M.bump(manifest, doc, file=pdf_rel, source=source_rel, pdf_sha=M.sha256_file(pdf),
           source_sha=source_sha, note=note, date=today, answers=answers, wording_only=wording_only)
    M.save(root, slug, manifest)
    print(f'BUILT {doc} version {version} -> {pdf_rel}')
    if wording_only:
        print(f'WORDING-ONLY {doc} version {version}: {exempted(doc, entry)}')
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='docs_build.py', description=__doc__.split('\n')[0])
    ap.add_argument('root')
    ap.add_argument('slug')
    ap.add_argument('doc', choices=M.DOCS)
    ap.add_argument('--note')
    ap.add_argument('--source')
    ap.add_argument('--wording-only', action='store_true')
    args = ap.parse_args(argv)
    try:
        if args.doc == 'ke-hoach' and not args.source:
            raise Usage('ke-hoach needs --source <path to plan.vi.md relative to ROOT>')
        return build(args.root, args.slug, args.doc, args.note, args.source, args.wording_only)
    except Usage as e:
        print(f'FAIL {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
