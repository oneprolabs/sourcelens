import asyncio
import base64
import collections
from contextvars import copy_context
import hmac
import json
import logging
from pathlib import Path
import os
import signal
import shutil
import sqlite3
import threading
import uuid
from urllib.parse import urlencode

import httpx
from websockets.asyncio.client import connect

from .acp_runtime import acp_runtime_available
from .acp_subscription import SUBSCRIPTION_LABEL, dedicated_subscription_node, probe_subscription
from .agent_runtime.testplanit_automation import testplanit_automation_available
from .checkpoint import (
    checkpoint_enabled,
    checkpoint_ttl_hours,
    close_checkpoint_saver,
    cleanup_expired_checkpoints,
    cleanup_run_checkpoint,
    get_checkpoint_saver,
)
from .config import load_config
from .conversion_stop import ConversionStopStore
from .datasource_sync import DataSourceSyncError
from .datasource_sync import append_managed_upload_chunk
from .datasource_sync import cleanup_managed_upload
from .datasource_sync import convert_managed_workspace
from .datasource_sync import delete_datasource_upload
from .datasource_sync import inspect_datasource_path, list_datasource_files
from .datasource_sync import prepare_managed_upload
from .datasource_sync import sync_datasource
from .datasource_sync import test_datasource_connection
from .datasource_sync import upload_managed_workspace
from .delegation_events import delegation_events
from .execution_queue import ExecutionClass, LensNodeExecutionQueue
from .executor import TASKS, LensNodeExecutor
from .gateway_model import RunCancelledError
from .load_probe import LoopLagProbe
from .logging_utils import (
    elapsed_since,
    format_duration,
    safe_ws_url,
    task_log,
    utc_now,
)
from .path_rules import source_sha256
from .plugin_http import PluginHttpClientPool
from .plugin_package_loader import (
    PluginPackageLoadError,
    load_runtime_contract,
)
from .plugin_runtime import (
    PluginRuntimeError,
    acquire_plugin_lease,
    fetch_plugin_snapshot,
    retrieve_plugin_material,
)
from .runtime_registry import describe_runtimes
from .runtime_resources import (
    cleanup_run_runtime_resources,
    cleanup_stale_runtime_resources,
    delete_skill_cache,
)
from .run_stop import RunStopStore
from .session_datasources import (
    default_datasource_target,
    local_datasource_target,
)
from .session_workspace import cleanup_session
from .tenant_storage import TenantPaths, datasource_command, is_tenant_storage_path, scoped_config, storage_roots
from .tls import create_config_ssl_context
from .tls import warn_if_verification_disabled
from .workspace import available_dirs

LOGGER = logging.getLogger("lensnode")
RUNTIME_CLEANUP_INTERVAL_S = 60 * 60
OUTPUT_FLUSH_INTERVAL_S = 0.5
OUTPUT_BATCH_MAX_CHARS = 32_768
# Datasource progress steps are cumulative snapshots: under outbox pressure we
# keep the newest frame for each (task, step) instead of queueing every item.
# Terminal and failure steps are never coalesced.
DATASOURCE_PROGRESS_STEPS = frozenset(
    {
        "item_skipped",
        "item_started",
        "item_done",
        "scan_progress",
        "scan_folder",
        "sync_progress",
        "conversion_progress",
        "conversion_discovery_progress",
        "repository_started",
    }
)
OUTBOX_COALESCE_WINDOW = 500


