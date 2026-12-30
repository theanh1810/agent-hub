# Artifact layout and cleanup

<Owner: rules/core.md § Load when, row "writing a file">
<Read when: writing any file, and again at the cleanup gate; every agent that writes>

---

## Where the workspace root is

Artifacts live at the **workspace root**, `{workspace_root}`. The first that applies, for a session in a repo, its hub or a worktree (`scripts/plan_paths.py` `artifact_root`):

1. **A registered project**: its hub, with or without `openspec/`; repos are linked into the hub or sit inside it (`refs/project-hub.md`).
2. **An own repo** (`agent-hub project own`): its main checkout.
3. **Neither**: `CODE_ROOT` + **exactly one segment** (`~/Code/acme`, never `~/Code` itself). When that lands in a git repo that keeps no documents, the root is **undecided**: ask, never write there (`refs/project-hub.md § Which repo belongs where`).

`CODE_ROOT` resolves **argument > `$CODE_ROOT` env > `$HOME/Code`** (`plugins/agent-hub-auditor/scripts/run_auditor.py`, `error_stats.py`).

`openspec/`, `docs/changes/`, `docs/brainstorm/`, `docs/reviews/`, the decision-record folder under `docs/`, `docs/errors/`, `docs/audits/`, `docs/devops/` and `.cm-tmp/` all resolve from `{workspace_root}`; `openspec/changes/{plan_id}/` is `{plan_dir}`, a change's one folder, and `{plan_id}` is its name. Code and `docs/CODE-STYLE.md` stay in the sub-repo they describe. `openspec/specs/` is a product's whole spec layer, shared by its sub-repos; a bare `specs/…` in any rule file names `{workspace_root}/openspec/specs/…`.

**cwd outside `~/Code` and in no git repo** → ask the user **once**, proposing a folder, and record the answer in `~/.claude/memory/MEMORY.md`. Never ask twice.

**`~/.claude` is not a workspace root**: its plans, reviews and analyses live under `~/.claude/docs/`, which no row below covers, so the `artifact_litter` signal of § Reviewer is the last net does not fire there; every other section binds there too.

**Paths stay flat.** A product with several repos does not nest: the repo name becomes a prefix (`plan_id` `acme-fe-aggregator-ws-refactor`, baseline `{repo}-{route_slug}`, the `{slug}` of `docs/brainstorm/` and `docs/changes/adhoc/`); a plan spanning repos takes the product as its prefix. Existing `plan_id`s are never renamed.

**Writing above cwd** runs with no prompt under `permissions.defaultMode: "auto"`; under `plan`, `acceptEdits` or `default` it needs `"additionalDirectories": ["<CODE_ROOT>"]` in the user's `settings.json` (not enabled by default).

## Where writing is allowed

Every path below resolves from `{workspace_root}` (§ Where the workspace root is) unless the row names another root. The eight that do not (two of them, `openspec/glossary.md` and `openspec/_debt.md`, resolve from the repo `openspec/` root): `docs/CODE-STYLE.md` belongs to the sub-repo it describes, `docs/design-library/` is pinned globally under `~/.claude/`, `~/.claude/logs/` holds the fleet's machine-wide logs, `templates/thresholds/` holds the master threshold file (global, one copy for every project), `~/.claude-backups/` sits outside every workspace root on purpose (§ Ephemeral output), and `<Claude config dir>/research-cache/` is global like the logs.

