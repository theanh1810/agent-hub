# Toolset
<Owner: agents/devops.md>
<Read when: an agent pass edits `tools:` or `disallowedTools:` of an agent file, a project is attached to the fleet, or a tool, MCP server or stack skill is added, upgraded or removed>

The standard toolset of agent-hub: what is installed where, what each agent may use, what is denied and why. Every tool name below is copied from a file under `docs/changes/agent-hub-toolset-attach/evidence/`, named in the cell; a cell marked `per project, verify at install` is installed per repo and its names are not fixed here. Agent files (`agents/*.md`) carry the rows of § Per-agent tools in their frontmatter; `tools/check-ruleset.sh` compares the two.

## Install levels

| Level | Holds | Pin and flags source |
|---|---|---|
| User scope (`~/.claude`) | claude-mem, context-mode, gitlab and figma servers, LSP plugins, review CLIs, `ui-ux-pro-max` | evidence/claude-mem.yaml, evidence/context-mode.yaml, evidence/mcp-official.yaml, evidence/lsp-cli.yaml, evidence/skills-copy.yaml |
| Project `.mcp.json` | per-project servers (a mobile MCP, a database MCP) | per project, verify at install |
| Project `.claude/settings.json` and skills | the stack skills a repo needs, `AGENT_HUB_FORMAT_ON_EDIT` | per project, verify at install |
| The plugin (`agent-hub`) | agents, skills, rules, hooks, this file | the repo |

## Per-agent tools

One row per agent. `tools` and `disallowedTools` are the frontmatter lines; MCP names come only from the evidence file named in the cell.

| Agent | tools | MCP | CLI | skills | disallowedTools |
|---|---|---|---|---|---|
| orchestrator | per its frontmatter today | none | none | agent-bootstrap | Agent |
| brainstorm | read tools of its frontmatter | claude-mem tools: evidence/claude-mem.yaml; gitnexus read tools | none | agent-bootstrap, context-memory | Agent, WebFetch, WebSearch, context7 (brainstorm uses scout) |
| scout | Read, Bash, WebFetch, WebSearch | context7 | none | context-memory, fleet-core | Agent |
| planner | per its frontmatter today | claude-mem tools: evidence/claude-mem.yaml | none | planning-dag | Agent |
| designer | adds Skill | the 19 figma read tools of evidence/mcp-official.yaml (mcp_figma tools marked read; R34, DC-32) | none | design-ui, ui-ux-pro-max (tier 3) | Agent plus the common deny |
| implement | adds Skill and LSP | claude-mem tools: evidence/claude-mem.yaml; gitnexus impact tools | LSP binaries: evidence/lsp-cli.yaml | stack skills of the repo | Agent plus the common deny |
| reviewer | read tools | gitlab read tools: evidence/mcp-official.yaml; claude-mem 12 read tools and save_memory: evidence/claude-mem.yaml | `semgrep scan --metrics off` | review-checklist | Agent, gitlab write tools: evidence/mcp-official.yaml |
| test | playwright minus `browser_run_code_unsafe`; claude-in-chrome | chrome-devtools-mcp 1.11.0, installed disabled (evidence/lsp-cli.yaml), minus its deny list (per project, verify at install); claude-mem 12 read tools and save_memory: evidence/claude-mem.yaml | database by CLI with a read-only user | testing-e2e | Agent plus the deny lists below |
| devops | gitlab full, context7, claude-mem, gitnexus detect_changes, lark, the 7 cloud servers (cloudflare, aws, terraform, grafana, argocd, vercel, kubernetes) by server-level entry; a name of a server that is not installed is dropped silently (only if evidence/claude-mem.yaml V2 (a) holds, else per project, verify at install) | evidence/mcp-official.yaml | cloud CLIs | devops-deploy, one stack skill pointer | Agent |
| auditor | Read, Write, Bash, Grep, Glob, ToolSearch | claude-mem read tools: evidence/claude-mem.yaml; gitlab read tools: evidence/mcp-official.yaml | `agent-hub lesson sight` | none | Agent plus every write MCP |

## Deny lists

