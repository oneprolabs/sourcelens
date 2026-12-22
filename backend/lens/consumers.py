import json
import logging
import time
import uuid
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .lensnode_auth import hash_lensnode_token, requires_protected_run_start
from .models import DataSource, LensNode, Run, SessionCleanupOperation
from .node_load_history import record_node_load_sample
from .run_trace import RunTraceValidationError, append_run_trace_events
from .runtime_capabilities import CAPABILITY_LABEL, SNAPSHOT_KEY, frozen_runtime, match_runtime
from .services import (
    acknowledge_run_admitted,
    acknowledge_run_checkpoint_ready,
    append_lensnode_output,
    claim_protected_run_start,
    claim_run_dispatch_delivery,
    finish_lensnode_run,
    lensnode_group_name,
    protected_run_start_group_name,
    reconcile_lensnode_active_runs,
    record_lensnode_run_activity,
    record_lensnode_run_event,
    record_run_dispatch_stopped,
    record_run_stop_confirmation,
    retry_terminal_run_stops,
    resume_awaiting_runs_for_lensnode,
    schedule_lensnode_disconnect_grace_check,
)
from .tasks import CONVERSION_CHECKPOINT_KEY
from .tasks import conversion_checkpoint_from_metadata
from .tasks import reconcile_orphaned_datasource_conversions
from .tasks import session_workspace_cleanup_task

LOGGER = logging.getLogger(__name__)

@database_sync_to_async
def _ack_session_cleanup(session_uuid, lensnode_uuid, error):
    """Persist one idempotent Session cleanup acknowledgement."""

    status = (
        SessionCleanupOperation.Status.FAILED
        if error else SessionCleanupOperation.Status.COMPLETED
    )
    SessionCleanupOperation.objects.filter(
        session_uuid=session_uuid, lensnode_uuid=lensnode_uuid,
    ).update(
        status=status, last_error=error,
        completed_at=timezone.now() if not error else None,
        next_retry_at=None,
    )


DETAIL_ITEMS_LIMIT = 200


def _terminal_timestamp(value):
    """Normalize optional node timestamps without trusting arbitrary log text."""

    if not isinstance(value, str) or len(value) > 64:
        return None
    try:
        parsed = parse_datetime(value)
    except ValueError:
        return None
    return parsed.isoformat() if parsed is not None and timezone.is_aware(parsed) else None


