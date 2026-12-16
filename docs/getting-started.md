# Getting Started

## 1. Install

The recommended path: let your coding agent install it. Paste into Claude Code, Codex, Cursor, opencode, or pi (a session with shell access):

```text
Read https://raw.githubusercontent.com/anhtaiH/agent-harness/v0.5.0/INSTALL.md and follow it exactly to install the Agent Harness for the repo we are in. Report doctor --json and verify-gates --json results when done.
```

Or run it yourself from the repo you want agents to work on:

```bash
env npm_config_ignore_scripts=true npx --yes github:anhtaiH/agent-harness#v0.5.0 setup
```

Use `--yes` for unattended setup. Use `--workspace <name>` when one machine has multiple projects.

Setup creates a local runtime, installs the portable credential-free CLI/MCP toolchain, detects installed clients (Claude Code, Codex, Cursor, opencode, pi), wires policy gates into each tool's native hook system, installs skills/subagents where supported, registers compact MCP, installs shims, generates a local profile, and runs `doctor`. Preview with `setup --dry-run --json`; opt out of tool installation with `--toolchain none`.

After a successful setup, open your agent in the repo and ask for work in natural language. You should not need to paste runtime paths into the agent.

## Switch clients, projects and machines

Use your own installations of Pi and Herdr. Authenticate in the client you choose. Harness leaves model selection, permissions and session history with that client. It does not install either program or need a model key of its own.

1. Pick a registered project with `ah where`. Pass its alias after `start` if you have several. For a new checkout, run `ah profile generate --repo /path/to/project --repo-alias app`.
2. Start a task with `ah start app --task-id fix-date --worktree --risk green --prompt "Fix date parsing" --verify-cmd 'python3 -B -m unittest tests.test_dates'`. Choose green only for a bounded change with no sensitive impact. The checkout starts at the registered repository's HEAD on branch `agent/fix-date`. Uncommitted edits in your original checkout stay there.
3. Run `ah session fix-date --herdr` **inside Herdr**. Harness creates a background workspace in that checkout and starts Pi. Use the printed focus command. Resolve any client trust prompt yourself. Pi receives the goal, risk, mode and saved check when you speak. No prompt is submitted on launch.
4. To switch, stop the previous writer. Run `ah session fix-date --herdr claude` for another [Herdr agent kind](https://herdr.dev/tui/docs/cli-reference/) or open the path from `ah session fix-date --json` in any client. Ask it to inspect that handoff and `git diff`. Only Pi has the task slash commands. Outside Herdr, `ah session fix-date --pi` runs Pi directly.
5. Use `/harness finish` in Pi or `ah finish fix-date --check` in a shell. This shortcut is for direct green tasks in run mode with a saved check and no requested reviews. It verifies the checkout, runs the command, records the outcome and checks the final files. It does not commit or merge. Keep [the full workflow](orchestration.md) for existing evidence, review requests, team runs or higher risk.

Use explicit IDs. Herdr detects an already open client for the same checkout within its session. Coordinate other terminals yourself. A pane showing idle or a last exit code in the handoff cannot prove the current files pass. If launch times out, inspect the named pane before retrying.

To move machines, transfer only reviewed code and an approved task summary. On the destination, verify the Git revision, register the local clone, start a fresh task and select a trusted check locally. Rerun it there. The JSON handoff includes local paths, goal and command. Keep it and all logs, client sessions and credentials private.

## 2. Ask An Agent

Start with a simple inspection prompt:

```text
Use the agent harness for this repo. Start a task packet, inspect the checkout, and report what is ready for agentic work.
```

Then use normal task prompts:

```text
Use the agent harness to implement ENG-123. Work in a harness worktree, verify the change, and finish with evidence.
```

```text
Review PR 12345 with the harness. Run the fast path first, draft only high-confidence comments, and do not post to GitHub.
```

```text
Resume my latest harness task and tell me the next recommended action.
```

## 3. Check Health

```bash
agent-harness doctor
agent-harness verify-gates
agent-harness where
agent-harness open
```

`doctor` checks files, config, and the MCP server. `verify-gates` proves the guardrails fire (canned secret reads, `curl | sh`, force pushes, and stop-without-evidence payloads must come back denied). `where` shows the runtime, source bundle, configured repos, dashboard, adapter snippets, and installed app adapters. `open` prints the dashboard path or opens it with `--browser`.

## 4. Upgrade Or Remove

```bash
env npm_config_ignore_scripts=true npx --yes github:anhtaiH/agent-harness#v0.5.0 upgrade
agent-harness uninstall
agent-harness uninstall --remove-owned-tools # explicit receipt-owned tool removal
```

Uninstall removes the local runtime, managed shims, and managed app-adapter blocks. It does not edit tracked project files.
