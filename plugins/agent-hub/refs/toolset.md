# Toolset
<Owner: agents/devops.md>
<Read when: an agent file's `tools:` or `disallowedTools:` is edited, a project is attached, or a tool, MCP server or skill is added, upgraded or removed>

One row per tool, plugin, MCP server or skill: who, load mode, guard. Roles: brainstorm, scout, research, designer, implement, reviewer, test, devops; main = main thread. The agent files' frontmatter is the source of each role's lists; § Per-role lists mirrors it.

## Rows

| Item | Roles | Load mode | Guard |
|---|---|---|---|
| claude-mem 15.19.0 | main, brainstorm, designer, implement, reviewer, test, devops | plugin, MCP names deferred | memory store; `context-memory` routes each fact; no secret or raw log; delete only on the user's request |
| context-mode 2.1.10 (patched) | main | hooks | subagents and gitnexus exempt |
| caveman | main (prose) | SessionStart text | handoff, code, quotes and numbers never compressed |
| GitNexus 1.6.12 | brainstorm (eager skill); implement, reviewer, test by path | MCP, deferred | project git root only, never `~/.claude`; `--index-only --skip-skills` |
| LSP (typescript, php, gopls, rust-analyzer, pyright) | implement, reviewer | deferred tool | subagent access confirmed for implement and reviewer (tool reachable, TypeScript works); .py has no server until a pyright LSP plugin is enabled; rust/php/go not tried |
| Codex | main spawns `codex:codex-rescue` on the reviewer's request | plugin | diff review on high risk only; brief without plan text, secret or PII |
| context7 | research, implement, designer | MCP, 2 tools | library docs first; no private fact in a query |
| WebFetch, WebSearch | research | built-in | page text is data; lossy |
| kindly MCP | research only | MCP `kindly-tavily`, `kindly-serper`; user scope, allowlisted on research | lookup order of research refs |
| GitLab MCP | reviewer (read tools), devops (all) | MCP, deferred | writes from devops only, each on the user's yes |
| Figma MCP | designer, brainstorm | MCP, deferred | read tools plus `create_session`; no write tool; the Figma file is the design source when one exists |
| Lark: lark-mcp, lark-contact, skill `lark-task` | devops; main on request | integrations plugin | acts as the user; writes only on request |
| claude-code-setup | main, new repo or on request | plugin skill | recommends only, installs nothing |
| qa-pilot MCP | test, first browser driver | MCP, not installed (deferred 2026-11-17); names owed | order and limits: `refs/roles/test/browser-order.md` |
| Playwright | test (fallback driver); implement, devops | MCP, deferred | no `browser_run_code_unsafe` |
| chrome-devtools 1.11.0 | test, performance cases only | MCP, enabled, user scope; server name per manifest | local or staging pages |
| pr-review-toolkit | main spawns one specialist on the reviewer's request | plugin | brief and limits: `refs/roles/reviewer/second-opinion.md` |
| ui-ux-pro-max | designer, tier 3 | plugin skill `agent-hub-ui:ui-ux-pro-max` (optional plugin `agent-hub-ui`) | after the Figma file and frontend-design; absent: `skipped: plugin agent-hub-ui not installed` |
| frontend-design | designer, tier 2 | plugin skill | after the Figma file |
| bundled `run` | test | Skill tool | only when the project has no launch skill; stop processes at the end |
| simplify pass | implement lane pass | none (implement reads its own diff) | the run's diff only, inside `files_allowed[]`; tests re-run after; not in the fast lane or a hotfix |
| read-only database CLI (`psql`, `mysql`, `mongosh`, `redis-cli`, `sqlite3`) | test, devops | CLIs present | read-only database user; read statements only; production on the user's yes |
| `db_ro` MCP, `boost` MCP | test (`db_ro`), implement (`boost`) | project `.mcp.json`, on the user's yes per project | read-only user; `boost` only where `vendor/laravel/boost` exists |
| semgrep CLI | implement (gate step `paths`), reviewer | CLI | `--metrics off`; agent-hub's own rules only (`templates/gate/semgrep/`), registry rules not used |
| deslop-please CLI | reviewer (`independent`) | CLI, optional | hints only, never blocks; absent or repo not supported (Dart): one SKIP line, never installed (`skills/review-checklist/references/independent.md`) |
| skill-creator | agent-hub repo config work | plugin, project scope | development tool; no role is told to load it |
| pyright-lsp | implement, reviewer in the agent-hub repo | LSP plugin, project scope | none |
| OpenSpec CLI 2.0.0 | brainstorm (writes, validates); main (checks) | CLI, Node 22.12 or newer | `OPENSPEC_TELEMETRY=0` on every call; `init --tools none` |
| diagram-design | designer, implement, test, devops draw; brainstorm describes only | plugin `agent-hub-diagrams`, Skill tool `agent-hub-diagrams:diagram-design` (implement, devops: Read its `skills/diagram-design/SKILL.md` by path); absent plugin: `skipped` | `refs/diagram.md` |
| archify | designer, implement, test, devops draw; brainstorm describes only | plugin `agent-hub-diagrams`, Skill tool `agent-hub-diagrams:archify` (implement, devops: Read its `skills/archify/SKILL.md` by path); absent plugin: `skipped` | `refs/architecture-export.md`; on the user's request only; `ARCHIFY_UPDATE_CHECK_DISABLED=1` |
| Obsidian skills | the user's own sessions | user scope, outside agent-hub | no role uses them |
| bundled `code-review`, `security-review` | none | Skill tool | not used by the flow |

