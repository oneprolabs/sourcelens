import asyncio
import json
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from lensnode.main import LensNodeClient


def _make_client():
    """Build a client with a throwaway config (executor is unused here)."""

    config = type(
        "Config",
        (),
        {
            "agent_version": "test-agent",
            "name": "test-node",
            "protocol_version": "v1",
            "request_timeout_s": 240,
            "max_concurrent_runs": 1,
            "workspace_path": "/missing-test-workspace",
        },
    )()
    return LensNodeClient(config)


class FakeSendError(Exception):
    """Stand-in for a websocket send failing as the connection drops."""


def test_websocket_handshake_carries_the_executor_identity():
    client = _make_client()
    client.config.control_ws_url = "ws://example.test/ws?existing=1"
    client.config.token = "test-token"
    params = parse_qs(urlsplit(client._ws_url()).query)
    assert params["executor_instance_id"] == [client.executor_instance_id]
    assert params["token"] == ["test-token"]
    assert params["existing"] == ["1"]
    client.gateway_http_client.close()
    client.plugin_http_pool.close()


def test_hello_reports_the_same_workspace_identity_as_the_connection(tmp_path):
    async def exercise():
        client = _make_client()
        client.config.workspace_path = str(tmp_path)
        client.config.control_ws_url = "ws://example.test/ws"
        client.config.token = "test-token"
        client.websocket = FakeWebSocket()
        connection_id = parse_qs(urlsplit(client._ws_url()).query)["workspace_id"][0]

        await client._send_hello()

        assert json.loads(client.websocket.sent[0])["workspace_id"] == connection_id
        client.gateway_http_client.close()
        client.plugin_http_pool.close()

    asyncio.run(exercise())


def test_hello_reports_acp_capability_only_for_available_adapter(tmp_path):
    async def exercise():
        client = _make_client()
        client.config.workspace_path = str(tmp_path)
        client.config.acp_agent_path = str(tmp_path / "codex-acp")
        client.websocket = FakeWebSocket()
        await client._send_hello()
        labels = json.loads(client.websocket.sent[-1])["labels"]
        assert labels["acp_code_qa_v1"] is False
        assert [item["id"] for item in labels["agent_runtimes_v1"]] == ["deep-agents"]

        adapter = tmp_path / "codex-acp"
        adapter.write_text("#!/bin/sh\nexit 0\n")
        adapter.chmod(0o755)
        await client._send_hello()
        labels = json.loads(client.websocket.sent[-1])["labels"]
        assert labels["acp_code_qa_v1"] is True
        runtimes = {item["id"]: item for item in labels["agent_runtimes_v1"]}
        assert runtimes["codex"]["revision"] == client.config.agent_version
        assert {row["profile"] for row in runtimes["codex"]["supports"]} == {"interactive", "evaluation"}
        client.gateway_http_client.close()
        client.plugin_http_pool.close()

    asyncio.run(exercise())


class FakeWebSocket:
    """Records sent frames; optionally fails the send at a given index."""

    def __init__(self, fail_on_index=None):
        self.sent = []
        self._fail_on = fail_on_index
        self._count = 0

    async def send(self, data):
        if self._fail_on is not None and self._count == self._fail_on:
            raise FakeSendError()
        self.sent.append(data)
        self._count += 1


async def _wait_until(predicate, timeout=1.0):
    deadline = timeout
    while deadline > 0:
        if predicate():
            return
        await asyncio.sleep(0.01)
        deadline -= 0.01
    raise AssertionError("condition not met within timeout")


def test_outbox_flushes_frames_enqueued_while_disconnected():
    """Frames emitted while no send loop is active flush on the next one.

    Models a run that keeps executing across a reconnect: its frames land in
    the durable outbox with no live connection, then the next connection's
    send loop delivers them in order.
    """

    async def exercise():
        client = _make_client()
        client._enqueue({"type": "run_output", "content_delta": "a"})
        client._enqueue({"type": "run_output", "content_delta": "b"})
        client._enqueue({"type": "run_done", "status": "done"})

        ws = FakeWebSocket()
        loop_task = asyncio.create_task(client._send_loop(ws))
        await _wait_until(lambda: len(ws.sent) == 3)

        client.stopping.set()
        client._outbox_ready.set()
        await asyncio.wait_for(loop_task, timeout=1)

        frames = [json.loads(item) for item in ws.sent]
        assert [f.get("content_delta") for f in frames[:2]] == ["a", "b"]
        assert frames[2]["type"] == "run_done"
        assert not client._outbox

    asyncio.run(exercise())