| Path | Who | Lifetime |
|---|---|---|
| `{plan_dir}/proposal.md`, `design.md`, `tasks.md`, `specs/<capability>/spec.md`, `plan.vi.md` (`refs/plan-lane.md`) | brainstorm; implement ticks `tasks.md` with `agent-hub tick` | with the change; **exactly these**, living files edited in place, no `.bak` or version copy; `openspec archive` moves the folder under `archive/` |
| `{plan_dir}/cases.md` | brainstorm | the planned test cases (`refs/plan-lane.md § cases.md`); living, test reads it and never edits it |
| `{plan_dir}/approval.md` | main thread (`agent-hub stamp plan`) | with the change; the scope stamp and the user's words |
| `{plan_dir}/design.yaml` | brainstorm | machine record (`agents/brainstorm.md` § Artifact layout), moved here from `docs/brainstorm/{slug}.yaml` when `plan-write` assigns the id. Living |
| `{plan_dir}/diagrams/<n>-<slug>.html` | brainstorm; implement at closeout | a flow drawing, one file each (`refs/diagram.md`), rewritten in place, never copied; `openspec archive` moves it with the folder |
| `{plan_dir}/errors.yaml` | any | with the change; byte-exact, never compressed |
| `{plan_dir}/questions.md` | brainstorm | each clarify round's questions and the user's answers, written before brainstorm returns |
| `{plan_dir}/review.md` | reviewer · test | one file, one section per review round, earlier rounds kept (`refs/review-trail.md § Trigger and location`) |
| `{plan_dir}/test-report.md`, `{plan_dir}/dev-result.md`; with no plan the same two names in the run's `docs/changes/` record folder | main thread, from the return of the agent that ran the tests or tried the build on dev | the evidence files of a docs-lane feature record (`refs/docs-catalogue.md § Done items and the feature record`) |
| `{plan_dir}/reviews/annex-<n>.md` | main thread | a second opinion's result, beside `review.md` (`refs/gates.md`) |
| `docs/changes/adhoc/{YYYY-MM-DD}-{slug}/reviews/annex-<n>.md` | main thread | a second opinion's result of a run with no plan, beside its `independent.md` (`refs/gates.md`) |
| `{plan_dir}/evidence/` | reviewer · test | only when images or logs must outlive the run: **at most 3 files** per task, only what a finding cites |
| `.cm-tmp/{plan_id}/` | implement · devops · test | throwaway outputs of a run: the review packets built by `agent-hub review-packet` as closeout's last command, fetched server logs, the rulings ledger (`rulings.md`, `refs/gates.md § Rulings ledger`), the returns `agent-hub ledger` reads (`returns/`; a run with no plan keeps the folder under its change id, `refs/gates.md`, the paragraph on reviewer's `verdict`); swept at step 10 right after the change commit, or alone when no commit is due (§ The cleanup gate) |
| `openspec/glossary.md` (else `docs/glossary.md`) | brainstorm | the project's terms, one file, living |
| `openspec/_debt.md` (else `docs/spec-debt.md`) | brainstorm · implement | spec debt, one file, living |
| `docs/reviews/baselines/{repo}-{route_slug}/{viewport}.png` | test | the only test output that survives; updated only after a green run |
| `docs/reviews/INDEX.md` | reviewer · implement | one appended row per review: reviewer with no plan, else the `after_approve` spawn |
| `docs/changes/<id>/` | brainstorm | the L-cfg record (`design.yaml`: design and numbered steps, no plan files; `questions.md`), in the `.claude` workspace or in the agent-hub repo when that is what changes (`refs/lanes.md § L-cfg no-plan`) |
| `docs/changes/adhoc/{YYYY-MM-DD}-{slug}/record.md` | implement (L1 and L2-direct: main thread) · reviewer · test | the record of a run with no plan; `{slug}` starts with the repo name. Implement writes; reviewer appends `mode=task`, test its exploratory cases (`refs/roles/test/explore.md` § Results). Template: `templates/adhoc/adhoc-record-template.md` |
| `docs/changes/adhoc/{YYYY-MM-DD}-{slug}/independent.md` | reviewer | own file: the adhoc record holds implement's six answers the independent layer never reads |
| `docs/changes/adhoc/{YYYY-MM-DD}-{slug}/assets/` | reviewer · test | **at most 3 files**, only what a finding cites |
| `docs/changes/adhoc/{YYYY-MM-DD}-{slug}/diagrams/<n>-<slug>.html` | implement | the flow drawings of an L2 run (`refs/diagram.md`), or an architecture export the user asked for (`refs/architecture-export.md`, folder `{YYYY-MM-DD}-{repo}-architecture`); outside `binding_scope`, as `record.md` |
| `docs/adr/` <!-- scrub-allow: product path --> | devops | with the workspace; only where there is no OpenSpec, otherwise a decision goes in the change's `design.md` |
| `docs/devops/` | devops | whole folder (`SERVER-INFO.md` and what it references) |
| `docs/brainstorm/{slug}.yaml` | brainstorm (L2-direct: main thread) | the inbox, work with no change id: the record, `docs/brainstorm/{slug}/` for its extra files, rejected requests in `docs/brainstorm/rejected-requests.md`. Living files |
| `{plan_dir}/design/{slug}/DESIGN.md` | designer | **exactly one file**, images in `assets/`; with no change id, `docs/brainstorm/{slug}/design/DESIGN.md` |
| `{plan_dir}/design/{slug}/assets/` | designer | only the images `DESIGN.md` cites |
| `~/.claude/docs/design-library/{lib}/` | designer · implement | **global**; never copied per product or repo |
| `docs/audits/{YYYY-MM-DD}.md` | auditor | one per day |
| `docs/ba/{slug}/` | `agent-hub docs build`, run by main thread from ba-user's sources (`refs/docs-catalogue.md`) | **PDFs only**, no date in the name: `yeu-cau.pdf`, `ban-giao.pdf` and, in L3, `ke-hoach.pdf`; one file per document, updated in place with its version and history printed inside |
| `.cm-tmp/docs-build-{slug}-{doc}/` | `agent-hub docs build` | the HTML and temp PDF of one build, the build deletes these two files in every outcome, then the folder if empty |
| `docs/errors/{session_id}.yaml` | any | only when there is no change folder |
| `docs/deferred-backlog.md` | implement | written only by the `after_approve` spawn; with the workspace; one line appended per `deferred_errors[]` entry of a run on `Approve`, never rewritten; the user picks items into a new plan later |
| `{sub_repo}/docs/CODE-STYLE.md` | `/codestyle` · brainstorm · implement | with the sub-repo; style precedence #1 (`refs/code-standards.md`). Implement writes only its `Test layout:` line (+ heading and note if it creates the file, `code-style/README.md` § Test layout) |
| `~/.claude/logs/` | any | **global**; the cleanup gate does **not** touch it |
| `templates/thresholds/thresholds.yaml` | implement | **global**; the master copy of every vendor number this ruleset cites, grouped, each with its source; read per `refs/thresholds.md`, copied into a project only as `docs/thresholds.yaml` |
| `docs/thresholds.yaml` | implement | the project copy of the master: written at closeout when absent, each approved group stamped (`refs/thresholds.md`); with the workspace, edited in place |
| `.cm-tmp/{task_id}/` | any | **ephemeral**: kept while the run works, swept at step 10 right after the change commit, or alone when no commit is due |
| `~/.claude-backups/{plan_id}/{task_id}/` | any | **global, outside every workspace root**; the pre-edit copy (every repo, git or not) and the review packet's no-git base, deleted at step 10 right after the change commit, or alone when no commit is due (L1: at its closeout); a fix round's copies of its `fix_list[].files[]` are `~/.claude-backups/{plan_id}/fix-r{round}/` |
| `<Claude config dir>/research-cache/` | research (`pending/<slug>.md` only); devops, via `agent-hub cache promote` | **global, outside every workspace root**; living: an entry stays until it is archived (`refs/research-cache.md`) |

