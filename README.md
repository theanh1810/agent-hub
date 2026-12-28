# agentHub

A multi-agent workflow for Claude Code. The main thread routes each request by risk flags and a lane table to ten agents: brainstorm, scout, research, designer, implement, reviewer, test, devops and two small helpers, astra-run and astra-write (`agent-hub-ba` and `agent-hub-auditor` each add one more). A short core of four principles governs every lane. Larger changes are planned as OpenSpec change folders written by brainstorm, with a detailed Vietnamese plan document, and checked by machine before any code is written. One reviewer pass covers every change, before its commit or with its batch.

## Install

```
/plugin marketplace add theanh1810/agent-hub#release
/plugin install agent-hub@agent-hub
```

Installing asks for one setting, the reply language (see Reply language).

## Prerequisites

- A Claude Code version that supports plugins with `userConfig`.
- Python 3.11 or newer, on the PATH as `python3` on every OS: every hook and command calls `python3`. On Windows the python.org installer provides only `python` and `py`, so install Python from the Microsoft Store (it provides `python3`) or add a `python3` alias on the PATH before installing. On macOS the python3 that ships with the Command Line Tools is 3.9, so install a newer one. A missing Python is reported, not skipped silently.
- git.

## Optional parts

Each optional plugin installs the same way: `/plugin install <name>@agent-hub`.

| Plugin | What it adds |
|---|---|
| `agent-hub-auditor` | `/audit`: scores what the agents did in a time window and writes a report under `docs/audits/` |
| `agent-hub-integrations` | the `lark-task` skill and MCP launcher scripts |
| `agent-hub-local-services` | the Docker preflight hook and the local-services reference |
| `agent-hub-diagrams` | the `diagram-design` and `archify` skills the agents call for flow and architecture drawings, plus seven diagram slash commands |
| `agent-hub-ui` | the `ui-ux-pro-max` skill (styles, palettes, font pairings, UX guidelines, stack guidance) the designer reads as its tier 3 source |

Optional tools, and what happens without them:

| Tool | Without it |
|---|---|
| GitNexus (code graph) | agents fall back to grep and say so |
| claude-mem (the memory store) | no cross-project memory; the project memory file still works |
| Context7 | library questions are answered from the repository and its docs |
| Playwright plugin | the test agent cannot drive a browser; it reports which cases it could not run |
| context-mode (output filter; optional, user-installed, see `plugins/agent-hub/refs/toolset.md`) | terminal output is not shortened |

## Human documents, project folders and worktree cleanup

`agent-hub` declares `agent-hub-ba` as a dependency (`"dependencies": ["agent-hub-ba"]` in its `plugin.json`), so `/ba` and the requirements and hand-over documents come with it; install both from the same marketplace. The dependency uses the bare name, which should resolve inside the same marketplace; this is untested until an install. If a plugin manager rejects it, change the entry to `agent-hub-ba@agent-hub`.