def test_outbox_preserves_frame_and_order_on_send_failure():
    """A send failing mid-flush keeps that frame and the rest, in order.

    Peek-then-pop: the failing frame is never dequeued, so a drop mid-send
    loses nothing and the next connection resends from exactly where it left
    off.
    """

    async def exercise():
        client = _make_client()
        client._enqueue({"type": "run_output", "content_delta": "a"})
        client._enqueue({"type": "run_output", "content_delta": "b"})
        client._enqueue({"type": "run_output", "content_delta": "c"})

        ws = FakeWebSocket(fail_on_index=1)
        loop_task = asyncio.create_task(client._send_loop(ws))
        try:
            await asyncio.wait_for(loop_task, timeout=1)
        except FakeSendError:
            pass

        # "a" was sent and dequeued; "b" failed and stayed, "c" behind it.
        assert [json.loads(item)["content_delta"] for item in ws.sent] == ["a"]
        remaining = [frame["content_delta"] for frame in client._outbox]
        assert remaining == ["b", "c"]

    asyncio.run(exercise())


def test_streamed_answer_burst_is_coalesced_before_terminal_without_losing_text():
    """A fast answer must not put hundreds of database writes ahead of run_done."""

    async def exercise():
        client = _make_client()
        ws = FakeWebSocket()
        sender = asyncio.create_task(client._send_loop(ws))
        chunks = [f"片段{index}🙂" for index in range(1000)]
        for chunk in chunks:
            client._enqueue({"type": "run_output", "run_uuid": "run-1", "content_delta": chunk})
            await asyncio.sleep(0)
        client._enqueue({"type": "run_done", "run_uuid": "run-1", "status": "done"})
        await _wait_until(lambda: bool(ws.sent) and json.loads(ws.sent[-1])["type"] == "run_done")
        client.stopping.set()
        client._outbox_ready.set()
        await sender

        frames = [json.loads(item) for item in ws.sent]
        outputs = [frame for frame in frames if frame["type"] == "run_output"]
        assert "".join(frame["content_delta"] for frame in outputs) == "".join(chunks)
        assert len(outputs) <= 2
        assert frames[-1]["type"] == "run_done"

    asyncio.run(exercise())


def test_output_coalescing_preserves_reset_metadata_and_trace_boundaries():
    """Coalescing must preserve reconciliation, trace order and other runs."""

    async def exercise():
        client = _make_client()
        inputs = [
            {"type": "run_output", "run_uuid": "run-1", "content_delta": "old"},
            {"type": "run_output", "run_uuid": "run-1", "content_delta": "new", "reset": True},
            {"type": "run_output", "run_uuid": "run-1", "content_delta": " answer"},
            {"type": "run_trace_events", "run_uuid": "run-1", "events": [{"sequence": 1}]},
            {"type": "run_output", "run_uuid": "run-2", "content_delta": "other"},
            {"type": "run_output", "run_uuid": "run-1", "final_content": "verified", "citations": ["source"]},
        ]
        for frame in inputs:
            client._enqueue(frame)
        assert list(client._outbox) == inputs

    asyncio.run(exercise())


def test_partial_answer_is_flushed_while_model_is_still_running():
    """A sparse stream must reach the browser without waiting for run_done."""

    async def exercise():
        client = _make_client()
        client._enqueue({"type": "run_output", "run_uuid": "run-1", "content_delta": "partial"})
        ws = FakeWebSocket()
        sender = asyncio.create_task(client._send_loop(ws))
        await _wait_until(lambda: bool(ws.sent))
        assert json.loads(ws.sent[0])["content_delta"] == "partial"
        client.stopping.set()
        client._outbox_ready.set()
        await sender

    asyncio.run(exercise())


