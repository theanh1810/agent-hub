# Lanes
<Owner: rules/core.md § Routing>
<Read when: picking a lane, a risk flag turning on or a new request during a run, checking the fast-lane conditions or a review exemption, or adding an add-on spawn>

---

The risk flags R1 to R8 and the lane table are in `rules/core.md § Routing`; this file holds the detail they cannot. Main thread writes each flag that is on, with one line of evidence, into the first brief, then takes the first lane that fits and never weighs two. The lane sets the documents and the stops; the flags set the steps. A blocking status preempts any spawn order (`refs/gates.md`). An approved plan runs straight through: only the gates and a blocking status stop it.

Spawn cap (RAM): at most 3 subagents or `claude -p` runs at once; wait for one to finish before spawning the next. The user may raise the cap in words; `hooks/spawn_cap.py` enforces it (`AGENT_HUB_SPAWN_CAP`, default 3), and 8 across all sessions of the machine (`AGENT_HUB_SPAWN_CAP_TOTAL`).

## Docs lanes

L2 small, L-cfg and L3 produce the docs set of `refs/docs-catalogue.md`: they start with `agent-hub-ba:ba-user` mode start (the text sources; when each PDF is built: that file), every later brief carries `lane:` and `docs_dir:` (L3 also `plan_dir:`), and after the final-gate `Approve` `ba-user` mode end runs before the archive (`refs/closeout.md § End of a run`, step 8). The user confirms the done items before the first implement spawn, and closes the feature after its merge and dev try-out (`refs/docs-catalogue.md § Done items and the feature record`). Exempt lanes: `refs/docs-catalogue.md § Lanes and steps`.

## L0 answer

Nothing outside the conversation is touched: reading back what was said, asking the user, or a teaching, thinking or interview conversation the user asks for. Main thread answers.

## L1 fast

Main thread makes the edit itself only on the user's direct override (`rules/core.md` G07) and when all five hold: (1) at most 5 files; (2) the user's message already says what to change; (3) nothing `rules/core.md § Ask, never guess` lists as must-ask; (4) no shared route, schema or contract changes; (5) the project's test command, when one exists, passes before the first edit; a red or unrunnable baseline sends the request to the normal route with the failing test's name, and nothing is edited. One in doubt: the normal route; a condition that stops holding during the edit sends the request back to the normal route before anything more is edited, the files already edited named in the brainstorm brief. The files the user's message names are the scope. Main thread runs a light check (syntax or type check of the changed files), appends one bypass record `pattern: fast-lane` (`refs/gates.md § Bypass record`), writes the adhoc record from `templates/adhoc/adhoc-record-template.md` and runs the closeout inline (`refs/closeout.md § End of a run`). No brainstorm, review or test, and no spawn.

## L2-direct

Main thread designs and edits a feature or bug itself only on the user's direct override (G07) and when all six hold: (1) at most 3 files, tests included (the paths of the final diff); (2) one concern done in sequence, with no part that could run apart from another; (3) after at most one clarify round, nothing on the must-ask list of `rules/core.md § Ask, never guess` is open; (4) `mcp__gitnexus__impact` on each symbol to change shows no `d=1` caller outside those files, and no route, schema or contract changes; (5) no `needs_design` trigger and no structural change in the sense of `§ L-cfg no-plan`; (6) a bug is reproduced, before any fix, by a test that fails on the unfixed code (`red_before_fix`).

