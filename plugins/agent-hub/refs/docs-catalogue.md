# Docs catalogue: the human set, the AI set, versions and the docs gate
<Owner: rules/core.md § Load when>
<Read when: a lane that requires docs starts or closes, the done items are asked or confirmed, a feature record is linked, checked or closed, ba-user or brainstorm reads its docs input, a docs gate denies a spawn, or `agent-hub docs` or `agent-hub check docs` runs>

---

Reader-facing documents are PDF only, Vietnamese, one file per document and no `.md` copy. Everything an agent reads stays in the AI set. Where each file lives: `refs/artifact-layout.md § Where writing is allowed`. `agent-hub docs clean` deletes only files the hub generated (build temp, manifest temp) and lists any other stray file as `KEEP unknown`; the whole-workspace listing is the user's own `--whole-workspace` flag and no agent passes it (`refs/artifact-layout.md § The docs clean allowlist`).

## Human set

Folder `{workspace_root}/docs/ba/{slug}/` holds these PDFs and nothing else; the folder name has no date, so a re-run updates the same files.

| Id | File | Reader | Content by | Rendered by | Source written at |
|---|---|---|---|---|---|
| H1 | `yeu-cau.pdf` | customer, PM, dev | ba-user | `agent-hub docs build --doc yeu-cau` | S1 `ba-user` mode start |
| H2 | `ban-giao.pdf` | customer, PM | ba-user | `agent-hub docs build --doc ban-giao` | S5 `ba-user` mode end |
| H3 | `ke-hoach.pdf` | the user, PM | brainstorm (`plan.vi.md`) | `agent-hub docs build --doc ke-hoach` | S2 after plan-write, L3 only |

Order of work: acceptance and plan approval in text (the sources, `plan.vi.md`), then code, then every required PDF built once, at the end of the run (`refs/closeout.md § End of a run`, step 8). Main thread runs `docs build` (ba-user has no Bash). No Chrome on the machine: the build exits 1 `FAIL no Chrome, PDF not built`, writes nothing, and the gate blocks the run; there is no HTML or `.md` fallback.

## AI set

English or machine format, never shown to the customer as a deliverable.

| File | Reader | Written by | Step |
|---|---|---|---|
| `{workspace_root}/.agent-hub/docs/{slug}/docs.yaml` (manifest: version, date, note, `sha256`, `source_sha256`, `answers`, history) | check script, hook | `agent-hub docs build` | every build |
| `{workspace_root}/.agent-hub/docs/{slug}/yeu-cau.yaml`, `ban-giao.yaml` (the content source of H1 and H2) | brainstorm, check script | ba-user | S1, S5 |
| `{workspace_root}/.agent-hub/docs/{slug}/feature.yaml` (the feature record, § Done items and the feature record) | check script, hooks | `agent-hub feature link`; `closed` by the user's closing message | S3 on |
| `{plan_dir}/` files, `docs/changes/` records, `docs/brainstorm/{slug}.yaml`, handoffs | agents | as `refs/artifact-layout.md` | S2-S4 |

`plan.vi.md` is the source of H3 and stays in the AI set.

## Version scheme

- Each document has an integer `version`, starting at 1; a build whose source and template bytes differ from the last build adds 1, and a build with the same `source_sha256` changes nothing (a Chrome PDF carries a creation time, so the PDF hash cannot decide).
- Each version has `date` (`YYYY-MM-DD`) and `note`, one non-empty line given to `docs build --note`; only a changed source of a doc that already has a version needs it (exit 2 without), the first build has a default note.
- The PDF prints its version and date under the title and ends with a version-history table (version, date, note) rendered from the manifest history.
- H2 and H3 record `answers: {yeu-cau: N}` and print the requirements version they answer; `design.yaml` carries `requirements_doc_version: N`.
- `docs build --wording-only` records `wording_only: true` on the new version: it changes words, not meaning. An answer to an older version stays current (D4, D5) while every version after it has that mark.
- A change updates the same file in place: source, `docs build --note`, no copy and no version suffix in a file name.

## Stages and checks

`agent-hub check docs <docs-dir> --stage <start|plan|pre-end|end>` exits 0 only when every check of the stage passes and prints one `FAIL <id> <reason>` line per failure.