def test_batched_unicode_output_survives_send_failure_and_reconnect():
    """A failed batch send must preserve all text before its terminal frame."""

    async def exercise():
        client = _make_client()
        text = "完整报告🙂" * 8000
        for offset in range(0, len(text), 100):
            client._enqueue({"type": "run_output", "run_uuid": "run-1", "content_delta": text[offset:offset + 100]})
        client._enqueue({"type": "run_done", "run_uuid": "run-1", "status": "done"})
        failed_ws = FakeWebSocket(fail_on_index=0)
        try:
            await client._send_loop(failed_ws)
        except FakeSendError:
            pass
        else:
            raise AssertionError("expected a failed send")
        ws = FakeWebSocket()
        sender = asyncio.create_task(client._send_loop(ws))
        await _wait_until(lambda: bool(ws.sent) and json.loads(ws.sent[-1])["type"] == "run_done")
        client.stopping.set()
        client._outbox_ready.set()
        await sender
        frames = [json.loads(item) for item in ws.sent]
        assert "".join(frame.get("content_delta", "") for frame in frames) == text
        assert len(frames) == 3
        assert frames[-1]["type"] == "run_done"

    asyncio.run(exercise())


def test_shutdown_flushes_unexpired_partial_output():
    """Graceful draining must not leave the last partial answer in a timer."""

    async def exercise():
        client = _make_client()
        ws = FakeWebSocket()
        sender = asyncio.create_task(client._send_loop(ws))
        client._enqueue({"type": "run_output", "run_uuid": "run-1", "content_delta": "tail🙂"})
        await client._flush_outbox()
        client.stopping.set()
        client._outbox_ready.set()
        await sender
        assert [json.loads(item)["content_delta"] for item in ws.sent] == ["tail🙂"]

    asyncio.run(exercise())


def test_trace_frames_remain_pending_until_cursor_ack_and_reconnect():
    async def exercise():
        client = _make_client()
        for sequence in (1, 2):
            client._enqueue(
                {
                    "type": "run_trace_events",
                    "run_uuid": "run-1",
                    "events": [{"sequence": sequence}],
                }
            )

        client._outbox.clear()
        client._restore_pending_trace_frames()
        assert [frame["events"][0]["sequence"] for frame in client._outbox] == [1, 2]

        await client._handle_message(
            json.dumps(
                {
                    "type": "run_trace_events_ack",
                    "run_uuid": "run-1",
                    "last_sequence": 1,
                }
            )
        )

        assert list(client._pending_trace_frames) == [("run-1", "", 2)]

    asyncio.run(exercise())


def test_trace_ack_and_replay_are_scoped_to_each_dispatch():
    async def exercise():
        client = _make_client()
        for dispatch in ("old", "new"):
            client._enqueue({
                "type": "run_trace_events", "run_uuid": "run-1", "dispatch_id": dispatch,
                "events": [{"sequence": 1}],
            })
        client._outbox.clear()
        client._restore_pending_trace_frames()
        assert [frame["dispatch_id"] for frame in client._outbox] == ["old", "new"]
        await client._handle_message(json.dumps({
            "type": "run_trace_events_ack", "run_uuid": "run-1", "dispatch_id": "old", "last_sequence": 1,
        }))
        assert [frame["dispatch_id"] for frame in client._pending_trace_frames.values()] == ["new"]

    asyncio.run(exercise())


def test_legacy_trace_ack_does_not_discard_identified_dispatch():
    async def exercise():
        client = _make_client()
        for dispatch in (None, "new"):
            frame = {"type": "run_trace_events", "run_uuid": "run-1", "events": [{"sequence": 1}]}
            if dispatch is not None:
                frame["dispatch_id"] = dispatch
            client._enqueue(frame)
        await client._handle_message(json.dumps({
            "type": "run_trace_events_ack", "run_uuid": "run-1", "last_sequence": 1,
        }))
        assert [frame.get("dispatch_id") for frame in client._pending_trace_frames.values()] == ["new"]

    asyncio.run(exercise())


