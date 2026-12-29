---
name: gitnexus-flow
description: Use when an agent must find entry points, callers or callees, route or API impact, or validate task boundaries before editing shared code or planning across systems. Gives the callers, callees and blast radius of a symbol or route. Triggers on "before editing shared code", "api impact", "find caller", "route map", "graph query".
user-invocable: false
allowed-tools:
  - Read
  - Grep
  - Glob
  - mcp__gitnexus__list_repos
  - mcp__gitnexus__query
  - mcp__gitnexus__context
  - mcp__gitnexus__impact
  - mcp__gitnexus__api_impact
  - mcp__gitnexus__route_map
  - mcp__gitnexus__tool_map
  - mcp__gitnexus__detect_changes
  - Bash(gitnexus analyze --force --skip-skills --index-only)
model: inherit
---

# GitNexus Flow

The primary code graph: use it before reading files when dependency or impact matters.

Use before changing a shared or exported symbol or a route or handler contract, or when a wave order or consumer list depends on the answer. Skip for a one-file edit with full context, a docs or config tweak.

## In a linked worktree

`git rev-parse --git-dir` and `--git-common-dir` differ: never run `gitnexus analyze` there (each index costs 92-318 MB). Pass the main checkout (the first entry of `git worktree list`) as `repo` to every query and compare its own HEAD in step 1; refresh a stale index in the main checkout only. That index is the base-branch view, not the worktree's edits: for files the branch changed use `Grep` and `LSP`, and say so in `Risks`. `detect_changes` also takes `worktree: <absolute worktree path>`.

## Steps

1. `list_repos`: confirm the repo is indexed. Then compare the `Commit:` of the repo's `gitnexus list` entry with `git rev-parse HEAD` in its git root; behind or not indexed: an agent with `Bash` runs `gitnexus analyze --force --skip-skills --index-only` first (§ Stale index); without `Bash`: grep or Glob, report the conclusion as stale.
2. `query`: intent-driven search; capture top entry points.
3. `context`: callers, callees, refs, module of a candidate symbol.
4. `impact` (`target` + `direction`): blast radius and affected symbols by depth (`d=1` breaks). Required when the answer decides wave order, a consumer list, or a change to a shared symbol.
5. `api_impact` (a `route`, or a handler `file`): required before changing a route or handler contract; the only tool that lists route consumers, the response fields they read and the middleware guarding them.
6. `route_map` / `tool_map`: HTTP routes / MCP tools. `cypher`: only for queries the above cannot express.
7. `detect_changes(scope='unstaged')`: before commit or handoff, confirm only planned files and symbols changed; put the result in the handoff.
Prefix: `mcp__gitnexus__`.

A shared symbol reached over a route needs both `impact` and `api_impact`. Cross-repo groups: `group_list | group_sync`.

## Inside `binding_scope`

- Symbols come from `symbols_allowed[]`, files opened after a query stay in `files_allowed[]`, and `tools_allowed[]` / `tools_forbidden[]` decide which tools run.
- `api_impact` may inspect a route or handler outside the edit scope: it is the contract gate (`agents/implement.md` gate 4).
- `research_complete: true`: use the graph for the blast-radius check only, not to re-derive the cause.
- A result reaching a file outside `files_allowed[]` is a scope finding: stop, `needs_revision`, `reason: scope_extension_needed`. Widening is brainstorm's call.

Bug fix: grep every caller of the function about to be touched, then fix the root cause once in the shared code.

## Stale index

A graph missing recent files: an agent with `Bash` runs `gitnexus analyze --force --skip-skills --index-only` in each sub-repo's own git root (its main checkout, § In a linked worktree; not `{workspace_root}`; closeout step 1, `refs/closeout.md`); cross-repo: `group_sync`. Without `analyze`: grep or Glob, record the limitation in `Risks`, report the conclusion as stale. The index holds analyzed files only: a file with uncommitted edits, or an untracked one, is invisible to `impact` and `api_impact` unless `--force` ran after the edit; for those files use `Grep` and `LSP`, and say so in `Risks`.

## Who calls it

Your row is in `refs/gitnexus/callers.md`: `brainstorm` · `implement` · `reviewer` · `test` · `devops`.

## Key rules

1. GitNexus indexes only a project repo's main checkout, never a linked worktree; `~/.claude` is never indexed (user, 2026-09-26: "what would it need inside claude, delete it").
2. Reindex is closeout step 1 plus § Stale index; no hook reindexes.

## Gotchas

- A `Class.method` lookup returns not found: pass the name with `-f <file>` or the uid (recorded 2026-09-28).
- `gitnexus analyze` is a no-op when HEAD is unchanged, so uncommitted edits need `--force` (recorded 2026-09-28).
- Without `--skip-skills` 1.6.12 copies 6 skills into the repo, and without `--index-only` it rewrites a tracked AGENTS.md or CLAUDE.md section (recorded 2026-09-28).
- An old MCP process on a new index fails with a database-version error: report it so the user reconnects with `/mcp`.
- 1.6.12 misses gin routes under `router.Group`, so an empty `route_map` or `api_impact` is not proof of no consumers.

## Red flags

| Thought | Reality |
|---|---|
| "The graph said nothing, so nothing breaks" | A stale graph says nothing; refresh, or grep and say so. |
| "One query returned more files, so widen scope" | That is a scope finding. |