| Check | What | Stages |
|---|---|---|
| D1 | each required document is there: at `end` its PDF (starts `%PDF-`, at most 10 MB); before `end` its source (`yeu-cau.yaml`; `plan.vi.md` for H3) or a sound built PDF | all, per the matrix |
| D2 | sha256 of the PDF equals the manifest's (built by the tool, not stale or hand-edited) | `end`; earlier a failing PDF passes on its source |
| D3 | history versions strictly increase, the last equals `version`, dates do not decrease, each note is non-empty | all, for a document with a manifest entry |
| D4 | `answers.yeu-cau` of H2 or H3 equals H1's `version`, or an older one with only wording-only versions after it | plan (H3, once built), end |
| D5 | `design.yaml requirements_doc_version` passes the same test as D4; checked only when the brief names `plan_dir:`; the version is compared once H1 has a build | plan |
| D6 | every `R<n>` and `A<n>` id of H1's current version has a row in H2 | end |
| D7 | the allowlist of `refs/artifact-layout.md` holds: `docs/ba/{slug}/` has only catalogue PDFs, `.agent-hub/docs/{slug}/` only the manifest, the feature record and sources (dotfiles ignored in both), no `.cm-tmp/docs-build-{slug}-{doc}` folder of this slug is left | all |
| D8 | each built document was built from its source as it is now; a changed or missing source fails until `agent-hub docs build` runs again | end |
| D9 | every `R<n>` and `A<n>` row of H2 is `done` with a non-empty note, or waived (§ Done items and the feature record) | end |
| D10 | the slug has one docs set: none nested under the workspace root, above it or in the wrong folder | end |

## Lanes and steps

Docs are required in L2 small, L-cfg and L3. L0, L1, L2-direct, L-inv, L-ops, tweak, spike and a hotfix (`lane: hotfix` or `hotfix: true`) are exempt and skip every check.

The `docs` key of a registered project's `project.json` sets what `hooks/docs_gate.py` checks: `required` (default, also any other value) every stage, sources early and PDFs at the end; `end-only` stage `end` alone; `off` no docs check.

`openspec archive <change>` is refused, in every `docs` setting, while `tasks.md` has an open box without a `(partial: <note>)` mark (`refs/plan-lane.md § Close`). Under `required` and `end-only` it is also refused until the set is ready (§ Done items and the feature record), a change with no docs set included; from a repo with no place for documents it warns and passes.

| Step | Before | Requires (stage) |
|---|---|---|
| S1 | `agent-hub-ba:ba-user` mode start (`/ba start`) | nothing |
| S2 | `agent-hub:brainstorm` | H1 source (`start`: D1, D3, D7) |
| S3 | `agent-hub:implement`, each wave and fix round | H1 source, D5; plus H3 source and D4 in L3 (`plan`); the user's confirmation of the done items |
| S4 | reviewer, test, final gate | no new gate |
| S5 | `agent-hub-ba:ba-user` mode end | H1 source (`pre-end`) |
| S6 | `openspec archive`, then the `after_approve` spawn | the H1 and H2 PDFs, plus H3 in L3; D2-D4, D6-D10 (`end`), and the ready feature record |
| S7 | an agent's PR, or merge into the base branch | the ready feature record |

`ke-hoach.pdf` exists only where `plan.vi.md` exists, which is L3 (`refs/lanes.md`: L2 small and L-cfg have no plan files).

## Done items and the feature record

A feature of a docs lane has one record, `feature.yaml`, from its done items to its close. The done items are `acceptance[]` of `yeu-cau.yaml`: each has `text` in the "Khi ... thì ..." form, `covers` and `how` (the way it is verified), and every `R` is covered by one. The slug names the feature everywhere: the docs folder, the change id in L3 and the `Refs:` line of its commits.

### Ask and confirm, before the first implement spawn

1. Main thread asks the user about each done item: keep, reword or drop, at most 4 items in one form, and ends with one open question: what is missing. The items come from brainstorm's return, else from `yeu-cau.yaml`.
2. Each answer is saved verbatim: `agent-hub feature link <docs_dir> --asked <A id>="<the user's words>"`. A reword, a drop, a missing item or a missing `how` goes to `ba-user` mode start with those words.
3. Record the lane: `agent-hub feature link <docs_dir> --lane <lane>`.
4. `agent-hub feature confirm <docs_dir>`. Fix every `FAIL items` line first; put a `WARN` line (a vague word with no number or example) to the user.
5. Show the user the printed text and ask them to type `chốt done <code>` as the whole message. Only that message confirms, typed by the user in an interactive session; an agent and a headless run cannot give it.

A changed item or waiver changes the code: run step 4 again. `hooks/docs_gate.py` denies an implement spawn of L2, L-cfg and L3 until the confirmation stands, under `docs: required` and `end-only` (so the brief carries `docs_dir:`), not under `off` or for a hotfix.

### Record and ready

`agent-hub feature link <docs_dir>` writes each field; a path is relative to `{workspace_root}`.

