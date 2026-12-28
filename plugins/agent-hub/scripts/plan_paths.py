"""Where the plan lane keeps its files: one named constant per location, and the helpers that resolve a change folder.

Each location lives here and nowhere else."""
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # python3 -I leaves the script folder off sys.path
import _paths
import project_registry

if _paths.lib_path().is_dir():
    sys.path.insert(0, str(_paths.lib_path()))

CHANGES_DIR = 'openspec/changes'
ARCHIVE_DIR = 'openspec/changes/archive'
LIVE_SPECS_DIR = 'openspec/specs'
DEBT_FILE = 'openspec/_debt.md'
GLOSSARY_FILE = 'openspec/glossary.md'
SCOPE_FILE = 'openspec/scope.md'

# files of a change folder
PROPOSAL = 'proposal.md'
DESIGN = 'design.md'
TASKS = 'tasks.md'
SPECS_DIR = 'specs'
PLAN_VI = 'plan.vi.md'
APPROVAL = 'approval.md'
ERRORS = 'errors.yaml'
QUESTIONS = 'questions.md'
CASES = 'cases.md'
REVIEWS_DIR = 'reviews'

EPHEMERAL_DIR = '.cm-tmp'   # throwaway output (review packets) lives in <root>/.cm-tmp/<change>/
PLAN_ID = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')

UNDECIDED = 'undecided'   # artifact_root of an unregistered repo: nobody has said where its documents go
DOCUMENT_DIRS = ('openspec', 'docs/ba', '.agent-hub/docs')   # any of these shows a folder already keeps documents


def read_yaml(path):
    """the parsed YAML of a file"""
    import yaml
    with open(path, encoding='utf-8') as f:
        return yaml.safe_load(f)


def workspace_root(path):
    """-> the parent project of path when one is registered, with or without openspec/, else the folder holding openspec/ that contains path"""
    p = os.path.abspath(path)
    parent = project_registry.project_for(p)
    if parent:
        return parent
    while p != os.path.dirname(p):
        if os.path.isdir(os.path.join(p, 'openspec')) or os.path.basename(p) == 'openspec':
            return p if os.path.basename(p) != 'openspec' else os.path.dirname(p)
        p = os.path.dirname(p)
    raise ValueError(f'{path} is not inside an openspec/ workspace')


def artifact_root(path):
    """-> the workspace root artifacts resolve from (refs/artifact-layout.md § Where the workspace root is): the project parent, else
    the main checkout of a repo recorded as keeping its own documents, else unregistered_root(path); UNDECIDED instead of that root
    when it lies in a git repo that keeps no documents"""
    p = os.path.abspath(path)
    parent = project_registry.project_for(p)
    if parent:
        return parent
    folders = project_registry.git_folders(p)
    if folders:
        main = project_registry.main_checkout(folders)
        if main in project_registry.own_repos():
            return main
    root = unregistered_root(p)
    if folders and is_undecided(root, folders):
        return UNDECIDED
    return root


def code_root():
    """-> the real path of CODE_ROOT, by default ~/Code"""
    return project_registry.real(os.environ.get('CODE_ROOT') or os.path.expanduser('~/Code'))


def unregistered_root(p):
    """-> CODE_ROOT plus exactly one segment of p (never CODE_ROOT itself), else the folder holding openspec/, else p"""
    base = code_root()
    try:
        below = os.path.relpath(project_registry.real(p), base)
    except ValueError:   # another Windows drive
        below = os.pardir
    if below != os.curdir and below.split(os.sep)[0] != os.pardir:
        return os.path.join(base, below.split(os.sep)[0])
    try:
        return workspace_root(p)
    except ValueError:
        return p


def is_undecided(root, folders):
    """-> True when root lies in the repo of folders and neither it nor either checkout keeps documents"""
    top = folders[0]
    if project_registry.inside(code_root(), top):   # a repo around CODE_ROOT (a home under git) is no project repo
        return False
    if not project_registry.inside(project_registry.real(root), top):
        return False
    candidates = (root, top, project_registry.main_checkout(folders))
    return not any(os.path.isdir(os.path.join(c, d)) for c in candidates for d in DOCUMENT_DIRS)


def ephemeral_dir(root, plan_id):
    """-> Path of the throwaway folder of a change, root/.cm-tmp/{plan_id}; not created here."""
    return Path(root) / EPHEMERAL_DIR / plan_id


def change_dir(root, plan_id):
    """-> Path of openspec/changes/<id> or its archive, None when there is none; the id must be lowercase kebab-case"""
    if not PLAN_ID.fullmatch(plan_id):
        raise ValueError('change id must be lowercase kebab-case')
    root = Path(root)
    dirs = sorted({p.resolve() for pattern in (f'{CHANGES_DIR}/{plan_id}', f'{ARCHIVE_DIR}/{plan_id}', f'{ARCHIVE_DIR}/????-??-??-{plan_id}')
                   for p in root.glob(pattern) if p.is_dir()})
    if len(dirs) > 1:
        raise ValueError(f'{plan_id}: expected one change folder, found {len(dirs)}: {[str(p) for p in dirs]}')
    return dirs[0] if dirs else None


def live_specs(folder):
    """-> the live specs folder of the workspace that holds change folder `folder`"""
    return Path(workspace_root(folder)) / LIVE_SPECS_DIR
