# Workspace layer (draft for ~/Code/CLAUDE.md)

Shared services
- Local Postgres, Redis, S3 and Mailpit are shared by every project and worktree: reuse the running instance, never start a second one.
- A worktree reaches them through the same ports; it does not get its own copy.

Worktrees
- At most 3 live worktrees at once (CLAUDE_WORKTREE_CAP, default 3); a fourth is refused until one is removed.
- A worktree clones node_modules at creation; when that fails, run the repo's lockfile install.
- Throwaway prototype worktrees are swept at closeout, never merged.
