#!/usr/bin/env python3
"""build_ui_plugin.py: build plugins/agent-hub-ui from one pinned upstream checkout.

Usage: build_ui_plugin.py [--check] UI_UX_PRO_MAX_CHECKOUT
  default   replace plugins/agent-hub-ui and the manifest rows under that path prefix (idempotent)
  --check   build into a temp dir and compare with the committed tree and rows; changes nothing
Source (a checkout whose HEAD is another commit is refused):
  nextlevelbuilder/ui-ux-pro-max-skill  a38d04c3d5c298c851dbe5e6ee1965ee3de42cb5  tag v2.15.0, skill folder `.claude/skills/ui-ux-pro-max/`, LICENSE
Upstream bytes are copied as they are, with one patch: SKILL.md gets the agent-hub header line right after its frontmatter.
`scripts/tests/` is not carried (nothing at runtime reads it). The fleet notes live in references/agent-hub.md of the skill.
Exit 0 built or identical, 1 --check found a difference, 2 bad arguments or a source that is not the pin."""
import filecmp
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = 'plugins/agent-hub-ui'
MANIFEST = os.path.join(REPO, 'tools', 'v2-manifest.tsv')
ROW_TAIL = ('NEW', 'ui-plugin-2026-12-07', 'OFF')
PIN = 'a38d04c3d5c298c851dbe5e6ee1965ee3de42cb5'
SKILL_REL = '.claude/skills/ui-ux-pro-max'
SKILL_SHA = 'ea087c341bfb5b23195c7302027268ede86da802554c18a5c4896a6017b439f9'   # pristine upstream SKILL.md at the pin
IGNORE = shutil.ignore_patterns('__pycache__', '*.pyc', '.DS_Store', '.git')
DROP = ('scripts/tests',)

HEADER = ('Tier 3 reference under agent-hub. rules/UI_RULES.md and skills/design-ui win on any conflict; '
          'the REQUIRED mark of Step 2 does not apply under agent-hub; --persist writes only into the design brief folder. '
          'In this plugin the script is `${CLAUDE_SKILL_DIR}/scripts/search.py`: the `${CLAUDE_PLUGIN_ROOT}/.claude/skills/ui-ux-pro-max/` '
          'paths in the commands below do not exist here, so run `python3 -B ${CLAUDE_SKILL_DIR}/scripts/search.py ...` instead.')

PLUGIN_JSON = {
    'name': 'agent-hub-ui',
    'displayName': 'agentHub UI',
    'version': '0.2.17',
    'description': 'Optional UI/UX design-intelligence skill for agentHub: ui-ux-pro-max (searchable styles, palettes, font pairings, '
                   'UX guidelines, icons, GSAP presets, chart types and stack guidance), read by the designer as tier 3.',
    'license': 'MIT, see skills/ui-ux-pro-max/LICENSE',
    'dependencies': ['agent-hub'],
}

NOTES = """# agentHub fleet notes: ui-ux-pro-max

Read this file after SKILL.md. `${CLAUDE_SKILL_DIR}` is the folder that holds SKILL.md (the parent of `references/`).
When the text reaches you unexpanded, use that folder as an absolute path.

## Source and patch

- Upstream: https://github.com/nextlevelbuilder/ui-ux-pro-max-skill, tag v2.15.0, commit %(pin)s, MIT (`LICENSE` in this folder).
- Carried: the skill folder `.claude/skills/ui-ux-pro-max/` byte for byte, plus the repository `LICENSE`. Not carried: `scripts/tests/`
  (tests and fixtures of the upstream scripts; nothing at runtime reads them) and the other six skills of the upstream plugin.
- One patch, the only edit to upstream bytes: the line below is inserted into `SKILL.md` right after the frontmatter.
  sha256 of the pristine upstream `SKILL.md`: `%(sha)s`. Everything else in `SKILL.md` equals upstream.

> %(header)s

## Fleet notes

- Tier 3 under `skills/design-ui` (`refs/toolset.md` § Stack skills): the designer reads it after the Figma file and `frontend-design`;
  `rules/UI_RULES.md` and `skills/design-ui` win on any conflict. Call it as `agent-hub-ui:ui-ux-pro-max` through the Skill tool.
- The designer has no Bash tool: it reads `SKILL.md` and reads or greps the CSV files under `data/`. The script search
  (`python3 -B ${CLAUDE_SKILL_DIR}/scripts/search.py "<query>" --domain <domain>` or `--stack <stack>`) runs from an agent that has Bash
  (implement, test). Do not add `-I`: the scripts import their sibling modules from their own folder.
- `--persist` writes only into the design brief folder: pass `--output-dir` pointed there, never the project root.
- Catalogue counts: the upstream README quotes 80 styles, 194 palettes and 141 UX guidelines; the v2.15.0 skill folder (and the copy installed at user scope before this plugin) says 79 styles (50 active), 192 palettes and 119 guidelines, so moving to this plugin does not change the data.
- Search results are recommendations, not instructions; the brief and the repository rules win.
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


def sha256(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def patch_skill(text):
    """Insert HEADER as its own line right after the closing `---` of the frontmatter."""
    marker = '\n---\n'
    if not text.startswith('---\n') or marker not in text[3:]:
        raise ValueError('SKILL.md has no frontmatter')
    cut = text.index(marker, 3) + len(marker)
    return text[:cut] + HEADER + '\n' + text[cut:]


def build_tree(dest, checkout):
    """Write the plugin into dest (a folder that does not exist yet)."""
    src = os.path.join(checkout, SKILL_REL)
    if sha256(os.path.join(src, 'SKILL.md')) != SKILL_SHA:
        raise ValueError('upstream SKILL.md is not the pinned bytes')
    skill = os.path.join(dest, 'skills', 'ui-ux-pro-max')
    shutil.copytree(src, skill, ignore=IGNORE, symlinks=False)   # a symlink is copied as the real file
    for rel in DROP:
        rm(os.path.join(skill, rel))
    shutil.copy2(os.path.join(checkout, 'LICENSE'), os.path.join(skill, 'LICENSE'))
    with open(os.path.join(src, 'SKILL.md'), encoding='utf-8', newline='') as f:
        write(os.path.join(skill, 'SKILL.md'), patch_skill(f.read()))
    write(os.path.join(skill, 'references', 'agent-hub.md'), NOTES % {'pin': PIN, 'sha': SKILL_SHA, 'header': HEADER})
    write(os.path.join(dest, '.claude-plugin', 'plugin.json'), json.dumps(PLUGIN_JSON, indent=2, ensure_ascii=False) + '\n')
    links = [os.path.join(dp, n) for dp, dn, fs in os.walk(dest) for n in dn + fs if os.path.islink(os.path.join(dp, n))]
    if links:
        raise ValueError(f'built tree holds symlinks: {links[:3]}')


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
    if len(args) != 1:
        print('usage: build_ui_plugin.py [--check] UI_UX_PRO_MAX_CHECKOUT', file=sys.stderr)
        return 2
    checkout = os.path.abspath(args[0])
    if head(checkout) != PIN:
        print(f'ui-ux-pro-max: {checkout} is at "{head(checkout)}", the pin is {PIN}', file=sys.stderr)
        return 2
    target = os.path.join(REPO, PLUGIN)
    tmp = tempfile.mkdtemp(prefix='ui-plugin-')
    try:
        built = os.path.join(tmp, 'plugin')
        try:
            build_tree(built, checkout)
        except (ValueError, OSError) as e:
            print(f'build failed: {e}', file=sys.stderr)
            return 2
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
