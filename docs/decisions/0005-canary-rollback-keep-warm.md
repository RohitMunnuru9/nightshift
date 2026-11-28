# 0005 — Canary rollback with the bad release kept warm

**Decision.** `rollback_deploy` starts the target release on the idle blue/green colour (or reuses it if it is already running), health-checks it, sends it real probe requests, and only then reloads nginx to switch traffic (`nginx -t && nginx -s reload`, which validates the config first and lets in-flight requests finish). The colour that was serving stays running.

**Why.** A rollback is itself a deploy and can fail. The SRE Workbook's canarying guidance is to compare against live behaviour before moving traffic. Keeping the old colour warm makes the *undo* of the rollback a sub-second traffic switch — which the verifier uses automatically if the rollback makes things worse.

**Measured.** Switch time and failed requests after the switch are recorded in every rollback's verification result (see `eval/`).
