#!/usr/bin/env python3
"""Assemble the two BA documents from a work folder and check their size and shape.

Usage: build_ba.py --work <folder with data.json> --out <output folder>
Prints one JSON summary on stdout. Exit 0 = completed, 2 = failed (size cap or bad input).
"""
import argparse
import html.parser
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent.parent / 'templates' / 'ba'
MARKER = '{"__ba_data__":true}'
DOC_KEYS = ('groups', 'screens', 'journeys', 'observations', 'maps', 'business', 'tech')
HTML_HARD = 5_000_000
HTML_TARGET = 2_000_000
PDF_HARD = 10_000_000
RASTER_MAX = 100_000
SKIP_LINE = 'skipped: no Chrome, PDF not built'
CHROME_MAC = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
RASTER_RE = re.compile(r'data:image/(?:png|jpe?g|gif|webp);base64,[A-Za-z0-9+/=]+')
EXT_URL_RE = re.compile(r'''(?:src|href)\s*=\s*["']https?://''', re.I)
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}


class Fail(Exception):
    pass


class _Stack(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []
        self.error = None

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.error = self.error or f'unexpected </{tag}> (open: {self.stack[-1] if self.stack else "none"})'
            return
        self.stack.pop()


def html_parses(text):
    p = _Stack()
    p.feed(text)
    p.close()
    if p.error:
        return p.error
    return f'unclosed <{p.stack[-1]}>' if p.stack else None


def extract_svg(text):
    start = text.find('<svg')
    end = text.rfind('</svg>')
    if start < 0 or end < start:
        return None
    svg = text[start:end + len('</svg>')]
    return re.sub(r'\s+xmlns(?::\w+)?\s*=\s*"[^"]*"', '', svg)


def load_data(work):
    path = work / 'data.json'
    if not path.is_file():
        raise Fail(f'missing {path}')
    data = json.loads(path.read_text(encoding='utf-8'))
    missing = [k for k in DOC_KEYS if k not in data]
    if missing:
        raise Fail('data.json lacks keys: ' + ', '.join(missing))
    return data


def inline_drawings(data, work):
    failed = []
    for d in data.get('drawings', []):
        if d.get('svg'):
            continue
        src = work / d.get('file', '')
        svg = extract_svg(src.read_text(encoding='utf-8')) if src.is_file() else None
        if svg is None:
            failed.append(d.get('id', '?'))
            d['checked'] = False
            continue
        d['svg'] = svg
    return failed


def render(template_name, data):
    text = (TEMPLATES / template_name).read_text(encoding='utf-8')
    if MARKER not in text:
        raise Fail(f'{template_name} has no data slot')
    blob = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    return text.replace(MARKER, blob, 1)


def strip_raster(data, keep_small):
    def repl(m):
        return m.group(0) if keep_small and len(m.group(0)) <= RASTER_MAX else ''
    return json.loads(RASTER_RE.sub(repl, json.dumps(data, ensure_ascii=False)))


def largest_group(data):
    sizes = {}
    for s in data.get('screens', []):
        sizes[s.get('g')] = sizes.get(s.get('g'), 0) + len(json.dumps(s, ensure_ascii=False))
    return max(sizes, key=sizes.get) if sizes else None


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


def build(work, out, summary):
    data = load_data(work)
    failed = inline_drawings(data, work)
    data = strip_raster(data, keep_small=True)
    out.mkdir(parents=True, exist_ok=True)
    pdf, tech_html = out / 'ba-ky-thuat.pdf', out / 'ba-ky-thuat.html'
    for stale in (pdf, tech_html):
        stale.unlink(missing_ok=True)
    doc = render('tai-lieu-nghiep-vu.html', data)
    if len(doc.encode('utf-8')) > HTML_HARD:
        data = strip_raster(data, keep_small=False)
        doc = render('tai-lieu-nghiep-vu.html', data)
        summary['reduction'] = {'dropped': 'raster', 'largest_group': largest_group(data)}
    (out / 'tai-lieu-nghiep-vu.html').write_text(doc, encoding='utf-8')
    tech_src = work / 'ba-ky-thuat.html'
    tech_src.write_text(render('ba-ky-thuat.html', {'tech': data['tech'], 'drawings': data.get('drawings', [])}),
                        encoding='utf-8')
    chrome = find_chrome()
    if chrome and print_pdf(chrome, tech_src, pdf):
        summary['pdf'] = 'built'
    else:
        summary['pdf'] = SKIP_LINE
        shutil.copyfile(tech_src, tech_html)
        print(SKIP_LINE, file=sys.stderr)
    drawings = data.get('drawings', [])
    summary['drawings'] = {
        'count': len(drawings),
        'checked': sum(1 for d in drawings if d.get('checked') is True),
        'failed': failed + [d['id'] for d in drawings if d.get('checked') is False and d['id'] not in failed],
    }
    return data


def check(out, data, summary):
    problems = []
    files = {p.name: p for p in (out / 'tai-lieu-nghiep-vu.html', out / 'ba-ky-thuat.pdf', out / 'ba-ky-thuat.html')
             if p.is_file()}
    for name, p in files.items():
        summary['files'].append({'path': str(p), 'bytes': p.stat().st_size})
        if name.endswith('.html'):
            text = p.read_text(encoding='utf-8')
            if EXT_URL_RE.search(text):
                problems.append(f'{name}: external src/href URL')
            err = html_parses(text)
            if err:
                problems.append(f'{name}: {err}')
    doc_bytes = files['tai-lieu-nghiep-vu.html'].stat().st_size
    if doc_bytes > HTML_HARD or ('ba-ky-thuat.pdf' in files and files['ba-ky-thuat.pdf'].stat().st_size > PDF_HARD):
        summary.update(status='failed', reason='size_cap', largest_group=largest_group(data))
    elif problems:
        summary.update(status='failed', reason='shape', problems=problems)
    if doc_bytes > HTML_TARGET:
        summary['html_over_target'] = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work', required=True)
    ap.add_argument('--out', required=True)
    args = ap.parse_args()
    out = Path(args.out)
    summary = {'status': 'completed', 'files': [], 'drawings': {}, 'pdf': None}
    try:
        data = build(Path(args.work), out, summary)
    except (Fail, json.JSONDecodeError, OSError) as e:
        print(json.dumps({'status': 'failed', 'reason': 'bad_input', 'detail': str(e)}))
        return 2
    check(out, data, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if summary['status'] == 'completed' else 2


if __name__ == '__main__':
    sys.exit(main())
