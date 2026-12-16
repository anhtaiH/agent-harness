"""Exercise the handoff and finish paths with real Git worktrees and checks."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agent_harness as h
from tests.unit.support import git, init_repo


class SessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="session space ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = init_repo(self.root / "project", {"answer": b"1\n"})
        h.write_json(self.root / "config.json", {"repos": {"app": {"path": str(self.repo)}}})
        shutil.copytree(h.RUNTIME_SOURCE / "templates", self.root / "templates")
        self.task = self.root / "tasks/demo"
        self.wt = self.root / "worktrees/app/demo"
        self.cli("start", "app", "--task-id", "demo", "--worktree", "--risk", "green",
                 "--prompt", "Fix answer", "--verify-cmd", "grep -qx 2 answer")

    def cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = h.main(["--runtime-root", str(self.root), *args, "--json"])
        self.assertEqual(code, 0, err.getvalue() or out.getvalue())
        return json.loads(out.getvalue())

    def reject(self, *args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertNotEqual(h.main(["--runtime-root", str(self.root), *args]), 0)

    def test_handoff_stays_pinned_and_finish_checks_final_checkout(self):
        self.cli("start", "app", "--task-id", "other", "--prompt", "Unrelated")
        self.reject("finish", "demo", "--check")
        self.assertFalse((self.task / "evidence.md").exists())
        info = self.cli("session", "demo")
        self.assertEqual(info["worktree"], str(self.wt))
        self.assertEqual(info["last_check"]["returncode"], 1)
        self.assertNotIn("output_tail", json.dumps(info))
        (self.wt / "answer").write_text("2\n")
        self.assertFalse(self.cli("finish", "demo", "--check")["forced"])
        self.assertTrue(self.cli("evidence", "doctor", "demo")["ok"])
        self.assertIn("Result: NOT VERIFIED", (self.task / "evidence.md").read_text())
        self.assertEqual((self.repo / "answer").read_text(), "1\n")
        self.assertIn("other", h.load_active_tasks(self.root))
        self.reject("session", "demo")
        self.reject("finish", "demo", "--check")

    def test_no_latest_fallback_or_different_branch(self):
        self.reject("finish", "--check")
        self.reject("session", "latest")
        self.reject("session", "demo\n")
        with patch.dict(os.environ, {"GIT_WORK_TREE": str(self.repo)}):
            self.reject("session", "demo")
        git(self.wt, "checkout", "-qb", "wrong")
        self.reject("session", "demo")
        self.reject("finish", "demo", "--check")
        git(self.repo, "worktree", "remove", "--force", str(self.wt))
        self.reject("session", "demo")
        self.reject("finish", "demo", "--check")
        init_repo(self.wt)
        git(self.wt, "checkout", "-qb", "agent/demo")
        self.reject("finish", "demo", "--check")
        self.assertEqual(h.load_checks(self.root, "demo"), [])

    def test_registration_must_point_back_to_this_checkout(self):
        moved = self.root / "moved"
        git(self.repo, "worktree", "move", str(self.wt), str(moved))
        shutil.copytree(moved, self.wt)
        (self.wt / "answer").write_text("2\n")
        self.reject("finish", "demo", "--check")
        self.reject("session", "demo")
        self.assertEqual(h.load_checks(self.root, "demo"), [])

    def test_start_failure_does_not_register_or_retarget_another_repo(self):
        git(self.repo, "branch", "agent/taken")
        for name in ("latest", "taken"):
            self.reject("start", "app", "--worktree", "--task-id", name, "--prompt", "new")
            self.assertFalse((self.root / "tasks" / name).exists())
        with patch.dict(os.environ, {"GIT_DIR": str(self.repo / ".git")}):
            self.reject("start", "app", "--task-id", "clean", "--worktree", "--prompt", "new")
        self.assertEqual(h.latest_task_id(self.root), "demo")
        self.assertEqual(list(h.load_active_tasks(self.root)), ["demo"])
        with self.assertRaises(h.HarnessError):
            h.task_worktree(self.root, "../outside", "demo")
        self.cli("start", "app", "--task-id", "clean", "--worktree", "--prompt", "retry")

    def test_hook_and_implicit_task_follow_the_pin(self):
        self.cli("start", "app", "--task-id", "other", "--prompt", "new")
        with patch.dict(os.environ, {"AGENT_HARNESS_ROOT": str(self.root), "AGENT_HARNESS_TASK_ID": "demo"}):
            self.assertEqual(h.latest_task_id(self.root), "demo")
            hook = h.RUNTIME_SOURCE / "hooks" / "session-start.py"
            capsule = subprocess.check_output([sys.executable, str(hook)], cwd=self.wt, input="{}", text=True)
            self.assertIn("ah resume demo", capsule)
            self.assertNotIn("start a harness task", capsule)
            wrong = subprocess.check_output([sys.executable, str(hook)], cwd=self.repo, input="{}", text=True)
            self.assertIn("does not match", wrong)
            h.clear_active_task(self.root, "demo")
            self.reject("session", "demo")
            with self.assertRaises(h.HarnessError):
                h.latest_task_id(self.root)

    def test_new_redaction_policy_applies_on_handoff(self):
        h.write_json(self.root / "policy/redaction-patterns.json", ["Fix answer"])
        self.reject("session", "demo", "--json")

    def test_legacy_repo_key_still_resolves_the_pinned_task(self):
        entry = h.load_active_tasks(self.root)["demo"]
        h.write_json(h.active_tasks_path(self.root), {str(self.repo): entry})
        self.cli("start", "app", "--task-id", "other", "--prompt", "new")
        with patch.dict(os.environ, {"AGENT_HARNESS_TASK_ID": "demo"}):
            self.assertEqual(h.latest_task_id(self.root), "demo")
            self.assertEqual(self.cli("session", "demo")["task_id"], "demo")
            self.cli("resume", "demo")
            self.assertEqual(set(h.load_active_tasks(self.root)), {"demo", "other"})

    def test_failed_packet_write_can_be_retried_without_a_stranded_branch(self):
        args = ("start", "app", "--task-id", "retry", "--worktree", "--prompt", "retry")
        with patch.object(h, "write_json", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.cli(*args)
        self.assertFalse((self.root / "tasks/retry").exists())
        self.assertFalse((self.wt.parent / "retry").exists())
        self.assertFalse(git(self.repo, "branch", "--list", "agent/retry"))
        self.cli(*args)

    def test_nested_alias_and_path_traversal(self):
        profile = ("profile", "generate", "--runtime-root", str(self.root), "--repo", str(self.repo), "--repo-alias")
        self.cli(*profile, "team/app")
        self.cli("start", "team/app", "--task-id", "nested", "--worktree", "--prompt", "change")
        self.assertEqual(self.cli("session", "nested")["worktree"], str(self.root / "worktrees/team/app/nested"))
        for alias in ("/tmp", "team/../app", "team/./app", "team//app"):
            self.reject(*profile, alias)

    def test_alias_cannot_cross_a_checkout_or_symlink(self):
        (self.root / "worktrees/team").symlink_to(self.repo, target_is_directory=True)
        for alias in ("app/demo", "team/app"):
            with self.assertRaises(h.HarnessError):
                h.task_worktree(self.root, alias, "change")

    def test_pr_review_artifacts_require_full_finish(self):
        (self.task / "pr-review").mkdir()
        (self.task / "pr-review/public-comments-draft.md").write_text("Pending")
        (self.wt / "answer").write_text("2\n")
        self.reject("finish", "demo", "--check")
        self.assertEqual(h.load_checks(self.root, "demo"), [])

    def test_preserves_manual_review_and_existing_evidence(self):
        path = self.task / "task.json"
        task = h.load_json(path, {})
        for changed in ({"risk": "yellow"}, {"mode": "plan"}, {"verify_cmd": None}):
            h.write_json(path, {**task, **changed})
            self.reject("finish", "demo", "--check")
        h.write_json(path, task)
        plan = self.task / "orchestration/plan.json"
        h.write_json(plan, {})
        self.reject("finish", "demo", "--check")
        plan.unlink()
        (self.task / "agent-runs").mkdir()
        self.reject("finish", "demo", "--check")
        (self.task / "agent-runs").rmdir()
        evidence = self.task / "evidence.md"
        evidence.write_text("handwritten")
        self.reject("finish", "demo", "--check")
        self.assertEqual(evidence.read_text(), "handwritten")
        self.assertEqual(h.load_checks(self.root, "demo"), [])

    def test_check_cannot_change_files_and_claim_success(self):
        path = self.task / "task.json"
        h.write_json(path, {**h.load_json(path, {}), "verify_cmd": "echo 2 > answer"})
        self.reject("finish", "demo", "--check")
        self.assertTrue(h.load_checks(self.root, "demo")[-1]["passed"])
        self.assertFalse((self.task / "evidence.md").exists())
        self.assertEqual(h.load_json(path, {})["status"], "started")

    def test_herdr_uses_only_new_pane_and_refuses_duplicate(self):
        calls = []
        agents = []

        def herdr(*argv):
            calls.append(argv)
            if argv[:2] == ("agent", "list"):
                return {"agents": agents}
            if argv[:2] == ("workspace", "create"):
                return {"root_pane": {"pane_id": "w7:p1"}}
            agents.append({"agent": argv[4], "name": argv[2], "pane_id": argv[6], "cwd": str(self.wt)})
            return {"agent": agents[-1]}

        (self.root / "mcp").mkdir(exist_ok=True)
        (self.root / "mcp/pi-task.ts").touch()
        (self.root / "bin").mkdir(exist_ok=True)
        (self.root / "bin/harness").touch()
        with patch.object(h, "herdr", herdr), patch.dict(os.environ, {"HERDR_ENV": "0"}):
            self.reject("session", "demo", "--herdr")
            self.assertFalse(calls)
            os.environ["HERDR_ENV"] = "1"
            self.assertEqual(self.cli("session", "demo", "--herdr")["pane"], "w7:p1")
            self.reject("session", "demo", "--herdr", "codex")
        self.assertEqual(len(calls), 4)
        self.assertIn("--no-focus", calls[1])
        self.assertIn(str(self.wt), calls[1])
        self.assertIn("AGENT_HARNESS_TASK_ID=demo", calls[1])
        self.assertEqual(calls[2][3:7], ("--kind", "pi", "--pane", "w7:p1"))
        self.assertIn(str(self.root / "mcp/pi-task.ts"), calls[2])
        self.assertNotIn("Fix answer", str(calls))
        self.assertNotIn("grep", str(calls))

    def test_missing_pane_never_falls_back_to_focus(self):
        with patch.dict(os.environ, {"HERDR_ENV": "1"}), patch.object(h, "herdr", side_effect=[{"agents": []}, {}]) as api:
            self.reject("session", "demo", "--herdr", "claude")
            self.assertEqual(api.call_count, 2)