- **Human documents are PDF only.** A customer-facing set sits in `docs/ba/{slug}/`: `yeu-cau.pdf` (requirements), `ban-giao.pdf` (hand-over) and, for a full plan, `ke-hoach.pdf`. Each is Vietnamese, has a version and a history table, and has no `.md` copy. Acceptance and plan approval happen on the text (YAML source, `plan.vi.md`); each required PDF is built once, at the end of the run. Everything the agents read (YAML sources, the manifest `docs.yaml`, plan files) stays in `.agent-hub/docs/{slug}/` and the plan folder. The PDF is rendered through Chrome; without Chrome the build fails and writes nothing. Layout and checks: `plugins/agent-hub/refs/docs-catalogue.md`.
- **`agent-hub docs build|check|clean`.** `docs build --docs-dir DIR --doc yeu-cau|ban-giao|ke-hoach --note TEXT` renders one PDF and updates the manifest (`--wording-only` marks a version that only rewords, so what answered the version before still counts); `agent-hub check docs DIR --stage start|plan|pre-end|end` runs the gate checks; `docs clean` lists leftovers of the docs artefact area and removes, only with `--apply`, the files the hub generated; any other file is listed as `KEEP unknown` and stays. The separate `--whole-workspace` flag, for the user only, widens the listing to every file outside the allowlist; a tracked file is never removed.
- **The project hub is the home of documents.** `agent-hub project init NAME --repo PATH [--repo PATH ...]` creates a parent project folder (under `~/Code` unless `--root` says otherwise) with `openspec/`, `docs/`, a symlink to each repo and `.agent-hub/project.json`, and registers it; `project add-repo` adds another repo later. Documents of a registered repo and of its worktrees then live in the hub. `--scaffold` writes the hub's `AGENTS.md` and a `CLAUDE.md` link to it, `--bridge` links an untracked `CLAUDE.local.md` in each repo to it; neither overwrites a file. A repo that keeps its own documents is recorded with `agent-hub project own REPO`. For a repo with neither and no documents yet, the docs gate refuses a spawn that needs documents and names both commands. The `docs` key of `project.json` sets what the gate checks: `required` (default), `end-only` or `off`.
- **Worktree reap.** At session start, in a parent project, a hook removes the worktrees whose branch is already merged, with a plain `git worktree remove` and local checks only; it keeps every worktree it is unsure of. Run `agent-hub worktree-reap` by hand to see the verdicts, and add `--apply` to remove.
- **Brief lines.** The docs gate reads three lines of an agent brief: `lane:` (`L0`, `L1`, `L2-direct`, `L2`, `L-cfg`, `L3`, `L-inv`, `L-ops`, `tweak` or `spike`; `hotfix` or `hotfix: true` for a hotfix), `docs_dir:` (`docs/ba/{slug}`) and `plan_dir:` (`openspec/changes/{plan_id}`, L3 only). A brainstorm, implement or ba-user end spawn with no `lane:` line is denied.

## Reply language

At install you choose the language the agents use to talk to you: replies and questions. The default is English (`en`); any ISO 639-1 code works, for example `vi` or `ja`. The files the agents read stay in English whatever you choose.

## Read guard

The guard is off by default. Set the plugin option `read_guard` to `on` and reading a whole file longer than 200 lines or larger than 16 KiB, with the Read tool or a plain `cat`, is refused, and the agent reads it in parts with `offset` and `limit`. Change the limits with `read_guard_lines` and `read_guard_bytes`.

## Research cache

What the agents learn from outside sources (docs, papers, vendor pages) is kept in `research-cache` inside your Claude config folder, one file per question with the source and the day each claim was checked, so the same research is not paid for twice. An agent reads the index before it searches the web. A new entry waits in `pending/` until the main thread has checked it with `agent-hub cache promote`; each promotion is listed for you at the end of the run, and `agent-hub cache promote --archive <slug>` retires one. Set the plugin option `research_cache_dir`, or the environment variable `AGENT_HUB_RESEARCH_CACHE`, to keep the cache elsewhere. The plugin option `moment_hooks` set to `off` stops the plugin from handing the index to agents.

## Lean mode

For an account with less usage, start the session with `AGENT_HUB_LEAN=1` (for example in the `env` block of your Claude settings). The routing, the gates and the safety rules stay the same; brainstorm and the reviewer run on sonnet at medium effort until a plan of tier L3 or above, security work or a fix round brings the normal model back; designer and test run at low effort; there is no second opinion, no `Workflow` tool, and test writes at most 3 exploratory cases. Details: `plugins/agent-hub/refs/effort-routing.md`, section Lean mode.

## Rules at the moment of use

