#!/usr/bin/env python3
"""docs.py: the CLI of the human docs set (refs/docs-catalogue.md).

usage: docs.py build --docs-dir DIR --doc yeu-cau|ban-giao|ke-hoach [--note TEXT] [--source REL_PATH] [--wording-only]
       docs.py check DIR --stage start|plan|pre-end|end [--plan-dir DIR]
       docs.py clean [--root DIR | --docs-dir DIR] [--apply] [--whole-workspace]
  DIR is `<workspace root>/docs/ba/<slug>`; a relative one resolves from the project root. build renders one PDF (docs_build.py), check runs D1-D7 (docs_check.py),
  clean lists the leftovers of the workspace and with --apply removes only the files the hub generated; any other
  file prints `KEEP unknown` and stays. clean without --root or --docs-dir
  takes the parent project or openspec workspace of the current folder.
Exit: 0 ok; 1 a check failed or a build could not run; 2 bad usage."""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # python3 -I leaves the script folder off sys.path
import docs_build
import docs_check
import plan_paths
import project_registry


def workspace_of_cwd():
    """-> the workspace root of the current folder: its parent project, else the folder holding openspec/"""
    return project_registry.project_for(os.getcwd()) or str(plan_paths.workspace_root(os.getcwd()))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ('-h', '--help') or argv[0] not in ('build', 'check', 'clean'):
        print(__doc__, file=sys.stdout if argv and argv[0] in ('-h', '--help') else sys.stderr)
        return 0 if argv and argv[0] in ('-h', '--help') else 2
    cmd, rest = argv[0], argv[1:]
    if cmd == 'check':
        return docs_check.main(['check'] + rest)
    ap = argparse.ArgumentParser(prog=f'docs.py {cmd}')
    ap.add_argument('--docs-dir')
    if cmd == 'build':
        ap.add_argument('--doc', required=True, choices=docs_build.M.DOCS)
        ap.add_argument('--note')
        ap.add_argument('--source')
        ap.add_argument('--wording-only', action='store_true')
        args = ap.parse_args(rest)
        if not args.docs_dir:
            print('FAIL build needs --docs-dir docs/ba/<slug>', file=sys.stderr)
            return 2
        try:
            root, slug = docs_check.split_docs_dir(docs_check.from_project_root(args.docs_dir))
        except ValueError as e:
            print(f'FAIL {e}', file=sys.stderr)
            return 2
        extra = (['--note', args.note] if args.note else []) + (['--source', args.source] if args.source else []) + (['--wording-only'] if args.wording_only else [])
        return docs_build.main([str(root), slug, args.doc] + extra)
    ap.add_argument('--root')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--whole-workspace', action='store_true')
    args = ap.parse_args(rest)
    try:
        root = args.root or (str(docs_check.split_docs_dir(docs_check.from_project_root(args.docs_dir))[0]) if args.docs_dir else workspace_of_cwd())
    except ValueError as e:
        print(f'FAIL {e}', file=sys.stderr)
        return 2
    return docs_check.main(['clean', root] + (['--apply'] if args.apply else []) + (['--whole-workspace'] if args.whole_workspace else []))


if __name__ == '__main__':
    sys.exit(main())
