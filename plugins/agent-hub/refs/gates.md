# Gates
<Owner: rules/core.md § Routing>
<Read when: a worker returns a `status` or a `needs_*` flag, a gate is due, an approval stamp or the rulings ledger is written, or a gate is skipped>

---

**A. Blocking `status` — spawn nothing else until resolved.** Every blocking value an agent can return is listed; `completed` and devops's `in_progress` block nothing. A blocking status with no row is a bug in this table, not licence to improvise.

| Status | Returned by | Main thread does |
|---|---|---|
| `needs_user_input` | brainstorm · designer · devops · implement · reviewer · test | `AskUserQuestion` with `user_questions[]`, re-spawn `mode=clarify-followup` + `user_answers[]` |
| `awaiting_user_choice` | brainstorm | surface `candidates[]` + `recommended_candidate`, re-spawn brainstorm with `chosen_candidate_id` (L3: `mode=plan-write`) |
| `needs_design` | brainstorm | spawn designer, re-spawn brainstorm `mode=design-followup` |
| `needs_prototype` | brainstorm | implement `mode=prototype` in a throwaway worktree, re-spawn brainstorm with the result; once per change |
| `needs_more_context` | designer | hand over the named artifact, re-spawn; never let it proceed on a guess |
| `needs_revision` | brainstorm · devops · implement · reviewer · scout · test | the input was wrong: route by `reason` to the agent that produced the artifact, never back to the reporter. A step or plan gap (`step_anchor_mismatch`, `plan_internal_conflict`, `plan_missing_test_cases`) or, after approval, `plan_change_required`: `brainstorm mode=error-batch`; before the plan gate: `brainstorm mode=plan-write`. `devops_op_not_simple`: devops on opus. A mid-run user change waits for the final gate |
| `in_progress` | brainstorm · designer · implement · reviewer · test | a turn cap, not a verdict: resume at most 2 times (`refs/turn-budget.md`); brainstorm with `effort_rise_requested: true` goes one rung up (`refs/effort-routing.md`), at most 2 rises. Not an error loop |
| `blocked_needs_spec` | implement | a business rule exists in no scenario: brainstorm drafts it and asks the user; no code before. A hotfix records the spec-debt file and continues (`rules/SDD.md`) |
| `needs_design_clarification` | designer · implement | the loop hit its cap of 2: designer with the exact question, then the user; no third pass |
| `needs_approval` | devops | surface change, blast radius and rollback path; re-spawn only on approval, which never carries to the next step |
| `needs_user_decision` | main thread | the error-loop cap is reached (`refs/error-loop.md`) or reviewer and implement still disagree after one exchange: surface `errors.yaml` + `fix_list` history with the options of that file |
| `failed` | any | no blind retry: report the reason under `Risk` and ask; a retry needs a changed input |

**B. Booleans — these add a wave, they do not stop one.**

| Flag | Set by | Effect |
|---|---|---|
| `needs_devops` | brainstorm · designer · implement · test | one devops wave (a log fetch included), then re-spawn the asker with devops's output verbatim |
| `approval_required` | brainstorm | the approval gate is on for this task |
| `recommend_scan[]` non-empty | brainstorm | one scout per entry, re-spawn brainstorm with `scout_results_refs[]` |
| `needs_repro` | brainstorm | `test mode=script` runs `repro_request`, output passed back verbatim |
| `second_opinion_request[]` non-empty | reviewer, first pass | main thread spawns every requested agent in one message (`refs/roles/reviewer/second-opinion.md`); each result is saved as `reviews/annex-<n>.md` and goes with the review in `review_paths[]` to `error-batch`; no reviewer re-spawn. Unavailable: record `second_opinion_skipped`, never block |

Reviewer's `verdict` (`pass` · `needs_changes` · `blocking`) is a separate vocabulary: `needs_changes` and `blocking` go to one brainstorm error-batch, never straight to implement.

# Gate procedures

Each approval covers one step, never the next. Gates and irreversible actions are the only stops.

**Clarify.** Surface `user_questions[]`: at most 5, most important first (`refs/roles/brainstorm/intake.md`). **Approval.** Show `candidates[]` and wait for the pick; fires on `approval_required`: L3 work, and in L-cfg a structural change only; never for L1, L2, L-inv, `error-batch`.

