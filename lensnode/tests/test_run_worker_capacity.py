"""Ensure local Run capacity follows the lifetime of the actual worker."""

import asyncio
import json
import threading
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from lensnode.agent_runtime.runtime import LensDeepAgentRuntime
from lensnode.executor import _cleanup_after_cancelled_worker
from lensnode.main import LensNodeClient


def make_client():
    return LensNodeClient(SimpleNamespace(name="capacity-test", request_timeout_s=10, max_concurrent_runs=1))


async def wait_until(predicate):
    async def wait():
        while not predicate():
            await asyncio.sleep(0)

    await asyncio.wait_for(wait(), 2)


def test_timed_out_worker_keeps_capacity_until_it_stops():
    async def exercise():
        client = make_client()
        release = asyncio.Event()
        started = []

        async def execute(command, emit):
            del emit
            started.append(command["run_uuid"])
            if command["run_uuid"] == "first":
                worker = asyncio.create_task(release.wait())
                client.executor._track_pending_worker("first", worker)

        client.executor.execute = execute
        await client._start_command({"run_uuid": "first"})
        await wait_until(lambda: started == ["first"])
        await client._start_command({"run_uuid": "second"})
        await asyncio.sleep(0.01)
        assert started == ["first"]
        assert "first" in client._reported_active_runs()
        release.set()
        await wait_until(lambda: started == ["first", "second"])
        await asyncio.gather(*list(client.running_tasks.values()))
        client.gateway_http_client.close()
        client.plugin_http_pool.close()

    asyncio.run(exercise())


def test_cancelled_run_waits_only_for_its_own_worker_despite_repeated_cancel():
    async def exercise():
        client = make_client()
        release = asyncio.Event()
        unrelated_release = asyncio.Event()
        entered = asyncio.Event()
        workers = {}

        async def execute(command, emit):
            del command, emit
            workers["first"] = asyncio.create_task(release.wait())
            workers["unrelated"] = asyncio.create_task(unrelated_release.wait())
            client.executor._track_pending_worker("first", workers["first"])
            client.executor._track_pending_worker("unrelated", workers["unrelated"])
            entered.set()
            await asyncio.Event().wait()

        client.executor.execute = execute
        await client._start_command({"run_uuid": "first"})
        task = client.running_tasks["first"]
        await asyncio.wait_for(entered.wait(), 2)
        await client._handle_message(json.dumps({"type": "run_cancel", "run_uuid": "first"}))
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
        assert "first" in client._reported_active_runs()
        assert not workers["first"].done()
        assert not workers["unrelated"].done()
        release.set()
        await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 2)
        assert "first" not in client.running_tasks
        assert not unrelated_release.is_set()
        unrelated_release.set()
        await client.executor.drain_pending_workers()
        client.gateway_http_client.close()
        client.plugin_http_pool.close()

    asyncio.run(exercise())


def test_repeated_cancellation_during_queue_release_does_not_leak_capacity():
    async def exercise():
        client = make_client()
        entered = asyncio.Event()
        finish = asyncio.Event()
        releasing = asyncio.Event()
        started = []
        release_capacity = client.execution_queue.release

        async def observe_release(execution_class):
            releasing.set()
            await release_capacity(execution_class)

        client.execution_queue.release = observe_release

        async def execute(command, emit):
            del emit
            started.append(command["run_uuid"])
            if command["run_uuid"] == "first":
                entered.set()
                await finish.wait()

        client.executor.execute = execute
        await client._start_command({"run_uuid": "first"})
        task = client.running_tasks["first"]
        await asyncio.wait_for(entered.wait(), 2)
        async with client.execution_queue._lock:
            finish.set()
            await asyncio.wait_for(releasing.wait(), 2)
            task.cancel()
            await asyncio.sleep(0)
            task.cancel()
        await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 2)
        await client._start_command({"run_uuid": "second"})
        await wait_until(lambda: started == ["first", "second"])
        await asyncio.gather(*list(client.running_tasks.values()))
        client.gateway_http_client.close()
        client.plugin_http_pool.close()

    asyncio.run(exercise())


