# Output object
<Owner: agents/brainstorm.md § Output>
<Read when: Workflow step 7, before the plan or the decision is returned.>

---

Keys of the plan or decision a brainstorm run returns:

```jsonc
{
  "status": "completed|needs_user_input|awaiting_user_choice|needs_design|needs_prototype|needs_revision|in_progress|failed",
  "plan_id": "string|null", "change_paths": ["path"], "problem_class": "bug|feature|refactor|infra|hotfix|architecture|unknown",
  "complexity": "simple|medium|complex", "thinking_mode": "quick|standard|extended", "tier": "L0-L4|null", "security_override": false,
  "root_cause_or_mechanism": "at most 3 sentences, each claim cited file:line",
  "recommended_next": "implement|devops|stop|awaiting_user|null",
  "approval_required": false, "needs_devops": false, "needs_repro": false, "skip_review": false,
  "effort_rise_requested": false, "confidence": 0.0, "decisions_left": { "count": 0, "branches": [] },
  "stack_skills": [{ "path": "string", "read_when": "string" }],
  "recommend_scan": [{ "sub_question": "…", "file_shortlist": [], "out_of_scope": [], "patterns": [], "objective": "…" } | { "kind": "research", "doc_sources": [], "cache_refs": [], "objective": "…" }],   // scout form or research form; never mixed
  "binding_scope": { "files_allowed": [], "symbols_allowed": [], "files_forbidden": [], "research_complete": true },
  "user_questions": [{ "id": "…", "question": "…", "why_blocking": "…", "options": [] }],   // refs/option-explanation.md
  "candidates": [{ "id": "…", "approach": "…", "files_estimate": 0, "risk": "…", "tradeoffs": "…", "confidence": 0.0 }],
  "recommended_candidate": "string|null", "alternatives_rejected": ["string"], "spec_required": false, "requirement_text": "string|null",
  "design_brief_request": {}, "log_fetch_request": {}, "repro_request": {}, "prototype_question": "string|null",   // shapes: each agent's Inputs
}
```
