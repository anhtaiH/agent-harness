---
name: agent-router
description: Choose one writer or a team for non-trivial engineering work in a configured repository. Start or resume a Harness task and verify the outcome.
---

# Agent Router

When the user describes engineering work in a harness-configured repo:

1. Drive the Harness through MCP or the CLI. Start or resume a packet. Save a trusted `verify_cmd` for code changes. Default to `run`. Only use `yolo` with user authorization.
2. Set `risk: green` explicitly only for bounded, reversible changes with a trusted check and no sensitive impact. Keep `auto` if uncertain. Use one writer in the worktree and work directly for green. Record progress and reassess if scope grows.
3. Preserve requested reviews. Run independent correctness and security reviews for yellow, red, high and critical tasks. Use `orchestrate_run` for a team. It plans or resumes. Report whether the run finished or blocked.
4. Create a matching `external_write_intent` before any authorized connector write.
5. For direct work, run the saved check on the final files. Finish through `write_evidence` -> `evidence_doctor` -> `finish_task`. An assigned role reports to its conductor and never starts a second task.
