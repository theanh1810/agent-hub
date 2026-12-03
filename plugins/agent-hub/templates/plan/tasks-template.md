# Tasks: {{change}}

Fill every `{{...}}`. One wave section per wave; one task line per task, with its four indented keys. Write nothing else here.
Task id is `<wave>.<n>`. `Files:` lists exact paths, comma-separated. `Covers:` lists scenario names from the change's spec deltas or the live specs, comma-separated; write `none` for a task with no behaviour.
A task touches one language and at most 2 files, else split at plan time; ceiling: see `refs/turn-budget.md § The ceiling`.
The `kinds:` line is optional (delete it when every test kind applies): `<kind>[,<kind>...]` are the kinds this task does not test, `<reason>` says why.
`Exec:` is `sonnet` (default) or `astra`; `astra` only when the task adds no branch, condition or business rule and every changed line is given in the task.

## Wave 1

- [ ] 1.1 {{task title}}
  Exec: sonnet
  Files: {{path one}}, {{path two}}
  Covers: {{scenario name}}
  kinds: n/a {{kind list}} — {{reason}}
  Done when: {{one observable result}}
  Test: {{one or more of: unit, integration, contract, e2e, security, script}}