| List | Names | Source |
|---|---|---|
| common deny | Agent; the 11 gitlab write names and the 26 figma write names below (on every agent, designer included, DC-32); mem0 deny as per-tool names, not a server-level entry, until a test proves that form | evidence/mcp-official.yaml and evidence/claude-mem.yaml |
| gitlab write tools (11) | `accept_merge_request`, `add_branch`, `add_commit`, `fork_repository`, `link_work_items`, `save_merge_request`, `save_merge_request_review`, `save_note`, `save_pipeline`, `save_project`, `save_work_item` (prefix `mcp__mcp_gitlab__`); the official server has no read-only mode, so they sit on every non-devops agent | evidence/mcp-official.yaml |
| figma write tools (26) | `add_code_connect_map`, `create_generative_plugin`, `create_new_file`, `create_session`, `create_shader`, `generate_diagram`, `generate_figma_design`, `generate_image`, `generate_vector_illustration`, `get_comments`, `html_to_figma`, `send_code_connect_mappings`, `send_code_to_figma`, `update_generative_plugin`, `update_shader`, `upload_assets`, `use_figma`, `weave_cancel_tool_run`, `weave_find_model`, `weave_get_model_run_output`, `weave_get_tool_inputs`, `weave_get_tool_run_output`, `weave_list_tools`, `weave_run_model`, `weave_run_tool`, `weave_upload_asset` (prefix `mcp__mcp_figma__`), including create_session, get_comments and the nine weave_ tools (weave_run_tool and weave_run_model spend credits); denied on every agent, designer included (R34, DC-32) | evidence/mcp-official.yaml |
| playwright | `browser_run_code_unsafe` | the playwright plugin (per project, verify at install) |
| chrome-devtools | its deny list is not recorded (the plugin is installed disabled, evidence/lsp-cli.yaml) | per project, verify at install |

## Stack skills

Staged copy: `~/.claude-vendor/jeffallan-skills/` (evidence/skills-copy.yaml lists each sha); a project copies the skills it needs from there. 15 of the 19 picked dirs are staged: typescript-pro, javascript-pro, vue-expert, vue-expert-js, php-pro, laravel-specialist, wordpress-pro, golang-pro, rust-engineer, nestjs-expert, postgres-pro, database-optimizer, cli-developer, monitoring-expert, sre-engineer. flutter-expert, terraform-engineer, kubernetes-specialist and devops-engineer are not staged because their SKILL.md runs install or network commands, and they are not offered as copyable. The installed `ui-ux-pro-max` SKILL.md calls a plugin-root path that does not resolve for a user skill; its script is `~/.claude/skills/ui-ux-pro-max/scripts/search.py`. Vercel and expo skills are installed per project, with deploy and submit skills for devops only. `ui-ux-pro-max` is tier 3 and `frontend-design` tier 2 of `skills/design-ui/SKILL.md` § Precedence tiers. <!-- scrub-allow: user-scope skill path, not a fleet file -->

## context-mode local patch

Pin 2.1.10 (evidence/context-mode.yaml), installed at the npm global package root; the hook manifest is `hooks/claude-code.json` there. It needs Node 24.15 or newer, so the patch tool also pins the hook command to `/opt/homebrew/opt/node@24/bin/node` and `check` reports an error when the pin is missing; the same patch pins the MCP server start command, so the `ctx_*` tools start under the same node. After any upgrade, setup or `ctx_upgrade` run `python3 tools/context-mode-patch.py check` and re-run `apply` if it fails; the check never reads SHA256SUMS; a new version needs its anchors re-derived first.

## claude-mem as installed

Server `plugin:claude-mem:mcp-search`, 19 tools: 12 read, `save_memory`, and 6 other tools (important_workflow, work_state_write, build_corpus, prime_corpus, rebuild_corpus, reprime_corpus) that can write; the 12 read tools are `dumb_search`, `search`, `timeline`, `get_observations`, `get_tool_uses`, `work_state_read`, `session_start_context`, `smart_search`, `smart_unfold`, `smart_outline`, `list_corpora`, `query_corpus`; a server-level entry in `tools:` grants all 19, so only an agent that may have all 19 gets it. There is no update or delete tool: a wrong memory is corrected by a new save stating `supersedes #<old id>` and the reason, and an actual delete happens only on the user's explicit request, through devops calling the worker DELETE `/api/observation/:id` on `http://127.0.0.1:37701` for that exact id. Accepted risks: the observer uses the user's Claude subscription, its hooks run on nvm node 22, and the installer posted once to cmem.ai despite the telemetry opt-out (evidence/claude-mem.yaml).
## Official GitLab and Figma

GitLab has no read-only mode, so its write names stay on every non-devops deny list. A session started before OAuth keeps the old servers: complete OAuth and run every check of these servers in a fresh session (evidence/mcp-official.yaml).
## LSP and CLI pins

rust-analyzer-lsp enabled (rust-analyzer 1.96.0), gopls v0.24.0 in `~/.local/bin`, intelephense 1.18.5 (no --version flag, read its package.json), typescript 6.0.3 unchanged, glab 1.130.0, gh 2.102.0, semgrep 1.185.0 installed by uv in `~/.local/bin` and always run with `--metrics off`, chrome-devtools-mcp 1.11.0 installed disabled; Vue and Dart deferred (evidence/lsp-cli.yaml).

## Licences

GitNexus PolyForm-Noncommercial, personal use only. context-mode ELv2, personal patch. intelephense free tier. semgrep CLI LGPL.

## Not installed

wshobson skills (reference only), Prisma, Notion and L04, apk-reverse and security-audit, superpowers, kindly. sequential-thinking stays for brainstorm and planner only.
