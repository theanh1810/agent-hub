# Recording a change, and closeout
<Owner: rules/core.md § Load when, row "closing a run">
<Read when: a task finishes, and again when the run that produced a diff ends>

---

## Recording What a Change Did

Every code change leaves a readable trace, including when there is no plan.

| Kind of work | Recorded in |
|---|---|
| A task of an L3 plan | its checkbox in `{plan_dir}/tasks.md`, ticked by the wave's implement spawn (`agent-hub tick`); the change commit SHA (one per change) in the devops change-commit handoff; the six answers below in that commit body (`templates/commit/EXAMPLE-commit.md`) |
| L1, L2, L-cfg (no plan) | the adhoc record (the adhoc row of `refs/artifact-layout.md § Where writing is allowed`; template `templates/adhoc/adhoc-record-template.md`) |
| tweak | the body of its one commit (`refs/roles/implement/close-task.md § Tweak close`), no record file |
| Any diff of 50 lines or more | plus a review section in `review.md` (`refs/review-trail.md`) |

What a change touches (tables, columns, stored files, API fields, screens) is the section "Dữ liệu và màn hình bị ảnh hưởng" of `plan.vi.md` (`refs/plan-lane.md`); a run with no plan has no such section.

## Who writes it, and when

A run's errors are recorded in batches by `agent-hub ledger`, which a spawned `test` agent runs after each review-and-test pass (`refs/error-loop.md § The cycle`); brainstorm (`mode=error-batch`, `refs/roles/brainstorm/error-batch.md`) analyses a red round. A task's record is written by the agent that ran it (implement, devops, test or reviewer) the moment it finishes. A fix-round spawn appends to the record of the task its `fix_list` entry names; an entry naming no task goes to the commit body with its `errors.yaml` entry id.

## What every meaningful change answers

Not "fixed bug X". Six questions:

1. **What changed**: the file plus the function or line.
2. **The old code**: the actual excerpt, short.
3. **The new code**: the excerpt.
4. **What the change does**: how the new mechanism works and differs, not the diff retold.
5. **Impact**: what the user sees differently, what else is touched, whether a migration, restart or re-login is needed.
6. **Benefit and cost**: the concrete gain and the price paid. An empty cost means the trade-off was not thought through.

Quote the code, do not describe it (too long: `file:line`); one entry per meaningful change, a bulk rename one entry; `before` and `after` stay verbatim code. Reviewer: a missing cost, or a description with neither before nor after, is `category: result_write_back`, 🟠 (`refs/roles/reviewer/taxonomy.md`).

# Closeout: every flow ends the same way

A run with a diff is not finished when the code works: four artefacts went stale the moment it landed (the code graph, the task boxes in `tasks.md`, the spec, memory), and stale ones do not fail loudly. Owner: the last agent to touch code or infrastructure; the closeout is the last step of the last implement spawn of the run (L3: the `mode=simplify` spawn) and of every fix-round spawn, and with no plan whichever agent made the change runs it inline before it returns (in L1, main thread, before its reply); a tweak runs `refs/roles/implement/close-task.md § Tweak close` instead of the steps below; where it sits in the run: § End of a run.

## The five steps, in this order