Anything outside this table is not created unless the user named it. A decision record is 1-3 sentences and exists only when the decision is hard to reverse, surprising without its context, and a real trade-off. Template and numbering: `refs/rule-authoring.md` § ADRs.

Write each file in a folder the table above names. **Absolutely forbidden**: any file at a **sub-repo root** (the `CLAUDE.local.md` bridge of § Parent project and worktrees excepted), or at `{workspace_root}` outside the folders above · a new top-level folder (`qa/`, `evidence/`, `tmp/`, `screenshots/`) · images, logs or dumps under `docs/changes/**` beyond the files listed · an invented path under `docs/`. Test code is not an artifact: `tests/` at a sub-repo root is where `code-style/README.md` § Test layout puts it.

## The docs clean allowlist

The table of § Where writing is allowed and the table of § Parent project and worktrees are the allowlist of `agent-hub docs clean`. Without `--apply` it prints one `WOULD REMOVE <path>` line for each path it may remove, and removes nothing; with `--apply` it removes exactly those. It removes only files the hub generated, known by their exact names: `.cm-tmp/docs-build-{slug}-{doc}/{doc}.html` and `{doc}.pdf`, and the manifest temp `.agent-hub/docs/{slug}/.docs-XXXXXXXX.tmp` (exactly 8 characters of `a-z0-9_`). Every other file no row covers prints `KEEP unknown <path>` and is never removed, subfolders included. Its reach is the same everywhere (a git work tree, a parent project, a plain folder holding `openspec/`): by default it lists only the artefact area, which is `.cm-tmp/docs-build-*`, the files other than the three catalogue PDFs of a managed `docs/ba/{slug}/` and the non-schema files of `.agent-hub/docs/{slug}/`; a file elsewhere is never touched. Only the user's own separate flag `--whole-workspace` widens the listing to every file no row covers; it removes nothing more. No rule, agent or hook text passes `--whole-workspace`. When git cannot say, it removes nothing and prints `KEEP unknown`. Run it listing first, and put the list in `cleanup:`.