def test_new_dispatch_does_not_advance_from_stale_unacknowledged_trace(tmp_path):
    async def exercise():
        client = _make_client()
        client.config.workspace_path = str(tmp_path)
        captured = []

        class FakeExecutor:
            async def execute(self, command, emit):
                captured.append(command)
                emit({"type": "run_trace_events", "run_uuid": command["run_uuid"], "events": [{"sequence": 4}]})

        client.executor = FakeExecutor()
        client._enqueue({
            "type": "run_trace_events", "run_uuid": "run-1", "dispatch_id": "old", "events": [{"sequence": 7}],
        })
        await client._start_command({
            "type": "run_start", "run_uuid": "run-1", "dispatch_id": "new", "resume": True, "trace_cursor": 3,
            "trace_dispatch_fence_v1": True,
        })
        await client.running_tasks["run-1"]
        assert captured[0]["trace_cursor"] == 3
        assert any(frame.get("dispatch_id") == "new" for frame in client._outbox)

    asyncio.run(exercise())


def test_run_done_remains_reported_and_retries_until_acknowledged():
    async def exercise():
        client = _make_client()
        client._enqueue(
            {
                "type": "run_done",
                "run_uuid": "completed-run",
                "status": "done",
            }
        )

        client._outbox.clear()
        assert client._reported_active_runs() == ["completed-run"]

        client._restore_pending_terminal_frames()
        assert client._outbox[0]["run_uuid"] == "completed-run"

        await client._handle_message(
            json.dumps(
                {
                    "type": "run_done_ack",
                    "run_uuid": "completed-run",
                }
            )
        )
        assert client._reported_active_runs() == []

    asyncio.run(exercise())


def test_late_done_ack_does_not_discard_newer_terminal_frame(tmp_path):
    async def exercise():
        client = _make_client()
        client.config.workspace_path = str(tmp_path)
        client._enqueue(
            {"type": "run_done", "run_uuid": "run-1", "dispatch_id": "new", "status": "done"}
        )

        with patch("lensnode.main.cleanup_run_checkpoint") as cleanup:
            await client._handle_message(
                json.dumps({"type": "run_done_ack", "run_uuid": "run-1", "dispatch_id": "old"})
            )

        assert next(iter(client._pending_terminal_frames.values()))["dispatch_id"] == "new"
        assert any(frame.get("dispatch_id") == "new" for frame in client._outbox)
        cleanup.assert_not_called()

    asyncio.run(exercise())


def test_done_ack_for_old_dispatch_does_not_clean_up_new_active_run(tmp_path):
    async def exercise():
        client = _make_client()
        client.config.workspace_path = str(tmp_path)
        client._enqueue(
            {"type": "run_done", "run_uuid": "run-1", "dispatch_id": "old", "status": "done"}
        )
        client.running_commands["run-1"] = {"dispatch_id": "new"}

        with patch("lensnode.main.cleanup_run_checkpoint") as cleanup:
            await client._handle_message(
                json.dumps({"type": "run_done_ack", "run_uuid": "run-1", "dispatch_id": "old"})
            )

        assert not client._pending_terminal_frames
        cleanup.assert_not_called()

    asyncio.run(exercise())


def test_terminal_frame_carries_its_execution_dispatch_id(tmp_path):
    async def exercise():
        client = _make_client()
        client.config.workspace_path = str(tmp_path)

        class FakeExecutor:
            async def execute(self, command, emit):
                emit({"type": "run_done", "run_uuid": command["run_uuid"], "status": "done"})

        client.executor = FakeExecutor()
        await client._start_command(
            {"type": "run_start", "run_uuid": "run-1", "dispatch_id": "dispatch-1"}
        )
        await client.running_tasks["run-1"]
        terminal = next(frame for frame in client._outbox if frame.get("type") == "run_done")
        assert terminal["dispatch_id"] == "dispatch-1"

    asyncio.run(exercise())


def test_output_coalescing_keeps_dispatch_boundaries():
    async def exercise():
        client = _make_client()
        for dispatch_id, content in (("old", "old"), ("new", "new"), ("new", " answer")):
            client._enqueue({
                "type": "run_output", "run_uuid": "run-1", "dispatch_id": dispatch_id, "content_delta": content,
            })
        client._flush_buffered_output()
        assert [(frame["dispatch_id"], frame["content_delta"]) for frame in client._outbox] == [
            ("old", "old"), ("new", "new answer"),
        ]

    asyncio.run(exercise())


