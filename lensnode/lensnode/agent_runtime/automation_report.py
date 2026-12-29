"""Run the verified Engineering Report renderer for the ACP report profile."""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from langchain_core.tools import tool

from ..agent_tools import _RunSkillScriptArgs
from .deliverable import save_automation_output
from .report_people import normalize_report_people, report_account_mappings

SKILL = "engineering-report"
SCRIPT = "scripts/render_report.py"
FILENAME = "engineering-report.html"
_EXPORT_ARGS = ["--output", "{{SOURCELENS_DELIVERABLE_DIR}}/" + FILENAME]
_REPORT_NAME = re.compile(r"研发日报|\bengineering (?:daily report|report)\b", re.IGNORECASE)

# The renderer and both templates in the published Skill are one trusted bundle.
_ASSETS = {
    SCRIPT: "91a09b0a8feddf5af1cb1b6bb78f28ac294faad526998426d72e96585ed3e45c",
    "templates/report.html": "0010f1b8f52a6efef90713d697c55f2df30a1a4a0c0ea19414646a649633fcbf",
    "templates/person.html": "9b028870cb88fbc3b8713ba05ff8712511701a06dfd6c47b9520d80e6f1fb8c9",
}


def bound_report_skill(resources):
    """Find the materialized report Skill among the Run's bindings."""

    root = resources.root.resolve()
    skill_dir = root / "skills" / SKILL
    if any((root / path).resolve() == skill_dir for path in resources.skill_paths):
        return skill_dir
    return None


def requires_engineering_report(command, skill_dir):
    """Use the explicit report profile, or interpret a command sent by an older server."""

    if "engineering_report_required" in command:
        return command["engineering_report_required"] is True
    name = (command.get("automation_task_name") or "").strip()
    return bool(_REPORT_NAME.fullmatch(name) or (skill_dir and _REPORT_NAME.search(command.get("question") or "")))


def _copy_verified_assets(source, target):
    """Verify the exact bytes that will run from a private copy of the bundle."""

    for name, expected in _ASSETS.items():
        path = source / name
        if path.resolve() != path or not path.is_file():
            return False
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            return False
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
    return True


def build_automation_report_tool(resources, config, skill_dir, *, workspace_guide=""):
    """Use the existing Skill call contract with a fixed interpreter, entrypoint and output."""

    account_mappings = report_account_mappings(workspace_guide)

    @tool("run_skill_script", args_schema=_RunSkillScriptArgs)
    def render_engineering_report(skill: str, script: str, args: list[str] | None = None, stdin: str = "") -> dict:
        """Render engineering-report JSON from stdin. Each people entry requires identity with provider
        (github, gitlab, or jira) and the exact account from source evidence (not a display name or email).
        Use identity: null and a short name only when no source account is known. Keep different accounts
        separate in the input; the host applies confirmed aliases from the frozen workspace guide.
        """

        if (skill, script) != (SKILL, SCRIPT) or args not in (None, _EXPORT_ARGS):
            return {"ok": False, "error": "AUTOMATION_SKILL_SCRIPT_NOT_APPROVED"}
        try:
            data = stdin.encode("utf-8")
        except UnicodeEncodeError:
            return {"ok": False, "error": "INVALID_REPORT_INPUT", "message": "Supply UTF-8 report JSON."}
        if not data.strip() or len(data) > config.deliverable_max_bytes:
            return {"ok": False, "error": "INVALID_REPORT_INPUT", "message": "Supply nonempty report JSON in stdin."}

        try:
            with tempfile.TemporaryDirectory(prefix="report-render-", dir=resources.root) as directory:
                root = Path(directory)
                if not _copy_verified_assets(skill_dir, root):
                    return {"ok": False, "error": "UNVERIFIED_REPORT_BUNDLE"}
                try:
                    report = json.loads(data)
                    data = json.dumps(normalize_report_people(report, account_mappings), ensure_ascii=False).encode()
                except (json.JSONDecodeError, UnicodeError, RecursionError):
                    return {"ok": False, "error": "INVALID_REPORT_DATA", "message": "Supply valid report JSON."}
                except ValueError as exc:
                    return {"ok": False, "error": "INVALID_REPORT_DATA", "message": str(exc)}
                if len(data) > config.deliverable_max_bytes:
                    return {"ok": False, "error": "INVALID_REPORT_INPUT", "message": "Report input is too large."}
                output = root / FILENAME
                completed = subprocess.run(
                    [sys.executable, "-I", "-B", str(root / SCRIPT), "--output", str(output)],
                    cwd=root, env={}, input=data, capture_output=True, timeout=60, check=False,
                )
                if completed.returncode:
                    return {"ok": False, "error": "INVALID_REPORT_DATA", "message": "Check the Skill's JSON schema."}
                with output.open("rb") as rendered:
                    return save_automation_output(
                        resources, config, FILENAME, rendered.read(config.deliverable_max_bytes + 1),
                    )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "REPORT_RENDER_TIMEOUT"}
        except OSError:
            return {"ok": False, "error": "REPORT_RENDER_FAILED"}

    return render_engineering_report
