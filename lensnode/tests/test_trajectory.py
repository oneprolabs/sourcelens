"""Tests for complete LensNode trajectory event production."""

import asyncio
import threading
from types import SimpleNamespace

import pytest
from langchain_core.messages import ToolMessage

from lensnode.agent_runtime.tracing import TraceObservationMiddleware
from lensnode.trajectory import RunTrajectory


def test_resume_can_restore_open_calls_without_advancing_unpersisted_cursor():
    frames = []
    trajectory = RunTrajectory("run-1", frames.append, start_sequence=3, attempt=2)
    trajectory.record("run.started", {"name": "run"}, call_id="run:run-1")
    trajectory.merge_resume_state({
        "trace_schema_version": 1,
        "last_trace_seq": 99,
        "current_attempt": 1,
        "open_call_ids": ["old-model"],
        "call_categories": {"old-model": "model"},
    }, include_sequence=False)
    trajectory.record("checkpoint.restored", {})
    trajectory.interrupt_open_calls("checkpoint_resume")
    assert [frame["events"][0]["sequence"] for frame in frames] == [4, 5, 6]
    assert frames[-1]["events"][0]["call_id"] == "old-model"


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize(
    "tool_name,content,artifact",
    [
        ("analyze_structured_output", '{"ok":false,"error":"OPERATION_INPUT_INVALID"}', None),
        ("execute", "Command failed", {"exit_code": 1}),
    ],
)
def test_semantic_tool_errors_are_failed_spans_even_when_transport_succeeds(asynchronous, tool_name, content, artifact):
    """Successful tool dispatch cannot conceal a failed operation."""

    frames = []
    trajectory = RunTrajectory("run-tool-error", frames.append)
    middleware = TraceObservationMiddleware(None, None, trajectory)
    request = SimpleNamespace(tool=SimpleNamespace(name=tool_name), tool_call={"id": "call-error", "args": {}})
    result = ToolMessage(content=content, artifact=artifact, status="success", tool_call_id="call-error")

    async def handler(request):
        return result

    if asynchronous:
        returned = asyncio.run(middleware.awrap_tool_call(request, handler))
    else:
        returned = middleware.wrap_tool_call(request, lambda request: result)

    events = [frame["events"][0] for frame in frames]
    assert events[-1]["event_type"] == "tool.failed"
    assert events[-1]["payload"]["result"]["status"] == "error"
    assert returned.status == "error"
    assert trajectory.health == "degraded"


@pytest.mark.parametrize("content", ['{"ok":true,"error":"describes past failure"}', '{"ok":false}'])
def test_successful_tool_data_with_an_error_field_is_not_a_failure(content):
    """Do not classify user data or mentions of errors by string matching."""

    frames = []
    middleware = TraceObservationMiddleware(None, None, RunTrajectory("run-data", frames.append))
    request = SimpleNamespace(tool=SimpleNamespace(name="read_file"), tool_call={"id": "read", "args": {}})
    result = ToolMessage(content=content, tool_call_id="read")
    assert middleware.wrap_tool_call(request, lambda request: result).status == "success"
    assert frames[-1]["events"][0]["event_type"] == "tool.completed"


@pytest.mark.parametrize("asynchronous", [False, True])
def test_public_tool_progress_tracks_execution_without_exposing_tool_data(asynchronous):
    updates = []
    middleware = TraceObservationMiddleware(None, None, emit_progress=lambda *event: updates.append(event))
    request = SimpleNamespace(
        tool=SimpleNamespace(
            name="github_activity_summary",
            metadata={"plugin_key": "github", "plugin_metadata": {"durable_evidence": True}},
        ),
        tool_call={"id": "internal-call-id", "args": {"repositories": ["private-repo"]}},
    )

    def handle(_request):
        event, payload = updates[0]
        assert event == "tool.progress"
        assert payload == {"id": payload["id"], "kind": "github", "status": "in_progress"}
        assert payload["id"] != "internal-call-id"
        return ToolMessage(content='{"ok":false,"error":"provider detail"}', tool_call_id="internal-call-id")

    async def handle_async(request):
        return handle(request)

    if asynchronous:
        asyncio.run(middleware.awrap_tool_call(request, handle_async))
    else:
        middleware.wrap_tool_call(request, handle)

    assert updates[1:] == [("tool.progress", {**updates[0][1], "status": "failed"})]