def test_execution_output_and_events_carry_dispatch_identity(tmp_path):
    async def exercise():
        client = _make_client()
        client.config.workspace_path = str(tmp_path)

        class FakeExecutor:
            async def execute(self, command, emit):
                emit({"type": "run_output", "run_uuid": command["run_uuid"], "content_delta": "answer"})
                emit({"type": "run_event", "run_uuid": command["run_uuid"], "status": "done"})
                emit({"type": "run_done", "run_uuid": command["run_uuid"], "status": "done"})

        client.executor = FakeExecutor()
        await client._start_command({"type": "run_start", "run_uuid": "run-1", "dispatch_id": "dispatch-1"})
        await client.running_tasks["run-1"]
        frames = [frame for frame in client._outbox if frame.get("type") in {"run_event", "run_output", "run_done"}]
        assert {frame["type"] for frame in frames} == {"run_event", "run_output", "run_done"}
        assert all(frame.get("dispatch_id") == "dispatch-1" for frame in frames)

    asyncio.run(exercise())


def test_reconnect_replays_each_dispatch_until_its_own_ack(tmp_path):
    async def exercise():
        client = _make_client()
        client.config.workspace_path = str(tmp_path)
        for dispatch_id in ("old", "new"):
            client._enqueue(
                {"type": "run_done", "run_uuid": "run-1", "dispatch_id": dispatch_id, "status": "done"}
            )
        client._outbox.clear()

        client._restore_pending_terminal_frames()

        assert [frame["dispatch_id"] for frame in client._outbox] == ["old", "new"]
        assert client._reported_active_runs() == ["run-1"]
        with patch("lensnode.main.cleanup_run_checkpoint") as cleanup:
            await client._handle_message(
                json.dumps({"type": "run_done_ack", "run_uuid": "run-1", "dispatch_id": "old"})
            )
        assert [frame["dispatch_id"] for frame in client._outbox] == ["new"]
        assert [frame["dispatch_id"] for frame in client._pending_terminal_frames.values()] == ["new"]
        cleanup.assert_not_called()

    asyncio.run(exercise())


def test_discard_only_ack_does_not_clean_checkpoint(tmp_path):
    async def exercise():
        client = _make_client()
        client.config.workspace_path = str(tmp_path)
        client._enqueue(
            {"type": "run_done", "run_uuid": "run-1", "dispatch_id": "old", "status": "done"}
        )

        with patch("lensnode.main.cleanup_run_checkpoint") as cleanup:
            await client._handle_message(
                json.dumps(
                    {"type": "run_done_ack", "run_uuid": "run-1", "dispatch_id": "old", "discard_only": True}
                )
            )
        assert not client._pending_terminal_frames
        cleanup.assert_not_called()

    asyncio.run(exercise())


def test_resume_starts_after_unacknowledged_trace_cursor(tmp_path):
    async def exercise():
        client = _make_client()
        client.config.workspace_path = str(tmp_path)
        captured = []

        class FakeExecutor:
            async def execute(self, command, emit):
                del emit
                captured.append(command)

        client.executor = FakeExecutor()
        client._enqueue(
            {
                "type": "run_trace_events",
                "run_uuid": "run-1",
                "events": [{"sequence": 7}],
            }
        )

        await client._start_command(
            {
                "type": "run_start",
                "run_uuid": "run-1",
                "resume": True,
                "trace_cursor": 5,
            }
        )
        await client.running_tasks["run-1"]

        assert captured[0]["trace_cursor"] == 7

    asyncio.run(exercise())


def test_reconnect_replays_pending_trace_frames_before_newer_frames():
    async def exercise():
        client = _make_client()
        client._enqueue(
            {
                "type": "run_trace_events",
                "run_uuid": "run-1",
                "events": [{"sequence": 1}],
            }
        )
        client._enqueue(
            {
                "type": "run_trace_events",
                "run_uuid": "run-1",
                "events": [{"sequence": 2}],
            }
        )
        client._outbox.clear()
        client._enqueue(
            {
                "type": "run_trace_events",
                "run_uuid": "run-1",
                "events": [{"sequence": 3}],
            }
        )

        client._restore_pending_trace_frames()

        assert [
            frame["events"][0]["sequence"] for frame in client._outbox
        ] == [1, 2, 3]

    asyncio.run(exercise())


