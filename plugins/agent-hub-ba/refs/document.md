# The three documents and their contract

Read by `ba-user` at workflow steps 2 and 3, by brainstorm when the brief carries `requirements_doc`, and by main thread when it builds `delivered`. The reader is the customer, the PM and the dev team: plain business Vietnamese, no file path, line number, code identifier, or the words agent, subagent, brainstorm, prompt, model. Short sentences, a table only where a row repeats. The skeletons to copy: `${CLAUDE_PLUGIN_ROOT}/templates/yeu-cau-template.md` and `ban-giao-template.md`.

## Fixed phrases (copy byte for byte)

| Key | Text |
|---|---|
| `none_stated` | Khách chưa nói |
| `no_outcome` | Chưa có thông tin |
| `note_start` | Tài liệu này ghi lại đúng lời khách; chưa phân tích, chưa ước lượng. |
| `note_end` | Tài liệu này ghi lại kết quả theo báo cáo cuối; không kiểm tra lại. |

## Stable ids

`R<n>` a requirement, `A<n>` an acceptance line, numbered from 1 in the order written, never renumbered after brainstorm has read the file; a new line takes the next number, a dropped line keeps its row marked `bỏ`. The ids are how the start document, the plan and the hand-over meet.

## 1. What ba-user writes at the start: `yeu-cau.md`

Headings in this order; a section with nothing in the sources holds `none_stated`. Nothing is written that the sources do not say.

| Heading | Holds |
|---|---|
| Title line | name, date, who asked, `note_start` |
| Bối cảnh | why, in the customer's words |
| Người dùng | who uses it, who decides |
| Yêu cầu | table `R<n>` · "Ai cần gì, để làm gì" · the customer's quote |
| Phạm vi | "Trong phạm vi" and "Ngoài phạm vi", only what was said |
| Ràng buộc | deadline, budget, rules, systems the customer named |
| Tiêu chí nghiệm thu | table `A<n>` · the `R` it checks · "Khi ... thì ..." |
| Việc đang mở | item · who answers; every missing fact that matters and every contradiction |
| Nguồn | each input by name |

## 2. What brainstorm reads (`requirements_doc`)

The brief's `requirements_doc` is the path of `yeu-cau.md`. Brainstorm reads it in Intake and takes, by heading:

| Heading | Brainstorm uses it as |
|---|---|
| Yêu cầu `R<n>` | the problem statement; each `R` is covered by the plan or named out of scope with its reason |
| Phạm vi | initial scope and non-goals; a conflict with the code is a clarify question, not a silent change |
| Ràng buộc | `constraints[]` |
| Tiêu chí nghiệm thu `A<n>` | the seed of the acceptance list; it may sharpen the wording, never drop an `A` silently |
| Việc đang mở | the first clarify questions; a decision the document already answers is never asked again |

`none_stated` is an unknown, never a fact. The document is the customer's; brainstorm never edits it. A change goes back through `/ba start` (a re-run the same day rewrites in place, ids kept). Brainstorm records which task covers which id as `requirements_map` in its machine record (`R1: [1.1, 1.2]`, `A1: [1.2]`).

Kind names in the hand-over: happy Luồng chính · edge Dữ liệu biên · error Lỗi · fallback Dự phòng · timeout Quá thời gian · retry Thử lại · security Bảo mật · partial_failure Lỗi giữa chừng · concurrency Chạy đồng thời · migration Chuyển dữ liệu cũ.

## 3. What ba-user writes at the end: `ban-giao.md`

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

No outcome in these sources: `unknown` (printed as `no_outcome`). A requirement is `done` only when its tasks are ticked and the final gate was `Approve`.

Headings in this order: Title line (name, date, link to `yeu-cau.md`, `note_end`) · Tóm tắt (three lines: asked, delivered, left) · Kết quả theo yêu cầu (`R<n>`, requirement, outcome as Đã xong / Xong một phần / Chưa làm / `no_outcome`, one line of what the customer sees) · Kết quả nghiệm thu (`A<n>`, "Khi ... thì ...", Đạt / Không đạt / `no_outcome`, source) · Kết quả kiểm thử (two tables: by kind with Đạt / Lỗi / Bỏ qua / Miễn, then one row per case; kind names below) · Chưa làm hoặc đổi so với yêu cầu · Việc đang mở · Nguồn.
