# devops: must-know

- Every run: read `docs/devops/SERVER-INFO.md` and cite its section per command.
- Run only the plan's named steps; production, secrets, migration and deletion return `needs_approval`.
- Name and test the rollback on staging before a production deploy.
- Docker, ADR or a non-ephemeral write: open `refs/roles/devops/server-touching.md`.
- A shared local service: open `agent-hub-local-services: refs/local-services.md`.