def test_reconnect_does_not_duplicate_pending_batch_frames():
    async def exercise():
        client = _make_client()
        frame = {
            "type": "run_trace_events",
            "run_uuid": "run-1",
            "events": [{"sequence": 1}, {"sequence": 2}],
        }
        client._enqueue(frame)
        client._outbox.clear()
        client._enqueue(
            {
                "type": "run_trace_events",
                "run_uuid": "run-1",
                "events": [{"sequence": 3}],
            }
        )

        client._restore_pending_trace_frames()

        assert [
            event["sequence"]
            for item in client._outbox
            for event in item["events"]
        ] == [1, 2, 3]

    asyncio.run(exercise())


def test_reconnect_replays_pending_trace_before_terminal_frame():
    async def exercise():
        client = _make_client()
        client._enqueue(
            {
                "type": "run_trace_events",
                "run_uuid": "run-1",
                "events": [{"sequence": 1}],
            }
        )
        client._outbox.clear()
        client._enqueue(
            {
                "type": "run_done",
                "run_uuid": "run-1",
                "status": "failed",
            }
        )

        client._restore_pending_trace_frames()

        assert [frame["type"] for frame in client._outbox] == [
            "run_trace_events",
            "run_done",
        ]

    asyncio.run(exercise())


def test_completed_run_hands_terminal_frame_to_outbox():
    """A completed run enters the outbox before leaving running_tasks."""

    async def exercise():
        client = _make_client()
        run_uuid = "completed-run"

        class FakeExecutor:
            """Emit a terminal frame without yielding to the event loop."""

            async def execute(self, command, emit):
                """Complete the requested run immediately."""

                emit(
                    {
                        "type": "run_done",
                        "run_uuid": command["run_uuid"],
                        "status": "done",
                    }
                )

        client.executor = FakeExecutor()
        client.running_tasks[run_uuid] = asyncio.current_task()

        await client._execute_command(run_uuid, {"run_uuid": run_uuid})

        assert run_uuid not in client.running_tasks
        frames = [dict(frame) for frame in client._outbox]
        assert frames[1].pop("node_enqueued_at")
        assert frames == [
            {
                "type": "run_event",
                "run_uuid": run_uuid,
                "step_type": "retrieval",
                "status": "running",
                "detail": {"queue_state": "STARTED"},
            },
            {
                "type": "run_done",
                "run_uuid": run_uuid,
                "status": "done",
            },
        ]

    asyncio.run(exercise())


def test_reconnect_hello_claims_buffered_terminal_run_before_flush():
    """Hello protects a completed run whose terminal frame is buffered."""

    async def exercise():
        client = _make_client()
        client.running_tasks["running-run"] = asyncio.current_task()
        client.running_tasks["datasource:sync-1"] = asyncio.current_task()
        client._enqueue(
            {
                "type": "run_output",
                "run_uuid": "incomplete-run",
                "content_delta": "partial",
            }
        )
        client._enqueue(
            {
                "type": "run_output",
                "run_uuid": "completed-run",
                "final_content": "complete answer",
            }
        )
        client._enqueue(
            {
                "type": "run_done",
                "run_uuid": "completed-run",
                "status": "done",
            }
        )

        ws = FakeWebSocket()
        client.websocket = ws
        with patch("lensnode.main.get_checkpoint_saver"):
            await client._send_hello()

        loop_task = asyncio.create_task(client._send_loop(ws))
        await _wait_until(lambda: len(ws.sent) == 4)
        client.stopping.set()
        client._outbox_ready.set()
        await asyncio.wait_for(loop_task, timeout=1)

        frames = [json.loads(item) for item in ws.sent]
        assert frames[0]["type"] == "hello"
        assert frames[0]["executor_instance_id"] == client.executor_instance_id
        assert frames[0]["active_runs"] == [
            "completed-run",
            "running-run",
        ]
        assert frames[0]["labels"]["run_document_attachments"] is True
        assert frames[0]["labels"]["run_checkpoint_resume"] is True
        assert frames[0]["labels"]["run_admission_checkpoint_v1"] is True
        assert [frame["type"] for frame in frames[1:]] == [
            "run_output",
            "run_output",
            "run_done",
        ]

    asyncio.run(exercise())


