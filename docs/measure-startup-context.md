# Measuring startup context per agent

What each agent-hub agent carries into its first model request, measured from a working copy with no install. Run it before and after any change to an agent's `tools:`, `disallowedTools:` or `skills:`, or to the injected core (`plugins/agent-hub/refs/toolset.md § Deferred tools and the skill listing`).

Cost is roughly context times model turns, so the first-request context is paid again on every turn of a spawn.

## Baseline

Measured 2026-11-22 on plugin 0.2.5 (commit 2bcb2e7), Claude Code 2.1.330, 97 subagent runs of one working session.

| Agent | First-request context, median tokens | `deferred_tools_delta` | `skill_listing` |
|---|---|---|---|
| implement | 80,632 | absent: every MCP schema loads | attached |
| test | 63,343 | absent | attached |
| reviewer | 55,145 | present (no `tools:` line) | attached |
| designer | 45,167 | absent | attached |
| brainstorm | 44,986 | absent | absent (no `Skill` tool) |
| devops | 36,985 | present (`ToolSearch` listed) | attached |
| scout | 17,657 | absent | absent |

Startup attachments, characters of JSON per run: `skill_listing` 30.8K · `mcp_instructions_delta` 13.5K · `instructions` 8.4K · `hook_additional_context` 6.3K. `prompt_snapshot` (system prompt and tool schemas, summed over a whole multi-turn run): implement 234K, test 173K, designer 164K, brainstorm 155K, reviewer 132K, devops 71K, scout 63K.

Brainstorm after it listed `ToolSearch`, measured 2026-11-22 at commit cef9f45 with a one-agent probe (the prompt of step 2 naming `agent-hub:brainstorm` alone): 21,765 tokens, down from 38.8K before the change on the same branch; `deferred_tools_delta` present, 1 turn.

## Pass criteria

- implement and test: first-request context at or under 45,000 tokens.
- No agent above 60,000 tokens.
- implement, test, designer and brainstorm show a `deferred_tools_delta` attachment; reviewer shows no `skill_listing`.
- Each probe ends in 1 turn (a probe that called a tool measured something else: rerun it).
- `python3 tools/check.py ruleset` exits 0 and the five unit-test directories of `CLAUDE.md § Before a release` pass.

## Procedure

Set `REPO` to this checkout and `TMP` to an empty scratch directory. Each run spawns seven one-turn agents; it spends about 0.4M input tokens.

1. Two trees. After: `$REPO`. Before: `git -C "$REPO" worktree add "$TMP/base" 2bcb2e7` (when done: `git -C "$REPO" worktree remove "$TMP/base"`).
2. One headless run per tree, each from its own empty directory. `--plugin-dir` loads the plugin for that session only and takes the place of an installed plugin of the same name (seen 2026-11-22: the init event listed `agent-hub` once, at the working-copy path); `AGENT_HUB_DIRECT=1` lets the main thread spawn without routing.

   ```bash
   run() {  # run <label> <plugin root>
     mkdir -p "$TMP/run-$1" && cd "$TMP/run-$1" && AGENT_HUB_DIRECT=1 claude -p --plugin-dir "$2" --model sonnet --max-turns 12 \
       --output-format stream-json --verbose "$(cat "$TMP/prompt.txt")" < /dev/null > run.jsonl 2> run.err; echo "$1 exit=$?"
   }
   cat > "$TMP/prompt.txt" <<'EOF'
   Spawn these seven subagents in one message, each with exactly this prompt: "Measurement probe. Reply with your header line and the single word ready. Call no tool." The agents: agent-hub:brainstorm, agent-hub:scout, agent-hub:designer, agent-hub:implement, agent-hub:reviewer, agent-hub:test, agent-hub:devops. When all seven have returned, reply with the single word done.
   EOF
   run before "$TMP/base/plugins/agent-hub"
   run after "$REPO/plugins/agent-hub"
   ```

3. Read each run. The snippet takes a `run.jsonl` (it finds that session's transcripts under `~/.claude/projects/`) or a `subagents` directory, and prints per agent type the first-request context (input + cache read + cache creation tokens of the first assistant message), the turns, and each attachment type of 1,000 characters or more per run (a one-turn probe holds startup attachments only).

   ```bash
   python3 - "$TMP/run-after/run.jsonl" <<'PY'
   import collections, glob, json, os, statistics, sys
   run = sys.argv[1]
   if os.path.isdir(run):
       sub = run
   else:
       init = next(e for e in map(json.loads, open(run, encoding='utf-8')) if e.get('type') == 'system' and e.get('subtype') == 'init')
       print('plugin under test:', [p.get('path') for p in init.get('plugins', []) if p.get('name') == 'agent-hub'])
       found = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{init['session_id']}/subagents"))
       if not found:
           sys.exit(f"no subagent transcripts for session {init['session_id']}: the run spawned nothing")
       sub = found[0]
   rows = collections.defaultdict(lambda: {'ctx': [], 'turns': [], 'att': collections.defaultdict(int)})
   for meta in glob.glob(os.path.join(sub, '*.meta.json')):
       agent = json.load(open(meta, encoding='utf-8')).get('agentType', '?')
       first, seen, att = None, set(), collections.defaultdict(int)
       for line in open(meta[:-len('.meta.json')] + '.jsonl', encoding='utf-8', errors='replace'):
           try:
               e = json.loads(line)
           except ValueError:
               continue
           if e.get('type') == 'attachment':
               a = e.get('attachment') or {}
               att[a.get('type')] += len(json.dumps(a))
           u = (e.get('message') or {}).get('usage')
           if e.get('type') == 'assistant' and u:
               seen.add(e.get('requestId') or e['message'].get('id'))
               if first is None:
                   first = sum(u.get(k) or 0 for k in ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'))
       if first is not None:
           r = rows[agent]
           r['ctx'].append(first); r['turns'].append(len(seen))
           for t, n in att.items():
               r['att'][t] += n
   for agent, r in sorted(rows.items(), key=lambda kv: -statistics.median(kv[1]['ctx'])):
       n = len(r['ctx'])
       att = {t: v // n for t, v in sorted(r['att'].items(), key=lambda kv: -kv[1]) if v // n >= 1000}
       print(f"{agent:<24} runs={n:<3} first_ctx_median={round(statistics.median(r['ctx'])):<7} turns_median={statistics.median(r['turns']):<5} attachment_chars_per_run={att}")
   PY
   ```

4. Report the before and after line of each agent against § Pass criteria. An agent that misses: name its largest attachment and stop; the fix is a rule change, not a retry.

## Reading the result

- `prompt_snapshot` shrinking while `deferred_tools_delta` appears means the MCP schemas moved from the first request to on-demand loading.
- `skill_listing` is attached only to an agent that holds the `Skill` tool; its size is set by the skills and plugins the user has installed, which the plugin does not control.
- `mcp_instructions_delta` and `instructions` come from the user's MCP servers and `CLAUDE.md` files; they are the floor of every agent.
