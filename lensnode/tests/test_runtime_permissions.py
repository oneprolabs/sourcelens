"""Verify the shared Run permission policy across native and ACP adapters."""

import json
import threading
from types import SimpleNamespace

import pytest
from langchain_core.tools import tool

from lensnode.agent_runtime.runtime import _read_only_tools
from lensnode.agent_runtime.capabilities import CapabilityBoundaryMiddleware
from lensnode.agent_runtime.runtime import CHATGPT_READ_ONLY_TOOLS
from lensnode.consulted_sources import ConsultedSources
from lensnode.plugin_agent import AgentExtensions
from lensnode.plugins.runtime.codex.adapter import CodexACPAdapter
from lensnode.plugins.runtime.codex.env import codex_env
from lensnode.plugins.runtime.codex.runtime import complete_with_sources, prepare_acp_tools
from lensnode.plugins.runtime.codex.subscription import subscription_env
from lensnode.plugins.runtime.permissions import (
    AUTOMATION,
    EXTERNAL_READ_ONLY,
    INTERACTIVE,
    RuntimePermissionPolicy,
    codex_permission_config,
    permission_policy_for_mode,
    runtime_permission_policy,
)
from lensnode.plugins.runtime.tools.workspace_tools import SourceWorkspace
from lensnode.runtime_resources import RuntimeResources

ALLOW_OPTIONS = {"options": [{"kind": "allow_once", "optionId": "allow"}]}


def _resources(root, *, skill_paths=()):
    return RuntimeResources(
        root=root, skill_paths=list(skill_paths), context_skill_contents=[],
        skill_environments={}, mcp_config_path=root / "mcp.json",
    )


def test_canonical_permission_modes_resolve_to_explicit_policies():
    """Profiles, automation, external access and subscription select fixed flag sets."""

    interactive = runtime_permission_policy({"agent_runtime": {"profile": INTERACTIVE}})
    evaluation = runtime_permission_policy({"agent_runtime": {"profile": "evaluation"}})
    automation = runtime_permission_policy({"automation_deliverables_v1": True})
    external = runtime_permission_policy({"chatgpt_read_only_v1": True})
    subscription = runtime_permission_policy({
        "agent_runtime": {"profile": EXTERNAL_READ_ONLY, "model_mode": "instance_managed"},
        "automation_deliverables_v1": True,
    })

    assert interactive.mode == INTERACTIVE and interactive.full_access
    assert evaluation.mode == "evaluation" and evaluation.full_access
    assert interactive.allows_host_tool("execute") is True
    assert automation.mode == AUTOMATION
    assert external.mode == EXTERNAL_READ_ONLY
    assert subscription.mode == "subscription"

    for policy in (automation, external):
        assert policy.allow_shell is False
        assert policy.allow_write is False
        assert policy.allow_subagents is False
        assert policy.allow_network is False
        assert policy.allow_permission_requests is False
        assert policy.full_access is False
        assert policy.allows_host_tool("search_workspace") is True
        assert policy.allows_source_tool("read_source_file") is True
        assert policy.allows_native_tool("write_file") is False

    assert automation.allows_host_tool("read_skill_file") is True
    assert automation.allows_host_tool("save_automation_file") is True
    assert automation.allows_host_tool("approved_lookup", plugin=True) is True
    assert automation.allows_host_tool("read_tool_evidence") is True
    assert automation.allows_host_tool("append_file") is False
    assert automation.allows_host_tool("call_skill_api") is False
    assert automation.allows_host_tool("git_log") is False
    assert automation.allows_host_tool("tool_search") is False
    assert automation.allows_host_tool("decision_score") is False

    assert external.allows_host_tool("read_skill_file") is False
    assert external.allows_host_tool("save_automation_file") is False
    assert external.allows_host_tool("approved_lookup", plugin=True) is False
    assert external.allows_host_tool("read_tool_evidence") is False

    assert subscription.allow_host_tools is False
    assert subscription.allowed_categories == frozenset()
    assert subscription.allows_host_tool("search_workspace") is False
    assert subscription.allows_source_tool("read_source_file") is False
    assert subscription.allows_native_tool("read_file") is False


