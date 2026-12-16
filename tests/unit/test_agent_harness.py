from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import agent_harness
from tests.unit.support import init_repo


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class AgentHarnessRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_asset_upgrade_preserves_user_files_and_old_receipts(self):
        source = self.root / "source"
        source.write_text("v1")
        edited, other, mine = [self.root / name for name in ("edited", "other", "mine")]
        mine.write_text("personal")
        state = "assets.json"
        agent_harness.install_asset_files(self.root, [(source, edited), (source, other)], state)
        source.write_text("v2")
        edited.write_text("personal")
        result = agent_harness.install_asset_files(self.root, [(source, edited), (source, mine)], state)
        self.assertEqual(result["skipped"], [str(edited), str(mine)])
        agent_harness.restore_asset_files(self.root, state)
        self.assertEqual([edited.read_text(), mine.read_text()], ["personal", "personal"])
        self.assertFalse(other.exists())

    def test_interrupted_asset_upgrade_recovers_on_either_side_of_replace(self):
        source, dest = self.root / "source", self.root / "skill"
        state = "assets.json"
        def install(version):
            source.write_text(version)
            return agent_harness.install_asset_files(self.root, [(source, dest)], state)

        replace = os.replace
        for after in (False, True):
            with self.subTest(after=after):
                install("old")
                def interrupt(src, dst):
                    if dst == dest:
                        if after:
                            replace(src, dst)
                        raise InterruptedError
                    replace(src, dst)

                with patch.object(os, "replace", side_effect=interrupt), self.assertRaises(InterruptedError):
                    install("new")
                self.assertEqual(dest.read_text(), "new" if after else "old")
                self.assertEqual(install("latest")["skipped"], [])
                self.assertEqual(dest.read_text(), "latest")
                agent_harness.restore_asset_files(self.root, state)
                self.assertFalse(dest.exists())

    def test_interrupted_opencode_replacement_preserves_original_server_and_plugin(self):
        directory = self.root / "opencode"
        directory.mkdir()
        path = directory / "opencode.json"
        plugin = directory / "plugins/agent-harness.js"
        (self.root / "mcp").mkdir()
        (self.root / "mcp/opencode-plugin.mjs").write_text("managed")
        original = {"mcp": {"demo": {"command": ["personal"]}}}
        path.write_text(json.dumps(original))
        os.utime(path, (0, 0))
        config = {"mcp": {"name": "demo"}}
        agent_harness.write_json(agent_harness.config_path(self.root), config)
        replace = os.replace
        with patch.object(agent_harness, "opencode_major", return_value=1), \
             patch.object(agent_harness, "opencode_config_dir", return_value=directory):
            for target in (path, plugin):
                def interrupt(src, dst):
                    replace(src, dst)
                    if dst == target:
                        raise KeyboardInterrupt

                with patch.object(os, "replace", side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
                    agent_harness.install_opencode_adapters(self.root, config, force=True)
                if target == path:
                    installed = json.loads(path.read_text())
                    path.write_text("{")
                    with contextlib.redirect_stdout(io.StringIO()):
                        agent_harness.clean(argparse.Namespace(runtime_root=str(self.root), keep_days=30, keep_tasks=10, dry_run=False, json=True))
                    self.assertEqual(agent_harness.install_opencode_adapters(self.root, config)["status"], "skipped")
                    original["model"] = "personal"
                    path.write_text(json.dumps(dict(installed, model="personal")))
            result = agent_harness.install_opencode_adapters(self.root, config)
            self.assertEqual(result["mcp"]["status"], "unchanged")
            self.assertTrue(result["plugin"]["ok"])
            agent_harness.restore_opencode_adapters(self.root)
            self.assertEqual(json.loads(path.read_text()), original)
            self.assertFalse(plugin.exists())

    def test_identical_unowned_opencode_entry_is_never_claimed(self):
        path = self.root / "opencode.json"
        replace = os.replace
        def fail_swap(src, dst):
            if dst == path:
                raise OSError
            replace(src, dst)

        with patch.object(os, "replace", side_effect=fail_swap), self.assertRaises(OSError):
            agent_harness.install_opencode_mcp(self.root, path, "demo", {}, False, 1)
        original = {"mcp": {"demo": agent_harness.opencode_entry(self.root, 1)}}
        path.write_text(json.dumps(original))
        receipt = {}
        agent_harness.install_opencode_mcp(self.root, path, "demo", receipt, True, 1)
        self.assertEqual(receipt, {})
        agent_harness.restore_opencode_adapters(self.root)
        self.assertEqual(json.loads(path.read_text()), original)

    def test_interrupted_plugin_retries_with_personal_server(self):
        directory = self.root / "opencode"
        directory.mkdir()
        path = directory / "opencode.json"
        original = '{"mcp":{"demo":{"command":["personal"]}}}'
        path.write_text(original)
        (self.root / "mcp").mkdir()
        (self.root / "mcp/opencode-plugin.mjs").write_text("managed")
        config = {"mcp": {"name": "demo"}}
        write = agent_harness.write_json
        def interrupt(state, data):
            if state.name == "opencode.json" and "plugin" in data:
                raise OSError
            write(state, data)

        with patch.object(agent_harness, "opencode_major", return_value=1), \
             patch.object(agent_harness, "opencode_config_dir", return_value=directory):
            with patch.object(agent_harness, "write_json", side_effect=interrupt):
                first = agent_harness.install_opencode_adapters(self.root, config)
            self.assertEqual(first["plugin"]["status"], "failed")
            result = agent_harness.install_opencode_adapters(self.root, config)
            self.assertTrue(result["plugin"]["ok"])
            self.assertEqual(result["mcp"]["status"], "skipped")
            agent_harness.restore_opencode_adapters(self.root)
            self.assertEqual(path.read_text(), original)

    def test_interrupted_pi_install_can_be_removed_without_retry(self):
        home = self.root / "home"
        notes = home / ".pi/agent/APPEND_SYSTEM.md"
        notes.parent.mkdir(parents=True)
        notes.write_text("Personal notes\n")
        (self.root / "mcp").mkdir()
        (self.root / "mcp/pi-extension.ts").write_text("managed")
        write = agent_harness.write_json
        def interrupt(path, data):
            if path.name == "pi.json" and "extension" in data:
                raise OSError
            write(path, data)

        with patch.object(Path, "home", return_value=home), patch.object(agent_harness, "write_json", side_effect=interrupt):
            with self.assertRaises(OSError):
                agent_harness.install_pi_adapters(self.root, {}, None)
            self.assertTrue(agent_harness.restore_pi_adapters(self.root)[0]["restored"])
            self.assertEqual(notes.read_text(), "Personal notes\n")

    def test_failed_receipt_or_intervening_edit_leaves_user_file_alone(self):
        source, dest = self.root / "source", self.root / "skill"
        source.write_text("managed")
        state = "assets.json"
        def install():
            return agent_harness.install_asset_files(self.root, [(source, dest)], state)

        with patch.object(agent_harness, "write_json", side_effect=OSError), self.assertRaises(OSError):
            install()
        self.assertFalse(dest.exists())
        write = agent_harness.write_json
        def edit(path, data):
            write(path, data)
            dest.write_text("personal")

        with patch.object(agent_harness, "write_json", side_effect=edit), self.assertRaises(OSError):
            install()
        self.assertEqual(install()["skipped"], [str(dest)])
        agent_harness.restore_asset_files(self.root, state)
        self.assertEqual(dest.read_text(), "personal")

    def test_opencode_unknown_version_offers_both_manual_snippets(self):
        directory = self.root / "opencode"
        for version in ("1.18.28", "unknown", "opencode v3.0.0"):
            with patch.object(agent_harness, "opencode_config_dir", return_value=directory), \
                 patch.object(agent_harness, "run_text", return_value=subprocess.CompletedProcess([], 0, version)):
                self.assertEqual(agent_harness.install_opencode_adapters(self.root, {})["status"], "skipped")
        self.assertFalse(directory.exists())
        result = agent_harness.write_adapter_snippets(self.root, {"mcp": {"name": "demo"}})
        self.assertIn("demo", json.loads(Path(result["opencode"]).read_text())["mcp"])
        self.assertIn("demo", json.loads(Path(result["opencode_v2"]).read_text())["mcp"]["servers"])

    def test_opencode_config_round_trip(self):
        path = self.root / "opencode.json"
        for major, version in [(1, "1.19.6"), (2, "opencode v2.5.1")]:
            with self.subTest(version=version), patch.object(agent_harness, "run_text") as run:
                run.return_value = subprocess.CompletedProcess([], 0, version)
                other = {"personal": {"type": "local", "command": ["example"]}}
                original = {"mcp": other if major == 1 else {"servers": other}, "model": "mine"}
                path.write_text(json.dumps(original))
                receipt = {}
                self.assertEqual(agent_harness.opencode_major(), major)
                result = agent_harness.install_opencode_mcp(self.root, path, "demo", receipt, False, major)
                self.assertTrue(result["ok"])
                mcp = json.loads(path.read_text())["mcp"]
                entry = (mcp if major == 1 else mcp["servers"])["demo"]
                self.assertEqual("enabled" in entry, major == 1)
                self.assertEqual(entry["environment"]["AGENT_HARNESS_ROOT"], str(self.root))
                agent_harness.write_json(self.root / "state/adapters/opencode.json", receipt)
                agent_harness.restore_opencode_adapters(self.root)
                self.assertEqual(json.loads(path.read_text()), original)

    def test_skipped_client_keeps_instructions_restorable(self):
        home = self.root / "home"
        directory = home / ".config/opencode"
        directory.mkdir(parents=True)
        instructions = directory / "AGENTS.md"
        instructions.write_text("My notes\n")
        config = {"workspace": "test", "mcp": {"name": "demo"}}
        agent_harness.write_json(agent_harness.config_path(self.root), config)
        with patch.object(Path, "home", return_value=home), \
             patch.object(agent_harness, "command_available", return_value=False), \
             patch.object(agent_harness, "opencode_config_dir", return_value=directory), \
             patch.object(agent_harness, "opencode_major", side_effect=[2, None]):
            agent_harness.install_user_adapters(self.root, config, None)
            self.assertIn("Agent Harness", instructions.read_text())
            second = agent_harness.install_user_adapters(self.root, config, None)
            self.assertEqual(second["opencode"]["status"], "skipped")
            agent_harness.restore_user_adapters(self.root)
        self.assertEqual(instructions.read_text(), "My notes\n")

    def test_opencode_refuses_ambiguous_config_and_restores_only_its_own_entry(self):
        path = self.root / "opencode.json"
        receipt = {}
        def install(force=False):
            return agent_harness.install_opencode_mcp(self.root, path, "demo", receipt, force, 2)

        for encoding in ("utf-8-sig", "utf-16"):
            original = '{"mcp":{"servers":{"demo":{"custom":1}}}}'.encode(encoding)
            path.write_bytes(original)
            self.assertFalse(install(True)["ok"])
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(receipt, {})

        with self.subTest(layout="V2"):
            for existing in ("null", "{}", '{"mcp": []}', '{"mcp":{"servers":[]}}',
                             '{"mcp":{"personal":{"type":"local"}}}', '{"mcp":{"servers":{"demo":{"custom":1}}}}'):
                path.write_text(existing)
                if existing == "{}":
                    path.with_suffix(".jsonc").touch()
                self.assertFalse(install()["ok"])
                self.assertEqual(receipt, {})
                self.assertEqual(path.read_text(), existing)
                path.with_suffix(".jsonc").unlink(missing_ok=True)
            os.utime(path, (0, 0))
            self.assertTrue(install(True)["ok"])
            self.assertTrue(install()["ok"])
            agent_harness.write_json(self.root / "state/adapters/opencode.json", receipt)
            agent_harness.write_json(agent_harness.config_path(self.root), {"workspace": "test"})
            with contextlib.redirect_stdout(io.StringIO()):
                agent_harness.clean(argparse.Namespace(runtime_root=str(self.root), keep_days=30, keep_tasks=10, dry_run=False, json=True))
            self.assertTrue(Path(receipt["previous"]).is_file())
            agent_harness.restore_opencode_adapters(self.root)
            self.assertEqual(json.loads(path.read_text()), json.loads(existing))
            path.write_text("{}")
            self.assertTrue(install()["ok"])
            self.assertNotIn("previous", receipt)
            agent_harness.write_json(self.root / "state/adapters/opencode.json", receipt)
            agent_harness.restore_opencode_adapters(self.root)
            self.assertEqual(json.loads(path.read_text()), {})
            self.assertTrue(install()["ok"])
            path.write_text(existing)
            agent_harness.restore_opencode_adapters(self.root)
            self.assertEqual(path.read_text(), existing)

    def test_missing_open_code_backup_stops_restore(self):
        path = self.root / "opencode.json"
        path.write_text('{"mcp":{"demo":{"type":"local","command":["personal"]}}}')
        receipt = {}
        agent_harness.install_opencode_mcp(self.root, path, "demo", receipt, True, 1)
        agent_harness.write_json(self.root / "state/adapters/opencode.json", receipt)
        Path(receipt["previous"]).unlink()
        with self.assertRaises(agent_harness.HarnessError):
            agent_harness.restore_opencode_adapters(self.root)

    def test_failed_plugin_write_keeps_mcp_restore_receipt(self):
        directory = self.root / "opencode"
        with patch.object(agent_harness, "opencode_major", return_value=2), \
             patch.object(agent_harness, "opencode_config_dir", return_value=directory), \
             patch.object(agent_harness, "install_bridge", side_effect=OSError("read-only")):
            result = agent_harness.install_opencode_adapters(self.root, {"mcp": {"name": "demo"}})
        self.assertEqual(result["plugin"]["status"], "failed")
        agent_harness.restore_opencode_adapters(self.root)
        self.assertNotIn("mcp", json.loads((directory / "opencode.json").read_text()))

    def test_bridge_ownership_and_escaping(self):
        for key, template in (("extension", "pi-extension.ts"), ("plugin", "opencode-plugin.mjs")):
            root = self.root / 'personal "home"'
            source = root / "mcp" / template
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes((PROJECT_ROOT / "runtime" / "mcp" / template).read_bytes())
            dest = self.root / template
            receipt = {}
            self.assertTrue(agent_harness.install_bridge(root, dest, template, receipt, key)["ok"])
            self.assertIn(json.dumps(str(root)), dest.read_text())
            self.assertNotIn("__AGENT_HARNESS_ROOT__", dest.read_text())
            self.assertTrue(agent_harness.owns_bridge(root, dest, template, receipt, key))
            dest.write_text("// personal agent harness changes")
            self.assertFalse(agent_harness.install_bridge(root, dest, template, receipt, key)["ok"])
            self.assertFalse(agent_harness.owns_bridge(root, dest, template, receipt, key))
            self.assertEqual(dest.read_text(), "// personal agent harness changes")

    def test_source_bundle_excludes_ignored_and_untracked_local_files(self):
        repo = init_repo(
            self.root / "repo",
            {
                ".gitignore": b".codex/\n",
                "tracked.txt": b"tracked\n",
            },
        )
        incident = repo / ".codex" / "incident.txt"
        incident.parent.mkdir()
        incident.write_text("local incident\n")
        (repo / "scratch.txt").write_text("untracked\n")

        bundle = agent_harness.copy_source_bundle(self.root / "runtime", repo)

        self.assertEqual((bundle / "tracked.txt").read_text(), "tracked\n")
        self.assertFalse((bundle / ".codex").exists())
        self.assertFalse((bundle / "scratch.txt").exists())

    def test_source_bundle_self_upgrade_does_not_delete_itself(self):
        runtime = self.root / "runtime"
        bundle = runtime / agent_harness.SOURCE_BUNDLE_REL
        bundle.mkdir(parents=True)
        marker = bundle / "package.json"
        marker.write_text("{}\n")
        self.assertEqual(agent_harness.copy_source_bundle(runtime, bundle), bundle)
        self.assertTrue(marker.exists())

    def test_setup_parser_defaults_to_full_toolchain_and_supports_none(self):
        parser = agent_harness.build_parser()
        self.assertEqual(parser.parse_args(["setup"]).toolchain, "full")
        self.assertEqual(
            parser.parse_args(["setup", "--toolchain", "none"]).toolchain,
            "none",
        )

    def test_toolchain_none_never_probes_or_writes(self):
        with patch.object(agent_harness, "load_toolchain_manifest") as load:
            result = agent_harness.install_toolchain(
                self.root / "runtime", PROJECT_ROOT, "none"
            )
        self.assertTrue(result["ok"])
        self.assertTrue(result["skipped"])
        load.assert_not_called()

    def test_full_toolchain_dry_run_builds_receipt_without_writing(self):
        unavailable = {"available": False, "executables": ["missing"]}
        with (
            patch.object(agent_harness, "detect_package_manager", return_value="brew"),
            patch.object(agent_harness, "probe_executables", return_value=unavailable),
            patch.object(agent_harness, "uv_bin_dir", return_value=[]),
            patch.object(agent_harness.shutil, "which", return_value=None),
        ):
            result = agent_harness.install_toolchain(
                self.root / "runtime", PROJECT_ROOT, "full", dry_run=True
            )
        self.assertTrue(result["ok"])
        self.assertTrue(result["actions"])
        self.assertFalse((self.root / "runtime").exists())

    def test_ubuntu_dry_run_has_no_unsupported_tool(self):
        unavailable = {"available": False, "executables": ["missing"]}
        with (
            patch.object(agent_harness, "detect_package_manager", return_value="apt-get"),
            patch.object(agent_harness, "probe_executables", return_value=unavailable),
            patch.object(agent_harness, "uv_bin_dir", return_value=[]),
            patch.object(agent_harness.shutil, "which", return_value=None),
        ):
            result = agent_harness.install_toolchain(
                self.root / "runtime", PROJECT_ROOT, "full", dry_run=True
            )
        self.assertTrue(result["ok"])
        self.assertEqual(result["unsupported"], [])
        self.assertEqual(
            {action.get("tool") for action in result["actions"] if action["kind"] == "fallback"},
            {"ast-grep", "yq", "uv", "rtk"},
        )
        uv_actions = [action for action in result["actions"] if action["kind"] == "uv"]
        self.assertEqual({action["tool"] for action in uv_actions}, {"semble", "serena", "headroom"})
        for action in uv_actions:
            if action["tool"] == "serena":
                self.assertNotIn("--no-build", action["command"])
                self.assertIn("--overrides", action["command"])
            else:
                self.assertIn("--no-build", action["command"])
            self.assertIn("--no-python-downloads", action["command"])
            self.assertIn("--no-config", action["command"])
            self.assertIn("--exclude-newer", action["command"])

    def test_linux_package_install_fails_before_mutation_without_privilege(self):
        unavailable = {"available": False, "executables": ["missing"]}
        denied = subprocess.CompletedProcess([], 1, "", "password required")
        with (
            patch.object(agent_harness, "detect_package_manager", return_value="apt-get"),
            patch.object(agent_harness, "probe_executables", return_value=unavailable),
            patch.object(agent_harness.os, "geteuid", return_value=1000),
            patch.object(agent_harness.shutil, "which", side_effect=lambda name: "/usr/bin/sudo" if name == "sudo" else None),
            patch.object(agent_harness, "run_text", return_value=denied) as run,
        ):
            with self.assertRaisesRegex(agent_harness.HarnessError, "sudo -v"):
                agent_harness.install_toolchain(
                    self.root / "runtime", PROJECT_ROOT, "full"
                )
        run.assert_called_once_with(["sudo", "-n", "true"], timeout=15)

    def test_npm_bundle_install_scrubs_credentials_and_disables_scripts(self):
        bundle = self.root / "bundle"
        bundle.mkdir()
        (bundle / "package-lock.json").write_text("{}\n")
        completed = subprocess.CompletedProcess([], 0, "", "")
        with (
            patch.dict(os.environ, {"HOME": str(self.root), "PATH": "/bin", "NPM_TOKEN": "not-forwarded"}, clear=True),
            patch.object(agent_harness, "command_available", return_value=True),
            patch.object(agent_harness, "run_text", return_value=completed) as run,
        ):
            result = agent_harness.npm_ci_for_bundle(bundle)
        self.assertTrue(result["ok"])
        self.assertEqual(run.call_args.args[0], ["npm", "ci", "--omit=dev", "--ignore-scripts"])
        self.assertNotIn("NPM_TOKEN", run.call_args.kwargs["env"])
        self.assertEqual(run.call_args.kwargs["env"]["npm_config_ignore_scripts"], "true")
        self.assertEqual(run.call_args.kwargs["env"]["npm_config_userconfig"], os.devnull)
        self.assertTrue(run.call_args.kwargs["env"]["npm_config_globalconfig"].endswith("/empty-global.npmrc"))

    def test_playwright_dependency_lock_integrity_is_enforced(self):
        lock = agent_harness.load_json(
            PROJECT_ROOT / "runtime" / "lazy-playwright" / "package-lock.json", {}
        )
        agent_harness.validate_playwright_lock(lock)
        tampered = json.loads(json.dumps(lock))
        del tampered["packages"]["node_modules/playwright-core"]["integrity"]
        with self.assertRaisesRegex(agent_harness.HarnessError, "lacks SHA-512"):
            agent_harness.validate_playwright_lock(tampered)
        manifest = agent_harness.load_toolchain_manifest(PROJECT_ROOT)
        playwright = next(item for item in manifest["lazy_mcp"] if item["id"] == "playwright")
        self.assertEqual(playwright["args"], ["playwright", "--"])
        self.assertEqual(playwright["lock"], "runtime/lazy-playwright/package-lock.json")

    def test_package_client_environment_drops_registry_credentials(self):
        with patch.dict(
            os.environ,
            {
                "HOME": str(self.root),
                "PATH": "/bin",
                "NPM_TOKEN": "secret",
                "UV_INDEX_URL": "https://credential@example.invalid/simple",
                "PIP_INDEX_URL": "https://credential@example.invalid/simple",
            },
            clear=True,
        ):
            env = agent_harness.package_client_env(UV_NO_CONFIG="1")
        self.assertEqual(env, {"HOME": str(self.root), "PATH": "/bin", "UV_NO_CONFIG": "1"})

    def test_package_fallback_disables_npm_scripts_and_scrubs_environment(self):
        tool = next(
            item
            for item in agent_harness.load_toolchain_manifest(PROJECT_ROOT)["system_tools"]
            if item["id"] == "ast-grep"
        )
        completed = subprocess.CompletedProcess([], 0, "", "")
        with (
            patch.dict(os.environ, {"HOME": str(self.root), "PATH": "/bin", "NPM_TOKEN": "secret"}, clear=True),
            patch.object(agent_harness.shutil, "which", return_value="/bin/npm"),
            patch.object(agent_harness, "run_text", return_value=completed) as run,
        ):
            result = agent_harness.install_tool_fallback(tool, dry_run=False)
        self.assertEqual(result["returncode"], 0)
        self.assertIn("--ignore-scripts", run.call_args.args[0])
        self.assertNotIn("NPM_TOKEN", run.call_args.kwargs["env"])
        self.assertEqual(run.call_args.kwargs["env"]["npm_config_ignore_scripts"], "true")

    def test_fallback_asset_selection_covers_supported_architectures(self):
        tool = next(
            item
            for item in agent_harness.load_toolchain_manifest(PROJECT_ROOT)["system_tools"]
            if item["id"] == "yq"
        )
        cases = {
            ("darwin", "arm64"): "yq_darwin_arm64",
            ("darwin", "x86_64"): "yq_darwin_amd64",
            ("linux", "aarch64"): "yq_linux_arm64",
            ("linux", "amd64"): "yq_linux_amd64",
        }
        for (system, machine), asset_name in cases.items():
            with self.subTest(system=system, machine=machine), patch.object(
                agent_harness.sys, "platform", system
            ), patch.object(agent_harness.platform, "machine", return_value=machine):
                result = agent_harness.install_tool_fallback(tool, dry_run=True)
            self.assertEqual(result["returncode"], None)
            self.assertTrue(result["command"][1].endswith(asset_name))

    def test_owned_tool_removal_requires_exact_download_hash(self):
        runtime = self.root / "runtime"
        binary = self.root / "bin" / "yq"
        binary.parent.mkdir()
        binary.write_bytes(b"installed")
        receipt_path = runtime / "state" / "adapters" / "toolchain-receipt.json"
        receipt = {
            "owned": ["yq", "git"],
            "actions": [{
                "kind": "fallback",
                "tool": "yq",
                "returncode": 0,
                "path": str(binary),
                "installed_sha256": hashlib.sha256(b"installed").hexdigest(),
            }],
        }
        agent_harness.write_json(receipt_path, receipt)
        binary.write_bytes(b"user-changed")

        result = agent_harness.remove_owned_tools(runtime, PROJECT_ROOT)

        self.assertFalse(result["ok"])
        self.assertTrue(binary.exists())
        self.assertEqual(result["removed"], [])
        self.assertEqual([item["tool"] for item in result["retained"]], ["git"])

    def test_toolchain_mcp_specs_use_receipt_paths_and_no_credentials(self):
        runtime = self.root / "runtime"
        agent_harness.write_json(
            runtime / "state" / "adapters" / "toolchain-receipt.json",
            {
                "profile": "full",
                "tools": {
                    "semble": {"path": "/portable/bin/semble"},
                    "serena": {"path": "/portable/bin/serena"},
                    "headroom": {"path": "/portable/bin/headroom"},
                },
            },
        )
        specs = agent_harness.toolchain_mcp_specs(runtime, "codex")
        self.assertEqual([item["name"] for item in specs], [
            "agent-harness-semble",
            "agent-harness-serena",
            "agent-harness-headroom",
            "agent-harness-context7",
        ])
        self.assertIn("--context=codex", specs[1]["args"])
        self.assertNotIn("env", json.dumps(specs).lower())

    def test_auto_registration_preserves_workspace_and_default_repo(self):
        parser = agent_harness.build_parser()
        runtime = self.root / "runtime"
        repo = init_repo(self.root / "new-repo", {"README.md": b"hello"})
        subprocess.run(["git", "-C", str(repo), "remote", "add", "origin",
                        "https://user@example.invalid/org/demo.git?ref=local#fragment"], check=True)
        original = {"path": str(self.root / "first"), "default": True}
        agent_harness.save_config(runtime, {"workspace": "pilot", "repos": {"first": original}})
        args = parser.parse_args(["profile", "generate", "--runtime-root", str(runtime),
                                  "--repo", str(repo), "--json"])
        with contextlib.redirect_stdout(io.StringIO()) as output:
            agent_harness.profile_generate(args)
        self.assertEqual(json.loads(output.getvalue())["repo_alias"], "new-repo")
        config = agent_harness.load_config(runtime)
        self.assertEqual(config["workspace"], "pilot")
        self.assertEqual(config["repos"]["first"], original)
        self.assertFalse(config["repos"]["new-repo"]["default"])
        self.assertEqual(config["repos"]["new-repo"]["origin"], "https://example.invalid/org/demo.git")
        self.assertFalse((runtime / "profiles" / "pilot" / "profile.json").exists())
        args.repo_alias = "first"
        with self.assertRaisesRegex(agent_harness.HarnessError, "alias"):
            agent_harness.profile_generate(args)
        self.assertEqual(agent_harness.load_config(runtime), config)

    def test_codex_selection_and_optional_query_approvals(self):
        runtime = self.root / "runtime"
        home = self.root / "codex"
        home.mkdir()
        instructions = home / "AGENTS.md"
        settings = home / "config.toml"
        instructions.write_text("My instructions\n")
        settings.write_text('model = "personal"\n')
        config = {"workspace": "demo", "mcp": {"name": "demo-agent-harness"}}
        with patch.dict(os.environ, {"CODEX_HOME": str(home)}):
            agent_harness.install_codex_adapters(runtime, config)
            self.assertIn("My instructions", instructions.read_text())
            self.assertIn("Harness auto-selected", instructions.read_text())
            self.assertIn("profile generate", instructions.read_text())
            self.assertIn('AGENT_HARNESS_MCP_PROFILE = "compact"', settings.read_text())
            self.assertNotIn("approval_mode", settings.read_text())
            config["codex_query_approvals"] = True
            agent_harness.install_codex_adapters(runtime, config)
            enabled = settings.read_text()
            agent_harness.install_codex_adapters(runtime, config)
            self.assertEqual(settings.read_text(), enabled)
            self.assertIn('model = "personal"', enabled)
            self.assertIn('default_tools_approval_mode = "prompt"', enabled)
            self.assertIn('AGENT_HARNESS_MCP_PROFILE = "legacy"', enabled)
            self.assertEqual(enabled.count('approval_mode = "approve"'), 9)
            self.assertLessEqual(set(agent_harness.CODEX_QUERY_TOOLS), set(agent_harness.MCP_LEGACY_TOOLS))
            self.assertNotIn(".tools.pr_review_status]", enabled)
            self.assertIn(".tools.read_artifact]", enabled)
            self.assertNotIn(".tools.run_check]", enabled)
            self.assertNotIn(".tools.agent_run]", enabled)
            self.assertEqual(instructions.read_text().count("Harness auto-selected"), 1)

    def test_codex_rejects_ambiguous_settings_without_edits(self):
        home = self.root / "codex"
        home.mkdir()
        config = {"workspace": "demo", "mcp": {"name": "demo-agent-harness"}}
        table = "[mcp_servers.demo-agent-harness]\n"
        end = "# <<< agent-harness:demo:mcp\n"
        begin = "# >>> agent-harness:demo:mcp\n"
        for text in (table, table + end, end, begin, begin + table + "[mcp_servers.other]\n" + end,
                     '[mcp_servers."demo-agent-harness".env]\n', begin + table + end + end):
            with self.subTest(text=text), patch.dict(os.environ, {"CODEX_HOME": str(home)}):
                settings = home / "config.toml"
                settings.write_text(text)
                with self.assertRaises(agent_harness.HarnessError):
                    agent_harness.install_codex_adapters(self.root / "runtime", config)
                self.assertEqual(settings.read_text(), text)
                self.assertFalse((home / "AGENTS.md").exists())

    def test_codex_removes_old_toolchain_tables_when_switching_to_none(self):
        home = self.root / "codex"
        runtime = self.root / "runtime"
        config = {"workspace": "demo", "mcp": {"name": "demo-agent-harness"}}
        receipt = runtime / "state" / "adapters" / "toolchain-receipt.json"
        with patch.dict(os.environ, {"CODEX_HOME": str(home)}):
            agent_harness.write_json(receipt, {"profile": "full"})
            agent_harness.install_codex_adapters(runtime, config)
            self.assertIn("agent-harness-context7", (home / "config.toml").read_text())
            agent_harness.write_json(receipt, {"profile": "none"})
            agent_harness.install_codex_adapters(runtime, config)
            self.assertNotIn("agent-harness-context7", (home / "config.toml").read_text())

    def test_runtime_upgrade_keeps_custom_server_profiles_and_policy(self):
        runtime = self.root / "runtime"
        repo = {"path": str(self.root / "custom"), "default": True, "note": "preserve"}
        agent_harness.save_config(runtime, {"workspace": "default", "repos": {"demo": repo},
                                           "mcp": {"name": "pilot-agent-harness"}})
        parser = agent_harness.build_parser()
        for flags, enabled in ((["--codex-query-approvals"], True), ([], True),
                               (["--no-codex-query-approvals"], False)):
            args = parser.parse_args(["upgrade", "--no-adapters", "--toolchain", "none",
                                      "--runtime-root", str(runtime), "--json", *flags])
            with patch.object(agent_harness, "copy_source_bundle", return_value=PROJECT_ROOT), \
                 patch.object(agent_harness, "npm_ci_for_bundle", return_value={"ok": True}), \
                 patch.object(agent_harness, "collect_self_check", return_value={"ok": True}), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(agent_harness.upgrade(args), 0)
            config = agent_harness.load_config(runtime)
            self.assertEqual(config["repos"], {"demo": repo})
            self.assertEqual(config["mcp"]["name"], "pilot-agent-harness")
            self.assertEqual(config["codex_query_approvals"], enabled)

    def test_adapter_failure_propagates_to_setup_status(self):
        self.assertFalse(agent_harness.adapters_ok({"claude": {"status": "failed"}}))
        self.assertFalse(agent_harness.adapters_ok({"cursor": {"status": "partial"}}))
        self.assertTrue(agent_harness.adapters_ok({"claude": {"status": "skipped"}}))

    def test_claude_mcp_name_precedes_environment_flags(self):
        runtime = self.root / "runtime"
        completed = subprocess.CompletedProcess([], 0, "", "")
        with (
            patch.object(agent_harness.Path, "home", return_value=self.root),
            patch.object(agent_harness, "command_available", return_value=True),
            patch.object(agent_harness, "run_text", return_value=completed) as run,
        ):
            result = agent_harness.install_claude_adapters(
                runtime,
                {"workspace": "test", "mcp": {"name": "test-agent-harness"}},
                None,
            )
        command = next(
            call.args[0]
            for call in run.call_args_list
            if call.args[0][:3] == ["claude", "mcp", "add"]
        )
        self.assertLess(command.index("test-agent-harness"), command.index("--env"))
        self.assertTrue(result["mcp"]["ok"])

    def test_sensitive_scan_distinguishes_broker_reference_from_secret(self):
        broker = self.root / "authority" / "macos-broker.swift"
        broker.parent.mkdir()
        broker.write_text(
            "if let authorization = session.controllerAuthorization {\n"
        )
        authority_leak = self.root / "authority" / "leak.swift"
        authority_leak.write_text('let authorization = "' + "B" * 32 + '"\n')
        state = self.root / "state" / "leak.txt"
        state.parent.mkdir()
        state.write_text("authorization = " + "A" * 32 + "\n")

        failures = agent_harness.scan_tree_for_sensitive_material(self.root)

        self.assertCountEqual(
            failures,
            [
                f"possible sensitive material: {authority_leak}",
                f"possible sensitive material: {state}",
            ],
        )

    def test_run_check_does_not_leak_runtime_selection_to_child(self):
        runtime = self.root / "runtime"
        repo = self.root / "repo"
        repo.mkdir()
        agent_harness.ensure_runtime_dirs(runtime)
        agent_harness.write_json(
            runtime / "config.json", {"workspace": "test", "repos": {}}
        )
        task = agent_harness.task_dir(runtime, "env-check")
        task.mkdir()
        agent_harness.write_json(
            task / "task.json", {"repo_path": str(repo), "worktree": ""}
        )
        args = argparse.Namespace(
            runtime_root=str(runtime),
            task_id="env-check",
            command=[
                sys.executable,
                "-c",
                "import os,sys; sys.exit(7 if "
                "{'AGENT_HARNESS_ROOT', 'AGENT_HARNESS_SOURCE'} & os.environ.keys() else 0)",
            ],
            timeout=30,
            json=True,
        )

        with patch.dict(
            os.environ,
            {
                "AGENT_HARNESS_ROOT": "/unexpected/parent/runtime",
                "AGENT_HARNESS_SOURCE": "/unexpected/parent/source",
            },
        ):
            result = agent_harness.run_check(args)

        self.assertEqual(result, 0)
        self.assertTrue(agent_harness.load_checks(runtime, "env-check")[-1]["passed"])

    def test_run_check_failure_displays_stdout_and_stderr(self):
        runtime = self.root / "runtime"
        repo = self.root / "repo"
        repo.mkdir()
        agent_harness.ensure_runtime_dirs(runtime)
        agent_harness.write_json(
            runtime / "config.json", {"workspace": "test", "repos": {}}
        )
        task = agent_harness.task_dir(runtime, "failed-check")
        task.mkdir()
        agent_harness.write_json(
            task / "task.json", {"repo_path": str(repo), "worktree": ""}
        )
        args = argparse.Namespace(
            runtime_root=str(runtime),
            task_id="failed-check",
            command=[
                sys.executable,
                "-c",
                "import os,sys; print(os.environ['CHECK_STDOUT']); "
                "print(os.environ['CHECK_STDERR'], file=sys.stderr); sys.exit(3)",
            ],
            timeout=30,
            json=False,
        )
        output = io.StringIO()

        with (
            patch.dict(
                os.environ,
                {
                    "CHECK_STDOUT": "captured standard output",
                    "CHECK_STDERR": "captured standard error",
                },
            ),
            contextlib.redirect_stdout(output),
        ):
            result = agent_harness.run_check(args)

        self.assertEqual(result, 1)
        self.assertIn("[FAIL] rc=3", output.getvalue())
        self.assertIn("captured standard output", output.getvalue())
        self.assertIn("captured standard error", output.getvalue())

    def test_agent_capabilities_accepts_json_for_cli_consistency(self):
        result = subprocess.run(
            [
                sys.executable,
                str(PROJECT_ROOT / "bin" / "agent-harness"),
                "agent",
                "capabilities",
                "--json",
            ],
            cwd=PROJECT_ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["ok"])

    def test_codex_inherits_client_defaults_and_accepts_explicit_model_ids(self):
        args = agent_harness.codex_exec_args
        route = agent_harness.resolve_codex_route
        for attempt in (0, 1):
            default = route("reviewer", "red", prior_attempts=attempt)
            self.assertEqual(default["attempt"], attempt + 1)
            self.assertEqual(args(Path("out"), "task", default), ["exec", "--output-last-message", "out", "task"])
        override = route("qa", "green", model="example/new-model", fast=True)
        flags = args(Path("out"), "task", override)
        self.assertIn("example/new-model", flags)
        self.assertIn("features.fast_mode=true", flags)
        self.assertIn('service_tier="fast"', flags)
        effort = args(Path("out"), "task", route("worker", "red", reasoning_effort="high"))
        self.assertNotIn("--model", effort)
        self.assertIn('model_reasoning_effort="high"', effort)
        with self.assertRaises(agent_harness.HarnessError):
            route("worker", "green", model="--help")
        with self.assertRaises(agent_harness.HarnessError):
            route("worker", "green", reasoning_effort="ultra")

    def test_agent_run_dry_run_records_codex_route_only_for_codex(self):
        runtime = self.root / "runtime"
        agent_harness.ensure_runtime_dirs(runtime)
        task = agent_harness.task_dir(runtime, "route-probe")
        task.mkdir()
        agent_harness.write_json(
            task / "task.json", {"risk": "green", "repo_path": str(self.root)}
        )

        base = {
            "runtime_root": str(runtime),
            "task_id": "route-probe",
            "role": "worker",
            "prompt": "route probe",
            "dry_run": True,
            "timeout": 30,
            "json": True,
            "codex_model": None,
            "codex_effort": None,
            "codex_fast": False,
        }
        with patch.object(agent_harness, "print_json"):
            self.assertEqual(
                agent_harness.agent_run(
                    argparse.Namespace(
                        **base, agent="codex", run_id="codex-route-probe"
                    )
                ),
                0,
            )
            self.assertEqual(
                agent_harness.agent_run(
                    argparse.Namespace(
                        **base, agent="claude", run_id="claude-route-probe"
                    )
                ),
                0,
            )

        codex_meta = agent_harness.load_json(
            task / "agent-runs" / "codex-route-probe" / "metadata.json", {}
        )
        self.assertEqual(codex_meta["route"]["reason"], "client-default")
        self.assertNotIn("--model", codex_meta["command"])
        self.assertNotIn("-c", codex_meta["command"])

        claude_meta = agent_harness.load_json(
            task / "agent-runs" / "claude-route-probe" / "metadata.json", {}
        )
        self.assertNotIn("route", claude_meta)
        self.assertNotIn("--model", claude_meta["command"])

    def test_agent_run_executes_in_the_task_worktree(self):
        runtime = self.root / "runtime"
        worktree = self.root / "task-worktree"
        worktree.mkdir()
        agent_harness.ensure_runtime_dirs(runtime)
        task = agent_harness.task_dir(runtime, "cwd-probe")
        task.mkdir()
        agent_harness.write_json(
            task / "task.json",
            {
                "risk": "green",
                "repo_path": str(self.root / "repo"),
                "worktree": str(worktree),
            },
        )
        args = argparse.Namespace(
            runtime_root=str(runtime),
            task_id="cwd-probe",
            agent="codex",
            role="researcher",
            run_id="cwd-probe",
            prompt="cwd probe",
            timeout=30,
            dry_run=False,
            json=True,
            codex_model=None,
            codex_effort=None,
            codex_fast=False,
        )
        completed = subprocess.CompletedProcess([], 0, "cwd ok\n", "")
        with (
            patch.object(agent_harness, "run_text", return_value=completed) as run,
            patch.object(agent_harness, "print_json"),
        ):
            self.assertEqual(agent_harness.agent_run(args), 0)
        self.assertEqual(run.call_args.kwargs["cwd"], worktree.resolve())

    def test_task_execution_cwd_ignores_empty_or_missing_worktree(self):
        repo = self.root / "repo"
        worktree = self.root / "worktree"
        repo.mkdir()
        worktree.mkdir()

        self.assertEqual(
            agent_harness.task_execution_cwd(
                {"repo_path": str(repo), "worktree": str(worktree)}
            ),
            worktree.resolve(),
        )
        for manifest in (
            {"repo_path": str(repo), "worktree": ""},
            {"repo_path": str(repo)},
        ):
            with self.subTest(manifest=manifest):
                self.assertEqual(
                    agent_harness.task_execution_cwd(manifest), repo.resolve()
                )

    def test_cursor_cli_restore_preserves_preexisting_empty_deny_list(self):
        runtime = self.root / "runtime"
        cli_config = self.root / ".cursor" / "cli-config.json"
        original = {"permissions": {"deny": []}, "unrelated": {"keep": True}}
        agent_harness.write_json(cli_config, original)

        agent_harness.merge_cursor_cli_permissions(runtime, cli_config)
        agent_harness.restore_cursor_cli_permissions(runtime)

        self.assertEqual(json.loads(cli_config.read_text()), original)

    def test_cursor_cli_restore_retains_rule_ownership_across_reinstall(self):
        runtime = self.root / "runtime"
        cli_config = self.root / ".cursor" / "cli-config.json"
        original = {
            "permissions": {"deny": ["Read(existing-rule)"]},
            "unrelated": {"keep": True},
        }
        agent_harness.write_json(cli_config, original)

        agent_harness.merge_cursor_cli_permissions(runtime, cli_config)
        agent_harness.merge_cursor_cli_permissions(runtime, cli_config)
        agent_harness.restore_cursor_cli_permissions(runtime)

        self.assertEqual(json.loads(cli_config.read_text()), original)

    def test_cursor_adapter_does_not_modify_cli_config(self):
        runtime = self.root / "runtime"
        cursor_home = self.root / ".cursor"
        cli_config = cursor_home / "cli-config.json"
        original = '{"permissions":{"allow":["Shell(ls)"],"deny":[]}}\n'
        cursor_home.mkdir()
        cli_config.write_text(original)

        with patch.object(agent_harness.Path, "home", return_value=self.root):
            result = agent_harness.install_cursor_adapters(
                runtime,
                {"workspace": "test", "mcp": {"name": "test-agent-harness"}},
                None,
                force=True,
            )

        self.assertEqual(cli_config.read_text(), original)
        self.assertEqual(result["cli_permissions"]["status"], "skipped")
        rule = cursor_home / "rules" / "agent-harness.mdc"
        self.assertTrue(rule.read_text().startswith("---\n"))
        self.assertEqual(result["user_rule"]["path"], str(rule))

    def test_cursor_hooks_migrate_to_single_pre_tool_policy_entry(self):
        runtime = self.root / "runtime"
        hooks_path = self.root / ".cursor" / "hooks.json"
        bridge = agent_harness.cursor_bridge_command(runtime)
        original_entry = {"command": "user-shell-hook", "matcher": "Shell"}
        agent_harness.write_json(
            hooks_path,
            {
                "version": 1,
                "hooks": {
                    "preToolUse": [original_entry],
                    "beforeShellExecution": [{"command": bridge}],
                    "beforeMCPExecution": [{"command": bridge}],
                },
            },
        )

        result = agent_harness.merge_cursor_hooks(runtime, hooks_path)
        hooks = json.loads(hooks_path.read_text())["hooks"]
        harness_entries = [
            (event, entry)
            for event, entries in hooks.items()
            for entry in entries
            if "cursor-bridge.py" in entry.get("command", "")
        ]

        self.assertEqual(result["events"], ["preToolUse"])
        self.assertEqual(hooks["preToolUse"][0], original_entry)
        self.assertEqual(harness_entries, [("preToolUse", {"command": bridge})])
        self.assertNotIn("beforeShellExecution", hooks)
        self.assertNotIn("beforeMCPExecution", hooks)

        agent_harness.restore_cursor_hooks(runtime)
        self.assertEqual(
            json.loads(hooks_path.read_text()),
            {"version": 1, "hooks": {"preToolUse": [original_entry]}},
        )


if __name__ == "__main__":
    unittest.main()
