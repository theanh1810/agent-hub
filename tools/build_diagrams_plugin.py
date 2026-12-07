#!/usr/bin/env python3
"""build_diagrams_plugin.py: build plugins/agent-hub-diagrams from two pinned upstream checkouts.

Usage: build_diagrams_plugin.py [--check] ARCHIFY_CHECKOUT DIAGRAM_DESIGN_CHECKOUT
  default   replace plugins/agent-hub-diagrams and the manifest rows under that path prefix (idempotent)
  --check   build into a temp dir and compare with the committed tree and rows; changes nothing
Sources (a checkout whose HEAD is another commit is refused):
  tt-a1i/archify                fb0725dfe2e5d9d43155c09e78d1cc6f4ab2ac0f   skill folder `archify/` of the repo, core trim
  cathrynlavery/diagram-design  bba73a8115d619bf7b48256b1bf81d5351f26463   skills/diagram-design, commands/, licences
Upstream SKILL.md files are copied byte for byte; the fleet notes live in references/agent-hub.md of each skill.
Exit 0 built or identical, 1 --check found a difference, 2 bad arguments or a source that is not the pin."""
import filecmp
import json
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = 'plugins/agent-hub-diagrams'
MANIFEST = os.path.join(REPO, 'tools', 'v2-manifest.tsv')
ROW_TAIL = ('NEW', 'diagrams-plugin-2026-12-07', 'OFF')
PIN_ARCHIFY = 'fb0725dfe2e5d9d43155c09e78d1cc6f4ab2ac0f'
PIN_DIAGRAM = 'bba73a8115d619bf7b48256b1bf81d5351f26463'
IGNORE = shutil.ignore_patterns('__pycache__', '*.pyc', '.DS_Store', '.git')

ARCHIFY_DROP = ('modules', 'pr', 'delta', 'migrations', 'recipes', 'brand-marks', 'package-lock.json',
                'scripts/generate-brand-marks.mjs', 'scripts/generate-validators.mjs', 'scripts/render-examples.mjs')
ARCHIFY_STORY_KEEP = ('vendor',)
DIAGRAM_LICENCES = (('LICENSE', 'LICENSE.upstream'), ('THIRD_PARTY_LICENSES.md', 'THIRD_PARTY_LICENSES.upstream.md'))

PLUGIN_JSON = {
    'name': 'agent-hub-diagrams',
    'displayName': 'agentHub Diagrams',
    'version': '0.2.12',
    'description': 'Optional diagram skills for agentHub: diagram-design (branded SVG and HTML diagrams, 7 slash commands) '
                   'and archify (validated architecture and flow diagrams with repository evidence).',
    'license': 'Per skill: see skills/archify/LICENSE, skills/archify/LICENSE-MIT and skills/diagram-design/LICENSE.upstream',
    'dependencies': ['agent-hub'],
}

DIAGRAM_NOTES = """# agentHub fleet notes: diagram-design

Read this file after SKILL.md. `${CLAUDE_SKILL_DIR}` is the folder that holds SKILL.md (the parent of `references/`).
When the text reaches you unexpanded, use that folder as an absolute path.

## Checks (run exactly these, from any working directory)

- Geometry: `python3 -B -I ${CLAUDE_SKILL_DIR}/scripts/verify_geometry.py <file>`
- Self check: `python3 -B -I ${CLAUDE_SKILL_DIR}/scripts/self_check.py <file> [--offline]`

Both read only the diagram file and this skill's own `assets/`. Use `--offline` when the network is off.

## Where things live

- Write the diagram under the project (the path the task names), never inside this plugin folder: a plugin update replaces it.
- Onboarding edits `references/style-guide.md` inside this folder, and a plugin update erases that edit. Save a custom skin as a
  named profile (`references/profiles.md`; profiles live in `~/.diagram-design/profiles`, which survives updates) and reapply it after an update.
- The seven slash commands of the plugin are `/agent-hub-diagrams:doctor`, `export-diagram`, `import-drawio`, `import-excalidraw`,
  `import-mermaid`, `import-plantuml` and `profile`.
"""

ARCHIFY_NOTES = """# agentHub fleet notes: archify

Read this file after SKILL.md. `${CLAUDE_SKILL_DIR}` is the folder that holds SKILL.md (the parent of `references/`).
When the text reaches you unexpanded, use that folder as an absolute path.

## Run

- Command: `node ${CLAUDE_SKILL_DIR}/bin/archify.mjs <subcommand> ...` (Node 18 or newer; no `npm install`).
- Set both variables on every run: `ARCHIFY_UPDATE_CHECK_DISABLED=1` and `ARCHIFY_UPDATE_NOTICE_DISABLED=1`.
- Google Chrome must be installed for the browser check (`ARCHIFY_CHROME` names a binary elsewhere). Without it the gate fails; report that.
- Output goes under the project's `.archify/<type>-<slug>-<timestamp>/` unless the task names another folder.

## Network

- The brand-logo fetch has no off switch and runs only for an `http(s)` brand link in the diagram JSON. Put no `http(s)` brand links in the JSON.
- The update check writes `~/Library/Caches/archify-skill`; the first variable above turns it off.

## Evidence from a repository

- The evidence repo needs an `origin` remote and a 40-hex revision. A repo without an origin: make a local clone (`git clone <repo> <dir>`) and pass that clone as `--repo-root`; pass the full revision, never a branch or a short sha.

## Trim

This plugin ships the core of archify: no `modules/`, `pr/`, `delta/`, `migrations/`, `recipes/`, `brand-marks/` and no `story/` beyond `story/vendor/`.
A receipt therefore has no `codeAnalysisOffer`; every other gate is unchanged.
"""


