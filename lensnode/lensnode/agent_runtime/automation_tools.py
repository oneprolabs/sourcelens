"""Shared read-only resource tools for unattended automations."""

import json
from pathlib import Path

from langchain_core.tools import tool

from ..plugins.runtime.tools.workspace_tools import SourceWorkspace
from ..tool_evidence import ToolEvidenceExtension
from .automation_report import (
    FILENAME as ENGINEERING_REPORT_FILENAME,
    bound_report_skill,
    build_automation_report_tool,
    requires_engineering_report,
)
from .deliverable import AUTOMATION_FILE_TOOL, build_automation_file_tool


def _skill_root(resources):
    """Return the Run scratch root when the resource state provides one."""

    root = getattr(resources, "root", None)
    return Path(root) if root is not None else None


def build_skill_tools(resources, command):
    """Expose bound Skill file reads and the optional workspace guide."""

    tools = []
    root = _skill_root(resources)
    if root is not None:
        skill_paths = list(getattr(resources, "skill_paths", ()) or ())
        skill_workspace = SourceWorkspace({
            "target_dirs": [
                {"name": Path(path).name, "path": str(root / path)} for path in skill_paths
            ],
        })

        @tool("read_skill_file")
        def read_skill_file(path: str, start_line: int = 1) -> str:
            """Read a bound Skill file, for example /skills/engineering-report/OUTPUT_FORMAT.md."""
            if path.startswith("/skills/"):
                path = path[len("/skills/"):]
            elif path.startswith("skills/"):
                path = path[len("skills/"):]
            return skill_workspace.call("read_source_file", json.dumps({"path": path, "start_line": start_line}))

        tools.append(read_skill_file)
    if command.get("workspace_guide"):
        @tool("read_workspace_guide")
        def read_workspace_guide() -> str:
            """Read the assistant's bound workspace guide and observation scope."""
            return str(command["workspace_guide"])

        tools.append(read_workspace_guide)
    return tools


def automation_delivery_requirements(resources, command):
    """Return the bound report Skill and the filename the Run must produce."""

    if _skill_root(resources) is None or not hasattr(resources, "skill_paths"):
        return None, None
    report_skill = bound_report_skill(resources)
    required_filename = (
        ENGINEERING_REPORT_FILENAME if requires_engineering_report(command, report_skill) else None
    )
    return report_skill, required_filename


def automation_artifact_tools(resources, config, command):
    """Build the output tools available to an automation Run."""

    if _skill_root(resources) is None:
        return []
    report_skill, required_filename = automation_delivery_requirements(resources, command)
    tools = [
        build_automation_file_tool(
            resources,
            config,
            reserved_filename=ENGINEERING_REPORT_FILENAME if report_skill else None,
            rendered_html_only=bool(required_filename),
        ),
    ]
    if report_skill:
        tools.append(
            build_automation_report_tool(
                resources, config, report_skill, workspace_guide=command.get("workspace_guide") or ""
            )
        )
    return tools


def build_automation_tools(resources, config, command):
    """Build every resource and delivery tool available to an automation Run."""

    return [*build_skill_tools(resources, command), *automation_artifact_tools(resources, config, command)]


def automation_helper_tools(extensions):
    """Keep only the tool evidence reader helper for automations."""

    if extensions is None:
        return ()
    return tuple(
        reader
        for extension in extensions.extensions
        if type(extension) is ToolEvidenceExtension
        for reader in extension.tools
    )


def automation_tool_names(command, resources, plugin_tools=(), extensions=None):
    """Return the tool names an automation Run is allowed to call."""

    names = {AUTOMATION_FILE_TOOL, "read_skill_file"}
    if command.get("workspace_guide"):
        names.add("read_workspace_guide")
    report_skill, _ = automation_delivery_requirements(resources, command)
    if report_skill:
        names.add("run_skill_script")
    names.update(tool.name for tool in plugin_tools or () if getattr(tool, "name", None))
    names.update(tool.name for tool in automation_helper_tools(extensions))
    return names
