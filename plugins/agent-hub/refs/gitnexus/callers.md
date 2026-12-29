# GitNexus callers
<Owner: skills/gitnexus-flow/SKILL.md>
<Read when: an agent needs the exact GitNexus tool chain, trigger and output for its own role>

| Caller | When | Command | Data |
|---|---|---|---|
| `brainstorm` | scope, Phase 5 | `query` → `context` → `impact`; `api_impact` over a route or contract | entry points, `d=1` blast radius → `file_shortlist`, `binding_scope.files_allowed[]` |
| `brainstorm` | `mode=plan-write` | `impact` on shared symbols; `api_impact` on routes | dependency edges → the plan's wave order evidence, contract consumers |
| `implement` | gate 4, before saving a shared symbol | `impact`; `api_impact` | what breaks at `d=1`; the route's consumers |
| `implement` | closeout step 1, after coding and review | `detect_changes(scope='unstaged')`, then `gitnexus analyze --force --skip-skills --index-only` per sub-repo; `group_sync` across repos; in a linked worktree `detect_changes` only | changed symbols; a fresh graph |
| `reviewer` | reviewing a diff | `impact` on shared symbols; `api_impact` on routes; `detect_changes` | who else breaks; only planned files changed |
| `test` | retest scope | `context` → `api_impact`; `route_map` | which cases the change reaches; the routes |
| `devops` | bootstrap | `detect_changes` | what is really deployed, against the plan |