def test_permission_policy_validates_mode_and_answers_acp_requests():
    """ACP approvals are only granted when the policy allows permission requests."""

    with pytest.raises(ValueError, match="Unsupported runtime permission mode"):
        RuntimePermissionPolicy("unknown", True, True, True, True, True)

    full = permission_policy_for_mode(INTERACTIVE)
    automation = permission_policy_for_mode(AUTOMATION)
    assert full.permission_response(ALLOW_OPTIONS) == {
        "outcome": {"outcome": "selected", "optionId": "allow"},
    }
    assert automation.permission_response(ALLOW_OPTIONS) == {
        "outcome": {"outcome": "cancelled"},
    }
    assert full.permission_response({}) == {"outcome": {"outcome": "cancelled"}}


def test_codex_permission_config_drives_environment_and_adapter(tmp_path):
    """Codex environment flags, subscription isolation, and ACP approvals share one policy."""

    automation = permission_policy_for_mode(AUTOMATION)
    restricted = codex_permission_config(automation)
    assert restricted["initial_agent_mode"] == "read-only"
    assert restricted["config"]["web_search"] == "disabled"
    assert restricted["config"]["sandbox_mode"] == "read-only"
    assert restricted["config"]["approval_policy"] == "never"
    assert restricted["config"]["features"] == {
        "shell_tool": False,
        "unified_exec": False,
        "multi_agent": False,
        "apps": False,
        "skill_mcp_dependency_install": False,
    }

    full = codex_env({}, "http://bridge", "key", "model")
    assert full["INITIAL_AGENT_MODE"] == "agent-full-access"
    full_config = json.loads(full["CODEX_CONFIG"])
    assert full_config["web_search"] == "live"
    assert "sandbox_mode" not in full_config
    assert "approval_policy" not in full_config

    restricted_env = codex_env({}, "http://bridge", "key", "model", permission_policy=automation)
    assert restricted_env["INITIAL_AGENT_MODE"] == "read-only"
    restricted_config = json.loads(restricted_env["CODEX_CONFIG"])
    assert restricted_config["web_search"] == "disabled"
    assert restricted_config["sandbox_mode"] == "read-only"
    assert restricted_config["features"]["shell_tool"] is False

    subscription = subscription_env(tmp_path, tmp_path)
    assert subscription["INITIAL_AGENT_MODE"] == "read-only"
    subscription_config = json.loads(subscription["CODEX_CONFIG"])
    assert subscription_config["approval_policy"] == "never"
    assert subscription_config["sandbox_mode"] == "read-only"
    assert subscription_config["web_search"] == "disabled"
    assert subscription_config["features"] == restricted["config"]["features"]

    assert CodexACPAdapter(permission_policy=automation).permission_response(ALLOW_OPTIONS) == {
        "outcome": {"outcome": "cancelled"},
    }
    assert CodexACPAdapter(permission_policy=permission_policy_for_mode(INTERACTIVE)).permission_response(
        ALLOW_OPTIONS
    ) == {"outcome": {"outcome": "selected", "optionId": "allow"}}
    assert CodexACPAdapter(require_auth=True).permission_response(ALLOW_OPTIONS) == {
        "outcome": {"outcome": "cancelled"},
    }


def test_restricted_native_and_acp_automation_share_the_same_tool_boundary(tmp_path):
    """Native and ACP candidates both hide general tools and keep automation tools."""

    @tool
    def approved_lookup() -> str:
        """Return authorized read-only data."""
        return "ok"

    approved_lookup.metadata = {"capability_family": "plugin"}
    resources = _resources(tmp_path)
    command = {
        "task": "general_chat", "question": "Produce the report.",
        "chatgpt_read_only_v1": True, "automation_deliverables_v1": True,
        "workspace_guide": "Bound guide text.", "target_dirs": [],
    }
    state = SimpleNamespace(
        command=command,
        runtime_mode=SimpleNamespace(general_chat=True, execution_gates=False),
        resources=resources,
        emit_agent_event=None,
        consulted_sources=ConsultedSources(command),
        decision_ranker=None,
        persist_execution_state=lambda: None,
        plugin_tools=[approved_lookup],
        agent_extensions=AgentExtensions(),
    )
    native_allowed = _read_only_tools(state)
    native_boundary = CapabilityBoundaryMiddleware(allowed_tools=native_allowed)
    native_visible = {item.name for item in native_boundary._filter_tools([approved_lookup])}
    assert "approved_lookup" in native_visible

    acp_tools, _, _ = prepare_acp_tools(
        command, resources, SimpleNamespace(), None, None, lambda *_args: None,
        extensions=AgentExtensions(), plugin_tools=[approved_lookup],
    )
    acp_names = {item.name for item in acp_tools}

    expected = {
        "search_workspace", "find_files", "read_workspace_file", "read_skill_file",
        "read_workspace_guide", "save_automation_file", "run_skill_script", "approved_lookup",
    }
    assert acp_names == expected
    assert {"append_file", "call_skill_api", "run_skill_transform", "git_log"}.isdisjoint(acp_names)
    assert {"append_file", "call_skill_api", "run_skill_transform", "git_log"}.isdisjoint(native_allowed)
    assert {"save_automation_file", "read_skill_file"} <= native_allowed

    external_tools, _, _ = prepare_acp_tools(
        {"chatgpt_read_only_v1": True}, resources, SimpleNamespace(), None, None, lambda *_args: None,
        extensions=AgentExtensions(), plugin_tools=[approved_lookup],
    )
    assert {item.name for item in external_tools} == {
        "search_workspace", "find_files", "read_workspace_file",
    }
    assert CHATGPT_READ_ONLY_TOOLS >= {"search_workspace", "find_files", "read_workspace_file"}


