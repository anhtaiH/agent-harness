// Loaded explicitly by "ah session". Normal Pi sessions stay unchanged.
import { realpathSync } from "node:fs";
import { fileURLToPath } from "node:url";

export default function taskSession(pi) {
  const id = process.env.AGENT_HARNESS_TASK_ID;
  if (!id) return;
  const cli = fileURLToPath(new URL("../bin/harness", import.meta.url));
  async function task(ctx) {
    const result = await pi.exec(cli, ["session", id, "--json"]);
    if (result.code !== 0) throw Error("Cannot load the active task. Check ah session " + id);
    const info = JSON.parse(result.stdout);
    if (info.task_id !== id || info.worktree !== realpathSync(ctx.cwd)) {
      throw Error("Harness task does not match this checkout.");
    }
    return info;
  }

  function summary(info) {
    const check = info.verify_cmd ? info.verify_cmd + " (exit " + info.verify_exit + ")" : "none";
    return "Harness " + id + " [" + info.risk + ", " + info.mode + "] " + info.description + "\nSaved check: " + check;
  }

  pi.on("session_start", async (_, ctx) => {
    ctx.ui.setStatus("agent-harness", "ah " + id + " · /harness");
  });
  pi.on("before_agent_start", async (event, ctx) => {
    try {
      const info = await task(ctx);
      return {
        message: { customType: "agent-harness", content: summary(info), display: false },
        systemPrompt: event.systemPrompt +
          "\nContinue the pinned Harness task in this checkout. Use its explicit ID.",
      };
    } catch (error) {
      ctx.ui.notify(error.message, "error");
    }
  });
  pi.registerCommand("harness", {
    description: "Show the pinned task or /harness finish to verify a direct green task",
    handler: async (args, ctx) => {
      try {
        const info = await task(ctx);
        if (!args.trim()) return ctx.ui.notify(summary(info), "info");
        if (args.trim() !== "finish") return ctx.ui.notify("Use /harness or /harness finish", "warning");
        if (!ctx.isIdle()) return ctx.ui.notify("Wait for Pi to finish editing first.", "warning");
        const result = await pi.exec(cli, ["finish", id, "--check"], { timeout: 310000 });
        if (result.code !== 0) throw Error("Finish blocked. Check the saved test and review requirements with ah session " + id);
        ctx.ui.setStatus("agent-harness", "ah " + id + " · finished");
        ctx.ui.notify("Saved check passed. Finished task " + id, "info");
      } catch (error) {
        ctx.ui.notify(error.message, "error");
      }
    },
  });
}