| # | Step | Command / target | Why the order |
|---|---|---|---|
| 1 | Reindex GitNexus | `mcp__gitnexus__detect_changes(scope='unstaged')`, then `gitnexus analyze --force --skip-skills --index-only` in each sub-repo's git root; cross-repo: `mcp__gitnexus__group_sync`. In a linked worktree: `detect_changes` with `worktree`, no analyze and no `group_sync`, record `n/a - linked worktree, main checkout's index` (`skills/gitnexus-flow/SKILL.md` § In a linked worktree). A diff touching only `~/.claude` records `n/a - ~/.claude is never indexed (skills/gitnexus-flow Rule 2)` | Below cites symbols |
| 2 | Verify the diff is the planned diff | `detect_changes` against the union of the `Files:` of `tasks.md` (no plan: `binding_scope.files_allowed[]`); `unplanned_paths` = changed paths minus those minus implement's `baseline.dirty_paths`. Also `agent-hub secret-scan {plan_dir}/`: exit 1 blocks closeout until redacted; the exit goes under `## Validation`. A diff touching a rule file also runs `python3 tools/check.py ruleset` (agent-hub repo only); its last line is `ruleset_gate`, else `n/a - no rule file in the diff`; anything but N/N is not done. When a handoff names acceptance tests (`refs/roles/implement/sources.md § Acceptance tests`; their paths: the files of every `extra.acceptance.files[]` of the run), their freeze check runs before the project gate, then `agent-hub freeze check <id> --restore` and `scripts/test-integrity.py --base <baseline> --frozen <list>` (`exit` in `closeout.test_integrity`; the test gate returns `test_integrity` too) (`agents/implement.md` Workflow step 8): each file's working-tree `sha256` equals the one in `agent-hub freeze list`. A changed file is restored to its freeze with `agent-hub freeze check <id> --restore` (nothing is committed; the restore is recorded as `restored, uncommitted change`) and named under `## Risks`; in L2-direct it also leaves the lane (`refs/lanes.md § L2-direct`). It is never routed as `acceptance_test_change`, which is implement's claim that an item is wrong. Then the acceptance tests run by their `test_name`s: the runner reports one pass per item and no skip or deselect, else the run is red and fixed in the code like any red check; then the gate. The two results and each restore (`restored, uncommitted change`) are `acceptance_frozen`. In an L3 run it also runs `agent-hub check plan <change-dir> --stamped` (a stale stamp: the scope moved after approval, back to the plan gate), and last builds the review packet: `agent-hub review-packet {plan_dir} --round {round} --base-ref <target branch> --diff-only-out {workspace_root}/.cm-tmp/{plan_id}-r{round}-independent/diff-r{round}.md` (the base of each path: § End of a run, step 3); a fix round's re-run adds `--base-dir ~/.claude-backups/{plan_id}/fix-r{round}/`, the copies the fix-round spawn took of its `fix_list[].files[]` before editing; exit 1 goes to the reviewer, exit 2 fails closeout | Unnamed files are scope creep |
| 3 | Verify the records are written | every finished task is ticked, an open one carries `(partial: <note>)`, and the change commit SHA is in the devops handoff after `Approve` (§ Recording What a Change Did); an `accepted_partial` test (`refs/error-loop.md`) does not stop the run closing. A gap: write it now and report it | Checks, not writes |
| 4 | Sync the spec (when `spec_required: true`) | a business rule found mid-run already went to brainstorm as `blocked_needs_spec` and sits in the change's delta; a hotfix's repaid spec-debt lines are listed under `## Changes / Plan` for brainstorm to tick. The archive is main thread's, after the final-gate `Approve` (`refs/plan-lane.md § Close`) | After step 3 |
| 5 | Update memory, then clean up | durable outcomes only to claude-mem (below) and, when brainstorm read it, the project memory file (`skills/context-memory/SKILL.md` § Save trigger; in `~/.claude`, the harness auto-memory dir, one fact per file plus its index line, permission prompt kept); drop the run's task database with `task-db.sh drop <project> <task>` (`plugins/agent-hub-local-services/refs/local-postgres.md`); then the cleanup gate for this spawn's task folders (`refs/artifact-layout.md § The cleanup gate`, items 1-4); the closeout, backup and worktree sweeps run at step 10 of § End of a run (right after the change commit when one is due, else alone, by the owner that step names), and in L1, which has no final gate, here | Memory last: what shipped |

Steps 1-3 run on every run with a diff except a tweak; step 4 when `spec_required: true`; step 5's memory half only on a durable outcome, its cleanup half always.

## End of a run

