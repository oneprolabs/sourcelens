"""Enforce the ChatGPT allowlist on model-emitted tool calls."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from lensnode.agent_runtime.capabilities import CapabilityBoundaryMiddleware
from lensnode.agent_runtime.runtime import CHATGPT_READ_ONLY_TOOLS, LensDeepAgentRuntime
from lensnode.agent_runtime.system_prompts import _system_prompt
from lensnode.consulted_sources import ConsultedSources


def test_unadvertised_tool_is_blocked_before_execution():
    """Filtering the advertised schema must not be the only enforcement."""
    boundary = CapabilityBoundaryMiddleware(allowed_tools=CHATGPT_READ_ONLY_TOOLS)
    request = SimpleNamespace(tool=None, tool_call={"name": "execute", "id": "test-call"})
    sync_handler, async_handler = Mock(), AsyncMock()

    assert boundary.wrap_tool_call(request, sync_handler).status == "error"
    assert asyncio.run(boundary.awrap_tool_call(request, async_handler)).status == "error"
    sync_handler.assert_not_called()
    async_handler.assert_not_called()


def test_general_chat_uses_scoped_source_tools_for_chatgpt(tmp_path):
    """General chat can cite a mounted source without reading a sibling."""
    selected = tmp_path / "datasources" / "selected"
    selected.mkdir(parents=True)
    policy = selected / "policy.md"
    policy.write_text("Reviewed policy", encoding="utf-8")
    excluded = tmp_path / "excluded.md"
    excluded.write_text("Out of scope", encoding="utf-8")
    mount = tmp_path / "session" / "sources" / "policies"
    mount.parent.mkdir(parents=True)
    mount.symlink_to(selected, target_is_directory=True)
    command = {
        "task": "general_chat",
        "chatgpt_read_only_v1": True,
        "target_dirs": [{"name": "policies", "path": str(mount)}],
    }
    sources = ConsultedSources(command)
    state = SimpleNamespace(
        command=command,
        runtime_mode=SimpleNamespace(general_chat=True),
        resources=None,
        emit_agent_event=None,
        consulted_sources=sources,
        decision_ranker=None,
    )
    boundary = CapabilityBoundaryMiddleware(allowed_tools=CHATGPT_READ_ONLY_TOOLS)
    visible_tools = {
        tool.name: tool
        for tool in boundary._filter_tools(LensDeepAgentRuntime(None)._build_runtime_tools(state))
    }
    assert visible_tools.keys() == {"search_workspace", "find_files", "read_workspace_file"}
    read = visible_tools["read_workspace_file"]
    assert "Reviewed policy" in read.invoke({"path": str(mount / policy.name)})
    assert json.loads(read.invoke({"path": str(excluded)}))["error"] == "PATH_NOT_ALLOWED"
    assert [citation["path"] for citation in sources.citations()] == ["policies/policy.md"]


def test_general_chat_prompt_guides_chatgpt_to_the_mounted_sources():
    """The model should get source instructions that match its available tools."""
    command = {"task": "general_chat"}
    website_prompt = _system_prompt({}, command)
    chatgpt_prompt = _system_prompt({}, {**command, "chatgpt_read_only_v1": True})

    assert "this mode is not a knowledge-base retrieval assistant" in website_prompt
    assert "this mode is not a knowledge-base retrieval assistant" not in chatgpt_prompt
    assert "read_workspace_file to verify it" in chatgpt_prompt
    assert "deliver the finished file" not in chatgpt_prompt


@pytest.mark.parametrize(
    ("classified_route", "evidence", "automation", "expected_route"),
    [
        ("direct_answer", "none", False, "direct_execute"),
        ("plan_execute", "tool_result", False, "plan_execute"),
        ("direct_answer", "none", True, "direct_execute"),
    ],
)
def test_read_only_routing_keeps_needed_tools(monkeypatch, classified_route, evidence, automation, expected_route):
    """Source access and file delivery both need a tool loop in read-only mode."""
    monkeypatch.setattr("lensnode.agent_runtime.runtime.checkpoint_enabled", lambda: False)
    decision_policy = Mock()
    decision_policy.select_route.return_value = {
        "route": classified_route,
        "required_capabilities": ["workspace"] if evidence == "tool_result" else [],
        "evidence_requirement": evidence,
    }
    state = SimpleNamespace(
        command={
            "task": "general_chat",
            "chatgpt_read_only_v1": True,
            "automation_deliverables_v1": automation,
            "target_dirs": [] if automation else [{"name": "handbook", "path": "/test/sources/handbook"}],
        },
        runtime_mode=SimpleNamespace(execution_gates=True, general_chat=True),
        question="What does the employee handbook say about vacations?",
        decision_policy=decision_policy,
        emit_agent_event=Mock(),
        emit_user_event=Mock(),
        new_span=Mock(),
        enter_span=Mock(),
        exit_span=Mock(),
        resume_state=None,
        checkpoint_ready=False,
        persist_execution_state=Mock(),
        runtime_evidence={},
        model=Mock(),
        tools=[],
        mcp_tools=[],
        resources=SimpleNamespace(context_skill_contents=[], skill_paths=[]),
    )

    assert LensDeepAgentRuntime(None)._route_runtime(state) is None
    assert state.command["runtime_route"] == expected_route
    assert state.evidence_requirement == evidence
    assert state.required_capabilities == (["workspace"] if evidence == "tool_result" else [])
    assert ("save_automation_file" in state.capability_middleware.allowed_tools) is automation
