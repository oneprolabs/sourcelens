"""Enforce the ChatGPT allowlist on model-emitted tool calls."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from lensnode.agent_runtime.capabilities import CapabilityBoundaryMiddleware
from lensnode.agent_runtime.runtime import CHATGPT_READ_ONLY_TOOLS, LensDeepAgentRuntime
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
