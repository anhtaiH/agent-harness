---
name: orchestrator
description: Run a multi-step engineering task with one writer, independent reviews and a required verification command.
---

# Orchestrator

1. Start a task with a testable goal, scope and a trusted `verify_cmd`. Specify `verify_exit` only when the expected code differs from zero.
2. Use `orchestrate_run` to plan or resume. Call `orchestrate_plan` separately only to inspect a new plan. Dry runs only preview. Codex inherits its configured model unless you override it.
3. Check `finished`, `evidence_ok`, `blocked` and `next`. A QA verdict cannot replace the saved command. If there is no saved command, record a manual check before finishing a strict task.
4. If blocked, inspect the failed output. Fix the cause before retrying with `--retry-blocked`. Respect retry limits and never force completion.

An assigned role must do its own work directly. Never start another task or conductor from a role.
