# Close the task
<Owner: agents/implement.md § References>
<Read when: Workflow step 1 (a change's first spawn: its branch) and step 8 (closing a task)>

---

Order at each task's close: freeze the snapshot, report the task done, tick. Implement commits only a tweak (§ Tweak close). In every other lane devops makes the one change commit after the final-gate `Approve`, only for a lane that closeout step 10 gives one (`refs/closeout.md § End of a run`), and a commit mid-run would leave `base` equal to `tip`, an empty review diff. Simplify runs once per run (§ Simplify).

## Simplify (once per run)

Implement makes one simplify pass (reuse, simplification, efficiency) per run, limited to what it changed.
- **Small job (L2):** before reporting done, on the run's diff only.
- **Planned job (L3):** one implement pass (`mode=simplify`) after the last wave, over the whole run's change.
- Only inside `files_allowed[]`; re-run the tests after. Not run on a hotfix or a diff with no code file.
- The gate (`refs/roles/implement/sources.md § Running the checks`) runs after simplify, so its lines describe the code after it; a run that skips simplify still runs the gate.

## Shortcuts

A deliberate shortcut gets a one-line comment stating the current limit and the upgrade path, in the repo's own TODO convention; `shortcut:` where the repo has none. At close list the run's shortcuts with `git grep` of that marker, in the handoff's `## Changes / Plan`.

## Commit

Author is the configured git/GitLab user (`gitlab.user`, or `~/.claude/gitlab-user.txt`); Claude appears only in the `Co-Authored-By:` footer. None configured: `needs_user_input`, never the default identity.

```
<type>(<scope>): <imperative summary>     # ≤72 chars, no trailing period, no emoji

<one bullet per logical change, each led by [area/file]: action>
<name the exact symbol, route, or class>

Acceptance: <sha256> <path>     # one per frozen acceptance file, or "Acceptance: n/a"
Refs: <change> / <task ids> / <ticket_id if any>
Review: batch

Co-Authored-By: <the session's model attribution line>
```

- `type` ∈ `feat, fix, refactor, hotfix, chore, docs, test, perf, ci, build`; scope is the module; imperative present tense.
- The subject states intent and stands alone ("fix mail Reply-To header", never "Fix bug", "Phase 1", "Update code"); the task is named by the `Refs:` line, never in the subject. The body says why, admits what is weak, carries no `TODO`, and any confirmed bug hypothesis.
- `<change>` in the `Refs:` line of a docs-lane feature is its docs slug, `docs/ba/{slug}`: the PR and merge gate finds the feature record by it (`refs/docs-catalogue.md § Done items and the feature record`).
- `Review: batch` stands alone on its line, and only in a commit made before its review (a tweak, an L2 run reviewed with its batch, a batch fix); `agent-hub batch status` counts those commits.
- **At most one commit per change**, when closeout step 10 makes one for the lane, made by devops (a tweak: implement, § Tweak close; L1 and L2-direct: main thread inline, only when the user asked; `refs/closeout.md § End of a run` step 10) after the final-gate `Approve`, the archive and the bookkeeping (`refs/closeout.md § End of a run`), from the union of every task's returned files (`refs/gates.md § Gate procedures`); the subject states the change's intent, never a task. The body bullets group by subsystem across all tasks, then one `Acceptance: <sha256> <path>` line per frozen acceptance file (`Acceptance: n/a` when the plan froze none), then `Refs: <change> / <task ids comma-separated> / <ticket_id if any>`. There is no task, wave or restore commit; nothing is pushed. A fix or conflict-resolution commit after merge review is its own small commit.
- **The commit is its own Bash call.** Run checks, `freeze check`, edits and restores in earlier calls; before `git commit` the call holds only `cd`, `git add` and read-only commands (`hooks/commit_tests_guard.py` refuses the rest). A conflict resolution that drops a test, even one the other side removed, is refused too: return `needs_user_input`, reason `test_change`.

## Tweak close

A tweak (`refs/lanes.md § tweak`) closes with these steps in place of § Close sequence, the gate and the closeout; the full suite and the review come with its batch.

1. Self-check, then `agent-hub test related <files>` on the final code: exit 0 (exit 3: `refs/roles/implement/sources.md § Running the checks`).
2. `agent-hub test-integrity --base <baseline.head>`: exit 0. Exit 1: commit nothing, return `needs_user_input` naming the files.
3. Read the diff for a risk flag: a migration is R1, a changed, skipped or removed existing test is R8. A flag on, or more than 5 files: commit nothing, return the flag or count with its evidence (`refs/lanes.md § During a run`).
4. On a feature branch, never the base branch (§ Branch): `git add` the changed files by name, then one local commit in the form of § Commit, its body the record of the change, ending `Refs: tweak / <task_id>` and `Review: batch`.
5. Run `agent-hub batch status`.

Return `closeout: { test_integrity: { exit }, commit: <hash>, batch: <the status line> }`.

## Branch

- Never commit to `main` or `develop`. A tweak commits on the feature branch already checked out, so a batch shares one; on the base branch it creates `feat/<slug>` or `fix/<slug>` before the first edit.
- A change has one branch: its first `implement` spawn creates `feat/<change>` off the target before any edit; the work stays uncommitted there until the change commit. Without a change folder: a feature branch; whether a commit follows is closeout step 10's per-lane call (`refs/closeout.md § End of a run`).
- Push, MR and branch integration belong to `devops` on the user's word; never merge or review it. `git push` runs alone, as the last step.

## Write the result

- **Report done, then tick.** Report a task done only when its `Done when:` is met by a command whose real exit code you read; otherwise say why in `## Risks`. Before it returns, stopped early or not, a spawn with a `tasks.md` runs `agent-hub tick <tasks.md> <ids>` once for the tasks it finished and returns the `wave tree:` hash it prints; implement edits no plan file by hand. `plan.vi.md`, `design.md` and the spec deltas stay brainstorm's; only the closeout's drawing step rewrites `diagrams/`.
- **Handoff** carries the result: files changed with a note each, commands run with exit codes and counts (red and green phases for a TDD task), deviations, the shortcut list, and per meaningful change what, where (`file:line`), before, after, the mechanism, what the user sees or what else is touched, and the cost paid (never empty).
- A bug fix or hotfix with no change folder, a tweak excepted: write the adhoc record from `templates/adhoc/adhoc-record-template.md` (path: `refs/artifact-layout.md` § Where writing is allowed); that one record is exempt from `binding_scope`.
- **Closure invariant.** Return `completed` only when every task's work is done and reported, or carries its reason, and the handoff lists the returned files.

## Closeout (closeout task only)

Closeout timing, owner and inline case: `refs/closeout.md` (top, and § End of a run); once per spawn.

1. **Reindex.** `refs/closeout.md` step 1, inside each sub-repo this run changed, never once at `{workspace_root}`.
2. **Diff is the planned diff.** Compare `detect_changes` with the union of the `Files:` of the tasks. A path no task named goes into `closeout.diff_matches_plan: false` with the path listed, never silently accepted. A diff touching a rule file also records `closeout.ruleset_gate` (`refs/closeout.md`). Then the rest of `refs/closeout.md` step 2, in its order: `agent-hub secret-scan {plan_dir}/`, in L3 `agent-hub check plan <change-dir> --stamped`, and last the review packet.
3. **Tasks are reported.** Each finished task is ticked and listed in the handoff with its files. A gap is reported.
4. **Spec** when `spec_required: true`: `refs/closeout.md` step 4; implement writes nothing under `openspec/`.
5. **claude-mem, then cleanup.** `mcp__plugin_claude-mem_mcp-search__search` first; a near duplicate is not saved again, a changed fact is a new save beginning `supersedes #<old id>: <reason>`. At most three new entries, only a test-confirmed root cause, a reusable pattern with `file:line`, or a pitfall that cost a real error loop. `memory: []` with a reason is correct.

Before step 5, the drawing step of `refs/diagram.md` (L3: confirm or update; L2: draw). Then the `closeout` block in the handoff, with `ruleset_gate` and `diagram`.

## Cleanup

Keep `{workspace_root}/.cm-tmp/{task_id}` as it is: scratch is swept once, at step 10 (`refs/closeout.md § End of a run`). Then `git status --short` in each sub-repo this task changed: every `??` line this task created outside its `Files:` is gitignored, or named in `cleanup:` (a planned new file is `git add -N`, intent-to-add, shown ` A`). With no git, `~/.claude-backups/{plan_id}/{task_id}/` stays: the review packet diffs against it, and step 10 deletes it, after the commit when one is due.

## Freeze for review

After its checks, a task freezes a snapshot its review reads while the next task runs, handed to main as `snapshot: {base, tip}`. A snapshot holds its own task alone.

- **Git tree.** `base` is the previous wave tree hash (`git rev-parse HEAD^{tree}` for wave 1), or for a fix the reviewed task's last `tip`. `tip`: in a fresh temporary index (`GIT_INDEX_FILE=<tmp>`), `git read-tree <base>` first, then `git add -A -- <the task's Files paths>`, then `git write-tree` prints `tip`; a copy of the real index equals HEAD, so a wave-2 `tip` built from it shows wave-1 work as reverted. The **wave tree** is the hash `agent-hub tick` prints: HEAD plus the `Files:` of every ticked task.
- **No git** (`~/.claude`). `cp -c` each file to `~/.claude-backups/{plan_id}/{task_id}/tip/<path>` (a fix to `tip-fix<k>/`); `base` is the task's pre-edit backup in `~/.claude-backups/{plan_id}/{task_id}/`, or for a fix the last `tip`.

## One spawn, one wave

One spawn runs every implement task of a wave, in order; each task is frozen before the next starts. `binding_scope` is one object for the spawn; each task edits only its own `Files:`.

- A task whose intake fails, or that needs a file outside its `Files:`, stops the spawn there with `needs_revision` and `done_task_ids[]`.
- An approved plan runs straight through, never asking "continue?" between tasks.

## Close sequence

The order of Workflow step 8: self-check (`refs/roles/implement/craft.md § The self-check before committing`), then simplify, shortcut marker, freeze, write-back and tick (§ Write the result). The run's last spawn before review and every fix-round spawn then run, after simplify and before the closeout, the acceptance freeze check and by-name run (`refs/closeout.md` step 2), then the project gate once: its exit 0 is done (`refs/roles/implement/sources.md § Running the checks`). Never push.
