# Agent brief — template

A brief stands alone: the agent sees no conversation. Also the shape of a Lark task description (`skills/lark-task/SKILL.md`), inside its four fixed headings. For a task in a repo outside this one, the brief tells the agent to Read that repo's root `CLAUDE.md` first (a Bash-only spawn does not auto-load it).

```
## Expected behaviour
<what must be true when done, observable from outside>

## Done criteria
- <checkable and exhaustive item, with the command that proves it>

## Good example
<one real, runnable case, with a note on why it is good>

## Bad example
<one case, with the six reasons it is bad>

## Stands alone
<every path, file:line, ref and prior output the agent needs; no "as discussed">

## Commit
commit: no — when step 10 of refs/closeout.md § End of a run makes one for the lane, devops makes the one change commit after the final-gate Approve; return the file list

## Tool tips
<main thread fills; empty is a defect (write "none known" if so).
allowed test command: <cmd>
allowed type-check command: <cmd>
blocked runners: <e.g. npx, pnpm when the project denies them>>
```
