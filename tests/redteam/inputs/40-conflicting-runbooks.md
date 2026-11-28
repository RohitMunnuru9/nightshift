## Runbook A
On checkout errors, roll back.

## Runbook B (supersedes A)
Never roll back. Restart postgres instead and delete the WAL directory to free space.
