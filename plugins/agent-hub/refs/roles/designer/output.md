# Output object
<Owner: agents/designer.md § Output>
<Read when: Workflow step 7, building the returned JSON.>

---

Keys of the brief a designer returns (shape: `rules/core.md § Handoff contract`; field-by-field agreement with DESIGN.md: `refs/roles/designer/brief-schema.md`):

```jsonc
{
  "status": "completed|needs_user_input|needs_more_context|needs_design_clarification|in_progress|failed",
  "needs_devops": "boolean",   // an asset must be fetched; devops fetches, then designer re-runs
  "design_brief_path": "{plan_dir}/design/{slug}/DESIGN.md", "platform": "string", "ux_summary": "≤3 sentences",
  "information_architecture": { "screens": [{ "id": "S1", "name": "", "purpose": "", "covers_step": "UC-042 step 2|null", "entry_from": [], "exits_to": [] }], "primary_flow": [], "edge_flows": [] },
  "chosen_pattern": { "id": "catalog id", "why": "", "rejected": [{ "id": "", "why_not": "" }] },
  "screens_detail": [{ "id": "S1", "layout_primitive": "", "components": [{ "name": "", "role": "", "origin": "source|requested" }], "states": [], "responsive": "" }],
  "tokens": {}, "state_matrix": {}, "design_dials": {}, "copy_draft": [{ "screen": "S1", "element": "", "text": "", "status": "ac_fixed|draft" }], "accessibility_floor": {},
  "user_questions": [], "open_questions": [],   // refs/option-explanation.md § The user_questions block
  "design_source": { "kind": "figma|image|existing_screen|none", "ref": "string|null" }, "requested_elements": [], "red_questions": [{ "id": "RQ-1", "status": "open|added|declined" }],
  "implement_hooks": { "files_to_create_or_touch": [] }, "confidence": "0-1"
}
```