- A git-tracked file is never removed: it prints `KEEP tracked <path>`. Git decides, case-insensitively and normalisation-blind (`git ls-files --error-unmatch`), so a case-renamed or decomposed-name file counts as tracked; any git doubt keeps the file.
- A path under `.worktrees/` or a `.git` is never touched, and a symlinked repo is not followed.
- A `docs/ba/{YYYY-MM-DD}-{slug}/` folder of an earlier run has no manifest, so it is not managed: it is listed as `KEEP unmanaged`, never removed.

## Parent project and worktrees

Paths of a parent project, resolved from `{workspace_root}`; they are not in the table above because they exist only where a parent project or an `.agent-hub/` folder does.

| Path | Who | Lifetime |
|---|---|---|
| `AGENTS.md` | `agent-hub project init` / `add-repo` with `--scaffold`, then people | the hub's shared product rules (`refs/project-hub.md § Instruction files`); living |
| `CLAUDE.md` | the same `--scaffold` | a relative link to the hub's `AGENTS.md` |
| `{sub_repo}/CLAUDE.local.md` | the same commands with `--bridge` | untracked link in a linked repo's main checkout to the hub's `AGENTS.md` |
| `.agent-hub/analysis/{slug}.md` | the agent whose brief names it | an analysis report (measurement, audit, design study) that a record lists under `sources:`; with the workspace |
| `.agent-hub/docs/{slug}/` | ba-user (`yeu-cau.yaml`, `ban-giao.yaml`); `agent-hub docs build` (`docs.yaml`); `agent-hub feature` (`feature.yaml`) | the AI set of the docs: sources, the manifest and the feature record, nothing else; living |
| `.agent-hub/project.json` | `agent-hub project init` / `add-repo` | the parent project's registry: name, `docs` setting, repos with path and base branch |
| `.agent-hub/worktrees/{repo}--{name}.json` | the worktree hook | the marker of one worktree of a parent project; deleted by `agent-hub worktree-reap` with the worktree |
| `.worktrees/{repo}--{name}/` | the worktree hook | a git worktree of a parent project's repo, removed by `agent-hub worktree-reap` (§ Parent project and worktrees) |
| `.agent-hub/slots/{repo}--{n}.slot.json` | `agent-hub worktree` | the record of one worktree slot: state, when taken, its task database; kept with the slot |
| `.worktrees/{repo}--{n}/` | `agent-hub worktree new` | a worktree slot, reused; released with `agent-hub worktree release`, never removed |

A worktree of a repo in a parent project lives in `{workspace_root}/.worktrees/{repo}--{name}/` with a marker under `.agent-hub/worktrees/`; any other repo keeps `~/.claude/worktrees`. From a hub folder itself no worktree is made: ask from inside a repo. A new git worktree gets the main checkout's git-ignored env files as links. `agent-hub worktree-reap --apply` removes one only when every condition holds, any unknown meaning keep: git lists it; nothing uncommitted or ignored differs from the main worktree except build output; its branch is merged into the base branch, locally or as a merged PR; no process runs in it and no session transcript of it changed in the last 15 minutes; `git worktree remove` succeeds without force. It then deletes the marker and keeps the branch. A worktree it keeps prints `KEEP <reason>` and goes to `cleanup:`; no worktree code path passes `--force`.