def test_cancel_before_run_coroutine_starts_clears_tracking(tmp_path):
    async def exercise():
        client = make_client()
        client.config.workspace_path = str(tmp_path)
        await client._start_command({"run_uuid": "first"})
        task = client.running_tasks["first"]
        with patch("lensnode.main.cleanup_run_checkpoint") as checkpoint, patch(
            "lensnode.main.cleanup_run_runtime_resources"
        ) as resources, patch("lensnode.executor.cleanup_run_checkpoint", checkpoint), patch(
            "lensnode.executor.cleanup_run_runtime_resources", resources
        ):
            await client._handle_message(json.dumps({"type": "run_cancel", "run_uuid": "first"}))
            await asyncio.gather(task, return_exceptions=True)
            await wait_until(lambda: checkpoint.called and resources.called)
            assert "first" not in client.running_tasks
            assert "first" not in client.running_commands
            checkpoint.assert_called_once_with("first", str(tmp_path))
            resources.assert_called_once_with(str(tmp_path), "first")
        client.gateway_http_client.close()
        client.plugin_http_pool.close()

    asyncio.run(exercise())


def test_cancelling_cleanup_does_not_cancel_the_worker_or_block_shutdown(tmp_path):
    async def exercise():
        release = asyncio.Event()
        worker = asyncio.create_task(release.wait())
        cleanup = asyncio.create_task(
            _cleanup_after_cancelled_worker(worker, "first", str(tmp_path))
        )
        try:
            await asyncio.sleep(0)
            cleanup.cancel()
            done, _ = await asyncio.wait({cleanup}, timeout=1)
            assert cleanup in done
            assert cleanup.cancelled()
            assert not worker.done()
        finally:
            release.set()
            await asyncio.gather(worker, cleanup, return_exceptions=True)

    asyncio.run(exercise())


def test_unstarted_run_releases_execution_lock_if_cleanup_fails(tmp_path):
    async def exercise():
        client = make_client()
        client.config.workspace_path = str(tmp_path)
        await client._start_command({"run_uuid": "first"})
        task = client.running_tasks["first"]
        client.running_commands["first"]["_explicit_cancel"] = True
        with patch.object(client.executor, "defer_cleanup_until_worker_stops", side_effect=OSError("unavailable")):
            with pytest.raises(OSError, match="unavailable"):
                client._clear_unstarted_command("first", task)
        assert "first" not in client._run_execution_locks
        lock = client.run_stops.acquire_run_lock("first", exclusive=True)
        assert lock is not None
        lock.release()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        client.gateway_http_client.close()
        client.plugin_http_pool.close()

    asyncio.run(exercise())


def test_runtime_cancellation_waits_for_the_actual_worker_thread():
    async def exercise():
        started = threading.Event()
        release = threading.Event()
        cancelled = threading.Event()
        runtime = LensDeepAgentRuntime(SimpleNamespace())

        def answer_sync(*_args):
            started.set()
            release.wait()
            return {}

        runtime._answer_sync = answer_sync
        task = asyncio.create_task(runtime.answer({}, cancel_event=cancelled))
        try:
            await wait_until(started.is_set)
            task.cancel()
            await asyncio.sleep(0.01)
            task.cancel()
            await asyncio.sleep(0.01)
            assert not task.done()
            assert cancelled.is_set()
        finally:
            release.set()
            await asyncio.gather(task, return_exceptions=True)
        assert task.cancelled()

    asyncio.run(exercise())


def test_runtime_propagates_a_worker_cancellation_without_spinning():
    async def exercise():
        runtime = LensDeepAgentRuntime(SimpleNamespace())

        def answer_sync(*_args):
            raise asyncio.CancelledError

        runtime._answer_sync = answer_sync
        task = asyncio.create_task(runtime.answer({}))
        done, _ = await asyncio.wait({task}, timeout=1)
        assert task in done
        assert task.cancelled()

    asyncio.run(exercise())
