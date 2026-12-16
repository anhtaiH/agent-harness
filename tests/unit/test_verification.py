"""Run real verification commands. Only the peer model responses are simulated."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agent_harness as h
from tests.unit.support import init_repo


class VerificationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = init_repo(self.root / "repo", {"answer": b"1\n", ".gitignore": b"cache\n"})
        self.task = self.root / "tasks" / "demo"
        self.task.mkdir(parents=True)
        self.manifest = dict(task_id="demo", risk="yellow", repo_path=str(self.repo), verify_cmd="grep -qx 1 answer")
        self.save()
        (self.task / "evidence.md").write_text(h.COMPLETE_EVIDENCE)
        self.calls = []

    def save(self):
        h.write_json(self.task / "task.json", self.manifest)

    def cli(self, *argv):
        args = h.build_parser().parse_args(["--runtime-root", str(self.root), *argv])
        with contextlib.redirect_stdout(io.StringIO()) as output:
            args.func(args)
        return json.loads(output.getvalue())

    def check(self, *command):
        return self.cli("run-check", "--json", "demo", "--", *command)

    def accepted(self):
        return self.cli("evidence", "doctor", "demo", "--json")["ok"]

    def test_review_plan_keeps_security_for_all_strict_risks(self):
        for risk in ("green", "yellow", "red", "high", "critical"):
            with self.subTest(risk=risk):
                self.manifest["risk"] = risk
                self.save()
                lanes = self.cli("review", "plan", "demo")["lanes"]
                self.assertIn("correctness", lanes)
                self.assertEqual("security" in lanes, risk != "green")

    def test_only_latest_execution_of_required_command_counts(self):
        self.assertFalse(self.accepted())
        self.assertTrue(self.check("true")["ok"])
        self.assertFalse(self.accepted())
        self.assertTrue(self.check("grep", "-qx", "1", "answer")["ok"])
        self.assertTrue(self.accepted())
        with patch.dict(os.environ, {"CHECK_EXIT": "0"}):
            self.manifest["verify_cmd"] = 'exit "$CHECK_EXIT"'
            self.save()
            self.assertFalse(self.accepted())
            self.assertTrue(self.check()["ok"])
        with patch.dict(os.environ, {"CHECK_EXIT": "1"}):
            self.assertFalse(self.check()["ok"])
        self.check("true")
        self.assertFalse(self.accepted())
        self.assertFalse(self.cli("finish", "demo", "--json")["ok"])

    def test_staged_unstaged_deleted_and_untracked_changes_invalidate_proof(self):
        item = self.repo / "answer"
        other = self.repo / "other"
        for edit in (
            lambda: item.write_text("2"),
            lambda: item.write_text("3"),
            lambda: subprocess.run(["git", "add", "answer"], cwd=self.repo, check=True),
            lambda: item.unlink(),
            lambda: other.write_text("abc"),
            lambda: other.write_text("def"),
            lambda: other.unlink(),
        ):
            self.manifest["verify_cmd"] = "true"
            self.save()
            self.assertTrue(self.check()["ok"])
            (self.repo / "cache").write_text("ignored")
            self.assertTrue(self.accepted())
            edit()
            self.assertFalse(self.accepted())

    def test_changed_checkout_and_changed_head_invalidate_proof(self):
        self.check()
        subprocess.run(["git", "commit", "--quiet", "--allow-empty", "-m", "new"], cwd=self.repo, check=True)
        self.assertFalse(self.accepted())
        self.check()
        other = self.root / "second"
        subprocess.run(["git", "worktree", "add", "--quiet", "--detach", str(other)], cwd=self.repo, check=True)
        self.manifest["worktree"] = str(other)
        self.save()
        self.assertFalse(self.accepted())
        self.assertTrue(self.check()["ok"])
        h.set_active_task(self.root, self.repo, "demo", "run")
        self.assertFalse(self.blocked(other))
        (other / "answer").write_text("wrong")
        self.assertTrue(self.blocked(other))
        self.assertTrue(self.blocked(self.repo))

    def blocked(self, cwd):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_HARNESS_")}
        env["AGENT_HARNESS_ROOT"] = str(self.root)
        result = subprocess.run(
            [sys.executable, h.RUNTIME_SOURCE / "hooks/stop-requires-evidence.py"],
            input=json.dumps({"cwd": str(cwd)}), env=env, text=True, capture_output=True, check=True,
        )
        return h.hook_decision(result.stdout, result.returncode) == "deny"

    def test_old_or_incomplete_records_do_not_pass(self):
        self.manifest.pop("verify_cmd")
        self.save()
        h.append_jsonl(self.task / "checks.jsonl", {"command": "orchestrated-qa:verify", "passed": True, "returncode": 0})
        self.assertFalse(self.accepted())
        self.assertTrue(self.check("true")["ok"])
        self.assertTrue(self.accepted())
        self.assertFalse(self.check("nonexistent-agent-harness-test-command")["ok"])
        self.assertFalse(self.accepted())
        self.check("true")
        with (self.task / "checks.jsonl").open("a") as f:
            f.write('{"returncode":')
        self.assertFalse(self.accepted())

    def test_explicit_negative_check_keeps_exit_code_even_on_low_risk(self):
        self.manifest.update(risk="green", verify_cmd="grep -q absent answer", verify_exit=1)
        self.save()
        self.assertFalse(self.accepted())
        self.assertTrue(self.check()["ok"])
        self.assertEqual(h.load_checks(self.root, "demo")[-1]["returncode"], 1)
        self.assertTrue(self.accepted())
        self.manifest["verify_exit"] = 0
        self.save()
        self.assertFalse(self.accepted())

    def test_timeout_invalidates_previous_result(self):
        self.manifest.update(verify_cmd='sleep "$DELAY"')
        self.save()
        with patch.dict(os.environ, {"DELAY": "0"}):
            self.assertTrue(self.check()["ok"])
        with patch.dict(os.environ, {"DELAY": "3"}):
            self.assertFalse(self.cli("run-check", "--timeout", "1", "--json", "demo")["ok"])
        self.assertFalse(self.accepted())

    def plan(self):
        plan = dict(task_id="demo", steps=h.normalize_steps(h.default_plan_steps("yellow"), 8))
        h.save_plan(self.root, "demo", plan)

    def peer(self, root, task_id, plan, step, *args, **kwargs):
        role = step["role"]
        self.calls.append(role)
        output = {"researcher": "FINDINGS: test", "worker": "RESULT: test", "qa": "QA: PASS",
                  "reviewer": "VERDICT: APPROVE", "security": "VERDICT: NO-BLOCKING-FINDINGS",
                  "synthesizer": h.COMPLETE_EVIDENCE}[role]
        dest = self.task / "orchestration/steps" / step["id"] / "final.md"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(output)
        return output

    def run_plan(self, *flags):
        with patch.object(h, "dispatch_step", self.peer):
            return self.cli("orchestrate", "run", "demo", "--agent", "codex", "--json", *flags)

    @unittest.skipIf(h.fcntl is None, "requires advisory locks")
    def test_busy_conductor_preserves_the_owner_and_releases_on_error(self):
        with self.assertRaisesRegex(h.HarnessError, "already running"):
            with h.acquire_run_lock(self.root, "demo"):
                self.run_plan()
        lock = self.task / "orchestration/run.lock"
        self.assertTrue(lock.read_text().startswith(f"{os.getpid()} "))
        with h.acquire_run_lock(self.root, "demo"):
            self.assertEqual(len(lock.read_text().splitlines()), 1)

    def test_failed_planner_stops_before_dispatch_but_bad_json_can_fall_back(self):
        (self.task / "packet.md").write_text("Check the answer")
        result = subprocess.CompletedProcess([], 1, "", "unavailable")
        with patch.object(h, "run_text", return_value=result):
            with self.assertRaisesRegex(h.HarnessError, "planner.*exit"):
                self.run_plan()
        self.assertFalse(self.calls)
        self.assertFalse((self.task / "orchestration/plan.json").exists())
        result = subprocess.CompletedProcess([], 0, "invalid plan", "")
        with patch.object(h, "run_text", return_value=result):
            data = self.cli("orchestrate", "plan", "demo", "--agent", "codex", "--json")
        self.assertIn("fallback", data["planner"])
        self.assertIn("security", {s["role"] for s in data["steps"]})

    def test_offline_qa_pauses_without_repeating_the_writer(self):
        self.plan()
        original = self.peer

        def offline(root, task_id, plan, step, *args):
            if step["role"] == "qa":
                raise h.HarnessError("client unavailable")
            return original(root, task_id, plan, step, *args)

        self.peer = offline
        result = self.run_plan()
        self.assertEqual(result["blocked"], ["verify"])
        self.assertFalse(result["finished"])
        self.assertEqual(self.calls, ["researcher", "worker"])
        self.peer = original
        self.assertTrue(self.run_plan("--retry-blocked")["finished"])
        self.assertEqual(self.calls.count("worker"), 1)

    def test_qa_alone_is_not_a_command(self):
        self.manifest.pop("verify_cmd")
        self.save()
        self.plan()
        result = self.run_plan()
        self.assertIn("qa", self.calls)
        self.assertFalse(result["finished"])
        self.assertFalse(result["evidence_ok"])
        self.assertEqual(h.load_checks(self.root, "demo"), [])

    def test_resume_rechecks_edited_files_and_blocks_failure(self):
        self.plan()
        self.assertTrue(self.run_plan("--no-finish")["evidence_ok"])
        (self.repo / "answer").write_text("2")
        for _ in range(2):
            result = self.run_plan("--max-attempts", "1")
            self.assertFalse(result["finished"])
        self.assertTrue(result["blocked"])
        self.assertFalse(self.accepted())
        (self.repo / "answer").write_text("1\n")
        self.assertTrue(self.run_plan("--retry-blocked")["finished"])
        self.assertEqual([r["returncode"] for r in h.load_checks(self.root, "demo")], [0, 1, 1, 0])

    def test_preview_does_not_change_live_state_or_finish(self):
        self.plan()
        original = h.load_plan(self.root, "demo")
        with patch.dict(os.environ, {"AGENT_HARNESS_ORCH_DRYRUN_FINISH": "1"}):
            self.cli("orchestrate", "plan", "demo", "--dry-run", "--json")
            self.assertFalse(self.run_plan("--dry-run")["finished"])
        self.assertEqual(h.load_plan(self.root, "demo"), original)
        self.assertEqual(h.load_checks(self.root, "demo"), [])
        self.assertEqual(self.calls, [])
        self.assertFalse((self.task / "progress.md").exists())
        self.assertFalse((self.task / "orchestration/steps").exists())
        self.assertTrue(self.run_plan()["finished"])

    def test_review_and_security_must_follow_edits(self):
        with self.assertRaises(h.HarnessError):
            h.normalize_steps([{"id": "work", "role": "worker", "goal": "test"}], 8)
        with self.assertRaises(h.HarnessError):
            h.normalize_steps(h.default_plan_steps("green"), 8, "yellow")
        plan = h.default_plan_steps("yellow")
        plan[-1]["depends_on"] = ["verify"]
        with self.assertRaises(h.HarnessError):
            h.normalize_steps(plan, 8, "yellow")

    def test_rejects_ambiguous_qa_and_retries_a_real_review_gate(self):
        self.assertFalse(h.step_gate({"role": "qa"}, "QA: PASS unless errors")[0])
        self.assertFalse(h.step_gate({"role": "qa"}, "QA: PASS\nQA: FAIL")[0])
        self.plan()
        original = self.peer
        retries = {}

        def reject_once(root, task_id, plan, step, agent, cwd, timeout, context, route):
            if step["attempts"] and context:
                retries[step["role"]] = context
            report = original(root, task_id, plan, step)
            if report == "VERDICT: APPROVE" and self.calls.count("reviewer") == 1:
                return "VERDICT: REQUEST-CHANGES"
            return report

        self.peer = reject_once
        self.assertTrue(self.run_plan()["finished"])
        self.assertEqual(retries, {"worker": [f"review: {self.task}/orchestration/steps/review/final.md"]})
        for role in ("worker", "qa", "reviewer", "security"):
            self.assertEqual(self.calls.count(role), 2, role)

    def test_resuming_after_security_rejection_requires_fresh_reviews(self):
        self.plan()
        original = self.peer

        def reject_security(*args, **kwargs):
            report = original(*args, **kwargs)
            if report == "VERDICT: NO-BLOCKING-FINDINGS":
                return "VERDICT: BLOCKING-FINDINGS"
            return report

        self.peer = reject_security
        self.assertIn("implement", self.run_plan("--max-attempts", "1")["blocked"])
        self.assertNotIn("synthesizer", self.calls)
        self.peer = original
        self.assertTrue(self.run_plan("--retry-blocked")["finished"])
        for role in ("worker", "qa", "reviewer", "security"):
            self.assertEqual(self.calls.count(role), 2, role)

    def test_legacy_blocked_writer_cannot_reuse_approvals_on_resume(self):
        self.plan()
        plan = h.load_plan(self.root, "demo")
        for step in plan["steps"]:
            step["status"] = "done" if step["role"] in {"researcher", "qa", "reviewer"} else "blocked"
        h.save_plan(self.root, "demo", plan)
        self.assertTrue(self.run_plan("--retry-blocked")["finished"])
        self.assertCountEqual(self.calls, ["worker", "qa", "reviewer", "security", "synthesizer"])

    def test_legacy_approvals_before_or_tied_with_a_retry_are_stale(self):
        self.plan()
        self.assertTrue(self.run_plan("--no-finish")["evidence_ok"])
        plan = h.load_plan(self.root, "demo")
        tie = h.utc_now()
        for step in plan["steps"]:
            if step["role"] == "qa":
                step.update(attempts=2, finished_at=tie)
            if step["role"] == "reviewer":
                step["started_at"] = tie
            if step["role"] == "security":
                step["started_at"] = "2020-01-01T00:00:00Z"
        h.save_plan(self.root, "demo", plan)
        self.calls.clear()
        self.assertTrue(self.run_plan("--no-finish")["evidence_ok"])
        self.assertCountEqual(self.calls, ["reviewer", "security", "synthesizer"])
        self.calls.clear()
        self.assertTrue(self.run_plan()["finished"])
        self.assertEqual(self.calls, [])

    def test_legacy_rehearsal_cannot_run_as_a_live_plan(self):
        self.plan()
        plan = h.load_plan(self.root, "demo")
        plan["planner"] = "dry-run default plan"
        h.save_plan(self.root, "demo", plan)
        with self.assertRaisesRegex(h.HarnessError, "simulated"):
            self.run_plan()
        self.assertEqual(self.calls, [])

    def test_read_only_inspection_cannot_claim_a_test_pass(self):
        self.manifest.pop("verify_cmd")
        self.manifest.update(mode="plan", risk="green", kind="research")
        self.save()
        self.assertFalse(self.accepted())
        path = self.task / "evidence.md"
        path.write_text(h.COMPLETE_EVIDENCE.replace("Result: PASS", "Result: NOT VERIFIED"))
        self.assertTrue(self.accepted())
        path.write_text(path.read_text().replace("Verified gate behavior.", ""))
        self.assertFalse(self.accepted())

    def test_duplicate_task_id_cannot_reuse_evidence(self):
        h.write_json(self.root / "config.json", {"repos": {"demo": {"path": str(self.repo), "default": True}}})
        self.check()
        before = {p.name: p.read_bytes() for p in self.task.iterdir()}
        with self.assertRaisesRegex(h.HarnessError, "already exists"):
            self.cli("start", "demo", "--prompt", "different", "--task-id", "demo", "--json")
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.task.iterdir()})
        with self.assertRaisesRegex(h.HarnessError, "blank"):
            self.cli("start", "demo", "--prompt", "new", "--task-id", "new", "--verify-cmd", "", "--json")
        self.assertFalse((self.task.parent / "new").exists())

    def test_resume_honors_longer_plans_without_a_new_limit(self):
        steps = h.default_plan_steps("yellow")
        steps.extend({"id": f"extra-{i}", "role": "researcher", "goal": "look"} for i in range(7))
        h.save_plan(self.root, "demo", {"steps": h.normalize_steps(steps, 13)})
        with self.assertRaisesRegex(h.HarnessError, "limit is 12"):
            self.run_plan("--max-steps", "12")
        self.assertTrue(self.run_plan()["finished"])

    def test_unbundled_hook_uses_the_installed_source_root(self):
        hooks = self.root / "hooks"
        hooks.mkdir()
        hook = hooks / "stop-requires-evidence.py"
        hook.write_bytes((h.RUNTIME_SOURCE / "hooks" / hook.name).read_bytes())
        h.write_json(self.root / "config.json", {"source_root": str(h.SOURCE_ROOT)})
        h.set_active_task(self.root, self.repo, "demo", "run")
        result = subprocess.run([sys.executable, hook], env={"PATH": os.environ["PATH"]},
                                input=json.dumps({"cwd": str(self.repo)}), text=True, capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout)["decision"], "block")
