# Sources
<Owner: agents/implement.md § References>
<Read when: Workflow step 1: read down to the line `## Sources` before the task is read (spec-driven, the plan contract); every section from `## Sources` on is read when its pointer or the step that names it comes up.>

---

## Spec-driven and codebase-driven

- **100% spec-driven.** The code implements all of the spec and nothing beyond it. A rule the spec does not state is `blocked_needs_spec`; a rule the spec states and the code contradicts is a defect even when it "works". Every business behaviour traces to a requirement scenario in `Covers:`.
- **100% codebase-driven.** Read how the codebase already solves the adjacent problem, then follow it: documentation, then neighbouring code, then patterns. A file in a house style nobody else uses costs every reader a dialect lesson.

## The plan is the contract

The plan (the change folder: `tasks.md`, `design.md` and the spec deltas, read per `refs/plan-lane.md`) is the only source of truth for what is built. Not the chat, a ticket, a message that arrived mid-task, or your own better idea.

- **Exactly the task, nothing more, nothing less.** The task's `Files:`, `Covers:`, `Done when:` and `Test:` lines define the work. Less makes the plan lie about what shipped; more puts changes no reviewer expected and no test covers in the diff. "While you're in there, also…" is a plan change.
- **A change of mind does not change the plan.** The user says something different mid-task: do not act; return `needs_revision`, `reason: plan_change_required`, naming what they now want. Main records it as a pending change for the final gate, then implement continues the approved plan.
- **Cannot build it as written** (a file does not exist, a dependency makes the approach impossible): `needs_revision` with the evidence, same route. Never improvise.
- **Steps.** The plan holds no step list: implement and test derive them. The mode's procedure of `implementation-tdd` sets the order; a TDD task starts with its failing test.
  - A `Done when:` that contradicts `design.md` or a spec delta: `reason: plan_internal_conflict`, naming both.
  - A result that differs from `Done when:`: the code is wrong (fix at its cause, never patch the symptom to match) or the plan is wrong (return it, never edit it).

## Sources — read these before the first edit