def test_call_state_transition_is_atomic_with_started_event():
    frames = []
    trajectory = RunTrajectory("run-atomic", frames.append)
    original_record = trajectory.record
    started_record_reached = threading.Event()
    release_started_record = threading.Event()
    concurrent_record_finished = threading.Event()

    def blocking_record(event_type, *args, **kwargs):
        if event_type == "model.started":
            started_record_reached.set()
            assert release_started_record.wait(1)
        return original_record(event_type, *args, **kwargs)

    trajectory.record = blocking_record
    start_thread = threading.Thread(
        target=lambda: trajectory.start_call("model", "agent")
    )

    def record_concurrently():
        trajectory.record("step.event", {"name": "concurrent"})
        concurrent_record_finished.set()

    start_thread.start()
    assert started_record_reached.wait(1)
    concurrent_thread = threading.Thread(target=record_concurrently)
    concurrent_thread.start()

    try:
        assert not concurrent_record_finished.wait(0.05)
    finally:
        release_started_record.set()
        start_thread.join(1)
        concurrent_thread.join(1)

    assert [frame["events"][0]["event_type"] for frame in frames] == [
        "model.started",
        "step.event",
    ]


def test_trajectory_sequences_nested_calls_and_preserves_full_payload():
    frames = []
    snapshots = []
    trajectory = RunTrajectory(
        "run-1",
        frames.append,
        start_sequence=7,
        attempt=2,
        persist_state=snapshots.append,
    )

    model_call = trajectory.start_call(
        "model",
        "agent",
        {
            "messages": [{"role": "user", "content": "full prompt"}],
            "tools": [{"name": "search", "parameters": {"type": "object"}}],
        },
    )
    tool_call = trajectory.start_call(
        "tool",
        "search",
        {"arguments": {"query": "needle"}},
        parent_call_id=model_call,
    )
    trajectory.finish_call(
        tool_call,
        "completed",
        {"result": {"matches": ["complete result"]}, "duration_ms": 12},
    )

    events = [frame["events"][0] for frame in frames]
    assert [event["sequence"] for event in events] == [8, 9, 10]
    assert [event["attempt"] for event in events] == [2, 2, 2]
    assert events[0]["event_type"] == "model.started"
    assert events[0]["payload"]["messages"][0]["content"] == "full prompt"
    assert events[1]["parent_call_id"] == model_call
    assert events[2]["payload"]["result"] == {"matches": ["complete result"]}
    assert snapshots[-1]["last_trace_seq"] == 10
    assert snapshots[-1]["open_call_ids"] == [model_call]
    assert snapshots[-1]["parent_call_map"] == {
        model_call: "run:run-1", tool_call: model_call,
    }


def test_trajectory_restores_open_calls_and_cursor():
    frames = []
    trajectory = RunTrajectory(
        "run-2",
        frames.append,
        trace_state={
            "trace_schema_version": 1,
            "last_trace_seq": 20,
            "current_attempt": 3,
            "open_call_ids": ["model-old"],
            "open_span_ids": ["span-old"],
            "parent_call_map": {"span-old": "model-old"},
        },
    )

    trajectory.record(
        "checkpoint.restored",
        {"checkpoint_id": "checkpoint-1"},
        checkpoint_id="checkpoint-1",
    )

    event = frames[0]["events"][0]
    assert event["sequence"] == 21
    assert event["attempt"] == 3
    assert event["checkpoint_id"] == "checkpoint-1"
    assert trajectory.snapshot()["open_call_ids"] == ["model-old"]


def test_trajectory_marks_resumed_open_calls_as_interrupted():
    frames = []
    trajectory = RunTrajectory(
        "run-resume",
        frames.append,
        trace_state={
            "trace_schema_version": 1,
            "last_trace_seq": 4,
            "current_attempt": 2,
            "open_call_ids": ["model-old", "tool-old"],
            "open_span_ids": ["tool-old"],
            "parent_call_map": {"tool-old": "model-old"},
        },
    )

    trajectory.interrupt_open_calls("checkpoint_resume")

    events = [frame["events"][0] for frame in frames]
    assert [event["event_type"] for event in events] == [
        "model.interrupted",
        "tool.interrupted",
    ]
    assert events[1]["parent_call_id"] == "model-old"
    assert events[1]["payload"]["category"] == "tool"
    assert trajectory.snapshot()["open_call_ids"] == []


def test_trajectory_serialization_failure_does_not_break_execution():
    frames = []
    trajectory = RunTrajectory("run-circular", frames.append)
    circular = {}
    circular["self"] = circular

    trajectory.record("tool.completed", circular)

    payload = frames[0]["events"][0]["payload"]
    assert payload["serialization_error"] == "dict"


def test_trajectory_handles_objects_with_broken_string_conversion():
    class BrokenString:
        def __str__(self):
            raise RuntimeError("cannot stringify")

    class BrokenPayload(dict):
        def __str__(self):
            raise RuntimeError("cannot stringify payload")

    frames = []
    trajectory = RunTrajectory("run-broken-string", frames.append)

    trajectory.record(
        "tool.completed",
        BrokenPayload(result=BrokenString()),
    )

    payload = frames[0]["events"][0]["payload"]
    assert payload["serialization_error"] == "BrokenPayload"
    assert payload["value"] == "<unserializable BrokenPayload>"


