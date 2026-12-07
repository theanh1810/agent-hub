#!/usr/bin/env python3
"""astra-files.py <tasks.md> <task_id>: write the task's Files paths, one per line, to .cm-tmp/astra-files-<task_id>.txt and to .cm-tmp/astra-files.txt.

The per-task file keeps parallel spawns from overwriting each other (route_guard reads the one named by the prompt's task_id;
astra_guard, which gets no task id, allows the union of the per-task files younger than 10 minutes); the shared file is
the backward-compatible fallback, last writer wins. The files are what hooks/astra_guard.py (task_files) and hooks/route_guard.py read before an astra-* spawn: the guard
lets the agent write only under .cm-tmp/ and these paths, and route_guard denies a spawn when the file is missing or
older than 10 minutes, so each run rewrites it with a fresh mtime. Paths are relative to the cwd. Tasks are parsed as
plan-check does. Any exit 2 (unknown task id, empty Files line, unreadable tasks.md, a path outside the cwd) first
removes the old file, so a failed run never leaves an earlier task's list.
"""
import importlib.util
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # python3 -I leaves the script folder off sys.path
_spec = importlib.util.spec_from_file_location('plan_check', Path(__file__).resolve().with_name('plan-check.py'))
PC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(PC)

OUT = Path('.cm-tmp') / 'astra-files.txt'


def task_out(tid):
    return OUT.with_name(f'astra-files-{tid}.txt')


def main(argv):
    OUT.unlink(missing_ok=True)   # a failed run must not leave an earlier task's list for the guard
    if len(argv) != 2:
        print('usage: astra-files.py <tasks.md> <task_id>', file=sys.stderr)
        return 2
    path, tid = Path(argv[0]), argv[1]
    if re.fullmatch(r'\d+\.\d+', tid):
        task_out(tid).unlink(missing_ok=True)
    try:
        text = path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as e:
        print(f'astra-files: cannot read {path}: {getattr(e, "strerror", None) or e}', file=sys.stderr)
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
    root = os.path.realpath(os.getcwd())
    for f in files:
        real = os.path.realpath(os.path.join(root, f))
        if real != root and not real.startswith(root + os.sep):
            print(f'astra-files: task {tid} path {f} is outside the cwd', file=sys.stderr)
            return 2
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text('\n'.join(files) + '\n', encoding='utf-8')
    task_out(tid).write_text('\n'.join(files) + '\n', encoding='utf-8')
    print(f'astra-files: wrote {len(files)} path(s) to {OUT}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