class LensNodeConsumer(AsyncJsonWebsocketConsumer):
    """WebSocket endpoint used by LensNode execution workers."""

    async def connect(self):
        """Authenticate a LensNode by token and add it to its command group."""

        token = self._query_token()
        self._token_hash = hash_lensnode_token(token) if token else ""
        self._executor_instance_id = self._query_executor_instance_id()
        self._workspace_id = self._query_workspace_id()
        self._run_start_nonce = None
        if requires_protected_run_start(self._token_hash):
            params = parse_qs(self.scope.get("query_string", b"").decode("utf-8"))
            self._run_start_nonce = self._parse_uuid((params.get("run_start_nonce") or [""])[0])
            if not self._workspace_id or not self._executor_instance_id or not self._run_start_nonce:
                await self.close(code=4400)
                return
        self.lensnode = await self._authenticate_lensnode(token)
        if self.lensnode is None:
            await self.close(code=4401)
            return

        self.group_name = lensnode_group_name(self.lensnode.uuid)
        await self._refresh_command_groups()
        await self.accept()
        session_workspace_cleanup_task.delay()
        await self.send_json(
            {
                "type": "connected",
                "lensnode_uuid": str(self.lensnode.uuid),
                "protocol_version": self.lensnode.protocol_version,
            }
        )

    async def disconnect(self, code):
        """Mark the LensNode offline when its connection closes."""

        del code
        if getattr(self, "lensnode", None) is None:
            return
        await self.channel_layer.group_discard(self.group_name, self.channel_name)
        if getattr(self, "_run_start_nonce", None):
            await self.channel_layer.group_discard(protected_run_start_group_name(self.lensnode.uuid), self.channel_name)
        disconnected_at = await self._mark_disconnected(
            self.lensnode.uuid, self.channel_name
        )
        # Do not fail the node's runs here: the node reconnects on an interval
        # (e.g. across a blue/green API recycle) and re-declares its active
        # runs in the hello frame. Only a node still gone after the grace
        # window has its runs failed — schedule that deferred check now.
        if disconnected_at is not None:
            await self._schedule_disconnect_grace_check(
                self.lensnode.uuid, disconnected_at
            )

    async def receive_json(self, content, **kwargs):
        """Route inbound LensNode protocol frames."""

        del kwargs
        frame_type = content.get("type")
        if frame_type == "hello":
            await self._handle_hello(content)
        elif frame_type == "heartbeat":
            await self._handle_heartbeat(content)
        elif frame_type == "health_probe_ack":
            await self._handle_health_probe_ack(content)
        elif frame_type == "node_draining":
            await self._handle_node_draining(content)
        elif frame_type == "run_event":
            await self._handle_run_event(content)
        elif frame_type == "run_trace_events":
            await self._handle_run_trace_events(content)
        elif frame_type == "run_admitted":
            await self._handle_run_admitted(content)
        elif frame_type == "run_checkpoint_ready":
            await self._handle_run_checkpoint_ready(content)
        elif frame_type == "run_output":
            await self._handle_run_output(content)
        elif frame_type == "run_done":
            await self._handle_run_done(content)
        elif frame_type == "run_stopped":
            await self._handle_run_stopped(content)
        elif frame_type == "run_dispatch_stopped":
            await self._handle_run_dispatch_stopped(content)
        elif frame_type == "session_cleanup_done":
            cleanup_error = str(content.get("error") or "")
            await _ack_session_cleanup(
                content.get("session_uuid"), self.lensnode.uuid, cleanup_error
            )
            cache.set(
                "lens:session_cleanup:%s" % content.get("session_uuid"),
                {
                    "lensnode_uuid": str(self.lensnode.uuid),
                    "removed": bool(content.get("removed")),
                    "error": str(content.get("error") or ""),
                    "at": timezone.now().isoformat(),
                },
                timeout=7 * 24 * 3600,
            )
            LOGGER.info(
                "Session workspace cleanup acknowledged session=%s removed=%s error=%s",
                content.get("session_uuid"),
                content.get("removed"),
                content.get("error", ""),
            )
        elif frame_type == "list_dirs_result":
            await self._handle_list_dirs_result(content)
        elif frame_type == "datasource_path_result":
            await self._handle_datasource_path_result(content)
        elif frame_type == "datasource_files_result":
            await self._handle_datasource_files_result(content)
        elif frame_type == "datasource_upload_delete_result":
            cache.set(
                f"lens:datasource_upload_delete:{content.get('request_id')}",
                content.get("result") or {},
                timeout=60,
            )
        elif frame_type == "datasource_connection_result":
            await self._handle_datasource_connection_result(content)
        elif frame_type == "datasource_sync_event":
            await self._handle_datasource_sync_event(content)
        elif frame_type == "datasource_sync_done":
            await self._handle_datasource_sync_done(content)
        elif frame_type == "datasource_convert_event":
            await self._handle_datasource_sync_event(content)
        elif frame_type == "datasource_convert_done":
            await self._handle_datasource_conversion_done(content)
        elif frame_type == "datasource_convert_stopped":
            await self._handle_datasource_conversion_done(content, stop_only=True)
        elif frame_type == "datasource_upload_done":
            await self._handle_datasource_upload_done(content)
        elif frame_type == "datasource_upload_ready":
            await self._handle_datasource_upload_ready(content)
        elif frame_type == "datasource_upload_ack":
            await self._handle_datasource_upload_ack(content)
        else:
            await self.send_json(
                {
                    "type": "error",
                    "code": "LENSNODE_FRAME_UNKNOWN",
                    "frame_type": frame_type,
                }
            )

    async def lensnode_command(self, event):
        """Forward a control-plane command to the connected LensNode."""

        payload = event["payload"]
        if payload.get("type") == "run_start_v2":
            return
        if payload.get("type") == "run_start":
            if getattr(self, "_run_start_nonce", None):
                return
            if not frozen_runtime(payload.get(SNAPSHOT_KEY)) or not match_runtime(self.lensnode, payload[SNAPSHOT_KEY]):
                return
            if payload.get("delivery_fence_v1") is True:
                allowed = await database_sync_to_async(claim_run_dispatch_delivery)(
                    payload.get("run_uuid"), payload.get("dispatch_id"), self.lensnode.uuid,
                    self.channel_name, getattr(self, "_token_hash", ""),
                    getattr(self, "_executor_instance_id", ""),
                    getattr(self, "_workspace_id", ""),
                    runtime_contract=payload[SNAPSHOT_KEY],
                )
            else:
                allowed = await self._is_current_connection()
            if not allowed:
                LOGGER.warning(
                    "Ignored run_start for non-owning LensNode connection node=%s connection=%s",
                    self.lensnode.uuid,
                    self.channel_name,
                )
                return
        await self.send_json(payload)

    async def lensnode_run_start_v2(self, event):
        """Sign the dispatch for the socket that successfully claims it."""

        nonce = getattr(self, "_run_start_nonce", None)
        if not nonce:
            return
        payload = event["payload"]
        if not frozen_runtime(payload.get(SNAPSHOT_KEY)) or not match_runtime(self.lensnode, payload[SNAPSHOT_KEY]):
            return
        proof = await database_sync_to_async(claim_protected_run_start)(
            payload, self.lensnode.uuid, self.channel_name, self._query_token(),
            self._executor_instance_id, self._workspace_id, str(nonce),
        )
        if proof:
            await self.send_json({**payload, "start_proof": proof})

    async def _refresh_command_groups(self):
        """Refresh group membership for both shared commands and protected starts."""

        await self.channel_layer.group_add(self.group_name, self.channel_name)
        if getattr(self, "_run_start_nonce", None):
            await self.channel_layer.group_add(protected_run_start_group_name(self.lensnode.uuid), self.channel_name)

    def _query_token(self):
        """Return the token from the WebSocket query string."""

        raw = self.scope.get("query_string", b"").decode("utf-8")
        values = parse_qs(raw)
        return (values.get("token") or [""])[0]

    def _query_executor_instance_id(self):
        """Return the bounded execution identity supplied at connection time."""

        raw = self.scope.get("query_string", b"").decode("utf-8")
        values = parse_qs(raw)
        value = (values.get("executor_instance_id") or [""])[0]
        return value.strip() if isinstance(value, str) and len(value.strip()) <= 128 else ""

    def _query_workspace_id(self):
        """Return the optional durable workspace identity supplied by a node."""

        raw = self.scope.get("query_string", b"").decode("utf-8")
        values = parse_qs(raw)
        value = (values.get("workspace_id") or [""])[0]
        try:
            return str(uuid.UUID(value)) if value else ""
        except (TypeError, ValueError, AttributeError):
            return ""

    @database_sync_to_async
    def _authenticate_lensnode(self, token):
        """Authenticate a LensNode and mark it online."""

        if not token:
            return None
        lensnode = (
            LensNode.objects.filter(auth_token_hash=hash_lensnode_token(token))
            .exclude(auth_token_hash="")
            .first()
        )
        if lensnode is None:
            return None
        if not lensnode.is_approved:
            return None
        if lensnode.token_revoked:
            return None

        now = timezone.now()
        lensnode.status = LensNode.Status.ONLINE
        lensnode.connection_id = self.channel_name
        lensnode.last_authenticated_at = now
        lensnode.last_heartbeat_at = now
        # Reconnected — clear disconnected_at so a still-pending grace check
        # scheduled by the previous disconnect no-ops when it fires.
        lensnode.disconnected_at = None
        fields = [
            "status", "connection_id", "last_authenticated_at", "last_heartbeat_at", "disconnected_at", "updated_at",
        ]
        if isinstance(lensnode.labels, dict) and CAPABILITY_LABEL in lensnode.labels:
            lensnode.labels.pop(CAPABILITY_LABEL)
            fields.append("labels")
        lensnode.save(update_fields=fields)
        return lensnode

    @database_sync_to_async
    def _mark_disconnected(self, lensnode_uuid, connection_id):
        """Mark a LensNode offline if the current connection still owns it.

        Returns the disconnect timestamp when this connection was the live
        one, or None when a newer connection already replaced it — in which
        case this stale disconnect must neither flip the node offline nor
        schedule a grace check that could fail the new connection's runs.
        """

        now = timezone.now()
        updated = LensNode.objects.filter(
            uuid=lensnode_uuid,
            connection_id=connection_id,
        ).update(
            status=LensNode.Status.OFFLINE,
            connection_id="",
            disconnected_at=now,
            updated_at=now,
        )
        if updated:
            return now
        # CAS missed. If a newer connection took over, connection_id is now
        # that channel — leave it alone (a stale disconnect must not fail the
        # new connection's runs). But if the node was already flipped OFFLINE
        # with no owner (lensnode_health_task beat us to it after the node went
        # silent), stamp a disconnect episode now so the grace check still runs
        # and fails a genuinely-dead node's runs — otherwise dropping the old
        # unconditional fail call would leave them RUNNING until the much
        # slower idle reaper.
        stamped = LensNode.objects.filter(
            uuid=lensnode_uuid,
            connection_id="",
        ).update(disconnected_at=now, updated_at=now)
        return now if stamped else None

    @database_sync_to_async
    def _schedule_disconnect_grace_check(self, lensnode_uuid, disconnected_at):
        """Schedule the deferred grace check (delegates to the service)."""

        schedule_lensnode_disconnect_grace_check(lensnode_uuid, disconnected_at)

    async def _handle_hello(self, content):
        if not await self._is_token_valid():
            await self.close(code=4401)
            return
        active_runs = content.get("active_runs") or []
        active_datasource_operations = content.get("active_datasource_operations")
        reported_executor = content.get("executor_instance_id")
        if isinstance(reported_executor, str) and len(reported_executor.strip()) <= 128:
            reported_executor = reported_executor.strip()
            if self._executor_instance_id and reported_executor != self._executor_instance_id:
                await self.close(code=4400)
                return
        else:
            reported_executor = ""
        reported_workspace = content.get("workspace_id") or ""
        connection_workspace = getattr(self, "_workspace_id", "")
        if reported_workspace != connection_workspace:
            await self.close(code=4400)
            return
        if not await self._update_lensnode_report(content, require_versions=True):
            await self._ack_superseded_report("hello_ack")
            return
        if reported_executor:
            self._executor_instance_id = reported_executor
        await self._refresh_command_groups()
        await database_sync_to_async(reconcile_orphaned_datasource_conversions)(
            self.lensnode.uuid,
            self.channel_name,
            active_datasource_operations,
        )
        await database_sync_to_async(reconcile_lensnode_active_runs)(
            self.lensnode.uuid, active_runs, connection_id=self.channel_name
        )
        # A node that (re)connected may own RUNNING runs with a resume
        # deadline whose checkpoints survived on its workspace volume.
        await database_sync_to_async(resume_awaiting_runs_for_lensnode)(
            self.lensnode.uuid,
            active_runs,
            connection_id=self.channel_name,
        )
        await database_sync_to_async(retry_terminal_run_stops)(self.lensnode.uuid)
        await self.send_json({"type": "hello_ack"})

    async def _handle_heartbeat(self, content):
        if not await self._is_token_valid():
            await self.close(code=4401)
            return
        if not await self._update_lensnode_report(content, require_versions=False):
            await self._ack_superseded_report("heartbeat_ack")
            return
        await self._refresh_command_groups()
        await database_sync_to_async(retry_terminal_run_stops)(self.lensnode.uuid)
        await self.send_json(
            {
                "type": "heartbeat_ack",
                "ts": timezone.now().isoformat(),
            }
        )

    async def _handle_health_probe_ack(self, content):
        """Record a command-channel round-trip acknowledgement."""

        if not await self._is_token_valid():
            await self.close(code=4401)
            return
        if not await self._is_current_connection():
            return
        request_id = str(content.get("request_id") or "")
        if not request_id:
            return
        await database_sync_to_async(self._cache_health_probe_ack)(request_id)

    @database_sync_to_async
    def _is_token_valid(self):
        """Return whether this connection still has an active node token."""

        return LensNode.objects.filter(
            pk=self.lensnode.pk,
            auth_token_hash=getattr(self, "_token_hash", ""),
            enrollment_status__in=LensNode.approved_statuses(),
            token_revoked=False,
        ).exists()

    @database_sync_to_async
    def _is_current_connection(self):
        """Return whether this socket is still the node's active owner."""

        return LensNode.objects.filter(
            pk=self.lensnode.pk,
            connection_id=self.channel_name,
            auth_token_hash=getattr(self, "_token_hash", ""),
            enrollment_status__in=LensNode.approved_statuses(),
            token_revoked=False,
        ).exists()

    async def _ack_superseded_report(self, frame_type):
        """Keep an older socket reachable for cancellation while an owner exists."""

        if await self._has_current_connection():
            await self.send_json({"type": frame_type, "superseded": True})
        else:
            await self.close(code=4409)

    @database_sync_to_async
    def _has_current_connection(self):
        """Return whether the node currently has an authenticated owner."""

        return LensNode.objects.filter(
            pk=self.lensnode.pk,
            auth_token_hash=getattr(self, "_token_hash", ""),
            enrollment_status__in=LensNode.approved_statuses(),
            token_revoked=False,
        ).exclude(connection_id="").exists()

    def _cache_health_probe_ack(self, request_id):
        cache.set(
            f"lens:lensnode_health:{self.lensnode.uuid}:{request_id}",
            True,
            timeout=30,
        )

    async def _handle_node_draining(self, content):
        """Flip the node to DRAINING so no new runs are dispatched to it.

        Sent by a node shutting down/upgrading. The node stops heartbeating
        once draining, so this DRAINING status is not overwritten back to
        ONLINE until the node reconnects with a fresh hello.
        """

        del content
        await self._mark_draining(self.lensnode.uuid, self.channel_name)

    @database_sync_to_async
    def _mark_draining(self, lensnode_uuid, connection_id):
        """Mark a LensNode DRAINING if this connection still owns it."""

        LensNode.objects.filter(
            uuid=lensnode_uuid,
            connection_id=connection_id,
        ).update(
            status=LensNode.Status.DRAINING,
            updated_at=timezone.now(),
        )

    @database_sync_to_async
    def _update_lensnode_report(self, content, require_versions):
        """Persist LensNode-reported workspace, task, and version metadata."""

        lensnode = LensNode.objects.get(pk=self.lensnode.pk)
        now = timezone.now()
        report = {
            "connection_id": self.channel_name,
            "last_heartbeat_at": now,
            "disconnected_at": None,
            "updated_at": now,
        }
        # A hello/heartbeat proves the node is back — clear any disconnect
        # stamp so a pending grace check no-ops.
        if content.get("workspace_path") is not None:
            report["workspace_path"] = content.get("workspace_path", "")
        if content.get("available_dirs") is not None:
            report["available_dirs"] = content.get("available_dirs") or []
        if content.get("tasks") is not None:
            report["tasks"] = content.get("tasks") or []
        reported_labels = content.get("labels")
        if reported_labels is not None or require_versions:
            labels = dict(reported_labels if isinstance(reported_labels, dict) else {})
            if reported_labels is None and isinstance(lensnode.labels, dict):
                labels = dict(lensnode.labels)
                labels.pop(CAPABILITY_LABEL, None)
            elif not require_versions:
                labels.pop(CAPABILITY_LABEL, None)
                if isinstance(lensnode.labels, dict) and CAPABILITY_LABEL in lensnode.labels:
                    labels[CAPABILITY_LABEL] = lensnode.labels[CAPABILITY_LABEL]
            report["labels"] = labels
        if content.get("metrics") is not None:
            report["last_metrics"] = content.get("metrics") or {}
        if content.get("active_datasource_operations") is not None:
            report["active_datasource_operations"] = (
                content.get("active_datasource_operations") or []
            )
        if require_versions or content.get("protocol_version") is not None:
            report["protocol_version"] = content.get("protocol_version", "")
        if require_versions or content.get("agent_version") is not None:
            report["agent_version"] = content.get("agent_version", "")
        updated = LensNode.objects.filter(
            pk=lensnode.pk,
            connection_id=self.channel_name,
            auth_token_hash=getattr(self, "_token_hash", ""),
            enrollment_status__in=LensNode.approved_statuses(),
            token_revoked=False,
        ).update(**report)
        if not updated:
            return False
        if lensnode.is_approved:
            record_node_load_sample(lensnode.pk, lensnode.uuid, observed_at=now)
        if lensnode.status != LensNode.Status.UNRESPONSIVE:
            LensNode.objects.filter(
                pk=lensnode.pk,
                connection_id=self.channel_name,
                status__in=[
                    LensNode.Status.ONLINE,
                    LensNode.Status.OFFLINE,
                    LensNode.Status.DRAINING,
                ],
            ).update(status=LensNode.Status.ONLINE, updated_at=now)
        if "labels" in report:
            lensnode.labels = report["labels"]
        self.lensnode = lensnode
        return True

    async def _handle_run_event(self, content):
        run_uuid = self._parse_uuid(content.get("run_uuid"))
        if run_uuid is None:
            await self._send_bad_frame("run_uuid is invalid")
            return
        identity = await self._run_frame_identity(content)
        if identity is None:
            return
        step = await database_sync_to_async(record_lensnode_run_event)(
            run_uuid,
            content.get("step_type") or "retrieval",
            content.get("status") or "running",
            content.get("detail") or {},
            **identity,
        )
        if step is None:
            return
        LOGGER.info(
            "Recorded LensNode run event run_uuid=%s step_type=%s status=%s",
            run_uuid,
            content.get("step_type") or "retrieval",
            content.get("status") or "running",
        )

    async def _handle_run_trace_events(self, content):
        """Validate and append an immutable trajectory batch."""

        run_uuid = self._parse_uuid(content.get("run_uuid"))
        if run_uuid is None:
            await self._send_bad_frame("run_uuid is invalid")
            return
        identity = await self._run_frame_identity(content)
        if identity is None:
            return
        try:
            result = await database_sync_to_async(append_run_trace_events)(
                run_uuid,
                self.lensnode.uuid,
                content.get("events"),
                identity.get("expected_dispatch_id"),
            )
        except RunTraceValidationError as exc:
            await self._send_bad_frame(str(exc))
            return
        await self.send_json(
            {
                "type": "run_trace_events_ack",
                "run_uuid": str(run_uuid),
                **({"dispatch_id": str(identity["expected_dispatch_id"])} if identity else {}),
                "inserted_count": result.inserted_count,
                "duplicate_count": result.duplicate_count,
                "last_sequence": result.last_sequence,
                **({"discard_only": True} if result.discarded else {}),
            }
        )

    async def _handle_run_admitted(self, content):
        """Persist a LensNode admission acknowledgement for one dispatch."""

        run_uuid = self._parse_uuid(content.get("run_uuid"))
        if run_uuid is None:
            await self._send_bad_frame("run_uuid is invalid")
            return
        if content.get("activity_heartbeat") is True:
            await database_sync_to_async(record_lensnode_run_activity)(
                run_uuid, content.get("dispatch_id"), self.lensnode.uuid,
            )
        else:
            await database_sync_to_async(acknowledge_run_admitted)(
                run_uuid, content.get("dispatch_id"), self.lensnode.uuid,
                content.get("executor_instance_id"),
            )

    async def _handle_run_stopped(self, content):
        """Acknowledge a stop only after its evidence has been stored."""

        if not await self._is_token_valid():
            await self.close(code=4401)
            return
        run_uuid = self._parse_uuid(content.get("run_uuid"))
        if run_uuid is None:
            await self._send_bad_frame("run_uuid is invalid")
            return
        workspace_id = content.get("workspace_id") or ""
        if workspace_id and workspace_id != getattr(self, "_workspace_id", ""):
            return
        persisted = await database_sync_to_async(record_run_stop_confirmation)(
            run_uuid, self.lensnode.uuid, content,
        )
        if persisted:
            await self.send_json({
                "type": "run_stopped_ack",
                "run_uuid": str(run_uuid),
                "stop_confirmed_at": content["stop_confirmed_at"],
            })

    async def _handle_run_dispatch_stopped(self, content):
        """Acknowledge only stop evidence bound to this workspace and dispatch."""

        if not await self._is_token_valid():
            await self.close(code=4401)
            return
        run_uuid = self._parse_uuid(content.get("run_uuid"))
        if run_uuid is None:
            await self._send_bad_frame("run_uuid is invalid")
            return
        if not content.get("workspace_id") or content["workspace_id"] != getattr(self, "_workspace_id", ""):
            return
        persisted = await database_sync_to_async(record_run_dispatch_stopped)(
            run_uuid, self.lensnode.uuid, content,
            protected_token_hash=self._token_hash if getattr(self, "_run_start_nonce", None) else "",
            protected_executor_instance_id=getattr(self, "_executor_instance_id", ""),
        )
        if persisted:
            await self.send_json({
                "type": "run_dispatch_stopped_ack",
                "run_uuid": str(run_uuid),
                "dispatch_id": content["dispatch_id"],
                "stop_confirmed_at": content["stop_confirmed_at"],
            })

    async def _handle_run_checkpoint_ready(self, content):
        """Persist durable checkpoint readiness for one dispatch."""

        run_uuid = self._parse_uuid(content.get("run_uuid"))
        if run_uuid is None:
            await self._send_bad_frame("run_uuid is invalid")
            return
        await database_sync_to_async(acknowledge_run_checkpoint_ready)(
            run_uuid,
            content.get("dispatch_id"),
            self.lensnode.uuid,
        )

    async def _handle_run_output(self, content):
        run_uuid = self._parse_uuid(content.get("run_uuid"))
        if run_uuid is None:
            await self._send_bad_frame("run_uuid is invalid")
            return
        identity = await self._run_frame_identity(content)
        if identity is None:
            return
        run = await database_sync_to_async(append_lensnode_output)(
            run_uuid,
            content_delta=content.get("content_delta") or "",
            final_content=content.get("final_content"),
            reset=bool(content.get("reset")),
            citations=content.get("citations"),
            planned_evidence=content.get("planned_evidence"),
            **identity,
        )
        if run is None:
            return
        delta_chars = len(content.get("content_delta") or "")
        final_chars = len(content.get("final_content") or "")
        content_length = 0
        if run.output_message is not None:
            content_length = len(run.output_message.content)
        if final_chars or content_length == delta_chars:
            LOGGER.info(
                "Recorded LensNode run output run_uuid=%s delta_chars=%s "
                "final_chars=%s content_chars=%s",
                run_uuid,
                delta_chars,
                final_chars,
                content_length,
            )
        else:
            LOGGER.debug(
                "Recorded LensNode run output run_uuid=%s delta_chars=%s "
                "content_chars=%s",
                run_uuid,
                delta_chars,
                content_length,
            )

    async def _run_frame_identity(self, content):
        """Return optional validated dispatch identity for a Run frame."""

        if "dispatch_id" not in content:
            return {}
        dispatch_id = self._parse_uuid(content.get("dispatch_id"))
        if dispatch_id is None:
            await self._send_bad_frame("dispatch_id is invalid")
            return None
        return {"expected_dispatch_id": dispatch_id, "expected_lensnode_uuid": self.lensnode.uuid}

    async def _handle_run_done(self, content):
        handler_started = time.monotonic()
        run_uuid = self._parse_uuid(content.get("run_uuid"))
        if run_uuid is None:
            await self._send_bad_frame("run_uuid is invalid")
            return
        dispatch_id = None
        if "dispatch_id" in content:
            dispatch_id = self._parse_uuid(content.get("dispatch_id"))
            if dispatch_id is None:
                await self._send_bad_frame("dispatch_id is invalid")
                return
        dispatch_identity = (
            {"expected_dispatch_id": dispatch_id, "expected_lensnode_uuid": self.lensnode.uuid}
            if dispatch_id is not None
            else {}
        )
        ack = {
            "type": "run_done_ack",
            "run_uuid": str(run_uuid),
            **({"dispatch_id": str(dispatch_id)} if dispatch_id is not None else {}),
        }
        LOGGER.info(
            "Received LensNode terminal frame run_uuid=%s received_at=%s node_enqueued_at=%s node_sent_at=%s",
            run_uuid, timezone.now().isoformat(),
            _terminal_timestamp(content.get("node_enqueued_at")),
            _terminal_timestamp(content.get("node_sent_at")),
        )
        status = content.get("status") or Run.Status.DONE
        retryable_busy = content.get("error") in {"LENSNODE_BUSY", "LENSNODE_DRAINING"}
        if status not in [
            Run.Status.AWAITING_USER_INPUT,
            Run.Status.DONE,
            Run.Status.FAILED,
        ]:
            status = Run.Status.FAILED
        try:
            run = await database_sync_to_async(finish_lensnode_run)(
                run_uuid,
                status,
                error=content.get("error") or "",
                outcome=content.get("outcome") or "",
                termination_detail=content.get("termination_detail") or {},
                final_content=content.get("final_content"),
                citations=content.get("citations"),
                planned_evidence=content.get("planned_evidence"),
                deliverable_uuids=content.get("deliverable_uuids"),
                **dispatch_identity,
            )
        except ValidationError:
            await self._send_bad_frame("Invalid deliverable manifest")
            return
        if run is None:
            # A stale or reaped dispatch may be acknowledged without letting
            # it clean resources belonging to a newer execution of this Run.
            await self.send_json({**ack, **({"discard_only": True} if dispatch_id else {})})
            return
        parent_update = await database_sync_to_async(self._delegation_done_payload)(
            run.pk
        )
        if parent_update is not None:
            await self.channel_layer.group_send(
                lensnode_group_name(parent_update.pop("lensnode_uuid")),
                {
                    "type": "lensnode.command",
                    "payload": parent_update,
                },
            )
        LOGGER.info(
            "Finished LensNode run run_uuid=%s status=%s error=%s handler_ms=%d",
            run_uuid,
            status,
            content.get("error") or "",
            int((time.monotonic() - handler_started) * 1000),
        )
        if run.status in [
            Run.Status.DONE,
            Run.Status.FAILED,
            Run.Status.CANCELLED,
            Run.Status.AWAITING_USER_INPUT,
        ]:
            await self.send_json(ack)
        elif dispatch_id is not None and retryable_busy:
            await self.send_json({**ack, "discard_only": True})

    @staticmethod
    def _delegation_done_payload(run_pk):
        """Return a parent-node notification for a terminal child Run."""

        run = Run.objects.select_related(
            "output_message",
            "session__assistant",
            "parent_run__lensnode",
        ).get(pk=run_pk)
        if run.parent_run_id is None or run.parent_run.lensnode_id is None:
            return None
        return {
            "type": "delegation_done",
            "run_uuid": str(run.uuid),
            "status": run.status,
            "outcome": run.outcome,
            "assistant_name": run.session.assistant.name,
            "answer": (
                str(run.output_message.content or "") if run.output_message_id else ""
            ),
            "error": str(run.error or "")[:500],
            "lensnode_uuid": str(run.parent_run.lensnode.uuid),
        }

    def _parse_uuid(self, value):
        """Parse a UUID value or return None."""

        try:
            return uuid.UUID(str(value))
        except (TypeError, ValueError):
            return None

    async def _handle_list_dirs_result(self, content):
        """Store list_dirs response in cache for the waiting HTTP handler."""

        request_id = content.get("request_id") or ""
        dirs = content.get("dirs") or {}
        if request_id:
            await database_sync_to_async(self._cache_list_dirs_result)(request_id, dirs)

    @staticmethod
    def _cache_list_dirs_result(request_id, dirs):
        from django.core.cache import cache

        cache.set(f"lens:list_dirs:{request_id}", dirs, timeout=30)

    async def _handle_datasource_path_result(self, content):
        """Store datasource path inspection result for the waiting request."""

        request_id = content.get("request_id") or ""
        if request_id:
            await database_sync_to_async(self._cache_datasource_path_result)(
                request_id,
                content.get("result") or {},
            )

    @staticmethod
    def _cache_datasource_path_result(request_id, result):
        from django.core.cache import cache

        cache.set(f"lens:datasource_path:{request_id}", result, timeout=30)

    async def _handle_datasource_files_result(self, content):
        """Store one datasource file catalog response for the HTTP request."""

        request_id = content.get("request_id") or ""
        if request_id:
            await database_sync_to_async(self._cache_datasource_files_result)(
                request_id,
                content.get("result") or {},
            )

    @staticmethod
    def _cache_datasource_files_result(request_id, result):
        from django.core.cache import cache

        cache.set(f"lens:datasource_files:{request_id}", result, timeout=30)

    async def _handle_datasource_connection_result(self, content):
        """Store datasource connection test result for the waiting request."""

        request_id = content.get("request_id") or ""
        if request_id:
            await database_sync_to_async(self._cache_datasource_connection_result)(
                request_id,
                content.get("result") or {},
            )

    @staticmethod
    def _cache_datasource_connection_result(request_id, result):
        from django.core.cache import cache

        cache.set(
            f"lens:datasource_connection:{request_id}",
            result,
            timeout=30,
        )

    async def _handle_datasource_sync_event(self, content):
        """Record datasource sync progress in TaskExecution metadata."""

        task_id = content.get("task_id") or ""
        if not task_id:
            return
        await database_sync_to_async(self._record_datasource_sync_event)(
            task_id,
            content,
            self.channel_name,
        )

    @staticmethod
    @transaction.atomic
    def _record_datasource_sync_event(
        task_id,
        content,
        connection_id=None,
    ):
        from agentcore_task.adapters.django import TaskTracker
        from agentcore_task.adapters.django.models import TaskExecution
        from agentcore_task.constants import TaskStatus

        # Hold the task row through the progress write so a concurrent terminal
        # callback cannot commit between the status check and the update.
        task = TaskExecution.objects.select_for_update().filter(task_id=task_id).first()
        if task is None or task.status in TaskStatus.get_completed_statuses():
            return
        metadata = dict(task.metadata or {})
        owner_connection_id = metadata.get("lensnode_connection_id") or ""
        if connection_id and owner_connection_id and owner_connection_id != connection_id:
            return
        progress_task_status = TaskStatus.STARTED
        queue_metadata = {}
        if content.get("step") == "queue":
            event_status = content.get("status")
            if event_status == "queued":
                progress_task_status = TaskStatus.PENDING
                queue_metadata = {
                    "queue_state": "QUEUED",
                    "execution_class": "exclusive",
                }
            elif event_status == "running":
                queue_metadata = {
                    "queue_state": "STARTED",
                    "execution_class": "exclusive",
                }
        steps = list(metadata.get("steps") or [])
        step = {
            "name": content.get("step") or "sync",
            "status": content.get("status") or "running",
            "message": content.get("message") or "",
            "timestamp": (content.get("timestamp") or timezone.now().isoformat()),
        }
        for key in [
            "category",
            "kind",
            "token",
            "item_type",
            "item_name",
            "file",
            "file_extension",
            "max_workers",
            "error",
            "summary",
            "progress_total",
            "progress_current",
            "progress_percent",
            "phase",
            "overall_progress_percent",
            "phase_progress",
            "progress_counts",
            "substantive_progress",
            "conversion_summary",
            "repository_summaries",
            "failed_repositories",
            "partial_success",
            "current_file",
            "current_status",
            "current_reason",
            "current_stats",
        ]:
            if key in content:
                value = content.get(key)
                if key in {"summary", "conversion_summary"}:
                    value = LensNodeConsumer._compact_step_summary(value)
                step[key] = value
        steps.append(step)
        metadata_update = {
            **queue_metadata,
            "steps": steps,
            "progress_step": step["name"],
            "progress_message": step["message"],
            "last_progress_at": step["timestamp"],
        }
        for key in [
            "phase",
            "overall_progress_percent",
            "phase_progress",
            "progress_counts",
        ]:
            if key in content:
                metadata_update[key] = content.get(key)
        is_conversion = content.get("category") == "conversion" or str(
            content.get("step") or ""
        ).startswith("conversion")
        if content.get("substantive_progress") or (
            is_conversion
            and (
                content.get("current_status") is not None
                or content.get("progress_current")
            )
        ):
            metadata_update["last_substantive_progress_at"] = step["timestamp"]
        if is_conversion:
            summary = LensNodeConsumer._merge_realtime_summary(
                metadata.get("conversion_summary") or {},
                content.get("summary") or {},
            )
            LensNodeConsumer._append_conversion_realtime_detail(
                summary,
                content,
            )
            if summary:
                metadata_update["conversion_summary"] = summary
        else:
            summary = LensNodeConsumer._merge_realtime_summary(
                metadata.get("sync_summary") or {},
                content.get("summary") or {},
            )
            LensNodeConsumer._append_sync_realtime_detail(summary, content)
            if summary:
                metadata_update["sync_summary"] = summary
        if "conversion_summary" in content:
            metadata_update["conversion_summary"] = content.get("conversion_summary")
        if is_conversion:
            checkpoint = conversion_checkpoint_from_metadata(
                {**metadata, **metadata_update}
            )
            if checkpoint:
                metadata_update[CONVERSION_CHECKPOINT_KEY] = checkpoint
        for key in ["progress_total", "progress_current", "progress_percent"]:
            if key in content:
                metadata_update[key] = content.get(key)
        updated_task = TaskTracker.update_task_status(
            task_id,
            progress_task_status,
            metadata=metadata_update,
        )
        if (
            queue_metadata
            and updated_task is not None
            and updated_task.metadata.get("type") == "datasource_conversion"
        ):
            datasource_uuid = updated_task.metadata.get("datasource_uuid")
            if datasource_uuid:
                DataSource.objects.filter(uuid=datasource_uuid).update(
                    last_conversion_status=progress_task_status,
                    updated_at=timezone.now(),
                )

    @staticmethod
    def _merge_realtime_summary(current, incoming):
        """Merge realtime summary counts without losing accumulated details."""

        summary = dict(incoming or current or {})
        current_details = (current or {}).get("details") or {}
        current_truncated = (current or {}).get("details_truncated") or {}
        incoming_details = (incoming or {}).get("details") or {}
        incoming_truncated = (incoming or {}).get("details_truncated") or {}
        details = LensNodeConsumer._merge_detail_groups(
            current_details,
            incoming_details,
        )
        truncated = {
            **current_truncated,
            **incoming_truncated,
        }
        if details:
            summary["details"] = details
        if truncated:
            summary["details_truncated"] = truncated
        return summary

    @staticmethod
    def _compact_step_summary(summary):
        """Return a step-safe summary without duplicated detail payloads."""

        if not isinstance(summary, dict):
            return summary
        compact = dict(summary)
        for key in [
            "details",
            "details_truncated",
            "items",
            "items_truncated",
            "changed_items",
            "changed_items_truncated",
            "conversion_summary",
        ]:
            compact.pop(key, None)
        return compact

    @staticmethod
    def _merge_detail_groups(current, incoming):
        """Merge grouped detail lists with de-duplication."""

        details = {}
        for key in set((current or {}).keys()) | set((incoming or {}).keys()):
            merged = []
            for item in list((current or {}).get(key) or []) + list(
                (incoming or {}).get(key) or []
            ):
                LensNodeConsumer._append_detail_item(merged, item)
            if merged:
                details[key] = merged
        return details

    @staticmethod
    def _append_sync_realtime_detail(summary, content):
        """Append one datasource sync item detail to the live summary."""

        step = content.get("step") or ""
        if step not in {"item_done", "item_skipped", "item_failed"}:
            return
        path = content.get("file") or ""
        name = content.get("item_name") or path.rsplit("/", 1)[-1]
        if not path and not name:
            return
        status = {
            "item_done": "synced",
            "item_skipped": "skipped",
            "item_failed": "failed",
        }[step]
        detail = {
            "status": status,
            "path": path,
            "name": name,
            "extension": content.get("file_extension") or "",
            "source_type": "feishu",
            "reason": content.get("error") or "",
        }
        groups = ["scanned"]
        if step == "item_done":
            groups.extend(["changed", "success"])
            if content.get("kind") == "document":
                groups.append("documents")
            else:
                groups.append("files")
        elif step == "item_skipped":
            groups.append("skipped")
        elif step == "item_failed":
            groups.extend(["changed", "failed"])
        LensNodeConsumer._append_summary_detail(summary, groups, detail)

    @staticmethod
    def _append_conversion_realtime_detail(summary, content):
        """Append one conversion item detail to the live summary."""

        path = content.get("current_file") or ""
        status = content.get("current_status") or ""
        if not path or status not in {"converted", "skipped", "failed"}:
            return
        detail = {
            "status": status,
            "path": path,
            "name": path.rsplit("/", 1)[-1],
            "extension": path.rsplit(".", 1)[-1].lower() if "." in path else "",
            "reason": content.get("current_reason") or "",
            "stats": content.get("current_stats") or {},
        }
        groups = ["candidates"]
        if status == "converted":
            groups.extend(["converted", "success", "markdown"])
        elif status == "skipped":
            groups.append("skipped")
        elif status == "failed":
            groups.append("failed")
        if detail["extension"] == "xlsx":
            groups.extend(["xlsx_files", "sheets", "rows"])
        cost = detail["stats"].get("cost") or {}
        if int(cost.get("model_calls") or 0) > 0:
            groups.append("model_calls")
        if int(cost.get("estimated_tokens") or 0) > 0:
            groups.append("estimated_tokens")
        if int(cost.get("total_tokens") or 0) > 0:
            groups.append("total_tokens")
        LensNodeConsumer._append_summary_detail(summary, groups, detail)

    @staticmethod
    def _append_summary_detail(summary, groups, detail):
        """Append one detail item into multiple summary groups."""

        details = dict(summary.get("details") or {})
        truncated = dict(summary.get("details_truncated") or {})
        for group in groups:
            items = list(details.get(group) or [])
            if len(items) >= DETAIL_ITEMS_LIMIT:
                truncated[group] = int(truncated.get(group) or 0) + 1
                continue
            if LensNodeConsumer._append_detail_item(items, detail):
                details[group] = items
        if details:
            summary["details"] = details
        if truncated:
            summary["details_truncated"] = truncated

    @staticmethod
    def _append_detail_item(items, detail):
        """Append one detail item when it is not already present."""

        key = (
            detail.get("status") or "",
            detail.get("path") or "",
            detail.get("name") or "",
            detail.get("reason") or "",
        )
        for item in items:
            existing = (
                item.get("status") or "",
                item.get("path") or "",
                item.get("name") or "",
                item.get("reason") or "",
            )
            if existing == key:
                return False
        items.append(detail)
        return True

    async def _handle_datasource_sync_done(self, content):
        """Complete datasource sync after LensNode reports final status."""

        request_id = content.get("request_id") or ""
        task_id = content.get("task_id") or ""
        if not request_id and not task_id:
            return
        resolved_task_id = await database_sync_to_async(
            self._complete_datasource_sync_done
        )(
            request_id,
            content,
        )
        await database_sync_to_async(self._clear_active_datasource_operation)(
            self.lensnode.uuid,
            resolved_task_id or task_id,
        )
        await self.send_json(
            {
                "type": "datasource_terminal_ack",
                "task_id": resolved_task_id or task_id,
            }
        )

    @staticmethod
    def _complete_datasource_sync_done(request_id, content):
        from django.core.cache import cache

        from .tasks import (
            complete_datasource_sync_task,
            resolve_datasource_sync_task_id,
        )

        if request_id:
            cache.set(
                f"lens:datasource_sync:{request_id}",
                {
                    "status": content.get("status") or "failed",
                    "synced": content.get("synced") or 0,
                    "files": content.get("files") or 0,
                    "folders": content.get("folders") or 0,
                    "failed": content.get("failed") or 0,
                    "scanned": content.get("scanned") or 0,
                    "changed": content.get("changed") or 0,
                    "skipped": content.get("skipped") or 0,
                    "deleted": content.get("deleted") or 0,
                    "documents": content.get("documents") or 0,
                    "by_extension": content.get("by_extension") or {},
                    "by_type": content.get("by_type") or {},
                    "conversion_summary": content.get("conversion_summary") or {},
                    "warnings": content.get("warnings") or [],
                    "repository_summaries": content.get("repository_summaries") or [],
                    "failed_repositories": content.get("failed_repositories") or [],
                    "partial_success": bool(content.get("partial_success")),
                    "target_path": content.get("target_path") or "",
                    "error": content.get("error") or "",
                },
                timeout=60,
            )
        task_id = resolve_datasource_sync_task_id(request_id, content)
        if task_id:
            complete_datasource_sync_task(task_id, content)
        return task_id

    async def _handle_datasource_conversion_done(self, content, stop_only=False):
        """Complete managed workspace conversion from LensNode result."""

        request_id = content.get("request_id") or ""
        task_id = content.get("task_id") or ""
        if not request_id and not task_id:
            return
        resolved_task_id = await database_sync_to_async(self._complete_datasource_conversion_done)(
            request_id, content, self.channel_name, str(self.lensnode.uuid), stop_only
        )
        if not resolved_task_id:
            return
        await database_sync_to_async(self._clear_active_datasource_operation)(
            self.lensnode.uuid,
            resolved_task_id or task_id,
        )
        await self.send_json(
            {
                "type": "datasource_terminal_ack",
                "task_id": resolved_task_id or task_id,
            }
        )

    async def _handle_datasource_upload_done(self, content):
        """Complete a Managed Workspace upload from LensNode."""

        request_id = content.get("request_id") or ""
        task_id = content.get("task_id") or ""
        if not request_id and not task_id:
            return
        resolved_task_id = await database_sync_to_async(
            self._complete_datasource_upload_done
        )(
            request_id,
            content,
            self.channel_name,
        )
        await database_sync_to_async(self._clear_active_datasource_operation)(
            self.lensnode.uuid,
            resolved_task_id or task_id,
        )
        await self.send_json(
            {
                "type": "datasource_terminal_ack",
                "task_id": resolved_task_id or task_id,
            }
        )

    @staticmethod
    def _clear_active_datasource_operation(lensnode_uuid, task_id):
        """Remove one completed datasource operation from the node report."""

        if not task_id:
            return
        lensnode = LensNode.objects.filter(pk=lensnode_uuid).first()
        if lensnode is None:
            return
        operations = lensnode.active_datasource_operations or []
        remaining = [
            operation
            for operation in operations
            if not isinstance(operation, dict)
            or str(operation.get("task_id") or "") != str(task_id)
        ]
        if len(remaining) != len(operations):
            lensnode.active_datasource_operations = remaining
            lensnode.save(
                update_fields=["active_datasource_operations", "updated_at"]
            )

    @staticmethod
    def _complete_datasource_upload_done(request_id, content, connection_id):
        from .tasks import (
            complete_datasource_upload_task,
            resolve_datasource_upload_task_id,
        )

        task_id = resolve_datasource_upload_task_id(request_id, content)
        if task_id:
            complete_datasource_upload_task(
                task_id,
                content,
                connection_id=connection_id,
            )
        return task_id

    async def _handle_datasource_upload_ready(self, content):
        """Record a chunked upload's resume offset for the sender."""

        task_id = str(content.get("task_id") or "")
        if not task_id:
            return
        await database_sync_to_async(self._store_datasource_upload_ready)(
            task_id,
            content,
        )

    @staticmethod
    def _store_datasource_upload_ready(task_id, content):
        from .datasource.services import (
            datasource_upload_ready_key,
            get_datasource_upload_timeout_s,
        )

        from agentcore_task.adapters.django.models import TaskExecution

        try:
            cache.set(
                datasource_upload_ready_key(task_id),
                {
                    "offset": int(content.get("offset") or 0),
                    "total_bytes": int(content.get("total_bytes") or 0),
                    "duplicate": bool(content.get("duplicate")),
                    "duplicate_path": str(
                        content.get("duplicate_path") or ""
                    ),
                },
                timeout=get_datasource_upload_timeout_s(),
            )
            task = TaskExecution.objects.filter(task_id=task_id).first()
            if task is None:
                return
            metadata = dict(task.metadata or {})
            if metadata.pop(
                "datasource_orphan_confirmation_connection_id", None
            ) is not None:
                task.metadata = metadata
                task.save(update_fields=["metadata"])
        except Exception:
            # A cache/database hiccup must not tear down the control channel;
            # the sender re-begins on its next ack timeout and resumes.
            LOGGER.exception(
                "Failed to record datasource upload ready task=%s", task_id
            )

    async def _handle_datasource_upload_ack(self, content):
        """Record the durable offset a LensNode acknowledged."""

        task_id = str(content.get("task_id") or "")
        if not task_id:
            return
        await database_sync_to_async(self._store_datasource_upload_ack)(
            task_id,
            content,
        )

    @staticmethod
    def _store_datasource_upload_ack(task_id, content):
        from .datasource.services import (
            datasource_upload_ack_key,
            get_datasource_upload_timeout_s,
        )

        try:
            cache.set(
                datasource_upload_ack_key(task_id),
                int(content.get("offset") or 0),
                timeout=get_datasource_upload_timeout_s(),
            )
        except Exception:
            # Dropping one ack only costs a resume from the last durable
            # offset; it must never crash the LensNode control channel.
            LOGGER.exception(
                "Failed to record datasource upload ack task=%s", task_id
            )

    @staticmethod
    def _complete_datasource_conversion_done(
        request_id,
        content,
        connection_id,
        lensnode_uuid=None,
        stop_only=False,
    ):
        from .tasks import (
            complete_datasource_conversion_task,
            resolve_datasource_conversion_task_id,
        )

        task_id = resolve_datasource_conversion_task_id(
            request_id,
            content,
        )
        if task_id:
            task = complete_datasource_conversion_task(
                task_id,
                content,
                connection_id=connection_id,
                lensnode_uuid=lensnode_uuid,
                stop_only=stop_only,
            )
            if task is None:
                return None
        return task_id

    async def _send_bad_frame(self, message):
        await self.send_json(
            {
                "type": "error",
                "code": "LENSNODE_FRAME_INVALID",
                "message": message,
            }
        )

    async def decode_json(self, text_data):
        """Decode JSON frames with a stable error shape."""

        try:
            return json.loads(text_data)
        except json.JSONDecodeError:
            return {"type": "__invalid_json__"}
