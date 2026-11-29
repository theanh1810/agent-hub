# Error-loop control — the cycle, the counter, the cap
<Owner: rules/core.md § Routing; main thread runs the loop>
<Read when: test, reviewer or build failed, or the loop counter is at the cap>

---

## The cycle

Main thread sends every critical or major failure to brainstorm first (step 1) and never routes one straight back to `implement`.

1. Main thread saves each return of one review-and-test pass verbatim, sections and fenced block, as one file under `.cm-tmp/{plan_id}/returns/` (a run with no plan: the folder `refs/gates.md`, the paragraph on reviewer's `verdict` names), runs `agent-hub return-check <file>` on each (exit 1: re-spawn that agent with the printed problems before going on) and then `agent-hub ledger --errors <errors file> --round <n> --input <each file> --close-resolved` (test's failure docs: `--failure-docs <dir>`). The script records the pass verbatim as one round in `{plan_dir}/errors.yaml`, files every minor entry under the round's `deferred_errors[]` and prints the round's verdict. It records only a return whose `status` is `completed` and exits 2 on any other, and `--close-resolved` needs both a reviewer return and a test return, each `completed`: a `failed` or `in_progress` return is never a green round and closes nothing (`refs/gates.md` table A handles that status first). Only a `red` verdict (a critical or major entry) spawns `[main:brainstorm mode=error-batch]`, which analyses that round (`refs/roles/brainstorm/error-batch.md`); `yellow` and `green` spawn nothing. Main thread then runs the secret scan on the errors file, on every round whatever its verdict (`refs/gates.md`, the paragraph on reviewer's `verdict`). `reviewer` and `test` write no `errors.yaml`: the script writes the entries, brainstorm writes the analysis and holds the counter.
2. One `[main:implement]` fix-round spawn works from the round's `fix_list[]`, `closeout` re-run at its end.
3. `[main:reviewer mode=independent]` `||` `[main:test]` over the fix, one message, under the gate condition of `refs/closeout.md § End of a run` step 5: the fix round's diff-only file and the previous independent review file for the reviewer (`refs/gates.md`, Final gate, steps 1-2), plus the fix's diff range, `machine_gate` from the fix-round spawn's `extra.gate.lines[]` (main thread's fix in L2-direct: the record's `gate:` lines), the same `acceptance[]` as the first pass and `triaged_findings[]` (shape and use: `refs/roles/reviewer/finding-bar.md § Re-review and deferral`). Main thread builds that list from the errors file: an entry with `closed_in` is `fixed` (reason: the fix entry that resolves it), an entry named in the last `fix_list[*].resolves` with no `closed_in` is passed as `fixed` too (reason: the fix id) and is still checked as ADDRESSED, an entry in either `deferred_errors[]` list (the round's or `analysis`'s) is `deferred`, an entry in `analysis.dropped_findings[]` is `rejected`, the last two with the reason recorded there. Test runs part (a) in full and part (b) per `refs/roles/test/retest-scope.md`. The pass is then recorded and scanned as in step 1.

Part (a) is always whole on the new build. Main thread passes `rerun_test_case_ids` (cases that owned the failing errors) so the report says which turned green; they never narrow part (a). Part (a) also includes every `added_cases[]` case of the fix entries of earlier rounds.

## The counter

- `meta.error_loop_count` heads `{plan_dir}/errors.yaml` (or `docs/errors/{session_id}.yaml` with no plan): a YAML scalar before the rounds, 0 when absent, changed only by brainstorm `mode=error-batch` (`agent-hub ledger` creates the file with it at 0). Main thread reads `meta:` (`cap_summary` included) and never writes it.
- A different signature in a later round belongs to that round; a round counts as 1.
- Resets only on the user's explicit "reset error loop".

## What does not count

- A user's `Request changes` at the final gate: a round with `source: user-final-gate`, fixed through the same cycle, at most once per plan and diff-only (`refs/gates.md`, Final gate, step 5).
- A yellow round (only 🟡 left): it opens no fix round and no brainstorm spawn.
- A checkpoint fix round (build, check, fix, check, stop on an unexpectedly broken test): bounded by implement's three-fail rule.
- A red machine gate before review: fixed in place by implement (`refs/roles/implement/sources.md § Running the checks`), bounded by its three-fail rule.
- Items a previous run deferred or blocked (`deferred_errors[]`, `accepted_partial` tests): priority input of a new run, a **new pass**, not a loop of the old plan.
- A turn-cap resume (`refs/turn-budget.md`).

## The cap

**HARD cap = 2 loops per `plan_id`.** Loop 2 still red → brainstorm `mode=error-batch` returns `cap_reached: true` on the third red round and main thread raises `needs_user_decision` (`refs/gates.md`) with all four, from `meta.cap_summary` and `errors.yaml`:

- `attempts[]`: one line per loop: believed cause, what changed, what the error became. A cause changing each loop means the diagnosis was never right; the same cause twice means the fix sat in the wrong place.
- `converging: true|false`: error count falling, signature narrowing? A non-converging loop will not on a third pass.
- `suspected_root`: `file:line` the evidence points to, with confidence even when low.
- `architecture_signals[]`: which of these hold, each with its evidence: each fix reveals a new problem in a different place · a fix needs a large refactor · the pattern is fundamentally unsound (obra systematic-debugging SKILL.md:198-212). When at least one holds, the text of the `needs_user_decision` question also asks "is the design wrong?"; it is text, not a fifth option, and the four options and the cap of 2 are unchanged.
- `options[]`: four at counter 2: **roll back** to the pre-fix state · **accept partial** · **one extra fix round** following `errors.yaml`, only with the user's consent, at most once, never touching the original plan, counted as loop 3 · **widen scope** beyond `binding_scope` (the commonest cause of a stuck loop is a fix never allowed to touch the file owning the bug).

Main thread surfaces these with `AskUserQuestion`; it neither picks one nor re-spawns `agent-hub:implement`. Three failed attempts is an architectural problem. A fourth loop never opens: widen scope is the extra round with a wider `files[]`, so the two are one choice used at most once, and at counter 3 `options[]` hold only roll back and accept partial.

**Accepting partial is not done.** Recorded as `test incomplete: accepting remaining failures` with every red `test_case_id`, in the test report with `status: accepted_partial`, at closeout and under `Risk` in the final response; never reported as test done.

| Rationalization | Reality |
|---|---|
| "One more loop will fix it" | Three fails is architecture; stop at 2 and ask |
| "A different signature resets the count" | The round counts as 1; only the user's reset zeroes it |
| "Route the red test straight to implement" | Record, error-batch, then implement |

## Review-area cap

A second cap, per area, beside the plan's cap of 2 loops in `## The cap`; one noisy area never stops unrelated ones.

- Counter: `review_areas.<area>.orange_rounds` in `{plan_dir}/errors.yaml`, beside `meta:` and not inside it. Main thread adds 1 for an area after each review round that leaves an orange finding on it, and sets nothing for an area with none.
- Area key: the first file path the finding cites, unless the reviewer tags the finding with an `area`; that tag wins.
- At `orange_rounds` 3 with the area still holding an orange finding, main thread stops patching it and asks with `AskUserQuestion`, in the reply language (`rules/core.md § Language`: the text of `user_questions[]` is in the reply language), this question: "Area `<area>` went through 3 review rounds and still has orange findings: `<finding ids>`. Keep (one more fix round) or drop (record as debt and close the area)?" Options: `Keep` / `Drop`.
- `Keep`: one more fix round for that area. `Drop`: main thread appends the area's findings to that round's `deferred_errors[]` in `errors.yaml`, the list the script fills for minor entries and `refs/gates.md` moves to `docs/deferred-backlog.md` after approval, and the area closes.
- Order against the plan cap: the area cap counts orange rounds only and fires first when an area reaches 3 orange rounds. A `Keep` fix round is a normal fix round of the same loop and opens no new plan loop. If both caps fire in one round, main thread asks one question that names both.

## Additions from other packs

The round cap of `## The cap` in this file wins over the number in the block below.

<!-- vendored:begin id=as-n8 src=addyosmani/agent-skills@39b723ceebf81474d0557c1fecd01eddab585563:skills/doubt-driven-development/SKILL.md#L183-L193 licence=MIT -->
### Step 5: STOP — Bounded loop, not recursion

Stop when:

- Next iteration returns only trivial or already-considered findings, **or**
- 3 cycles completed (escalate to user, don't grind a fourth alone), **or**
- User explicitly says "ship it"

If after 3 cycles the reviewer still surfaces substantive issues, the artifact may not be ready. Surface this to the user — three unresolved cycles is information about the artifact, not a reason to keep looping.

If 3 cycles is "obviously insufficient" because the artifact is large: the artifact is too big — return to Step 2 and decompose. Do not lift the bound.
<!-- vendored:end id=as-n8 -->
