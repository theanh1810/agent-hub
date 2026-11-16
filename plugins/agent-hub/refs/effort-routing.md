# Effort routing — each agent's model and each spawn's effort
<Owner: rules/core.md>
<Read when: spawning any agent (the `model` and `effort` of the Agent call); changing an agent's model>

---

Seven agent files exist, one per role, and no variant of any. Main thread passes `effort` (and `model` where § Per-spawn override says so) on the `Agent` call; the effort reaches the request as `output_config.effort`, the model comes from the agent's frontmatter unless the call overrides it (probe P-EFF, 2026-11-16).

## Model per agent

The one table of the ruleset that states a model; each agent file's frontmatter `model:` equals it (`tools/check-ruleset.sh` check 2, both directions).

| Agent | Model |
|---|---|
| brainstorm | opus |
| scout | sonnet |
| designer | sonnet |
| implement | sonnet |
| reviewer | opus |
| test | sonnet |
| devops | opus |

`devops` is opus and is never lowered, except the closed allowlist of § Simple devops.

## Effort per spawn

Tier = the work tier L0-L4 of the request. The default is the effort a spawn carries when nothing below raises it.

| Agent | Default effort | Raised to, when |
|---|---|---|
| brainstorm | high | max at tier L4, or on `effort_rise_requested` |
| scout | low | never |
| designer | medium | never |
| implement | medium | high at tier L3 or above, or in a fix round |
| reviewer | high | never |
| test | medium | high on a retest after red |
| devops | high | never |

## Per-spawn override

- `implement` at tier L4: `model: opus`; every other tier runs the frontmatter model.
- `devops` on a simple step: `model: sonnet`, `effort: low` (§ Simple devops).
- No other spawn overrides `model`.

## Simple devops

User 2026-10-10. A `devops` spawn runs with `model: sonnet`, `effort: low` only when every step it carries is one of

1. a plain `git push` of a branch (never a force push), or opening a merge request;
2. start, stop, restart or status of an application service through pm2, systemd or docker, on a host listed in `docs/devops/SERVER-INFO.md`;
3. a read-only fetch of logs, health, process or disk state;

and none of the `needs_approval` rows of `agents/devops.md` § Gates holds, and no step changes a firewall, SSH, network, user or permission setting or restarts sshd or a firewall service. Any doubt: the frontmatter model, opus. Main thread decides it; devops never lowers itself, and returns `needs_revision` with `reason: devops_op_not_simple`, naming the step and running nothing, when a step is outside this list.

## Fallback

- No tier, or one outside L0-L4: L2, the default column above.
- Clamp to what the model supports: a model without the requested effort runs the highest it has; `xhigh` and `max` need thinking on. Say which in the handoff.
