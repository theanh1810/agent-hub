"""docs_manifest: load, save and bump the manifest `.agent-hub/docs/{slug}/docs.yaml` of one docs set."""
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # python3 -I leaves the script folder off sys.path
import _paths

if _paths.lib_path().is_dir():
    sys.path.insert(0, str(_paths.lib_path()))
import yaml

DOCS = ('yeu-cau', 'ban-giao', 'ke-hoach')


def manifest_path(root, slug):
    """-> Path of the manifest of a slug under the workspace root"""
    return Path(root) / '.agent-hub' / 'docs' / slug / 'docs.yaml'


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    return sha256_bytes(Path(path).read_bytes())


def build_sha(source, doc, answers):
    """the hash of one build's inputs: the source bytes, the template bytes and the answered versions"""
    template = Path(__file__).resolve().parents[1] / 'templates' / 'docs' / f'{doc}.html'
    return sha256_bytes(Path(source).read_bytes() + template.read_bytes() + json.dumps(answers, sort_keys=True).encode())


def load(root, slug):
    """-> the manifest dict; an empty one for the slug when the file is absent"""
    path = manifest_path(root, slug)
    if not path.is_file():
        return {'slug': slug, 'docs': {}}
    data = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
    data.setdefault('slug', slug)
    data.setdefault('docs', {})
    return data


def save(root, slug, manifest):
    """write the manifest atomically (temp file in the same folder, then os.replace)"""
    path = manifest_path(root, slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.docs-', suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            yaml.safe_dump(manifest, f, sort_keys=False, allow_unicode=True)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def unchanged(entry, source_sha):
    """True when the entry's last history row was built from the same source and template bytes"""
    history = (entry or {}).get('history') or []
    return bool(history) and history[-1].get('source_sha256') == source_sha


def next_version(entry):
    return int((entry or {}).get('version', 0)) + 1


def still_answers(entry, answered):
    """True when version `answered` of the doc says what its current version says: every later version is wording only"""
    current = (entry or {}).get('version')
    if answered == current:
        return True
    if not isinstance(answered, int) or not isinstance(current, int) or answered > current:
        return False
    later = [h for h in (entry.get('history') or []) if h.get('version', 0) > answered]
    return bool(later) and all(h.get('wording_only') for h in later)


def bump(manifest, doc, *, file, source, pdf_sha, source_sha, note, date, answers=None, wording_only=False,
         input_sha=None):
    """record a new version of a doc in the manifest dict and return the entry"""
    entry = manifest['docs'].setdefault(doc, {})
    version = next_version(entry)
    history = list(entry.get('history') or [])
    history.append({'version': version, 'date': date, 'note': note, 'sha256': pdf_sha, 'source_sha256': source_sha,
                    **({'input_sha256': input_sha} if input_sha else {}),
                    **({'wording_only': True} if wording_only else {})})
    entry.clear()
    entry.update({'file': file, 'source': source, 'version': version, 'sha256': pdf_sha,
                  'answers': dict(answers or {}), 'history': history})
    return entry
