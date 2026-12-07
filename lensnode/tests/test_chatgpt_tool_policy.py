"""Enforce the ChatGPT allowlist on model-emitted tool calls."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from lensnode.agent_runtime.capabilities import CapabilityBoundaryMiddleware


def test_unadvertised_tool_is_blocked_before_execution():
    """Filtering the advertised schema must not be the only enforcement."""
    boundary = CapabilityBoundaryMiddleware(allowed_tools={"ls", "read_file", "glob", "grep", "write_todos"})
    request = SimpleNamespace(tool=None, tool_call={"name": "execute", "id": "test-call"})
    sync_handler, async_handler = Mock(), AsyncMock()

    assert boundary.wrap_tool_call(request, sync_handler).status == "error"
    assert asyncio.run(boundary.awrap_tool_call(request, async_handler)).status == "error"
    sync_handler.assert_not_called()
    async_handler.assert_not_called()