## Ephemeral output

Screenshots, video, traces, HTML snapshots, network and console dumps, build and test logs, `playwright-report/`, `test-results/`, `coverage/` all go to `{workspace_root}/.cm-tmp/{task_id}/`.

Each run of a command writes its log under a new file name (a time or counter suffix), so nothing is overwritten or removed to make room.

A spawn with no `task_id` reads `{task_id}` in every `.cm-tmp/` and `evidence/` path as `{plan_id}-{wave_id}-{agent}` (`{agent}` its role, its `mode` for a missing `{wave_id}`); with no plan, `{session_id}-gate-{agent}`. No spawn builds a path from an empty or null id.

**Plan-scope runs.** The `test` and `reviewer` spawns after the last wave carry the round: `{plan_id}-r{round}-test`, `-test-heavy`, `-reviewer`, `-independent` (`refs/error-loop.md`). The step 10 sweep takes each folder (after the change commit when one is due, else alone), and no round writes into another's.

**Checkpoint runs.** The `test` spawn of a checkpoint (`mode=script`, after a wave whose checkpoint the design names) writes under `{plan_id}-{wave_id}-checkpoint`; brainstorm `error-batch` reads it while the gate is RED, and the step 10 sweep takes it (after the change commit when one is due, else alone).

**`.gitignore`.** Where the workspace root is inside a git repo, the first agent to create `.cm-tmp/` adds it to that repo's `.gitignore` (checking for a duplicate); where no git root sits at the workspace root, add the entry only in a sub-repo whose tree would show it.

**A pre-edit backup goes outside the tree it protects (HARD).** In every repo, git or not, copy a file to `~/.claude-backups/{plan_id}/{task_id}/` before editing, never into `.cm-tmp/`: a copy inside the tree answers `grep -r` and a citation lands on it (`rules/core.md § No invented rule`). Step 10 deletes it right after the change commit, or alone when no commit is due (in L1, main thread at closeout step 5; `refs/closeout.md § End of a run`); left behind after that it is `artifact-litter`. With git, a parallel run uses a `git worktree`.

## The cleanup gate (HARD)

A task is **not done** until:

1. At most **3** cited images or logs are copied to `{plan_dir}/evidence/` with meaningful names (`alerts-empty-state.png`, never `dash-1.png`).
2. `.cm-tmp/{task_id}`, the `~/.claude-backups/{plan_id}/{task_id}` backup and its review snapshot stay until step 10, after the change commit when one is due, in every lane with a final gate (`refs/closeout.md § End of a run`).
3. `git status --short` **inside each sub-repo this task changed, looping over them**, and the same for `detect_changes` (the workspace root is usually not a repo). Every `??` this task created is gitignored, deliberately committed or named in the handoff.
4. The handoff says so: `cleanup: kept M temp files at <path> for step 10`.

Skipping it is a workflow violation: log `pattern: artifact-litter`.

**Closeout sweep (HARD).** Deleted without asking, once, in one command that names every exact path where the user can read it (never a glob, so a lock directory survives); a permission question or refusal stands and is reported: `{workspace_root}/.cm-tmp/{id}` for every task id and the `plan_id` of the closing change and every wave-end or round folder above; with no plan, every `implement`, `test` or `devops` spawn of the run plus `{session_id}-gate-test` and `{session_id}-gate-reviewer`. It runs in step 10's change commit (devops, or main thread inline in L2-direct), after the reviewer has read the packet, the user approved and the change commit is made, or, with no commit to make, at step 10 by the owner `refs/closeout.md § End of a run` names; in L1, which has no final gate, at closeout step 5. The same spawn deletes `~/.claude-backups/{plan_id}/<task id>` for every task id and `~/.claude-backups/{plan_id}/fix-r<round>` for every round, one exact path each. Kept, reason named: a folder holding a `*.lock` directory; a test folder holding `progress.yaml` (`refs/roles/test/resume.md` § Ending). `cleanup:` gives the count, the `du -sk` size before deleting, and each kept path.

