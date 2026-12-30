# agent-hub maintainer rules

This repo builds the `agent-hub` Claude Code plugin and its six optional plugins (`agent-hub-auditor`, `agent-hub-ba`, `agent-hub-diagrams`, `agent-hub-integrations`, `agent-hub-local-services`, `agent-hub-ui`). These rules are for maintainers; the shipped plugins do not carry this file.

## Design in one paragraph

Ten agents: brainstorm, scout, research, designer, implement, reviewer, test, devops, and the haiku helpers astra-run and astra-write. The main thread routes by the risk flags and the lane table in `plugins/agent-hub/rules/core.md § Routing` (lanes in `plugins/agent-hub/refs/lanes.md`); no agent routes, plans or varies by effort; effort is set per spawn (`refs/effort-routing.md`). The first section of the core states the four principles. A plan is an OpenSpec change folder written by brainstorm plus a detailed Vietnamese plan document, checked by machine only (`agent-hub check plan`). Documents of a registered project live in its hub folder (`agent-hub project`); the PDFs a person reads are built once, at the end of a run (`refs/docs-catalogue.md`). One reviewer pass covers every change, before its commit or with its batch (`refs/lanes.md § Batch`); second opinions follow `refs/roles/reviewer/second-opinion.md`. A vetted text-only skill store lives in `plugins/agent-hub/store/` (`agent-hub store match`). The memory store is claude-mem. Third-party text is carried verbatim with attribution: `THIRD_PARTY_NOTICES.md`, `tools/upstream/manifest.yaml`, check `quoted_passages_attributed`.

## Before a release

A person, not an agent, runs `/doctor prompt-audit plugins/agent-hub` in an interactive session at each release and after the default model changes, and applies only the proposals that pass the prune test of `plugins/agent-hub/refs/rule-authoring.md § Agent-file criteria`; no agent runs it, since it would mean a nested claude session.

1. Run `python3 tools/check.py ruleset` (or `bash tools/check-ruleset.sh`). It checks the tree under `plugins/agent-hub`. Windows maintainers need bash for this mode (Git Bash or WSL).
2. Run the unit tests, one directory at a time: `python3 -B -I -m unittest discover -s tests/<dir> -p 'test_*.py'` for `auditor`, `hooks`, `local-services`, `scripts` and `tools`. `unittest` is the one runner (the suites are `unittest` classes and need no pytest); `tests/conftest.py` only lets `pytest` import the same files and is not a second runner. `test_moment` pins its own environment (no `CLAUDE_*` or `AGENT_HUB_*` variable of the caller reaches it).
   Before a release also run `python3 tools/check.py installed` (read-only: prints `DRIFT` for each file of the installed cache copy that differs from the repo).
3. Run `python3 tools/scrub_check.py --require-private`. It must report 0 findings: no personal paths, no decision citations, no non-English text left in shipped files. Never commit the private pattern file it reads.
4. Package with `python3 tools/package.py`. It validates the tree first; `--no-validate` is for debugging only, never for a release.
5. Add one short `CHANGELOG.md` entry for the release, taking the Unreleased section.

## Versions and tags

- Versions follow SemVer 2.0.0. While 0.x, new behaviour or a stricter or breaking gate takes a new MINOR and fixes alone take a new PATCH; 1.0.0 is the user's call.
- All plugins carry one version.
- `CHANGELOG.md` holds one entry per released version, `## X.Y.Z - YYYY-MM-DD`, with that version and its release date; `check.py ruleset` compares the newest one with every `plugin.json`.
- Each release has an annotated tag `vX.Y.Z` on its `release` commit, and the tag message holds the source commit sha.
- A published tag stays where it is, under its name; a bad release is fixed by a new PATCH.
- `release` moves by fast-forward only.

## Publishing

After the gates above, on the maintainer's say-so:

1. Commit and push the source branch.
2. Run `python3 tools/package.py` on that commit; it writes `build/release/`.
3. In a worktree of `origin/release`, `rsync -a --delete --exclude .git --exclude .agent-hub-package <source>/build/release/ ./`, then commit `agent-hub release X.Y.Z`.
4. `git tag -a vX.Y.Z -m "agent-hub X.Y.Z, source <source commit sha>"`.
5. `git push origin HEAD:release vX.Y.Z`.
6. `claude plugin marketplace update agent-hub`, then `claude plugin update <name>@agent-hub` for each plugin; restart the session so new hooks load.

## Working rules

- Edit shipped rules under `plugins/`; `tools/` and `tests/` hold maintainer scripts and are not shipped.
- `tools/v2-manifest.tsv` lists every tracked path; the check `tree_matches_manifest` keeps the tree and the manifest equal.
- Rules, agents, skills and commands are written in English.
- Quoted third-party text changes only through `tools/upstream/` (pinned copy and manifest entry), never by hand.
- No push, no marketplace update and no install of a third-party tool (OpenSpec, qa-pilot, kindly, pr-review-toolkit) without the maintainer's say-so.
