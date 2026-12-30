# Changelog

One entry per release. All plugins carry the same version number.

## 0.2.26 - 2026-12-30

- Feature record: `agent-hub feature confirm|check|link|status|close` keeps one `feature.yaml` per feature, from its done items (each with the way it is verified) to the close.
- Two messages only the user can type, each a fixed phrase and a code printed by `feature confirm` or `feature close`, confirm the done items and close a feature; agents are refused writing them or moving `feature_gate_from` of a project.
- Docs lanes: an implement spawn is refused until the done items are confirmed; `openspec archive` and the `after_approve` spawn are refused until the set is ready (documents, lane, cases, tests, review, confirmed waivers), and so is a dated change with no docs set where feature records apply.
- Guard: an agent's pull or merge request, or merge or push into the base branch, needs every feature its commits name with `Refs: <slug>` to be ready; work naming none passes only with small (at most 5 files) or `hotfix` commits.
- Docs checks: D8 (a PDF is older than its source), D9 (a hand-over row not done with a note and not waived) and D10 (a second, nested or misplaced set of the same slug).
- Session start names the features that are merged and not closed. A set built before this release can fail these checks; `feature_gate_from` of `project.json` marks older sets as legacy, which the feature gate asks for documents only.

## 0.2.25 - 2026-12-29

- Worktrees: a `.gitnexus` index no longer holds a slot or blocks the sweep (`gitnexus analyze` rebuilds it), and no index is built in a linked worktree; its queries read the main checkout's index.
- `agent-hub worktree list` and `release` name, and never delete, untracked symlinks that are broken or lead into another worktree; a symlinked `node_modules` is no longer copied into a new worktree.
- Local services: local work changes the one shared instance of a service instead of adding a copy, and tests that truncate tables use their own database there.
- `agent-hub test` fails a Python run in which every test was skipped.
- `docs build --wording-only` prints which answered versions it still accepts.
- The docs gate accepts `openspec archive` after a leading `cd $(git rev-parse --show-toplevel)`.
- Environment guard: a path or command that appears only as a search argument or a commit message is no longer refused.

## 0.2.24 - 2026-12-28

- Risk flags R1 to R8 choose the steps of a change; the lanes gain `tweak` (no flag, at most 5 files), `spike` (45 minutes, never merged) and a written `hotfix` order.
- Batch review: `agent-hub batch status` counts the commits marked `Review: batch` and says `due` at 5 commits or 24 hours; `batch close` records them as reviewed once the user has typed `approve batch <sha>` in an interactive Claude Code session (not `claude -p` or the SDK) and `agent-hub test full` is green on that tree.
- Guard: an agent cannot push, or merge into the base branch, commits marked `Review: batch` that no `batch close` has covered; an agent never merges a `spike/` branch; implement commits only a marked tweak, off the base branch.
- An environment change is approved only by a message holding nothing but `ok <code>` lines, typed in an interactive Claude Code session (not `claude -p` or the SDK); a report or message that quotes one no longer counts.
- `agent-hub tick <tasks.md> <id>...` ticks task boxes and prints the wave tree hash.
- `agent-hub test` runs Python projects through `unittest` where no `package.json` or `pubspec.yaml` applies.
- Documents: before the end the docs gate asks for the YAML source or `plan.vi.md`, and each PDF is built once at the end of the run. The `docs` key of `project.json` (`required`, `end-only`, `off`) sets the checks. `docs build --wording-only` marks a version that only rewords.
- `openspec archive` is refused while a task box is open without a `(partial: <note>)` mark.
- The design step opens only for a new screen, flow or component. Commits of listed files and merges without conflicts join the simple devops operations.
- Testing: a Flutter flow procedure, a route for flows that need the signed-in Chrome or computer use, and after a fix only the failed and affected cases, with one full run on the final build.

## 0.2.23 - 2026-12-28

- A registered project hub is the docs root for its repos and their worktrees. `agent-hub project` gains `own`, `--scaffold` and `--bridge`, none of which overwrites a file.
- `agent-hub worktree new|release|list` reuses at most three worktree slots per repo, with the env files linked and never opened; agents are refused a plain `git worktree add`.
- In a slot with linked env files, `agent-hub test` points the run at the slot's own database.
- `agent-hub env-names` fails when an env name added against the base is not listed in the plan.
- Finished agents no longer count against the subagent cap; a second cap bounds all sessions of the machine.
- The baseline gate applies to writes on project code only, a devops return that reports a deploy must carry a schema check, and a hook keeps the machine awake while subagents run.
- The hub never removes or overwrites a file it did not generate.

## 0.2.22 - 2026-12-27

- `agent-hub test related|full` for Dart/Flutter and JS/TS: one heavy run at a time, output to a log, a green full run reused for 24 hours on an identical tree.
- An agent's `git commit` is refused when it weakens the tests of HEAD without the user's recorded release.
- The test-integrity check counts `testWidgets`, `blocTest` and `testGoldens`, follows moved tests and handles merges.
- Frozen test lists are found from a session above the repository, and no agent writes their release records.
- Fewer false blocks in the env, pipe and docs hooks; the route check, docs gate and spawn cap run in one process.
