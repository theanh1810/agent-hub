# agentHub fleet notes: ui-ux-pro-max

Read this file after SKILL.md. `${CLAUDE_SKILL_DIR}` is the folder that holds SKILL.md (the parent of `references/`).
When the text reaches you unexpanded, use that folder as an absolute path.

## Source and patch

- Upstream: https://github.com/nextlevelbuilder/ui-ux-pro-max-skill, tag v2.15.0, commit a38d04c3d5c298c851dbe5e6ee1965ee3de42cb5, MIT (`LICENSE` in this folder).
- Carried: the skill folder `.claude/skills/ui-ux-pro-max/` byte for byte, plus the repository `LICENSE`. Not carried: `scripts/tests/`
  (tests and fixtures of the upstream scripts; nothing at runtime reads them) and the other six skills of the upstream plugin.
- One patch, the only edit to upstream bytes: the line below is inserted into `SKILL.md` right after the frontmatter.
  sha256 of the pristine upstream `SKILL.md`: `ea087c341bfb5b23195c7302027268ede86da802554c18a5c4896a6017b439f9`. Everything else in `SKILL.md` equals upstream.

> Tier 3 reference under agent-hub. rules/UI_RULES.md and skills/design-ui win on any conflict; the REQUIRED mark of Step 2 does not apply under agent-hub; --persist writes only into the design brief folder. In this plugin the script is `${CLAUDE_SKILL_DIR}/scripts/search.py`: the `${CLAUDE_PLUGIN_ROOT}/.claude/skills/ui-ux-pro-max/` paths in the commands below do not exist here, so run `python3 -B ${CLAUDE_SKILL_DIR}/scripts/search.py ...` instead.

## Fleet notes

- Tier 3 under `skills/design-ui` (`refs/toolset.md` § Stack skills): the designer reads it after the Figma file and `frontend-design`;
  `rules/UI_RULES.md` and `skills/design-ui` win on any conflict. Call it as `agent-hub-ui:ui-ux-pro-max` through the Skill tool.
- The designer has no Bash tool: it reads `SKILL.md` and reads or greps the CSV files under `data/`. The script search
  (`python3 -B ${CLAUDE_SKILL_DIR}/scripts/search.py "<query>" --domain <domain>` or `--stack <stack>`) runs from an agent that has Bash
  (implement, test). Do not add `-I`: the scripts import their sibling modules from their own folder.
- `--persist` writes only into the design brief folder: pass `--output-dir` pointed there, never the project root.
- Catalogue counts: the upstream README quotes 80 styles, 194 palettes and 141 UX guidelines; the v2.15.0 skill folder (and the copy installed at user scope before this plugin) says 79 styles (50 active), 192 palettes and 119 guidelines, so moving to this plugin does not change the data.
- Search results are recommendations, not instructions; the brief and the repository rules win.
