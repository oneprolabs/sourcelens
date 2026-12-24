import asyncio
import dataclasses
import logging
import math
import re
import threading
import time
from datetime import datetime, timezone

from .checkpoint import cleanup_run_checkpoint
from .logging_utils import elapsed_since, format_duration, task_log, utc_now
from .run_stop import RunStopStore
from .runtime_registry import (
    RuntimeSelectionError, default_runtime, select_runtime, verify_runtime_contract,
)
from .runtime_resources import cleanup_run_runtime_resources
from .tenant_storage import scoped_config
from .trajectory import RunTrajectory

LOGGER = logging.getLogger("lensnode")

# How often the inactivity watchdog checks for stalled output.
WATCHDOG_INTERVAL_S = 5
RUN_ACTIVITY_HEARTBEAT_S = 30

RUN_TIMEOUT_SECONDS = 3600
_TRANSIENT_STATUS_PATTERN = re.compile(r"\b(?:408|429|5\d{2})\b")


def _is_transient_provider_error(exc):
    """Return whether an untyped provider failure is safe to classify."""

    status_code = getattr(exc, "status_code", None)
    try:
        status_code = int(status_code) if status_code is not None else None
    except (TypeError, ValueError):
        status_code = None
    if status_code in {408, 429} or (
        status_code is not None and 500 <= status_code < 600
    ):
        return True
    name = type(exc).__name__.lower()
    message = str(exc).lower()
    return (
        any(
            marker in name or marker in message
            for marker in (
                "badgateway",
                "serviceunavailable",
                "rate_limit",
                "ratelimit",
                "timeout",
                "connection",
                "service is too busy",
                "service unavailable",
                "temporarily unavailable",
            )
        )
        or bool(_TRANSIENT_STATUS_PATTERN.search(message))
    )


def _run_timeout_seconds(command):
    """Resolve the Run deadline independently of transport timeouts."""

    value = command.get("run_timeout_s")
    if (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 0
    ):
        return value
    return RUN_TIMEOUT_SECONDS


def _remaining_run_timeout_seconds(command, now=None):
    """Return the unspent wall-clock budget from the original Run start."""

    timeout_s = _run_timeout_seconds(command)
    remaining = command.get("remaining_run_timeout_s")
    if (
        isinstance(remaining, (int, float))
        and not isinstance(remaining, bool)
        and math.isfinite(remaining)
        and remaining >= 0
    ):
        return min(remaining, timeout_s)
    raw_started_at = command.get("run_started_at")
    if not isinstance(raw_started_at, str) or not raw_started_at.strip():
        return timeout_s
    try:
        started_at = datetime.fromisoformat(
            raw_started_at.strip().replace("Z", "+00:00")
        )
    except ValueError:
        return timeout_s
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    elapsed_s = max((current - started_at).total_seconds(), 0)
    return max(timeout_s - elapsed_s, 0)


def _wrapup_grace_seconds(timeout_s):
    """Reserve bounded time for a tool-free answer before hard timeout."""

    return min(60.0, max(5.0, timeout_s * 0.2), timeout_s * 0.5)


class RunStalledError(TimeoutError):
    """No transport activity at all for the whole idle window.

    The gateway heartbeats every few seconds while a model call is in
    flight, so tripping this means the pipe to the gateway is dead or
    the agent is wedged between calls — distinct from MODEL_TIMEOUT,
    which the gateway reports when the provider itself times out.
    """

    code = "NO_ACTIVITY_TIMEOUT"


class RunDeadlineExceededError(TimeoutError):
    """The run exceeded its configured total wall-clock duration."""

    code = "RUN_TIMEOUT"


def _failure_error_code(exc):
    """Map a run failure to a stable, user-facing error code.

    Timeouts (the inactivity watchdog, the gateway httpx read timeout, or
    a litellm timeout after its retries) all collapse to MODEL_TIMEOUT so
    the UI can explain that the model was too slow rather than showing a
    raw exception. Other failures keep their message for debugging.
    """

    code = getattr(exc, "code", "")
    if code:
        return str(code)
    name = type(exc).__name__.lower()
    message = str(exc).lower()
    if isinstance(exc, TimeoutError) or "timeout" in name or "timeout" in message:
        return "MODEL_TIMEOUT"
    if "model_unavailable" in name or "model_unavailable" in message:
        return "MODEL_UNAVAILABLE"
    if _is_transient_provider_error(exc):
        return "MODEL_UNAVAILABLE"
    stream_error_markers = [
        "chunked",
        "incomplete",
        "peer closed",
        "remote protocol",
        "connection reset",
        "connection closed",
    ]
    if any(marker in name or marker in message for marker in stream_error_markers):
        return "MODEL_STREAM_ERROR"
    return str(exc)


