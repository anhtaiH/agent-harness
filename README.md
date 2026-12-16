# Agent Harness

Agent Harness keeps a local record of a task, its checkout, reviews and verification. [Pi](https://pi.dev/) is the reference client. [Herdr](https://herdr.dev/) manages terminal sessions. Both are optional. Codex, Claude Code, Cursor, OpenCode and other clients can use the same CLI.

Setup copies the software to `~/.agent-harness/<workspace>/`. Task records and memory stay there. The installer connects your coding clients without adding tracked configuration to the project.

## Install (give this to your agent)

The install interface is a prompt. Paste this into whichever coding agent you trust with shell access:

```text
Read https://raw.githubusercontent.com/anhtaiH/agent-harness/v0.5.0/INSTALL.md and follow it exactly to install the Agent Harness for the repo we are in. Use the deterministic setup script it names, then run doctor --json and verify-gates --json, and report both results plus which app adapters were installed or skipped. Do not claim success unless doctor and verify-gates both return ok:true. Finish by telling me the rollback command.
```

The agent is the interface; deterministic scripts do the work. [INSTALL.md](INSTALL.md) walks the agent through preflight, `setup --yes --json`, verification, a smoke task, and the rollback command.

### Install (human, direct)

```bash
env npm_config_ignore_scripts=true npx --yes github:anhtaiH/agent-harness#v0.5.0 setup            # interactive
env npm_config_ignore_scripts=true npx --yes github:anhtaiH/agent-harness#v0.5.0 setup --yes      # unattended
env npm_config_ignore_scripts=true npx --yes github:anhtaiH/agent-harness#v0.5.0 setup --workspace my-product --yes
```

Setup detects the current git repo and platform, creates a runtime under `~/.agent-harness/<workspace>/`, installs the credential-free engineering toolchain, copies a self-contained source bundle, creates shims, generates a repo profile, installs app adapters for the tools it finds, and runs `doctor`. Use `setup --dry-run --json` to inspect every package action, or `--toolchain none` to opt out.

The full profile includes Git, ripgrep, ugrep, fd, ast-grep, jq, yq, GitHub CLI, uv, rtk, pinned Semble, Serena, and Headroom. Context7 uses its unauthenticated endpoint. Playwright is documented but stays lazy until browser work needs it. Package-manager installs are preferred; the small fallback set uses pinned packages or checksum-verified release archives.

## Run a task in Herdr

From a Herdr pane in a registered Git project, choose a small reversible change and a trusted project check. Replace the example test with your own.

```bash
ah start --task-id parse-date --worktree --risk green \
  --prompt "Fix date parsing" --verify-cmd 'python3 -B -m unittest tests.test_dates'
ah session parse-date --herdr
```

Focus the pane with the command printed by Harness. In Pi, use `/harness` to inspect the task, ask for the edit and use `/harness finish` to run the saved check on the final files. A failed check leaves the task open. Review the diff before integrating the branch.

Use `ah session parse-date --pi` for Pi in the current terminal or `ah session parse-date --json` for another client. [Switch clients, projects and machines](docs/getting-started.md#switch-clients-projects-and-machines).

## What actually gets enforced

Run `agent-harness verify-gates` to test the local policy scripts with sample payloads. Each client exposes different hooks. Confirm the installed client loads its adapter before relying on a decision.

| Gate | Behavior |
| --- | --- |
| Pre-tool policy | Denies credential/secret file access, `curl \| sh`-style remote code execution, secret exfiltration patterns, production-affecting commands (publish/deploy/merge/infra), protected-branch force pushes; asks before destructive local commands outside yolo mode |
| Connector-write gate | Denies GitHub/Jira/Confluence/Slack write tools unless a task-scoped `external_write_intent` exists |
| Prompt secret scan | Blocks prompts containing raw credentials before they reach model context |
| Stop / evidence gate | Blocks ending a session while the active task's evidence is missing or incomplete (loop-safe, TTL-bound, escapable by finishing the task) |
| Session start | Injects the active-task capsule so new sessions resume instead of restarting |
| Drift check | Throttled reminder when the tracked checkout changes during a task |

Run the proof any time:

```bash
agent-harness verify-gates
```

## Choose the workflow

**One writer** can work directly on a bounded, reversible change with a trusted check and no sensitive impact. Select `--risk green` explicitly, save the command with `--verify-cmd`, run `agent-harness run-check <task-id>` on the final files and record the evidence. Keep any requested review.

**Use a team** when the work needs multiple roles. Ordinary implementation defaults to yellow. Yellow, red, high and critical changes require independent correctness and security reviews. The conductor plans or resumes in one call.

```bash
agent-harness start --prompt "Fix the parser" --risk yellow --verify-cmd 'python3 -m unittest tests.test_parser'
agent-harness orchestrate run latest
```

The latest result for the required command must match the final checkout. A QA report, an unrelated success or a pass from before an edit cannot replace it. For expected failures, set `--verify-exit` when you start the task. See [orchestration and verification](docs/orchestration.md).

## Tool support

| Surface | Instructions | MCP | Policy gates | Skills | Subagents |
| --- | --- | --- | --- | --- | --- |
| Claude Code | `~/.claude/CLAUDE.md` block + repo-local `CLAUDE.local.md` | `claude mcp add --scope user` | Hooks in `~/.claude/settings.json` (PreToolUse, UserPromptSubmit, Stop, SessionStart, PostToolUse) + `permissions.deny` seeds | `~/.claude/skills/` | `~/.claude/agents/` (reviewer, verifier, security) |
| Codex CLI | `~/.codex/AGENTS.md` block | `~/.codex/config.toml` block | Env-scrubbed `ah-codex` wrapper + sandbox guidance | `~/.codex/skills/agent-harness/` | via `agent_run` peer lanes |
| Cursor | global `~/.cursor/rules/agent-harness.mdc` | `~/.cursor/mcp.json` | one `preToolUse` bridge in `~/.cursor/hooks.json`; CLI permissions remain user-owned | — | via `agent_run` peer lanes |
| OpenCode | `~/.config/opencode/AGENTS.md` | V1 `mcp` or V2 `mcp.servers` | V1 `tool.execute.before` or V2 `execute.before` | `~/.config/opencode/skills/` | Can request a supported peer |
| Pi | `~/.pi/agent/APPEND_SYSTEM.md` | Setup uses the CLI and leaves MCP untouched | `tool_call` extension | repo `.agents/skills/` (git-excluded) | Can request a supported peer |
| Gemini CLI / others | manual snippets under `<runtime>/state/adapter-snippets/` | snippet | shared CLI (`harness`) | — | — |

Headless peer targets are Codex, Claude Code and Cursor. On Pi and OpenCode, the policy bridge blocks both denials and actions that need confirmation. Bridge failures can let a call through. Keep native permissions and sandboxing in place. See [client compatibility and restore](docs/app-integrations.md).

`agent-harness uninstall` uses local receipts to undo managed changes. Tools are retained by default. `--remove-owned-tools` removes only receipt-owned, hash-matching local binaries and retains global and package-manager installs.

Harness MCP starts in the nine-tool `compact` lifecycle/orchestration profile. Set `AGENT_HARNESS_MCP_PROFILE=legacy` on the Harness server only when the full legacy surface is needed; the measured schema-size gate requires at least a 60% reduction.

### Codex selection and approvals

Codex announces `Harness auto-selected` for multi-step Git work. It skips quick questions and small edits. Ask it to use or skip the Harness at any time. The first substantial task in a new repository registers it locally. Existing repository names and the default repository stay in place.

The default remains the compact profile. To give Codex access to all 31 tools and allow nine queries without a prompt, add `--codex-query-approvals` to `setup` or `upgrade`. Codex asks before using any other Harness tool. The setting persists until you pass `--no-codex-query-approvals`.

The nine queries are `agent_capabilities`, `external_write_doctor`, `external_write_status`, `memory_query`, `orchestrate_status`, `read_artifact`, `review_status`, `self_check` and `status`. These can read local task data. Some also refresh local reports.

New installations omit the unused `pr_review_status` entry. Older settings can contain it. It has no effect on the current server.

Keep personal settings outside managed blocks. Use `upgrade --no-adapters` to preserve your client files exactly. If Codex reports conflicting tables or incomplete markers, check the affected section before retrying.

## First prompts

```text
Use the agent harness for this repo. Start a task packet, inspect the checkout, and report what is ready for agentic work.
```

```text
Use the agent harness to fix ENG-123 in yolo mode. Keep the implementation in a harness worktree, run verification, get an independent review, and finish with evidence.
```

```text
Review PR 12345 quickly with the harness. Draft only high-confidence comments and do not post to GitHub.
```

## Daily commands (humans)

```bash
agent-harness doctor          # health check: files, MCP self-test, leak scan, stale-task/size warnings
agent-harness verify-gates    # prove the guardrails fire
agent-harness where           # what is installed, where
agent-harness retro           # friction report: forced finishes, top gate denials, recurring failures
agent-harness clean           # prune old finished tasks/backups under a retention policy (--dry-run first)
agent-harness open            # dashboard
agent-harness examples        # prompt ideas
env npm_config_ignore_scripts=true npx --yes github:anhtaiH/agent-harness#v0.5.0 upgrade # refresh from this immutable release
agent-harness uninstall       # removes runtime and restores adapters by default (--keep-adapters to opt out)
agent-harness uninstall --remove-owned-tools # also remove only receipt-owned toolchain installs
```

Agents should use MCP tools or the runtime backend themselves; humans should not need to type backend paths during normal work.

## Safety model

Runtime state is local by default. The generic repo ships no project knowledge, personal memory, task history, or connector-derived evidence, and `doctor` scans both source and runtime for leak patterns (`runtime/policy/leak-patterns.json`) and secret material (`runtime/policy/redaction-patterns.json`).

Hard stops in every mode: credential/secret reads, token exfiltration, remote-code piping, production-affecting actions without explicit task scope, automatic PR-review posting, and connector writes without a task-scoped intent. Yolo mode widens local shell autonomy only.

External org writes use task-scoped, TTL-bound write intents with connector-native auth — the harness never asks for raw token env vars.

Toolchain package clients run with a minimal credential-free environment. npm lifecycle scripts and automatic Python downloads are disabled; Python tools are exact-version/time-bounded, wheel-only except Serena's one source-only dependency, which is pinned by URL and SHA-256. Direct binary fallbacks are checksum-verified before installation.

Playwright is deliberately lazy: `agent-harness playwright -- <playwright-mcp args>` installs the complete pinned dependency graph from a shipped npm lock whose every package has SHA-512 integrity, disables lifecycle scripts, and executes the locked local CLI directly.

## Learn more

- [Getting Started](docs/getting-started.md)
- [Architecture](docs/architecture.md)
- [Orchestration](docs/orchestration.md)
- [App Integrations](docs/app-integrations.md)
- [How It Works](docs/how-it-works.md)
- [Human-Agent Contract](docs/human-agent-contract.md)
- [Best Practices](docs/best-practices.md)
- [Security](docs/security.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Product Principles](docs/product-principles.md)

## Development

Local verification is the release gate; CI (when available) is best-effort duplication, never the authority.

```bash
npm ci
./tests/run.sh                # setup, task/evidence flows, adapters, gates, orchestration, restore
node tests/mcp_profile_benchmark.mjs # prove compact MCP schema bytes are >=60% below legacy
./tests/preflight.sh          # the full local gate: syntax checks, verify-gates,
                              # the suite from a fresh clone of HEAD, and a second
                              # suite run under a simulated macOS TMPDIR
./bin/agent-harness verify-gates
```

The test suite exercises no-clone setup, runtime self-containment, profile generation, task/evidence flows, PR-review smoke paths, write intents, gate verification, adapter installs (Claude settings hooks, Cursor hooks, opencode, pi), orchestration (dynamic plans, fix loops, bounded blocking), and uninstall/restore. Run `./tests/preflight.sh` from a source checkout before merging anything. Source-only tests are intentionally excluded from the installed npm artifact.