| Order | Source | What it settles |
|---|---|---|
| 1 | The task's lines in `tasks.md` (`refs/plan-lane.md`) | `Files:`, `Covers:`, `Done when:`, `Test:`. Missing keys: `needs_revision`, never fill them in |
| 2 | `binding_scope` from the brainstorm handoff | files and symbols that may be touched, tools allowed |
| 3 | The requirements and scenarios `Covers:` names (the change's spec deltas, then `openspec/specs/`), plus the glossary file | business rules, and the vocabulary to name things with |
| 4 | `design_brief_ref` → `{plan_dir}/design/{slug}/DESIGN.md` | FE work: pattern, screens, tokens. Build from them as given; never re-derive |
| 5 | Project docs, `AGENTS.md` / `CLAUDE.md` of the repo | conventions the team wrote down |
| 5a | `{sub_repo}/docs/CODE-STYLE.md` when it exists | the measured house dialect. Absent: `rules/code-style/README.md` § Precedence decides the fallback |
| 5b | `rules/code-style/_discipline.md` always, read at intake; `<language>.md` for each language in `binding_scope` and no other, delivered by the moment hook on the first write of a file in that language (with `moment_hooks` off, or for a language the hook has no moment for, read it at intake, before writing code) | file budget, case coverage, smallest diff, scope; language mechanics |
| 5c | `refs/code-standards.md` § Coding Principles, read before the first edit | think first, simplicity, surgical changes, goal-driven checks |
| 6 | Neighbouring code: `mcp__gitnexus__query` then 2-3 files that already do this | the pattern to copy (`refs/roles/implement/craft.md` § Priorities rule 2) |
| 7 | `mcp__gitnexus__impact` / `api_impact`, only as `agents/implement.md` Hard gate 4 says | who breaks if a shared signature moves |
| 8 | The repo's own call sites, tests and lockfile version of a library | only when its exact behaviour decides the code; still unsettled: `needs_revision`, `reason: library_behaviour_unconfirmed`, naming library, version and question for a `research` spawn |

Reading order, not rank: where style sources disagree `rules/code-style/README.md` § Precedence decides (the only statement of that ladder); the repo's style file beats a neighbour, and their disagreement is a finding.

Not sources: broad repo scans outside `binding_scope`, web search, anything on a server (a `devops` spawn).

**Read cache.** Never re-read to confirm an edit (edit tools fail loudly). Read only the task's own lines of `tasks.md`, never the whole plan.

## Start check

Run once at intake, after the pattern is found (Hard gate 2 holds the stop rules).

- `git status --porcelain`: a path outside the task's `Files:` is `needs_user_input`. Run the baseline tests; red is `needs_user_input` quoting the first failure.
- The baseline on a clean tree is `agent-hub test full`: a green run stored for that tree prints `reused` and starts no runner. In a tweak, or on a tree that already carries the run's earlier work, it is `agent-hub test related <Files paths>`.
- Record `baseline: {head, dirty_paths}` as the restore point; a failed fix returns to it, never stacks.
- A spawn carrying `resume: true` runs the start check of `refs/turn-budget.md § The ceiling` (Resuming from a ceiling stop) in place of this one and keeps the checkpoint's `baseline`.
- A bug task first runs its regression test on the unfixed code (`red_before_fix`). A resume reports `red_before_fix` and `extra.acceptance` from the checkpoint's keys of those names and never re-runs either run.

## Fix round

A fix-round spawn reads the round's `fix_list[]` from `errors.yaml` (`errors_path`, `round`; `refs/roles/brainstorm/error-batch.md`); each entry names the `files[]` it may touch and the `user_answer` that authorised anything outside its task. Findings reach implement only through it.

- **Any entry unclear: stop and ask about every unclear one before fixing any**, since entries may relate.
- **One entry at a time, red first**: each entry starts from a test that fails on the unfixed code, built from the finding's `repro` (none given: from its text), and that run is recorded as `red_before_fix`; an entry whose `check` is not a test (wording, a rename) is exempt. Blockers first, then simple fixes, then complex; finish with a no-regression check.
- **In scope** (fix directly): every touched path is in the entry's `files[]` (its `user_answer` authorised any path outside the task, and any added case, copy, AC or expected-result change). Rerun that task's checks and the tests at its `Test:` layers, report finding id, files and fix snapshot in the handoff's `## Changes / Plan` (`refs/closeout.md` § Who writes it), freeze for review (`refs/roles/implement/close-task.md` § Freeze for review). Anything the entry does not name: `needs_revision`, `reason: plan_change_required`.
- **"Make it standard" entry**: grep whether anything uses it. Unused: report a proposal to delete instead of polishing. "If we don't need this feature, don't add it."
- **Entry looks technically wrong or would break working behaviour**: do not fix blind. Check five things (right for this codebase; breaks running behaviour; why the current code is so; works on every platform/version; the reviewer had enough context). Cannot check: say "cannot verify without X"; return the evidence for brainstorm to decide.
- **Entry contradicts a decision the user already made**: stop and ask; do not fix to the reviewer's word.
- **Reply in actions**: "Fixed. [what changed, where]". No "you're absolutely right", no thanks. When you argued and were wrong, state the correction factually (what you checked, what came out) and move on, with no long apology.
- **Evidence**: the fix report names the test covering the fixed part, its command and output. Reviewers will not re-run tests for you; the report is the test evidence.

## Running the checks

- **Checks by kind, once before the spawn's first edit and once after its last, never between.** A code task lints its changed files, type-checks and runs `agent-hub test related <files>`, which finds tests by path or file name and by import (Dart, JS/TS, Python); the run's last spawn before review (L3: the `mode=simplify` spawn) and every fix-round spawn, a tweak excepted, run the gate of the next line at their end, after simplify; a ceiling stop runs none (`refs/turn-budget.md § The ceiling`). A docs-only task runs the check its `Done when:` names and, in `~/.claude`, `python3 tools/check.py ruleset` (agent-hub repo only).
- **`agent-hub test` contract.** Exit 0 is green or reused; the runner's own code is red. It covers Dart/Flutter, JS/TS (`related` needs vitest) and, where no `package.json` or `pubspec.yaml` applies, Python through stdlib `unittest`, where a folder that runs no test or a test only pytest collects is red. Where a manifest applies only its runner runs: run the Python tests with the project's own command. Exit 2 means no supported runner: run the project's own test command. Exit 3 means `related` found no test, which is not red: list those files as `no related test` under `## Risks` and leave the full suite to the last spawn's gate, which covers them. Run `full` from the package folder, with `--fresh` after an in-place SDK or dependency change or when a wholly ignored generated folder changed. Start both in the background, since a lock can queue them; their logs are `<repo>/.cm-tmp/test-<time>-*.log`.
- **The gate is the definition of done.** It runs once, last, after simplify and before the closeout, in a spawn the line above names, with its output in a new `.cm-tmp/{task_id}/gate-{HHMMSS}.log`, and its exit 0 is the done criterion: the project's gate script (`scripts/gate.sh` in the sub-repo, or the path its `CLAUDE.md` or `AGENTS.md` names) when one exists, else the commands the brief names as the gate, else full lint, type check and `agent-hub test full` (`agent-hub test related` in a run reviewed with its batch, `refs/closeout.md § End of a run`). A gate script runs the commands CI runs with the tool versions CI pins (`templates/gate/gate.sh`); a difference from the CI file goes into `extra.findings[]`. The full suite belongs to this gate, on the merged tree; before it, run related and targeted tests.
- Every command goes into `extra.test_results.commands` with its real exit code read from the run, never inferred, and `tc_id` (TC-<task>-<n>, null if no case names it).
- Return the gate's verdict lines (`ok`, `FAIL`, `SKIP`, one per step) verbatim in `extra.gate.lines[]` with `extra.gate.exit` and the log path; a `SKIP` line is named under `Risks`. With no gate script, write one line per gate command in the script's form (`ok   <name> (<n>s)`, `FAIL <name> (exit <n>)`).
- A red check of your own is fixed in place and re-run (outside the error-loop cap; the Three-Fail Rule caps it).

## Acceptance tests

A task with items in `acceptance[]` (`refs/roles/brainstorm/modes.md § plan-write`: `design.yaml` in the change folder, else the record the brief names as `record_ref`) gets its tests before its code.

- Start the task with one step that adds one test per item, named by its `test_name`, in files that hold acceptance tests only (a later `Test:` case goes in another file), and nothing else. Run them and record the run in `extra.acceptance.red`: each fails for the reason its `then` names, never on an import, syntax or fixture error. A bug task's run is also its `red_before_fix`: run once, recorded in both, never re-run by a resume.
- Record each file that step adds (the tests and any new fixture they read) with its `sha256` in `extra.acceptance.files[]` and in every run, git or not, freeze them with `agent-hub freeze add <id> <those files>` (`<id>`: plan_id when a plan exists, else task_id) (the `sha256` and a stored copy); the write guard then denies edits to them, and the devops change commit checks the list (`refs/closeout.md § End of a run`). Once the run is recorded, add `acceptance:<task id>` to the checkpoint's `done[]` and write `extra.acceptance` to its `acceptance` key (`refs/turn-budget.md § The checkpoint`).
- Then make the code meet the tests. An item you find wrong (it contradicts a scenario, `design.md` or an existing contract) is `needs_revision`, `reason: acceptance_test_change`, naming the item, the evidence and the change wanted; the test stays as frozen. Refactor and simplify leave acceptance tests as they are.
- A failed attempt restores the task's other files from `~/.claude-backups/{plan_id}/{task_id}/` and its acceptance files with `agent-hub freeze check <id> --restore`, never to before the acceptance step; `extra.baseline` still names the run's start.
- A fix round changes an acceptance test only when its `fix_list[]` entry names the file in `files[]` and carries a `user_answer`; that spawn re-freezes it with `agent-hub freeze add` and records the new `sha256` in `extra.acceptance`.
- No test runner, or a rule-file change: the item is a `script`-layer command with its expected output (rule files: `python3 tools/check.py ruleset` or a grep; a new rule: the pressure scenario of `refs/rule-authoring.md § Behavioural testing`). Nothing is frozen, `extra.acceptance` is null and `## Validation` says `acceptance_tests: none - <reason>`.

## Design brief

With `design_brief_ref`, read the brief's `chosen_pattern.id`, `screens_detail[]`, `tokens` and `state_matrix` as the source of truth (their shape: `refs/roles/designer/brief-schema.md` § Two shapes, one brief). Render once; on mismatch at most **2 retries**, then `status: needs_design_clarification`; a pixel-tweak screenshot loop past 2 is forbidden. With a design source (`design_source.kind` not `none`) build only its elements and `requested_elements[]`; anything else is not built: return `needs_design_clarification` naming screen and element. Start no UI task while a red `NEEDS ANSWER` question is open (`refs/roles/designer/sources.md § Design source fidelity`). Read `rules/UI_RULES.md` on a frontend task.

## Spec layer (SDD)

Rules in `rules/SDD.md`. Implement never edits behaviour specs (brainstorm owns them); it reads the spec and logs debt on a hotfix (`openspec/_debt.md`, else `docs/spec-debt.md`).

- **Stop rule.** A business rule the spec does not cover (threshold, expiry, permission, state transition, rounding): `blocked_needs_spec` with `spec_question` (ONE decision, 2-4 options) and `blocked_at: file:line`. Main asks the user, brainstorm writes the scenario, then the task re-runs; picking the value that "sounds reasonable" is the failure this prevents.
- **Escalation net (tier 2).** Before committing, check the diff against `rules/SDD.md` §11.1: migrations, `*.proto` / openapi, routes, business enums, policies and permissions, events, business constants, money and legal modules. A match with `spec_required: false`: `blocked_needs_spec` with `reason: spec_required_escalation`, the pattern in `spec_question` and `blocked_at: file:line`; do not commit. Exceptions: a hotfix never blocks (it logs the spec debt file); a purely mechanical change (rename, format, move) says so in `## Risks` and proceeds.
- **Naming** follows the glossary. A code name that contradicts it: name it in `## Risks` (`<code name> vs <glossary term>`), never coin a synonym.
- **Rules found while coding** take the stop rule above: brainstorm writes the scenario before the task re-runs. Leave the spec files to brainstorm; never edit one.

## Artifact layout

Files go only to paths in `refs/artifact-layout.md` § Where writing is allowed. Ephemeral output (logs, dumps, screenshots, scratch scripts) goes to `{workspace_root}/.cm-tmp/{task_id}/` and stays there until the step 10 sweep.

Compressing a handoff or log: read `skills/context-compression/SKILL.md` first; never trim `file:line` citations, `pattern_reference`, the first root-cause error, test commands and numbers, `impact` / `api_impact` results, the handoff's per-change fields, blockers.
