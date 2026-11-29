# Astra proxy restart (user step)

The proxy script lives outside the repo, in `~/.claude/scripts/astra-proxy/`. Verbs of `astractl.sh`: `start`, `stop`, `status`, `logs [n]`. It has no `restart` and no dry-run verb; this file is the dry-run.

No agent runs steps 3-6. The main thread only reads the user's go, then the user runs them by hand (`rules/core.md § Safety`: anything leaving the working tree is not an agent's).

1. Dry run: `astractl.sh status`. It prints whether launchd has the job loaded, the pidfile process and the listener on the proxy port. Nothing changes.
2. List the live Claude sessions that use the proxy. They drop requests while it restarts. The user must say they are closed or can take the break.
3. User go, in words. No go, stop here.
4. Restart: `astractl.sh stop`, then `astractl.sh start`.
5. Verify both:
   - `curl http://127.0.0.1:47821/_astra/health` answers 200.
   - A response line in `astractl.sh logs` carries the `corr=` field.
6. Rollback if step 5 fails: `astractl.sh stop`, restore the previous proxy file, `astractl.sh start`, then repeat step 5.