| Flag | Records |
|---|---|
| `--tests <file>`, `--review <file>`, `--cases <file>` | the evidence: a file with content that outlives the sweeps (never under `.cm-tmp/`). L3 takes `cases.md` from the change folder. `batch` as the value of `--tests`, `--review` or `--cases` counts once every recorded commit lies under a closed review batch; in an L2 run it also passes `feature check` and the docs gate before the change commit, but not a PR, a merge, a push to the base branch or the close |
| `--repo <name> --branch <branch> --commit <sha>`, `--pr <n>` | the code: the change commit, then, after the merge, the same call with the merge commit |
| `--waive <id>="<reason>"` | a gap the user accepts: an `R`/`A` id, `cases`, `tests`, `review`, `merged`, `tried-on-dev` or `handover`. It counts only once a text showing it was confirmed (step 4 again), and main thread records one only on the user's word |
| `--absorbed-by <slug>` | the feature that took this work over |
| `--lane <lane>` | one of the known lanes (§ Brief lines the gate reads); it is part of the text the user confirms, so a lane changed afterwards needs step 4 again and no longer exempts the feature |

Ready is `agent-hub feature check <docs_dir>` with exit 0: the `end` checks, a recorded lane, the three evidence files, confirmed waivers and, in L3, a built `ke-hoach`, the ticked or partial boxes, the current stamp and `cases.md`. The docs gate runs it for the `after_approve` spawn and for `openspec archive`. `hooks/git_guard.py` runs it before an agent opens a PR or merges into the base branch: every feature the commits name with `Refs: <slug>` is ready or has an exempt lane, and work naming no record passes only when no commit of it touches more than 5 files (the bound is per commit) or all its commits start `hotfix`. A record with an exempt lane, such as `hotfix`, passes both. An `openspec archive` of a change with no docs set passes for an exempt lane's record; else it is refused where feature records judge the repo, and only warns for a repo outside them or a change first committed before `feature_gate_from`. For such a change, or a `legacy` set, the docs gate checks the documents and not the record. The user's own terminal is not gated.

### Close, after the merge and the dev try-out

A feature is done when the user closed it: merged into the base branch, tried on dev, and then:

1. Link the merge commit of each repo.
2. Write the dev result file: a date and, for each repo, the tried commit holding the merge commit; `--dev <file>`.
3. Check the hand-over against the merged code; `--handover <repo>=<sha>`, a commit holding the merge commit.
4. L3: the change is archived, and `docs/deferred-backlog.md` names every `deferred_errors` id of its `errors.yaml`.
5. `agent-hub feature close <docs_dir>`; fix its `FAIL` lines. Show the user the printed text and ask them to type `chốt đóng <code>` as the whole message; that message writes `closed`, never edit it by hand.

A project with no git repo or dev environment closes with a waiver naming that milestone. `agent-hub feature status` lists the features not closed, and a session start names the merged ones; `merge unknown` is not "not merged". A set first built before `feature_gate_from: <YYYY-MM-DD>` of `project.json` is `legacy`: it needs no start confirmation, and the closing message covers its done items. A date that is in the future or malformed is ignored, and an agent's write that moves `feature_gate_from` is denied until the user approves it.

## Brief lines the gate reads

Same parsing style as `hooks/route_guard.py` (one `key: value` per line of the spawn prompt):

| Line | Value |
|---|---|
| `lane:` | `L0`, `L1`, `L2-direct`, `L2`, `L-cfg`, `L3`, `L-inv`, `L-ops`, `tweak` or `spike`; `hotfix` also as `hotfix: true` |
| `docs_dir:` | `{workspace_root}/docs/ba/{slug}`, written absolute |
| `plan_dir:` | `{workspace_root}/openspec/changes/{plan_id}`, written absolute (L3) |
| `mode:` | the spawn's mode, `end` for ba-user end |

A brainstorm, implement or ba-user end spawn whose brief lacks a `lane:` line, exempt lanes included, is denied by the docs gate (`hooks/docs_gate.py`), as is a value outside the list above.

## Manifest and sources

Shapes the build, the check and ba-user share; a field change is made here first.

```yaml
# .agent-hub/docs/{slug}/yeu-cau.yaml (ba-user)
title: str
summary: str                 # 1-3 sentences
requirements: [{id: R1, text: str}]
acceptance:   [{id: A1, text: str, covers: [R1], how: str}]
out_of_scope: [str]
open_questions: [str]
# ban-giao.yaml (ba-user)
answers_version: 3           # the yeu-cau version this hand-over answers
items: [{id: R1, status: done|partial|not-done, note: str}]   # one row per R and A id of that version
how_to_check: [str]
limits: [str]
# docs.yaml (agent-hub docs build)
slug: str
docs:
  yeu-cau:                   # also ban-giao, ke-hoach
    file: docs/ba/{slug}/yeu-cau.pdf        # relative to {workspace_root}
    source: .agent-hub/docs/{slug}/yeu-cau.yaml   # ke-hoach: the plan.vi.md path
    version: 2
    sha256: hex              # of the PDF on disk
    answers: {}              # ban-giao, ke-hoach: {yeu-cau: N}
    history: [{version: 1, date: YYYY-MM-DD, note: str, sha256: hex, source_sha256: hex, input_sha256: hex}]   # plus wording_only: true on a wording-only version
```
