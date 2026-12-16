# Orchestration and verification

## One writer

For a bounded green change with a reliable check, the current agent can do the work. Keep the task packet, worktree, saved command and evidence. Skip extra model calls. Keep any requested review. Reassess the risk if the scope grows.

```bash
agent-harness start --prompt "Correct duration rounding" --risk green --verify-cmd 'python3 -m unittest tests.test_duration'
# Make the change in the task checkout, then run the saved check.
agent-harness run-check latest
```

After the check passes, record what you changed and how you tested it. Only claim the results you observed.

```bash
agent-harness evidence write latest --summary "Corrected rounding" --positive-proof "Duration tests exited 0" --positive-result PASS --commands-run "python3 -m unittest tests.test_duration"
agent-harness evidence doctor latest
agent-harness finish latest
```

## Several roles

Use the conductor for work that needs several roles. Keep independent correctness and security reviews for yellow, red, high and critical tasks. Use a trusted command. Harness runs it with Bash in the task worktree or, if that directory does not exist, in the registered repository.

```bash
agent-harness start --prompt "Fix the parser" --risk yellow --verify-cmd 'python3 -m unittest tests.test_parser'
agent-harness orchestrate run latest
agent-harness orchestrate status latest
```

`orchestrate run` creates the plan once and resumes it on later calls. Use `orchestrate plan` separately only to create a new plan for inspection. It replaces an existing plan. For a preview, `orchestrate plan latest --dry-run` writes only `orchestration/dry-run/plan.json` and makes no model calls. Replan old simulated runs before resuming them.

Codex reads the model, reasoning effort and speed from its default configuration directory. The wrappers filter custom `CODEX_HOME` paths. A retry uses the same settings. To override an individual setting, use `--codex-model`, `--codex-effort` or `--codex-fast`. To use a different client, select `--agent claude` or `--agent cursor`. The client decides which models it can run.

## Roles and retries

1. The planner proposes steps and dependencies. Invalid proposals fall back to a standard plan. If the client fails, the run stops before any roles start.
2. Researchers may read independently. Workers change files one at a time.
3. QA checks the changes. Reviewers examine the result. Yellow, red, high and critical tasks also require security review.
4. The synthesizer drafts evidence. The conductor records the required command separately and checks the evidence before finishing.

The last explicit QA or review verdict must match the role format. A verdict records an opinion. It cannot create a command result.

If a client fails during a step, the conductor pauses that step. Check the client, model and any partial edits. Resume with `agent-harness orchestrate run latest --retry-blocked`. A failed client does not send completed work back to the writer.

When a reviewer requests changes, the writer receives the findings. All downstream checks run again after the correction. This includes any parallel review that approved the previous revision. On resume, the conductor also reopens steps whose dependencies are incomplete or finished after those steps began. Older plans only recorded whole seconds. If a retry and a dependent check share that timestamp, the check runs again.

The conductor saves progress in `orchestration/plan.json` and `ledger.jsonl`. It limits retries and prevents concurrent runs of the same task. Use `--no-finish` to review the evidence yourself. A failed verification leaves the task open.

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