def rm(path):
    if os.path.isdir(path):
        shutil.rmtree(path)
    elif os.path.exists(path):
        os.remove(path)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


def head(checkout):
    res = subprocess.run(['git', '-C', checkout, 'rev-parse', 'HEAD'], capture_output=True, text=True)
    return res.stdout.strip() if res.returncode == 0 else ''


def build_tree(dest, archify, diagram):
    """Write the plugin into dest (a folder that does not exist yet)."""
    skills = os.path.join(dest, 'skills')
    a = os.path.join(skills, 'archify')
    shutil.copytree(os.path.join(archify, 'archify'), a, ignore=IGNORE)
    for rel in ARCHIFY_DROP:
        rm(os.path.join(a, rel))
    story = os.path.join(a, 'story')
    for name in os.listdir(story):
        if name not in ARCHIFY_STORY_KEEP:
            rm(os.path.join(story, name))
    write(os.path.join(a, 'references', 'agent-hub.md'), ARCHIFY_NOTES)

    d = os.path.join(skills, 'diagram-design')
    shutil.copytree(os.path.join(diagram, 'skills', 'diagram-design'), d, ignore=IGNORE)
    for src, name in DIAGRAM_LICENCES:
        shutil.copy2(os.path.join(diagram, src), os.path.join(d, name))
    write(os.path.join(d, 'references', 'agent-hub.md'), DIAGRAM_NOTES)

    shutil.copytree(os.path.join(diagram, 'commands'), os.path.join(dest, 'commands'), ignore=IGNORE)
    write(os.path.join(dest, '.claude-plugin', 'plugin.json'), json.dumps(PLUGIN_JSON, indent=2, ensure_ascii=False) + '\n')


def files_of(root):
    out = []
    for dp, _, fs in os.walk(root):
        out += [os.path.relpath(os.path.join(dp, f), root).replace(os.sep, '/') for f in fs]
    return sorted(out)


def rows_for(root):
    return [f'{PLUGIN}/{p}\t' + '\t'.join(ROW_TAIL) + '\n' for p in files_of(root)]


def manifest_lines():
    with open(MANIFEST, encoding='utf-8') as f:
        return f.readlines()


def merged_manifest(rows):
    """The manifest with its own rows replaced in place (at the end when it has none yet)."""
    lines = manifest_lines()
    first = next((i for i, l in enumerate(lines) if l.startswith(PLUGIN + '/')), None)
    kept = [l for l in lines if not l.startswith(PLUGIN + '/')]
    if first is None:
        if kept and not kept[-1].endswith('\n'):
            kept[-1] += '\n'
        return kept + rows
    return kept[:first] + rows + kept[first:]


def tree_problems(built, committed):
    a, b = files_of(built), files_of(committed)
    out = [f'extra in committed tree: {p}' for p in sorted(set(b) - set(a))]
    out += [f'missing in committed tree: {p}' for p in sorted(set(a) - set(b))]
    out += [f'differs: {p}' for p in sorted(set(a) & set(b))
            if not filecmp.cmp(os.path.join(built, p), os.path.join(committed, p), shallow=False)]
    return out


def main(argv):
    check = '--check' in argv
    args = [x for x in argv if x != '--check']
    if len(args) != 2:
        print('usage: build_diagrams_plugin.py [--check] ARCHIFY_CHECKOUT DIAGRAM_DESIGN_CHECKOUT', file=sys.stderr)
        return 2
    archify, diagram = (os.path.abspath(x) for x in args)
    for label, path, pin in (('archify', archify, PIN_ARCHIFY), ('diagram-design', diagram, PIN_DIAGRAM)):
        if head(path) != pin:
            print(f'{label}: {path} is at "{head(path)}", the pin is {pin}', file=sys.stderr)
            return 2
    target = os.path.join(REPO, PLUGIN)
    tmp = tempfile.mkdtemp(prefix='diagrams-plugin-')
    try:
        built = os.path.join(tmp, 'plugin')
        build_tree(built, archify, diagram)
        rows = rows_for(built)
        if check:
            problems = tree_problems(built, target) if os.path.isdir(target) else [f'{PLUGIN} does not exist']
            if merged_manifest(rows) != manifest_lines():
                problems.append(f'tools/v2-manifest.tsv rows under {PLUGIN}/ differ from the built tree')
            for p in problems[:20]:
                print(p)
            print(f'check: {len(rows)} files built, {len(problems)} problems')
            return 1 if problems else 0
        rm(target)
        shutil.copytree(built, target)
        merged = merged_manifest(rows)   # read before the file is opened for writing
        with open(MANIFEST, 'w', encoding='utf-8', newline='\n') as f:
            f.writelines(merged)
        print(f'built {PLUGIN}: {len(rows)} files, manifest rows replaced')
        return 0
    finally:
        shutil.rmtree(tmp, True)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
