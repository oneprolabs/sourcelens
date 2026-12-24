"""Verify ACP session updates are translated into bounded trajectory progress."""

from lensnode.plugins.runtime.acp.updates import ACPSessionUpdates


def test_acp_session_updates_translate_tools_without_private_payloads():
    now = [10.0]
    events = []
    updates = ACPSessionUpdates(
        lambda step, **detail: events.append((step, detail)), clock=lambda: now[0],
    )

    updates.handle({
        "sessionUpdate": "tool_call",
        "toolCallId": "call-1",
        "title": "cat /private/PRIVATE_FILE token=sk-live-secret",
        "kind": "execute",
        "status": "in_progress",
        "rawInput": {"command": "cat /private/PRIVATE_FILE token=sk-live-secret"},
        "rawOutput": {"stdout": "PRIVATE_OUTPUT"},
        "content": [{"type": "text", "text": "PRIVATE_CONTENT"}],
    })
    updates.handle({"sessionUpdate": "tool_call_update", "toolCallId": "call-1", "status": "in_progress"})
    now[0] = 10.25
    updates.handle({
        "sessionUpdate": "tool_call_update",
        "toolCallId": "call-1",
        "status": "completed",
        "rawOutput": {"stdout": "PRIVATE_OUTPUT"},
    })
    updates.handle({"sessionUpdate": "tool_call_update", "toolCallId": "call-1", "status": "failed"})
    updates.handle({
        "sessionUpdate": "tool_call",
        "toolCallId": "call-2",
        "kind": "edit",
        "title": "Editing files",
        "status": "completed",
        "rawInput": {"input": "PRIVATE_DIFF"},
    })
    updates.handle({"sessionUpdate": "tool_call_update", "toolCallId": "call-3", "status": "declined"})
    updates.handle({"sessionUpdate": "tool_call_update", "toolCallId": "call-4", "_meta": {"stdout": "PRIVATE_META"}})

    assert events == [
        ("tool.started", {"call_id": "call-1", "name": "execute", "kind": "execute"}),
        ("tool.completed", {
            "call_id": "call-1", "name": "execute", "duration_ms": 250, "status": "completed",
        }),
        ("tool.started", {"call_id": "call-2", "name": "edit", "kind": "edit"}),
        ("tool.completed", {
            "call_id": "call-2", "name": "edit", "duration_ms": 0, "status": "completed",
        }),
        ("tool.started", {"call_id": "call-3", "name": "tool"}),
        ("tool.failed", {
            "call_id": "call-3", "name": "tool", "duration_ms": 0, "status": "declined",
        }),
    ]
    assert all(
        secret not in repr(events)
        for secret in ("PRIVATE", "/private", "sk-live-secret", "token=")
    )


def test_acp_session_updates_translate_plan_usage_compaction_and_close_open_tools():
    now = [5.0]
    events = []
    updates = ACPSessionUpdates(
        lambda step, **detail: events.append((step, detail)), clock=lambda: now[0],
    )

    updates.handle({
        "sessionUpdate": "plan_update",
        "plan": {"type": "markdown", "planId": "plan-1", "content": "Plan token=abc123"},
    })
    updates.handle({
        "sessionUpdate": "plan",
        "entries": [
            {"content": "Read files", "priority": "high", "status": "in_progress"},
            {"content": "   ", "priority": "low", "status": "pending"},
            "ignored",
        ],
    })
    updates.handle({"sessionUpdate": "usage_update", "used": 12, "size": 100})
    updates.handle({"sessionUpdate": "compaction_update", "status": "completed", "compactionId": "compact-1"})
    updates.handle({
        "sessionUpdate": "tool_call",
        "toolCallId": "call-open",
        "kind": "execute",
        "title": "PRIVATE_COMMAND",
        "status": "in_progress",
    })
    now[0] = 5.5
    updates.close_open_tools("interrupted")
    updates.close_open_tools("interrupted")
    updates.handle({"sessionUpdate": "tool_call_update", "toolCallId": "call-open", "status": "completed"})

    assert events == [
        ("acp.plan", {"content": "Plan token= [REDACTED]"}),
        ("acp.plan", {"entries": [{"content": "Read files", "priority": "high", "status": "in_progress"}]}),
        ("acp.usage", {"used": 12, "size": 100}),
        ("acp.compaction", {"status": "completed", "compaction_id": "compact-1"}),
        ("tool.started", {"call_id": "call-open", "name": "execute", "kind": "execute"}),
        ("tool.failed", {
            "call_id": "call-open", "name": "execute", "duration_ms": 500, "status": "interrupted",
        }),
    ]
    assert "abc123" not in repr(events)
    assert "PRIVATE_COMMAND" not in repr(events)
