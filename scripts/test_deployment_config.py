"""Render deployment configurations using sample data, without starting services."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lensnode"))

from lensnode.config import load_config


class DeploymentConfigTests(unittest.TestCase):
    """Exercise Compose interpolation, env_file precedence, and runtime derivation."""

    def render(self, filename, extra=""):
        """Use a temporary config home so real credentials never enter the test."""

        with tempfile.TemporaryDirectory() as directory:
            config_home = Path(directory)
            sample = (ROOT / "env.sample").read_text() + "\n" + extra
            for name in (".env", ".env.dev"):
                (config_home / name).write_text(sample)
            result = subprocess.run(
                [
                    "docker", "compose", "--project-directory", directory,
                    "--env-file", str(config_home / ".env"),
                    "-f", str(ROOT / filename), "--profile", "*", "config", "--format", "json",
                ],
                cwd=directory,
                env={"PATH": os.environ["PATH"], "HOME": os.environ["HOME"]},
                capture_output=True,
                text=True,
                check=True,
            )
            return json.loads(result.stdout)

    def test_root_stacks_derive_addresses_and_keep_deployment_defaults(self):
        cases = (
            ("docker-compose.yml", "http://nginx:80", "sourcelens-api-blue", 240, "sourcelens"),
            ("docker-compose.standalone.yml", "http://backend-api:8000", "backend-api", 240, "sourcelens"),
            ("docker-compose.dev.yml", "http://backend-api:8000", "backend-api", 600, "sourcelens-dev"),
        )
        legacy = "\n".join(
            f"LENSNODE_{name}=https://retired.example.test/obsolete"
            for name in ("CONTROL_WS_URL", "AI_GATEWAY_URL", "DELIVERABLE_UPLOAD_URL", "DELEGATION_BASE_URL")
        )
        for filename, base, api, timeout, project in cases:
            for extra in ("", legacy):
                with self.subTest(filename=filename, legacy=bool(extra)):
                    rendered = self.render(filename, extra)
                    services = rendered["services"]
                    environment = services["lensnode"]["environment"]
                    with patch.dict(os.environ, environment, clear=True):
                        config = load_config()
                    self.assertEqual(rendered["name"], project)
                    self.assertEqual(config.control_ws_url, base.replace("http://", "ws://") + "/ws/lens/lensnodes/")
                    self.assertEqual(config.ai_gateway_url, base + "/api/lens/lensnode/ai-gateway/")
                    self.assertEqual(config.deliverable_upload_url, base + "/api/lens/lensnode/deliverables/")
                    self.assertEqual(config.delegation_base_url, base + "/api/lens/lensnode/runs")
                    self.assertEqual(config.max_concurrent_runs, 8)
                    self.assertEqual(config.request_timeout_s, timeout)
                    self.assertEqual(config.planning_reasoning_effort, "medium")
                    self.assertEqual(
                        services["backend-worker"]["environment"]["LENSNODE_AI_GATEWAY_URL"], config.ai_gateway_url
                    )
                    self.assertEqual(services[api]["environment"]["LENSNODE_TOKEN"], config.token)
                    self.assertEqual(services["backend-worker"]["environment"]["LENSNODE_TOKEN"], config.token)
                    self.assertEqual(services[api]["environment"]["LENSNODE_AI_GATEWAY_URL"], config.ai_gateway_url)
                    if filename != "docker-compose.dev.yml":
                        self.assertEqual(services["lensnode"]["stop_grace_period"], "4m30s")
                        self.assertLess(config.drain_timeout_s, 270)

    def test_existing_tuning_is_read_from_env_file(self):
        for filename in ("docker-compose.yml", "docker-compose.standalone.yml", "docker-compose.dev.yml"):
            with self.subTest(filename=filename):
                rendered = self.render(
                    filename,
                    "LENSNODE_MCP_TOOL_TIMEOUT_S=91\nLENSNODE_PLANNING_REASONING_EFFORT=none\n"
                    "LENSNODE_REQUEST_TIMEOUT_S=333\nLENSNODE_MAX_CONCURRENT_RUNS=5\n",
                )
                with patch.dict(os.environ, rendered["services"]["lensnode"]["environment"], clear=True):
                    config = load_config()
                self.assertEqual(config.mcp_tool_timeout_s, 91)
                self.assertEqual(config.planning_reasoning_effort, "none")
                self.assertEqual(config.request_timeout_s, 333)
                self.assertEqual(config.max_concurrent_runs, 5)

    def test_remote_worker_uses_base_url_for_every_endpoint(self):
        rendered = self.render("lensnode/docker-compose.yml", "LENSNODE_SERVER_URL=https://remote.example.test\n")
        with patch.dict(os.environ, rendered["services"]["lensnode"]["environment"], clear=True):
            config = load_config()
        self.assertEqual(config.control_ws_url, "wss://remote.example.test/ws/lens/lensnodes/")
        self.assertEqual(config.deliverable_upload_url, "https://remote.example.test/api/lens/lensnode/deliverables/")
        self.assertEqual(config.delegation_base_url, "https://remote.example.test/api/lens/lensnode/runs")

    def test_remote_worker_keeps_legacy_endpoint_overrides(self):
        rendered = self.render(
            "lensnode/docker-compose.yml",
            "LENSNODE_CONTROL_WS_URL=wss://legacy.example.test/ws\n"
            "LENSNODE_AI_GATEWAY_URL=https://legacy.example.test/ai\n",
        )
        with patch.dict(os.environ, rendered["services"]["lensnode"]["environment"], clear=True):
            config = load_config()
        self.assertEqual(config.control_ws_url, "wss://legacy.example.test/ws")
        self.assertEqual(config.ai_gateway_url, "https://legacy.example.test/ai")

    def test_production_stacks_disable_dev_mode_and_source_mounts(self):
        source_mount_suffixes = ("/backend", "/plugins", "/lensnode/lensnode", "/frontend")
        source_mount_targets = ("/opt/backend", "/opt/plugins", "/opt/lensnode/lensnode", "/worktree-entrypoint.sh")

        def dev_settings(rendered):
            dev_args = []
            dev_env = []
            source_mounts = []
            for name, service in rendered["services"].items():
                build = service.get("build") or {}
                args = build.get("args") or {}
                if "DEV_MODE" in args:
                    dev_args.append((name, args["DEV_MODE"]))
                environment = service.get("environment") or {}
                if "DEV_MODE" in environment:
                    dev_env.append((name, environment["DEV_MODE"]))
                for volume in service.get("volumes") or []:
                    if not isinstance(volume, dict) or volume.get("type") != "bind":
                        continue
                    source = str(volume.get("source") or "").rstrip("/")
                    target = str(volume.get("target") or "")
                    if target.startswith("/app/") or target in source_mount_targets:
                        source_mounts.append((name, source, target))
                    elif source.endswith(source_mount_suffixes):
                        source_mounts.append((name, source, target))
            return dev_args, dev_env, source_mounts

        dev_args, dev_env, dev_mounts = dev_settings(self.render("docker-compose.dev.yml"))
        self.assertTrue(dev_args or dev_env, "development stack should keep DEV_MODE enabled")
        self.assertTrue(dev_mounts, "development stack should keep source bind-mounts")

        for filename in ("docker-compose.yml", "docker-compose.standalone.yml"):
            with self.subTest(filename=filename):
                args, env, mounts = dev_settings(self.render(filename))
                self.assertEqual(args, [], f"{filename} must not pass DEV_MODE build args")
                self.assertEqual(env, [], f"{filename} must not set DEV_MODE environment")
                self.assertEqual(mounts, [], f"{filename} must not mount source code or plugins")

    def test_blue_green_stack_uses_directory_upstream_mount_and_no_cross_color_dependencies(self):
        rendered = self.render("docker-compose.yml")
        services = rendered["services"]
        colored = {
            "sourcelens-api-blue",
            "sourcelens-api-green",
            "sourcelens-ui-blue",
            "sourcelens-ui-green",
        }
        self.assertTrue(colored.issubset(services))
        for name, service in services.items():
            dependencies = set((service.get("depends_on") or {}).keys())
            with self.subTest(service=name):
                self.assertFalse(dependencies & colored, f"{name} must not depend on a blue/green service")
        self.assertEqual(list((services["nginx"].get("depends_on") or {}).keys()), [])

        upstream_mounts = []
        for volume in services["nginx"].get("volumes") or []:
            if not isinstance(volume, dict):
                continue
            target = str(volume.get("target") or "")
            source = str(volume.get("source") or "").rstrip("/")
            if target.startswith("/etc/nginx/conf.d"):
                upstream_mounts.append((source, target))
            if "/docker/nginx/conf.d/" in source and target.endswith(".conf"):
                self.fail(f"nginx must mount the conf.d directory, not one file: {source} -> {target}")
        self.assertEqual(len(upstream_mounts), 1, upstream_mounts)
        source, target = upstream_mounts[0]
        self.assertTrue(source.endswith("/docker/nginx/conf.d"), source)
        self.assertEqual(target, "/etc/nginx/conf.d")

    def test_runtime_state_files_are_ignored_and_not_tracked(self):
        template = ROOT / "docker/nginx/upstream.conf.default"
        self.assertTrue(template.is_file())
        for path in (".active_color", ".rollback_version", "docker/nginx/conf.d/upstream.conf"):
            with self.subTest(path=path):
                ignored = subprocess.run(
                    ["git", "-C", str(ROOT), "check-ignore", "-q", "--", path],
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(ignored.returncode, 0, f"{path} must be ignored by git")
                tracked = subprocess.run(
                    ["git", "-C", str(ROOT), "ls-files", "--", path],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                self.assertEqual(tracked.stdout.strip(), "", f"{path} must not be tracked")


if __name__ == "__main__":
    unittest.main()
