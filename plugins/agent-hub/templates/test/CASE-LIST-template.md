# Cases: {{change or task}}

`kind` is one of `kind: happy|edge|error|fallback|timeout|retry|security|partial_failure|concurrency|migration` (`refs/roles/test/cases.md § Kinds`); `layer` one of unit, integration, contract, e2e, security, script; `nfr` and `tags` optional (`smoke`, `regression`).
Each scenario has a `happy` and an `error` row, or a WAIVE row for the missing kind with a reason and `file:line`. Lint: `python3 scripts/case-lint.py FILE`.

| id | covers | layer | kind | nfr | tags | given / when / then | expected | status | req |
|---|---|---|---|---|---|---|---|---|---|
| TC-1.1-1 | {{scenario name or done-when}} | unit | happy |  |  | {{given / when / then}} | {{observable result}} | {{planned\|pass\|fail\|skip}} | {{R1 or A1, or empty}} |
| TC-1.1-2 | {{scenario name or done-when}} | unit | error |  |  | {{given / when / then}} | {{observable result}} | {{planned\|pass\|fail\|skip}} | {{R1 or A1, or empty}} |
| WAIVE | {{scenario}} | {{kind}} | {{why it cannot occur}} | {{file:line}} |
