---
name: review-orchestrator
description: Run independent reviews for yellow, red, high or critical Harness tasks, sensitive changes or user-requested reviews. The implementer never self-approves.
---

# Review Orchestrator

After implementation and focused verification:

1. Keep requested reviews. Require independent correctness and security reviews for yellow, red, high and critical risk and for sensitive changes such as auth, permissions, data, payments, schema or infrastructure. Check tests when behavior changes.
2. Prefer an independent context per lane: Claude Code subagents (harness-reviewer, harness-verifier, harness-security) or cross-tool peer lanes via `agent_run` (codex/claude/cursor) — ideally a different tool or model than the writer.
3. Reviewers get task artifacts, the diff, current code, and evidence — not the writer's chat history.
4. Collect verdicts with `review_synthesize`. After the writer makes a correction, rerun every downstream check and review, including parallel approvals of the old revision.
5. Cite the review synthesis in final evidence; unresolved critical findings block finish.
