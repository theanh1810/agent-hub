# agentHub fleet notes: diagram-design

Read this file after SKILL.md. `${CLAUDE_SKILL_DIR}` is the folder that holds SKILL.md (the parent of `references/`).
When the text reaches you unexpanded, use that folder as an absolute path.

## Checks (run exactly these, from any working directory)

- Geometry: `python3 -B -I ${CLAUDE_SKILL_DIR}/scripts/verify_geometry.py <file>`
- Self check: `python3 -B -I ${CLAUDE_SKILL_DIR}/scripts/self_check.py <file> [--offline]`

Both read only the diagram file and this skill's own `assets/`. Use `--offline` when the network is off.

## Where things live

- Write the diagram under the project (the path the task names), never inside this plugin folder: a plugin update replaces it.
- Onboarding edits `references/style-guide.md` inside this folder, and a plugin update erases that edit. Save a custom skin as a
  named profile (`references/profiles.md`; profiles live in `~/.diagram-design/profiles`, which survives updates) and reapply it after an update.
- The seven slash commands of the plugin are `/agent-hub-diagrams:doctor`, `export-diagram`, `import-drawio`, `import-excalidraw`,
  `import-mermaid`, `import-plantuml` and `profile`.