def _execution_step_type(command):
    """Return the run step type for progress events."""

    if command.get("task") == "general_chat":
        return "general_chat"
    return "retrieval"


async def _cleanup_after_cancelled_worker(
    answer_task,
    run_uuid,
    workspace_path,
    runtime_path=None,
    execution_workspace=None,
):
    """Clean durable Run state after its synchronous worker has stopped."""

    while answer_task is not None:
        try:
            await asyncio.shield(answer_task)
            break
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            break
        except Exception:
            break
    lock = None
    if execution_workspace or workspace_path:
        store = RunStopStore(execution_workspace or getattr(workspace_path, "legacy_workspace", workspace_path))
        while lock is None:
            try:
                lock = store.acquire_run_lock(run_uuid, exclusive=True)
            except OSError:
                LOGGER.exception("Unable to lock Run cleanup")
                return
            if lock is None:
                await asyncio.sleep(0.1)
    try:
        cleanup_run_checkpoint(run_uuid, workspace_path)
        cleanup_run_runtime_resources(workspace_path, run_uuid)
        if runtime_path and runtime_path != workspace_path:
            cleanup_run_runtime_resources(runtime_path, run_uuid)
    finally:
        if lock is not None:
            lock.release()


TASKS = [
    {
        "name": "knowledge_qa",
        "title": "Knowledge Q&A",
        "description": (
            "Answer questions over selected documents and code workspaces "
            "using read-only search and evidence reading."
        ),
        "recommended_questions": [
            "What does this project do?",
            "Where is this feature documented or implemented?",
            "What does this configuration mean?",
        ],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "target_dirs": {"type": "array"},
            },
            "required": ["question", "target_dirs"],
        },
    },
    {
        "name": "code_analysis",
        "title": "Code Analysis",
        "description": (
            "Analyze implementation logic, module responsibilities, "
            "important files, and code flows in selected workspaces."
        ),
        "recommended_questions": [
            "How is the login flow implemented?",
            "Which files implement the billing feature?",
            "What is the call path for this API?",
        ],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "target_dirs": {"type": "array"},
            },
            "required": ["question", "target_dirs"],
        },
    },
    {
        "name": "general_chat",
        "title": "General Chat",
        "description": (
            "Chat and complete tasks with bound Skills and bundled scripts "
            "without searching workspace directories."
        ),
        "recommended_questions": [
            "Use the available capabilities to complete this task.",
            "Follow the configured workflow for this request.",
            "Help me complete this request without workspace retrieval.",
        ],
        "input_schema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
            },
            "required": ["question"],
        },
    },
]