def test_datasource_progress_flood_is_coalesced_under_outbox_pressure():
    """A large sync must not queue one frame per skipped item.

    Aishu-style syncs emit thousands of cumulative progress frames; keeping
    them all delays control frames and websocket pongs behind the flood.
    Under pressure only the newest frame per (task, step) is kept.
    """

    async def exercise():
        client = _make_client()
        client._outbox_soft_limit = 3
        for index in range(100):
            client._enqueue(
                {
                    "type": "datasource_sync_event",
                    "task_id": "sync-1",
                    "step": "item_skipped",
                    "item_name": f"file-{index}",
                }
            )

        frames = [
            frame
            for frame in client._outbox
            if frame.get("step") == "item_skipped"
        ]
        assert len(frames) <= client._outbox_soft_limit
        assert frames[-1]["item_name"] == "file-99"
        assert client._outbox_coalesced == 97

    asyncio.run(exercise())


def test_datasource_failure_and_terminal_frames_are_never_coalesced():
    async def exercise():
        client = _make_client()
        client._outbox_soft_limit = 1
        client._enqueue(
            {
                "type": "datasource_sync_event",
                "task_id": "sync-1",
                "step": "item_skipped",
                "item_name": "a",
            }
        )
        client._enqueue(
            {
                "type": "datasource_sync_event",
                "task_id": "sync-1",
                "step": "item_skipped",
                "item_name": "b",
            }
        )
        client._enqueue(
            {
                "type": "datasource_sync_event",
                "task_id": "sync-1",
                "step": "item_failed",
                "item_name": "c",
            }
        )
        client._enqueue(
            {
                "type": "datasource_sync_done",
                "task_id": "sync-1",
                "status": "failed",
            }
        )

        steps = [frame.get("step") for frame in client._outbox]
        assert steps == ["item_skipped", "item_failed", None]
        assert client._outbox[-1]["type"] == "datasource_sync_done"

    asyncio.run(exercise())


def test_datasource_progress_is_untouched_below_the_soft_limit():
    async def exercise():
        client = _make_client()
        client._enqueue(
            {
                "type": "datasource_sync_event",
                "task_id": "sync-1",
                "step": "item_skipped",
                "item_name": "a",
            }
        )
        client._enqueue(
            {
                "type": "datasource_sync_event",
                "task_id": "sync-1",
                "step": "item_skipped",
                "item_name": "b",
            }
        )

        assert [frame["item_name"] for frame in client._outbox] == ["a", "b"]
        assert client._outbox_coalesced == 0

    asyncio.run(exercise())

    client = _make_client()
    payload = {
        "type": "datasource_sync_done",
        "task_id": "sync-1",
        "status": "success",
    }

    client._enqueue(payload)
    assert client._pending_datasource_terminal_frames["sync-1"] is payload

    client._acknowledge_datasource_terminal_frame(payload)

    assert "sync-1" not in client._pending_datasource_terminal_frames
    assert "sync-1" not in client.active_datasource_operations


def test_hello_does_not_advertise_resume_when_checkpointing_is_disabled(
    monkeypatch,
):
    async def exercise():
        client = _make_client()
        client.websocket = FakeWebSocket()

        await client._send_hello()

        frame = json.loads(client.websocket.sent[0])
        assert frame["labels"]["run_checkpoint_resume"] is False

    monkeypatch.setenv("LENSNODE_CHECKPOINT_ENABLED", "0")
    asyncio.run(exercise())


def test_hello_does_not_advertise_unusable_checkpoint_storage():
    async def exercise():
        client = _make_client()
        client.websocket = FakeWebSocket()

        with patch(
            "lensnode.main.get_checkpoint_saver",
            side_effect=OSError("read only"),
        ):
            await client._send_hello()

        frame = json.loads(client.websocket.sent[0])
        assert frame["labels"]["run_checkpoint_resume"] is False

    asyncio.run(exercise())


