"""Keep non-ACP automations on the same filtered tool and delivery contract as ACP."""

import shutil
from pathlib import Path
from types import SimpleNamespace

from langchain_core.tools import tool

from lensnode.agent_runtime.automation_tools import (
    automation_delivery_requirements,
    automation_helper_tools,
    automation_tool_names,
    build_automation_tools,
)
from lensnode.agent_runtime.capabilities import CapabilityBoundaryMiddleware
from lensnode.agent_runtime.deliverable import AutomaticDeliverables
from lensnode.agent_runtime.runtime import CHATGPT_READ_ONLY_TOOLS, LensDeepAgentRuntime, _read_only_tools
from lensnode.agent_runtime.system_prompts import _general_chat_system_prompt
from lensnode.consulted_sources import ConsultedSources
from lensnode.plugin_agent import AgentExtension, AgentExtensions
from lensnode.runtime_resources import RuntimeResources
from lensnode.tool_evidence import ToolEvidenceExtension

SKILL = Path(__file__).resolve().parents[2] / "skills" / "engineering-report"
REPORT_FILENAME = "engineering-report.html"


@tool
def approved_lookup() -> str:
    """Return authorized read-only data."""

    return "ok"


@tool
def unrelated_helper() -> str:
    """Return a helper that automations must not receive."""

    return "hidden"


class UnrelatedExtension(AgentExtension):
    tools = (unrelated_helper,)


def _resources(tmp_path, *, with_report=False):
    """Build a Run resource state with an optional bound report Skill."""

    skill_paths = []
    if with_report:
        skill = tmp_path / "skills" / SKILL.name
        shutil.copytree(SKILL, skill)
        skill_paths = [str(skill)]
    return RuntimeResources(
        root=tmp_path,
        skill_paths=skill_paths,
        context_skill_contents=["Bound Skill instructions."],
        skill_environments={},
        mcp_config_path=tmp_path / "mcp.json",
    )


def _evidence_extensions(tmp_path):
    """Build an evidence extension whose reader helper must survive."""

    evidence = ToolEvidenceExtension(SimpleNamespace(bound_tools=[], state_root=tmp_path / "evidence"))
    return AgentExtensions([UnrelatedExtension(), evidence])


def _runtime_state(tmp_path, command, resources):
    """Build the minimal runtime state needed to build read-only tools."""

    return SimpleNamespace(
        command=command,
        runtime_mode=SimpleNamespace(general_chat=True, execution_gates=False),
        resources=resources,
        emit_agent_event=None,
        consulted_sources=ConsultedSources(command),
        decision_ranker=None,
        persist_execution_state=lambda: None,
    )


def test_non_acp_automation_exposes_filtered_tools_and_prompt_guidance(tmp_path):
    """Automations receive skill, read-only plugin, evidence and delivery tools only."""

    resources = _resources(tmp_path, with_report=True)
    config = SimpleNamespace(workspace_path=str(tmp_path), deliverable_max_bytes=20000)
    command = {
        "task": "general_chat",
        "question": "Produce the report.",
        "chatgpt_read_only_v1": True,
        "automation_deliverables_v1": True,
        "automation_task_name": "研发日报",
        "automation_reference_time": "2026-12-21T09:00:00+08:00",
        "workspace_guide": "Bound guide text.",
        "target_dirs": [],
    }
    runtime = LensDeepAgentRuntime(config)
    state = _runtime_state(tmp_path, command, resources)
    extensions = _evidence_extensions(tmp_path)
    state.agent_extensions = extensions
    state.plugin_tools = [approved_lookup]
    tools = runtime._build_runtime_tools(state)
    tools.extend([approved_lookup, *automation_helper_tools(extensions)])

    allowed = _read_only_tools(state)
    assert allowed == CHATGPT_READ_ONLY_TOOLS | automation_tool_names(
        command, resources, [approved_lookup], extensions
    )
    boundary = CapabilityBoundaryMiddleware(allowed_tools=allowed)
    visible = {item.name: item for item in boundary._filter_tools(tools)}
    assert set(visible) == {
        "search_workspace", "find_files", "read_workspace_file",
        "read_skill_file", "read_workspace_guide", "save_automation_file",
        "run_skill_script", "approved_lookup", "read_tool_evidence",
    }
    assert set(visible).isdisjoint({
        "execute", "write_file", "edit_file", "append_file",
        "run_skill_transform", "call_skill_api", "unrelated_helper",
    })
    assert automation_helper_tools(extensions) == (
        next(tool for tool in extensions.tools if tool.name == "read_tool_evidence"),
    )
    assert "固定四段结构" in visible["read_skill_file"].invoke(
        {"path": "engineering-report/OUTPUT_FORMAT.md"}
    )
    assert visible["read_workspace_guide"].invoke({}) == "Bound guide text."

    report_skill, required = automation_delivery_requirements(resources, command)
    assert report_skill is not None
    assert required == REPORT_FILENAME
    collector = AutomaticDeliverables(command, resources, config, required_filename=required)
    issues = collector.collect()
    assert issues and REPORT_FILENAME in issues[0]["message"]
    save = visible["save_automation_file"]
    assert save.invoke({"filename": REPORT_FILENAME, "content": "<h1>Draft</h1>"})["ok"] is False
    assert save.invoke({"filename": "alternative.html", "content": "<h1>Draft</h1>"})["ok"] is False
    assert save.invoke({"filename": "notes.md", "content": "# Notes"})["ok"] is True
    renderer = visible["run_skill_script"]
    assert renderer.invoke({
        "skill": "engineering-report", "script": "scripts/other.py",
    })["error"] == "AUTOMATION_SKILL_SCRIPT_NOT_APPROVED"

    prompt = _general_chat_system_prompt(command, ["Bound Skill instructions."], workspace_guide="Bound guide.")
    assert "Bound Skill instructions." in prompt
    assert "unattended tenant automation" in prompt
    assert "2026-12-21T09:00:00+08:00" in prompt
    assert "run_skill_script" in prompt
    assert "save_automation_file" in prompt


def test_non_report_automation_has_no_script_tool_or_environment_secret(tmp_path):
    """Only the bound report Skill exposes the controlled renderer."""

    skill = tmp_path / "skills" / "quality-skill"
    (skill / "scripts").mkdir(parents=True)
    (skill / "SKILL.md").write_text("Quality guidance.")
    (skill / "scripts" / "tool.sh").write_text("#!/bin/sh\nprintf secret\n")
    resources = RuntimeResources(
        root=tmp_path,
        skill_paths=[str(skill)],
        context_skill_contents=[],
        skill_environments={"quality-skill": {"SECRET": "secret-value"}},
        mcp_config_path=tmp_path / "mcp.json",
    )
    config = SimpleNamespace(workspace_path=str(tmp_path), deliverable_max_bytes=20000)
    command = {
        "task": "general_chat",
        "chatgpt_read_only_v1": True,
        "automation_deliverables_v1": True,
        "target_dirs": [],
    }
    tools = build_automation_tools(resources, config, command)
    names = {item.name for item in tools}
    assert names == {"read_skill_file", "save_automation_file"}
    assert "run_skill_script" not in names
    assert "secret-value" not in str(tools)
    assert "run_skill_script" not in automation_tool_names(command, resources)
    assert "run_skill_script" not in _read_only_tools(_runtime_state(tmp_path, command, resources))