class LensNodeClient:
    """Async daemon that connects LensNode to the control plane."""

    def __init__(self, config):
        self.config = config
        if getattr(config, "node_options", ""):
            os.environ["NODE_OPTIONS"] = config.node_options
        runtime_path = getattr(config, "runtime_path", None)
        if runtime_path:
            cleanup_stale_runtime_resources(
                runtime_path,
                max_age_s=int(checkpoint_ttl_hours() * 3600),
            )
        self.ssl_context = create_config_ssl_context(config)
        self.gateway_http_client = httpx.Client(
            timeout=config.request_timeout_s,
            verify=self.ssl_context,
            limits=httpx.Limits(
                max_connections=100,
                max_keepalive_connections=20,
                keepalive_expiry=60.0,
            ),
        )
        self.plugin_http_pool = PluginHttpClientPool(
            timeout=config.request_timeout_s,
            verify=self.ssl_context,
            max_connections=100,
            max_keepalive_connections=20,
            keepalive_expiry=60.0,
        )
        self.executor = LensNodeExecutor(
            config,
            http_client=self.gateway_http_client,
            plugin_http_pool=self.plugin_http_pool,
        )
        self.stopping = asyncio.Event()
        # Set while draining on shutdown/upgrade: stop accepting new runs and
        # stop heartbeating (a heartbeat would flip the node back to ONLINE
        # server-side and undo the DRAINING state). See stop().
        self.draining = asyncio.Event()
        self.websocket = None
        self.connected_at = None
        self.connect_started_at = None
        self.heartbeat_count = 0
        self.last_report_signature = None
        self.running_tasks = {}
        self._background_tasks = set()
        self.admitted_runs = set()
        self.execution_queue = LensNodeExecutionQueue(
            max_standard_concurrency=getattr(
                config,
                "max_concurrent_runs",
                1,
            ),
            max_exclusive_concurrency=getattr(
                config,
                "max_concurrent_datasource_syncs",
                1,
            ),
            exclusive_barrier=True,
        )
        self.datasource_conversion_cancels = {}
        self._conversion_stops = None
        self._run_stops = None
        self._run_stop_waiters = {}
        self._pending_run_stop_frames = {}
        self._run_stop_restore_cursor = 0
        self._dispatch_stop_restore_cursor = 0
        self._restore_dispatch_stops_first = False
        self._unpersisted_run_stops = set()
        self._run_execution_locks = {}
        self.executor_instance_id = uuid.uuid4().hex
        self._run_start_nonce = ""
        self.datasource_upload_cancels = {}
        self.datasource_upload_transfers = {}
        self._datasource_transfer_lock = threading.Lock()
        self.active_datasource_operations = {}
        self._datasource_operations_lock = threading.Lock()
        self.datasource_sync_cancels = {}
        self.running_commands = {}
        self._checkpoint_resume_ready = None
        # Durable outbound buffer, persistent across reconnects. A run started
        # on one connection keeps executing across a blue/green API recycle and
        # emits run_event/run_output/run_done frames while the socket is down;
        # buffering them here (instead of on a per-connection queue that is
        # discarded on disconnect) means the next connection's send loop
        # flushes them rather than losing them. The send loop pops a frame
        # before sending and re-queues it at the front on a mid-send failure,
        # so an outage preserves frames and their order.
        #
        # Bounded so a prolonged outage (run threads keep emitting with no
        # consumer draining) can't grow it without limit and OOM-kill the node
        # — better to drop the oldest frames of one run than to lose every run.
        self._outbox = collections.deque()
        self._outbox_ready = asyncio.Event()
        self._outbox_max = int(os.getenv("LENSNODE_OUTBOX_MAX_FRAMES", "10000"))
        self._outbox_soft_limit = int(
            os.getenv(
                "LENSNODE_OUTBOX_SOFT_LIMIT",
                str(max(200, self._outbox_max // 10)),
            )
        )
        self._outbox_dropped = 0
        self._outbox_coalesced = 0
        self._pending_trace_frames = collections.OrderedDict()
        self._pending_terminal_frames = collections.OrderedDict()
        self._pending_datasource_terminal_frames = collections.OrderedDict()
        self._buffered_output = None
        self._output_flush_handle = None
        # Event-loop responsiveness: the control plane closes the socket when
        # the loop misses a ping budget, so lag is reported with every
        # heartbeat and a stall dumps the stacks that caused it.
        self.load_probe = LoopLagProbe()
        self._send_max_s = 0.0

    def _enqueue_from_thread(self, loop, payload):
        """Schedule an outbound frame while tolerating loop shutdown."""

        if loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._enqueue, payload)
        except (RuntimeError, AttributeError):
            LOGGER.debug(
                "Dropped outbound frame after event loop shutdown",
                exc_info=True,
            )

    def _spawn_background_task(self, coroutine):
        """Run a control-plane operation without blocking frame reception."""

        task = asyncio.create_task(coroutine)
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        return task

    def _enqueue(self, payload):
        """Coalesce adjacent text deltas before the serial control-plane consumer."""

        is_delta = (
            payload.get("type") == "run_output"
            and payload.get("run_uuid")
            and isinstance(payload.get("content_delta"), str)
            and not payload.get("reset")
            and set(payload) <= {"type", "run_uuid", "dispatch_id", "content_delta", "reset"}
        )
        if not is_delta:
            self._flush_buffered_output()
            self._enqueue_frame(payload)
            return
        if self._buffered_output is not None and (
            self._buffered_output["run_uuid"] != payload["run_uuid"]
            or self._buffered_output.get("dispatch_id") != payload.get("dispatch_id")
        ):
            self._flush_buffered_output()
        if self._buffered_output is None:
            self._buffered_output = dict(payload)
            self._output_flush_handle = asyncio.get_running_loop().call_later(
                OUTPUT_FLUSH_INTERVAL_S, self._flush_buffered_output,
            )
        else:
            self._buffered_output["content_delta"] += payload["content_delta"]
        if len(self._buffered_output["content_delta"]) >= OUTPUT_BATCH_MAX_CHARS:
            self._flush_buffered_output()

    def _flush_buffered_output(self):
        """Flush text before any ordering boundary, timeout or shutdown."""

        if self._output_flush_handle is not None:
            self._output_flush_handle.cancel()
            self._output_flush_handle = None
        payload = self._buffered_output
        self._buffered_output = None
        if payload is not None:
            self._enqueue_frame(payload)

    def _enqueue_frame(self, payload):
        """Append an outbound frame to the durable outbox.

        Not coroutine-safe with respect to threads; background run threads
        must schedule it via loop.call_soon_threadsafe(self._enqueue, payload).
        Drops the oldest frame when the buffer is full (see __init__). Safe
        against the send loop: that loop pops its in-flight frame out before
        awaiting, so a drop here never races the frame being sent.
        """

        if payload.get("type") == "run_trace_events":
            for event in payload.get("events") or []:
                sequence = event.get("sequence")
                if isinstance(sequence, int) and not isinstance(
                    sequence,
                    bool,
                ):
                    key = (str(payload.get("run_uuid") or ""), str(payload.get("dispatch_id") or ""), sequence)
                    self._pending_trace_frames[key] = payload
                    self._pending_trace_frames.move_to_end(key)
            while len(self._pending_trace_frames) > self._outbox_max:
                self._pending_trace_frames.popitem(last=False)
        if payload.get("type") == "run_done" and payload.get("run_uuid"):
            payload = {**payload, "node_enqueued_at": payload.get("node_enqueued_at") or utc_now().isoformat()}
            run_uuid = str(payload["run_uuid"])
            key = (run_uuid, str(payload["dispatch_id"])) if payload.get("dispatch_id") else run_uuid
            self._pending_terminal_frames[key] = payload
            self._pending_terminal_frames.move_to_end(key)
            while len(self._pending_terminal_frames) > self._outbox_max:
                self._pending_terminal_frames.popitem(last=False)
        if payload.get("type") in {
            "datasource_sync_done",
            "datasource_convert_done",
            "datasource_convert_stopped",
            "datasource_upload_done",
        } and payload.get("task_id"):
            task_id = str(payload["task_id"])
            self._pending_datasource_terminal_frames[task_id] = payload
            self._pending_datasource_terminal_frames.move_to_end(task_id)
            while len(self._pending_datasource_terminal_frames) > self._outbox_max:
                self._pending_datasource_terminal_frames.popitem(last=False)
        if self._coalesce_progress_frame(payload):
            return
        while len(self._outbox) >= self._outbox_max:
            self._outbox.popleft()
            self._outbox_dropped += 1
            if self._outbox_dropped == 1 or self._outbox_dropped % 1000 == 0:
                LOGGER.warning(
                    task_log(
                        (
                            "Dropping buffered frames for LensNode "
                            f"{self.config.name}. Current status is "
                            "outbox_full."
                        ),
                        details=[
                            f"MaxFrames: {self._outbox_max}",
                            f"TotalDropped: {self._outbox_dropped}",
                        ],
                    )
                )
        self._outbox.append(payload)
        self._outbox_ready.set()

    def _coalesce_progress_frame(self, payload):
        """Replace a queued progress frame while the outbox is under pressure.

        Progress frames are cumulative snapshots, so keeping only the newest
        one per (task, step) preserves every counter the control plane shows
        while removing the per-item flood that otherwise delays control frames
        and websocket pongs behind thousands of queued sends.
        """

        if len(self._outbox) < self._outbox_soft_limit:
            return False
        if payload.get("type") != "datasource_sync_event":
            return False
        if str(payload.get("step") or "") not in DATASOURCE_PROGRESS_STEPS:
            return False
        key = (payload.get("task_id"), payload.get("step"))
        start = len(self._outbox) - 1
        stop = max(-1, start - OUTBOX_COALESCE_WINDOW)
        for index in range(start, stop, -1):
            frame = self._outbox[index]
            if (
                frame.get("type") == "datasource_sync_event"
                and (frame.get("task_id"), frame.get("step")) == key
            ):
                self._outbox[index] = payload
                self._outbox_coalesced += 1
                self._outbox_ready.set()
                return True
        return False

    async def run_forever(self):
        """Run the client with reconnect backoff until stopped."""

        cleanup_task = asyncio.create_task(self._runtime_cleanup_loop())
        self.load_probe.start()
        try:
            backoff_s = 1
            while not self.stopping.is_set():
                url = self._ws_url()
                self.connect_started_at = utc_now()
                LOGGER.info(
                    task_log(
                        (
                            "Starting to connect LensNode control channel "
                            f"{self.config.name}. The timeout is set to "
                            "10 secs."
                        ),
                        self.connect_started_at,
                        [
                            f"ControlPlaneWebSocket: {safe_ws_url(url)}",
                            f"WorkspacePath: {self.config.workspace_path}",
                        ],
                    )
                )
                try:
                    connected = await self._run_connection(url)
                    if connected:
                        backoff_s = 1
                except Exception as exc:
                    if self.stopping.is_set():
                        break
                    self._log_connection_error(exc)

                if self.stopping.is_set():
                    break
                LOGGER.info(
                    task_log(
                        (
                            "Starting to reconnect LensNode control channel "
                            f"{self.config.name}. The timeout is set to "
                            f"{format_duration(backoff_s)}."
                        )
                    )
                )
                await asyncio.sleep(backoff_s)
                backoff_s = min(backoff_s * 2, 30)
        finally:
            await self.load_probe.stop()
            cleanup_task.cancel()
            await asyncio.gather(cleanup_task, return_exceptions=True)

    async def _runtime_cleanup_loop(self):
        """Periodically remove abandoned per-Run runtime directories."""

        workspace_path = getattr(self.config, "runtime_path", None)
        if not workspace_path:
            workspace_path = getattr(self.config, "workspace_path", None)
        if not workspace_path:
            return
        while not self.stopping.is_set():
            await asyncio.sleep(RUNTIME_CLEANUP_INTERVAL_S)
            if self.stopping.is_set():
                break
            for root in storage_roots(workspace_path):
                await asyncio.to_thread(
                    cleanup_stale_runtime_resources, root, int(checkpoint_ttl_hours() * 3600),
                )
            active_run_uuids = [
                run_uuid
                for run_uuid in self.running_tasks
                if not run_uuid.startswith("datasource:")
            ]
            for root in storage_roots(getattr(self.config, "workspace_path", None) or workspace_path):
                await asyncio.to_thread(cleanup_expired_checkpoints, root, active_run_uuids)

    async def stop(self):
        """Gracefully drain in-flight runs, then stop the client.

        Triggered by SIGTERM/SIGINT on shutdown/upgrade (see _run_client).
        This is the single, reusable drain entry point: a future control-plane
        drain/upgrade command (issue #27) can call this same method. It stops
        accepting new runs, announces draining so the control plane routes new
        runs elsewhere, lets in-flight runs finish within the drain timeout,
        then closes the socket and cancels only what is still running past the
        deadline. An idle node (no in-flight runs) drains and exits at once.
        """

        if self.stopping.is_set() or self.draining.is_set():
            return
        self.draining.set()
        LOGGER.info(
            task_log(
                f"Draining LensNode {self.config.name} before shutdown.",
                details=[
                    f"InFlightRuns: {len(self.running_tasks)}",
                    "DrainTimeout: " f"{format_duration(self.config.drain_timeout_s)}",
                ],
            )
        )
        # Announce draining so the control plane flips this node out of
        # dispatch. Enqueued (not sent directly) so it stays ordered behind
        # buffered frames and never races the send loop on the socket; the
        # heartbeat loop has already stopped (it gates on draining), so this is
        # the node's last state frame and the DRAINING status sticks.
        self._enqueue(
            {
                "type": "node_draining",
                "lensnode_name": self.config.name,
            }
        )
        try:
            await self._drain_running_tasks()
            await self._flush_outbox()
        finally:
            self.stopping.set()
            if self.websocket is not None:
                try:
                    await self.websocket.close()
                except Exception:
                    LOGGER.exception("Failed to close LensNode websocket")
            for task in list(self._background_tasks):
                task.cancel()
            if self._background_tasks:
                await asyncio.gather(
                    *self._background_tasks,
                    return_exceptions=True,
                )
            for task in list(self.running_tasks.values()):
                task.cancel()
            if self.running_tasks:
                await asyncio.gather(
                    *self.running_tasks.values(),
                    return_exceptions=True,
                )
            await self.executor.drain_pending_workers()
            try:
                close_checkpoint_saver()
            finally:
                try:
                    self.plugin_http_pool.close()
                finally:
                    self.gateway_http_client.close()

    async def _drain_running_tasks(self):
        """Wait for in-flight runs to finish, bounded by the drain timeout."""

        tasks = list(self.running_tasks.values())
        if not tasks:
            return
        done, pending = await asyncio.wait(tasks, timeout=self.config.drain_timeout_s)
        if pending:
            LOGGER.warning(
                task_log(
                    (
                        f"Drain deadline reached for LensNode "
                        f"{self.config.name}; cancelling runs still active."
                    ),
                    details=[f"StillActive: {len(pending)}"],
                )
            )

    async def _flush_outbox(self, attempts=50):
        """Let the send loop flush buffered frames before the socket closes.

        The send loop runs until stopping is set (not draining), so it is still
        active here — this just yields long enough for node_draining and any
        final run_done frames to reach the server before we close.
        """

        self._flush_buffered_output()
        while self._outbox and attempts > 0:
            await asyncio.sleep(0.1)
            attempts -= 1

    def _ws_url(self):
        """Return the token-authenticated WebSocket URL."""

        separator = "&" if "?" in self.config.control_ws_url else "?"
        query = {"token": self.config.token, "executor_instance_id": self.executor_instance_id}
        workspace_id = self._workspace_identity()
        if workspace_id:
            query["workspace_id"] = workspace_id
        if self._requires_protected_run_start():
            self._run_start_nonce = str(uuid.uuid4())
            query["run_start_nonce"] = self._run_start_nonce
        return f"{self.config.control_ws_url}{separator}{urlencode(query)}"

    def _requires_protected_run_start(self):
        """Allow protected node credentials to start Runs only on the new protocol."""

        return getattr(self.config, "token", "").startswith("slv2.")

    def _protected_start_workspace(self, message):
        """Return the local workspace only when the proof targets this socket."""

        nonce = self._run_start_nonce
        proof = message.get("start_proof")
        if not nonce or not isinstance(proof, str) or len(proof) != 64 or not proof.isascii():
            return ""
        ids = [message.get(name) for name in ("run_uuid", "admission_id", "dispatch_id")]
        try:
            if any(str(uuid.UUID(value)) != value for value in ids):
                return ""
        except (ValueError, TypeError, AttributeError):
            return ""
        workspace = self._workspace_identity()
        if not workspace:
            return ""
        identity = [*ids, workspace, self.executor_instance_id, nonce]
        signed = b"lensnode.run_start_v2:" + json.dumps(identity).encode("utf-8")
        expected = hmac.digest(self.config.token.encode("utf-8"), signed, "sha256").hex()
        return workspace if hmac.compare_digest(expected, proof) else ""

    def _workspace_identity(self):
        """Return a workspace identity only when the durable store is available."""

        workspace_path = getattr(self.config, "workspace_path", None)
        if not workspace_path or not os.path.isdir(workspace_path):
            return ""
        try:
            return self.run_stops.workspace_id
        except (OSError, sqlite3.Error, ValueError):
            LOGGER.exception("Unable to read LensNode workspace identity")
            return ""

    async def _run_connection(self, url):
        """Run one WebSocket connection until it closes."""

        connected = False
        connection_options = {
            "open_timeout": 10,
            "ping_interval": None,
        }
        if url.lower().startswith("wss://"):
            connection_options["ssl"] = self.ssl_context
        async with connect(
            url,
            **connection_options,
        ) as websocket:
            self.websocket = websocket
            try:
                await self._on_connected()
                connected = True
                tasks = [
                    asyncio.create_task(self._send_loop(websocket)),
                    asyncio.create_task(self._heartbeat_loop()),
                    asyncio.create_task(self._receive_loop(websocket)),
                ]
                done, pending = await asyncio.wait(
                    tasks,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                for task in done:
                    if task.cancelled():
                        continue
                    exception = task.exception()
                    if exception is not None:
                        raise exception
            finally:
                self.websocket = None
        return connected

    async def _on_connected(self):
        """Record connection state and send initial report."""

        self.connected_at = utc_now()
        duration = elapsed_since(self.connect_started_at or self.connected_at)
        LOGGER.info(
            task_log(
                (
                    "Finish connecting LensNode control channel "
                    f"{self.config.name}. Actual duration: {duration}."
                ),
                self.connected_at,
            )
        )
        await self._send_hello()
        self._restore_pending_trace_frames()
        self._restore_pending_terminal_frames()
        self._restore_pending_datasource_terminal_frames()
        self._restore_pending_run_stop_frames()

    def _restore_pending_run_stop_frames(self):
        """Requeue persisted stop confirmations until the server acknowledges them."""

        available = self._outbox_max - len(self._outbox)
        if available <= 0:
            return
        dispatch_first = self._restore_dispatch_stops_first
        self._restore_dispatch_stops_first = not dispatch_first
        if dispatch_first:
            self._restore_pending_dispatch_stop_frames()
            available = self._outbox_max - len(self._outbox)
            if available <= 0:
                return
        if self._run_stops is None:
            workspace_path = getattr(self.config, "workspace_path", None)
            if not workspace_path:
                return
            self._run_stops = RunStopStore(workspace_path)
        try:
            pending = self.run_stops.confirmed_frames(
                after=self._run_stop_restore_cursor,
                limit=min(256, available),
            )
            if not pending and self._run_stop_restore_cursor:
                self._run_stop_restore_cursor = 0
                pending = self.run_stops.confirmed_frames(
                    after=0,
                    limit=min(256, available),
                )
        except (OSError, sqlite3.Error, ValueError):
            LOGGER.exception("Unable to restore persisted Run stop confirmations")
            return
        queued = {
            str(frame.get("run_uuid") or "")
            for frame in self._outbox
            if frame.get("type") == "run_stopped"
        }
        for row_id, frame in pending:
            run_uuid = str(frame.get("run_uuid") or "")
            if run_uuid and run_uuid not in queued:
                self._outbox.append(frame)
                queued.add(run_uuid)
            self._run_stop_restore_cursor = row_id
        if pending:
            self._outbox_ready.set()
        self._restore_pending_dispatch_stop_frames()

    def _restore_pending_dispatch_stop_frames(self):
        """Requeue dispatch-specific confirmations until individually acknowledged."""

        available = self._outbox_max - len(self._outbox)
        if available <= 0:
            return
        try:
            pending = self.run_stops.confirmed_dispatch_frames(
                after=self._dispatch_stop_restore_cursor, limit=min(256, available)
            )
            if not pending and self._dispatch_stop_restore_cursor:
                self._dispatch_stop_restore_cursor = 0
                pending = self.run_stops.confirmed_dispatch_frames(after=0, limit=min(256, available))
        except (OSError, sqlite3.Error, ValueError):
            LOGGER.exception("Unable to restore dispatch stop confirmations")
            return
        queued = {
            (str(frame.get("run_uuid") or ""), str(frame.get("dispatch_id") or ""))
            for frame in self._outbox if frame.get("type") == "run_dispatch_stopped"
        }
        for row_id, frame in pending:
            key = (frame["run_uuid"], frame["dispatch_id"])
            if key not in queued:
                self._outbox.append(frame)
                queued.add(key)
            self._dispatch_stop_restore_cursor = row_id
        if pending:
            self._outbox_ready.set()

    def _restore_pending_trace_frames(self):
        """Requeue unacknowledged trace events in per-run sequence order.

        Frames emitted while a connection is down can be newer than frames
        that were already popped by the send loop but never acknowledged.
        Rebuilding each run's trace segment prevents the newer frames from
        overtaking those older pending frames after reconnect.
        """

        trace_frames = collections.OrderedDict()
        known_frame_ids = set()
        covered_sequences = collections.defaultdict(set)
        for frame in self._outbox:
            if frame.get("type") != "run_trace_events":
                continue
            run_uuid = str(frame.get("run_uuid") or "")
            dispatch_id = str(frame.get("dispatch_id") or "")
            identity = (run_uuid, dispatch_id)
            sequences = tuple(
                event.get("sequence") for event in frame.get("events") or []
            )
            if run_uuid and sequences:
                trace_frames[(identity, sequences)] = frame
                known_frame_ids.add(id(frame))
                covered_sequences[identity].update(sequences)
        for (run_uuid, dispatch_id, sequence), frame in self._pending_trace_frames.items():
            identity = (run_uuid, dispatch_id)
            if id(frame) in known_frame_ids or sequence in covered_sequences[identity]:
                continue
            key = (identity, (sequence,))
            trace_frames.setdefault(key, frame)
            known_frame_ids.add(id(frame))
            covered_sequences[identity].add(sequence)

        ordered_by_dispatch = collections.defaultdict(list)
        for (identity, _sequences), frame in trace_frames.items():
            ordered_by_dispatch[identity].append(frame)
        for frames in ordered_by_dispatch.values():
            frames.sort(
                key=lambda frame: min(
                    event.get("sequence", 0) for event in frame.get("events") or []
                )
            )

        rebuilt = collections.deque()
        emitted_dispatches = set()
        for frame in self._outbox:
            identity = (str(frame.get("run_uuid") or ""), str(frame.get("dispatch_id") or ""))
            if identity in ordered_by_dispatch and identity not in emitted_dispatches:
                rebuilt.extend(ordered_by_dispatch[identity])
                emitted_dispatches.add(identity)
            if frame.get("type") == "run_trace_events":
                continue
            rebuilt.append(frame)
        for identity, frames in ordered_by_dispatch.items():
            if identity not in emitted_dispatches:
                rebuilt.extend(frames)
        self._outbox = rebuilt
        if self._outbox:
            self._outbox_ready.set()

    def _restore_pending_terminal_frames(self):
        """Requeue terminal Run frames until the control plane confirms them."""

        queued_dispatches = {
            (str(frame.get("run_uuid") or ""), str(frame.get("dispatch_id") or ""))
            for frame in self._outbox
            if frame.get("type") == "run_done"
        }
        for frame in self._pending_terminal_frames.values():
            identity = (str(frame.get("run_uuid") or ""), str(frame.get("dispatch_id") or ""))
            if identity not in queued_dispatches:
                self._outbox.append(frame)
        if self._outbox:
            self._outbox_ready.set()

    def _restore_pending_datasource_terminal_frames(self):
        """Requeue datasource terminal frames until the server receives them."""

        queued_task_ids = {
            str(frame.get("task_id") or "")
            for frame in self._outbox
            if frame.get("type")
            in {
                "datasource_sync_done",
                "datasource_convert_done",
                "datasource_convert_stopped",
                "datasource_upload_done",
            }
        }
        for task_id, frame in self._pending_datasource_terminal_frames.items():
            if task_id not in queued_task_ids:
                self._outbox.append(frame)
        if self._outbox:
            self._outbox_ready.set()

    async def _receive_loop(self, websocket):
        """Receive and dispatch control-plane messages."""

        try:
            async for raw_message in websocket:
                await self._handle_message(raw_message)
        finally:
            self._log_disconnected(None, None)

    async def _handle_message(self, raw_message):
        """Dispatch one inbound control-plane message."""

        try:
            message = json.loads(raw_message)
        except json.JSONDecodeError:
            LOGGER.warning(
                task_log(
                    (
                        "Ignored control-plane message for LensNode "
                        f"{self.config.name}. Current status is invalid_json."
                    )
                )
            )
            return

        message_type = message.get("type")
        if dedicated_subscription_node(self.config) and message_type not in {
            "run_start_v2", "run_cancel", "session_cleanup", "health_probe", "run_done_ack",
            "run_stopped_ack", "run_dispatch_stopped_ack", "run_trace_events_ack",
            "connected", "hello_ack", "heartbeat_ack", "error",
        }:
            return
        if message_type == "run_start":
            if not self._requires_protected_run_start():
                await self._start_command(message)
        elif message_type == "run_start_v2":
            if self._requires_protected_run_start():
                workspace = self._protected_start_workspace(message)
                if workspace:
                    await self._start_command(message, protected_workspace=workspace)
        elif message_type == "session_cleanup":
            session_uuid = str(message.get("session_uuid") or "")
            try:
                config = scoped_config(self.config, message.get("tenant_uuid"))
                removed = await asyncio.to_thread(
                    cleanup_session, config, session_uuid
                )
                if config is not self.config:
                    legacy_removed = await asyncio.to_thread(cleanup_session, self.config, session_uuid)
                    removed = removed or legacy_removed
                self._enqueue({
                    "type": "session_cleanup_done",
                    "session_uuid": session_uuid,
                    "removed": bool(removed),
                })
            except Exception as exc:
                self._enqueue({
                    "type": "session_cleanup_done",
                    "session_uuid": session_uuid,
                    "removed": False,
                    "error": type(exc).__name__,
                })
        elif message_type == "delegation_done":
            delegation_events.publish(message)
        elif message_type == "skill_cache_invalidate":
            workspace = getattr(self.config, "workspace_path", None)
            runtime = getattr(self.config, "runtime_path", None)
            for base in dict.fromkeys(value for value in (workspace, runtime) if value):
                for root in storage_roots(base):
                    await asyncio.to_thread(delete_skill_cache, root, message.get("skill_uuid"))
        elif message_type == "health_probe":
            request_id = str(message.get("request_id") or "")
            if request_id:
                self._enqueue(
                    {
                        "type": "health_probe_ack",
                        "request_id": request_id,
                    }
                )
        elif message_type == "list_dirs":
            await self._handle_list_dirs(message)
        elif message_type == "datasource_check_path":
            await self._handle_datasource_check_path(message)
        elif message_type == "datasource_list_files":
            await self._handle_datasource_list_files(message)
        elif message_type == "datasource_test_connection":
            self._spawn_background_task(
                self._handle_datasource_test_connection(message)
            )
        elif message_type == "datasource_sync":
            await self._start_datasource_sync(message)
        elif message_type == "plugin_datasource_sync":
            await self._start_datasource_sync(message, plugin=True)
        elif message_type == "datasource_convert":
            await self._start_datasource_conversion(message)
        elif message_type == "datasource_upload_begin":
            await self._begin_datasource_upload(message)
        elif message_type == "datasource_upload_chunk":
            await self._handle_datasource_upload_chunk(message)
        elif message_type == "datasource_upload_delete":
            await self._handle_datasource_upload_delete(message)
        elif message_type == "datasource_convert_cancel":
            await self._cancel_datasource_conversion(message)
        elif message_type == "datasource_cancel":
            task_id = str(message.get("task_id") or "")
            cancel_event = (
                self.datasource_sync_cancels.get(task_id)
                or self.datasource_upload_cancels.get(task_id)
            )
            if cancel_event is not None:
                cancel_event.set()
            await self._cancel_datasource_upload(task_id)
            LOGGER.info(
                task_log(
                    (
                        "Cancelled command datasource_sync "
                        f"{task_id} by control plane."
                    )
                )
            )
        elif message_type == "run_cancel":
            run_uuid = str(message.get("run_uuid") or "")
            confirm_stopped = message.get("confirm_stopped") is True
            if confirm_stopped:
                try:
                    run_uuid = str(uuid.UUID(run_uuid))
                except (ValueError, TypeError):
                    LOGGER.warning("Invalid Run cancellation identifier")
                    confirm_stopped = False
                else:
                    self._unpersisted_run_stops.add(run_uuid)
                    try:
                        self.run_stops.fence(run_uuid)
                    except (OSError, sqlite3.Error, ValueError):
                        LOGGER.exception("Unable to fence Run cancellation")
                    else:
                        self._unpersisted_run_stops.discard(run_uuid)
                        try:
                            workspace_id = self.run_stops.workspace_id
                            raw_targets = message.get("dispatch_stops")
                            targets = []
                            if isinstance(raw_targets, list) and len(raw_targets) <= 1024:
                                for target in raw_targets:
                                    if not isinstance(target, dict) or target.get("workspace_id") != workspace_id:
                                        continue
                                    executor_id = target.get("executor_instance_id")
                                    if not isinstance(executor_id, str) or not executor_id.strip() or len(executor_id) > 128:
                                        continue
                                    try:
                                        dispatch_id = str(uuid.UUID(str(target.get("dispatch_id"))))
                                    except (ValueError, TypeError, AttributeError):
                                        continue
                                    targets.append({"dispatch_id": dispatch_id, "executor_instance_id": executor_id})
                            self.run_stops.request_dispatch_stops(run_uuid, targets)
                        except (OSError, sqlite3.Error, ValueError):
                            LOGGER.exception("Unable to record dispatch stop requests")
            task = self.running_tasks.get(run_uuid)
            command = None
            if task is not None:
                command = self.running_commands.get(run_uuid)
                if command is not None:
                    if not command.get("_explicit_cancel"):
                        command["_explicit_cancel"] = True
                        task.cancel()
                else:
                    task.cancel()
            if command is None:
                self._cleanup_run_storage(run_uuid, message.get("tenant_uuid"), cleanup_runtime=task is None)
            if confirm_stopped:
                self._request_run_stop_confirmation(run_uuid, task)
            LOGGER.info(
                task_log(
                    ("Cancelled command run_start " f"{run_uuid} by control plane.")
                )
            )
        elif message_type == "run_done_ack":
            run_uuid = str(message.get("run_uuid") or "")
            ack_dispatch_id = message.get("dispatch_id")
            pending_items = [
                (key, frame)
                for key, frame in self._pending_terminal_frames.items()
                if str(frame.get("run_uuid") or "") == run_uuid
            ]
            matching_items = [
                item
                for item in pending_items
                if ack_dispatch_id is None or str(item[1].get("dispatch_id") or "") == str(ack_dispatch_id)
            ]
            for key, _frame in matching_items:
                self._pending_terminal_frames.pop(key, None)
            self._outbox = collections.deque(
                frame
                for frame in self._outbox
                if not (
                    frame.get("type") == "run_done"
                    and str(frame.get("run_uuid") or "") == run_uuid
                    and (
                        ack_dispatch_id is None
                        or str(frame.get("dispatch_id") or "") == str(ack_dispatch_id)
                    )
                )
            )
            active_command = self.running_commands.get(run_uuid)
            if message.get("discard_only") or (ack_dispatch_id is not None and not matching_items) or (
                ack_dispatch_id is not None
                and active_command is not None
                and str(active_command.get("dispatch_id") or "") != str(ack_dispatch_id)
            ):
                return
            if len(pending_items) > len(matching_items):
                return
            terminal = matching_items[0][1] if matching_items else {}
            self._cleanup_run_storage(run_uuid, terminal.get("tenant_uuid"))
        elif message_type == "run_stopped_ack":
            run_uuid = str(message.get("run_uuid") or "")
            confirmed_at = message.get("stop_confirmed_at")
            try:
                acknowledged = self.run_stops.acknowledge(run_uuid, confirmed_at)
            except (OSError, sqlite3.Error, ValueError):
                LOGGER.exception("Unable to persist Run stop acknowledgement")
                acknowledged = False
            if acknowledged:
                self._outbox = collections.deque(
                    frame
                    for frame in self._outbox
                    if not (
                        frame.get("type") == "run_stopped"
                        and str(frame.get("run_uuid") or "") == run_uuid
                        and frame.get("stop_confirmed_at") == confirmed_at
                    )
                )
        elif message_type == "run_dispatch_stopped_ack":
            run_uuid = str(message.get("run_uuid") or "")
            dispatch_id = str(message.get("dispatch_id") or "")
            confirmed_at = message.get("stop_confirmed_at")
            try:
                acknowledged = self.run_stops.acknowledge_dispatch(run_uuid, dispatch_id, confirmed_at)
            except (OSError, sqlite3.Error, ValueError):
                LOGGER.exception("Unable to persist dispatch stop acknowledgement")
                acknowledged = False
            if acknowledged:
                self._outbox = collections.deque(
                    frame for frame in self._outbox
                    if not (
                        frame.get("type") == "run_dispatch_stopped"
                        and str(frame.get("run_uuid") or "") == run_uuid
                        and str(frame.get("dispatch_id") or "") == dispatch_id
                        and frame.get("stop_confirmed_at") == confirmed_at
                    )
                )
        elif message_type == "datasource_terminal_ack":
            task_id = str(message.get("task_id") or "")
            frame = self._pending_datasource_terminal_frames.get(task_id)
            if frame is not None:
                self._acknowledge_datasource_terminal_frame(frame)
                self._outbox = collections.deque(
                    item
                    for item in self._outbox
                    if not (
                        item.get("type")
                        in {
                            "datasource_sync_done",
                            "datasource_convert_done",
                            "datasource_convert_stopped",
                            "datasource_upload_done",
                        }
                        and str(item.get("task_id") or "") == task_id
                    )
                )
        elif message_type == "run_trace_events_ack":
            run_uuid = str(message.get("run_uuid") or "")
            dispatch_id = str(message.get("dispatch_id") or "")
            last_sequence = message.get("last_sequence")
            if isinstance(last_sequence, int) and not isinstance(
                last_sequence,
                bool,
            ):
                acknowledged = [
                    key
                    for key in self._pending_trace_frames
                    if key[0] == run_uuid and key[1] == dispatch_id and key[2] <= last_sequence
                ]
                for key in acknowledged:
                    self._pending_trace_frames.pop(key, None)
                self._outbox = collections.deque(
                    frame
                    for frame in self._outbox
                    if not (
                        frame.get("type") == "run_trace_events"
                        and str(frame.get("run_uuid") or "") == run_uuid
                        and str(frame.get("dispatch_id") or "") == dispatch_id
                        and all(
                            isinstance(event.get("sequence"), int)
                            and event["sequence"] <= last_sequence
                            for event in frame.get("events") or []
                        )
                    )
                )
        elif message_type == "connected":
            LOGGER.info(
                task_log(
                    (
                        "Connected LensNode session "
                        f"{message.get('lensnode_uuid')}. "
                        f"ProtocolVersion: {message.get('protocol_version')}."
                    )
                )
            )
        elif message_type == "hello_ack":
            LOGGER.info(
                task_log(f"Confirmed LensNode capability report {self.config.name}.")
            )
        elif message_type == "heartbeat_ack":
            LOGGER.debug("Received control frame: %s", message_type)
        elif message_type == "error":
            LOGGER.warning(
                task_log(
                    (
                        "Checked control-plane response for LensNode "
                        f"{self.config.name}. Current status is error."
                    ),
                    details=[f"ErrorFrame: {message}"],
                )
            )
        else:
            LOGGER.debug(
                task_log(
                    (
                        "Ignored control-plane command for LensNode "
                        f"{self.config.name}. Current status is unknown."
                    ),
                    details=[f"FrameType: {message_type}"],
                )
            )

    async def _start_command(self, message, *, protected_workspace=""):
        """Start one LensNode command if local capacity allows it."""

        run_uuid = str(message.get("run_uuid") or "")
        if not run_uuid:
            return
        try:
            normalized_run_uuid = str(uuid.UUID(run_uuid))
        except (ValueError, TypeError):
            normalized_run_uuid = run_uuid
        if normalized_run_uuid != run_uuid:
            run_uuid = normalized_run_uuid
            message = {**message, "run_uuid": run_uuid}
        if run_uuid in self._unpersisted_run_stops:
            try:
                self.run_stops.fence(run_uuid)
            except (OSError, sqlite3.Error, ValueError):
                LOGGER.exception("Unable to retry Run cancellation fence")
                return
            self._unpersisted_run_stops.discard(run_uuid)
            self._request_run_stop_confirmation(run_uuid, self.running_tasks.get(run_uuid))
            return
        if getattr(self.config, "workspace_path", None):
            try:
                fence = self.run_stops.get(run_uuid)
            except (OSError, sqlite3.Error, ValueError):
                LOGGER.exception("Unable to check Run cancellation fence")
                return
            if fence is not None:
                self._request_run_stop_confirmation(run_uuid, self.running_tasks.get(run_uuid))
                return
        if self.draining.is_set():
            await self._send_busy(run_uuid, "LENSNODE_DRAINING", message.get("dispatch_id"))
            return
        if run_uuid in self.running_tasks:
            dispatch_id = message.get("dispatch_id")
            active_dispatch_id = self.running_commands.get(
                run_uuid,
                {},
            ).get("dispatch_id")
            if (
                dispatch_id
                and run_uuid in self.admitted_runs
                and str(dispatch_id) == str(active_dispatch_id)
            ):
                if getattr(self.config, "workspace_path", None):
                    try:
                        if not self.run_stops.record_start(
                            run_uuid,
                            self.executor_instance_id,
                            dispatch_id,
                        ):
                            self._request_run_stop_confirmation(run_uuid, self.running_tasks.get(run_uuid))
                            return
                    except (OSError, sqlite3.Error, ValueError):
                        LOGGER.exception("Unable to record duplicate Run dispatch")
                        return
                self._send_run_admitted(run_uuid, dispatch_id)
                LOGGER.info(
                    "Acknowledged duplicate delivery for active run %s.",
                    run_uuid,
                )
                return
            if dispatch_id and str(dispatch_id) == str(active_dispatch_id):
                LOGGER.info(
                    "Ignored duplicate delivery for queued run %s.",
                    run_uuid,
                )
                return
            if message.get("resume"):
                await self._send_busy(run_uuid, "LENSNODE_BUSY", dispatch_id)
                return
            await self._send_busy(run_uuid, "LENSNODE_RUN_ACTIVE", message.get("dispatch_id"))
            return
        pending_sequences = [
            sequence
            for pending_run_uuid, pending_dispatch_id, sequence in self._pending_trace_frames
            if pending_run_uuid == run_uuid and (
                not message.get("trace_dispatch_fence_v1")
                or pending_dispatch_id == str(message.get("dispatch_id") or "")
            )
        ]
        if pending_sequences:
            message = {
                **message,
                "trace_cursor": max(
                    int(message.get("trace_cursor") or 0),
                    max(pending_sequences),
                ),
            }

        if getattr(self.config, "workspace_path", None):
            try:
                execution_lock = self.run_stops.acquire_run_lock(run_uuid, exclusive=bool(protected_workspace))
                if execution_lock is None:
                    return
                try:
                    started = self.run_stops.record_start(
                        run_uuid, self.executor_instance_id, message.get("dispatch_id"),
                        protected_workspace=protected_workspace,
                    )
                except Exception:
                    execution_lock.release()
                    raise
                if not started:
                    execution_lock.release()
                    self._request_run_stop_confirmation(run_uuid, self.running_tasks.get(run_uuid))
                    return
                self._run_execution_locks[run_uuid] = execution_lock
            except (OSError, sqlite3.Error, ValueError):
                LOGGER.exception("Unable to lock Run execution")
                return

        LOGGER.info(
            task_log(
                f"Starting to run command: run_start {run_uuid}.",
                details=[
                    f"Task: {message.get('task')}",
                    f"TargetDirs: {len(message.get('target_dirs') or [])}",
                ],
            )
        )
        task = asyncio.create_task(self._execute_command(run_uuid, message))
        self.running_commands[run_uuid] = message
        self.running_tasks[run_uuid] = task
        task.add_done_callback(lambda item: self._consume_task_exception(item))
        task.add_done_callback(lambda item: self._clear_unstarted_command(run_uuid, item))

    def _clear_unstarted_command(self, run_uuid, task):
        """Clean a task cancelled before its coroutine could enter its finally block."""

        if self.running_tasks.get(run_uuid) is not task:
            return
        command = self.running_commands.get(run_uuid, {})
        if command.get("_execution_started"):
            return
        self.running_commands.pop(run_uuid, None)
        self.running_tasks.pop(run_uuid, None)
        self.admitted_runs.discard(run_uuid)
        try:
            if command.get("_explicit_cancel"):
                self._cleanup_run_storage(run_uuid, command.get("tenant_uuid"))
        finally:
            self._release_run_execution_lock(run_uuid)

    def _release_run_execution_lock(self, run_uuid):
        """Release the cross-process execution lock after worker shutdown."""

        execution_lock = self._run_execution_locks.pop(run_uuid, None)
        if execution_lock is not None:
            execution_lock.release()

    @property
    def run_stops(self):
        """Open Run cancellation fences only when needed."""

        if self._run_stops is None:
            workspace_path = getattr(self.config, "workspace_path", None)
            if not workspace_path:
                raise OSError("Run cancellation fences require a workspace path")
            self._run_stops = RunStopStore(workspace_path)
        return self._run_stops

    def _request_run_stop_confirmation(self, run_uuid, task):
        """Start at most one confirmation waiter for a Run."""

        waiter = self._run_stop_waiters.get(run_uuid)
        if waiter is not None and not waiter.done():
            return
        waiter = self._spawn_background_task(self._confirm_run_stopped(run_uuid, task))
        self._run_stop_waiters[run_uuid] = waiter

        def discard(completed):
            if self._run_stop_waiters.get(run_uuid) is completed:
                self._run_stop_waiters.pop(run_uuid, None)
            self._consume_task_exception(completed)

        waiter.add_done_callback(discard)

    async def _confirm_run_stopped(self, run_uuid, task):
        """Confirm only after the Run and its worker have actually stopped."""

        worker = getattr(self.executor, "_pending_workers", {}).get(run_uuid)
        if task is not None:
            await asyncio.wait({task})
        wait_for_worker = getattr(self.executor, "wait_for_worker", None)
        if wait_for_worker is not None:
            await wait_for_worker(run_uuid)
        if run_uuid in self.running_tasks:
            return
        pending_frame = self._pending_run_stop_frames.get(run_uuid)
        if pending_frame is None and (task is not None or worker is not None):
            pending_frame = {
                "type": "run_stopped",
                "run_uuid": run_uuid,
                "executor_instance_id": self.executor_instance_id,
            }
            self._pending_run_stop_frames[run_uuid] = pending_frame
        while True:
            try:
                stop_lock = self.run_stops.acquire_run_lock(run_uuid, exclusive=True)
            except OSError:
                LOGGER.exception("Unable to lock Run stop confirmation")
                return
            if stop_lock is not None:
                break
            await asyncio.sleep(0.1)
        try:
            try:
                fence = self.run_stops.get(run_uuid)
                if fence is None:
                    return
                self.run_stops.confirm_dispatch_stops(
                    run_uuid, self.run_stops.workspace_id, utc_now().isoformat()
                )
                self._restore_pending_dispatch_stop_frames()
                started = self.run_stops.started(run_uuid)
                frame = fence["frame"]
                if frame is None and started:
                    frame = {
                        "type": "run_stopped",
                        "run_uuid": run_uuid,
                        "executor_instance_id": started[0]["executor_instance_id"],
                        "started_executions": started,
                    }
                frame = frame or pending_frame
                if frame is None:
                    return
                if "stop_confirmed_at" not in frame:
                    frame = {
                        **frame,
                        "stop_confirmed_at": utc_now().isoformat(),
                        "workspace_id": self._workspace_identity(),
                    }
                    self._pending_run_stop_frames[run_uuid] = frame
                persisted = self.run_stops.fence(run_uuid, frame)
            except (OSError, sqlite3.Error, ValueError):
                LOGGER.exception("Unable to persist Run stop confirmation")
                return
        finally:
            stop_lock.release()
        confirmed_frame = persisted.get("frame") if persisted else None
        if confirmed_frame is None:
            return
        self._pending_run_stop_frames.pop(run_uuid, None)
        self._enqueue(confirmed_frame)

    def _send_run_admitted(self, run_uuid, dispatch_id):
        """Acknowledge one accepted dispatch without exposing its payload."""

        self._enqueue(
            {
                "type": "run_admitted",
                "run_uuid": run_uuid,
                "dispatch_id": str(dispatch_id),
                "executor_instance_id": self.executor_instance_id,
            }
        )

    def _cleanup_run_storage(self, run_uuid, tenant_uuid, *, cleanup_runtime=True):
        """Delete disposable resources from the Run's original storage namespace."""

        try:
            config = scoped_config(self.config, tenant_uuid)
        except (OSError, ValueError, RuntimeError):
            LOGGER.warning("Invalid storage namespace for Run %s", run_uuid)
            return
        workspace_path = getattr(config, "storage_paths", None) or getattr(config, "workspace_path", None)
        runtime_path = getattr(config, "storage_paths", None) or getattr(config, "runtime_path", None) or workspace_path
        deferred = self.executor.defer_cleanup_until_worker_stops(run_uuid, workspace_path, runtime_path)
        if not deferred:
            cleanup_run_checkpoint(run_uuid, workspace_path)
            if cleanup_runtime:
                cleanup_run_runtime_resources(runtime_path, run_uuid)

    async def _handle_list_dirs(self, message):
        """List immediate subdirectories for requested paths and reply."""

        from pathlib import Path

        request_id = str(message.get("request_id") or "")
        paths = message.get("paths") or []
        result = {}
        for path in paths:
            p = Path(path)
            subdirs = []
            if p.is_dir() and not is_tenant_storage_path(self.config.workspace_path, p):
                try:
                    for sub in sorted(p.iterdir(), key=lambda x: x.name):
                        if (
                            sub.is_dir()
                            and not sub.name.startswith(".")
                            and not is_tenant_storage_path(self.config.workspace_path, sub)
                        ):
                            subdirs.append({"path": str(sub), "name": sub.name})
                            if len(subdirs) >= 30:
                                break
                except PermissionError:
                    pass
            result[path] = subdirs
        self._enqueue(
            {
                "type": "list_dirs_result",
                "request_id": request_id,
                "dirs": result,
            }
        )

    async def _handle_datasource_check_path(self, message):
        """Inspect a datasource path and reply to the control plane."""

        request_id = str(message.get("request_id") or "")
        try:
            message = datasource_command(self.config.workspace_path, message)
            result = inspect_datasource_path(
                message,
                workspace_path=message.get("_datasource_paths", self.config.workspace_path),
            )
        except DataSourceSyncError as exc:
            result = {
                "path": str(message.get("target_path") or ""),
                "source_compatible": False,
                "status": "blocked",
                "message": str(exc),
            }
        self._enqueue(
            {
                "type": "datasource_path_result",
                "request_id": request_id,
                "result": result,
            }
        )

    async def _handle_datasource_list_files(self, message):
        """Read one datasource manifest and reply with safe file metadata."""

        request_id = str(message.get("request_id") or "")
        try:
            message = datasource_command(self.config.workspace_path, message)
            result = await asyncio.to_thread(
                list_datasource_files,
                message,
                message.get("_datasource_paths", self.config.workspace_path),
            )
        except DataSourceSyncError as exc:
            result = {"error": str(exc)}
        self._enqueue(
            {
                "type": "datasource_files_result",
                "request_id": request_id,
                "result": result,
            }
        )

    async def _handle_datasource_upload_delete(self, message):
        """Delete one uploaded archive directory and reply with the result."""

        request_id = str(message.get("request_id") or "")
        try:
            message = datasource_command(self.config.workspace_path, message)
            result = await asyncio.to_thread(
                delete_datasource_upload,
                message,
                message.get("_datasource_paths", self.config.workspace_path),
            )
        except DataSourceSyncError as exc:
            result = {"status": "failed", "error": str(exc)}
        self._enqueue(
            {
                "type": "datasource_upload_delete_result",
                "request_id": request_id,
                "result": result,
            }
        )

    async def _handle_datasource_test_connection(self, message):
        """Test datasource connectivity and reply to the control plane."""

        request_id = str(message.get("request_id") or "")
        try:
            result = await asyncio.to_thread(
                test_datasource_connection,
                message,
            )
        except DataSourceSyncError as exc:
            result = {
                "status": "failed",
                "message_code": str(exc),
                "message": str(exc),
            }
        except Exception:
            LOGGER.exception(
                "Datasource connection test failed request_id=%s",
                request_id,
            )
            result = {
                "status": "failed",
                "message_code": "DATASOURCE_CONNECTION_FAILED",
                "message": "Datasource connection test failed",
            }
        self._enqueue(
            {
                "type": "datasource_connection_result",
                "request_id": request_id,
                "result": result,
            }
        )

    async def _start_datasource_sync(self, message, plugin=False):
        """Start one datasource sync without blocking WebSocket receive."""

        request_id = str(message.get("request_id") or "")
        task_id = str(message.get("task_id") or request_id)
        if not task_id:
            return

        task_key = f"datasource:{task_id}"
        if task_key in self.running_tasks:
            return
        cancel_event = threading.Event()
        self.datasource_sync_cancels[task_id] = cancel_event
        self._record_datasource_operation(
            task_id,
            message.get("datasource_uuid"),
            "sync",
            "starting",
            message.get("name"),
        )
        message = {**message, "cancel_event": cancel_event}
        task = asyncio.create_task(self._execute_datasource_sync(message, plugin))
        self.running_tasks[task_key] = task
        task.add_done_callback(lambda item: self._consume_task_exception(item))

    async def _execute_datasource_sync(self, message, plugin=False):
        """Execute a datasource sync command in a worker thread."""

        request_id = str(message.get("request_id") or "")
        task_id = str(message.get("task_id") or request_id)
        task_key = f"datasource:{task_id}"
        loop = asyncio.get_running_loop()

        def emit(event):
            payload = {
                "type": "datasource_sync_event",
                "request_id": request_id,
                "task_id": task_id,
                **event,
            }
            self._enqueue_from_thread(loop, payload)

        try:
            message = datasource_command(self.config.workspace_path, message, default_target=True)
            if plugin:
                slot_acquired = False

                def report_plugin_queued():
                    self._enqueue(
                        {
                            "type": "datasource_sync_event",
                            "request_id": request_id,
                            "task_id": task_id,
                            "step": "queue",
                            "status": "queued",
                            "message": (
                                "Waiting for exclusive LensNode execution " "capacity."
                            ),
                        }
                    )

                await self._acquire_execution(
                    ExecutionClass.EXCLUSIVE,
                    cancel_event=message.get("cancel_event"),
                    on_queued=report_plugin_queued,
                )
                slot_acquired = True
                self._enqueue(
                    {
                        "type": "datasource_sync_event",
                        "request_id": request_id,
                        "task_id": task_id,
                        "step": "queue",
                        "status": "running",
                        "message": "Acquired exclusive LensNode capacity.",
                    }
                )
                try:
                    result = await asyncio.to_thread(
                        self._execute_plugin_datasource_sync,
                        message,
                        emit,
                    )
                finally:
                    if slot_acquired:
                        await self.execution_queue.release(ExecutionClass.EXCLUSIVE)
                if result.get("status") in {"failed", "cancelled"}:
                    self._enqueue(
                        {
                            "type": "datasource_sync_event",
                            "request_id": request_id,
                            "task_id": task_id,
                            "step": result.get("status"),
                            "status": result.get("status"),
                            "message": result.get("error")
                            or "Plugin datasource synchronization ended.",
                        }
                    )
                self._enqueue(
                    {
                        "type": "datasource_sync_done",
                        "request_id": request_id,
                        "task_id": task_id,
                        "status": result.get("status") or "success",
                        **result,
                    }
                )
                return
            command = {
                **message,
                "ai_gateway_url": self.config.ai_gateway_url,
                "lensnode_token": self.config.token,
                "gateway_http_client": self.gateway_http_client,
                "tls_skip_verify": getattr(self.config, "tls_skip_verify", False),
                "tls_ca_file": getattr(self.config, "tls_ca_file", None),
            }
            slot_acquired = False

            def report_queued():
                self._enqueue(
                    {
                        "type": "datasource_sync_event",
                        "request_id": request_id,
                        "task_id": task_id,
                        "step": "queue",
                        "status": "queued",
                        "message": (
                            "Waiting for exclusive LensNode execution " "capacity."
                        ),
                    }
                )

            await self._acquire_execution(
                ExecutionClass.EXCLUSIVE,
                cancel_event=message.get("cancel_event"),
                on_queued=report_queued,
            )
            slot_acquired = True
            self._enqueue(
                {
                    "type": "datasource_sync_event",
                    "request_id": request_id,
                    "task_id": task_id,
                    "step": "queue",
                    "status": "running",
                    "message": "Acquired exclusive LensNode capacity.",
                }
            )
            try:
                result = await asyncio.to_thread(
                    sync_datasource,
                    command,
                    message.get("_datasource_paths", self.config.workspace_path),
                    emit,
                )
            finally:
                if slot_acquired:
                    await self.execution_queue.release(ExecutionClass.EXCLUSIVE)
            self._enqueue(
                {
                    "type": "datasource_sync_done",
                    "request_id": request_id,
                    "task_id": task_id,
                    "status": result.get("status") or "success",
                    **result,
                }
            )
        except RunCancelledError:
            self._enqueue(
                {
                    "type": "datasource_sync_event",
                    "request_id": request_id,
                    "task_id": task_id,
                    "step": "cancelled",
                    "status": "cancelled",
                    "message": "Datasource synchronization cancelled.",
                }
            )
            self._enqueue(
                {
                    "type": "datasource_sync_done",
                    "request_id": request_id,
                    "task_id": task_id,
                    "status": "cancelled",
                    "error": "DATASOURCE_SYNC_CANCELLED",
                    "completion_reason": "DATASOURCE_SYNC_CANCELLED",
                    "stop_confirmation_source": "lensnode_callback",
                }
            )
        except DataSourceSyncError as exc:
            error_code = str(exc) or "DATASOURCE_SYNC_FAILED"
            if error_code == "LENS_SOURCE_SYNC_CANCELLED":
                self._enqueue(
                    {
                        "type": "datasource_sync_event",
                        "request_id": request_id,
                        "task_id": task_id,
                        "step": "cancelled",
                        "status": "cancelled",
                        "message": "Datasource synchronization cancelled.",
                    }
                )
                self._enqueue(
                    {
                        "type": "datasource_sync_done",
                        "request_id": request_id,
                        "task_id": task_id,
                        "status": "cancelled",
                        "error": "DATASOURCE_SYNC_CANCELLED",
                        "completion_reason": "DATASOURCE_SYNC_CANCELLED",
                        "stop_confirmation_source": "lensnode_callback",
                    }
                )
                return
            self._enqueue(
                {
                    "type": "datasource_sync_event",
                    "request_id": request_id,
                    "task_id": task_id,
                    "step": "failed",
                    "status": "failed",
                    "message": error_code,
                }
            )
            self._enqueue(
                {
                    "type": "datasource_sync_done",
                    "request_id": request_id,
                    "task_id": task_id,
                    "status": "failed",
                    "error": error_code,
                }
            )
        except Exception:
            LOGGER.exception(
                "Datasource synchronization failed task_id=%s",
                task_id,
            )
            self._enqueue(
                {
                    "type": "datasource_sync_event",
                    "request_id": request_id,
                    "task_id": task_id,
                    "step": "failed",
                    "status": "failed",
                    "message": "DATASOURCE_SYNC_FAILED",
                }
            )
            self._enqueue(
                {
                    "type": "datasource_sync_done",
                    "request_id": request_id,
                    "task_id": task_id,
                    "status": "failed",
                    "error": "DATASOURCE_SYNC_FAILED",
                }
            )
        finally:
            self.datasource_sync_cancels.pop(task_id, None)
            self.running_tasks.pop(task_key, None)

    def _execute_plugin_datasource_sync(self, message, emit=None):
        """Execute a trusted Plugin datasource using snapshot data."""

        material = None
        try:
            snapshot = fetch_plugin_snapshot(
                self.gateway_http_client,
                self.config.ai_gateway_url,
                self.config.token,
                message.get("snapshot_uuid"),
            )
            plugin_key = str(snapshot.get("plugin_key") or "")
            plugin_version = str(snapshot.get("plugin_version") or "")
            runtime = load_runtime_contract(plugin_key, plugin_version)
            if (
                not callable(runtime.build_datasource_command)
                or not callable(runtime.sync_datasource)
            ):
                return {
                    "status": "failed",
                    "error": "PLUGIN_DATASOURCE_UNSUPPORTED",
                }
            lease = acquire_plugin_lease(
                self.gateway_http_client,
                self.config.ai_gateway_url,
                self.config.token,
                message.get("snapshot_uuid"),
            )
            material = retrieve_plugin_material(
                self.gateway_http_client,
                self.config.ai_gateway_url,
                self.config.token,
                lease["lease_uuid"],
            )
        except PluginPackageLoadError:
            return {"status": "failed", "error": "PLUGIN_UNSUPPORTED"}
        except PluginRuntimeError as exc:
            return {"status": "failed", "error": str(exc)}
        except httpx.HTTPError:
            return {"status": "failed", "error": "PLUGIN_RUNTIME_UNAVAILABLE"}
        try:
            command = runtime.build_datasource_command(
                snapshot,
                material,
                message.get("trigger") or "plugin",
            )
            workspace = message.get("_datasource_paths", self.config.workspace_path)
            target = message.get("target_path") or local_datasource_target(
                message.get("datasource_uuid"), workspace,
            ) or default_datasource_target(message.get("datasource_uuid"), workspace)
            if target:
                command["target_path"] = str(target)
            plugin_http_pool = getattr(
                self,
                "plugin_http_pool",
                None,
            )
            if plugin_http_pool is not None and callable(runtime.http_origins):
                resolved = snapshot.get("resolved_config") or {}
                endpoint = resolved.get("endpoint")
                connection_scope = (
                    snapshot.get("connection_uuid")
                    or snapshot.get("snapshot_uuid")
                    or message.get("snapshot_uuid")
                )
                command["provider_http_client"] = plugin_http_pool.bind(
                    plugin_key,
                    connection_scope,
                    runtime.http_origins(endpoint),
                    (
                        runtime.http_post_paths(endpoint)
                        if callable(
                            getattr(runtime, "http_post_paths", None)
                        )
                        else ()
                    ),
                )
            if message.get("cancel_event") is not None:
                command["cancel_event"] = message["cancel_event"]
            command.update(
                conversion=message.get("conversion") or {},
                conversion_token=message.get("conversion_token") or "",
                ai_gateway_url=self.config.ai_gateway_url,
                lensnode_token=self.config.token,
                gateway_http_client=self.gateway_http_client,
                tls_skip_verify=getattr(self.config, "tls_skip_verify", False),
                tls_ca_file=getattr(self.config, "tls_ca_file", None),
            )
            command["max_workers"] = message.get("max_workers")
            command["git_max_bytes"] = self.config.git_max_bytes
            result = runtime.sync_datasource(
                command,
                str(TenantPaths.for_workspace(workspace).workspace),
                emit,
                sync_datasource,
            )
            return result
        except PluginRuntimeError as exc:
            return {"status": "failed", "error": str(exc)}
        except DataSourceSyncError as exc:
            if str(exc) == "LENS_SOURCE_SYNC_CANCELLED":
                return {
                    "status": "cancelled",
                    "error": "DATASOURCE_SYNC_CANCELLED",
                    "completion_reason": "DATASOURCE_SYNC_CANCELLED",
                }
            return {"status": "failed", "error": str(exc)}
        except Exception:
            LOGGER.exception("Plugin datasource runtime failed")
            return {"status": "failed", "error": "PLUGIN_EXECUTION_FAILED"}
        finally:
            if material is not None:
                material["value"] = ""

    async def _start_datasource_conversion(self, message):
        """Start one managed workspace conversion in a worker thread."""

        request_id = str(message.get("request_id") or "")
        task_id = str(message.get("task_id") or request_id)
        if not task_id:
            return
        fence = self.conversion_stops.get(task_id)
        if fence is not None:
            await self._cancel_datasource_conversion(message)
            return
        task_key = f"datasource-convert:{task_id}"
        if task_key in self.running_tasks:
            return
        cancel_event = threading.Event()
        self.datasource_conversion_cancels[task_id] = cancel_event
        self._record_datasource_operation(
            task_id,
            message.get("datasource_uuid"),
            "conversion",
            "starting",
            message.get("name"),
        )
        task = asyncio.create_task(
            self._execute_datasource_conversion(
                {**message, "cancel_event": cancel_event}
            )
        )
        self.running_tasks[task_key] = task
        task.add_done_callback(lambda item: self._consume_task_exception(item))

    @property
    def conversion_stops(self):
        """Open the conversion fence store only when datasource work is used."""

        if self._conversion_stops is None:
            self._conversion_stops = ConversionStopStore(self.config.workspace_path)
        return self._conversion_stops

    async def _cancel_datasource_conversion(self, message):
        """Fence delayed dispatch and acknowledge only after the worker exits."""

        task_id = str(message.get("task_id") or "")
        operation = self.active_datasource_operations.get(task_id) or {}
        datasource_uuid = str(message.get("datasource_uuid") or operation.get("datasource_uuid") or "")
        if not task_id or not datasource_uuid:
            return
        if operation and str(operation.get("datasource_uuid")) != datasource_uuid:
            return
        if operation and operation.get("operation") != "conversion":
            return
        if not self.conversion_stops.fence(task_id, datasource_uuid):
            return
        cancel_event = self.datasource_conversion_cancels.get(task_id)
        if cancel_event is not None:
            cancel_event.set()
            return
        if f"datasource-convert:{task_id}" in self.running_tasks:
            return
        fence = self.conversion_stops.get(task_id)
        original = fence["frame"] or self._pending_datasource_terminal_frames.get(task_id)
        if original is not None:
            self._enqueue(original)
            return
        frame = {
            "type": "datasource_convert_stopped",
            "task_id": task_id,
            "datasource_uuid": datasource_uuid,
            "executor_stopped": True,
            "executor_instance_id": self.executor_instance_id,
            "stop_confirmed_at": utc_now().isoformat(),
            "stop_confirmation_source": "lensnode_absent_fenced",
        }
        self.conversion_stops.fence(task_id, datasource_uuid, frame)
        self._enqueue(frame)

    def _enqueue_conversion_done(self, payload, message):
        """Persist terminal results after the real conversion executor returns."""

        payload.update(
            {
                "datasource_uuid": str(message.get("datasource_uuid") or ""),
                "executor_stopped": True,
                "executor_instance_id": self.executor_instance_id,
                "stop_confirmed_at": utc_now().isoformat(),
                "stop_confirmation_source": "lensnode_callback",
            }
        )
        if self.conversion_stops.fence(payload["task_id"], payload["datasource_uuid"], payload):
            self._enqueue(payload)

    async def _execute_datasource_conversion(self, message):
        """Execute managed workspace conversion and emit safe results."""

        request_id = str(message.get("request_id") or "")
        task_id = str(message.get("task_id") or request_id)
        task_key = f"datasource-convert:{task_id}"
        loop = asyncio.get_running_loop()

        def emit(event):
            self._update_datasource_operation(task_id, event)
            payload = {
                "type": "datasource_convert_event",
                "request_id": request_id,
                "task_id": task_id,
                **event,
            }
            self._enqueue_from_thread(loop, payload)

        try:
            message = datasource_command(self.config.workspace_path, message)
            command = {
                **message,
                "ai_gateway_url": self.config.ai_gateway_url,
                "lensnode_token": self.config.token,
                "gateway_http_client": self.gateway_http_client,
                "tls_skip_verify": getattr(
                    self.config,
                    "tls_skip_verify",
                    False,
                ),
                "tls_ca_file": getattr(
                    self.config,
                    "tls_ca_file",
                    None,
                ),
            }
            slot_acquired = False

            def report_queued():
                self._enqueue(
                    {
                        "type": "datasource_convert_event",
                        "request_id": request_id,
                        "task_id": task_id,
                        "step": "queue",
                        "status": "queued",
                        "message": (
                            "Waiting for exclusive LensNode execution " "capacity."
                        ),
                    }
                )

            await self._acquire_execution(
                ExecutionClass.EXCLUSIVE,
                cancel_event=message.get("cancel_event"),
                on_queued=report_queued,
            )
            slot_acquired = True
            self._enqueue(
                {
                    "type": "datasource_convert_event",
                    "request_id": request_id,
                    "task_id": task_id,
                    "step": "queue",
                    "status": "running",
                    "message": "Acquired exclusive LensNode capacity.",
                }
            )
            try:
                worker = loop.run_in_executor(
                    None, copy_context().run, convert_managed_workspace, command,
                    message.get("_datasource_paths", self.config.workspace_path), emit,
                )
                while True:
                    try:
                        result = await asyncio.shield(worker)
                        break
                    except asyncio.CancelledError:
                        # Cancelling an asyncio wrapper cannot stop its Python
                        # thread. Keep its ownership and capacity until exit.
                        message["cancel_event"].set()
                        if worker.done() and not worker.cancelled():
                            try:
                                result = worker.result()
                            except asyncio.CancelledError:
                                raise RunCancelledError(
                                    "Managed datasource conversion worker exited after cancellation."
                                )
                            break
            finally:
                if slot_acquired:
                    await self.execution_queue.release(ExecutionClass.EXCLUSIVE)
            self._enqueue_conversion_done(
                {
                    "type": "datasource_convert_done",
                    "request_id": request_id,
                    "task_id": task_id,
                    **result,
                },
                message,
            )
        except RunCancelledError:
            self._enqueue_conversion_done(
                {
                    "type": "datasource_convert_done",
                    "request_id": request_id,
                    "task_id": task_id,
                    "status": "cancelled",
                    "error": "DATASOURCE_CONVERSION_CANCELLED",
                    "completion_reason": "DATASOURCE_CONVERSION_CANCELLED",
                    "stop_confirmation_source": "lensnode_callback",
                },
                message,
            )
        except DataSourceSyncError as exc:
            LOGGER.warning(
                "Managed datasource conversion rejected task_id=%s: %s",
                task_id,
                exc,
            )
            self._enqueue_conversion_done(
                {
                    "type": "datasource_convert_done",
                    "request_id": request_id,
                    "task_id": task_id,
                    "status": "failed",
                    "error": str(exc) or "DATASOURCE_CONVERSION_FAILED",
                },
                message,
            )
        except Exception:
            LOGGER.exception(
                "Managed datasource conversion failed task_id=%s",
                task_id,
            )
            self._enqueue_conversion_done(
                {
                    "type": "datasource_convert_done",
                    "request_id": request_id,
                    "task_id": task_id,
                    "status": "failed",
                    "error": "DATASOURCE_CONVERSION_FAILED",
                },
                message,
            )
        finally:
            self.datasource_conversion_cancels.pop(task_id, None)
            self.running_tasks.pop(task_key, None)

    async def _cancel_datasource_upload(self, task_id):
        """Abort an in-flight chunked upload and drop its staged part."""

        with self._datasource_transfer_lock:
            state = self.datasource_upload_transfers.get(task_id)
        if state is None:
            return
        await self._finish_datasource_upload(
            state["command"],
            task_id,
            state["request_id"],
            error="DATASOURCE_UPLOAD_CANCELLED",
        )

    async def _begin_datasource_upload(self, message):
        """Prepare one resumable upload and report the resume offset.

        The control plane sends the whole file in chunks after this frame,
        so a large upload never travels through a single oversized frame
        that would tear the control channel down.
        """

        request_id = str(message.get("request_id") or "")
        task_id = str(message.get("task_id") or request_id)
        if not task_id:
            return
        cancel_event = threading.Event()
        self.datasource_upload_cancels[task_id] = cancel_event
        self._record_datasource_operation(
            task_id,
            message.get("datasource_uuid"),
            "upload",
            "receiving",
            message.get("datasource_name"),
        )
        try:
            message = datasource_command(self.config.workspace_path, message)
            state = await asyncio.to_thread(
                prepare_managed_upload,
                message,
                message.get("_datasource_paths", self.config.workspace_path),
            )
        except DataSourceSyncError as exc:
            await self._finish_datasource_upload(
                message,
                task_id,
                request_id,
                error=str(exc),
            )
            return
        except Exception:
            LOGGER.exception(
                "Managed workspace upload preparation failed task_id=%s",
                task_id,
            )
            await self._finish_datasource_upload(
                message,
                task_id,
                request_id,
                error="DATASOURCE_UPLOAD_FAILED",
            )
            return
        if state.get("duplicate"):
            self._enqueue(
                {
                    "type": "datasource_upload_ready",
                    "request_id": request_id,
                    "task_id": task_id,
                    "offset": int(state.get("offset") or 0),
                    "total_bytes": int(state.get("total_bytes") or 0),
                    "duplicate": True,
                    "duplicate_path": state.get("duplicate_path") or "",
                }
            )
            self._enqueue(
                {
                    "type": "datasource_upload_done",
                    "request_id": request_id,
                    "task_id": task_id,
                    "status": "success",
                    "duplicate": True,
                    "duplicate_path": state.get("duplicate_path") or "",
                    "duplicate_filename": (
                        state.get("duplicate_filename") or ""
                    ),
                    "uploaded": str(message.get("filename") or ""),
                }
            )
            self.datasource_upload_cancels.pop(task_id, None)
            return
        with self._datasource_transfer_lock:
            self.datasource_upload_transfers[task_id] = {
                **state,
                "request_id": request_id,
                "filename": str(message.get("filename") or ""),
                "datasource_uuid": message.get("datasource_uuid"),
                "command": message,
                "finishing": False,
            }
        self._enqueue(
            {
                "type": "datasource_upload_ready",
                "request_id": request_id,
                "task_id": task_id,
                "offset": int(state.get("offset") or 0),
                "total_bytes": int(state.get("total_bytes") or 0),
                "duplicate": False,
            }
        )

    async def _handle_datasource_upload_chunk(self, message):
        """Append one received chunk and acknowledge the durable offset."""

        task_id = str(message.get("task_id") or "")
        if not task_id:
            return
        with self._datasource_transfer_lock:
            state = self.datasource_upload_transfers.get(task_id)
        if state is None or state.get("finishing"):
            # An unknown transfer (for example after a node restart) is not
            # acknowledged; the sender re-begins and resumes from disk.
            return
        try:
            data = base64.b64decode(
                str(message.get("data_base64") or ""),
                validate=True,
            )
        except (ValueError, TypeError):
            await self._finish_datasource_upload(
                state["command"],
                task_id,
                state["request_id"],
                error="DATASOURCE_UPLOAD_CONTENT_INVALID",
            )
            return
        try:
            new_offset = await asyncio.to_thread(
                append_managed_upload_chunk,
                state["part_path"],
                int(message.get("offset") or 0),
                data,
            )
        except DataSourceSyncError as exc:
            await self._finish_datasource_upload(
                state["command"],
                task_id,
                state["request_id"],
                error=str(exc),
            )
            return
        state["offset"] = new_offset
        self._enqueue(
            {
                "type": "datasource_upload_ack",
                "task_id": task_id,
                "offset": new_offset,
            }
        )
        total_bytes = int(state.get("total_bytes") or 0)
        if total_bytes and new_offset >= total_bytes:
            await self._finish_datasource_upload(
                state["command"],
                task_id,
                state["request_id"],
            )

    async def _finish_datasource_upload(
        self,
        command,
        task_id,
        request_id,
        error=None,
    ):
        """Finalize a fully received upload in the exclusive worker slot."""

        with self._datasource_transfer_lock:
            state = self.datasource_upload_transfers.get(task_id)
            if state is not None:
                state["finishing"] = True
        task_key = f"datasource-upload:{task_id}"
        if task_key in self.running_tasks:
            return
        task = asyncio.create_task(
            self._execute_datasource_upload(
                command,
                state,
                task_id,
                request_id,
                error=error,
            )
        )
        self.running_tasks[task_key] = task
        task.add_done_callback(lambda item: self._consume_task_exception(item))

    async def _execute_datasource_upload(
        self,
        command,
        state,
        task_id,
        request_id,
        error=None,
    ):
        """Verify, store, and convert a fully received upload."""

        task_key = f"datasource-upload:{task_id}"
        slot_acquired = False
        staged_path = (state or {}).get("part_path")
        try:
            if error:
                raise DataSourceSyncError(error)
            expected = str(command.get("sha256") or "").lower()
            if expected and staged_path:
                digest = await asyncio.to_thread(
                    source_sha256, staged_path
                )
                if digest != expected:
                    raise DataSourceSyncError(
                        "DATASOURCE_UPLOAD_CHECKSUM_MISMATCH"
                    )
            await self._acquire_execution(
                ExecutionClass.EXCLUSIVE,
                cancel_event=self.datasource_upload_cancels.get(task_id),
            )
            slot_acquired = True
            result = await asyncio.to_thread(
                upload_managed_workspace,
                command,
                command.get("_datasource_paths", self.config.workspace_path),
                staged_path,
            )
            self._enqueue(
                {
                    "type": "datasource_upload_done",
                    "request_id": request_id,
                    "task_id": task_id,
                    **result,
                }
            )
        except DataSourceSyncError as exc:
            code = str(exc)
            self._enqueue(
                {
                    "type": "datasource_upload_done",
                    "request_id": request_id,
                    "task_id": task_id,
                    "status": (
                        "cancelled"
                        if code == "DATASOURCE_UPLOAD_CANCELLED"
                        else "failed"
                    ),
                    "error": code,
                }
            )
        except Exception:
            LOGGER.exception("Managed workspace upload failed task_id=%s", task_id)
            self._enqueue(
                {
                    "type": "datasource_upload_done",
                    "request_id": request_id,
                    "task_id": task_id,
                    "status": "failed",
                    "error": "DATASOURCE_UPLOAD_FAILED",
                }
            )
        finally:
            if slot_acquired:
                await self.execution_queue.release(ExecutionClass.EXCLUSIVE)
            if state is not None:
                await asyncio.to_thread(
                    cleanup_managed_upload,
                    command,
                    command.get("_datasource_paths", self.config.workspace_path),
                )
            with self._datasource_transfer_lock:
                self.datasource_upload_transfers.pop(task_id, None)
            self.datasource_upload_cancels.pop(task_id, None)
            self.running_tasks.pop(task_key, None)

    async def _acquire_execution(
        self,
        execution_class,
        cancel_event=None,
        on_queued=None,
    ):
        """Wait for execution capacity while honoring safe cancellation."""

        if cancel_event is None:
            return await self.execution_queue.acquire(
                execution_class,
                on_queued=on_queued,
            )
        acquire_task = asyncio.create_task(
            self.execution_queue.acquire(
                execution_class,
                on_queued=on_queued,
            )
        )
        try:
            # Let the queue register this waiter before another command can
            # claim a free slot. This preserves FIFO priority for exclusive
            # datasource work arriving just before a standard run.
            await asyncio.sleep(0)
            while not acquire_task.done():
                if cancel_event is not None and cancel_event.is_set():
                    acquire_task.cancel()
                    await asyncio.gather(
                        acquire_task,
                        return_exceptions=True,
                    )
                    raise RunCancelledError(
                        "Managed datasource conversion was cancelled while " "queued."
                    )
                await asyncio.wait((acquire_task,), timeout=0.1)
            if cancel_event.is_set():
                raise RunCancelledError("Managed datasource operation was cancelled before execution.")
            return acquire_task.result()
        except BaseException:
            if not acquire_task.done():
                acquire_task.cancel()
                await asyncio.gather(
                    acquire_task,
                    return_exceptions=True,
                )
            elif not acquire_task.cancelled() and acquire_task.exception() is None:
                await self.execution_queue.release(execution_class)
            raise

    async def _send_busy(self, run_uuid, reason, dispatch_id=None):
        """Report a run that cannot start because local capacity is full."""

        self._enqueue(
            {
                "type": "run_event",
                "run_uuid": run_uuid,
                "step_type": "retrieval",
                "status": "failed",
                **({"dispatch_id": dispatch_id} if dispatch_id else {}),
                "detail": {
                    "message": task_log(
                        (
                            "Failed running command run_start "
                            f"{run_uuid}. Current status is busy."
                        ),
                        details=[f"Reason: {reason}"],
                    ),
                    "error": reason,
                },
            }
        )
        self._enqueue(
            {
                "type": "run_done",
                "run_uuid": run_uuid,
                "status": "failed",
                "error": reason,
                **({"dispatch_id": dispatch_id} if dispatch_id else {}),
            }
        )

    async def _release_execution_after_worker(self, execution_class):
        """Return capacity even if cancellation recurs during queue release."""

        release = asyncio.create_task(self.execution_queue.release(execution_class))
        interrupted = False
        while not release.done():
            try:
                await asyncio.shield(release)
            except asyncio.CancelledError:
                interrupted = True
        release.result()
        return interrupted

    async def _execute_command(self, run_uuid, message):
        """Run one LensNode command without blocking WebSocket receive."""

        message["_execution_started"] = True
        loop = asyncio.get_running_loop()

        def emit(payload):
            if payload.get("type") == "run_done" and message.get("tenant_uuid"):
                payload = {**payload, "tenant_uuid": message["tenant_uuid"]}
            if message.get("dispatch_id") and (
                payload.get("type") in {"run_event", "run_output", "run_done"}
                or (payload.get("type") == "run_trace_events" and message.get("trace_dispatch_fence_v1"))
            ):
                payload = {**payload, "dispatch_id": message["dispatch_id"]}
            self._enqueue_from_thread(loop, payload)

        completed = False
        slot_acquired = False
        interrupted_while_stopping = False
        try:

            def report_queued():
                self._enqueue(
                    {
                        "type": "run_event",
                        "run_uuid": run_uuid,
                        "step_type": "retrieval",
                        "status": "running",
                        **({"dispatch_id": message["dispatch_id"]} if message.get("dispatch_id") else {}),
                        "detail": {
                            "queue_state": "QUEUED",
                            "message": ("Waiting for LensNode execution capacity."),
                        },
                    }
                )

            execution_class = (
                ExecutionClass.DELEGATED
                if message.get("parent_run_uuid")
                else ExecutionClass.STANDARD
            )
            await self._acquire_execution(
                execution_class,
                on_queued=report_queued,
            )
            slot_acquired = True
            self._enqueue(
                {
                    "type": "run_event",
                    "run_uuid": run_uuid,
                    "step_type": "retrieval",
                    "status": "running",
                    **({"dispatch_id": message["dispatch_id"]} if message.get("dispatch_id") else {}),
                    "detail": {"queue_state": "STARTED"},
                }
            )
            self.admitted_runs.add(run_uuid)
            if message.get("dispatch_id"):
                self._send_run_admitted(run_uuid, message["dispatch_id"])
            await self.executor.execute(message, emit)
            completed = True
        finally:
            try:
                if completed:
                    # Let terminal frames enter the outbox before the run stops
                    # being reported as active.
                    await asyncio.sleep(0)
            finally:
                wait_for_worker = getattr(self.executor, "wait_for_worker", None)
                if wait_for_worker is not None:
                    interrupted_while_stopping = await wait_for_worker(run_uuid)
                elif not completed:
                    await self.executor.drain_pending_workers()
                try:
                    if slot_acquired:
                        interrupted_while_stopping |= await self._release_execution_after_worker(execution_class)
                finally:
                    self.running_tasks.pop(run_uuid, None)
                    self.running_commands.pop(run_uuid, None)
                    self.admitted_runs.discard(run_uuid)
                    self._release_run_execution_lock(run_uuid)
                if interrupted_while_stopping:
                    raise asyncio.CancelledError

    def _consume_task_exception(self, task):
        """Consume task exceptions so cancelled runs do not leak warnings."""

        if task.cancelled():
            return
        try:
            task.exception()
        except asyncio.CancelledError:
            return

    def _record_datasource_operation(
        self,
        task_id,
        datasource_uuid,
        operation,
        phase,
        datasource_name=None,
    ):
        """Record one datasource operation for reconnect reconciliation."""

        with self._datasource_operations_lock:
            operation_report = {
                "task_id": str(task_id),
                "datasource_uuid": str(datasource_uuid or ""),
                "operation": operation,
                "phase": phase,
                "last_progress": {},
            }
            if datasource_name:
                operation_report["datasource_name"] = str(datasource_name)
            self.active_datasource_operations[str(task_id)] = operation_report

    def _update_datasource_operation(self, task_id, event):
        """Keep the reconnect report aligned with durable progress events."""

        with self._datasource_operations_lock:
            operation = self.active_datasource_operations.get(str(task_id))
            if operation is None:
                return
            operation["phase"] = str(event.get("step") or "running")
            operation["last_progress"] = {
                key: event[key]
                for key in [
                    "progress_current",
                    "progress_total",
                    "progress_percent",
                    "timestamp",
                ]
                if key in event
            }

    def _remove_datasource_operation(self, task_id):
        """Stop reporting a datasource operation after terminal delivery."""

        with self._datasource_operations_lock:
            self.active_datasource_operations.pop(str(task_id), None)

    def _acknowledge_datasource_terminal_frame(self, payload):
        """Clear reconnect state after a datasource terminal frame is sent."""

        if payload.get("type") not in {
            "datasource_sync_done",
            "datasource_convert_done",
            "datasource_convert_stopped",
            "datasource_upload_done",
        }:
            return
        task_id = str(payload.get("task_id") or "")
        if not task_id:
            return
        if self._pending_datasource_terminal_frames.get(task_id) is payload:
            self._pending_datasource_terminal_frames.pop(task_id, None)
            self._remove_datasource_operation(task_id)

    def _reported_active_datasource_operations(self):
        """Return a stable snapshot of live datasource operations."""

        with self._datasource_operations_lock:
            return [
                dict(operation)
                for operation in self.active_datasource_operations.values()
            ]

    def _reported_active_runs(self):
        """Return runs executing or awaiting terminal-frame delivery."""

        active_runs = {
            key
            for key in self.running_tasks
            if not key.startswith(
                ("datasource:", "datasource-convert:", "datasource-upload:")
            )
        }
        active_runs.update(
            str(payload["run_uuid"])
            for payload in self._outbox
            if payload.get("type") == "run_done" and payload.get("run_uuid")
        )
        active_runs.update(
            str(payload["run_uuid"])
            for payload in self._pending_terminal_frames.values()
            if payload.get("run_uuid")
        )
        return sorted(active_runs)

    async def _send_hello(self):
        """Send initial LensNode capabilities.

        Sent directly on the socket (not via the durable outbox) and only from
        _on_connected, before the send loop starts — so it is always this
        connection's first frame and never persists across a reconnect. A hello
        left buffered in the durable outbox would otherwise be replayed on the
        next connection carrying a stale active_runs snapshot, triggering a
        spurious reconcile pass server-side.
        """

        personal = dedicated_subscription_node(self.config)
        tasks = [task for task in TASKS if task["name"] == "general_chat"] if personal else TASKS
        dirs = [] if personal else available_dirs(self.config.workspace_path)
        LOGGER.info(
            task_log(
                ("Starting to report LensNode capabilities " f"{self.config.name}."),
                details=[
                    f"WorkspacePath: {self.config.workspace_path}",
                    f"AvailableDirs: {len(dirs)}",
                    f"Tasks: {', '.join(task['name'] for task in TASKS)}",
                ],
            )
        )
        active_runs = self._reported_active_runs()
        active_datasource_operations = self._reported_active_datasource_operations()
        checkpoint_resume_ready = not personal and self._checkpoint_resume_available()
        workspace_id = self._workspace_identity()
        acp_available = not personal and acp_runtime_available(self.config)
        subscription_status = await probe_subscription(self.config) if personal else None
        await self.websocket.send(
            json.dumps(
                {
                    "type": "hello",
                    "executor_instance_id": self.executor_instance_id,
                    "lensnode_name": self.config.name,
                    "protocol_version": self.config.protocol_version,
                    "agent_version": self.config.agent_version,
                    "workspace_path": self.config.workspace_path,
                    **({"workspace_id": workspace_id} if workspace_id else {}),
                    "available_dirs": dirs,
                    "tasks": tasks,
                    "active_runs": active_runs,
                    "active_datasource_operations": active_datasource_operations,
                    "metrics": self._resource_metrics(),
                    "labels": {
                        "mode": "local",
                        "datasource_sync_capacity": max(
                            1,
                            int(
                                getattr(
                                    self.config,
                                    "max_concurrent_datasource_syncs",
                                    1,
                                )
                            ),
                        ),
                        "run_document_attachments": True,
                        "acp_code_qa_v1": acp_available,
                        "acp_general_chat_v1": acp_available,
                        "acp_automation_v1": acp_available,
                        "agent_runtimes_v1": describe_runtimes(self.config),
                        **({SUBSCRIPTION_LABEL: subscription_status} if personal else {}),
                        "session_datasource_download_v1": not personal,
                        "health_probe_v1": True,
                        "run_checkpoint_resume": checkpoint_resume_ready,
                        "run_admission_checkpoint_v1": True,
                        "run_checkpoint_ttl_hours": checkpoint_ttl_hours(),
                        "tenant_storage_v1": True,
                        "chatgpt_read_only_v1": not personal,
                        "testplanit_automation_v1": not personal and testplanit_automation_available(),
                    },
                },
                ensure_ascii=False,
            )
        )

    def _checkpoint_resume_available(self):
        """Return whether durable checkpoint storage is usable."""

        if self._checkpoint_resume_ready is not None:
            return self._checkpoint_resume_ready
        workspace_path = getattr(self.config, "workspace_path", None)
        if not checkpoint_enabled() or not workspace_path:
            self._checkpoint_resume_ready = False
            return False
        try:
            get_checkpoint_saver(workspace_path)
        except Exception:
            LOGGER.exception("Disabling run checkpoint resume: storage is unavailable")
            self._checkpoint_resume_ready = False
            return False
        self._checkpoint_resume_ready = True
        return True

    def _resource_metrics(self):
        """Return lightweight host resource usage for the control plane."""
        cpu_percent = None
        try:
            cpu_count = os.cpu_count() or 1
            cpu_percent = min(100.0, max(0.0, os.getloadavg()[0] / cpu_count * 100))
        except (AttributeError, OSError):
            pass
        memory_percent = None
        try:
            values = {}
            with open("/proc/meminfo", encoding="utf-8") as stream:
                for line in stream:
                    key, value = line.split(":", 1)
                    values[key] = int(value.strip().split()[0])
            total = values.get("MemTotal", 0)
            available = values.get("MemAvailable", values.get("MemFree", 0))
            if total:
                memory_percent = (total - available) / total * 100
        except (OSError, ValueError):
            pass
        disk_percent = None
        try:
            usage = shutil.disk_usage(self.config.workspace_path)
            disk_percent = usage.used / usage.total * 100 if usage.total else None
        except OSError:
            pass
        send_max_s = self._send_max_s
        self._send_max_s = 0.0
        metrics = {
            key: round(value, 1)
            for key, value in {
                "cpu_percent": cpu_percent,
                "memory_percent": memory_percent,
                "disk_percent": disk_percent,
            }.items()
            if value is not None
        }
        metrics.update(self.load_probe.collect())
        metrics["outbox_depth"] = len(self._outbox)
        metrics["outbox_coalesced"] = self._outbox_coalesced
        metrics["send_ms_max"] = round(send_max_s * 1000, 1)
        return metrics

    async def _heartbeat_loop(self):
        """Periodically report workspace state while connected.

        Stops once draining: a heartbeat sets the node ONLINE server-side,
        which would undo the DRAINING state and let new runs be dispatched
        here mid-shutdown.
        """

        while not self.stopping.is_set() and not self.draining.is_set():
            await asyncio.sleep(self.config.heartbeat_interval_s)
            self._restore_pending_run_stop_frames()
            dirs = available_dirs(self.config.workspace_path)
            signature = (
                tuple(item["path"] for item in dirs),
                tuple(task["name"] for task in TASKS),
            )
            self.heartbeat_count += 1
            if self.heartbeat_count == 1 or signature != self.last_report_signature:
                LOGGER.info(
                    task_log(
                        (
                            "Monitoring LensNode heartbeat "
                            f"{self.config.name}. Current status is "
                            "connected. "
                            f"Elapsed time so far: "
                            f"{elapsed_since(self.connected_at or utc_now())}."
                        ),
                        details=[
                            f"AvailableDirs: {len(dirs)}",
                            f"Tasks: {len(TASKS)}",
                        ],
                    )
                )
            self.last_report_signature = signature
            self._enqueue(
                {
                    "type": "heartbeat",
                    "available_dirs": dirs,
                    "tasks": TASKS,
                    "active_datasource_operations": (
                        self._reported_active_datasource_operations()
                    ),
                    "metrics": self._resource_metrics(),
                }
            )

    async def _send_loop(self, websocket):
        """Drain the durable outbox to the control plane over one connection.

        Pops a frame BEFORE awaiting the send (so a concurrent _enqueue that
        drops the oldest frame when the buffer is full can never touch the
        in-flight one), and on a mid-send failure re-queues it at the FRONT so
        the frame and its order survive for the next connection's send loop.
        Waits on _outbox_ready when the outbox is empty.

        Re-delivery is at-least-once: a frame whose bytes reached the server
        before the send raised is re-sent on reconnect. The backend tolerates
        this — a run's final_content frame reconciles the accumulated output —
        matching the reference ws_client design.
        """

        while not self.stopping.is_set():
            while self._outbox:
                payload = self._outbox.popleft()
                try:
                    frame = payload
                    if payload.get("type") == "run_done":
                        frame = {**payload, "node_sent_at": utc_now().isoformat()}
                    started = asyncio.get_running_loop().time()
                    await websocket.send(json.dumps(frame, ensure_ascii=False))
                    self._send_max_s = max(
                        self._send_max_s,
                        asyncio.get_running_loop().time() - started,
                    )
                except (RuntimeError, AttributeError):
                    # The event loop is being torn down (container restart or
                    # deploy). Requeue the frame and stop quietly instead of
                    # surfacing an asyncio teardown artifact as an error.
                    self._outbox.appendleft(payload)
                    self._outbox_ready.set()
                    return
                except Exception:
                    self._outbox.appendleft(payload)
                    self._outbox_ready.set()
                    raise
            self._outbox_ready.clear()
            if self._outbox:
                continue
            await self._outbox_ready.wait()

    def _log_connection_error(self, error):
        """Log WebSocket connection errors."""

        LOGGER.error(
            task_log(
                (
                    "Checked LensNode control channel "
                    f"{self.config.name}. Current status is error."
                ),
                details=[f"Error: {error}"],
            ),
            exc_info=(type(error), error, error.__traceback__),
        )

    def _log_disconnected(self, status_code, message):
        """Log WebSocket close events."""

        details = [
            f"CloseStatus: {status_code}",
            f"CloseMessage: {message}",
        ]
        if self.connected_at:
            details.append(f"ConnectedDuration: {elapsed_since(self.connected_at)}")
        # Snapshot the control-channel health at the moment of the close: a
        # keepalive timeout is decided by what the loop was doing just before.
        for key, value in self._resource_metrics().items():
            details.append(f"{key}: {value}")
        LOGGER.info(
            task_log(
                (
                    "Stopped LensNode control channel "
                    f"{self.config.name}. Current status is disconnected."
                ),
                details=details,
            )
        )


async def _run_client():
    """Run LensNode and bind process signals to graceful shutdown."""

    config = load_config()
    warn_if_verification_disabled(config, LOGGER)
    client = LensNodeClient(config)
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(
            signum,
            lambda: asyncio.create_task(client.stop()),
        )
    await client.run_forever()


def _init_sentry():
    """Initialize Sentry error tracking if configured.

    Reuses the backend's SENTRY_* environment variables so LensNode and
    the backend report into the same Sentry project.
    """

    enabled = os.getenv("SENTRY_ENABLED", "").lower() in ("1", "true", "yes")
    dsn = os.getenv("SENTRY_DSN", "")
    if not enabled or not dsn:
        return

    try:
        import sentry_sdk
    except ImportError:
        LOGGER.warning("sentry-sdk not installed; skipping Sentry init.")
        return

    sentry_sdk.init(
        dsn=dsn,
        environment=os.getenv("SENTRY_ENVIRONMENT", "production"),
        release=os.getenv("SENTRY_RELEASE", "") or None,
        traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
        send_default_pii=os.getenv("SENTRY_SEND_DEFAULT_PII", "false").lower()
        in ("1", "true", "yes"),
    )


def main():
    """CLI entrypoint."""

    logging.basicConfig(
        level="INFO",
        format="%(message)s",
    )
    logging.getLogger("websockets").setLevel(logging.WARNING)
    _init_sentry()
    asyncio.run(_run_client())


if __name__ == "__main__":
    main()
