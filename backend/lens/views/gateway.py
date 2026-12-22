"""LensNode-authenticated AI gateway, skill package, and upload views."""

import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.http import FileResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from agentcore_metering.adapters.django.models import LLMUsage
from lens.citations import public_run_citations, sanitize_run_citations
from lens.document_attachments import (
    document_attachment_storage,
    get_document_attachment,
)
from lens.llm_resilience import (
    MODEL_UNAVAILABLE,
    call_and_track_with_fallback,
    is_transient_provider_error,
)
from lens.model_errors import model_error_code
from lens.models import (
    DataSourceVersion,
    Run,
    RunExecution,
    RunOutputFile,
    Skill,
)
from lens.runtime_capabilities import SNAPSHOT_KEY
from lens.runtime_connections import (
    CONNECTION_SNAPSHOT_KEY,
    LOCAL_DEEP_AGENTS,
    connection_runtime_id,
    is_subscription_node,
    is_subscription_snapshot,
)
from lens.services import (
    LensNodeDispatchError,
    create_delegated_run,
)
from lens.skill_packages import package_zip_bytes

from .base import EventStreamRenderer, LensNodeAuthMixin


class LensNodeDatasourceSyncResultView(LensNodeAuthMixin, APIView):
    """Accept a completed datasource archive from its LensNode."""

    authentication_classes = []
    permission_classes = []

    def post(self, request, uuid: uuid.UUID):
        """Store a bounded archive and publish a datasource version."""

        from lens.models import DataSource
        from lens.datasource.storage_paths import DatasourceMediaPaths
        from lens.datasource.versions import record_datasource_versions

        lensnode = self._authenticate_lensnode(request)
        if lensnode is None:
            return Response(status=status.HTTP_401_UNAUTHORIZED)
        datasource = get_object_or_404(DataSource, uuid=uuid)
        if datasource.lensnode_id not in (None, lensnode.uuid):
            return Response(status=status.HTTP_404_NOT_FOUND)
        task_id = str(request.data.get("task_id") or "")
        if task_id:
            from agentcore_task.adapters.django.models import TaskExecution

            task = TaskExecution.objects.filter(
                task_id=task_id,
                metadata__datasource_uuid=str(datasource.uuid),
                metadata__lensnode_uuid=str(lensnode.uuid),
            ).first()
            if task is None:
                return Response(status=status.HTTP_404_NOT_FOUND)
        else:
            return Response({"detail": "task_id is required"}, status=400)
        upload = request.FILES.get("archive")
        if upload is None:
            return Response({"detail": "archive is required"}, status=400)
        paths = DatasourceMediaPaths.for_datasource(datasource)
        item = datasource.items.filter(status="active").order_by("uuid").first()
        if item is None:
            item = datasource.items.create(
                name=datasource.name,
                source_type=datasource.source_type,
                config=datasource.datasource_config,
                storage_key=paths.item_key(uuid.uuid4()),
            )
        try:
            root = paths.resolve_key(item.storage_key)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=409)
        temporary = Path(tempfile.mkdtemp(dir=paths.media))
        try:
            if upload.size > 1_100 * 1024 * 1024:
                return Response({"detail": "archive too large"}, status=413)
            total = 0
            file_count = 0
            with zipfile.ZipFile(upload) as bundle:
                for entry in bundle.infolist():
                    path = PurePosixPath(entry.filename)
                    total += entry.file_size
                    file_count += 1
                    if (path.is_absolute() or ".." in path.parts
                            or "\\" in entry.filename
                            or total > 1024 * 1024 * 1024
                            or file_count > 100000):
                        return Response({"detail": "invalid archive"}, status=400)
                    destination = temporary / path
                    if entry.is_dir():
                        destination.mkdir(parents=True, exist_ok=True)
                    else:
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        with bundle.open(entry) as source, destination.open("wb") as target:
                            shutil.copyfileobj(source, target)
            root.parent.mkdir(parents=True, exist_ok=True)
            shutil.rmtree(root, ignore_errors=True)
            temporary.rename(root)
            record_datasource_versions(datasource)
        except (OSError, ValueError, zipfile.BadZipFile):
            return Response({"detail": "DATASOURCE_PUBLISH_FAILED"}, status=409)
        finally:
            shutil.rmtree(temporary, ignore_errors=True)
        return Response({"status": "success"})


