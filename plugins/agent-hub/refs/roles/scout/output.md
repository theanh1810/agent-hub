# Output object
<Owner: agents/scout.md § Output>
<Read when: Workflow step 4, building the returned JSON.>

---

Line 1 is the header, the raw JSON object from line 2 (shape: `rules/core.md § Handoff contract`):

```jsonc
{ "status": "completed|needs_revision|failed", "mode": "scan", "scan_round": 1, "sub_question": "string",
  "hits": ["Defs:", "path:line — `symbol` — ≤6-word note"], "counts": {},
  "commands_run": [{ "tool": "Bash|Read", "cmd": "string", "exit": "int|null", "stderr_first_line": "string", "cross_check": "none|python3|positive_control" }],
  "zero_results": [{ "pattern": "string", "cmd": "string", "exit": 1, "stderr": "string", "positive_control": "cmd → N hits" }],
  "expansion_needed": [{ "evidence": "path:line", "points_to": "path or URL", "why": "string" }],
  "ambiguities": [{ "what": "string", "evidence": "path:line" }],
  "not_reached": ["item left unsearched or unverified when the rounds ended"],
  "shortlist_coverage": { "read": ["path"], "not_read": ["path"], "reason": "string" },
  "confidence": 0.0, "reason": "input_incomplete:<field>|search_failed|string|null",
  "handoff": { "understanding": "", "files_touched_or_referenced": [], "changes_or_findings": "",
               "validation_done": "", "risks": [], "next_step": "" } }
```
