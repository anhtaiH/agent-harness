---
name: evidence-gate
description: Verify the final checkout and finish a task with recorded evidence.
---

# Evidence gate

1. Run `run_check` with the task ID. Omit the command to run the saved check. The CLI equivalent is `agent-harness run-check <task-id>`.
2. If there is no saved check, pass the exact command arguments to `run_check` or use `agent-harness run-check <task-id> -- <command> [args...]`.
3. Record the actual outcome, commands, regression checks, skipped work and risks with `write_evidence`. Cite sources for read-only inspections. Mark anything you could not test as unverified.
4. Run `evidence_doctor`. Fix any failures before `finish_task`. Never force a verified result.

The latest required check must match the expected exit and the final checkout. Changes to tracked, staged or non-ignored new files require another check. Repeat checks yourself when ignored inputs, services or the environment change. A review verdict cannot replace an executed command.
