# Scout search rules H1, H3, H5, H6
<Owner: agents/scout.md § Hard gates>
<Read when: before the first Bash search of a scan, and when a hook note or a denied command cites H1, H3, H5 or H6; H2, H4, H8 and H9 are inline in the agent file, H7 is `refs/roles/scout/documents.md § Lookup order`.>

---

- **H1.** Every tool call except Read gets its own `commands_run[]` entry, one per call: Bash with the command verbatim, its exit code and first stderr line; any other tool with its function name and main argument (URL, query, library id, script) as `cmd`, `exit: null` and its first error line. An exit no output shows is re-run to print, or goes to `ambiguities[]`. Never `2>/dev/null` on a search.
- **H3.** Two different patterns or scopes giving identical output or counts → re-run one in python3 and report both.
- **H5.** No compound command whose later step masks an earlier exit (`a | head`, `a; b`) where that exit lands in `commands_run[]` or `zero_results[]`, controls included. Split the calls or use `set -o pipefail`.
- **H6.** One number per output line, printed by one call, never computed inside `$( )`, a loop or `{ }`. Allowed: `grep -c pat f1 … fN`, one call printing `file:count` with grep's own exit.
