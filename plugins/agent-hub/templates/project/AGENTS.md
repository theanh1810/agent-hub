# {name}

One product, several repos. Each folder below is one repo.

| Repo | What it is | Stack |
|---|---|---|
{repos}

## Before you edit
- Read `<repo>/AGENTS.md` first; it is not loaded from this folder. Its rules win inside that repo.
- Search with the repo path and a trailing `/`, e.g. `rg text <repo>/`. A search from this folder skips linked repos.
- Run git, build and test commands inside the repo, not here.

## Documents
- Requirements, plans, specs, reviews and hand-overs go in this folder: `docs/`, `openspec/`, `.agent-hub/docs/`.
- Never create `openspec/`, `docs/ba/` or `.agent-hub/` inside a repo.
- Technical docs that change with the code stay in that repo's `docs/`.

## API changes
- Find every consumer in the other repos before changing a route or a response.

## Local services and env
- Never start a second copy of a local service that already runs.
- Each repo's main checkout holds the only real env file; worktrees link to it.
- Never open or print an env file. Ask before adding a variable.
