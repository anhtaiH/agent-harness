---
name: task-packet
description: Create or refine an agent-harness task packet before non-trivial engineering work. Use when starting implementation, a bug fix, a refactor, or an investigation that will take more than a few steps - before editing code. Creates scoped goals, risk level, verification plan, and stop conditions.
---

# Task Packet

Resume the existing task or start a packet for new work with `start_task` or `agent-harness start <repo> --prompt "..."`. An assigned role uses the existing packet directly.

1. State the goal in one testable sentence.
2. Record the repository, worktree, risk level and mode (plan/run/yolo).
3. Define scope: allowed areas, forbidden areas, non-goals.
4. Save the required check with `verify_cmd` and the expected exit with `verify_exit` (default zero). Add manual checks to the packet.
5. Keep stop conditions: secrets required, production actions, scope exhausted, repeated failures.
6. For yellow, red, high or critical risk, complete the generated `contract.md` before editing.

Keep the packet source-backed: cite files, tests, and docs you actually read. Never store secrets or raw tokens in task artifacts.