# While a provider call is thinking (reasoning, composing a tool call)
# the SSE stream can carry no tokens for minutes. Periodic heartbeats
# prove transport liveness to the LensNode watchdog so it only aborts
# on a genuinely dead pipe, never on a quiet-but-alive model call.
GATEWAY_STREAM_HEARTBEAT_S = 10
RUN_BUDGET_LOCK_TIMEOUT_S = 120
RUN_BUDGET_WAIT_TIMEOUT_S = 30
MAX_PROVIDER_REQUEST_TOKENS = 393216
OBSERVATION_ID_PATTERN = re.compile(r"^(?!0{16}$)[0-9a-f]{16}$")
GENERATION_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
EMPTY_RESPONSE_FINISH_REASON_PATTERN = re.compile(
    r"finish_reason=(?P<quote>['\"])(?P<reason>[^'\"]+)"
    r"(?P=quote)"
)


class LensNodeAIGatewayView(LensNodeAuthMixin, APIView):
    """AI gateway endpoint authenticated by the LensNode token."""

    authentication_classes = []
    permission_classes = []
    renderer_classes = [JSONRenderer, EventStreamRenderer]

    def post(self, request):
        """Proxy one metered LLM call on behalf of a LensNode."""

        lensnode = self._authenticate_lensnode(request)
        if lensnode is None:
            return Response(
                {"detail": "Invalid LensNode token."},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if is_subscription_node(lensnode):
            return Response({"detail": "Personal subscription nodes cannot use the platform gateway."}, status=403)
        model_ref = request.data.get("model_ref")
        messages = request.data.get("messages")
        if not model_ref or not isinstance(messages, list):
            return Response(
                {"detail": "model_ref and messages are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )


        tracker_state = {
            "source_type": "lensnode_gateway",
            "lensnode_uuid": str(lensnode.uuid),
        }
        correlation = {}
        run_uuid = request.data.get("run_uuid")
        conversion_token = request.data.get("conversion_token")
        if conversion_token:
            if not isinstance(conversion_token, str) or len(conversion_token) > 16384:
                return Response({"detail": "Invalid conversion authorization."}, status=400)
            if run_uuid or request.data.get("stream") or request.data.get("tools") or request.data.get("trace_context"):
                return Response({"detail": "Invalid conversion model request."}, status=400)
            from lens.datasource.model_access import conversion_tracker_state
            from lens.models import DataSource

            try:
                tracker_state = conversion_tracker_state(conversion_token, lensnode, model_ref)
            except (signing.BadSignature, ValueError, TypeError, KeyError, DataSource.DoesNotExist, ValidationError):
                return Response({"detail": "Conversion model authorization is unavailable."}, status=403)
        elif not run_uuid:
            return Response({"detail": "run_uuid is required for model authorization."}, status=400)
        trace_context = request.data.get("trace_context")
        if trace_context is not None and not self._valid_trace_context(
            trace_context,
            run_uuid,
        ):
            return Response(
                {"detail": "Invalid trace_context."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        run = None
        if run_uuid:
            try:
                run = Run.objects.select_related("session").get(
                    uuid=run_uuid
                )
            except (Run.DoesNotExist, ValidationError):
                return Response(
                    {"detail": "Run not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            if run.lensnode_id != lensnode.id:
                return Response(
                    {"detail": "Run does not belong to this LensNode."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            tracker_state["user_id"] = run.session.user_id
            tracker_state["_model_scope"] = (run.tenant,)
            from lens.model_scope import authorized_model_ref, default_model_ref

            snapshot = getattr(getattr(run, "execution", None), "runtime_snapshot", {}) or {}
            if is_subscription_snapshot(snapshot):
                return Response({"detail": "Personal subscription Runs cannot use the platform gateway."}, status=403)
            connection = snapshot.get(CONNECTION_SNAPSHOT_KEY)
            if connection is not None and not connection_runtime_id(connection):
                return Response({"detail": "The Run's runtime connection is unavailable."}, status=403)
            allowed_refs = set((snapshot.get("model_refs") or {}).values())
            allowed_refs.update(
                item.get("agent_model_ref") for item in snapshot.get("subagents", []) if isinstance(item, dict)
            )
            if SNAPSHOT_KEY not in snapshot and connection in (None, LOCAL_DEEP_AGENTS) and run.tenant_id:
                tenant_default_model = default_model_ref(run.tenant)
                if tenant_default_model:
                    allowed_refs.add(tenant_default_model)
            if str(model_ref) not in {str(ref) for ref in allowed_refs if ref}:
                return Response({"detail": "Model is not bound to this Run."}, status=403)
            try:
                authorized_model_ref(model_ref, run.tenant)
            except ValueError:
                return Response({"detail": "Model is not authorized for this Run."}, status=403)
            correlation["run_uuid"] = str(run.uuid)
            if run.session.api_key_id:
                correlation["api_key_uuid"] = str(run.session.api_key_id)
            correlation["is_subagent"] = bool(
                request.data.get("is_subagent")
            )
        if correlation:
            tracker_state["metadata"] = correlation
            tracker_state["litellm_metadata"] = {
                "session_id": str(run.session.uuid),
                "trace_user_id": str(run.session.user_id) if run.session.user_id is not None else None,
                "trace_name": "sourcelens.run",
                "trace_id": run.uuid.hex,
                "existing_trace_id": run.uuid.hex,
                "trace_metadata": correlation.copy(),
            }
            if trace_context is not None:
                tracker_state["litellm_metadata"].update(trace_context)
                tracker_state["otel_traceparent"] = (
                    f"00-{run.uuid.hex}-"
                    f"{trace_context['parent_observation_id']}-01"
                )
        max_tokens = request.data.get("max_tokens")
        if max_tokens:
            try:
                max_tokens = min(max(int(max_tokens), 1), MAX_PROVIDER_REQUEST_TOKENS)
            except (TypeError, ValueError, OverflowError):
                return Response({"detail": "max_tokens must be an integer."}, status=400)
        final_synthesis = bool(request.data.get("runtime_final_synthesis"))
        budget_lock = self._acquire_parent_budget_lock(
            run, allow_overage=final_synthesis
        )
        if run_uuid and budget_lock == "exhausted":
            return Response(
                {
                    "code": "RUN_TOKEN_BUDGET_EXHAUSTED",
                    "detail": "The parent Run token budget has been exhausted.",
                },
                status=status.HTTP_409_CONFLICT,
            )
        if run_uuid and budget_lock is None:
            return Response(
                {
                    "code": "RUN_TOKEN_BUDGET_BUSY",
                    "detail": "Another model call is reserving this Run budget.",
                },
                status=status.HTTP_409_CONFLICT,
            )
        run_output_ceiling = MAX_PROVIDER_REQUEST_TOKENS if run is not None else None
        if budget_lock == "final_overage":
            run_output_ceiling = 4096
        elif isinstance(budget_lock, tuple):
            run_output_ceiling = min(budget_lock[4], MAX_PROVIDER_REQUEST_TOKENS)
        if request.data.get("stream"):
            return self._stream_response(
                lensnode,
                model_ref,
                messages,
                tracker_state,
                request.data,
                budget_lock,
                max_tokens,
                run_output_ceiling,
            )

        try:
            content, usage = call_and_track_with_fallback(
                messages=messages,
                model_uuid=model_ref,
                node_name=f"lensnode:{lensnode.uuid}",
                state=tracker_state,
                tools=request.data.get("tools"),
                tool_choice=request.data.get("tool_choice"),
                temperature=request.data.get("temperature"),
                max_tokens=max_tokens,
                run_output_ceiling=run_output_ceiling,
                reasoning_effort=request.data.get("reasoning_effort"),
                return_message=bool(request.data.get("return_message")),
            )
        except Exception as exc:
            if is_transient_provider_error(exc):
                return Response(
                    {"code": self._gateway_stream_error_code(exc)},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            empty_response = self._empty_response_error_payload(exc)
            if empty_response is None:
                raise
            return Response(
                empty_response,
                status=status.HTTP_502_BAD_GATEWAY,
            )
        finally:
            self._release_parent_budget_lock(budget_lock)
        data = {
            "usage": usage,
            "lensnode_uuid": str(lensnode.uuid),
        }
        if request.data.get("return_message"):
            data["message"] = content
            data["content"] = content.get("content", "")
        else:
            data["content"] = content
        return Response(data)

    @staticmethod
    def _acquire_parent_budget_lock(run, allow_overage=False, wait_timeout_s=RUN_BUDGET_WAIT_TIMEOUT_S):
        """Serialize metered calls for one Run tree at its budget boundary."""

        if run is None:
            return None
        root = run
        while root.parent_run_id:
            root = Run.objects.only("uuid", "parent_run_id").get(
                pk=root.parent_run_id
            )
        limit = int(
            RunExecution.objects.only("token_budget_max_tokens").get(
                run_id=root.pk
            ).token_budget_max_tokens
            or 0
        )
        if not limit:
            return "disabled"
        token = uuid.uuid4().hex
        key = f"lens:run-budget-lock:{root.uuid}"
        deadline = time.monotonic() + wait_timeout_s
        while time.monotonic() < deadline:
            if cache.add(key, token, RUN_BUDGET_LOCK_TIMEOUT_S):
                usage_ids = [str(root.uuid)]
                frontier = [root.pk]
                while frontier:
                    children = list(
                        Run.objects.filter(parent_run_id__in=frontier).values_list(
                            "pk", "uuid"
                        )
                    )
                    frontier = [pk for pk, _uuid in children]
                    usage_ids.extend(
                        str(run_uuid) for _pk, run_uuid in children
                    )
                used = LLMUsage.objects.filter(
                    metadata__run_uuid__in=usage_ids,
                ).aggregate(total=Sum("total_tokens"))["total"] or 0
                if int(used) >= limit and allow_overage:
                    cache.delete(key)
                    return "final_overage"
                if int(used) >= limit:
                    cache.delete(key)
                    return "exhausted"
                return key, token, root.uuid, limit, limit - int(used)
            time.sleep(0.05)
        return None

    @staticmethod
    def _release_parent_budget_lock(lock):
        """Release a budget lock only when it is still owned by this call."""

        if lock is None or lock in {"disabled", "final_overage", "exhausted"}:
            return
        key, token, _root_uuid, _limit, _remaining = lock
        if cache.get(key) == token:
            cache.delete(key)

    @staticmethod
    def _empty_response_error_payload(error):
        """Return a bounded error contract for an empty model response."""

        message = str(error)
        if not message.startswith("LLM returned empty response ("):
            return None
        finish_reason = EMPTY_RESPONSE_FINISH_REASON_PATTERN.search(message)
        if finish_reason is None:
            return None
        return {
            "code": "MODEL_EMPTY_RESPONSE",
            "finish_reason": finish_reason.group("reason"),
            "has_reasoning_content": "has_reasoning_content=True" in message,
        }

    @staticmethod
    def _valid_trace_context(trace_context, run_uuid):
        """Validate the bounded LensNode-to-Gateway trace contract."""

        if not run_uuid or not isinstance(trace_context, dict):
            return False
        if set(trace_context) != {
            "parent_observation_id",
            "generation_name",
        }:
            return False
        parent_id = trace_context.get("parent_observation_id")
        generation_name = trace_context.get("generation_name")
        return bool(
            isinstance(parent_id, str)
            and OBSERVATION_ID_PATTERN.fullmatch(parent_id)
            and isinstance(generation_name, str)
            and GENERATION_NAME_PATTERN.fullmatch(generation_name)
        )

    def _stream_response(
        self,
        lensnode,
        model_ref,
        messages,
        tracker_state,
        payload,
        budget_lock=None,
        max_tokens=None,
        run_output_ceiling=None,
    ):
        """Stream a metered LLM call as SSE chunks.

        Runs the sync LLMTracker generator in a thread and yields events via
        an async generator so Daphne (ASGI) flushes each token immediately
        instead of buffering the full response.
        """

        import asyncio
        import logging as _logging

        _log = _logging.getLogger("lens.gateway_stream")
        lensnode_uuid_str = str(lensnode.uuid)

        async def event_stream():
            loop = asyncio.get_running_loop()
            queue = asyncio.Queue()

            stopped = threading.Event()

            def publish(event):
                """Do not enqueue provider output after the client disconnects."""

                def enqueue():
                    if not stopped.is_set():
                        queue.put_nowait(event)

                if not stopped.is_set():
                    loop.call_soon_threadsafe(enqueue)

            def run_in_thread():
                """Own the generator and budget reservation until provider cleanup."""

                generator = None
                terminal = None
                token_count = 0
                try:
                    generator = call_and_track_with_fallback(
                        messages=messages,
                        model_uuid=model_ref,
                        node_name=f"lensnode:{lensnode_uuid_str}",
                        state=tracker_state,
                        stream=True,
                        on_retry=lambda event: publish({"type": "retry", **event}),
                        tools=payload.get("tools"),
                        tool_choice=payload.get("tool_choice"),
                        temperature=payload.get("temperature"),
                        max_tokens=max_tokens,
                        run_output_ceiling=run_output_ceiling,
                        reasoning_effort=payload.get("reasoning_effort"),
                    )
                    while not stopped.is_set():
                        try:
                            kind, text = next(generator)
                        except StopIteration as exc:
                            result = exc.value or {}
                            terminal = {
                                "type": "done",
                                "tool_calls": result.pop("_tool_calls", None) or [],
                                "finish_reason": result.pop("_finish_reason", None),
                                "usage": result,
                                "lensnode_uuid": lensnode_uuid_str,
                            }
                            break
                        token_count += 1
                        publish({"type": "token", "kind": kind, "content": text})
                except Exception as exc:
                    _log.error(
                        "gateway stream exception: run_uuid=%s type=%s token_count=%d disconnected=%s",
                        (tracker_state.get("metadata") or {}).get("run_uuid"),
                        type(exc).__name__, token_count, stopped.is_set(),
                        exc_info=True,
                    )
                    terminal = {
                        "type": "error",
                        "error": {"code": self._gateway_stream_error_code(exc), "message": str(exc)},
                    }
                finally:
                    try:
                        if generator is not None:
                            generator.close()
                    except Exception:
                        _log.exception("Gateway provider stream cleanup failed")
                    finally:
                        self._release_parent_budget_lock(budget_lock)
                if terminal is not None:
                    publish(terminal)

            future = loop.run_in_executor(None, run_in_thread)
            try:
                while True:
                    try:
                        item = await asyncio.wait_for(
                            queue.get(), timeout=GATEWAY_STREAM_HEARTBEAT_S
                        )
                    except asyncio.TimeoutError:
                        if future.done():
                            future.result()
                        yield self._sse({"type": "heartbeat"})
                        continue
                    yield self._sse(item)
                    if item.get("type") in {"error", "done"}:
                        return
            finally:
                stopped.set()
                # A synchronous network read cannot be interrupted by cancelling
                # its asyncio Future. The worker closes its generator and releases
                # the reservation when that read returns; ASGI must not wait here.

        response = StreamingHttpResponse(
            event_stream(),
            content_type="text/event-stream",
        )
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response

    def _sse(self, event):
        """Serialize one SSE event."""

        return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    def _gateway_stream_error_code(self, exc):
        """Return a stable error code for a gateway stream exception."""

        code = model_error_code(exc)
        if code:
            return code
        if is_transient_provider_error(exc):
            return MODEL_UNAVAILABLE
        return "MODEL_STREAM_ERROR"


class LensNodeDelegationView(LensNodeAuthMixin, APIView):
    """Create and inspect cross-node Smart Collaboration child Runs."""

    authentication_classes = []
    permission_classes = []

    def post(self, request, run_uuid):
        """Create an idempotent delegated Run for an allowed assistant."""

        lensnode = self._authenticate_lensnode(request)
        if lensnode is None:
            return Response(
                {"detail": "Invalid LensNode token."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        parent = Run.objects.select_related("session").filter(
            uuid=run_uuid,
            lensnode=lensnode,
        ).first()
        if parent is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        assistant_uuid = request.data.get("assistant_uuid")
        question = str(request.data.get("question") or "").strip()
        delegation_key = str(
            request.data.get("delegation_key") or ""
        ).strip()
        delegation_group_key = str(
            request.data.get("delegation_group_key") or delegation_key
        ).strip()
        if not assistant_uuid or not question or not delegation_key:
            return Response(
                {
                    "detail": (
                        "assistant_uuid, question, and delegation_key "
                        "are required."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(delegation_key) > 96:
            return Response(
                {"detail": "delegation_key is too long."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(delegation_group_key) > 96:
            return Response(
                {"detail": "delegation_group_key is too long."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            child = create_delegated_run(
                parent,
                assistant_uuid,
                question,
                delegation_key=delegation_key,
                delegation_group_key=delegation_group_key,
            )
        except (LensNodeDispatchError, ValidationError) as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            self._run_payload(child),
            status=status.HTTP_202_ACCEPTED,
        )

    def get(self, request, run_uuid, child_uuid):
        """Return the current state and final answer of one child Run."""

        lensnode = self._authenticate_lensnode(request)
        if lensnode is None:
            return Response(
                {"detail": "Invalid LensNode token."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        child = Run.objects.select_related(
            "output_message",
            "session__assistant",
            "lensnode",
            "parent_run",
        ).filter(
            uuid=child_uuid,
            parent_run__uuid=run_uuid,
            parent_run__lensnode=lensnode,
        ).first()
        if child is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(self._run_payload(child))

    @staticmethod
    def _run_payload(run):
        """Return the bounded child-Run contract consumed by LensNode."""

        return {
            "run_uuid": str(run.uuid),
            "status": run.status,
            "outcome": run.outcome,
            "assistant_name": run.session.assistant.name,
            "lensnode_uuid": (
                str(run.lensnode.uuid) if run.lensnode_id else ""
            ),
            "answer": (
                str(run.output_message.content or "")
                if run.output_message_id
                else ""
            ),
            "citations": public_run_citations(run.citations),
            "error": str(run.error or "")[:500],
        }


class LensNodeSkillPackageView(LensNodeAuthMixin, APIView):
    """Skill package endpoint authenticated by the LensNode token."""

    authentication_classes = []
    permission_classes = []

    def get(self, request, uuid):
        """Return a packaged Skill archive for LensNode cache fill."""

        lensnode = self._authenticate_lensnode(request)
        if lensnode is None:
            return Response(
                {"detail": "Invalid LensNode token."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        skill = get_object_or_404(Skill, uuid=uuid, enabled=True)
        package_hash = request.query_params.get("hash") or ""
        if package_hash and package_hash != skill.package_hash:
            return Response(
                {"detail": "Skill package hash mismatch."},
                status=status.HTTP_404_NOT_FOUND,
            )
        archive = package_zip_bytes(skill)
        response = FileResponse(
            archive,
            as_attachment=True,
            filename=f"{skill.uuid}.zip",
            content_type="application/zip",
        )
        response["X-Skill-Package-Hash"] = skill.package_hash
        return response


class LensNodeRunDatasourceView(LensNodeAuthMixin, APIView):
    """Serve only the frozen versions assigned to this Run's LensNode."""

    authentication_classes = []
    permission_classes = []

    def get(self, request, run_uuid, uuid):
        """Return a datasource archive after Run and version authorization."""

        from lens.datasource.packages import datasource_version_archive

        lensnode = self._authenticate_lensnode(request)
        if lensnode is None:
            return Response(status=status.HTTP_401_UNAUTHORIZED)
        execution = get_object_or_404(
            RunExecution,
            run__uuid=run_uuid,
            run__lensnode=lensnode,
            lensnode=lensnode,
        )
        snapshots = (execution.runtime_snapshot or {}).get(
            "datasource_snapshots", []
        )
        snapshot = next((row for row in snapshots
                         if row["snapshot_uuid"] == str(uuid)), None)
        if snapshot is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        version = get_object_or_404(
            DataSourceVersion.objects.select_related("item__datasource"),
            uuid=snapshot["version_uuid"],
            item__datasource__uuid=snapshot["datasource_uuid"],
            status="ready",
        )
        try:
            archive = datasource_version_archive(version)
        except (OSError, ValueError) as exc:
            detail = str(exc) if isinstance(exc, ValueError) else (
                "DATASOURCE_TARGET_UNAVAILABLE"
            )
            return Response({"detail": detail}, status=409)
        response = FileResponse(
            archive, content_type="application/zip",
            as_attachment=True, filename=f"{version.uuid}.zip",
        )
        response["X-Datasource-Version"] = str(version.uuid)
        return response


class LensNodeRunAttachmentView(LensNodeAuthMixin, APIView):
    """Serve one Run-bound document to its assigned LensNode."""

    authentication_classes = []
    permission_classes = []

    def get(self, request, run_uuid, uuid):
        """Return document bytes after node, Run, and attachment checks."""

        lensnode = self._authenticate_lensnode(request)
        if lensnode is None:
            return Response(
                {"detail": "Invalid LensNode token."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if not Run.objects.filter(
            uuid=run_uuid,
            lensnode=lensnode,
        ).exists():
            return Response(status=status.HTTP_404_NOT_FOUND)
        attachment = get_document_attachment(uuid)
        if attachment is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        if attachment.get("run_uuid") != str(run_uuid):
            return Response(status=status.HTTP_404_NOT_FOUND)
        if attachment.get("lensnode_uuid") != str(lensnode.uuid):
            return Response(status=status.HTTP_404_NOT_FOUND)
        storage = document_attachment_storage()
        if not storage.exists(attachment["storage_name"]):
            return Response(status=status.HTTP_404_NOT_FOUND)
        response = FileResponse(
            storage.open(attachment["storage_name"], "rb"),
            as_attachment=True,
            filename=attachment["original_name"] or "document",
            content_type=(
                attachment["mime_type"] or "application/octet-stream"
            ),
        )
        response["Content-Length"] = attachment["byte_size"]
        response["X-Attachment-Hash"] = attachment["content_hash"]
        return response


class LensNodeHistoryArtifactView(LensNodeAuthMixin, APIView):
    """Serve one trusted prior deliverable to the assigned LensNode."""

    authentication_classes = []
    permission_classes = []

    def get(self, request, run_uuid, uuid):
        """Return bytes only within the current Run's conversation."""

        lensnode = self._authenticate_lensnode(request)
        if lensnode is None:
            return Response(
                {"detail": "Invalid LensNode token."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        current_run = Run.objects.select_related(
            "input_message",
            "session",
        ).filter(uuid=run_uuid, lensnode=lensnode).first()
        if current_run is None:
            return Response(status=status.HTTP_404_NOT_FOUND)
        output = (
            RunOutputFile.objects.select_related(
                "run",
                "run__input_message",
            )
            .filter(
                uuid=uuid,
                session_id=current_run.session_id,
                assistant_id=current_run.session.assistant_id,
                run__status=Run.Status.DONE,
                message__isnull=False,
                run__outcome__in=["", Run.Outcome.COMPLETED],
                run__input_message__sequence__lt=(
                    current_run.input_message.sequence
                ),
            )
            .first()
        )
        if (
            output is None
            or not output.file
            or len(output.content_hash or "") != 64
            or any(
                character not in "0123456789abcdef"
                for character in (output.content_hash or "").lower()
            )
            or output.byte_size > settings.DELIVERABLE_MAX_BYTES
        ):
            return Response(status=status.HTTP_404_NOT_FOUND)
        response = FileResponse(
            output.file.open("rb"),
            as_attachment=True,
            filename=output.filename or "artifact",
            content_type=output.content_type or "application/octet-stream",
        )
        response["Content-Length"] = output.byte_size
        response["X-Attachment-Hash"] = output.content_hash
        return response


class LensNodeDeliverableUploadView(LensNodeAuthMixin, APIView):
    """Receive a run deliverable file produced by a LensNode.

    The node POSTs the file at produce time (same direction and token
    auth as the AI gateway), so the bytes live on control-plane storage
    and the node's volume stays private. The file is saved to the
    'deliverables' storage and recorded as a RunOutputFile linked to the
    run's answer message so the frontend can offer it for download.
    """

    authentication_classes = []
    permission_classes = []
    parser_classes = [MultiPartParser, FormParser]

    @transaction.atomic
    def post(self, request):
        """Store an uploaded deliverable and record it against the run."""

        lensnode = self._authenticate_lensnode(request)
        if lensnode is None:
            return Response(
                {"detail": "Invalid LensNode token."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        run_uuid = request.data.get("run_uuid")
        upload = request.FILES.get("file")
        if not run_uuid or upload is None:
            return Response(
                {"detail": "run_uuid and file are required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if upload.size > settings.DELIVERABLE_MAX_BYTES:
            return Response(
                {
                    "detail": (
                        "Deliverable exceeds the "
                        f"{settings.DELIVERABLE_MAX_BYTES}-byte limit."
                    )
                },
                status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            )
        try:
            run = (
                Run.objects.select_related("output_message", "session", "session__assistant")
                .select_for_update(of=("self",))
                .get(uuid=run_uuid)
            )
        except Run.DoesNotExist:
            return Response(
                {"detail": "Run not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if run.lensnode_id != lensnode.id:
            return Response(
                {"detail": "Run does not belong to this LensNode."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if run.status in {Run.Status.DONE, Run.Status.FAILED, Run.Status.CANCELLED}:
            return Response({"detail": "Run has already finished."}, status=409)

        digest = hashlib.sha256()
        for chunk in upload.chunks():
            digest.update(chunk)
        upload.seek(0)

        filename = request.data.get("filename") or upload.name or "file"
        # Strip any path components so a node cannot influence the stored
        # path beyond the <assistant>/<session>/ prefix built by upload_to.
        filename = os.path.basename(filename)[:255] or "file"
        content_type = (
            request.data.get("content_type")
            or getattr(upload, "content_type", "")
            or ""
        )
        content_type = content_type[:120]

        staged = run.source == Run.Source.AUTOMATION or str(request.data.get("staged") or "").lower() == "true"
        output = RunOutputFile(
            tenant_id=run.tenant_id,
            run=run,
            message=None if staged else run.output_message,
            session=run.session,
            assistant=run.session.assistant,
            filename=filename,
            content_type=content_type,
            byte_size=upload.size,
            content_hash=digest.hexdigest(),
        )
        # upload_to builds <assistant>/<session>/<filename> in the
        # 'deliverables' storage; save=False defers the row write.
        output.file.save(filename, upload, save=False)
        try:
            output.save()
        except Exception:
            # Roll back the just-written bytes so a failed row does not
            # leave orphaned files the purge signal can never reach.
            output.file.delete(save=False)
            raise
        return Response(
            {
                "uuid": str(output.uuid),
                "filename": output.filename,
                "byte_size": output.byte_size,
            },
            status=status.HTTP_201_CREATED,
        )
