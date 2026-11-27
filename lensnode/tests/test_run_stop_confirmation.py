"""Verify requested stop confirmation fences late dispatches and waits for workers."""

import asyncio
import hmac
import json
import select
import sqlite3
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from lensnode.main import LensNodeClient
from lensnode.run_stop import RunStopStore

RUN_UUID = "a33772fc-d05f-42fd-ad63-e550d1730a6e"


def make_client(tmp_path):
    return LensNodeClient(
        SimpleNamespace(
            name="stop-test",
            request_timeout_s=10,
            max_concurrent_runs=1,
            workspace_path=str(tmp_path),
        )
    )


async def send(client, kind, **extra):
    await client._handle_message(json.dumps({"type": kind, "run_uuid": RUN_UUID, **extra}))


def frames(client):
    return [item for item in client._outbox if item.get("type") == "run_stopped"]


def dispatch_stop_frames(client):
    return [item for item in client._outbox if item.get("type") == "run_dispatch_stopped"]


def test_protected_start_rejects_legacy_and_cross_workspace_replay(tmp_path):
    async def exercise():
        first_dir, second_dir = tmp_path / "a", tmp_path / "b"
        first_dir.mkdir()
        second_dir.mkdir()
        first, second = make_client(first_dir), make_client(second_dir)
        for client in (first, second):
            client.config.token = "slv2.test"
            client.config.control_ws_url = "ws://node.test/ws/lens/lensnodes/"
        nonce = parse_qs(urlsplit(first._ws_url()).query)["run_start_nonce"][0]
        second._ws_url()
        second.executor_instance_id = first.executor_instance_id
        second._run_start_nonce = nonce
        dispatch_id, admission_id = str(uuid.uuid4()), str(uuid.uuid4())
        fields = [RUN_UUID, admission_id, dispatch_id, first.run_stops.workspace_id, first.executor_instance_id, nonce]
        proof = hmac.digest(b"slv2.test", b"lensnode.run_start_v2:" + json.dumps(fields).encode(), "sha256").hex()
        payload = {"dispatch_id": dispatch_id, "admission_id": admission_id, "start_proof": proof}
        entered = asyncio.Event()

        async def execute(command, emit):
            del command, emit
            entered.set()
            await asyncio.Event().wait()

        first.executor.execute = execute
        try:
            await send(first, "run_start", **payload)
            await send(first, "run_start_v2", **{**payload, "admission_id": str(uuid.uuid4())})
            await send(second, "run_start_v2", **payload)
            assert not first.running_tasks and not second.running_tasks
            assert not second.run_stops.started(RUN_UUID)

            await send(first, "run_start_v2", **payload)
            await asyncio.wait_for(entered.wait(), 2)
            assert len(first.run_stops.started(RUN_UUID)) == 1
            first._ws_url()
            await send(first, "run_start_v2", **payload)
            assert len(first.run_stops.started(RUN_UUID)) == 1
        finally:
            for task in first.running_tasks.values():
                task.cancel()
            await asyncio.gather(*first.running_tasks.values(), return_exceptions=True)
            close(first)
            close(second)

    asyncio.run(exercise())


def test_protected_dispatch_recovers_stop_after_process_crash(tmp_path):
    dispatch = str(uuid.uuid4())
    code = (
        "import sys, time; from lensnode.run_stop import RunStopStore; "
        "store = RunStopStore(sys.argv[1]); lock = store.acquire_run_lock(sys.argv[2]); "
        "assert store.record_start(sys.argv[2], 'original', sys.argv[3], protected_workspace=store.workspace_id); "
        "print('ready', flush=True); time.sleep(60)"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path), RUN_UUID, dispatch],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        wait_for_process_ready(process)

        async def exercise():
            restarted = make_client(tmp_path)
            restarted.config.token = "slv2.test"
            restarted.config.control_ws_url = "ws://node.test/ws/lens/lensnodes/"
            nonce = parse_qs(urlsplit(restarted._ws_url()).query)["run_start_nonce"][0]
            workspace = restarted.run_stops.workspace_id
            admission, next_dispatch = str(uuid.uuid4()), str(uuid.uuid4())
            identity = [RUN_UUID, admission, next_dispatch, workspace, restarted.executor_instance_id, nonce]
            body = b"lensnode.run_start_v2:" + json.dumps(identity).encode()
            proof = hmac.digest(b"slv2.test", body, "sha256").hex()
            try:
                assert not restarted.run_stops.record_start(
                    RUN_UUID, "replacement", dispatch, protected_workspace=workspace,
                )
                await send(restarted, "run_start_v2", admission_id=admission, dispatch_id=next_dispatch, start_proof=proof)
                assert RUN_UUID not in restarted.running_tasks
                assert len(restarted.run_stops.started(RUN_UUID)) == 1
                await send(restarted, "run_cancel", confirm_stopped=True, dispatch_stops=[{
                    "dispatch_id": dispatch, "workspace_id": workspace, "executor_instance_id": "original",
                }])
                assert not dispatch_stop_frames(restarted)
                process.kill()
                process.wait(timeout=5)
                await wait_for(lambda: dispatch_stop_frames(restarted))
                evidence = dispatch_stop_frames(restarted)[0]
                assert evidence["dispatch_id"] == dispatch
                assert evidence["executor_instance_id"] == "original"
            finally:
                close(restarted)

        asyncio.run(exercise())
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()


