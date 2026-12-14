---
description: "Run after a run or session: measure where tokens and turns went with run_cost.py, then list classified harness-change proposals. Proposes only, edits nothing."
---

# /retro: turn a run's cost report into harness proposals

Read-only. The output is a list for the person running it; this command edits no file and spawns nothing.

## Steps

1. Pick the window: the run's session transcript path, or `--days N` for a period. Run
   `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/run_cost.py [path-or-glob] [--days N]` and read the role table.
   `--json` gives the same counts for a script; `--role <name>` narrows to one role.
2. Read the table for these signals: a role whose `calls p90` is far above its median (a loop), a high `waste%`
   (reads done through Bash instead of the read tools), `ceil` or `cap deny` above zero, a hook name
   that denies often (a rule the agents keep missing), a `cost/task` far above the others, cache-create
   that dwarfs cache-read (a prompt that changes each turn).
3. For each signal write one proposal: `class | number from the report | change | how to verify it`.
   The number is quoted from the table; a proposal without one is dropped.
4. Order proposals by tokens saved, largest first; end with the count of `no-op` findings.

## Classes

| Class | Meaning |
|---|---|
| navigation | the agent could not find the file or fact quickly: a pointer, index or entry point to add |
| automated check | a mechanical violation: a hook or script that blocks or reports it |
| standard | a judgement call no check can catch: one short line in the owning rule file |
| tool economy | fewer or cheaper tool calls: a batched call, a dedicated tool in place of Bash, a smaller read |
| no-op | the number looks high but is justified, or the instruction is already followed by default: change nothing, or delete the instruction |
| information access | the agent lacked data it needed (a missing field in the brief, a denied source) |

## Rule

A mechanical violation gets a deterministic check (a hook or a script), never a new rule sentence. A
judgement call gets one short line. Delete an instruction the model already follows by default: a
sentence whose removal changes no behaviour is a `no-op` proposal to delete it. A `standard` proposal
states why no check can catch the violation.

## Output

A numbered list of proposals, then one line: runs and roles covered, files skipped, window used.
No raw command text and no prompt text goes into the proposals; hook names and counts only.