def test_run_done_ack_cleans_checkpoint_and_runtime_resources(tmp_path):
    async def exercise(checkpoint_cleanup, runtime_cleanup):
        client = _make_client()
        client.config.workspace_path = str(tmp_path)
        await client._handle_message(
            json.dumps(
                {
                    "type": "run_done_ack",
                    "run_uuid": "completed-run",
                }
            )
        )
        await _wait_until(lambda: checkpoint_cleanup.called and runtime_cleanup.called)

    with (
        patch("lensnode.main.cleanup_run_checkpoint") as checkpoint_cleanup,
        patch("lensnode.main.cleanup_run_runtime_resources") as runtime_cleanup,
        patch("lensnode.executor.cleanup_run_checkpoint", checkpoint_cleanup),
        patch("lensnode.executor.cleanup_run_runtime_resources", runtime_cleanup),
    ):
        asyncio.run(exercise(checkpoint_cleanup, runtime_cleanup))

    checkpoint_cleanup.assert_called_once_with(
        "completed-run",
        str(tmp_path),
    )
    runtime_cleanup.assert_called_once_with(
        str(tmp_path),
        "completed-run",
    )


def test_run_done_ack_waits_for_timed_out_worker_before_cleanup(tmp_path):
    async def exercise(checkpoint_cleanup, runtime_cleanup):
        client = _make_client()
        client.config.workspace_path = str(tmp_path)
        worker_release = asyncio.Event()

        async def worker():
            await worker_release.wait()

        worker_task = asyncio.create_task(worker())
        client.executor._pending_workers = {"timed-out-run": worker_task}
        await client._handle_message(
            json.dumps(
                {
                    "type": "run_done_ack",
                    "run_uuid": "timed-out-run",
                }
            )
        )

        checkpoint_cleanup.assert_not_called()
        runtime_cleanup.assert_not_called()

        worker_release.set()
        await _wait_until(lambda: checkpoint_cleanup.called)

    with (
        patch("lensnode.main.cleanup_run_checkpoint") as checkpoint_cleanup,
        patch("lensnode.main.cleanup_run_runtime_resources") as runtime_cleanup,
        patch(
            "lensnode.executor.cleanup_run_checkpoint",
            checkpoint_cleanup,
        ),
        patch(
            "lensnode.executor.cleanup_run_runtime_resources",
            runtime_cleanup,
        ),
    ):
        asyncio.run(exercise(checkpoint_cleanup, runtime_cleanup))

    checkpoint_cleanup.assert_called_once_with(
        "timed-out-run",
        str(tmp_path),
    )
    runtime_cleanup.assert_called_once_with(
        str(tmp_path),
        "timed-out-run",
    )


def test_terminal_timestamps_distinguish_queue_wait_from_transmission():
    """Retries keep the original queue time and report each actual send time."""

    async def exercise():
        from datetime import datetime, timezone

        client = _make_client()
        queued_at = datetime(2026, 10, 18, 1, 0, tzinfo=timezone.utc)
        sent_at = datetime(2026, 10, 18, 1, 1, tzinfo=timezone.utc)
        frame = {"type": "run_done", "run_uuid": "test-run", "status": "done"}
        with patch("lensnode.main.utc_now", return_value=queued_at):
            client._enqueue(frame)
        ws = FakeWebSocket()
        with patch("lensnode.main.utc_now", return_value=sent_at):
            task = asyncio.create_task(client._send_loop(ws))
            await _wait_until(lambda: bool(ws.sent))
            client.stopping.set()
            client._outbox_ready.set()
            await task
        delivered = json.loads(ws.sent[0])
        assert delivered["node_enqueued_at"] == queued_at.isoformat()
        assert delivered["node_sent_at"] == sent_at.isoformat()
        assert client._pending_terminal_frames["test-run"]["node_enqueued_at"] == queued_at.isoformat()
        assert "node_sent_at" not in client._pending_terminal_frames["test-run"]

    asyncio.run(exercise())
