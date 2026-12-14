# Output object
<Owner: agents/test.md § Output>
<Read when: building the final return, after the run's report is written.>

---

Keys of the run result a test spawn returns:

```jsonc
{ "status": "completed|failed|needs_revision|needs_user_input|in_progress", "task_id": "string", "plan_id": "string", "summary": "≤3 sentences",
  "failure_type": "transient|flaky|regression|new_failure|fixable|needs_replan|escalate|null", "reason": "task_schema_incomplete|flows_missing|null",
  "gate": "GREEN|RED",   // RED while a planned case, a fidelity finding or a major exploratory case fails
  "thinking_mode": "string", "drivers": [{ "tc_id": "string", "driver": "string", "fallback_reason": "string|null" }],
  "passed_test_case_ids": [], "failed_test_case_ids": [], "not_run_test_case_ids": [],
  "flow_results": [{ "test_case_id": "string", "failed_stage": "string", "hung": "boolean", "severity": "critical|major" }],
  "by_kind": {"happy": {"pass": 0, "fail": 0, "skip": 0, "waived": 0}},   // every kind of cases.md § Kinds; skip = not_run; a kind with no case needs waived > 0, unless the task's `kinds: n/a <kinds> — <reason>` line in tasks.md lists that kind (return-check reads it from `openspec/changes/<plan_id>/tasks.md` for the return's task_id); such a kind needs no waiver and test must not add one
  "case_results": [{ "id": "TC-1.1-1", "covers": "string", "layer": "string", "kind": "string", "result": "pass|fail|skip", "planned": true, "req": "R1|A1|null" }],   // one row per case run, planned and added, ids of `cases.md`; the report prints it
  "ac_coverage": [{ "scenario": "string", "test": "string", "covered": true }], "missing_test_cases": [{ "scenario": "string", "why_needed": "string" }],
  "exploratory_cases": [{ "id": "string", "oracle": "string", "status": "pass|fail|suspected", "severity": "major|minor|null" }],
  "fidelity_findings": [{ "screen": "string", "verdict": "extra|missing", "source_ref": "string" }],
  "mode": "browser|mobile|characterization|script",
  "tested": {"unit": {"run": 0, "passed": 0, "failed": 0, "not_run": 0}},   // required with GREEN: also integration, e2e_ui, device; UI change (mode browser|mobile or an e2e case) needs e2e_ui (mobile: device) run>0, passed>0, failed 0, run=passed+failed+not_run; `mode` required
  "not_tested": [{ "what": "string", "why": "string" }],   // required with GREEN
  "needs_devops": "boolean", "progress_path": "string|null", "user_questions": [], "baselines_promoted": [],
  "commands": [{ "cmd": "string", "exit": 0, "evidence_path": "string", "tc_id": "string|null" }], "cleanup_done": "boolean",
}
```