def test_complete_with_sources_applies_policy_to_native_and_host_tools(tmp_path):
    """ACP bridge forwards only allowed native tools and rejects hidden host calls."""

    @tool
    def approved_lookup() -> str:
        """Return authorized read-only data."""
        return "ok"

    approved_lookup.metadata = {"capability_family": "plugin"}

    @tool
    def unrelated_helper() -> str:
        """Return an unauthorized helper result."""
        return "hidden"

    automation = permission_policy_for_mode(AUTOMATION)
    requests = []

    def model(request):
        requests.append(request)
        if len(requests) == 1:
            offered = {entry["function"]["name"] for entry in request["tools"]}
            assert {"list_source_files", "read_source_file", "approved_lookup"} <= offered
            assert "unrelated_helper" not in offered
            assert "write_file" not in offered
            assert "read_file" in offered
            return {"message": {"tool_calls": [
                {"id": "hidden", "function": {"name": "unrelated_helper", "arguments": "{}"}},
                {"id": "shell", "function": {"name": "execute", "arguments": "{}"}},
            ]}}
        assert json.loads(request["messages"][-1]["content"])["error"] == "TOOL_NOT_AVAILABLE"
        assert json.loads(request["messages"][-2]["content"])["error"] == "TOOL_NOT_AVAILABLE"
        return {"message": {"content": "Completed."}}

    payload = {
        "messages": [],
        "tools": [
            {"type": "function", "function": {"name": "read_file", "parameters": {}}},
            {"type": "function", "function": {"name": "write_todos", "parameters": {}}},
            {"type": "function", "function": {"name": "write_file", "parameters": {}}},
            {"type": "function", "function": {"name": "execute", "parameters": {}}},
        ],
    }
    result = complete_with_sources(
        payload, model, SourceWorkspace({"target_dirs": []}), threading.Event(), {},
        max_turns=2, max_tools=4, notify=lambda *_args, **_kwargs: None,
        additional_tools=[approved_lookup, unrelated_helper],
        recover_unavailable_tools=True,
        permission_policy=automation,
    )
    assert result["message"]["content"] == "Completed."

    requests.clear()

    def native_model(request):
        requests.append(request)
        if len(requests) == 1:
            offered = {entry["function"]["name"] for entry in request["tools"]}
            assert "write_todos" in offered
            assert "execute" not in offered
            return {"message": {"tool_calls": [
                {"id": "plan", "function": {"name": "write_todos", "arguments": "{}"}},
            ]}}
        return {"message": {"content": "Native result."}}

    reply = complete_with_sources(
        payload, native_model, SourceWorkspace({"target_dirs": []}), threading.Event(), {},
        max_turns=2, max_tools=2, notify=lambda *_args, **_kwargs: None,
        additional_tools=[], recover_unavailable_tools=False,
        permission_policy=automation,
    )
    assert reply["message"]["tool_calls"][0]["function"]["name"] == "write_todos"

    subscription_requests = []

    def subscription_model(request):
        subscription_requests.append(request)
        assert "tools" not in request
        return {"message": {"content": "No tools."}}

    complete_with_sources(
        payload, subscription_model, SourceWorkspace({"target_dirs": []}), threading.Event(), {},
        max_turns=1, max_tools=2, notify=lambda *_args, **_kwargs: None,
        additional_tools=[approved_lookup], recover_unavailable_tools=False,
        permission_policy=permission_policy_for_mode("subscription"),
    )
    assert len(subscription_requests) == 1
