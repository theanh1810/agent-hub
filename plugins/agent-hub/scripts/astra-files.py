#!/usr/bin/env python3
"""astra-files.py <tasks.md> <task_id>: write the task's Files paths, one per line, to .cm-tmp/astra-files.txt.

The file is what hooks/astra_guard.py (task_files) and hooks/route_guard.py read before an astra-* spawn: the guard
lets the agent write only under .cm-tmp/ and these paths, and route_guard denies a spawn when the file is missing or
older than 10 minutes, so each run rewrites it with a fresh mtime. Paths are relative to the cwd. Tasks are parsed as
plan-check does. Exit 2 with a message on an unknown task id, an empty Files line or a missing tasks.md.
"""
import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # python3 -I leaves the script folder off sys.path
_spec = importlib.util.spec_from_file_location('plan_check', Path(__file__).resolve().with_name('plan-check.py'))
PC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(PC)

OUT = Path('.cm-tmp') / 'astra-files.txt'


def main(argv):
    if len(argv) != 2:
        print('usage: astra-files.py <tasks.md> <task_id>', file=sys.stderr)
        return 2
    path, tid = Path(argv[0]), argv[1]
    try:
        text = path.read_text(encoding='utf-8')
    except OSError as e:
        print(f'astra-files: cannot read {path}: {e.strerror}', file=sys.stderr)
        return 2
    tasks = PC.parse_tasks(text)
    if tid not in tasks:
        print(f'astra-files: unknown task id {tid} in {path}', file=sys.stderr)
        return 2
    files = [f.strip('`') for f in PC.csv(tasks[tid].get('Files', ''))]
    files = [f for f in files if f]
    if not files:
        print(f'astra-files: task {tid} has an empty Files line', file=sys.stderr)
        return 2
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text('\n'.join(files) + '\n', encoding='utf-8')
    print(f'astra-files: wrote {len(files)} path(s) to {OUT}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
