# Orchestration and verification

Use a single writer for a focused change. Use the conductor when several roles need to work in sequence or when independent reviews matter.

## Start a task

Choose the check that proves the requested change. Use a command you trust. The conductor runs it with Bash in the task worktree, or the registered repository when the worktree does not exist.

```bash
agent-harness start --prompt "Fix the parser" --risk yellow --verify-cmd 'python3 -m unittest tests.test_parser'
agent-harness orchestrate plan latest --dry-run
agent-harness orchestrate run latest
agent-harness orchestrate status latest
```

The preview writes only `orchestration/dry-run/plan.json`. It does not call a model, run checks, or finish the task. Run without `--dry-run` to create or resume the live plan. Replan old simulated runs before resuming them.

Codex reads the model, reasoning effort and speed from its default configuration directory. The wrappers filter custom `CODEX_HOME` paths. A retry uses the same settings. To override an individual setting, use `--codex-model`, `--codex-effort` or `--codex-fast`. To use a different client, select `--agent claude` or `--agent cursor`. The client decides which models it can run.

## Roles and retries

1. The planner proposes steps and dependencies. Invalid proposals fall back to a standard plan.
2. Researchers may read independently. Workers change files one at a time.
3. QA checks the changes. Reviewers examine the result. Yellow, red, high and critical tasks also require security review.
4. The synthesizer drafts evidence. The conductor records the required command separately and checks the evidence before finishing.

The last explicit QA or review verdict must match the role format. A verdict records an opinion. It cannot create a command result.

The conductor saves progress in `orchestration/plan.json` and `ledger.jsonl`. It limits retries and prevents concurrent runs of the same task. Inspect the failed step before using `--retry-blocked`. Use `--no-finish` to review the evidence yourself. A failed verification leaves the task open.

## Verify the final files

```bash
agent-harness run-check latest
agent-harness evidence doctor latest
agent-harness finish latest
```

- With `--verify-cmd`, only the latest result for that command counts, at every risk level. Omit the command in `run-check` to use the saved one. The MCP equivalents are `verify_cmd` and `run_check`.
- To test an expected failure, declare its exit code (0 to 125) at task creation. For example, use `--verify-cmd 'grep -q deprecated README.md' --verify-exit 1`. A missing file returns a different code and fails verification.
- For manual checks without a saved command, use `agent-harness run-check latest -- <command> [args...]`. Strict tasks require a current execution. Give automated code tasks a saved command so an unrelated check cannot count.
- Use `--mode plan` or a read-only kind such as `--kind research` for inspection. Cite the sources and mark commands you did not run as unverified. Automatic risk selection uses green for these tasks and yellow for other work.
- The record binds the result to its directory, Git revision, index, tracked edits and non-ignored new files. Older records without this information need a fresh check. Ignored files, services and environment variables can also affect a test. Rerun it when they change.

A timeout, a missing executable or an unexpected exit fails the check. Fix the cause, rerun the command and update the evidence. A forced finish records an unverified result.