**Plan gate (L3, always on).** After `openspec validate <change> --strict` and `agent-hub check plan <change>` pass, ask "Plan ready — approve to start implement?" with the `plan.vi.md` overview and the first wave's tasks (a `spec-convert` result is approved here too). Options: `Approve & implement` (Recommended) | `Edit plan` | `View plan details` | `Cancel`, shown in the reply language. Approve: stamp, then wave 1. Edit: `brainstorm mode=plan-write` with the notes; a plan edited after the stamp is approved again. Implement `plan_not_approved` means an unstamped plan: run this gate; a user who runs unapproved gets a bypass entry `approval-gate`. Only the user's explicit "no plan approval needed" skips it.

**Approval stamp.** `agent-hub check plan <change> --approve "<user words verbatim>"` writes `approval.md`: the words and a hash over the sorted `(task id, Files)` pairs and the bytes of the `specs/**` deltas. Scope only: rewording `design.md` or `plan.vi.md` keeps it; a new file, task or requirement breaks it.

**Hedged approval is not approval.** A reply with a condition or doubt ("ok but...", "probably", "if the tests pass", "maybe", in any language) leaves the gate closed: nothing is stamped or started, and main asks once more naming the doubt; a second hedge is the same open gate. Plan, final and devops gates, every permission mode.

**Final gate.** Once per run (L-cfg: per batch), after review and test. 1. One implement spawn per wave, the closeout in the last, no stop between waves; a checkpoint the design names runs `test mode=script` (`refs/roles/test/checkpoint.md`). 2. One message over the whole run: `reviewer mode=independent` (blind: only the changed paths, the review path and, after a fix round, its previous review; no plan, spec, handoff or user request) and `test`. 3. Red (`needs_changes`, `blocking`, `gate: RED`): `brainstorm mode=error-batch`, one implement fix-round spawn, step 2 over the fix; `cap_reached: true` is `needs_user_decision`. 4. When the last round is green or yellow and `close_check` is PASS, ask once "<change> done — approve?" showing the diff summary and test report per task, the reviewer's verdict and, apart, each annex finding with its triage result, the seven Definition of Done items (`refs/closeout.md`), the rulings list and `meta.pending_user_changes[]`. Options: `Approve` (Recommended) | `Request changes` | `View full diff` | `Stop`. 5. `Request changes`: once per run, a round `source: user-final-gate` outside the cap, then fix and step 2 over that diff; red inside it: roll back that round, accept partial or a new plan. `Stop` saves state. 6. After `Approve` and the wave commit, a finish menu once: `Push and open a PR` (Recommended, devops) | `Merge locally` | `Keep the branch`; discarding needs the user to type `discard <branch>`. No skip condition.

**Wave commit.** Each wave's implement spawn ends with one local commit per changed sub-repo, never pushed. After `Approve` one implement spawn with `wave_commit: [<wave_id>, ...]` does bookkeeping only: ticks tasks with their SHAs, adds review rows to `docs/reviews/INDEX.md`, runs the sweeps of `refs/artifact-layout.md § The cleanup gate` and, in L3, `openspec archive <change> --yes`. No plan: one `cmtmp_sweep` spawn.

## Rulings ledger

At the final gate main thread lists every `Ruling:` line (format: `rules/core.md § Ask, never guess`) in the reply, before any cleanup.

<!-- owned:begin id=sp-rulings-head -->
Upstream text (obra/superpowers, MIT):
<!-- owned:end id=sp-rulings-head -->
<!-- vendored:begin id=sp-rulings-list src=obra/superpowers@22f0b463e7a5e579904dd6211a520321035526f7:skills/subagent-driven-development/references/final-review.md#L35-L42 licence=MIT -->
Before you delete anything, collect every ledger line containing `Ruling:` —
preflight rulings, parked findings, breaker adjudications, all of them — into
your final message under "Rulings I made", in the order you made them, each
with what it costs if wrong. The list is exhaustive: if the ledger holds a
ruling, the list holds it. That list is the only place the decisions you
took on your human partner's behalf reach them — they read it and rework
whatever you got wrong. A ruling that dies with the workspace was a decision
made in secret.
<!-- vendored:end id=sp-rulings-list -->

## Bypass record

A gate that applies and is skipped (a review exemption of `refs/lanes.md`, or the user's words) makes main append one entry to the nearest `{plan_dir}/errors.yaml` (else `docs/errors/{session_id}.yaml`): `source: gate-bypass`, `pattern` (`review-layers` | `final-user-review` | `orchestrator-first` | `approval-gate` | `plan-review` | `test-pass` | `fast-lane`), `when` (ISO date), `by` (the user's words verbatim, or the exemption id), `task_ids[]`, `wave` (or null). A gate that does not apply writes nothing; implement appends `fast-lane` itself, `by` naming the conditions met. Main thread doing a worker's work appends `source: main-thread-violation`, `pattern: orchestrator-bypass` there too.
