# The two documents and their contract

Read by `ba-user` at workflow steps 2 and 3, by brainstorm when the brief carries `requirements_doc`, and by main thread when it builds `delivered` and runs the build. ba-user writes the YAML source only; `agent-hub docs build` renders the PDF the customer reads, once, at the end of the run (`agent-hub/refs/docs-catalogue.md`, which owns the schemas and the version rules). The reader is the customer, the PM and the dev team: every text value is plain business Vietnamese, no file path, line number, code identifier, or the words agent, subagent, brainstorm, prompt, model. Short sentences.

## Fixed phrases (copy byte for byte)

| Key | Text | Used in |
|---|---|---|
| `none_stated` | Khách chưa nói | `summary`, when the sources state no purpose |
| `no_outcome` | Chưa có thông tin | `note` of a `ban-giao.yaml` row with no stated outcome |

## Stable ids

`R<n>` a requirement, `A<n>` an acceptance line, numbered from 1 in the order written, never renumbered after brainstorm has read the file; a new line takes the next number, a dropped line keeps its row with `text` starting `(bỏ) `. The ids are how the requirements source, the plan and the hand-over meet.

## Files and versions

`{docs_dir}` is `{workspace_root}/docs/ba/{slug}`, written absolute.

| File | Folder | PDF |
|---|---|---|
| `yeu-cau.yaml` (mode `start`) | `{workspace_root}/.agent-hub/docs/{slug}/` | `{docs_dir}/yeu-cau.pdf` |
| `ban-giao.yaml` (mode `end`) | same | `{docs_dir}/ban-giao.pdf` |

`{slug}` has no date. A change is the same file edited in place with ids kept, then a build with a new `--note`; the build adds the version (1, 2, ...) and prints it with the history table in the PDF. ba-user never writes a version, a date or the manifest `docs.yaml`.

## Build

Nothing is built after a ba-user write: until the end of the run the YAML source is the document. At the end main thread runs `agent-hub docs build --docs-dir {docs_dir} --doc <doc> --note "<one line>"` once per required document, then `agent-hub docs clean --docs-dir {docs_dir}`. Order: `yeu-cau` before the `ba-user` mode `end` spawn, so that `answers_version` names a built version; then `ke-hoach` (L3, with `--source` naming its `plan.vi.md`) and `ban-giao`. No Chrome: the build exits 1, writes nothing, and the run stops there; there is no `.md` or HTML fallback.

## 1. What ba-user writes at the start: `yeu-cau.yaml`

Only what the sources say; a fact they lack goes to `open_questions`, never into a field.

```yaml
title: str                   # the request's name
summary: str                 # 1-3 sentences: who asked, what for, why; none_stated when no purpose is given
requirements: [{id: R1, text: str}]          # "<who> can <what>, to <why>", in the customer's words
acceptance:   [{id: A1, text: str, covers: [R1], how: str}]   # "Khi ... thì ..." form, the R ids it checks, the way it is verified
out_of_scope: [str]          # only what the customer said
open_questions: [str]        # "<question> - <who answers>"; every missing fact that matters and every contradiction, both quotes kept
```

| Field | PDF label |
|---|---|
| `summary` | opening paragraph |
| `requirements` | Yêu cầu (Mã, Nội dung) |
| `acceptance` | Tiêu chí chấp nhận (Mã, Nội dung, Bao phủ) |
| `out_of_scope` | Ngoài phạm vi |
| `open_questions` | Câu hỏi mở |

`acceptance[]` are the done items the user confirms before any code (`agent-hub/refs/docs-catalogue.md § Done items and the feature record`). `how` holds the way the sources say a line is verified and is not printed in the PDF; when they say none, leave it `""` and add an open question. Every `R` needs a line that covers it; an `R` without one is an open question too.

A deadline, budget, rule or named system the customer gave is a requirement line of its own. Who uses it and who decides go into `summary`.

## 2. What brainstorm reads (`requirements_doc`)

The brief's `requirements_doc` is `{docs_dir}/yeu-cau.pdf`, which may not be built yet; its source is `{workspace_root}/.agent-hub/docs/{slug}/yeu-cau.yaml` and its version is `docs.yeu-cau.version` of `docs.yaml` in the same folder, 1 when it was never built. Brainstorm reads the source in Intake and takes, by field:

| Field | Brainstorm uses it as |
|---|---|
| `requirements[]` `R<n>` | the problem statement; each `R` is covered by the plan or named out of scope with its reason |
| `out_of_scope[]` | initial scope and non-goals; a conflict with the code is a clarify question, not a silent change |
| constraint lines of `requirements[]` | `constraints[]` |
| `acceptance[]` `A<n>` | the seed of the acceptance list; it may sharpen the wording, never drop an `A` silently |
| `open_questions[]` | the first clarify questions; a decision the document already answers is never asked again |

`none_stated` is an unknown, never a fact. The document is the customer's; brainstorm never edits it. A change goes back through `/ba start` (same file, ids kept). Brainstorm records which task covers which id as `requirements_map` in its machine record (`R1: [1.1, 1.2]`, `A1: [1.2]`) and the version it planned against as `requirements_doc_version` (`refs/plan-lane.md`).

## 3. What ba-user writes at the end: `ban-giao.yaml`

Compiled from the finished run's report, never from the code. Main thread builds `delivered` and passes it:

```jsonc
{ "requirements": [{ "id": "R1", "outcome": "done|partial|not_done|unknown", "seen": "what the customer will see", "source": "final-reply section or record" }],
  "acceptance":   [{ "id": "A1", "result": "pass|fail|unknown", "source": "validation line or test report section" }],
  "changes":      [{ "item": "string", "reason": "as the report states it" }],
  "tests":        { "by_kind": [{ "kind": "happy", "pass": 0, "fail": 0, "skip": 0, "waived": 0 }],
                    "cases": [{ "id": "TC-1.1-1", "title": "string", "kind": "happy", "result": "pass|fail|skip", "req": "R1|A1|null" }] },
  "open":         [{ "item": "string", "who": "string" }] }
```

| `delivered` field | Taken from |
|---|---|
| `requirements[].outcome`, `seen` | the final reply's Summary, the ticked tasks of `requirements_map`, the user's final-gate answer |
| `acceptance[].result` | the final reply's Validation, test's `by_kind` and cases of the `A<n>` scenarios, copied not recomputed |
| `tests` | the report's `## Test cases by type` (`by_kind`) and `## Test case list` (`cases`), copied, never recounted; the titles come from `cases.md`, `req` from its last column |
| `changes[]` | rulings ledger, `accepted_partial` tasks, dropped scope, the reason each states |
| `open[]` | the final reply's Risk and Blocker, deferred errors, `none_stated` items still open |

No outcome in these sources: `unknown`. A requirement is `done` only when its tasks are ticked and the final gate was `Approve`.

```yaml
answers_version: 3           # docs.yeu-cau.version of docs.yaml when ba-user writes
items: [{id: R1, status: done|partial|not-done, note: str}]   # one row per R and A id of that version, none missing
how_to_check: [str]          # test result by kind, copied with its source
limits: [str]                # not done or changed against the request, and what is still open, with the reason or the one who answers
```

| `delivered` value | `status` | `note` |
|---|---|---|
| `done` / `pass` | `done` | what the customer sees; for an `A`, the source |
| `partial` | `partial` | what the customer sees and what is missing |
| `not_done` / `fail` | `not-done` | the reason as the report states it |
| `unknown` | `not-done` | `no_outcome` |

A `done` row with an empty `note` fails the end check. A dropped id (`(bỏ)` in `yeu-cau.yaml`) gets `not-done` with the note `bỏ`. Kind names for `how_to_check`: happy Luồng chính · edge Dữ liệu biên · error Lỗi · fallback Dự phòng · timeout Quá thời gian · retry Thử lại · security Bảo mật · partial_failure Lỗi giữa chừng · concurrency Chạy đồng thời · migration Chuyển dữ liệu cũ.

| Field | PDF label |
|---|---|
| `items` | Kết quả theo mã (Mã, Trạng thái: Xong / Một phần / Chưa làm, Ghi chú) |
| `how_to_check` | Cách kiểm tra |
| `limits` | Giới hạn |

The PDF prints `Theo yêu cầu phiên bản <answers_version>`. A `ban-giao.yaml` whose `answers_version` is not the current `yeu-cau` version fails `agent-hub check docs` (D4).
