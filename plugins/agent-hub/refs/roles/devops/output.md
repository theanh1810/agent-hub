# Output object
<Owner: agents/devops.md § Output>
<Read when: the deploy, release or log fetch is done and its result is returned; the evidence a result owes (§ Evidence).>

---

Keys of the operation result a devops spawn returns:

```jsonc
{ "status": "completed|in_progress|failed|needs_revision|needs_approval|needs_user_input",
  "task_id": "string", "plan_id": "string|null", "summary": "≤3 sentences",
  "failure_type": "transient|fixable|needs_replan|escalate|null",
  "reason": "plan_change_required|devops_op_not_simple|null",
  "closeout": { "deployed_sha": "read from the host", "deploy_evidence": "check output",
    "rollback_verified": "boolean", "adr_path": "string|null", "host_state_changed": ["string"],
    "schema_check": { "state": "confirmed|not_confirmed|no_migrations", "evidence": "string" } },   // owed whenever deployed_sha is set
  "extra": { "health_checks": [{ "service_name": "string", "status": "healthy|unhealthy", "details": "string" }],
    "deployment_details": { "environment": "string", "version": "string" },
    "mobile_release": { "platform": "ios|android", "track": "string", "build_number": "string", "rollout_percent": "number" },
    "log_fetch_result": { "command_run": "string", "source": "string", "log_path": ".cm-tmp/{plan_id}/logs/{task_id}-{YYYYMMDD-HHMMSS}.log",
      "lines_total": "number", "match_count": "number", "first_match_excerpt": "≤50 lines, secrets redacted" },
    "server_info_path": "docs/devops/SERVER-INFO.md|null", "memory_saved": "boolean" },
  "user_questions": [{ "id": "UQ1", "question": "…", "why_blocking": "…", "options": [{ "label": "…", "description": "…", "explain": "…" }] }],
}
```

## Evidence

- **Health**: the probe and its output.
- **Deploy**: SHA from the host, host, path, proof the new build serves (build marker or version endpoint); `rsync` exit 0 is no proof.
- **Schema**: the read command and its exit code, the shipped migration list and the applied list (`refs/roles/devops/server-touching.md § Schema check`); `confirmed` with no evidence is incomplete.
- **Log**: lines verbatim with timestamps, saved to a file, cited by path; at most 200 inline.
- **Rollback**: the exact command and whether it ever ran here; staged-rollout triggers: `refs/thresholds.md`.
- **Secret**: the vault reference, never the value.
