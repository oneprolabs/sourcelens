"""Collect and render the approved TestPlanIt daily report without an agent."""

import asyncio
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from ..runtime_resources import _download_skill_package, _safe_extract_zip
from ..tenant_storage import TenantPaths
from .deliverable import MAX_DELIVERABLE_FILES, AutomaticDeliverables

PACKAGE = "testplanit-quality-dashboard"
PACKAGE_HASH = "c16d79433f048ae3727b4e215af5e1d7f617417af026dd2bf563ea93bb23470e"
PACKAGE_TREE_HASH = "9d2913e89aab6014b6b2235e5afd09c6a686be3aa37ecdd0cbceec25bac03b05"
DASHBOARD = "00-testplanit-dashboard.html"
MANIFEST = "daily-report-manifest.json"
ORIGINS = {"TESTPLANIT_URL": "LENS_TESTPLANIT_AUTOMATION_ORIGIN", "JIRA_URL": "LENS_TESTPLANIT_JIRA_ORIGIN"}
SECRET_NAMES = ("TESTPLANIT_TOKEN", "JIRA_PWD", "GITHUB_TOKEN")
ENV_NAMES = (*ORIGINS, *SECRET_NAMES, "JIRA_NAME", "GITHUB_PROJECT", "QUALITY_PROJECT_MAP")
TIMEOUT_SECONDS = 150


class TestPlanItAutomationError(RuntimeError):
    """A stable failure code, independent of upstream or subprocess output."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _origin(value):
    """Accept only a configured HTTP(S) origin without credentials or a path."""

    if not value or value != value.strip() or any(ord(char) < 33 or char == "\\" for char in value):
        return None
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"https", "http"} or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
        ):
            return None
        return parsed.scheme, parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return None


def testplanit_automation_available():
    """Advertise support only when an operator has configured a trusted origin."""

    return _origin(os.environ.get(ORIGINS["TESTPLANIT_URL"])) is not None


def _package_tree_hash(data):
    """Hash exact names and contents; the API repacks the stored files as a ZIP."""

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 64 or sum(entry.file_size for entry in entries) > 2 * 1024 * 1024:
            raise TestPlanItAutomationError("AUTOMATION_TOOL_GRANT_REQUIRED")
        files = sorted(
            (entry.filename, hashlib.sha256(archive.read(entry)).hexdigest())
            for entry in entries if not entry.is_dir()
        )
    payload = json.dumps(files, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()


def _report_environment(values):
    """Keep application secrets and the node's environment out of the child."""

    env = {key: values[key] for key in ENV_NAMES if isinstance(values.get(key), str) and values[key]}
    if not env.get("TESTPLANIT_URL") or not env.get("TESTPLANIT_TOKEN"):
        raise TestPlanItAutomationError("AUTOMATION_TOOL_GRANT_REQUIRED")
    for name, setting in ORIGINS.items():
        if name in env:
            origin = _origin(env[name])
            if not origin or origin != _origin(os.environ.get(setting)):
                raise TestPlanItAutomationError("AUTOMATION_TOOL_GRANT_REQUIRED")
    if proxy := os.environ.get("LENS_TESTPLANIT_GITHUB_PROXY"):
        env["https_proxy"] = proxy
        env["no_proxy"] = ",".join(urlsplit(env[name]).hostname for name in ORIGINS if name in env)
    return env


def _report_files(directory, max_bytes, secrets):
    """Check the report set and remove private paths from its public index."""

    manifest_path = directory / MANIFEST
    paths = list(directory.iterdir())
    if len(paths) > MAX_DELIVERABLE_FILES or any(
        path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= max_bytes
        for path in paths
    ):
        raise TestPlanItAutomationError("AUTOMATION_NO_OUTPUT")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    reports = manifest["reports"]
    if not reports or manifest["reportCount"] != len(reports) or manifest["dashboard"] != DASHBOARD:
        raise TestPlanItAutomationError("AUTOMATION_NO_OUTPUT")
    names = []
    for report in reports:
        file = Path(report["file"])
        if file.parent != directory or file.suffix != ".html" or file.name == DASHBOARD:
            raise TestPlanItAutomationError("AUTOMATION_NO_OUTPUT")
        names.append(file.name)
        report["file"] = file.name
    if len(set(names)) != len(names) or {path.name for path in paths} != {DASHBOARD, MANIFEST, *names}:
        raise TestPlanItAutomationError("AUTOMATION_NO_OUTPUT")
    manifest.pop("factsDir", None)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if any(secret in path.read_bytes() for path in paths for secret in secrets):
        raise TestPlanItAutomationError("AUTOMATION_TESTPLANIT_FAILED")
    if all("latestRun" in report["dataGaps"] for report in reports):
        raise TestPlanItAutomationError("AUTOMATION_TESTPLANIT_FAILED")
    return manifest


