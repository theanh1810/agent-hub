# Output object
<Owner: agents/implement.md § Output>
<Read when: Workflow step 8, once the task is finished and its result is written back.>

---

Keys of the task result an implement spawn returns:

```jsonc
{ "status": "completed|in_progress|needs_revision|needs_user_input|blocked_needs_spec|needs_design_clarification|failed",
  "task_id": "string", "summary": "<=3 sentences", "done_task_ids": [], "remaining_task_ids": [],
  "reason": "string|null", "plan_change_request": "string|null", "missing_task_keys": [],
  "new_dependency": "string|null", "pattern_reference": "file:line", "spec_question": "string|null", "blocked_at": "file:line|null", "progress_path": "string|null",
  "needs_devops": "boolean",
  "closeout": null,   // object from the closeout task only: reindex, diff_matches_plan, unplanned_paths, acceptance_frozen, spec_synced, memory, cleanup, diagram; a tweak's keys: `refs/roles/implement/close-task.md § Tweak close`
  "extra": { "mode": "string", "files_modified": 0, "lines_changed": 0,
    "test_results": { "total": 0, "passed": 0, "failed": 0, "commands": [{ "cmd": "string", "exit": 0, "evidence_path": "string", "tc_id": "string|null" }] },
    "baseline": { "head": "sha|no-git", "dirty_paths": [] }, "red_before_fix": { "cmd": "string", "exit": 1, "evidence_path": "string" },
    "gate": { "exit": 0, "log": "path", "lines": [] },   // refs/roles/implement/sources.md § Running the checks; null from a spawn that ran no gate; a ceiling stop (`in_progress`, `reason: soft_ceiling|hard_ceiling`) runs no gate, so `gate` and `extra.test_results` are both null there and main thread re-runs the gates (`refs/turn-budget.md § The ceiling`)
    "acceptance": { "files": [{ "path": "string", "sha256": "string" }], "red": { "cmd": "string", "exit": 1, "evidence_path": "string" } },   // refs/roles/implement/sources.md § Acceptance tests; null when no item applies
    "findings": [{ "severity": "blocking|warning|suggestion", "category": "string", "description": "string", "location": "string" }] },
  "user_questions": [{ "id": "string", "question": "string", "why_blocking": "string", "options": [{ "label": "string", "description": "string", "explain": "string" }] }],
}
```
