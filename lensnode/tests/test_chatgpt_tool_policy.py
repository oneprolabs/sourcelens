"""Enforce the ChatGPT allowlist on model-emitted tool calls."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from lensnode.agent_runtime.capabilities import CapabilityBoundaryMiddleware
from lensnode.agent_runtime.runtime import CHATGPT_READ_ONLY_TOOLS
from lensnode.agent_tools import build_agent_tools


def test_unadvertised_tool_is_blocked_before_execution():
    """Filtering the advertised schema must not be the only enforcement."""
    boundary = CapabilityBoundaryMiddleware(allowed_tools=CHATGPT_READ_ONLY_TOOLS)
    request = SimpleNamespace(tool=None, tool_call={"name": "execute", "id": "test-call"})
    sync_handler, async_handler = Mock(), AsyncMock()

    assert boundary.wrap_tool_call(request, sync_handler).status == "error"
    assert asyncio.run(boundary.awrap_tool_call(request, async_handler)).status == "error"
    sync_handler.assert_not_called()
    async_handler.assert_not_called()


def test_read_only_policy_exposes_scoped_source_retrieval(tmp_path):
    """The connector can read its selected source without reading a sibling."""
    selected = tmp_path / "selected"
    selected.mkdir()
    policy = selected / "policy.md"
    policy.write_text("Reviewed policy", encoding="utf-8")
    excluded = tmp_path / "excluded.md"
    excluded.write_text("Out of scope", encoding="utf-8")
    boundary = CapabilityBoundaryMiddleware(allowed_tools=CHATGPT_READ_ONLY_TOOLS)
    visible_tools = {
        tool.name: tool
        for tool in boundary._filter_tools(build_agent_tools({"target_dirs": [{"path": str(selected)}]}))
    }
    assert {"search_workspace", "find_files", "read_workspace_file"} <= visible_tools.keys()
    read = visible_tools["read_workspace_file"]
    assert "Reviewed policy" in read.invoke({"path": str(policy)})
    assert json.loads(read.invoke({"path": str(excluded)}))["error"] == "PATH_NOT_ALLOWED"