def test_span_stack_auto_parents_events_to_current_span():
    frames = []
    trajectory = RunTrajectory("run-span", frames.append)

    trajectory.record(
        "step.event",
        {"name": "deepagents.runtime.start"},
        call_id="run:run-span",
    )
    trajectory.push_span("run:run-span")
    trajectory.record(
        "step.event",
        {"name": "deepagents.runtime.stage.start"},
        call_id="stage:2",
    )
    trajectory.push_span("stage:2")
    trajectory.start_call("model", "agent")
    trajectory.record("step.event", {"name": "inside_stage"})
    trajectory.pop_span("stage:2")

    events = [frame["events"][0] for frame in frames]
    assert "parent_call_id" not in events[0]
    assert events[0]["call_id"] == "run:run-span"
    assert events[1]["parent_call_id"] == "run:run-span"
    assert events[2]["parent_call_id"] == "stage:2"
    assert events[3]["parent_call_id"] == "stage:2"
    assert trajectory.snapshot()["span_stack"] == ["run:run-span"]


def test_pop_unknown_span_keeps_existing_stack():
    trajectory = RunTrajectory("run-span", lambda frame: None)

    trajectory.push_span("run:1")
    trajectory.push_span("stage:2")
    trajectory.pop_span("missing:3")

    assert trajectory.snapshot()["span_stack"] == ["run:1", "stage:2"]


def test_push_existing_top_span_is_idempotent():
    trajectory = RunTrajectory("run-span", lambda frame: None)

    trajectory.push_span("run:1")
    trajectory.push_span("run:1")

    assert trajectory.snapshot()["span_stack"] == ["run:1"]


def test_tool_middleware_records_complete_arguments_and_result():
    frames = []
    trajectory = RunTrajectory("run-3", frames.append)
    middleware = TraceObservationMiddleware(None, None, trajectory)
    request = SimpleNamespace(
        tool=SimpleNamespace(name="search"),
        tool_call={
            "id": "tool-1",
            "name": "search",
            "args": {"query": "full input"},
        },
    )

    middleware.wrap_tool_call(
        request,
        lambda _request: ToolMessage(
            content="full result",
            tool_call_id="tool-1",
            name="search",
        ),
    )

    events = [frame["events"][0] for frame in frames]
    assert events[0]["payload"]["arguments"] == {"query": "full input"}
    assert events[1]["payload"]["result"]["content"] == "full result"


def test_internal_tool_progress_cannot_close_the_outer_call():
    frames = []
    trajectory = RunTrajectory("progress", frames.append)
    call_id = trajectory.start_call("tool", "search_workspace", call_id="search")
    trajectory.record("step.event", {"name": "tool.search_workspace.done"}, call_id=call_id)
    assert trajectory.snapshot()["open_call_ids"] == [call_id]
    trajectory.finish_call(call_id, "completed")
    assert trajectory.snapshot()["open_call_ids"] == []
    assert "diagnostics" not in frames[-1]["events"][0]["payload"]


def test_late_finish_preserves_category_parent_and_interruption():
    frames = []
    trajectory = RunTrajectory("cancel", frames.append)
    trajectory.record("run.started", call_id="run:cancel")
    call_id = trajectory.start_call("model", "agent", parent_call_id="loop")
    trajectory.interrupt_open_calls("cancelled")
    trajectory.record("run.cancelled", call_id="run:cancel")
    trajectory.finish_call(call_id, "completed")
    events = [frame["events"][0] for frame in frames]
    assert events[-3]["event_type"] == "model.interrupted"
    assert events[-1]["event_type"] == "model.completed"
    assert events[-1]["parent_call_id"] == "loop"
    assert events[-1]["payload"]["diagnostics"] == ["after_run_finished", "late_event"]
    assert trajectory.snapshot()["open_call_ids"] == []


def test_parallel_tool_contexts_keep_their_own_parent():
    frames = []
    trajectory = RunTrajectory("parallel", frames.append)
    barrier = threading.Barrier(2)

    def worker(name):
        with trajectory.tool_call_scope(name):
            trajectory.push_span(f"review:{name}")
            barrier.wait(timeout=2)
            trajectory.start_call("model", "agent", call_id=f"model:{name}")
            trajectory.pop_span(f"review:{name}")

    threads = [threading.Thread(target=worker, args=(name,)) for name in ["a", "b"]]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=3)
        assert not thread.is_alive()
    events = [frame["events"][0] for frame in frames]
    assert {event["call_id"]: event["parent_call_id"] for event in events} == {
        "model:a": "review:a", "model:b": "review:b",
    }
    assert trajectory.snapshot()["span_stack"] == []
