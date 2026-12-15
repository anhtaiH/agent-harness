# Task Packet: {{TASK_ID}}

## Goal

{{GOAL}}

## Repo And Worktree

- Workspace: {{WORKSPACE}}
- Repo: {{REPO_NAME}}
- Repo path: {{REPO_PATH}}
- Branch: agent/{{TASK_ID}}
- Worktree: {{WORKTREE_PATH}}

## Risk

- Risk level: {{RISK}}
- Mode: {{MODE}}
- Reason:

## Scope

- Allowed files or areas:
- Forbidden files or areas:
- Non-goals:

## Current State

Summarize evidence from code, tests, docs, command output, or connector context.

## Desired Behavior

Define the expected behavior after the task.

## Verification

- Required check: {{VERIFY_COMMAND}}
- Expected exit: {{VERIFY_EXIT}}
- Optional checks:
- Visual/manual checks:

## Stop Conditions

- Stop if secrets are required.
- Stop if production-affecting actions are needed without explicit task scope.
- Stop if the allowed scope is insufficient.
- Stop after repeated failed attempts and re-plan.
