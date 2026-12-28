# Retest scope

<Owner: agents/test.md § Workflow>
<Read when: `rerun_test_case_ids[]` or `changed_files[]` is non-empty — a run after a fix.>

---

After a fix, run the failed and affected cases; run everything once, on the final build (exception: the final gate's `Request changes` round, item 1).

- **Fix run:** `rerun_test_case_ids[]` (last round's failures; the report says which turned green), the derived cases of every task whose `Files:` hold a path of `changed_files[]` (no plan: the cases that reach those paths), and every `added_cases[]` case of the fix entries in `errors.yaml`.
- **Full run:** when a fix run has nothing red, that build is the final one: before returning, run every applicable step of `two-pass.md § Which steps run`, every case in it, on that build. A red there makes the build not final: the next fix starts again with a fix run.
- GREEN rests on the full run alone, and a result from an earlier build proves nothing about the final one (same exception).

1. Never drop a failed or affected case because a tool failed or the suite is long.
   - Part (b) in a fix round re-runs only the exploratory cases whose failure was major in the round that went red; minor ones are in the ledger.
   - The final gate's `Request changes` round runs only the derived cases of the tasks whose `Files:` the fix touched, plus its `added_cases[]`: no full run and no part (b). It is the one exception to the full-run rule above: its GREEN rests on these cases and the earlier full run.
2. A hotfix: the hotfix row of `refs/roles/test/two-pass.md`.
3. Re-check earlier results: "confirmed" holds only while its source and conditions are unchanged. Deferred, blocked and out-of-scope items from the last run are priority input, not a key to skip. One rejection suppresses only that exact claim, not review of the area. Such items are a new pass, outside the 2-loop error cap.
4. Rollback marker: after each passed step note the good point; a step that turns a test red returns to the nearest good point and investigates, never patches on top of the broken state (git history untouched).
5. The same failure still red after two loops: write "the fixer probably cannot see its own problem" so main thread asks the user to change direction, never opens a third loop unless the user consented at the cap, and never a fourth (auditor counts this pattern).
