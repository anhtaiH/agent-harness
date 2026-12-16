/**
 * opencode plugin bridge for the Agent Harness pre-tool policy gate.
 *
 * Installed with the runtime path embedded at
 * ~/.config/opencode/plugins/agent-harness.js by `agent-harness setup`.
 *
 * Routes every tool execution through runtime/hooks/pre-tool-policy.py — the
 * same policy engine Claude Code and Cursor use. A hook cannot grant approval.
 * Fails open on infrastructure errors so a policy bug never bricks opencode.
 */
import { spawnSync } from "node:child_process";

function enforce(toolName, args, directory) {
  const ROOT = "__AGENT_HARNESS_ROOT__";
  let reason;
  try {
    const payload = JSON.stringify({ tool_name: toolName || "", tool_input: args || {}, cwd: directory || process.cwd() });
    const result = spawnSync("python3", [`${ROOT}/hooks/pre-tool-policy.py`], {
      input: payload,
      encoding: "utf8",
      timeout: 15000,
      env: { ...process.env, AGENT_HARNESS_ROOT: ROOT },
    });
    if (result.error || typeof result.stdout !== "string") return;
    for (const line of result.stdout.split("\n")) {
      const trimmed = line.trim();
      if (!trimmed.startsWith("{")) continue;
      try {
        const data = JSON.parse(trimmed);
        const specific = data && data.hookSpecificOutput;
        if (["deny", "ask"].includes(specific?.permissionDecision)) {
          reason = specific.permissionDecisionReason || "Blocked by agent harness policy.";
          break;
        }
      } catch {
        // tolerate non-JSON diagnostic lines
      }
    }
  } catch {
    return; // fail open on bridge errors
  }
  if (reason) throw new Error(reason);
}

export default {
  id: "agent-harness",
  async server({ directory }) {
    return {
      "tool.execute.before": async (input, output) => enforce(input.tool, output.args, directory),
    };
  },
  async setup(ctx) {
    await ctx.tool.hook("execute.before", event => enforce(event.tool, event.input, ctx.location.directory));
  },
};