- Before the first edit main thread writes the record (`docs/brainstorm/{slug}.yaml`) with `lane: L2-direct`, each condition with its evidence (the `impact` result; for a bug the failing test's command and exit), `acceptance[]` and `flows:` (shapes: `refs/roles/brainstorm/modes.md § plan-write`); for a bug also `causal_chain[]` and `affected_surfaces[]` (`refs/roles/brainstorm/root-cause.md` steps 11-12), with the sibling paths `impact` and a search for other writers of the same table or state find; a sibling path outside the files of condition (1) that shares the defect breaks condition (1). Test receives the record as `record_ref`; the reviewer gets only what `refs/closeout.md § End of a run` step 5 copies from it; the acceptance tests follow `refs/roles/implement/sources.md § Acceptance tests`, main thread in implement's place.
- Main thread reads only the files of condition (1) and the lines a tool result cites, and spawns no scout; a question those files cannot answer is a broken condition.
- A broken condition, the soft-stop count of `refs/turn-budget.md § The ceiling` reached by main's tool calls between the lane pick and a green gate, a third failed attempt at one check, or an acceptance test changed after its freeze sends the change to the normal route (the next lane of `rules/core.md § Routing` that fits) before anything more is edited; the brainstorm brief names the files already edited and the record.
- Main thread first runs the acceptance freeze check and the by-name run of `refs/closeout.md` step 2, then the gate of `refs/roles/implement/sources.md § Running the checks` itself, its log in `.cm-tmp/{task_id}/gate.log` (`{task_id}` as `refs/artifact-layout.md` reads it with no plan), and writes its exit, log path and verdict lines under `gate:` of the record; then the rest of the closeout inline, `reviewer mode=independent` and `test` in one message, and the final gate (`refs/closeout.md § End of a run`).
- A red round goes to `brainstorm mode=error-batch` (`refs/error-loop.md § The cycle`); main thread applies that round's `fix_list[]` itself as `refs/roles/implement/sources.md § Fix round` states, in place of the cycle's implement spawn. A second red round leaves the lane: its fix is an implement fix-round spawn.

## tweak

No flag is on and the change is at most 5 files, tests included. One implement spawn edits, runs the related tests and the test-integrity check, and makes one local commit on a feature branch; no brainstorm, documents, plan or final gate of its own. Review and the full suite come with its batch (§ Batch). More than 5 files with no flag: L2 small or L3 by size, brainstorm first.

## spike

The user wants to learn something, not ship it. One `implement mode=prototype` spawn takes its own slot (`agent-hub worktree new spike/<name>`) and has 45 minutes; at the limit it returns what it knows. No documents, review or final gate. The result is an answer with its evidence, and the user picks keep, drop or build. A `spike/*` branch is never merged: build is a new request, routed by its own flags and written test-first. `agent-hub worktree release <slot>` frees the clean slot; the branch keeps its commits.

## hotfix

Production is broken. In order:

1. `devops` names the rollback.
2. `implement` writes the failing test, then the smallest fix; a cause nobody has shown is R5, so `brainstorm` finds it before this step.
3. `reviewer` and `test` in one message over the frozen fix: `test` runs the related tests, then the full suite once on that build.
4. The user's yes to the deploy, asked with the rollback, the review verdict and the test result.
5. `devops` deploys and runs the smoke test.
6. The spec debt line (`rules/SDD.md § 10.2`) and the documents, after the deploy.

One fix loop: a second smoke failure stops with `hotfix_breaker: true`, rollback first.

## L2 small

At most 6 files in one repo, not a tweak; a contract, route or schema change (R1) of that size belongs here. The flags name the steps: `brainstorm` on R1 to R5 or when no flag is on (R4: the acceptance written before any code), `designer` on R6, `devops` on R7, then implement (`mode=simplify` as its last step) with the related tests. With R1, R2, R3 or R8 on, `reviewer` runs before the commit, and `test` beside it over the same frozen state when R1, R2 or R3 is on and a user flow changed; otherwise both come with the batch. Then the final gate (order and owners: `refs/closeout.md § End of a run`). No plan files, plan gate or stamp. With R1 on, brainstorm returns the approach with `approval_required: true` and the user approves it once, before the first edit; with R1 off the approval gate fires only when brainstorm raises that flag. That one approval does not cover a destructive migration, which keeps its own yes, backup and rollback (`rules/core.md § Safety`). A bug whose cause is not shown is R5: brainstorm finds the root cause; implement applies the analysed fix and diagnoses nothing. After `Approve`, on the user's word, `devops` pushes the branch and opens the MR once the batch is closed; the user merges. Which runs get a flow drawing: `refs/diagram.md § When`.

## L-cfg no-plan

The lane row is in `rules/core.md § Routing`. Brainstorm returns the design and numbered steps in its record under `docs/changes/<id>/` of the `.claude` workspace; scope travels as `binding_scope`, rulings in the handoff and the ledger. No plan files, plan gate or stamp. The approval gate fires for a structural change only. Structural means the change adds, removes, renames or merges a file under `agents/`, `skills/`, `commands/`, `hooks/`, `refs/`, `rules/` or a store row; or changes who does what (a role's duty, a lane row, a gate, a status, a `needs_*` flag, a spawn order); or adds, removes or inverts a must / must not / only when sentence. Wording that keeps the meaning, a pointer or path, a number a check verifies, an example, or a duplicate cut to a pointer is not structural.

## L3 planned

Every other project: complex, more than 6 files, or cross-system. Brainstorm runs clarify, candidates, the approval gate, then writes the plan (`refs/plan-lane.md`). Before the plan gate only machines read it: `agent-hub check plan openspec/changes/<change>`, which runs `openspec validate --strict` itself (`refs/plan-lane.md § Checks before the gate`); no reviewer reads a plan. An L3 run closes as its own batch. Then the end-of-run sequence of `refs/closeout.md § End of a run`: implement per wave, one `implement mode=simplify` that ends with the closeout, `test` and one `reviewer` pass blind to the plan, the final gate, archive after `Approve`.

## L-inv

A question, lookup, root-cause or read-only audit (in `.claude` or the agent-hub repo too); no file edit. Brainstorm, with `scout` or `research` per `recommend_scan[]` entry; the synthesising brainstorm runs in a later wave than the scan wave.

## L-ops

Anything leaving the working tree goes to `devops`, whatever the size: SSH, deploy, rollback, restart, `docker`/`kubectl` on a host, host logs, DNS, certificates, a migration against a deployed database; at a plan's end, branch integration, the PR and worktree cleanup; after devops reports a PR merged, it runs `agent-hub worktree-reap --apply` in a parent project (`refs/artifact-layout.md § Parent project and worktrees`). An implement run that needs a deploy returns `needs_devops`. The user's yes comes before each irreversible step.

# Batch

A change reviewed with the batch is committed locally and stays off the base branch. A batch closes at 5 such commits, at one day from the first, or before any push, merge or deploy, whichever comes first: one `reviewer` over the whole range, one `test` with the changed flows, one full suite on the final build, then the user's Approve at the batch gate: `approve batch <sha>`, typed in any interactive Claude Code session once `agent-hub batch close` has recorded its request (`scripts/batch.py`). R1, R2, R3 or R8 never waits for the batch: its review comes before its commit.

# During a run

- **A flag turns on:** the agent that sees it stops editing and returns the flag with its evidence. Main thread runs only the steps that flag adds; finished work, the lane word and the documents already owed stay. A passed step runs again only when a file it covered has changed. R1 also stops at the approval gate before the next edit.
- **A flag turns off** only before the first edit, on evidence. While it is on, its steps run.
- **More files than the lane holds:** the next lane of the table that fits, finished work kept.
- **A new request:** route it by its own flags. It starts at once, within the spawn cap, when its files do not overlap those of the running work; otherwise it waits for the running wave to end.

# Kept in every lane

No lane, flag, batch or hurry drops one of these, tweak, spike and hotfix included:

- the must-ask list, and the user's yes for every step that cannot be undone (`rules/core.md § Ask, never guess`, `§ Safety`);
- the test-integrity check on every commit, and the frozen acceptance tests (`refs/closeout.md`);
- the secret and env guards (`hooks/env_guard.py`, `rules/core.md § Safety`);
- a failing test before a bug fix (`red_before_fix`);
- review and tests before the merge for R1, R2, R3 and R8;
- one full suite on the final build before a push, merge or deploy;
- the rollback named before a deploy;
- a reviewer independent of the author, and at most 2 fix rounds.

# Spawning

Parallel when `depends_on` is empty, all in one message; sequential otherwise.

**No-spawn fallback.** `Agent` unavailable, or a session started with AGENT_HUB_DIRECT=1: main thread does the work and records the limitation under `Risk`. Never invent a worker's output.

# Add-ons

| Flag | Effect |
|---|---|
| `needs_design` | R6: a `designer` wave, then brainstorm `mode=design-followup` when brainstorm is one of the run's steps, else implement. FE only: a new screen, flow or component. Spacing, colour and size alone, copy of at most 2 strings, internal state logic and a CSS bug with no design decision go to implement; designer states an API constraint, brainstorm fixes the shape |
| `recommend_scan[]` | one scout per scout-form entry, one `research` per `kind: research` entry, then brainstorm again with `scout_results_refs[]` |
| `needs_repro` | the stated command is run by `test mode=script`, output passed back verbatim |
| `needs_prototype` | brainstorm's own question, answered by a run of § spike, then brainstorm; no gate, at most one per change |
| `second_opinion_request[]` | specialists and/or Codex, one spawn each (`refs/roles/reviewer/second-opinion.md`) |
| a red result | brainstorm `error-batch`, implement, retest (`refs/error-loop.md`) |

# Reviewer exemptions

Every change made by an `implement` spawn gets one code review, after the last implement spawn: before its commit with R1, R2, R3 or R8 on and in a hotfix, L-cfg and L3, otherwise with its batch (§ Batch). Three exemptions, none inferred: (1) `skip_review: true`, set by brainstorm from the kind of edit; in `~/.claude` only for at most 3 changed lines (python `difflib`, each non-equal opcode counting max(removed, added)) that are a spelling fix, a path, a pointed-to line number or a number `python3 tools/check.py ruleset` (agent-hub repo only) checks; a change to who does what, must / must not / only when, or a rule added or removed is reviewed at any size; (2) docs-only with no code surface (in `~/.claude`, files under `docs/`); (3) a hotfix where the user said "ship without review", phrase verbatim. A taken exemption is a bypass record.

# Edge cases

- **Partly green wave:** run the next wave for tasks that do not depend on the failed one; a failed task that wrote a shared contract, schema, route or migration stops the whole wave. A run with a red task closes `partial`.
- **Reviewer and implement disagree:** one exchange with evidence, then `needs_user_decision`; a `security` finding stands until the user clears it.
- **A contract across repos:** brainstorm covers every consumer; one change, tasks tagged per repo; the tolerant side ships first (consumer, producer, consumer drops the old shape).
- **Returns:** read each parallel return and the conflicts between them; read "done with concerns" first; resume `in_progress` from `remaining_task_ids[]`, never restart.
- **Questions:** a `needs_user_input` return waits while another spawn of the same wave is still running and no pending spawn depends on its answer; main thread then collects the open questions of those returns and asks them as consecutive rounds, one issue per round within the limit of `rules/core.md § Ask, never guess`; two issues are split into two rounds, never mixed into one. A question the next spawn depends on is asked at once.
- **Silence:** at each turn main thread takes, a background spawn that has returned nothing and whose checkpoint (`refs/turn-budget.md`) has not changed for 15 minutes is reported to the user at once: the agent, the minutes elapsed, and its checkpoint's `phase` and `next_step` (no checkpoint yet: the task its brief names). Main thread stops or re-spawns it only on the user's word.
