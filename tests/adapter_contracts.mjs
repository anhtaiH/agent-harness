// Exercise the installed hook shapes against the real policy. No tool is executed.
import assert from "node:assert/strict";
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const root = mkdtempSync(join(tmpdir(), "harness-adapters-"));
const cwd = join(root, "repo");

async function load(file) {
  // Both templates use standard JavaScript syntax so Node 20 can run them.
  const source = readFileSync(new URL("../runtime/mcp/" + file, import.meta.url), "utf8")
    .replace('"__AGENT_HARNESS_ROOT__"', JSON.stringify(root));
  return (await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"))).default;
}

try {
  mkdirSync(join(root, "hooks"));
  mkdirSync(join(root, "state"));
  copyFileSync(new URL("../runtime/hooks/pre-tool-policy.py", import.meta.url), join(root, "hooks/pre-tool-policy.py"));
  delete process.env.AGENT_HARNESS_MODE;
  const pi = await load("pi-extension.ts");
  let call;
  pi({ on(name, handler) { assert.equal(name, "tool_call"); call = handler; } });
  const read = { toolName: "read", input: { path: ".env" }, args: { path: "ok" } };
  assert.equal((await call(read, { cwd })).block, true);
  for (const field of ["input", "params", "args"]) {
    assert.equal((await call({ toolName: "read", [field]: { path: ".env" } })).block, true);
    assert.equal(await call({ toolName: "read", [field]: { path: "ok" } }), undefined);
  }
  const shell = { command: "git reset --hard" };
  assert.equal((await call({ toolName: "bash", input: shell }, { cwd })).block, true);
  const plugin = await load("opencode-plugin.mjs");
  const v1 = (await plugin.server({ directory: cwd }))["tool.execute.before"];
  let v2;
  await plugin.setup({ location: { directory: cwd }, tool: {
    async hook(name, handler) { assert.equal(name, "execute.before"); v2 = handler; },
  } });
  const adapters = [
    (tool, args) => v1({ tool }, { args }),
    async (tool, input) => v2({ tool, input }),
  ];
  for (const invoke of adapters) {
    await invoke("read", { path: "ok" });
    await assert.rejects(invoke("read", read.input), /blocked/i);
    await assert.rejects(invoke("bash", shell), /destructive/i);
  }
  // The active mode depends on the client's working directory.
  writeFileSync(join(root, "state/active-tasks.json"), JSON.stringify({ [cwd]: { mode: "yolo" } }));
  assert.equal(await call({ toolName: "bash", input: shell }, { cwd }), undefined);
  for (const invoke of adapters) await invoke("bash", shell);
  console.log("Pi and OpenCode V1/V2 adapter policy checks passed");
} finally {
  rmSync(root, { recursive: true, force: true });
}