**Worktree and litter sweep (HARD).** In step 10's change commit (devops, or main thread inline in L2-direct), after the commit (with no commit to make, at step 10 by the owner `refs/closeout.md § End of a run` names; in L1, at closeout step 5), `agent-hub worktree-sweep --apply --repo <each changed sub-repo> --orphans ~/.claude/worktrees` never removes a recorded slot of `agent-hub worktree` (`KEEP`; it is released, not removed) and removes any other worktree only when its HEAD is reachable from a local branch or `refs/backup/wt/*` (a HEAD on neither is pinned there first), nothing uncommitted or ignored differs from the main worktree except build output, no process runs in it, and git removes it without force; it also deletes `.<name>.complete` markers of gone worktrees and, with `--apply`, runs `git worktree prune --expire=1.day.ago` for a worktree whose folder is gone and whose metadata has been idle for a day (metadata only; `PRUNE` line, a younger one is `KEEP`). Every `KEEP` line goes to `cleanup:` and the final reply; one kept for uncommitted files is named under `Risk`. Then `os.rmdir` an empty `.cm-tmp`, and delete the files under `.playwright-mcp/` the run modified (`os.rmdir` it when empty). No git: `worktrees: n/a - no git`.

This is the one cited exception to the must-ask on deleting data (`rules/core.md § Safety`): level 2, covering `.cm-tmp/`, a worktree passing the four conditions above, a parent project's worktree passing § Parent project and worktrees, and the untracked hub-generated paths `agent-hub docs clean --apply` removes (§ The docs clean allowlist). A `~/.claude-backups/{plan_id}/{task_id}` closeout did not make, and a branch, commit or worktree with unsaved work, stay level 1: list what would be lost and wait for the typed word.

## Naming and content

**Naming**: kebab-case, ASCII, no spaces, even when the contents are Vietnamese · the name describes the content, not the creation order (`login-form-validation-error.png`, not `test-3.png`) · **check the name after writing**: `$`, `{` or `}` means a variable never expanded, so delete, fix, rewrite · timestamps only when the file is one run (`YYYYMMDD-HHMMSS`; dates `YYYY-MM-DD`) · never `final`, `new`, `v2`, `latest`, `copy`, `backup`, `bak` or `test` as a version suffix (git keeps history) · a file belonging to a task is named for its `task_id`.

**Content**: one file, one purpose · where a template exists in `templates/`, read it rather than reconstructing it · files a person reads are Vietnamese with diacritics, machine-read and config files English; unaccented Vietnamese is a violation either way · every claim about code carries `file:line`, every figure its command · a long log or dump goes to its own file, referenced by path.

## Reviewer is the last net

Every review scans three signals, finding `artifact_litter`, 🟠: a new file outside § Where writing is allowed · an image, log or dump at a **sub-repo root**, at `{workspace_root}` (§ Where the workspace root is), or under `docs/changes/**` or `openspec/changes/**` · a filename containing `$`, `{`, `}`, or shaped `test-N` / `screenshot-N`.

## The four zones

| Zone | Where | Who writes | Hand-editable |
|---|---|---|---|
| rules | `rules/`, `refs/`, `agents/`, `skills/` | maintainers, through a reviewed change | yes, then `agent-hub check ruleset` |
| knowledge | claude-mem, `store/`, the project memory file | agents at closeout (`skills/context-memory/SKILL.md`) | the memory file yes; claude-mem and `store/` no |
| state | `{plan_dir}`, `docs/changes/`, `docs/reviews/`, `.cm-tmp/` | brainstorm, implement, reviewer, test, main thread | no: machine records stay byte-exact; the plan's `plan.vi.md` only through brainstorm |
| outputs | code, `docs/` reports, diagrams, release builds | implement and devops; reviewer and test write only their review files | code and reports yes; builds no |

