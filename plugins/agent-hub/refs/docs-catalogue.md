# Docs catalogue: the human set, the AI set, versions and the docs gate
<Owner: rules/core.md § Load when>
<Read when: a lane that requires docs starts or closes, ba-user or brainstorm reads its docs input, a docs gate denies a spawn, or `agent-hub docs` or `agent-hub check docs` runs>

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
| D7 | the allowlist of `refs/artifact-layout.md` holds: `docs/ba/{slug}/` has only catalogue PDFs, `.agent-hub/docs/{slug}/` only the manifest and sources (dotfiles ignored in both), no `.cm-tmp/docs-build-{slug}-{doc}` folder of this slug is left | all |

## Lanes and steps

Docs are required in L2 small, L-cfg and L3. L0, L1, L2-direct, L-inv, L-ops, tweak, spike and a hotfix (`lane: hotfix` or `hotfix: true`) are exempt and skip every check.

The `docs` key of a registered project's `project.json` sets what `hooks/docs_gate.py` checks: `required` (default, also any other value) every stage, sources early and PDFs at the end; `end-only` stage `end` alone; `off` no docs check.

`openspec archive <change>` is refused, in every `docs` setting, while `tasks.md` has an open box without a `(partial: <note>)` mark (`refs/plan-lane.md § Close`). Its `end` check runs when the change has a docs manifest or `yeu-cau.yaml`; with neither it warns and passes.

| Step | Before | Requires (stage) |
|---|---|---|
| S1 | `agent-hub-ba:ba-user` mode start (`/ba start`) | nothing |
| S2 | `agent-hub:brainstorm` | H1 source (`start`: D1, D3, D7) |
| S3 | `agent-hub:implement`, each wave and fix round | H1 source, D5; plus H3 source and D4 in L3 (`plan`) |
| S4 | reviewer, test, final gate | no new gate |
| S5 | `agent-hub-ba:ba-user` mode end | H1 source (`pre-end`) |
| S6 | `openspec archive`, then the `after_approve` spawn | the H1 and H2 PDFs, plus H3 in L3; D2-D4, D6, D7 (`end`) |

`ke-hoach.pdf` exists only where `plan.vi.md` exists, which is L3 (`refs/lanes.md`: L2 small and L-cfg have no plan files).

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
acceptance:   [{id: A1, text: str, covers: [R1]}]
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
    history: [{version: 1, date: YYYY-MM-DD, note: str, sha256: hex, source_sha256: hex}]   # plus wording_only: true on a wording-only version
```