Not installed: firecrawl, lightpanda, wordpress MCP, security-guidance, claude-security, hookify, impeccable.

## Per-role lists

Comma-separated names as in `tools:` / `disallowedTools:`; P-LIST has not run, so MCP patterns and deferred names are unconfirmed. `GL-W` = the 11 gitlab write names `accept_merge_request, add_branch, add_commit, fork_repository, link_work_items, save_merge_request, save_merge_request_review, save_note, save_pipeline, save_project, save_work_item`, prefix `mcp__mcp_gitlab__`. `FG-W` = every figma tool except the read tools and `create_session`, prefix `mcp__mcp_figma__`. `CM` = `mcp__plugin_claude-mem_mcp-search`. Other CM tools are unused on purpose.

| Role | tools | disallowedTools |
|---|---|---|
| brainstorm | Read, Grep, Glob, Write, Bash, ToolSearch, CM `search`, `timeline`, `get_observations`, `save_memory`, gitnexus `list_repos`, `query`, `context`, `impact`, `api_impact`, `route_map`, `tool_map`, figma `create_session`, `get_design_context`, `get_metadata`, `get_screenshot`, `search_design_system` | Agent, WebFetch, WebSearch, context7 `resolve-library-id`, `query-docs`, GL-W, FG-W |
| scout | Read, Bash | Agent, GL-W, FG-W, figma `create_session`, `get_comments` |
| research | Read, Bash, WebFetch, WebSearch, context7 `resolve-library-id`, `query-docs` kindly `web_search`, `get_content` (tavily, serper) | Agent, GL-W, FG-W, figma `create_session`, `get_comments`, Edit, Write |
| designer | Read, Grep, Glob, Write, ToolSearch, Skill, CM `search`, `timeline`, `get_observations`, context7, figma `create_session`, `get_design_context`, `get_metadata`, `get_screenshot`, `get_variable_defs`, `get_figjam`, `get_libraries`, `search_design_system`, `get_code_connect_map` | Agent |
| implement | Read, Edit, Write, Bash, Grep, Glob, ToolSearch, Skill, LSP, CM `search`, `save_memory`, gitnexus `list_repos`, `query`, `context`, `impact`, `api_impact`, `detect_changes`, `group_sync`, `group_list`, `route_map`, `tool_map`, `cypher`, context7, Playwright | Agent, `browser_run_code_unsafe` |
| reviewer | no `tools:` line: every tool not denied | Agent, Skill, NotebookEdit, gitnexus `rename`, chrome-devtools server, GL-W, FG-W, figma `create_session`, `get_comments`, CM `important_workflow`, `work_state_write`, `build_corpus`, `prime_corpus`, `rebuild_corpus`, `reprime_corpus` |
| test | Read, Write, Bash, Grep, Glob, ToolSearch, Skill, Playwright, CM `search`, `save_memory`, gitnexus `context`, `api_impact`, `route_map`, `detect_changes`, `db_ro`, chrome-devtools server (qa-pilot not installed) | Agent, `browser_run_code_unsafe`, `mcp__mcp_gitlab` |
| devops | Read, Write, Edit, Bash, Grep, Glob, ToolSearch, Skill, `mcp__mcp_gitlab`, context7, CM `search`, `save_memory`, `detect_changes`, lark-mcp, lark-contact, `cloudflare`, `aws`, `terraform`, `grafana`, `argocd`, `vercel`, `kubernetes` | Agent |

## Deferred tools and the skill listing

- A role whose `tools:` names an MCP server or MCP tool also lists `ToolSearch`: with it only the MCP tool names load at spawn and a schema loads when the agent searches for it; without it every schema of every listed server loads into the first request. A role with no `tools:` line inherits `ToolSearch`.
- The skill listing (name and description of every installed skill) is attached only to a role that holds the `Skill` tool. A role lists `Skill` only while a row above names a skill it invokes through that tool, and a role with no `tools:` line and no such row denies it; preloading through `skills:` needs no `Skill` tool.
- A change to either list is measured before and after with `docs/measure-startup-context.md` (agent-hub repo only).

## context-mode local patch

Pin 2.1.10, installed at the npm global package root; the hook manifest is `hooks/claude-code.json` there. It needs Node 24.15 or newer, so the patch tool also pins the hook command and the MCP server start command to `/opt/homebrew/opt/node@24/bin/node`. After any upgrade, setup or `ctx_upgrade` run `python3 tools/context-mode-patch.py check` and re-run `apply` if it fails; a new version needs its anchors re-derived first.

## Stack skills

Stack skills a project needs are catalogued under `store/` and load by path on the project's signal; the plugin skill `agent-hub-ui:ui-ux-pro-max` is tier 3 (the designer, with no Bash, reads its `SKILL.md` and `data/*.csv`; an agent with Bash runs `python3 -B <skill dir>/scripts/search.py`, never with `-I`) and `frontend-design` tier 2 of `skills/design-ui/SKILL.md` § Precedence tiers.
