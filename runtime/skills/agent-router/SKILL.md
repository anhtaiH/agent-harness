---
name: agent-router
description: Choose one writer or a team for non-trivial engineering work in a configured repository. Start or resume a Harness task and verify the outcome.
---

# Agent Router

When the user describes engineering work in a harness-configured repo:

1. Drive the Harness through MCP or the CLI. Start or resume a packet. Save a trusted `verify_cmd` for code changes. Default to `run`. Only use `yolo` with user authorization.
2. Keep one writer in the task worktree. For a bounded green change with a clear check, implement directly, even when the user asks for autonomous work. Record progress.
3. Preserve requested reviews. Run independent correctness and security reviews for yellow, red, high and critical tasks. Use `orchestrate_run` for a team. It plans or resumes. Report whether the run finished or blocked.
4. Create a matching `external_write_intent` before any authorized connector write.
5. For direct work, run the saved check on the final files. Finish through `write_evidence` -> `evidence_doctor` -> `finish_task`. An assigned role reports to its conductor and never starts a second task.