class LensNodeExecutor:
    """Translate LensNode protocol commands into registered Runtime execution."""

    def __init__(self, config, http_client=None, plugin_http_pool=None):
        self._default_runtime_id, self._default_registration = default_runtime()
        self.agent = self._default_registration.factory(
            config,
            http_client=http_client,
            plugin_http_pool=plugin_http_pool,
        )
        self._runtime_agents = {}
        self._pending_workers = {}
        self._pending_cleanup_runs = set()

    @classmethod
    def _cache_value(cls, value):
        """Freeze a config value into a stable, bounded cache key component."""

        if isinstance(value, dict):
            return tuple(sorted((key, cls._cache_value(item)) for key, item in value.items()))
        if isinstance(value, (list, tuple, set, frozenset)):
            items = [cls._cache_value(item) for item in value]
            return tuple(sorted(items, key=repr)) if isinstance(value, (set, frozenset)) else tuple(items)
        try:
            hash(value)
        except TypeError:
            if hasattr(value, "__dict__"):
                return tuple(sorted(
                    (key, cls._cache_value(item)) for key, item in vars(value).items()
                ))
            return ("id", id(value))
        return value

    @classmethod
    def _config_cache_key(cls, config):
        """Identify a runtime configuration by value when it can be inspected."""

        if dataclasses.is_dataclass(config):
            return (
                "dataclass",
                type(config),
                tuple(
                    (field.name, cls._cache_value(getattr(config, field.name)))
                    for field in dataclasses.fields(config)
                ),
            )
        if hasattr(config, "__dict__"):
            return (
                "object",
                type(config),
                tuple(sorted(
                    (key, cls._cache_value(item)) for key, item in vars(config).items()
                )),
            )
        return ("id", id(config))

    def _agent_for(self, runtime_id, runtime, config):
        """Reuse the declared default agent or a cached runtime for this config."""

        agent = getattr(self, "agent", None)
        default_runtime_id = getattr(self, "_default_runtime_id", None)
        if default_runtime_id is None:
            try:
                default_runtime_id, _ = default_runtime()
            except RuntimeSelectionError:
                default_runtime_id = None
        default_registration = getattr(self, "_default_registration", None)
        if (
            runtime_id == default_runtime_id
            and (default_registration is None or default_registration is runtime)
            and config is getattr(agent, "config", None)
        ):
            return agent
        cache = getattr(self, "_runtime_agents", None)
        if cache is None:
            cache = {}
            self._runtime_agents = cache
        key = (runtime_id, id(runtime), self._config_cache_key(config))
        cached = cache.get(key)
        if cached is not None:
            return cached
        instance = runtime.factory(
            config,
            http_client=getattr(agent, "http_client", None),
            plugin_http_pool=getattr(agent, "plugin_http_pool", None),
        )
        cache[key] = instance
        return instance

    def _track_pending_worker(self, run_uuid, worker_task):
        """Track a timed-out agent task until its worker has stopped."""

        pending_workers = getattr(self, "_pending_workers", None)
        if pending_workers is None:
            pending_workers = {}
            self._pending_workers = pending_workers
        pending_workers[run_uuid] = worker_task

        def discard_finished_worker(task):
            try:
                task.exception()
            except asyncio.CancelledError:
                pass
            if pending_workers.get(run_uuid) is task:
                pending_workers.pop(run_uuid, None)

        worker_task.add_done_callback(discard_finished_worker)

    def defer_cleanup_until_worker_stops(
        self, run_uuid, workspace_path, runtime_path=None
    ):
        """Defer acknowledged terminal cleanup for an active worker."""

        worker_task = getattr(self, "_pending_workers", {}).get(run_uuid)
        if not workspace_path and (worker_task is None or worker_task.done()):
            return False
        cleanup_runs = getattr(self, "_pending_cleanup_runs", None)
        if cleanup_runs is None:
            cleanup_runs = set()
            self._pending_cleanup_runs = cleanup_runs
        if run_uuid in cleanup_runs:
            return True
        cleanup_runs.add(run_uuid)

        async def cleanup():
            try:
                await _cleanup_after_cancelled_worker(
                    worker_task,
                    run_uuid,
                    workspace_path,
                    runtime_path,
                    getattr(getattr(getattr(self, "agent", None), "config", None), "workspace_path", None),
                )
            finally:
                cleanup_runs.discard(run_uuid)

        asyncio.create_task(cleanup())
        return True

    async def drain_pending_workers(self):
        """Wait until cancelled synchronous Run workers have unwound."""

        while True:
            pending_workers = getattr(self, "_pending_workers", {})
            tasks = [
                task for task in pending_workers.values() if not task.done()
            ]
            if not tasks:
                return
            await asyncio.gather(*tasks, return_exceptions=True)

    async def wait_for_worker(self, run_uuid):
        """Wait for one Run worker without cancelling it with its wrapper."""

        interrupted = False
        while True:
            worker_task = getattr(self, "_pending_workers", {}).get(run_uuid)
            if worker_task is None or worker_task.done():
                return interrupted
            try:
                await asyncio.shield(worker_task)
            except asyncio.CancelledError:
                interrupted = True
                continue
            except Exception:
                return interrupted

    async def execute(self, command, emit):
        """Execute one run_start command and emit protocol frames."""

        try:
            config = scoped_config(self.agent.config, command.get("tenant_uuid"))
        except (OSError, ValueError, RuntimeError):
            emit({
                "type": "run_done",
                "run_uuid": command["run_uuid"],
                "status": "failed",
                "error": "TENANT_STORAGE_INVALID",
                "detail": {"message": "The workspace is temporarily unavailable."},
            })
            return
        try:
            runtime_id, runtime = select_runtime(command)
            verify_runtime_contract(command, config, runtime_id)
        except RuntimeSelectionError as exc:
            emit({
                "type": "run_done",
                "run_uuid": command["run_uuid"],
                "status": "failed",
                "error": "RUNTIME_UNAVAILABLE",
                "detail": {"message": str(exc)},
            })
            return
        agent = self._agent_for(runtime_id, runtime, config)
        answer = agent.answer
        runtime_name = runtime.label
        cancel_task_on_stop = runtime.cancel_task_on_stop
        started_at = utc_now()
        run_uuid = command["run_uuid"]
        trajectory = RunTrajectory(
            run_uuid,
            emit,
            start_sequence=command.get("trace_cursor") or 0,
            attempt=command.get("trace_attempt") or 1,
        )
        command["_trajectory"] = trajectory
        run_call_id = f"run:{run_uuid}"
        trajectory.record(
            "run.started",
            {
                "name": "run",
                "task": command.get("task"),
                "question": command.get("question") or "",
                "history": command.get("history") or [],
                "target_dirs": command.get("target_dirs") or [],
                "model_ref": command.get("agent_model_ref"),
                "settings": command.get("settings") or {},
                "resume": bool(command.get("resume")),
            },
            call_id=run_call_id,
        )
        trajectory.push_span(run_call_id)
        for history_message in command.get("history") or []:
            trajectory.record(
                "context.message",
                {"message": history_message},
            )
        trajectory.record(
            "user.message",
            {
                "content": command.get("question") or "",
                "image_count": len(command.get("image_data_urls") or []),
            },
        )
        task = command.get("task") or "unknown"
        step_type = _execution_step_type(command)
        target_dirs = command.get("target_dirs") or []
        timeout_s = _run_timeout_seconds(command)
        cleanup_deferred = False
        remaining_timeout_s = _remaining_run_timeout_seconds(command)
        idle_timeout_s = getattr(
            config, "run_idle_timeout_s", 180
        )
        target_dir_names = ", ".join(
            item.get("path", "") for item in target_dirs
        ) or "none"
        start_message = task_log(
            (
                f"Starting to run command: {task}({run_uuid}). "
                f"Run timeout {format_duration(timeout_s)}, "
                f"remaining {format_duration(remaining_timeout_s)}, "
                f"idle timeout {format_duration(idle_timeout_s)}."
            ),
            started_at,
            [
                f"Task: {task}",
                f"TargetDirs: {target_dir_names}",
                f"AgentModelRef: {command.get('agent_model_ref') or 'none'}",
            ],
        )
        LOGGER.info(start_message)
        emit(
            {
                "type": "run_event",
                "run_uuid": run_uuid,
                "step_type": step_type,
                "status": "running",
                "detail": {
                    "message": start_message,
                    "task": task,
                    "target_dirs": target_dirs,
                    "run_timeout_s": timeout_s,
                    "remaining_run_timeout_s": remaining_timeout_s,
                    "idle_timeout_s": idle_timeout_s,
                },
            }
        )

        try:
            progress_message = task_log(
                (
                    f"Running command {task}({run_uuid}). Current status is "
                    f"running {runtime_name}. Elapsed time so far: "
                    f"{elapsed_since(started_at)}. Remaining Timeout: "
                    f"{format_duration(remaining_timeout_s)}."
                )
            )
            LOGGER.info(progress_message)
            emit(
                {
                    "type": "run_event",
                    "run_uuid": run_uuid,
                    "step_type": step_type,
                    "status": "running",
                    "detail": {
                        "message": progress_message,
                    },
                }
            )

            loop = asyncio.get_running_loop()
            activity = {"at": loop.time()}
            deadline_at = loop.time() + remaining_timeout_s
            wrapup_at = deadline_at - _wrapup_grace_seconds(
                remaining_timeout_s
            )
            cancel_event = threading.Event()
            wrapup_event = threading.Event()

            def touch_activity():
                activity["at"] = loop.time()

            def emit_progress(message, extra_detail=None):
                detail = {
                    "message": message,
                }
                if extra_detail:
                    detail.update(extra_detail)
                agent_event = detail.get("agent_event")
                if agent_event:
                    trajectory.record(
                        _trajectory_runtime_event_type(agent_event),
                        {
                            "name": agent_event,
                            **detail,
                        },
                        turn=detail.get("turn"),
                        step=detail.get("step"),
                        call_id=detail.get("call_id"),
                        parent_call_id=detail.get("parent_call_id"),
                    )
                if cancel_event.is_set() or trajectory.finished:
                    return
                touch_activity()
                emit(
                    {
                        "type": "run_event",
                        "run_uuid": run_uuid,
                        "step_type": step_type,
                        "status": "running",
                        "detail": detail,
                    }
                )

            def emit_output(content, reset=False):
                if cancel_event.is_set() or trajectory.finished:
                    return
                touch_activity()
                emit(
                    {
                        "type": "run_output",
                        "run_uuid": run_uuid,
                        "content_delta": content,
                        "reset": reset,
                    }
                )

            def emit_checkpoint_ready():
                dispatch_id = command.get("dispatch_id")
                if not dispatch_id or cancel_event.is_set():
                    return
                emit(
                    {
                        "type": "run_checkpoint_ready",
                        "run_uuid": run_uuid,
                        "dispatch_id": str(dispatch_id),
                    }
                )

            # Inactivity watchdog on TRANSPORT activity, not user-visible
            # output: any gateway SSE event (heartbeats, reasoning and
            # tool-call tokens) refreshes the clock via on_activity, so a
            # silent long model call never trips it. Provider stalls are
            # the gateway's call to make (litellm read timeout -> error
            # event); this watchdog only fires when the pipe itself dies.
            # Cancelling the asyncio task cannot stop the agent worker
            # thread, so cancel_event tells the thread to unwind at its
            # next chunk or model-call boundary and mutes its late emits.
            answer_options = {
                "emit_progress": emit_progress,
                "emit_output": emit_output,
                "on_activity": touch_activity,
                "cancel_event": cancel_event,
                "wrapup_event": wrapup_event,
            }
            if command.get("dispatch_id"):
                answer_options["on_checkpoint_ready"] = (
                    emit_checkpoint_ready
                )
            # Budget provider work against the same cutoff as the Run's tool-free wrapup.
            command["_plugin_tool_deadline"] = time.monotonic() + (wrapup_at - loop.time())
            answer_task = asyncio.create_task(answer(command, **answer_options))

            async def emit_run_activity():
                """Keep the control plane informed during long model calls."""

                interval_s = min(
                    RUN_ACTIVITY_HEARTBEAT_S,
                    max(idle_timeout_s / 2, 1),
                )
                while True:
                    await asyncio.sleep(interval_s)
                    if cancel_event.is_set() or answer_task.done():
                        return
                    if (
                        not command.get("dispatch_id")
                        or loop.time() - activity["at"] > idle_timeout_s
                    ):
                        continue
                    emit(
                        {
                            "type": "run_admitted",
                            "run_uuid": run_uuid,
                            "dispatch_id": str(command["dispatch_id"]),
                            "activity_heartbeat": True,
                        }
                    )

            activity_task = asyncio.create_task(emit_run_activity())

            def stop_answer_task():
                """Signal a timed-out worker and track it until it exits."""

                cancel_event.set()
                if cancel_task_on_stop:
                    answer_task.cancel()
                self._track_pending_worker(run_uuid, answer_task)

            try:
                while True:
                    remaining_s = deadline_at - loop.time()
                    if remaining_s <= 0:
                        stop_answer_task()
                        raise RunDeadlineExceededError(
                            "Run exceeded total wall-clock timeout of "
                            f"{format_duration(timeout_s)}."
                        )
                    if not wrapup_event.is_set() and loop.time() >= wrapup_at:
                        wrapup_event.set()
                        emit_progress(
                            task_log(
                                "Soft deadline reached; requesting a "
                                "best-effort final answer."
                            ),
                            {
                                "agent_event": (
                                    "deepagents.agent.soft_deadline.requested"
                                ),
                                "remaining_s": max(0, int(remaining_s)),
                            },
                        )
                    wait_timeout_s = min(
                        WATCHDOG_INTERVAL_S,
                        remaining_s,
                    )
                    if not wrapup_event.is_set():
                        wait_timeout_s = min(
                            wait_timeout_s,
                            max(0, wrapup_at - loop.time()),
                        )
                    done, _ = await asyncio.wait(
                        {answer_task},
                        timeout=wait_timeout_s,
                    )
                    if answer_task in done:
                        result = answer_task.result()
                        break
                    if loop.time() >= deadline_at:
                        stop_answer_task()
                        raise RunDeadlineExceededError(
                            "Run exceeded total wall-clock timeout of "
                            f"{format_duration(timeout_s)}."
                        )
                    if loop.time() - activity["at"] > idle_timeout_s:
                        stop_answer_task()
                        raise RunStalledError(
                            "Run saw no gateway activity for "
                            f"{format_duration(idle_timeout_s)}; aborting."
                        )
            except asyncio.CancelledError:
                # run_cancel cancels this coroutine, which does not cancel
                # answer_task or its worker thread on its own. Signal the
                # worker and track it until it stops issuing model calls.
                cancel_event.set()
                if cancel_task_on_stop:
                    answer_task.cancel()
                self._track_pending_worker(run_uuid, answer_task)
                if command.get("_explicit_cancel"):
                    paths = getattr(config, "storage_paths", None)
                    workspace_path = paths or getattr(config, "workspace_path", None)
                    runtime_path = paths or getattr(config, "runtime_path", None)
                    cleanup_deferred = self.defer_cleanup_until_worker_stops(
                        run_uuid,
                        workspace_path,
                        runtime_path,
                    )
                raise
            finally:
                activity_task.cancel()
                await asyncio.gather(activity_task, return_exceptions=True)
            samples = result.get("samples") or []
            sample_paths = [item["path"] for item in samples]
            retrieval_done_message = task_log(
                (
                    f"Finish running {runtime_name} for {task}({run_uuid}). "
                    f"Actual duration: {elapsed_since(started_at)}."
                ),
                details=[
                    f"SampleCount: {len(samples)}",
                    f"SamplePaths: {', '.join(sample_paths) or 'none'}",
                ],
            )
            LOGGER.info(retrieval_done_message)
            emit(
                {
                    "type": "run_event",
                    "run_uuid": run_uuid,
                    "step_type": step_type,
                    "status": "done",
                    "detail": {
                        "message": retrieval_done_message,
                        "sample_count": len(samples),
                        "sample_paths": sample_paths,
                        "stop_reason": result.get("stop_reason"),
                        "token_usage": result.get("token_usage") or {},
                        "planned_evidence": (
                            result.get("planned_evidence") or {}
                        ),
                        "citations": [
                            {
                                key: value
                                for key, value in citation.items()
                                if key != "source"
                            }
                            for citation in result.get("citations") or []
                        ],
                    },
                }
            )
            trajectory.record(
                "assistant.message",
                {
                    "content": result["answer"],
                    "citations": result.get("citations") or [],
                },
            )
            emit(
                {
                    "type": "run_output",
                    "run_uuid": run_uuid,
                    "final_content": result["answer"],
                    "citations": result.get("citations") or [],
                    "planned_evidence": (
                        result.get("planned_evidence") or {}
                    ),
                }
            )
            done_message = task_log(
                (
                    f"Finish running command {task}({run_uuid}). Actual "
                    f"duration: {elapsed_since(started_at)}."
                )
            )
            LOGGER.info(done_message)
            lifecycle = "failed" if result.get("status") == "failed" else "completed"
            outcome = result.get("outcome") or ("blocked" if lifecycle == "failed" else "completed")
            trajectory.interrupt_open_calls("run_finished")
            health = "failed" if lifecycle == "failed" else trajectory.health
            if outcome in {"partial", "blocked"}:
                health = "degraded" if health != "failed" else health
            trajectory.record(
                f"run.{lifecycle}",
                {
                    "status": result.get("status") or "done",
                    "deliverable_uuids": list((command.get("_deliverables") or {}).values()),
                    "lifecycle": lifecycle,
                    "outcome": outcome,
                    "health": health,
                    "termination_detail": result.get("termination_detail") or {},
                    "stop_reason": result.get("stop_reason"),
                    "token_usage": result.get("token_usage") or {},
                    "duration_ms": int(
                        (utc_now() - started_at).total_seconds() * 1000
                    ),
                },
                call_id=run_call_id,
                parent_call_id="",
            )
            emit(
                {
                    "type": "run_done",
                    "run_uuid": run_uuid,
                    "status": result.get("status") or "done",
                    "deliverable_uuids": list((command.get("_deliverables") or {}).values()),
                    "outcome": result.get("outcome") or "completed",
                    "final_content": result["answer"],
                    "citations": result.get("citations") or [],
                    "planned_evidence": (
                        result.get("planned_evidence") or {}
                    ),
                    "termination_detail": (
                        result.get("termination_detail") or {}
                    ),
                    "detail": {
                        "message": done_message,
                    },
                }
            )
        except asyncio.CancelledError:
            cancel_reason = "cancelled" if command.get("_explicit_cancel") else "worker_shutdown"
            trajectory.interrupt_open_calls(cancel_reason)
            trajectory.record(
                "run.cancelled",
                {
                    "status": "cancelled",
                    "lifecycle": "cancelled",
                    "health": "degraded",
                    "outcome": "blocked",
                    "reason": cancel_reason,
                },
                call_id=run_call_id,
                parent_call_id="",
            )
            raise
        except Exception as exc:
            error_code = _failure_error_code(exc)
            failed_message = task_log(
                (
                    f"Failed running command {task}({run_uuid}). Actual "
                    f"duration: {elapsed_since(started_at)}."
                ),
                details=[
                    f"ErrorType: {type(exc).__name__}",
                    f"Error: {exc}",
                ],
            )
            LOGGER.error(failed_message)
            trajectory.interrupt_open_calls(
                "timeout" if isinstance(exc, (RunDeadlineExceededError, RunStalledError)) else "runtime_failure"
            )
            trajectory.record(
                "run.failed",
                {
                    "status": "failed",
                    "lifecycle": "failed",
                    "health": "failed",
                    "outcome": "blocked",
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "code": error_code,
                },
                call_id=run_call_id,
                parent_call_id="",
            )
            emit(
                {
                    "type": "run_event",
                    "run_uuid": run_uuid,
                    "step_type": step_type,
                    "status": "failed",
                    "detail": {
                        "message": failed_message,
                        "error": error_code,
                        "exception": str(exc),
                    },
                }
            )
            emit(
                {
                    "type": "run_done",
                    "run_uuid": run_uuid,
                    "status": "failed",
                    "error": error_code,
                    "outcome": "blocked",
                    "termination_detail": {
                        "reason": "runtime_failure",
                        "code": error_code,
                    },
                    "detail": {
                        "message": failed_message,
                    },
                }
            )
        finally:
            if command.get("_explicit_cancel") and not cleanup_deferred:
                paths = getattr(config, "storage_paths", None)
                workspace_path = paths or getattr(config, "workspace_path", None)
                runtime_path = paths or getattr(config, "runtime_path", None)
                cleanup_deferred = self.defer_cleanup_until_worker_stops(
                    run_uuid,
                    workspace_path,
                    runtime_path,
                )
                if not cleanup_deferred:
                    cleanup_run_checkpoint(run_uuid, workspace_path)
                    cleanup_run_runtime_resources(runtime_path, run_uuid)


def _trajectory_runtime_event_type(agent_event):
    """Project internal runtime names onto the trajectory vocabulary."""

    name = str(agent_event)
    if name in {
        "model.started", "model.completed", "model.failed", "tool.started", "tool.completed", "tool.failed"
    }:
        return name
    if "summarization.compacted" in name:
        return "compaction.completed"
    if "summarization" in name:
        return "compaction.event"
    if name.endswith(".resume"):
        return "checkpoint.restored"
    if "retry" in name or "recovery" in name:
        return "retry.event"
    if ".turn." in name:
        return "turn.event"
    return "step.event"
