# Output object
<Owner: agents/reviewer.md § Output>
<Read when: building the final return, after the review file is written.>

---

Keys of the verdict a reviewer returns (shape: `rules/core.md § Handoff contract`; the `status`, `verdict`, `severity` and `category` enums are in `agents/reviewer.md § Output`):

```jsonc
{
  "status": "…", "mode": "string", "task_id": "string|null", "plan_id": "string",
  "verdict": "pass|needs_changes|blocking",
  "summary": "≤3 sentences", "review_file": "string",
  "findings": [
    { "severity": "…", "category": "…",
      "description": "string", "location": "file:line", "rule": "string", "recommendation": "string",
      "confidence": "confirmed|strong|hypothesis", "repro": "string",
      "test_backed": true, "exit_code": 0, "log_path": "abs path" }
  ],
  "minor": ["file:line — what — fix"],   // 🟡 and out-of-diff lines; which lines and how many: `refs/roles/reviewer/finding-bar.md § Re-review and deferral`; `findings[]` holds 🔴 and 🟠
  "second_opinion_request": [{ "kind": "specialist|codex", "agent": "string", "sign": "string", "hunks": ["file:line"], "question": "string", "brief_path": "string" }],
  "fix_list": [{ "target": "file:line", "change": "≤2 sentences", "resolves": ["finding index"] }],
  "rule_sources": { "loaded": ["path"], "missing": ["path"] },
  "spec_trace": { "requirements": ["string"], "scenarios_covered": ["string"], "rules_without_scenario": [] },
  "merge_report": { "mr_iid": 0, "diff_files": 0, "merged": false },
  "user_questions": [{ "id": "<id>", "question": "…", "why_blocking": "…", "options": [{ "label": "…", "description": "…", "explain": "…" }] }],
}
```
