# Astra proxy restart (user step)

The proxy script lives outside the repo, in the astra-proxy folder (where `astractl.sh` and `proxy.mjs` live; the user knows it), written `<astra-proxy-dir>` below. Verbs of `astractl.sh`: `start`, `stop`, `status`, `logs [n]`. It has no `restart` and no dry-run verb; this file is the dry-run.

No agent runs steps 3-7. `rules/core.md § Safety` says "Anything leaving the working tree (deploy, `pm2`, `ssh`, a deployed-database migration) is devops's." This one restart is the exception: the user's ruling reserves it to the user. The main thread only reads the user's go, then the user runs the steps by hand.

1. Dry run: `astractl.sh status`. It prints whether launchd has the job loaded, the pidfile process and the listener on the proxy port. Nothing changes.
2. List the live Claude sessions that use the proxy. They drop requests while it restarts. The user must say they are closed or can take the break.
3. User go, in words. No go, stop here.
4. Save the current script: `cp <astra-proxy-dir>/proxy.mjs <astra-proxy-dir>/proxy.mjs.prev`.
5. Restart: `astractl.sh stop`, then `astractl.sh start`.
6. Verify all three:
   - `curl http://127.0.0.1:${ASTRA_PROXY_PORT:-47821}/_astra/health` answers 200.
   - Run one Claude request through the proxy (a health `curl` is not one; the proxy README gives no chat request to copy).
   - `astractl.sh logs` shows a line from that request with `corr=<hex id>`. `corr=-` does not count: it marks lines outside a request.
7. Rollback if step 6 fails: `astractl.sh stop`, `cp <astra-proxy-dir>/proxy.mjs.prev <astra-proxy-dir>/proxy.mjs`, `astractl.sh start`, then repeat step 6.