The only statement of the order. Nothing a reviewer or a fix round may still read is deleted before the user's final-gate `Approve`: every sweep runs at step 10, after the one change commit when one is due (no commit due: step 10 alone).

L3:
1. **implement**, one spawn per wave, no stop between waves: per task, the pre-edit backup (every repo), the edit, checks, freeze, no commit; before it returns, the spawn ticks its finished tasks and hands over the wave tree (`refs/roles/implement/close-task.md § Write the result`); `.cm-tmp/{task_id}` and the backup stay. A checkpoint the design names runs `test mode=script` after its wave.
2. **implement**, one `mode=simplify` spawn: simplify over the whole run's change (`refs/roles/implement/close-task.md § Simplify`), the tests again, the gate, then closeout steps 1-5, the flow drawing checked against the code before step 5 (`refs/diagram.md`).
3. **same spawn**, last command of step 2: the review packet. The base of each path is `git show <target branch>:<path>` of the git work tree holding it (the workspace root, or the sub-repo the path lives in); in no git tree, the pre-edit backup `~/.claude-backups/{plan_id}/<first task id>/<path>`; neither: a `NO BASE` row (exit 1, filed 🟠 by the reviewer). With no change folder the spawned agent runs `agent-hub review-packet docs/changes/adhoc/<date>-<slug> --round 0 --files <path,path,...> --root <workspace root> --base-ref <ref> --diff-only-out <path>` (add `--task-id <id>` when the pre-edit backup folder is not `1`).
4. **main thread** checks the `closeout` block (§ Verification and enforcement).
5. **main thread**, one message, only when the `extra.gate` of the implement spawn just before this step (L3: the `mode=simplify` spawn; L2 and L-cfg: the one implement spawn; after a fix: the fix-round spawn) has `exit` 0: `reviewer mode=independent` with the diff-only file as `plan_snapshot`, `machine_gate` set to that `extra.gate.lines[]` and `acceptance[]` copied verbatim, one `{id, text}` per item of the record's `acceptance[]` (`design.yaml` in an L3 run), `text` written `GIVEN <given> WHEN <when> THEN <then>`, and `test`. A non-zero or missing `extra.gate` re-spawns implement for the gate with its `FAIL` lines and the log path; no ledger round and no reviewer run on it.
6. Red: **brainstorm** `mode=error-batch`, then one **implement** fix-round spawn: copies of its `fix_list[].files[]` to `~/.claude-backups/{plan_id}/fix-r{round}/`, the fix, the closeout with `--base-dir` set to that folder; no sweep. Then step 5 over the fix.
7. **main thread**: the final gate (conditions and options: `refs/gates.md § Final gate`). `Stop` sweeps nothing.
8. **main thread**, after `Approve`: in a docs lane first the one hand-over: `ba-user mode=end`, then every required PDF built once with `agent-hub docs build --docs-dir <docs_dir> --doc <id>`, in the order `yeu-cau`, `ke-hoach` (only with a `plan.vi.md`, adding `--source <its path>`), `ban-giao`, since the last two print the `yeu-cau` version; a document that already has a version also takes `--note <line>` (`refs/docs-catalogue.md § Version scheme`). Then, in a docs lane, link the evidence files and run `agent-hub feature check <docs_dir>` until it exits 0 (`refs/docs-catalogue.md § Done items and the feature record`); in an L2 run reviewed with its batch, evidence recorded `batch` passes it before the change commit. Then `openspec archive <change> --yes`, only when every task box is ticked or marked `(partial: <note>)` (`refs/plan-lane.md § Close`).
9. **implement**, one spawn `after_approve: true`: the `docs/reviews/INDEX.md` rows and `docs/deferred-backlog.md` lines only, no sweep; in a docs lane then `agent-hub docs clean` (it removes only files the hub generated; never pass `--whole-workspace`, that flag is the user's alone, `refs/artifact-layout.md § The docs clean allowlist`), its `WOULD REMOVE` and `KEEP unknown` lines into `cleanup:` (a `KEEP unknown` file is never deleted by hand: name it to the user, D7 stays red while it sits in the docs set), `agent-hub docs clean --apply`, and `agent-hub check docs <docs_dir> --stage end`; in a parent project `agent-hub worktree-reap --apply` (`refs/artifact-layout.md § Parent project and worktrees`), its `KEEP` lines into `cleanup:`.
10. **devops**, one spawn after step 9: `agent-hub freeze check <id> --require` (`<id>`: plan_id when a plan exists, else task_id; exit 1: stop, commit nothing, sweep nothing, return so main thread asks the user; a run that froze nothing (no implement `extra.acceptance`, or every one null; L1 always) skips the check and writes `Acceptance: n/a`; the id is the one implement froze under); `git add` of the planned paths only (the union of every task's `Files:`, the `openspec/` change paths, the bookkeeping files; never `git add -A`); one change commit on `feat/<change>` (`refs/roles/implement/close-task.md § Commit`); right after it the closeout sweep, the backup sweep and the worktree sweep, which also prunes worktree metadata whose folder is gone and that has been idle for a day (`refs/artifact-layout.md § The cleanup gate`); return the commit hash and the sweep counts. In a docs lane main thread then records it with `agent-hub feature link` (`--repo --branch --commit`); a PR, a merge, a push to the base branch and the close need that commit recorded and, for `batch` evidence, under a closed batch.
11. **main thread**: the finish menu; when the brief carried `requirements_doc`, it offers `/ba end` (`agent-hub-ba/refs/document.md § 3`), main thread building `delivered` from the final reply and the records.
12. **main thread**, in a docs lane, once the branch is merged and tried on dev, in this session or a later one: close the feature (`refs/docs-catalogue.md § Done items and the feature record`). Until then the final reply names it as open.

L2 and L-cfg (L-cfg once per batch): brainstorm; one implement spawn that ends with simplify, the gate and the closeout (inline, no plan); then steps 5-9, 11 and 12, step 8 with no archive; step 10 commits for L-cfg in a git repo, once per batch after that batch's `Approve` (one commit), and for L2 when its review comes with the batch or the user asked for a commit. An L2 run with R1, R2, R3 and R8 all off skips steps 5 and 6, since review, `test` and the full suite come with its batch (§ Closing a batch): its gate runs `agent-hub test related` in place of `test full`, the final gate names all three as owed, and the step 10 commit carries `Review: batch`. Step 10 with no commit to make (L2 reviewed in its run with no commit request, L-cfg with no git, L2-direct with no commit request) still runs its sweeps and nothing else, after `Approve` and never before it (a reviewer may read what they delete): the closeout, backup and worktree sweeps (the worktree sweep is n/a with no git); devops runs them for L2 and for L-cfg with no git, main thread inline for L2-direct (a main-thread stand-in, `refs/lanes.md § L2-direct`). In L1 and L2-direct a commit is made only when the user asked, one commit, by main thread inline after `Approve` (L1: after its closeout) through step 10's commit path, the freeze check and the Acceptance and Refs lines included. L2-direct (`refs/lanes.md § L2-direct`), on the user's direct override: main thread stands in for brainstorm and implement and runs the gate and the closeout inline, the L2 drawing of `refs/diagram.md § When` included; the record's `gate:` stands for `extra.gate` in step 5; then steps 5-7, 9 and 11, main thread applying the first red round's `fix_list[]` in step 6. L1 has no review and no final gate: main thread runs the closeout inline and writes the `closeout` block under a last heading `## Closeout` of the adhoc record; its step 5 runs every sweep.

**Definition of Done**: (1) every task is ticked, or its open line carries `(partial: <note>)`; (2) every `Covers:` scenario has evidence in test's report and its `by_kind` shows each kind run or waived; (3) the planned tests are green; (4) no 🔴/🟠 finding is open; (5) every 🟡 finding is in the ledger (`deferred_errors[]` of `errors.yaml`); (6) the closeout steps are done; (7) the user approved at the final gate. The bar also asks: migrations, config and feature flags are accounted for; backward compatibility is kept or the break named; observability is in place where the change needs it; the rollback is stated. Closeout step 3 proves 1, 2 and 6; the final gate preview shows 3-5 from the last pass and `close_check` (`refs/gates.md`); 7 is the gate itself. These seven close the run; a feature of a docs lane is done only after step 12. A run reviewed with its batch meets 2, 4 and 5 at the batch close.

**Test cases by type.** The report ends with `## Test case list` (one row per `case_results[]` entry of test's return, copied: id, covers, layer, kind, result, planned yes or no, `req`; a `cases.md` id missing from it is a gap), then `## Test cases by type`: one row per kind of `refs/roles/test/cases.md § Kinds`, columns `pass | fail | skip | waived`, then a row per `nfr` present, copied from test's `by_kind`, never recomputed.

## Closing a batch

A spawn that commits with `Review: batch` returns the line `agent-hub batch status` prints. Main thread starts the close when that line says `due`, or before a push, merge or deploy of the branch (`refs/lanes.md § Batch`):

1. **test** `mode=script` builds the review packet over the open range with the no-change-folder command of § End of a run step 3: `--base-ref` is the parent of the oldest commit `batch status` counts, `--files` the paths of `git diff --name-only <base>..HEAD`.
2. **main thread**, one message: `reviewer mode=independent` on that diff-only file, and `test` with the changed flows and `agent-hub test full` in each package the commits touch, on a clean tree at HEAD.
3. Red: § End of a run step 6. `devops` commits the fix on the branch with the `Refs:` and `Review: batch` lines (a fix with R1, R2, R3 or R8 on is reviewed before that commit), then step 2 runs over the fix, its full suite on the new HEAD.
4. **Batch gate**, main thread, in plain text and not a form: the commits, the verdict and the test result, then ask the user to type `approve batch <sha>` as the whole message, `<sha>` being HEAD. Only that message records the Approve, and never from a headless run (`claude -p`, SDK); a later commit needs a new one.
5. **devops** runs `agent-hub batch close` in the package folder of the full run. It refuses without that Approve, a clean tree and a green full run of it from the last 24 hours, and names what is missing: return that line. Once closed, devops reindexes (closeout step 1) and runs the sweeps of step 10; the push, MR or merge the user asked for may follow.

## What goes into claude-mem at closeout, and what does not

At most three entries per run, via `mcp__plugin_claude-mem_mcp-search__save_memory`; more means transient detail is being saved as durable fact. A change to a counted lesson (a new sighting, `draft`, `stage`, `promoted_to`) is an `agent-hub lesson` ledger command, saves nothing and does not count toward the cap (`skills/context-memory/references/dedup.md` § Lesson counter).

Save: a root cause confirmed by a regression test failing before the fix (`red_before_fix`) and passing after, with `file:line` · a named reusable pattern with `file:line` · a pitfall that cost a real error loop, error verbatim · an architecture decision the user approved at a gate · a counted lesson, at count 1 as a candidate. Never save: a guessed root cause · the diff, file list or task summary · anything already in the change folder or `errors.yaml` · secrets, tokens, credentials, customer data, raw logs.

Search before saving (`mcp__plugin_claude-mem_mcp-search__search` on the subject); a near duplicate is updated (a changed save), a changed fact is a new save whose text begins `supersedes <old id>: <reason>`. Format: `skills/context-memory/SKILL.md`.

**Count a lesson, pick up, promote** (`dedup.md` § Lesson counter). One search for `recurring_pitfall` entries at `stage: candidate` with `count` of 3 or more and no `declined` date newer than their last `seen` picks up what the auditor raised; each is promoted by scope and reader:

| Scope | Reader | Written to | Asked first |
|---|---|---|---|
| `project` | main thread | one line in the workspace's harness auto-memory; the permission prompt stays | no |
| `project` | a role | one line under `## Conventions` of `{workspace_root}/.claude/MEMORY.md` | no |
| `fleet` | any | nothing written; closeout drafts one line for a file the reader role already loads, stores it on the entry (`stage: awaiting_approval`, `draft`) and lists `promote? <subject>` in `memory` | yes: main thread asks (`refs/final-response.md`) |

A promoted entry gets `stage: pattern` and `promoted_to`; cite a promoted line as a fact, never as policy (`rules/core.md § No invented rule`).

## Verification and enforcement

Closeout is not done until the handoff carries every field (a tweak: the fields of its § Tweak close):

```yaml
closeout:
  reindex:        "detect_changes: 7 symbols in 4 files | gitnexus analyze exit 0"  # or "n/a - ~/.claude is never indexed (skills/gitnexus-flow Rule 2)", or "detect_changes: ... | n/a - linked worktree, main checkout's index"
  diff_matches_plan: true        # false: unplanned_paths lists them
  unplanned_paths: []
  acceptance_frozen: "sha256 vs freeze list: 3 of 3 match | by name: 5 passed, 0 skipped"  # or "n/a - no acceptance tests"; a restored file: "restored tests/test_cart.py, uncommitted change | …"
  ruleset_gate:   "28/28 checks passed"  # last line of the gate, or "n/a - no rule file in the diff"
  plan_written_back: true        # every finished task ticked, the change commit SHA in the handoff (step 3)
  spec_synced:    "2 deltas under specs/, archive owed after Approve"  # or null when spec_required is false
  memory:         ["<slug>", "promote? <subject>"]  # or [] with memory_skip_reason
  memory_skip_reason: null
  cleanup:        "deleted 5 temp files (41 MB), kept 1 at .cm-tmp/W2-T3 (test needs_user_input) | worktrees: removed 3, kept 1 (uncommitted:2)"
  diagram:        "openspec/changes/acme-login-lock/diagrams/1-luong-dang-nhap.html: updated"  # or "…: confirmed", "no flow change", "skipped: <reason>" (refs/diagram.md)
```

- **Main thread** checks the block before the final gate: a missing or false field (a `ruleset_gate` short of N/N included) re-spawns implement for the closeout; `reviewer mode=task`, when a brief names it, files it as `category: closeout_incomplete`, 🟠.
- **Cannot verify**: the reviewer lists what the diff could not prove; each is resolved or named under `Risk`.
- **Main thread** refuses a final reporting a completed diff with no `closeout` block.
- **Auditor** counts `closeout_complete / runs_with_a_diff` per window; below 0.8 is the red flag `closeout_skipped`.

No hook reindexes: step 1 is the only reindex, apart from the stale-index refresh in `skills/gitnexus-flow/SKILL.md` § Stale index.

## Additions from other packs

Precedence: scan for the marker word `refs/roles/implement/close-task.md` § Shortcuts sets for this repo, not the two words in the block; that section says when the scan runs and where its hits go.

<!-- vendored:begin id=pt-n13 src=DietrichGebert/ponytail@96608e078b2d5ea607c5c3b8b5a54d1c1fba6846:skills/ponytail-debt/SKILL.md#L13-L24 licence=MIT -->
## Scan

Grep the repo for comment markers, skipping `.git` and everything the
`.gitignore` files ignore (dependencies, build output, caches, in any stack):

`git grep --no-index --exclude-standard -nE '(#|//|/[*]) ?(shortcut|ponytail):'`  (add other comment prefixes if your stack uses them)

If the user names their own marker word (`/ponytail-debt TODO`), grep for that word instead.

Each hit is one ledger row. The comment prefix keeps prose that merely mentions
the convention out of the ledger. Skip hits that are not a deferral, like a note
about a keyboard shortcut.
<!-- vendored:end id=pt-n13 -->