The plugin hands an agent a rule when it applies, once per agent run: the code-style file of a language on the first write of such a file (the shared `_discipline.md` is read at intake instead), the commit rules on the first commit, a reminder and a stop at set tool-call counts per role (`refs/turn-budget.md`: implement, reviewer and devops 40 and 60, test and brainstorm 60 and 80, designer 25 and 40). Two checks may refuse a call of the implement agent, each at most twice per run, after which the call goes through with a warning: an edit of code before a test run, and a commit whose message has no `Refs:` line. Only a test run opens the first gate. A test run is a runner started as the command of a shell step, not one named in text; the wrapper words `timeout`, `nice`, `ionice`, `stdbuf`, `env` and `sudo` and the shell keywords `if`, `do`, `while` and `!` are looked through. The families are pytest, `python -m unittest`, `manage.py test`, `coverage run -m pytest`, tox, nox, `hatch test`, npm/pnpm/yarn/bun scripts named `test` or `test:*`, jest, vitest, mocha, playwright, `node --test`, deno, go, cargo (test, nextest), gradle, maven, dotnet, rspec, `rails test`, rake, phpunit, pest, composer, swift, xcodebuild, flutter, dart, mix, `make test` or `make check`, `just test`, `task test`, turbo, nx, ctest, bazel, and a script named `test*.sh` or `run-tests*`. Lint, build and type-check calls (`npm run lint`, eslint, ruff, shellcheck, `tsc --noEmit`), `cargo check`, `cargo clippy`, `agent-hub check`, `tools/check.py`, a bare `make`, and any runner asked for `--version`, `--help` or `--collect-only` do not open it. A runner that never started (the shell's own `command not found` for it, a missing npm script, no Makefile target, no `Cargo.toml`, exit 126 or 127 with no test summary) does not count, and a red run does. Edits of `.css`, `.scss`, `.html` and `.sql` are not held to it. One kind of run is exempt and gets the reminder once: one that continues after a turn ceiling (it read its `.cm-tmp/<task>/progress.yaml`, with the Read tool or with `cat`, `head`, `less` or `sed -n`). A call let through after two refusals says so to you and to the agent, which reports it under `Risks`. Writes made from the shell are seen from the command text only (a redirect, `tee`, `sed -i`, a python or node heredoc), and a commit message the shell builds (`-m "$MSG"`) is not read. Set the plugin option `hook_blocks` to `off` (or the environment variable `AGENT_HUB_BLOCKS=0`) and they only remind. `moment_hooks` set to `off` (or `AGENT_HUB_MOMENTS=0`) turns all of it off, and the agents then read craft and the language file themselves before writing code.

## Return check

When an agent finishes, the plugin checks its report: the header line, the six sections, the block of fields the main thread reads, and for the reviewer and test agents the verdict, the review file and the evidence (which it also scans for secrets). A report that fails is sent back to the agent with the list of what is missing, at most twice per agent run; after that it goes through and you see a note saying which problems remain. `hook_blocks` set to `off` keeps the note and drops the sending back; `moment_hooks` set to `off` turns the check off.

## Not managed

The plugin does not touch your permissions, model, environment variables, status line or auto mode. Those stay in your own Claude Code settings.

## Uninstall

```
/plugin uninstall agent-hub@agent-hub
/plugin marketplace remove agent-hub
```

Repeat the first command for each optional plugin you installed. Files the agents wrote into your projects (`docs/`, `openspec/`) are yours and stay.

## Licence

MIT with the Commons Clause: you may use and modify it, you may not sell it. The `LICENSE` file is the authority; this paragraph is only a summary. Third-party components keep their own licences, listed in `THIRD_PARTY_NOTICES.md`.

## Credits

Some texts from the projects below are carried verbatim with attribution, and other ideas were rewritten in this package's own words. Each carried passage, its pinned source and its licence are listed in `THIRD_PARTY_NOTICES.md` and `tools/upstream/manifest.yaml`.

- [addyosmani/agent-skills](https://github.com/addyosmani/agent-skills)
- [leonxlnx/taste-skill](https://github.com/leonxlnx/taste-skill)
- [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill)
- [dietrichgebert/ponytail](https://github.com/dietrichgebert/ponytail)
- [anthropics/skills](https://github.com/anthropics/skills)
- [multica-ai/andrej-karpathy-skills](https://github.com/multica-ai/andrej-karpathy-skills)
- [mattpocock/skills](https://github.com/mattpocock/skills)
- [obra/superpowers](https://github.com/obra/superpowers)
- [shanraisshan/claude-code-best-practice](https://github.com/shanraisshan/claude-code-best-practice)
- [mksglu/context-mode](https://github.com/mksglu/context-mode)
