---
description: "Run the ba-user agent: write a business document (screens redrawn from source, flows, requirements, timeline, acceptance) and a technical BA PDF for a feature under docs/ba/."
---

# /ba — Business document and technical BA file for a feature

Invoke the `ba-user` agent on the project at cwd. Every `docs/…` path resolves from `{workspace_root}`.

## Steps

1. Spawn `Agent(subagent_type="agent-hub-ba:ba-user")` with:

```json
{
  "app_root": "<cwd unless given>",
  "feature": "<name from the args, or 'all' for the whole application>",
  "spec_paths": [],
  "tasks_path": null,
  "slug": "<kebab-case of the feature>",
  "date": "<today YYYY-MM-DD>"
}
```

2. On `needs_user_input` main thread calls `AskUserQuestion` with the agent's questions and re-spawns with the answers added to the brief.
3. Main thread replies, in the user's language, with the folder path, the two (or three) file paths with sizes, the open-item count, and, when the agent reports `pdf: "skipped: no Chrome, PDF not built"`, that the PDF was not built and an HTML file sits in its place.

## Args (optional)

| Arg | What it changes |
|---|---|
| `/ba <feature>` | `feature` = the name |
| `/ba <feature> spec=<path>[,<path>]` | `spec_paths` = the listed files |
| `/ba <feature> tasks=<path>` | `tasks_path` = the file |
| `/ba all` | `feature` = the whole application |
