# App Integrations

The intended post-install experience: open Claude Code, Codex, Cursor, opencode, or pi in the configured repo and describe the task. The agent discovers the harness, starts or resumes a task, and uses MCP/CLI tools without asking the human to run backend commands — while the policy gates run in each tool's native hook system.

## What Setup Installs

| Surface | Instructions | MCP | Gates | Assets | Mutation policy |
| --- | --- | --- | --- | --- | --- |
| Claude Code | Managed block in `~/.claude/CLAUDE.md` + ignored repo-local `CLAUDE.local.md` | `claude mcp add --scope user` | Hooks merged into `~/.claude/settings.json` (PreToolUse, PostToolUse, UserPromptSubmit, Stop, SessionStart) + `permissions.deny` seeds | Skills → `~/.claude/skills/`, subagents → `~/.claude/agents/` | Managed blocks are marker-delimited; settings merges are metadata-tracked with backups; assets are sha-tracked and only removed on restore if unmodified |
| Codex CLI | Managed block in `~/.codex/AGENTS.md` (respects `AGENTS.override.md`) | Managed block in `~/.codex/config.toml` | Env-scrubbed `ah-codex` wrapper; pair with Codex `sandbox_mode`/`approval_policy` | Skills → `~/.codex/skills/agent-harness/` | Same managed-block + sha-tracked rules |
| Cursor | Global `~/.cursor/rules/agent-harness.mdc` | `~/.cursor/mcp.json` (existing config untouched unless `--force`) | One `preToolUse` bridge in `~/.cursor/hooks.json`; `cli-config.json` remains user-owned | — | JSON merges are metadata-tracked with backups |
| OpenCode | Managed block in `~/.config/opencode/AGENTS.md` | V1 `mcp` or V2 `mcp.servers` | `~/.config/opencode/plugins/agent-harness.js` | `~/.config/opencode/skills/` | Existing entries require `--force` to replace |
| Pi | Managed block in `~/.pi/agent/APPEND_SYSTEM.md` | Harness CLI by default | `~/.pi/agent/extensions/agent-harness.ts` | Repo `.agents/skills/` (git-excluded) | Managed block and tracked files |
| Gemini CLI & others | — | Snippet: `<runtime>/state/adapter-snippets/gemini-mcp.json` | Shared CLI | — | Manual |

Client protections differ. Codex uses a wrapper and its own permissions. Clients with a pre-tool hook can call the Harness policy engine. See the [client table](../README.md#tool-support).

## Pi and OpenCode compatibility

The [OpenCode server plugin](https://opencode.ai/docs/build/plugins/server/) uses the dual entry point supported by V1 starting at 1.18.29 and by V2. V1 calls `server()` and passes arguments through `tool.execute.before`. V2 calls `setup()` and passes `event.input` to `execute.before`. The [Pi extension](https://docs.pi.dev/latest/extensions) reads `input` first, then `args` or `params` for older callers.

Use `opencode --version` to choose the [MCP layout](https://opencode.ai/docs/mcp-servers/). Setup skips OpenCode on older V1 and unrecognized versions. It leaves JSONC and conflicting layouts for manual review. In `<runtime>/state/adapter-snippets/`, use `opencode-mcp.json` for V1 or `opencode-v2-mcp.json` for V2. Preserve other servers when merging. On Pi, setup uses the standard agent directory. If you launch with an alternate agent directory, load the extension explicitly.

These bridges block a policy denial or a request for confirmation. A missing or failing bridge can leave a call unchecked. Keep the client's own permissions and sandbox. A successful MCP connection verifies tool access only. The headless worker targets are Codex, Claude Code and Cursor.

Setup skips user-owned or edited bridge and skill files. Restore compares the installed content before removing a bridge or OpenCode server. Review skipped entries and backups before discarding the runtime.

## Safe Mutation Rules

- Managed text edits are wrapped in `agent-harness:<workspace>:...` markers; reruns replace only those blocks.
- JSON config merges (Claude settings, Cursor hooks, opencode.json, Cursor mcp.json) keep timestamped backups under `<runtime>/state/adapters/backups/` and restore metadata under `<runtime>/state/adapters/`.
- Restore checks SHA-256 digests before deleting installed skills and subagents.
- Review server conflicts before using `--force`. Cleanup preserves the active OpenCode backup until restore.
- Setup adds local exclusions for `CLAUDE.local.md` and installed project skills. Git still tracks files already in the index.
- Use `agent-harness uninstall --restore-adapters` to remove managed entries.

## What The Human Does After Setup

Usually nothing in app settings. Use natural-language prompts:

```text
Use the agent harness for this repo. Start a task packet, inspect the checkout, and report what is ready for agentic work.
```

```text
Use the agent harness to implement ENG-123 in yolo mode. Work in a harness worktree, verify the change, run an independent review, and finish with evidence.
```

## If It Does Not Just Work

```bash
agent-harness where          # what is installed, what was skipped and why
agent-harness doctor         # runtime + MCP health
agent-harness verify-gates   # are the guardrails actually firing
```

If an app cannot see MCP, paste the matching snippet from `<runtime>/state/adapter-snippets/` into that app's MCP settings, or rerun setup with `--force` after reviewing what it will merge. Use `--no-register` for a runtime-only install on machines with heavily customized app configuration.