def test_cancel_before_dispatch_confirms_fence_for_bound_workspace(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        dispatch_id = str(uuid.uuid4())
        workspace_id = client.run_stops.workspace_id
        target = {
            "dispatch_id": dispatch_id,
            "executor_instance_id": "original-executor",
            "workspace_id": workspace_id,
        }
        await send(client, "run_cancel", confirm_stopped=True, dispatch_stops=[target])
        await wait_for(lambda: dispatch_stop_frames(client))
        confirmation = dispatch_stop_frames(client)[0]
        assert confirmation["dispatch_id"] == dispatch_id
        assert confirmation["executor_instance_id"] == "original-executor"
        assert confirmation["workspace_id"] == workspace_id
        assert confirmation["stop_confirmed_at"]
        assert client.run_stops.started(RUN_UUID) == []
        await send(client, "run_start", dispatch_id=dispatch_id)
        assert RUN_UUID not in client.running_tasks
        close(client)

        restarted = make_client(tmp_path)
        restarted._restore_pending_run_stop_frames()
        assert dispatch_stop_frames(restarted) == [confirmation]
        await send(restarted, "run_start", dispatch_id=dispatch_id)
        assert RUN_UUID not in restarted.running_tasks
        await send(
            restarted, "run_dispatch_stopped_ack", dispatch_id=dispatch_id,
            stop_confirmed_at=confirmation["stop_confirmed_at"],
        )
        restarted._outbox.clear()
        restarted._restore_pending_run_stop_frames()
        assert not dispatch_stop_frames(restarted)
        close(restarted)

    asyncio.run(exercise())


def test_dispatch_stop_confirmation_ignores_other_workspaces_and_waits_for_worker(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        entered = asyncio.Event()
        release = asyncio.Event()

        async def execute(command, emit):
            del command, emit
            client.executor._track_pending_worker(RUN_UUID, asyncio.create_task(release.wait()))
            entered.set()
            await asyncio.Event().wait()

        client.executor.execute = execute
        dispatch_id = str(uuid.uuid4())
        await send(client, "run_start", dispatch_id=dispatch_id)
        task = client.running_tasks[RUN_UUID]
        await asyncio.wait_for(entered.wait(), 2)
        target = {
            "dispatch_id": dispatch_id,
            "executor_instance_id": client.executor_instance_id,
            "workspace_id": client.run_stops.workspace_id,
        }
        other = {**target, "dispatch_id": str(uuid.uuid4()), "workspace_id": str(uuid.uuid4())}
        await send(client, "run_cancel", confirm_stopped=True, dispatch_stops=[target, other])
        await asyncio.sleep(0.02)
        assert not dispatch_stop_frames(client)
        release.set()
        await asyncio.gather(task, return_exceptions=True)
        await wait_for(lambda: dispatch_stop_frames(client))
        assert [item["dispatch_id"] for item in dispatch_stop_frames(client)] == [dispatch_id]
        close(client)

    asyncio.run(exercise())


def test_dispatch_stop_rejects_a_different_locally_recorded_executor(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        dispatch_id = str(uuid.uuid4())
        assert client.run_stops.record_start(RUN_UUID, "other-executor", dispatch_id)
        target = {
            "dispatch_id": dispatch_id,
            "executor_instance_id": "original-executor",
            "workspace_id": client.run_stops.workspace_id,
        }
        await send(client, "run_cancel", confirm_stopped=True, dispatch_stops=[target])
        await asyncio.gather(*client._run_stop_waiters.values())
        assert not dispatch_stop_frames(client)
        assert not client.run_stops.confirmed_dispatch_frames()
        close(client)

        restarted = make_client(tmp_path)
        await send(restarted, "run_cancel", confirm_stopped=True, dispatch_stops=[target])
        await asyncio.gather(*restarted._run_stop_waiters.values())
        assert not dispatch_stop_frames(restarted)
        assert not restarted.run_stops.confirmed_dispatch_frames()
        close(restarted)

    asyncio.run(exercise())


def test_dispatch_stop_checks_the_target_and_ambiguous_legacy_starts(tmp_path):
    store = RunStopStore(tmp_path)
    dispatch_id = str(uuid.uuid4())
    other_dispatch_id = str(uuid.uuid4())
    assert store.record_start(RUN_UUID, "original-executor", dispatch_id)
    assert store.record_start(RUN_UUID, "other-executor", other_dispatch_id)
    store.fence(RUN_UUID)
    store.request_dispatch_stops(RUN_UUID, [
        {"dispatch_id": dispatch_id, "executor_instance_id": "original-executor"},
    ])
    store.confirm_dispatch_stops(RUN_UUID, store.workspace_id, "2026-01-01T00:00:00+00:00")
    assert [frame["dispatch_id"] for _, frame in store.confirmed_dispatch_frames()] == [dispatch_id]

    legacy_run = str(uuid.uuid4())
    assert store.record_start(legacy_run, "legacy-executor")
    store.fence(legacy_run)
    store.request_dispatch_stops(legacy_run, [
        {"dispatch_id": other_dispatch_id, "executor_instance_id": "original-executor"},
    ])
    store.confirm_dispatch_stops(legacy_run, store.workspace_id, "2026-01-01T00:00:00+00:00")
    assert len(store.confirmed_dispatch_frames()) == 1


def test_dispatch_stop_redelivery_does_not_starve_behind_old_confirmation(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        client._outbox_max = 1
        client.run_stops.fence("old-run", {
            "type": "run_stopped", "run_uuid": "old-run", "stop_confirmed_at": "2026-01-01T00:00:00+00:00",
        })
        target = {
            "dispatch_id": str(uuid.uuid4()),
            "executor_instance_id": "instance",
            "workspace_id": client.run_stops.workspace_id,
        }
        await send(client, "run_cancel", confirm_stopped=True, dispatch_stops=[target])
        await wait_for(lambda: client.run_stops.confirmed_dispatch_frames())
        client._outbox.clear()
        delivered = []
        for _ in range(4):
            client._restore_pending_run_stop_frames()
            delivered.extend(item["type"] for item in client._outbox)
            client._outbox.clear()
        assert "run_stopped" in delivered
        assert "run_dispatch_stopped" in delivered
        close(client)

    asyncio.run(exercise())


def test_restoring_both_stop_types_respects_outbox_capacity(tmp_path):
    client = make_client(tmp_path)
    client._outbox_max = 2
    for run_uuid in ("first", "second"):
        client.run_stops.fence(run_uuid, {
            "type": "run_stopped", "run_uuid": run_uuid,
            "stop_confirmed_at": "2026-01-01T00:00:00+00:00",
        })
    client.run_stops.request_dispatch_stops("dispatch-run", [{
        "dispatch_id": str(uuid.uuid4()), "executor_instance_id": "instance",
    }])
    client.run_stops.confirm_dispatch_stops(
        "dispatch-run", client.run_stops.workspace_id, "2026-01-01T00:00:00+00:00"
    )
    client._restore_dispatch_stops_first = True

    client._restore_pending_run_stop_frames()

    assert len(client._outbox) == 2
    assert {frame["type"] for frame in client._outbox} == {"run_stopped", "run_dispatch_stopped"}
    close(client)


async def wait_for(condition):
    async def wait():
        while not condition():
            await asyncio.sleep(0)

    await asyncio.wait_for(wait(), 2)


def wait_for_process_ready(process):
    readable, _, _ = select.select([process.stdout], [], [], 5)
    assert readable and process.stdout.readline().strip() == "ready"


def close(client):
    client.gateway_http_client.close()
    client.plugin_http_pool.close()


def test_confirmation_is_redelivered_after_reconnect_and_restart_until_ack(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        confirmation = {
            "type": "run_stopped",
            "run_uuid": RUN_UUID,
            "executor_instance_id": "instance",
            "stop_confirmed_at": "2026-01-01T00:00:00+00:00",
        }
        client.run_stops.fence(RUN_UUID, confirmation)
        client._restore_pending_run_stop_frames()
        assert frames(client) == [confirmation]
        client._outbox.clear()
        client._restore_pending_run_stop_frames()
        assert frames(client) == [confirmation]
        client._restore_pending_run_stop_frames()
        assert frames(client) == [confirmation]
        close(client)

        restarted = make_client(tmp_path)
        restarted._restore_pending_run_stop_frames()
        assert frames(restarted) == [confirmation]
        await send(restarted, "run_stopped_ack", stop_confirmed_at="wrong")
        assert frames(restarted) == [confirmation]
        await send(restarted, "run_stopped_ack", stop_confirmed_at=confirmation["stop_confirmed_at"])
        assert not frames(restarted)
        restarted._restore_pending_run_stop_frames()
        assert not frames(restarted)
        close(restarted)

        again = make_client(tmp_path)
        again._restore_pending_run_stop_frames()
        assert not frames(again)
        assert again.run_stops.get(RUN_UUID)["frame"] == confirmation
        close(again)

    asyncio.run(exercise())


def test_acknowledgement_storage_failure_keeps_confirmation_pending(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        confirmation = {
            "type": "run_stopped",
            "run_uuid": RUN_UUID,
            "executor_instance_id": "instance",
            "stop_confirmed_at": "2026-01-01T00:00:00+00:00",
        }
        client.run_stops.fence(RUN_UUID, confirmation)
        client._restore_pending_run_stop_frames()
        with patch.object(client.run_stops, "acknowledge", side_effect=sqlite3.OperationalError("unavailable")):
            await send(client, "run_stopped_ack", stop_confirmed_at=confirmation["stop_confirmed_at"])
        assert frames(client) == [confirmation]
        close(client)

        restarted = make_client(tmp_path)
        restarted._restore_pending_run_stop_frames()
        assert frames(restarted) == [confirmation]
        close(restarted)

    asyncio.run(exercise())


def test_redelivery_is_bounded_and_rotates_through_unacknowledged_frames(tmp_path):
    client = make_client(tmp_path)
    client._outbox_max = 2
    for index in range(3):
        run_uuid = f"run-{index}"
        client.run_stops.fence(run_uuid, {
            "type": "run_stopped",
            "run_uuid": run_uuid,
            "stop_confirmed_at": "2026-01-01T00:00:00+00:00",
        })
    client._restore_pending_run_stop_frames()
    assert [frame["run_uuid"] for frame in frames(client)] == ["run-0", "run-1"]
    client._restore_pending_run_stop_frames()
    assert len(client._outbox) == 2
    client._outbox.clear()
    client._restore_pending_run_stop_frames()
    assert [frame["run_uuid"] for frame in frames(client)] == ["run-2"]
    client._outbox.clear()
    client._restore_pending_run_stop_frames()
    assert [frame["run_uuid"] for frame in frames(client)] == ["run-0", "run-1"]
    close(client)


def test_heartbeat_retries_a_confirmation_after_a_lost_ack(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        client.config.heartbeat_interval_s = 0.001
        confirmation = {
            "type": "run_stopped",
            "run_uuid": RUN_UUID,
            "stop_confirmed_at": "2026-01-01T00:00:00+00:00",
        }
        client.run_stops.fence(RUN_UUID, confirmation)

        def stop_after_tick(_workspace):
            client.stopping.set()
            return []

        with patch("lensnode.main.available_dirs", side_effect=stop_after_tick):
            await client._heartbeat_loop()
        assert frames(client) == [confirmation]
        close(client)

    asyncio.run(exercise())


def test_absent_cancel_fences_delayed_start_but_does_not_claim_stop(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        await send(client, "run_cancel", confirm_stopped=True)
        await asyncio.sleep(0.01)
        assert not frames(client)
        close(client)

        restarted = make_client(tmp_path)
        with patch.object(restarted.executor, "execute") as execute:
            await send(restarted, "run_start")
            await asyncio.sleep(0.01)
            assert RUN_UUID not in restarted.running_tasks
            execute.assert_not_called()
        assert not frames(restarted)
        await send(restarted, "run_cancel", confirm_stopped=True)
        await asyncio.sleep(0.01)
        assert not frames(restarted)
        close(restarted)

    asyncio.run(exercise())


def test_cancel_waits_for_the_actual_worker_and_fences_duplicate_starts(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        entered = asyncio.Event()
        release = asyncio.Event()
        calls = []

        async def execute(command, emit):
            del command, emit
            calls.append(RUN_UUID)
            client.executor._track_pending_worker(RUN_UUID, asyncio.create_task(release.wait()))
            entered.set()
            await asyncio.Event().wait()

        client.executor.execute = execute
        await send(client, "run_start")
        task = client.running_tasks[RUN_UUID]
        await asyncio.wait_for(entered.wait(), 2)
        await send(client, "run_cancel", confirm_stopped=True)
        await send(client, "run_start")
        await send(client, "run_cancel", confirm_stopped=True)
        await asyncio.sleep(0.01)
        assert not frames(client)
        assert calls == [RUN_UUID]
        release.set()
        await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 2)
        await wait_for(lambda: frames(client))
        first = frames(client)[0]
        assert first["run_uuid"] == RUN_UUID
        assert first["stop_confirmed_at"]
        assert first["executor_instance_id"]
        assert RUN_UUID not in client.running_tasks
        await send(client, "run_start")
        await wait_for(lambda: len(frames(client)) >= 2)
        assert calls == [RUN_UUID]
        close(client)
        restarted = make_client(tmp_path)
        await send(restarted, "run_cancel", confirm_stopped=True)
        await wait_for(lambda: frames(restarted))
        assert frames(restarted)[0] == first
        close(restarted)

    asyncio.run(exercise())


def test_cancel_before_coroutine_starts_confirms_only_after_cleanup(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        await send(client, "run_start")
        task = client.running_tasks[RUN_UUID]
        await send(client, "run_cancel", confirm_stopped=True)
        await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 2)
        await wait_for(lambda: frames(client))
        assert RUN_UUID not in client.running_tasks
        close(client)

    asyncio.run(exercise())


def test_legacy_cancellation_does_not_create_a_fence_or_confirmation(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        await send(client, "run_cancel")
        assert not frames(client)
        assert not (tmp_path / ".lensnode" / "run-stops.sqlite3").exists()
        close(client)

    asyncio.run(exercise())


def test_failed_fence_never_reports_stopped(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        with patch.object(client.run_stops, "fence", side_effect=sqlite3.OperationalError("unavailable")):
            await send(client, "run_cancel", confirm_stopped=True)
        assert not frames(client)
        close(client)

    asyncio.run(exercise())


def test_failed_confirmation_write_can_be_retried_after_worker_stops(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        entered = asyncio.Event()
        release = asyncio.Event()

        async def execute(command, emit):
            del command, emit
            client.executor._track_pending_worker(RUN_UUID, asyncio.create_task(release.wait()))
            entered.set()
            await asyncio.Event().wait()

        client.executor.execute = execute
        store = client.run_stops
        persist = store.fence

        def fail_confirmation_once(run_uuid, frame=None):
            if frame is not None:
                raise sqlite3.OperationalError("unavailable")
            return persist(run_uuid, frame)

        with patch.object(store, "fence", side_effect=fail_confirmation_once):
            await send(client, "run_start")
            task = client.running_tasks[RUN_UUID]
            await asyncio.wait_for(entered.wait(), 2)
            await send(client, "run_cancel", confirm_stopped=True)
            release.set()
            await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 2)
            await wait_for(lambda: RUN_UUID not in client._run_stop_waiters)
            assert not frames(client)

        await send(client, "run_cancel", confirm_stopped=True)
        await wait_for(lambda: frames(client))
        first = frames(client)[0]
        close(client)

        restarted = make_client(tmp_path)
        await send(restarted, "run_cancel", confirm_stopped=True)
        await wait_for(lambda: frames(restarted))
        assert frames(restarted)[0] == first
        close(restarted)

    asyncio.run(exercise())


def test_failed_initial_fence_blocks_late_start_and_preserves_stop_evidence(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        entered = asyncio.Event()
        release = asyncio.Event()
        calls = []

        async def execute(command, emit):
            del command, emit
            calls.append(RUN_UUID)
            client.executor._track_pending_worker(RUN_UUID, asyncio.create_task(release.wait()))
            entered.set()
            await asyncio.Event().wait()

        client.executor.execute = execute
        store = client.run_stops
        await send(client, "run_start")
        task = client.running_tasks[RUN_UUID]
        await asyncio.wait_for(entered.wait(), 2)
        with patch.object(store, "fence", side_effect=sqlite3.OperationalError("unavailable")):
            await send(client, "run_cancel", confirm_stopped=True)
            release.set()
            await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 2)
            await wait_for(lambda: RUN_UUID not in client._run_stop_waiters)
            await send(client, "run_start")
            await asyncio.sleep(0.01)
            assert calls == [RUN_UUID]
            assert not frames(client)

        await send(client, "run_cancel", confirm_stopped=True)
        await wait_for(lambda: frames(client))
        assert calls == [RUN_UUID]
        close(client)

    asyncio.run(exercise())


def test_late_start_retries_a_failed_cancellation_fence(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        entered = asyncio.Event()

        async def execute(command, emit):
            del command, emit
            entered.set()
            await asyncio.Event().wait()

        client.executor.execute = execute
        await send(client, "run_start", dispatch_id="dispatch")
        task = client.running_tasks[RUN_UUID]
        await asyncio.wait_for(entered.wait(), 2)
        with patch.object(client.run_stops, "fence", side_effect=sqlite3.OperationalError("unavailable")):
            await send(client, "run_cancel", confirm_stopped=True)
            await asyncio.gather(task, return_exceptions=True)
            await wait_for(lambda: RUN_UUID not in client._run_stop_waiters)

        await send(client, "run_start", dispatch_id="late-dispatch")
        await wait_for(lambda: frames(client))
        assert RUN_UUID not in client.running_tasks
        assert client.run_stops.get(RUN_UUID)["frame"] == frames(client)[0]
        assert frames(client)[0]["started_executions"][0]["dispatch_id"] == "dispatch"
        close(client)

    asyncio.run(exercise())


def test_cancel_of_missing_wrapper_does_not_cleanup_while_worker_is_active(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        release = asyncio.Event()
        worker = asyncio.create_task(release.wait())
        client.executor._track_pending_worker(RUN_UUID, worker)
        with patch("lensnode.main.cleanup_run_checkpoint") as checkpoint, patch(
            "lensnode.main.cleanup_run_runtime_resources"
        ) as resources, patch(
            "lensnode.executor.cleanup_run_checkpoint", checkpoint
        ), patch("lensnode.executor.cleanup_run_runtime_resources", resources):
            await send(client, "run_cancel", confirm_stopped=True)
            await asyncio.sleep(0)
            assert not frames(client)
            checkpoint.assert_not_called()
            resources.assert_not_called()
            release.set()
            await wait_for(lambda: frames(client) and checkpoint.called and resources.called)
        close(client)

    asyncio.run(exercise())


def test_restarted_node_does_not_confirm_unfinished_old_worker(tmp_path):
    async def exercise():
        old = make_client(tmp_path)
        release = asyncio.Event()
        entered = asyncio.Event()

        async def execute(command, emit):
            del command, emit
            old.executor._track_pending_worker(RUN_UUID, asyncio.create_task(release.wait()))
            entered.set()
            await asyncio.Event().wait()

        old.executor.execute = execute
        await send(old, "run_start")
        task = old.running_tasks[RUN_UUID]
        await asyncio.wait_for(entered.wait(), 2)
        await send(old, "run_cancel", confirm_stopped=True)

        restarted = make_client(tmp_path)
        await send(restarted, "run_cancel", confirm_stopped=True)
        await asyncio.sleep(0.01)
        assert not frames(restarted)
        release.set()
        await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 2)
        await wait_for(lambda: frames(old))
        await send(restarted, "run_cancel", confirm_stopped=True)
        await wait_for(lambda: frames(restarted))
        assert frames(restarted)[0] == frames(old)[0]
        close(old)
        close(restarted)

    asyncio.run(exercise())


def test_confirmation_waits_for_same_run_on_another_node_process(tmp_path):
    async def exercise():
        first = make_client(tmp_path)
        second = make_client(tmp_path)
        first_entered = asyncio.Event()
        second_entered = asyncio.Event()
        first_release = asyncio.Event()
        second_release = asyncio.Event()

        def execute_for(client, entered, release):
            async def execute(command, emit):
                del command, emit
                client.executor._track_pending_worker(RUN_UUID, asyncio.create_task(release.wait()))
                entered.set()
                await asyncio.Event().wait()

            return execute

        first.executor.execute = execute_for(first, first_entered, first_release)
        second.executor.execute = execute_for(second, second_entered, second_release)
        await send(first, "run_start")
        await send(second, "run_start")
        first_task = first.running_tasks[RUN_UUID]
        second_task = second.running_tasks[RUN_UUID]
        await asyncio.wait_for(first_entered.wait(), 2)
        await asyncio.wait_for(second_entered.wait(), 2)
        await send(first, "run_cancel", confirm_stopped=True)
        first_release.set()
        await asyncio.wait_for(asyncio.gather(first_task, return_exceptions=True), 2)
        await asyncio.sleep(0.05)
        assert not frames(first)

        await send(second, "run_cancel", confirm_stopped=True)
        second_release.set()
        await asyncio.wait_for(asyncio.gather(second_task, return_exceptions=True), 2)
        await wait_for(lambda: frames(first) and frames(second))
        assert frames(first)[0] == frames(second)[0]
        close(first)
        close(second)

    asyncio.run(exercise())


def test_execution_lock_is_released_if_node_process_is_killed(tmp_path):
    code = (
        "import sys, time; from lensnode.run_stop import RunStopStore; "
        "lock = RunStopStore(sys.argv[1]).acquire_run_lock(sys.argv[2]); "
        "print('ready', flush=True); time.sleep(60)"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path), RUN_UUID],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    store = RunStopStore(tmp_path)
    try:
        wait_for_process_ready(process)
        assert store.acquire_run_lock(RUN_UUID, exclusive=True) is None
        process.kill()
        process.wait(timeout=5)
        lock = store.acquire_run_lock(RUN_UUID, exclusive=True)
        assert lock is not None
        lock.release()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()


def test_restarted_node_confirms_a_killed_process_from_durable_start_evidence(tmp_path):
    code = (
        "import sys, time; from lensnode.run_stop import RunStopStore; "
        "store = RunStopStore(sys.argv[1]); lock = store.acquire_run_lock(sys.argv[2]); "
        "store.record_start(sys.argv[2], 'original-process', 'original-dispatch'); "
        "print('ready', flush=True); time.sleep(60)"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path), RUN_UUID],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        wait_for_process_ready(process)

        async def exercise():
            client = make_client(tmp_path)
            await send(client, "run_cancel", confirm_stopped=True)
            await asyncio.sleep(0.05)
            assert not frames(client)
            process.kill()
            process.wait(timeout=5)
            await wait_for(lambda: frames(client))
            assert frames(client)[0]["started_executions"] == [
                {"executor_instance_id": "original-process", "dispatch_id": "original-dispatch"}
            ]
            close(client)

        asyncio.run(exercise())
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()
        process.stderr.close()


def test_fence_prevents_recording_a_late_execution(tmp_path):
    store = RunStopStore(tmp_path)
    store.fence(RUN_UUID)
    assert not store.record_start(RUN_UUID, "late-process", "late-dispatch")
    assert not store.started(RUN_UUID)


def test_stop_evidence_includes_each_recorded_execution(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        store = client.run_stops
        assert store.record_start(RUN_UUID, "process-1", "dispatch-1")
        assert store.record_start(RUN_UUID, "process-2", "dispatch-2")
        assert store.record_start(RUN_UUID, "process-1", "dispatch-1")
        await send(client, "run_cancel", confirm_stopped=True)
        await wait_for(lambda: frames(client))
        assert frames(client)[0]["started_executions"] == [
            {"executor_instance_id": "process-1", "dispatch_id": "dispatch-1"},
            {"executor_instance_id": "process-2", "dispatch_id": "dispatch-2"},
        ]
        close(client)

    asyncio.run(exercise())


def test_workspace_identity_survives_store_reopen(tmp_path):
    first = RunStopStore(tmp_path)
    first_id = first.workspace_id

    reopened = RunStopStore(tmp_path)

    assert uuid.UUID(first_id)
    assert reopened.workspace_id == first_id


def test_workspace_identity_is_distinct_for_different_paths(tmp_path):
    first = RunStopStore(tmp_path / "one")
    second = RunStopStore(tmp_path / "two")

    assert first.workspace_id != second.workspace_id


def test_concurrent_first_connections_share_workspace_identity(tmp_path):
    with ThreadPoolExecutor(max_workers=8) as executor:
        identities = list(executor.map(lambda _: RunStopStore(tmp_path).workspace_id, range(8)))

    assert len(set(identities)) == 1
    assert RunStopStore(tmp_path).workspace_id == identities[0]


def test_invalid_workspace_identity_is_not_replaced(tmp_path):
    store = RunStopStore(tmp_path)
    store.workspace_id
    with sqlite3.connect(store.path) as connection:
        connection.execute("UPDATE metadata SET value = 'invalid' WHERE key = 'workspace_id'")

    try:
        RunStopStore(tmp_path).workspace_id
    except ValueError:
        pass
    else:
        raise AssertionError("invalid workspace identity was accepted")


def test_workspace_identity_is_reported_in_connection_and_stop(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        client.config.control_ws_url = "ws://example.test/ws"
        client.config.token = "test-token"
        params = parse_qs(urlsplit(client._ws_url()).query)
        workspace_id = RunStopStore(tmp_path).workspace_id
        assert params["workspace_id"] == [workspace_id]

        async def execute(command, emit):
            del command, emit
            await asyncio.Event().wait()

        client.executor.execute = execute
        await send(client, "run_start", dispatch_id=str(uuid.uuid4()))
        task = client.running_tasks[RUN_UUID]
        await send(client, "run_cancel", confirm_stopped=True)
        await asyncio.gather(task, return_exceptions=True)
        await wait_for(lambda: frames(client))
        assert frames(client)[0]["workspace_id"] == workspace_id
        close(client)

    asyncio.run(exercise())


def test_resume_waits_for_active_older_dispatch_without_claiming_it(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        entered = asyncio.Event()
        release = asyncio.Event()

        async def execute(command, emit):
            del command, emit
            entered.set()
            await release.wait()

        client.executor.execute = execute
        await send(client, "run_start", dispatch_id="original-dispatch")
        task = client.running_tasks[RUN_UUID]
        await asyncio.wait_for(entered.wait(), 2)
        await send(client, "run_start", dispatch_id="resumed-dispatch", resume=True)
        assert not any(
            item.get("type") == "run_admitted" and item.get("dispatch_id") == "resumed-dispatch"
            for item in client._outbox
        )
        assert any(
            item.get("type") == "run_done"
            and item.get("dispatch_id") == "resumed-dispatch"
            and item.get("error") == "LENSNODE_BUSY"
            for item in client._outbox
        )
        await send(client, "run_cancel", confirm_stopped=True)
        release.set()
        await asyncio.gather(task, return_exceptions=True)
        await wait_for(lambda: frames(client))
        assert {item["dispatch_id"] for item in frames(client)[0]["started_executions"]} == {
            "original-dispatch",
        }
        close(client)

    asyncio.run(exercise())


def test_start_fails_closed_when_execution_lock_is_unavailable(tmp_path):
    async def exercise():
        client = make_client(tmp_path)
        with patch.object(client.run_stops, "acquire_run_lock", side_effect=OSError("unavailable")):
            await send(client, "run_start")
        assert RUN_UUID not in client.running_tasks
        assert not frames(client)
        close(client)

    asyncio.run(exercise())


def test_cancellation_cleanup_waits_for_another_active_node_process(tmp_path):
    async def exercise():
        active = make_client(tmp_path)
        observer = make_client(tmp_path)
        entered = asyncio.Event()
        release = asyncio.Event()

        async def execute(command, emit):
            del command, emit
            entered.set()
            await release.wait()

        active.executor.execute = execute
        await send(active, "run_start")
        task = active.running_tasks[RUN_UUID]
        await asyncio.wait_for(entered.wait(), 2)
        with patch("lensnode.main.cleanup_run_checkpoint") as checkpoint, patch(
            "lensnode.executor.cleanup_run_checkpoint", checkpoint
        ), patch("lensnode.main.cleanup_run_runtime_resources") as resources, patch(
            "lensnode.executor.cleanup_run_runtime_resources", resources
        ):
            await send(observer, "run_cancel", confirm_stopped=True)
            await asyncio.sleep(0.05)
            checkpoint.assert_not_called()
            resources.assert_not_called()
            assert not frames(observer)
            release.set()
            await asyncio.wait_for(task, 2)
            await wait_for(lambda: checkpoint.called and resources.called)
        close(active)
        close(observer)

    asyncio.run(exercise())
