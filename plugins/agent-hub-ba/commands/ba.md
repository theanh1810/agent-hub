---
description: "Run the ba-user agent: write the YAML source of the start requirements document (input for brainstorm) or of the end hand-over document; the PDFs are built once, at the end of the run. No code analysis."
---

# /ba — Requirements document at the start, hand-over document at the end

`ba-user` only records, in YAML; brainstorm does all analysis; main thread builds the PDFs once, at the end of the run. The customer reads `{docs_dir}/yeu-cau.pdf` and `ban-giao.pdf`; there is no `.md` copy (`agent-hub/refs/docs-catalogue.md`). `{docs_dir}` is `{workspace_root}/docs/ba/{slug}`, written absolute everywhere (`{workspace_root}`: `agent-hub/refs/artifact-layout.md § Where the workspace root is`).

## Steps

1. Pick the mode: `/ba start <name>` before work, `/ba end <name>` after the run closes. Spawn `Agent(subagent_type="agent-hub-ba:ba-user")` with the brief lines `lane: <the run's lane>`, `docs_dir: {docs_dir}` and `mode: <start|end>`, and this JSON:

```json
{
  "mode": "start | end",
  "slug": "<kebab-case of the name>",
  "customer_words": "<the request verbatim; for end, the original request or empty>",
  "source_paths": [],
  "delivered": null
}
```

2. Mode `end`: main thread first builds `yeu-cau.pdf` (step 4), then fills `delivered` from the closed run's final reply and records by the table of `refs/document.md § 3`, and adds `{workspace_root}/.agent-hub/docs/{slug}/yeu-cau.yaml` to `source_paths`.
3. On `needs_user_input` main thread calls `AskUserQuestion` with the agent's questions and re-spawns with the answers added to the brief.
4. PDFs are built at the end of the run only, never after a mode `start` write, whatever the agent's `## Next Step` names: `agent-hub docs build --docs-dir {docs_dir} --doc <yeu-cau|ban-giao> --note "<one line: what changed>"` (order: `refs/document.md § Build`), then `agent-hub docs clean --docs-dir {docs_dir}`. A build that exits non-zero stops the run.
5. Mode `start`: main thread passes `{docs_dir}/yeu-cau.pdf` (source `{workspace_root}/.agent-hub/docs/{slug}/yeu-cau.yaml`) to brainstorm as `requirements_doc`, with `docs_dir:`; it does not analyse the document itself. Main thread replies, in the user's language, with the source path and the open-question count.

## Args (optional)

| Arg | What it changes |
|---|---|
| `/ba start <name>` | mode `start` |
| `/ba end <name>` | mode `end` |
| `… src=<path>[,<path>]` | `source_paths` = the listed files (notes, brief, chat export, final report) |