def _collect_report(config, command, cancel_event, on_activity, emit_progress):
    """Verify exact bytes, invoke the fixed entry point, and stage its output."""

    skills = command.get("loaded_skills") or []
    if (
        command.get("chatgpt_read_only_v1") is not True or command.get("automation_deliverables_v1") is not True
        or not command.get("tenant_uuid") or not command.get("admission_id") or command.get("resume")
        or command.get("use_acp") or command.get("loaded_plugins") or command.get("loaded_mcps") or len(skills) != 1
        or skills[0].get("skill_package_name") != PACKAGE or skills[0].get("package_hash") != PACKAGE_HASH
    ):
        raise TestPlanItAutomationError("AUTOMATION_TOOL_GRANT_REQUIRED")
    try:
        env = _report_environment(skills[0].get("environment") or {})
        scheduled = datetime.fromisoformat(command["automation_reference_time"])
        offset = scheduled.strftime("%z")
        if not offset or scheduled.date() != datetime.now(scheduled.tzinfo).date():
            raise TestPlanItAutomationError("AUTOMATION_TESTPLANIT_FAILED")
        offset = offset[:3] + ":" + offset[3:]
        data = _download_skill_package(config, skills[0])
        if cancel_event.is_set():
            raise TestPlanItAutomationError("AUTOMATION_TESTPLANIT_FAILED")
        if _package_tree_hash(data) != PACKAGE_TREE_HASH:
            raise TestPlanItAutomationError("AUTOMATION_TOOL_GRANT_REQUIRED")
        root_dir = TenantPaths.for_config(config).runtime
        root_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="testplanit-automation-", dir=root_dir) as temp:
            root = Path(temp)
            bundle = root / "bundle"
            output = root / "deliverables"
            _safe_extract_zip(data, bundle)
            emit_progress("正在从已授权的 TestPlanIt 和问题源读取日报数据。")
            with subprocess.Popen(
                [
                    sys.executable, "-I", "-B", str(bundle / "scripts/generate_daily_reports.py"),
                    "--timezone", offset, "--output-dir", str(output), "--facts-dir", str(root / "facts"),
                ],
                cwd=bundle, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            ) as process:
                deadline = time.monotonic() + TIMEOUT_SECONDS
                while process.poll() is None:
                    if cancel_event.wait(0.25) or time.monotonic() >= deadline:
                        process.kill()
                        raise TestPlanItAutomationError("AUTOMATION_TESTPLANIT_FAILED")
                    on_activity()
                if process.returncode or cancel_event.is_set():
                    raise TestPlanItAutomationError("AUTOMATION_TESTPLANIT_FAILED")
            secrets = [env[name].encode() for name in SECRET_NAMES if name in env]
            manifest = _report_files(output, config.deliverable_max_bytes, secrets)
            emit_progress("已生成看板和项目明细，正在保存报告附件。")
            collector = AutomaticDeliverables(command, SimpleNamespace(root=root), config, required_filename=DASHBOARD)
            if collector.collect() or cancel_event.is_set():
                command["_deliverables"].clear()
                raise TestPlanItAutomationError("AUTOMATION_NO_OUTPUT")
    except TestPlanItAutomationError:
        raise
    except Exception:
        raise TestPlanItAutomationError("AUTOMATION_TESTPLANIT_FAILED") from None

    gaps = sum(bool(report["dataGaps"]) for report in manifest["reports"])
    coverage = f"其中 {gaps} 个项目有数据缺口，详见看板。" if gaps else "没有采集缺口。"
    return {
        "answer": f"测试质量看板：请点首个附件的「预览」。已生成 {manifest['reportCount']} 个项目的明细。{coverage}",
        "status": "done",
    }


async def answer_testplanit_automation(command, config, *, cancel_event, on_activity, emit_progress, **_):
    """Use the standard Run lifecycle without giving an agent access to this task."""

    loop = asyncio.get_running_loop()
    return await asyncio.to_thread(
        _collect_report, config, command, cancel_event,
        lambda: loop.call_soon_threadsafe(on_activity),
        lambda message: loop.call_soon_threadsafe(emit_progress, message),
    )
