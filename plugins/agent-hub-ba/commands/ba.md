---
description: "Run the ba-user agent: write the start requirements document (input for brainstorm) or the end hand-over document for the customer. No code analysis."
---

# /ba — Requirements document at the start, hand-over document at the end

`ba-user` only records; brainstorm does all analysis. Every `docs/…` path resolves from `{workspace_root}`.

## Steps

1. Pick the mode: `/ba start <name>` before work, `/ba end <name>` after the run closes. Spawn `Agent(subagent_type="agent-hub-ba:ba-user")` with:

```json
{
  "mode": "start | end",
  "slug": "<kebab-case of the name>",
  "date": "<today YYYY-MM-DD>",
  "customer_words": "<the request verbatim; for end, the original request or empty>",
  "source_paths": [],
  "delivered": null
}
```

2. Mode `end`: main thread fills `delivered` from the closed run's final reply and records by the table of `refs/document.md § 3`, and adds `yeu-cau.md` to `source_paths`.
3. On `needs_user_input` main thread calls `AskUserQuestion` with the agent's questions and re-spawns with the answers added to the brief.
4. Mode `start`: main thread passes the file path to brainstorm as `requirements_doc`; it does not analyse the document itself. Main thread replies, in the user's language, with the file path, its size and the open-item count.

## Args (optional)

| Arg | What it changes |
|---|---|
| `/ba start <name>` | mode `start` |
| `/ba end <name>` | mode `end` |
| `… src=<path>[,<path>]` | `source_paths` = the listed files (notes, brief, chat export, final report) |
