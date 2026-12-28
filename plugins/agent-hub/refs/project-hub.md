# Project hub

<Owner: refs/artifact-layout.md § Where the workspace root is>
<Read when: setting up or changing a project hub, writing a hub or repo instruction file, or deciding where a product's document goes>

---

## The hub

A hub is one folder per product, `{CODE_ROOT}/<name>/`. A repo is either linked into it (its real folder stays where it was) or already sits inside it.

```
{CODE_ROOT}/<name>/
├── AGENTS.md                     shared product rules
├── CLAUDE.md -> AGENTS.md        relative link
├── .agent-hub/
│   ├── project.json              repos and base branches
│   ├── docs/<slug>/              document sources and manifest
│   └── worktrees/                worktree markers
├── docs/                         requirements, hand-overs, brainstorm, reviews, change records
├── openspec/                     one spec layer for the whole product
├── .worktrees/<repo>--<name>/    worktrees of the project's repos
├── <repo> -> <real folder>       linked repo
└── <repo>/                       repo that physically sits here
```

| Command | Does |
|---|---|
| `agent-hub project init <name> --repo <path>` | makes `openspec/`, `docs/`, the links and `project.json`, and registers the hub; a repo already inside gets no link |
| `agent-hub project add-repo <name> [--repo <path>]` | the same for a further repo; without `--repo`, needs `--scaffold` or `--bridge` |
| `--scaffold`, on either | writes the hub pair from `templates/project/AGENTS.md` |
| `--bridge`, on either | in each linked repo's main checkout, links `CLAUDE.local.md` to the hub's `AGENTS.md` and lists it in `.git/info/exclude` |
| `agent-hub project own <repo>` | records a repo that keeps its own documents; refused for a repo of a project |

No command moves a repo, changes a tracked file or overwrites a file of the user's; `project.json` or a registry that cannot be read stops the command.

`--repo` given a worktree records its main checkout. A repo of another project is refused, and so is a project folder inside the repo. Without `--scaffold` the hub's `AGENTS.md` stays as it is: add the new repo's table row by hand.

## Which repo belongs where

- **In a project**: the hub holds its documents, whether the session started in the hub, in a repo or in a worktree of one.
- **Own**: the repo's main checkout holds them; a product of one repo needs no hub.
- **Undecided** (in no project, not recorded as own, no `openspec/`, `docs/ba/` or `.agent-hub/docs/` yet): in a lane with documents the docs gate refuses the spawn and names the two ways out. Main thread asks the user once; the registry keeps the answer. An absolute `docs_dir` that already holds its manifest still passes.

## What lives where

| Item | Home |
|---|---|
| requirements, plans, hand-overs, specs, brainstorm, reviews | the hub |
| repo map, product terms, cross-repo contracts, shared services | the hub's `AGENTS.md` |
| build and test commands, architecture, code style, technical docs that change with the code | the repo, in git |
| real env files | the repo's main checkout; the worktree hook links them into a worktree without opening or copying them |
| shared local services | one instance for all products |

Links run hub to repo and worktree to main checkout. A repo never commits a link into a hub: the path would be dead in every other clone.

## Instruction files

What loads by itself (seen on 2026-12-28, Claude Code 2.1.358 and codex-cli 0.159.2):

| Session in | Claude reads | Codex reads |
|---|---|---|
| the hub | the hub pair; no repo file | the hub's `AGENTS.md` |
| a repo inside the hub, or a hub worktree | the repo pair and the hub's `CLAUDE.md` | the repo's `AGENTS.md` |
| a linked repo | the repo pair, plus the hub text through the bridge only | the repo's `AGENTS.md` |

An `@import` that leaves the start folder did not load without an approval, so the hub pair and the bridge are links. Hence the hub's `AGENTS.md` tells the reader to open `<repo>/AGENTS.md` first. A search from the hub does not enter a linked repo: name the repo path with a trailing `/`.

### One home per rule

| Level | Holds | Does not hold | Limit |
|---|---|---|---|
| user `CLAUDE.md` | personal preferences | project facts | 10 lines |
| agent-hub plugin | workflow, gates, safety, document lanes | product facts | its own checks |
| hub `AGENTS.md` | the shared product rows of § What lives where | commands or style of one repo | 60 lines, 5 KB |
| repo `AGENTS.md` | commands, architecture, traps, what never to edit | workflow, other repos, tool adverts | 120 lines, 8 KB |
| subfolder pair | rules for that folder only | anything needed everywhere | 60 lines |
| linked reference docs | long detail, read when the task needs it | "always read" orders | none |

### Writing them

1. Shared text goes in `AGENTS.md`. A repo's `CLAUDE.md` is the line `@AGENTS.md` plus Claude-only lines: an import inside the repo survives a checkout where links are off.
2. A committed repo file makes sense alone and never names the hub path.
3. A rule appears at one level. A repo that differs states the exception itself.
4. Write only what the code does not show: commands, traps, decisions. No directory listings or symbol counts.
5. No GitNexus block (`skills/gitnexus-flow/SKILL.md` covers it); run `gitnexus analyze` with `--skip-skills --index-only` so it is not written back.
6. Leave a block that a tool generates and re-adds.
7. A rule that must never be broken belongs in a hook, a linter or a test.
8. Codex started at a repo root loads no subfolder file: the root file points to it, for example "before editing `src/`, read `src/AGENTS.md`".
9. An instruction file of a team repo is edited only on the user's word; until then the draft stays in the hub.
