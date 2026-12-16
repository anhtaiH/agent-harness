#!/usr/bin/env python3
"""SessionStart hook: inject a compact harness capsule as session context.

Stdout from a SessionStart hook is added to the agent's context, so this stays
short: where the runtime lives, whether the current repo has an active task to
resume, and the two rules that matter (task packets, evidence before done).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("AGENT_HARNESS_ROOT") or Path(__file__).resolve().parents[1]).expanduser()


def payload_cwd() -> str:
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
        return str(data.get("cwd") or os.getcwd())
    except Exception:
        return os.getcwd()


def active_task(cwd: str) -> dict | None:
    try:
        active = json.loads((ROOT / "state" / "active-tasks.json").read_text())
    except Exception:
        return None
    best_path = ""
    best = None
    cwd = os.path.realpath(cwd)
    pinned = os.environ.get("AGENT_HARNESS_TASK_ID")
    for key, entry in active.items():
        if not isinstance(entry, dict) or not (entry.get("task_id") or key):
            continue
        task_id = entry.get("task_id") or key
        if pinned and pinned != task_id:
            continue
        try:
            manifest = json.loads((ROOT / "tasks" / task_id / "task.json").read_text())
        except (OSError, ValueError):
            manifest = {}
        tree = manifest.get("worktree")
        paths = (tree,) if pinned and tree and Path(tree).is_dir() else (entry.get("repo_path") or key, tree)
        for base in paths:
            if base and Path(cwd).is_relative_to(Path(base).resolve()) and len(base) >= len(best_path):
                best_path = base
                best = {"task_id": task_id, "mode": entry.get("mode", "run")}
    return best


def main() -> int:
    lines = [f"Agent Harness is installed (runtime: {ROOT})."]
    entry = active_task(payload_cwd())
    if entry:
        lines.append(
            f"Active harness task for this repo: {entry['task_id']} (mode: {entry.get('mode', 'run')}). "
            f"Continue this task. Use `ah resume {entry['task_id']}` to reopen its packet."
        )
    elif os.environ.get("AGENT_HARNESS_TASK_ID"):
        lines.append("The pinned task is inactive or does not match this checkout. Check the task ID before editing.")
    else:
        lines.append("For non-trivial work: start a harness task packet first (start_task MCP tool or `harness start`).")
    lines.append("Finish through evidence: write_evidence -> evidence_doctor -> finish_task. Draft-only PR reviews; external writes need a write intent.")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
