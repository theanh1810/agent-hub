# agentHub fleet notes: archify

Read this file after SKILL.md. `${CLAUDE_SKILL_DIR}` is the folder that holds SKILL.md (the parent of `references/`).
When the text reaches you unexpanded, use that folder as an absolute path.

## Run

- Command: `node ${CLAUDE_SKILL_DIR}/bin/archify.mjs <subcommand> ...` (Node 18 or newer; no `npm install`).
- Set both variables on every run: `ARCHIFY_UPDATE_CHECK_DISABLED=1` and `ARCHIFY_UPDATE_NOTICE_DISABLED=1`.
- Google Chrome must be installed for the browser check (`ARCHIFY_CHROME` names a binary elsewhere). Without it the gate fails; report that.
- Output goes under the project's `.archify/<type>-<slug>-<timestamp>/` unless the task names another folder.

## Network

- The brand-logo fetch has no off switch and runs only for an `http(s)` brand link in the diagram JSON. Put no `http(s)` brand links in the JSON.
- The update check writes `~/Library/Caches/archify-skill`; the first variable above turns it off.

## Evidence from a repository

- The evidence repo needs an `origin` remote and a 40-hex revision. A repo without an origin: make a local clone (`git clone <repo> <dir>`) and pass that clone as `--repo-root`; pass the full revision, never a branch or a short sha.

## Trim

This plugin ships the core of archify: no `modules/`, `pr/`, `delta/`, `migrations/`, `recipes/`, `brand-marks/` and no `story/` beyond `story/vendor/`.
A receipt therefore has no `codeAnalysisOffer`; every other gate is unchanged.
