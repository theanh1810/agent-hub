# Architecture export
<Owner: agents/implement.md>
<Read when: the user asks to export or describe a project's architecture as a diagram; never in an L0, L1, L2 or L3 default flow>

---

One drawing of a whole subsystem, made on demand with the skill `agent-hub-diagrams:archify` of the optional plugin `agent-hub-diagrams` (Apache-2.0). A single change's flow drawing stays `refs/diagram.md` with `agent-hub-diagrams:diagram-design`, unchanged.

1. **Trigger**: the user asks to export or describe the project's architecture. Nothing else starts it.
2. **Scout first**: main thread sends one read-only `scout` scan per subsystem and passes `scout_results_refs[]` on. The scan lists ALL agents and dirs it finds (`agents/`, `skills/`, `commands/`, `templates/`, `lib/` and the rest), because archify's model-written candidate JSON picks the scope and the trial diagram (observed in one trial on 2026-12-07, unrecorded) named only 5 of 10 agents and left out four folders. No drawing from memory.
3. **Implement draws**: reads the plugin's `skills/archify/SKILL.md` by path (Glob `**/skills/archify/SKILL.md` in the plugin cache; none found: `skipped: plugin agent-hub-diagrams not installed`, no failure), reads the skill's `references/agent-hub.md` for the commands and network notes, builds the candidate from the scout facts and runs `finalize` with `ARCHIFY_UPDATE_CHECK_DISABLED=1` and `ARCHIFY_UPDATE_NOTICE_DISABLED=1` set (offline, 4 gates in about 5 s, observed in one trial on 2026-12-07, unrecorded). Brainstorm has no Skill tool: it only describes what to draw and never invokes the skill or runs a command. Never writes inside the skill folder, never runs its install or update verbs, never writes the explainer mode line into `~/.claude/CLAUDE.md` (archify writes it only when the user asks; this flow never does). <!-- scrub-allow: user config path -->
4. **No origin remote**: `validate` fails with "Evidence repository must have an origin remote" when the repo has none (agent-hub has none). Run against a local clone checked out at HEAD with a dummy origin and `link_mode` local-only, and tell the user the diagram shows committed state only. For any repo, the evidence field `meta.repository.revision` must be the full 40-hex `git rev-parse HEAD`; `HEAD` or a short sha fails validate with `/meta/repository/revision must match pattern "^[a-fA-F0-9]{40}$"`.
5. **Output path**: `docs/changes/adhoc/{YYYY-MM-DD}-{repo}-architecture/diagrams/<n>-<slug>.html` (`refs/artifact-layout.md`); archify's default `.archify/` folder is never created.
6. **Cost**: the trial used about 40-50k tokens, mostly reading `SKILL.md` and its references: say so before starting.
7. **Limit**: node 18 or newer and a Chromium for browser-check may be missing; a missing one is `skipped: <what>`, never a failed task.
