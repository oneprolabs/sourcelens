import hashlib
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import timedelta

from celery import shared_task
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .datasource.services import (
    DATASOURCE_RESULT_POLL_S,
    DATASOURCE_UPLOAD_CHUNK_BYTES,
    DATASOURCE_UPLOAD_CHUNK_WINDOW,
    DataSourceDispatchError,
    DataSourcePathError,
    datasource_default_target_path,
    datasource_upload_ack_key,
    datasource_upload_ready_key,
    dispatch_datasource_conversion_async,
    dispatch_datasource_sync_async,
    dispatch_datasource_upload_begin,
    resolve_datasource_lensnode,
    send_datasource_upload_chunk,
    get_datasource_conversion_timeout_s,
    get_datasource_sync_timeout_s,
    get_datasource_upload_timeout_s,
)
from .datasource.stop_confirmation import conversion_stop_evidence
from .datasource.versions import record_datasource_versions
from .lensnode_auth import requires_protected_run_start
from .node_access import nodes_available_to_tenant
from .models import (
    CredentialLease,
    DataSource,
    ExecutionSnapshot,
    GlobalSetting,
    LensNode,
    PluginInvocation,
    ProtectedRunEnqueue,
    Run,
    RunDiagnostic,
    RunExecution,
    RunTraceExport,
    ScheduledTask,
    Session,
    SessionCleanupOperation,
)
from .services import (
    cancel_run_on_lensnode,
    lensnode_group_name,
    runs_with_unreleased_reservations_and_ancestors,
)

# Importing the evaluation task module registers its Celery tasks; autodiscovery
# only loads ``lens.tasks``, not nested task modules.
from .evaluation import tasks as _evaluation_tasks  # noqa: F401,E402


@shared_task(name="lens.session_workspace_cleanup", queue="lens")
def session_workspace_cleanup_task():
    """Dispatch durable Session cleanup operations to online nodes."""

    channel_layer = get_channel_layer()
    if channel_layer is None:
        return 0
    now = timezone.now()
    idle_setting = GlobalSetting.objects.filter(
        key="lens.session_workspace.idle_ttl_seconds"
    ).first()
    try:
        idle_ttl = max(int(idle_setting.value), 3600)
    except (AttributeError, TypeError, ValueError):
        idle_ttl = 7 * 24 * 3600
    cutoff = now - timedelta(seconds=idle_ttl)
    sessions = Session.objects.filter(
        status=Session.Status.ARCHIVED, updated_at__lt=cutoff
    ).exclude(run__status__in=[Run.Status.QUEUED, Run.Status.RUNNING, Run.Status.STREAMING])
    for session in sessions:
        node_ids = LensNode.objects.filter(
            runs__session=session
        ).values_list("uuid", flat=True).distinct()
        for node_uuid in node_ids:
            SessionCleanupOperation.objects.get_or_create(
                session_uuid=session.uuid, lensnode_uuid=node_uuid, defaults={"tenant_uuid": session.tenant_id},
            )
    sent = 0
    operations = SessionCleanupOperation.objects.filter(
        status__in=[SessionCleanupOperation.Status.PENDING, SessionCleanupOperation.Status.FAILED],
    ).filter(Q(next_retry_at__isnull=True) | Q(next_retry_at__lte=now))
    for operation in operations:
        with transaction.atomic():
            locked = SessionCleanupOperation.objects.select_for_update().filter(
                pk=operation.pk,
                status__in=[
                    SessionCleanupOperation.Status.PENDING,
                    SessionCleanupOperation.Status.FAILED,
                ],
            ).first()
            if locked is None or locked.attempts >= 10:
                if locked is not None and locked.status != SessionCleanupOperation.Status.FAILED:
                    locked.status = SessionCleanupOperation.Status.FAILED
                    locked.last_error = "cleanup retry limit exceeded"
                    locked.save(update_fields=["status", "last_error", "updated_at"])
                    logger.error(
                        "Session cleanup exhausted retries session=%s node=%s",
                        locked.session_uuid,
                        locked.lensnode_uuid,
                    )
                continue
            node = LensNode.objects.filter(
                uuid=locked.lensnode_uuid,
                status=LensNode.Status.ONLINE,
            ).first()
            if node is None:
                continue
            locked.status = SessionCleanupOperation.Status.SENT
            locked.attempts += 1
            locked.next_retry_at = now + timedelta(minutes=10)
            locked.save(update_fields=[
                "status", "attempts", "next_retry_at", "updated_at",
            ])
            session_id = locked.session_uuid
            tenant_uuid = locked.tenant_uuid
            node_id = node.uuid
        async_to_sync(channel_layer.group_send)(
            lensnode_group_name(node_id),
            {"type": "lensnode.command", "payload": {
                "type": "session_cleanup", "session_uuid": str(session_id),
                **({"tenant_uuid": str(tenant_uuid)} if tenant_uuid else {}),
            }},
        )
        sent += 1
    return sent

logger = logging.getLogger(__name__)
ANSWER_RUN_DOCUMENT_COUNT_HEADER = "sourcelens_expected_document_count"
SESSION_TITLE_TASK_EXPIRY_SECONDS = 900
SESSION_TITLE_TASK_NAME = "lens.generate_session_title.v2"
DATASOURCE_CANCELLING_STATUS = "CANCELLING"
DATASOURCE_QUEUE_HEARTBEAT_SECONDS = 30
DATASOURCE_QUEUE_TIMEOUT_SECONDS = 10 * 60
DATASOURCE_QUEUE_PRIORITIES = {
    "manual": 100,
    "initial": 80,
    "scheduled": 50,
    "retry": 20,
}
DATASOURCE_QUEUE_BACKOFF_SECONDS = (60, 300, 900, 1800)
DATASOURCE_FAILURE_BACKOFF_SECONDS = (60, 300, 900, 1800)
DATASOURCE_CAPACITY_LEASE_GRACE_SECONDS = 60
DATASOURCE_ADMISSION_STATE = "admission_state"
DATASOURCE_ADMITTED = "DISPATCHED"
DATASOURCE_QUEUED = "QUEUED"
DATASOURCE_OPERATION_MODULES = [
    "lens_datasource",
    "lens_datasource_conversion",
    "lens_datasource_upload",
]
LENSNODE_HEALTH_PROBE_TIMEOUT_S_DEFAULT = 5
LENSNODE_HEALTH_PROBE_WORKERS = 16
LEGACY_DATASOURCE_ACTIVE_STATUSES = ("pending", "running", "started", "retry")
LEGACY_DATASOURCE_COMPLETED_STATUSES = ("success", "failed", "failure", "revoked")
CONVERSION_CHECKPOINT_KEY = "conversion_checkpoint"
CONVERSION_RESUME_OF_KEY = "resume_of"
CONVERSION_RECOVERY_ORPHAN_ERROR = "DATASOURCE_CONVERSION_ORPHANED"


@shared_task(name="lens.execute_run_diagnostic", queue="lens")
def execute_run_diagnostic(diagnostic_uuid):
    """Generate one diagnosis from its immutable evidence snapshot."""

    from .run_diagnostics import execute_diagnostic

    return execute_diagnostic(diagnostic_uuid)


@shared_task(name="lens.execute_diagnostic_turn", queue="lens")
def execute_diagnostic_turn(turn_uuid):
    """Answer one evidence-bound diagnosis follow-up."""

    from .run_diagnostics import execute_diagnostic_follow_up

    return execute_diagnostic_follow_up(turn_uuid)


@shared_task(
    name="lens.export_run_trace",
    queue="lens",
    bind=True,
    max_retries=3,
)
def export_run_trace_task(task, export_uuid):
    """Export an optional trace from an outbox with bounded retries."""

    from .trace_export import TraceExportError, export_run_trace

    export_record = RunTraceExport.objects.select_related("run").get(uuid=export_uuid)
    if export_record.status in {
        RunTraceExport.Status.COMPLETED,
        RunTraceExport.Status.SKIPPED,
    }:
        return export_record.status
    export_record.status = RunTraceExport.Status.RUNNING
    export_record.attempts += 1
    export_record.last_error_category = ""
    export_record.save(
        update_fields=[
            "status",
            "attempts",
            "last_error_category",
            "updated_at",
        ]
    )
    try:
        exported = export_run_trace(
            export_record.run_id,
            raise_on_failure=True,
        )
    except TraceExportError as exc:
        export_record.last_error_category = exc.category
        if task.request.retries < task.max_retries:
            export_record.status = RunTraceExport.Status.RETRYING
            export_record.save(
                update_fields=[
                    "status",
                    "last_error_category",
                    "updated_at",
                ]
            )
            raise task.retry(exc=exc, countdown=2**task.request.retries)
        export_record.status = RunTraceExport.Status.FAILED
        export_record.save(
            update_fields=[
                "status",
                "last_error_category",
                "updated_at",
            ]
        )
        return export_record.status
    export_record.status = (
        RunTraceExport.Status.COMPLETED if exported else RunTraceExport.Status.SKIPPED
    )
    export_record.exported_at = timezone.now() if exported else None
    export_record.save(update_fields=["status", "exported_at", "updated_at"])
    return export_record.status


@shared_task(name="lens.execute_answer_run", queue="lens", bind=True)
def execute_answer_run(task, run_uuid, expected_document_count=None):
    """Run legacy messages, forwarding protected work published by old APIs."""

    if _run_uses_protected_route(run_uuid):
        enqueue_answer_run_task(run_uuid, _answer_document_count(task, expected_document_count))
        return str(run_uuid)
    return _execute_answer_run_task(task, run_uuid, expected_document_count)


@shared_task(name="lens.execute_answer_run_v2", queue="lens-v2", bind=True)
def execute_answer_run_v2(task, run_uuid, expected_document_count=None, delivery_id=None):
    """Execute protected work only on the new worker route."""

    if not _run_uses_protected_route(run_uuid):
        return str(run_uuid)
    if delivery_id is None:
        # Convert an older v2 message to a durable request before doing work.
        enqueue_answer_run_task(run_uuid, _answer_document_count(task, expected_document_count))
        return str(run_uuid)
    intent = ProtectedRunEnqueue.objects.filter(pk=delivery_id, run__uuid=run_uuid).first()
    if intent is not None:
        return _execute_answer_run_task(
            task, run_uuid, intent.expected_document_count, delivery_id=intent.pk,
        )
    return str(run_uuid)


@shared_task(name="lens.dispatch_pending_protected_runs", queue="lens-v2", ignore_result=True)
def dispatch_pending_protected_runs():
    """Replay durable protected deliveries when their producer did not publish."""

    from .protected_run_delivery import dispatch_due_protected_run_deliveries, expire_stale_queued_runs

    expire_stale_queued_runs()
    return dispatch_due_protected_run_deliveries()


def _run_uses_protected_route(run_uuid):
    """Resolve the route from the Run's assigned node, never from task input."""

    token_hash = Run.objects.filter(uuid=run_uuid).values_list("lensnode__auth_token_hash", flat=True).first()
    return requires_protected_run_start(token_hash or "")


def _answer_document_count(task, expected_document_count):
    """Read both the current header and the older explicit task argument."""

    if expected_document_count is not None:
        return expected_document_count
    headers = task.request.headers or {}
    try:
        return int(headers.get(ANSWER_RUN_DOCUMENT_COUNT_HEADER, 0))
    except (TypeError, ValueError):
        return -1


def _execute_answer_run_task(task, run_uuid, expected_document_count, *, delivery_id=None):
    """Run the shared execution pipeline after route validation."""

    if expected_document_count is None:
        from .document_attachments import set_run_document_expectation

        expected_document_count = _answer_document_count(task, None)
        if expected_document_count >= 0:
            set_run_document_expectation(run_uuid, expected_document_count)
    from .execution import execute_answer_run as execute_answer_run_service

    run = Run.objects.select_related(
        "session",
        "session__assistant",
        "session__assistant__lensnode",
        "input_message",
        "output_message",
        "lensnode",
    ).get(uuid=run_uuid)
    execute_answer_run_service(
        run,
        expected_document_count=expected_document_count,
        **({"delivery_id": delivery_id} if delivery_id is not None else {}),
    )
    return str(run.uuid)


@shared_task(name=SESSION_TITLE_TASK_NAME, queue="lens")
def generate_session_title(session_uuid, run_uuid):
    """Generate one semantic title without delaying its completed answer."""

    from .session_titles import generate_semantic_session_title

    return generate_semantic_session_title(session_uuid, run_uuid)


@shared_task(name="lens.generate_session_title", queue="lens")
def generate_session_title_legacy(session_uuid, run_uuid):
    """Support title tasks published by the previous application revision."""

    return generate_session_title(session_uuid, run_uuid)


@shared_task(name="lens.expire_stale_session_titles", queue="lens")
def expire_stale_session_titles():
    """Fail title tasks that were not completed within their lease."""

    from django.utils import timezone

    cutoff = timezone.now() - timedelta(seconds=SESSION_TITLE_TASK_EXPIRY_SECONDS)
    stale_statuses = [
        Session.TitleGenerationStatus.PENDING,
        Session.TitleGenerationStatus.GENERATING,
    ]
    active_run_statuses = [
        Run.Status.QUEUED,
        Run.Status.RUNNING,
        Run.Status.STREAMING,
    ]
    return (
        Session.objects.filter(
            title_manually_edited=False,
            title_generation_status__in=stale_statuses,
            updated_at__lt=cutoff,
        )
        .exclude(
            run__status__in=active_run_statuses,
        )
        .update(
            title_generation_status=Session.TitleGenerationStatus.FAILED,
            updated_at=timezone.now(),
        )
    )


def enqueue_answer_run_task(
    run_uuid,
    expected_document_count,
    *,
    countdown=None,
):
    """Publish protected work on a queue absent from previous worker images."""

    if _run_uses_protected_route(run_uuid):
        from .protected_run_delivery import schedule_protected_run_enqueue

        schedule_protected_run_enqueue(run_uuid, expected_document_count)
    else:
        _publish_answer_run(execute_answer_run, run_uuid, expected_document_count, countdown=countdown)


def _publish_answer_run(task, run_uuid, expected_document_count, *, countdown=None):
    """Preserve the document-count header across both routes."""

    options = {
        "args": [str(run_uuid)],
        "headers": {
            ANSWER_RUN_DOCUMENT_COUNT_HEADER: int(expected_document_count),
        },
    }
    if countdown is not None:
        options["countdown"] = countdown
    task.apply_async(**options)


def _get_or_create_source_sync_record(datasource):
    """Return the ScheduledTask mirror for a datasource sync."""

    record, _ = ScheduledTask.objects.get_or_create(
        task_type=ScheduledTask.TaskType.SOURCE_SYNC,
        target_type="datasource",
        target_id=datasource.uuid,
        defaults={
            "name": f"source_sync:{datasource.uuid}",
            "enabled": datasource.status != DataSource.Status.DISABLED
            and (datasource.sync_policy or {}).get("mode") != "manual",
        },
    )
    return record


def _get_or_create_global_record(task_type):
    """Return the ScheduledTask mirror for a global lens task."""

    record, _ = ScheduledTask.objects.get_or_create(
        task_type=task_type,
        target_type=None,
        target_id=None,
        defaults={
            "name": task_type,
            "enabled": True,
        },
    )
    return record


def register_datasource_sync_task(
    datasource,
    task_id,
    trigger,
    created_by=None,
    metadata=None,
):
    """Register a datasource sync execution before Celery starts it."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    task_metadata = _datasource_task_metadata(datasource, trigger)
    task_metadata.update(metadata or {})
    with transaction.atomic():
        DataSource.objects.select_for_update().get(pk=datasource.pk)
        active_task = (
            TaskExecution.objects.filter(
                module="lens_datasource",
                metadata__datasource_uuid=str(datasource.uuid),
                status__in=_datasource_active_statuses(TaskStatus),
            )
            .exclude(task_id=task_id)
            .order_by("-created_at")
            .first()
        )
        if active_task is not None:
            return active_task
        return TaskTracker.register_task(
            task_id=task_id,
            task_name=_datasource_sync_task_name(datasource),
            module="lens_datasource",
            task_args=[str(datasource.uuid)],
            task_kwargs={"trigger": trigger},
            created_by=created_by,
            metadata=task_metadata,
        )


def register_datasource_conversion_task(
    datasource,
    task_id,
    conversion,
    force=False,
    created_by=None,
    metadata=None,
):
    """Register managed workspace conversion before Celery starts it."""

    from agentcore_task.adapters.django import TaskTracker

    lensnode = datasource.lensnode
    task_metadata = {
        "type": "datasource_conversion",
        "datasource_uuid": str(datasource.uuid),
        "datasource_name": datasource.name,
        "source_type": datasource.source_type,
        "lensnode_uuid": str(lensnode.uuid) if lensnode else "",
        "lensnode_name": lensnode.name if lensnode else "",
        "target_path": datasource.target_path,
        "conversion": dict(conversion or {}),
        "force": bool(force),
        "steps": [],
        "logs": [],
        "lensnode_connection_id": lensnode.connection_id if lensnode else "",
    }
    task_metadata.update(metadata or {})
    return TaskTracker.register_task(
        task_id=task_id,
        task_name=_datasource_conversion_task_name(datasource),
        module="lens_datasource_conversion",
        task_args=[str(datasource.uuid)],
        task_kwargs={
            "conversion": dict(conversion or {}),
            "force": bool(force),
        },
        created_by=created_by,
        metadata=task_metadata,
    )


def register_datasource_upload_task(
    datasource,
    task_id,
    filename,
    created_by=None,
    metadata=None,
    byte_size=None,
    content_type="",
):
    """Register a managed workspace upload execution."""

    from agentcore_task.adapters.django import TaskTracker

    lensnode = datasource.lensnode
    task_metadata = {
        "type": "datasource_upload",
        "datasource_uuid": str(datasource.uuid),
        "datasource_name": datasource.name,
        "source_type": datasource.source_type,
        "lensnode_uuid": str(lensnode.uuid) if lensnode else "",
        "lensnode_name": lensnode.name if lensnode else "",
        "target_path": datasource.target_path,
        "filename": filename,
        "byte_size": byte_size,
        "content_type": content_type or "",
        "steps": [],
        "lensnode_connection_id": lensnode.connection_id if lensnode else "",
    }
    task_metadata.update(metadata or {})
    return TaskTracker.register_task(
        task_id=task_id,
        task_name=f"datasource_upload:{datasource.name}",
        module="lens_datasource_upload",
        task_args=[str(datasource.uuid)],
        task_kwargs={"filename": filename},
        created_by=created_by,
        metadata=task_metadata,
    )


def _datasource_sync_task_name(datasource):
    """Return a readable task name for one datasource sync."""

    name = str(getattr(datasource, "name", "") or "").strip()
    if not name:
        return "datasource_sync"
    return f"datasource_sync:{name}"


def _datasource_conversion_task_name(datasource):
    """Return a readable task name for managed workspace conversion."""

    name = str(getattr(datasource, "name", "") or "").strip()
    if not name:
        return "datasource_convert"
    return f"datasource_convert:{name}"


def _datasource_active_statuses(task_status):
    """Return statuses that still own datasource work."""

    return [
        task_status.PENDING,
        *task_status.get_running_statuses(),
        DATASOURCE_CANCELLING_STATUS,
        *LEGACY_DATASOURCE_ACTIVE_STATUSES,
    ]


DATASOURCE_MAX_CONCURRENCY_SETTING = "lens.datasource_sync.max_concurrent"
DEFAULT_DATASOURCE_MAX_CONCURRENCY = 3


def _datasource_concurrency_limit():
    """Return the platform-wide cap on concurrent datasource operations per node."""

    setting = GlobalSetting.objects.filter(
        key=DATASOURCE_MAX_CONCURRENCY_SETTING
    ).first()
    try:
        value = int(setting.value) if setting else DEFAULT_DATASOURCE_MAX_CONCURRENCY
    except (TypeError, ValueError):
        value = DEFAULT_DATASOURCE_MAX_CONCURRENCY
    return max(1, value)


def _datasource_capacity(lensnode):
    """Return the datasource execution capacity advertised by a LensNode."""

    labels = (lensnode.labels if lensnode else {}) or {}
    value = labels.get("datasource_sync_capacity", 1)
    try:
        capacity = max(1, int(value))
    except (TypeError, ValueError):
        return 1
    # A node may advertise a large capacity (prod ran with 10), but every
    # concurrent sync saturates the control channel with progress frames and
    # competes for the same remote APIs. Cap the admitted slots so extra
    # scheduled syncs wait in the existing queue instead of piling on.
    return max(1, min(capacity, _datasource_concurrency_limit()))


def _datasource_capacity_slot_key(lensnode_uuid, slot):
    """Return the cache key for one LensNode datasource capacity slot."""

    return f"lens:datasource-capacity:{lensnode_uuid}:{slot}"


def _datasource_capacity_lease_ttl():
    """Return the expiry used for datasource capacity leases."""

    return (
        max(
            get_datasource_sync_timeout_s(),
            get_datasource_conversion_timeout_s(),
            get_datasource_upload_timeout_s(),
        )
        + DATASOURCE_CAPACITY_LEASE_GRACE_SECONDS
    )


def _acquire_datasource_capacity(lensnode, task_id):
    """Atomically acquire an idempotent datasource slot on a LensNode."""

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    if lensnode is None:
        return None
    capacity = _datasource_capacity(lensnode)
    lensnode_uuid = str(lensnode.uuid)
    slot_keys = [
        _datasource_capacity_slot_key(lensnode_uuid, slot) for slot in range(capacity)
    ]
    for slot, key in enumerate(slot_keys):
        if cache.get(key) == task_id:
            return slot

    active_statuses = _datasource_active_statuses(TaskStatus)
    for key in slot_keys:
        owner_task_id = cache.get(key)
        if not owner_task_id or owner_task_id == task_id:
            continue
        owner_exists = TaskExecution.objects.filter(
            task_id=owner_task_id,
            module__in=DATASOURCE_OPERATION_MODULES,
            status__in=active_statuses,
        ).exists()
        if not owner_exists and cache.get(key) == owner_task_id:
            cache.delete(key)

    legacy_tasks = TaskExecution.objects.filter(
        module__in=DATASOURCE_OPERATION_MODULES,
        status__in=_datasource_active_statuses(TaskStatus),
        metadata__lensnode_uuid=str(lensnode.uuid),
        metadata__admission_state=DATASOURCE_ADMITTED,
    ).exclude(task_id=task_id)
    legacy_count = sum(
        1
        for metadata in legacy_tasks.values_list("metadata", flat=True)
        if (metadata or {}).get("admission_slot") is None
    )
    occupied_count = sum(cache.get(key) is not None for key in slot_keys)
    if legacy_count + occupied_count >= capacity:
        return None

    for slot, key in enumerate(slot_keys):
        if cache.add(
            key,
            task_id,
            timeout=_datasource_capacity_lease_ttl(),
        ):
            return slot
    return None


def _release_datasource_capacity(task):
    """Release the capacity slot owned by a datasource task."""

    metadata = dict(task.metadata or {})
    lensnode_uuid = metadata.get("lensnode_uuid")
    if not lensnode_uuid:
        return False
    slot = metadata.get("admission_slot")
    if slot is not None:
        key = _datasource_capacity_slot_key(lensnode_uuid, slot)
        if cache.get(key) == task.task_id:
            cache.delete(key)
            return True
        return False
    released = False
    capacity = metadata.get("admission_capacity")
    if capacity is None:
        lensnode = LensNode.objects.filter(uuid=lensnode_uuid).first()
        capacity = _datasource_capacity(lensnode)
    try:
        capacity = max(1, int(capacity))
    except (TypeError, ValueError):
        capacity = 1
    for index in range(capacity):
        key = _datasource_capacity_slot_key(lensnode_uuid, index)
        if cache.get(key) == task.task_id:
            cache.delete(key)
            released = True
    return released


def _datasource_capacity_available(lensnode, task_id):
    """Return whether a datasource operation can acquire a node slot."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.constants import TaskStatus

    if lensnode is None:
        raise DataSourceDispatchError("LENSNODE_REQUIRED")
    slot = _acquire_datasource_capacity(lensnode, task_id)
    if slot is None:
        return False
    TaskTracker.update_task_status(
        task_id,
        TaskStatus.PENDING,
        metadata={
            "lensnode_uuid": str(lensnode.uuid),
            "lensnode_name": lensnode.name,
            "admission_slot": slot,
            "admission_capacity": _datasource_capacity(lensnode),
        },
    )
    return True


def _refresh_datasource_lock(datasource_uuid, token, ttl_s):
    """Refresh a queued datasource lock while its task is being retried."""

    key = f"lens:datasource-sync:{datasource_uuid}"
    if cache.get(key) != token:
        return False
    return cache.touch(key, timeout=ttl_s)


def _queue_datasource_task(task_id, message):
    """Keep a datasource task pending while it waits for node capacity."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.constants import TaskStatus

    TaskTracker.update_task_status(
        task_id,
        TaskStatus.PENDING,
        metadata={
            DATASOURCE_ADMISSION_STATE: DATASOURCE_QUEUED,
            "queue_state": "QUEUED",
            "queue_reason": message,
            "queue_heartbeat_at": timezone.now().isoformat(),
            "progress_step": "admission",
            "progress_message": message,
        },
    )
    return True


def _mark_datasource_task_dispatched(task_id):
    """Record that a datasource task has acquired a LensNode slot."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.constants import TaskStatus

    TaskTracker.update_task_status(
        task_id,
        TaskStatus.PENDING,
        metadata={
            DATASOURCE_ADMISSION_STATE: DATASOURCE_ADMITTED,
            "queue_state": "DISPATCHED",
        },
    )


def _parse_iso_datetime(value):
    """Parse a stored ISO timestamp, returning None when unusable."""

    if not value:
        return None
    from django.utils.dateparse import parse_datetime

    try:
        return parse_datetime(str(value))
    except (TypeError, ValueError):
        return None


def _requeue_datasource_task(task):
    """Re-enqueue one queued datasource task from its persisted metadata."""

    metadata = task.metadata or {}
    datasource_uuid = str(metadata.get("datasource_uuid") or "")
    if not datasource_uuid:
        return False
    try:
        if task.module == "lens_datasource_upload":
            storage_name = str(metadata.get("storage_name") or "")
            filename = str(metadata.get("filename") or "")
            if not storage_name or not filename:
                return False
            datasource_upload_task.apply_async(
                args=[datasource_uuid, storage_name, filename],
                kwargs={"task_id": task.task_id},
            )
        elif task.module == "lens_datasource_conversion":
            datasource_conversion_task.apply_async(
                args=[
                    datasource_uuid,
                    dict(metadata.get("conversion") or {}),
                    bool(metadata.get("force")),
                ],
                kwargs={"task_id": task.task_id},
            )
        elif task.module == "lens_datasource":
            source_sync_task.apply_async(
                args=[datasource_uuid, metadata.get("trigger") or "scheduled"],
                kwargs={"task_id": task.task_id},
            )
        else:
            return False
    except Exception:
        logger.exception(
            "Failed to re-enqueue datasource task %s", task.task_id
        )
        return False
    return True


def _requeue_stale_queued_datasource_tasks(now):
    """Re-dispatch queued tasks whose retry heartbeat has gone stale."""

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    cutoff = now - timedelta(seconds=DATASOURCE_QUEUE_HEARTBEAT_SECONDS)
    tasks = TaskExecution.objects.filter(
        module__in=DATASOURCE_OPERATION_MODULES,
        status=TaskStatus.PENDING,
        metadata__admission_state=DATASOURCE_QUEUED,
    ).order_by("created_at")
    tasks = sorted(
        tasks,
        key=lambda item: (
            -(
                int((item.metadata or {}).get("queue_priority", 50))
                + max(
                    0,
                    int(
                        (
                            now - (item.created_at or now)
                        ).total_seconds()
                    )
                    // 300 * 20
                )
            ),
            item.created_at,
        ),
    )
    requeued = 0
    for candidate in tasks:
        with transaction.atomic():
            task = TaskExecution.objects.select_for_update().filter(
                pk=candidate.pk, status=TaskStatus.PENDING, metadata__admission_state=DATASOURCE_QUEUED
            ).first()
            if task is None or _expire_queued_datasource_task(task.task_id, now):
                continue
            metadata = dict(task.metadata or {})
            heartbeat = _parse_iso_datetime(metadata.get("queue_heartbeat_at"))
            if heartbeat is None:
                heartbeat = task.created_at
            if heartbeat is not None and heartbeat > cutoff:
                continue
            next_retry = _parse_iso_datetime(metadata.get("queue_next_retry_at"))
            if next_retry is not None and next_retry > now:
                continue
            datasource_uuid = str(metadata.get("datasource_uuid") or "")
            datasource = (
                DataSource.objects.filter(uuid=datasource_uuid).first()
                if datasource_uuid
                else None
            )
            if datasource is None or datasource.status == DataSource.Status.DISABLED:
                _fail_queued_datasource_task(
                    task,
                    (
                        "DATASOURCE_NOT_FOUND"
                        if datasource is None
                        else "DATASOURCE_DISABLED"
                    ),
                )
                continue
            if not _requeue_datasource_task(task):
                continue
            attempts = int(metadata.get("queue_retry_attempts") or 0) + 1
            backoff = DATASOURCE_QUEUE_BACKOFF_SECONDS[
                min(attempts - 1, len(DATASOURCE_QUEUE_BACKOFF_SECONDS) - 1)
            ]
            metadata["queue_heartbeat_at"] = now.isoformat()
            metadata["queue_retry_attempts"] = attempts
            metadata["queue_next_retry_at"] = (
                now + timedelta(seconds=backoff)
            ).isoformat()
            task.metadata = metadata
            task.save(update_fields=["metadata"])
            requeued += 1
    return requeued


def _stale_queued_datasource_task_ids(now):
    """Return queued tasks that have passed their queue deadline."""

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    cutoff = now - timedelta(seconds=DATASOURCE_QUEUE_TIMEOUT_SECONDS)
    stale_ids = []
    queued = TaskExecution.objects.filter(
        module__in=DATASOURCE_OPERATION_MODULES,
        status=TaskStatus.PENDING,
        created_at__lt=cutoff,
    ).filter(
        Q(metadata__admission_state=DATASOURCE_QUEUED)
        | Q(metadata__queue_state="QUEUED")
        | Q(metadata__celery_task_id__isnull=False, metadata__admission_state__isnull=True,
            metadata__queue_state__isnull=True)
        | Q(module="lens_datasource_upload", metadata__chunked_session__isnull=True,
            metadata__admission_state__isnull=True, metadata__queue_state__isnull=True)
        | Q(metadata__chunked_session=True, metadata__upload_dispatch_pending=True)
        | Q(metadata__chunked_session=True, metadata__upload_enqueued=True,
            metadata__admission_state__isnull=True, metadata__queue_state__isnull=True)
    ).only("pk", "created_at", "metadata")
    for task in queued:
        metadata = task.metadata or {}
        queued_at = _datasource_queue_started_at(task, metadata)
        if queued_at is not None and queued_at <= cutoff:
            stale_ids.append(task.pk)
    return stale_ids


def _fail_queued_datasource_task(task, error):
    """Close a queued task whose datasource can no longer run it."""

    from agentcore_task.constants import TaskStatus

    metadata = dict(task.metadata or {})
    metadata["completion_reason"] = error
    metadata["queue_state"] = "DROPPED"
    metadata.pop(DATASOURCE_ADMISSION_STATE, None)
    if task.module == "lens_datasource_upload":
        storage_name = metadata.get("storage_name")
        if storage_name and default_storage.exists(storage_name):
            default_storage.delete(storage_name)
    now = timezone.now()
    task.status = TaskStatus.FAILURE
    task.finished_at = now
    task.error = error
    task.metadata = metadata
    task.save(update_fields=["status", "finished_at", "error", "metadata"])


def _datasource_queue_started_at(task, metadata):
    """Return when dispatch became eligible, excluding unfinished uploads."""

    queued_at = _parse_iso_datetime(metadata.get("queue_started_at"))
    if metadata.get("chunked_session"):
        if not (metadata.get("upload_dispatch_pending") or metadata.get("upload_enqueued")
                or metadata.get(DATASOURCE_ADMISSION_STATE) == DATASOURCE_QUEUED):
            return None
        return queued_at or _parse_iso_datetime(metadata.get("queue_heartbeat_at")) or task.created_at
    return queued_at or task.created_at


@transaction.atomic
def _expire_queued_datasource_task(task_id, now=None):
    """Fail an expired task while serializing against other state changes."""

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    task = TaskExecution.objects.select_for_update().filter(task_id=task_id).first()
    if task is None or task.status != TaskStatus.PENDING:
        return False
    metadata = task.metadata or {}
    if metadata.get(DATASOURCE_ADMISSION_STATE) == DATASOURCE_ADMITTED or metadata.get("queue_state") == "DISPATCHED":
        return False
    queued_at = _datasource_queue_started_at(task, metadata)
    if queued_at is None or queued_at > (now or timezone.now()) - timedelta(seconds=DATASOURCE_QUEUE_TIMEOUT_SECONDS):
        return False
    _fail_queued_datasource_task(task, "DATASOURCE_QUEUE_TIMEOUT")
    _release_datasource_capacity(task)
    release_datasource_lock(metadata.get("datasource_uuid"), token=metadata.get("lock_token") or task.task_id)
    try:
        datasource_uuid = uuid.UUID(str(metadata.get("datasource_uuid") or ""))
    except ValueError:
        datasource_uuid = None
    datasource = DataSource.objects.filter(uuid=datasource_uuid).first() if datasource_uuid else None
    if datasource and task.module == "lens_datasource":
        record = _get_or_create_source_sync_record(datasource)
        record.last_status = ScheduledTask.Status.FAILED
        record.last_error = "DATASOURCE_QUEUE_TIMEOUT"
        record.last_run_at = timezone.now()
        record.save(update_fields=["last_status", "last_error", "last_run_at"])
    elif datasource and task.module == "lens_datasource_conversion":
        datasource.last_conversion_status = TaskStatus.FAILURE
        datasource.last_conversion_at = timezone.now()
        datasource.save(update_fields=["last_conversion_status", "last_conversion_at", "updated_at"])
    return True


def _is_global_task_enabled(task_type, default=True):
    """Return whether a global periodic task is enabled."""

    record = (
        ScheduledTask.objects.filter(
            task_type=task_type,
            target_type=None,
            target_id=None,
        )
        .only("enabled")
        .first()
    )
    if record is None:
        return default
    return bool(record.enabled)


def _bind_datasource_execution_node(datasource, lensnode):
    """Persist the LensNode that stores a datasource's runtime content."""

    update_fields = []
    if datasource.lensnode_id != lensnode.id:
        datasource.lensnode = lensnode
        update_fields.append("lensnode")
    if (
        not datasource.target_path
        and datasource.source_type != DataSource.SourceType.MANAGED_WORKSPACE
    ):
        try:
            default_path = datasource_default_target_path(
                lensnode,
                datasource.uuid,
            )
        except DataSourcePathError:
            default_path = ""
        if default_path:
            datasource.target_path = default_path
            update_fields.append("target_path")
    if update_fields:
        update_fields.append("updated_at")
        datasource.save(update_fields=update_fields)


@shared_task(bind=True, name="lens.source_sync", queue="lens")
def source_sync_task(self, datasource_uuid, trigger="scheduled", task_id=None):
    """Celery entrypoint for dispatching datasource sync to a LensNode."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    from .services import cancel_datasource_sync_on_lensnode

    # Track this run under a standalone id, not the Celery task id. The
    # Celery task returns SUCCESS right after dispatching to the LensNode,
    # so a tracked id equal to the Celery id would let the periodic sync
    # mark the run complete prematurely. With a standalone id Celery reports
    # PENDING (unknown id) and the LensNode completion callback owns the
    # final status.
    new_scheduled_sync = trigger == "scheduled" and task_id is None
    task_id = task_id or uuid.uuid4().hex
    with transaction.atomic():
        datasource = DataSource.objects.select_for_update().filter(
            uuid=datasource_uuid
        ).first()
        if datasource is None:
            return 0
        if datasource.source_type in (
            DataSource.SourceType.MANAGED_WORKSPACE,
            DataSource.SourceType.UPLOAD,
        ):
            return 0
        if new_scheduled_sync and (datasource.sync_policy or {}).get("mode") == "manual":
            return 0
        record = _get_or_create_source_sync_record(datasource)
        if datasource.status == DataSource.Status.DISABLED:
            if record.enabled:
                record.enabled = False
                record.save(update_fields=["enabled"])
            return 0
        failure_retry_attempts = 0
        if trigger == "scheduled":
            previous_task = TaskExecution.objects.filter(
                module="lens_datasource",
                metadata__datasource_uuid=str(datasource.uuid),
            ).exclude(task_id=task_id).order_by("-created_at").first()
            previous_failure = (
                previous_task
                if previous_task
                and previous_task.status
                in [TaskStatus.FAILURE, "failed", "failure"]
                else None
            )
            retry_at = _parse_iso_datetime(
                (previous_failure.metadata or {}).get("failure_next_retry_at")
                if previous_failure
                else None
            )
            if retry_at and retry_at > timezone.now():
                return 0
            if previous_failure:
                try:
                    failure_retry_attempts = int(
                        (previous_failure.metadata or {}).get(
                            "failure_retry_attempts"
                        )
                        or 0
                    )
                except (TypeError, ValueError):
                    failure_retry_attempts = 0

        queue_metadata = {"failure_retry_attempts": failure_retry_attempts}
        if new_scheduled_sync:
            published_at = (self.request.headers or {}).get("sourcelens_queue_started_at")
            if _parse_iso_datetime(published_at) is not None:
                queue_metadata["queue_started_at"] = published_at
        task_execution = register_datasource_sync_task(
            datasource,
            task_id,
            trigger,
            metadata=queue_metadata,
        )
        if task_execution.task_id != task_id:
            return 0
        if task_execution.status in TaskStatus.get_completed_statuses():
            return 0
        if task_execution.status == DATASOURCE_CANCELLING_STATUS:
            return 0
        if _expire_queued_datasource_task(task_id):
            return 0
        now = timezone.now()
        record.last_status = ScheduledTask.Status.RUNNING
        record.last_error = ""
        record.last_run_at = now
        record.save(update_fields=["last_status", "last_error", "last_run_at"])
        TaskTracker.update_task_status(
            task_id,
            TaskStatus.PENDING,
            metadata={
                "queue_state": "QUEUED",
                "execution_class": "exclusive",
            },
        )
        _append_datasource_task_step(
            task_id,
            "prepare",
            "queued",
            "Datasource sync submitted to the LensNode queue.",
            task_status=TaskStatus.PENDING,
        )
        try:
            lock_key = f"lens:datasource-sync:{datasource.uuid}"
            if cache.get(lock_key) != task_id:
                acquire_datasource_lock(
                    datasource.uuid,
                    token=task_id,
                    ttl_s=get_datasource_sync_timeout_s(),
                )
            execution_node = resolve_datasource_lensnode(datasource)
            _bind_datasource_execution_node(datasource, execution_node)
            if not (task_execution.metadata or {}).get("lensnode_uuid"):
                TaskTracker.update_task_status(
                    task_id,
                    TaskStatus.PENDING,
                    metadata={"lensnode_uuid": str(execution_node.uuid)},
                )
            if not _datasource_capacity_available(execution_node, task_id):
                if not _queue_datasource_task(
                    task_id,
                    "Waiting for LensNode datasource sync capacity.",
                ):
                    release_datasource_lock(datasource.uuid, token=task_id)
                    return 0
                _append_datasource_task_step(
                    task_id,
                    "admission",
                    "queued",
                    "Waiting for LensNode datasource sync capacity.",
                    task_status=TaskStatus.PENDING,
                )
                _refresh_datasource_lock(
                    datasource.uuid,
                    task_id,
                    get_datasource_sync_timeout_s(),
                )
                return 0
            if _expire_queued_datasource_task(task_id):
                return 0
            _mark_datasource_task_dispatched(task_id)
        except SourceSyncBusy as exc:
            record.last_error = str(exc)
            record.last_run_at = timezone.now()
            record.save(update_fields=["last_error", "last_run_at"])
            TaskTracker.update_task_status(
                task_id,
                TaskStatus.REVOKED,
                error=str(exc),
                metadata=_datasource_step_metadata(
                    task_id,
                    "lock",
                    "skipped",
                    str(exc),
                ),
            )
            return 0
        TaskTracker.update_task_status(
            task_id,
            TaskStatus.PENDING,
            metadata={"lock_token": task_id},
        )
        _append_datasource_task_step(
            task_id,
            "dispatch",
            "running",
            "Dispatching datasource sync to LensNode.",
        )

    try:
        request_id = dispatch_datasource_sync_async(
            datasource,
            task_id=task_id,
            trigger=trigger,
            lensnode=execution_node,
        )
        with transaction.atomic():
            task_execution = TaskExecution.objects.select_for_update().get(
                task_id=task_id
            )
            cancelling = task_execution.status == DATASOURCE_CANCELLING_STATUS
            TaskTracker.update_task_status(
                task_id,
                task_execution.status if cancelling else TaskStatus.PENDING,
                metadata={
                    "completion_source": "lensnode_callback",
                    "datasource_sync_request_id": request_id,
                    "lock_token": task_id,
                    "queue_state": "DISPATCHED",
                    "lensnode_uuid": str(execution_node.uuid),
                    "lensnode_name": execution_node.name,
                    "lensnode_connection_id": execution_node.connection_id,
                    DATASOURCE_ADMISSION_STATE: DATASOURCE_ADMITTED,
                    "execution_class": "exclusive",
                },
            )
        if cancelling:
            cancel_datasource_sync_on_lensnode(
                execution_node,
                task_id,
            )
    except Exception as exc:
        _release_datasource_capacity(
            TaskExecution.objects.get(task_id=task_id)
        )
        release_datasource_lock(datasource.uuid, token=task_id)
        datasource.last_error = str(exc)
        datasource.save(update_fields=["last_error", "updated_at"])
        record.last_status = ScheduledTask.Status.FAILED
        record.last_error = str(exc)
        record.last_run_at = timezone.now()
        record.save(update_fields=["last_status", "last_error", "last_run_at"])
        TaskTracker.update_task_status(
            task_id,
            TaskStatus.FAILURE,
            error=str(exc),
            metadata=_datasource_step_metadata(
                task_id,
                "failed",
                "failed",
                str(exc),
            ),
        )
        raise

    return 0


@shared_task(bind=True, name="lens.datasource_conversion", queue="lens")
def datasource_conversion_task(
    self,
    datasource_uuid,
    conversion,
    force=False,
    task_id=None,
):
    """Dispatch managed workspace conversion to its LensNode."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    del self
    task_id = task_id or uuid.uuid4().hex
    datasource = DataSource.objects.select_related("lensnode").get(uuid=datasource_uuid)
    if datasource.source_type not in (
        DataSource.SourceType.MANAGED_WORKSPACE,
        DataSource.SourceType.UPLOAD,
    ):
        return 0
    task_execution = register_datasource_conversion_task(
        datasource,
        task_id,
        conversion,
        force=force,
    )
    try:
        return _dispatch_datasource_conversion_task(datasource, task_execution.pk, task_id, conversion, force)
    except Exception:
        release_datasource_lock(datasource.uuid, token=task_id)
        with transaction.atomic():
            task_execution = TaskExecution.objects.select_for_update().get(pk=task_execution.pk)
            if task_execution.status not in TaskStatus.get_completed_statuses():
                datasource.last_conversion_status = TaskStatus.FAILURE
                datasource.last_conversion_at = timezone.now()
                datasource.save(update_fields=["last_conversion_status", "last_conversion_at", "updated_at"])
                TaskTracker.update_task_status(
                    task_id,
                    TaskStatus.FAILURE,
                    error="DATASOURCE_CONVERSION_FAILED",
                    metadata=_datasource_step_metadata(task_id, "failed", "failed", "DATASOURCE_CONVERSION_FAILED"),
                )
        raise


@transaction.atomic
def _dispatch_datasource_conversion_task(datasource, task_pk, task_id, conversion, force):
    """Serialize dispatch with cancellation; let failure recording survive rollback."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    task_execution = TaskExecution.objects.select_for_update().get(pk=task_pk)
    if task_execution.status in TaskStatus.get_completed_statuses():
        return 0
    if _expire_queued_datasource_task(task_id):
        return 0
    if task_execution.status == DATASOURCE_CANCELLING_STATUS:
        return 0
    if datasource.lensnode is None:
        TaskTracker.update_task_status(
            task_id,
            TaskStatus.FAILURE,
            error="LENSNODE_REQUIRED",
        )
        datasource.last_conversion_status = TaskStatus.FAILURE
        datasource.last_conversion_at = timezone.now()
        datasource.save(
            update_fields=[
                "last_conversion_status",
                "last_conversion_at",
                "updated_at",
            ]
        )
        return 0
    if datasource.status == DataSource.Status.DISABLED:
        TaskTracker.update_task_status(
            task_id,
            TaskStatus.REVOKED,
            error="DATASOURCE_DISABLED",
        )
        datasource.last_conversion_status = TaskStatus.REVOKED
        datasource.last_conversion_at = timezone.now()
        datasource.save(
            update_fields=[
                "last_conversion_status",
                "last_conversion_at",
                "updated_at",
            ]
        )
        return 0

    dispatch_metadata = {
        "lensnode_connection_id": datasource.lensnode.connection_id,
        "queue_state": "QUEUED",
        "execution_class": "exclusive",
    }
    TaskTracker.update_task_status(
        task_id,
        TaskStatus.PENDING,
        metadata=dispatch_metadata,
    )
    datasource.last_conversion_status = TaskStatus.PENDING
    datasource.save(update_fields=["last_conversion_status", "updated_at"])
    _append_datasource_task_step(
        task_id,
        "prepare",
        "queued",
        "Managed workspace conversion submitted to the LensNode queue.",
        task_status=TaskStatus.PENDING,
    )
    try:
        lock_key = f"lens:datasource-sync:{datasource.uuid}"
        if cache.get(lock_key) != task_id:
            acquire_datasource_lock(
                datasource.uuid,
                token=task_id,
                ttl_s=get_datasource_sync_timeout_s(),
            )
        if not _datasource_capacity_available(datasource.lensnode, task_id):
            if not _queue_datasource_task(
                task_id,
                "Waiting for LensNode datasource sync capacity.",
            ):
                release_datasource_lock(datasource.uuid, token=task_id)
                return 0
            _append_datasource_task_step(
                task_id,
                "admission",
                "queued",
                "Waiting for LensNode datasource sync capacity.",
                task_status=TaskStatus.PENDING,
            )
            _refresh_datasource_lock(
                datasource.uuid,
                task_id,
                get_datasource_sync_timeout_s(),
            )
            return 0
        if _expire_queued_datasource_task(task_id):
            return 0
        _mark_datasource_task_dispatched(task_id)
        _append_datasource_task_step(
            task_id,
            "dispatch",
            "running",
            "Dispatching managed workspace conversion to LensNode.",
        )
        request_id = dispatch_datasource_conversion_async(
            datasource,
            task_id=task_id,
            conversion=conversion,
            force=force,
        )
        from agentcore_task.adapters.django.models import TaskExecution

        with transaction.atomic():
            task_execution = TaskExecution.objects.select_for_update().get(
                task_id=task_id
            )
            terminal_status = task_execution.status
            if terminal_status not in TaskStatus.get_completed_statuses():
                terminal_status = ""
            if not terminal_status:
                TaskTracker.update_task_status(
                    task_id,
                    TaskStatus.PENDING,
                    metadata={
                        "completion_source": "lensnode_callback",
                        "datasource_conversion_request_id": request_id,
                        "lock_token": task_id,
                    },
                )
        if terminal_status:
            release_datasource_lock(datasource.uuid, token=task_id)
            if terminal_status == TaskStatus.REVOKED:
                from .services import cancel_datasource_conversion_on_lensnode

                cancel_datasource_conversion_on_lensnode(
                    datasource.lensnode,
                    task_id,
                )
            return 0
    except SourceSyncBusy as exc:
        datasource.last_conversion_status = TaskStatus.PENDING
        datasource.last_conversion_at = timezone.now()
        datasource.save(
            update_fields=[
                "last_conversion_status",
                "last_conversion_at",
                "updated_at",
            ]
        )
        TaskTracker.update_task_status(
            task_id,
            TaskStatus.PENDING,
            error=str(exc),
            metadata=_datasource_step_metadata(
                task_id,
                "lock",
                "queued",
                str(exc),
            ),
        )
        if not _queue_datasource_task(task_id, str(exc)):
            release_datasource_lock(datasource.uuid, token=task_id)
        return 0
    return 0


def _delete_upload_storage(metadata):
    """Delete the stored file backing a terminal upload task.

    Best-effort: a storage hiccup must not abort the terminal callback and
    leave the task stuck in an active status.
    """

    storage_name = str((metadata or {}).get("storage_name") or "")
    if not storage_name:
        return
    try:
        if default_storage.exists(storage_name):
            default_storage.delete(storage_name)
    except Exception:
        logger.exception(
            "Failed to delete stored upload file %s", storage_name
        )


def _upload_storage_sha256(storage_name):
    """Return the SHA-256 digest for a stored upload file."""

    digest = hashlib.sha256()
    with default_storage.open(storage_name, "rb") as handle:
        for piece in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(piece)
    return digest.hexdigest()


def _upload_task_is_terminal(task_id):
    """Return whether an upload task already reached a terminal status."""

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    status = (
        TaskExecution.objects.filter(task_id=task_id)
        .values_list("status", flat=True)
        .first()
    )
    return status in TaskStatus.get_completed_statuses()


def _update_upload_task_metadata(task_id, metadata, status=None):
    """Merge upload metadata only while the task is still active.

    A LensNode reports completion before the sender finishes reading the
    resume offset (a duplicate completes instantly), so an unconditional
    ``STARTED`` write would downgrade a completed task back to "uploading"
    and leave it stuck there. The conditional update never touches a task
    that the terminal callback already finished.
    """

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    task = TaskExecution.objects.filter(task_id=task_id).first()
    if task is None or task.status in TaskStatus.get_completed_statuses():
        return False
    merged = dict(task.metadata or {})
    merged.update(metadata)
    updates = {"metadata": merged}
    if status is not None and status != task.status:
        updates["status"] = status
        if status == TaskStatus.STARTED and task.started_at is None:
            updates["started_at"] = timezone.now()
    return (
        TaskExecution.objects.filter(
            task_id=task_id,
            status__in=_datasource_active_statuses(TaskStatus),
        ).update(**updates)
        > 0
    )


def _wait_datasource_upload_ready(task_id, timeout_s):
    """Wait for the LensNode's resume offset for one upload."""

    key = datasource_upload_ready_key(task_id)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        value = cache.get(key)
        if value is not None:
            cache.delete(key)
            return value if isinstance(value, dict) else {}
        time.sleep(DATASOURCE_RESULT_POLL_S)
    return None


def _wait_datasource_upload_ack(task_id, target_offset, timeout_s):
    """Wait until the LensNode acknowledges ``target_offset`` bytes."""

    key = datasource_upload_ack_key(task_id)
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        value = cache.get(key)
        if value is not None:
            try:
                current = int(value)
            except (TypeError, ValueError):
                current = 0
            if current >= target_offset:
                return current
        time.sleep(DATASOURCE_RESULT_POLL_S)
    return None


def _stream_datasource_upload(
    execution_node,
    task_id,
    storage_name,
    offset,
    total_bytes,
    deadline,
    progress,
):
    """Stream acknowledged chunks from the stored file to the LensNode.

    Returns ``"sent"`` once every byte is acknowledged, ``"interrupted"``
    when the channel dropped (the caller re-begins to resume), ``"terminal"``
    when the task was already completed by a LensNode callback, or
    ``"timeout"`` when the overall deadline was reached.
    """

    chunk_size = DATASOURCE_UPLOAD_CHUNK_BYTES
    ack_timeout = 8
    if offset < 0:
        offset = 0
    last_reported = -1
    with default_storage.open(storage_name, "rb") as stream:
        while offset < total_bytes:
            if _upload_task_is_terminal(task_id):
                return "terminal"
            if time.monotonic() >= deadline:
                return "timeout"
            stream.seek(offset)
            sent = offset
            for _ in range(DATASOURCE_UPLOAD_CHUNK_WINDOW):
                if sent >= total_bytes:
                    break
                data = stream.read(min(chunk_size, total_bytes - sent))
                if not data:
                    break
                try:
                    send_datasource_upload_chunk(
                        execution_node,
                        task_id,
                        sent,
                        data,
                    )
                except DataSourceDispatchError:
                    return "interrupted"
                sent += len(data)
            acked = _wait_datasource_upload_ack(task_id, sent, ack_timeout)
            if acked is None:
                return "interrupted"
            offset = acked
            megabyte = offset // (1024 * 1024)
            if megabyte != last_reported:
                last_reported = megabyte
                progress(offset, total_bytes)
    return "sent"


def _format_byte_size(num_bytes):
    """Format a byte count with an adaptive unit."""

    value = float(max(0, int(num_bytes)))
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024:
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def _format_duration(seconds):
    """Format a duration as a compact human string."""

    total = max(0, int(round(seconds)))
    if total < 60:
        return f"{total}s"
    minutes, secs = divmod(total, 60)
    if minutes < 60:
        return f"{minutes}m {secs}s" if secs else f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m" if minutes else f"{hours}h"


def _begin_datasource_upload_transfer(
    datasource,
    task_id,
    filename,
    total_bytes,
    sha256,
    upload_version,
    deadline,
):
    """Dispatch a begin frame and read back the node's resume offset."""

    while time.monotonic() < deadline:
        dispatch_datasource_upload_begin(
            datasource,
            task_id,
            filename,
            total_bytes,
            sha256,
            upload_version=upload_version,
        )
        ready = _wait_datasource_upload_ready(task_id, 20)
        if ready is None:
            time.sleep(2)
            continue
        return ready
    return None


@shared_task(bind=True, name="lens.datasource_upload", queue="lens")
def datasource_upload_task(
    self,
    datasource_uuid,
    storage_name,
    filename,
    task_id=None,
):
    """Send one stored Managed Workspace upload to its LensNode."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    task_id = task_id or self.request.id
    with transaction.atomic():
        if _expire_queued_datasource_task(task_id):
            return 0
        task = TaskExecution.objects.select_for_update().get(task_id=task_id)
        if task.status in TaskStatus.get_completed_statuses():
            _delete_upload_storage(task.metadata)
            return 0
        task_metadata = dict(task.metadata or {})
        datasource = (
            DataSource.objects.select_related("lensnode")
            .filter(uuid=datasource_uuid)
            .first()
        )
        if datasource is None:
            TaskTracker.update_task_status(
                task_id,
                TaskStatus.FAILURE,
                error="DATASOURCE_NOT_FOUND",
            )
            _delete_upload_storage(task_metadata)
            return 0
        try:
            execution_node = resolve_datasource_lensnode(datasource)
        except DataSourceDispatchError as exc:
            TaskTracker.update_task_status(
                task_id,
                TaskStatus.FAILURE,
                error=str(exc) or "LENSNODE_REQUIRED",
            )
            _delete_upload_storage(task_metadata)
            return 0
        _bind_datasource_execution_node(datasource, execution_node)
        try:
            lock_key = f"lens:datasource-sync:{datasource.uuid}"
            if cache.get(lock_key) != task_id:
                acquire_datasource_lock(
                    datasource.uuid,
                    token=task_id,
                    ttl_s=get_datasource_upload_timeout_s(),
                )
        except SourceSyncBusy as exc:
            if not _queue_datasource_task(task_id, str(exc)):
                release_datasource_lock(datasource.uuid, token=task_id)
            return 0
        if not _datasource_capacity_available(execution_node, task_id):
            if not _queue_datasource_task(
                task_id,
                "Waiting for LensNode datasource sync capacity.",
            ):
                release_datasource_lock(datasource.uuid, token=task_id)
                return 0
            _refresh_datasource_lock(
                datasource.uuid,
                task_id,
                get_datasource_upload_timeout_s(),
            )
            return 0
        if _expire_queued_datasource_task(task_id):
            return 0
        _mark_datasource_task_dispatched(task_id)

    total_bytes = int(task_metadata.get("byte_size") or 0)
    sha256 = str(task_metadata.get("sha256") or "")
    upload_version = task_metadata.get("upload_version", 1)
    if total_bytes <= 0:
        release_datasource_lock(datasource.uuid, token=task_id)
        TaskTracker.update_task_status(
            task_id,
            TaskStatus.FAILURE,
            error="DATASOURCE_UPLOAD_FILE_REQUIRED",
        )
        _delete_upload_storage(task_metadata)
        return 0
    timeout_s = get_datasource_upload_timeout_s()
    deadline = time.monotonic() + timeout_s
    transfer_metadata = {
        "lensnode_uuid": str(execution_node.uuid),
        "lensnode_name": execution_node.name,
        "lensnode_connection_id": execution_node.connection_id,
        "lock_token": task_id,
        "progress_message": "Uploading file to LensNode.",
    }
    task_metadata.update(transfer_metadata)
    if not _update_upload_task_metadata(
        task_id,
        transfer_metadata,
        status=TaskStatus.STARTED,
    ):
        return 0
    cache.delete(datasource_upload_ready_key(task_id))
    cache.delete(datasource_upload_ack_key(task_id))

    progress_sample = {"started": None, "offset": 0}

    def report_progress(offset, total):
        total = max(0, int(total))
        offset = max(0, int(offset))
        if total:
            offset = min(offset, total)
        percent = int(offset * 100 / total) if total else 0
        now = time.monotonic()
        if progress_sample["started"] is None:
            progress_sample["started"] = now
            progress_sample["offset"] = offset
        elapsed = now - progress_sample["started"]
        transferred = offset - progress_sample["offset"]
        eta = None
        if 0 < offset < total and elapsed > 0 and transferred > 0:
            eta = (total - offset) * elapsed / transferred
        message = (
            f"Uploading {_format_byte_size(offset)} of "
            f"{_format_byte_size(total)} ({percent}%"
        )
        if eta is not None:
            message += f", ~{_format_duration(eta)} left"
        update = {
            "datasource_upload_offset": offset,
            "datasource_upload_total": total,
            "progress_percent": percent,
            "progress_message": message + ")",
        }
        if eta is not None:
            update["upload_eta_seconds"] = int(round(eta))
        _update_upload_task_metadata(task_id, update)

    try:
        if not sha256:
            sha256 = _upload_storage_sha256(storage_name)
            task_metadata["sha256"] = sha256
            _update_upload_task_metadata(task_id, {"sha256": sha256})
        while time.monotonic() < deadline:
            try:
                ready = _begin_datasource_upload_transfer(
                    datasource,
                    task_id,
                    filename,
                    total_bytes,
                    sha256,
                    upload_version,
                    deadline,
                )
            except DataSourceDispatchError:
                break
            if ready is None:
                break
            if ready.get("duplicate"):
                _update_upload_task_metadata(
                    task_id,
                    {
                        "duplicate": True,
                        "duplicate_path": ready.get("duplicate_path") or "",
                        "progress_message": "Duplicate file skipped.",
                    },
                )
                return 0
            offset = int(ready.get("offset") or 0)
            outcome = _stream_datasource_upload(
                execution_node,
                task_id,
                storage_name,
                offset,
                total_bytes,
                deadline,
                report_progress,
            )
            if outcome == "sent":
                return 0
            if outcome == "terminal":
                return 0
            if outcome == "timeout":
                break
    except Exception as exc:
        release_datasource_lock(datasource.uuid, token=task_id)
        TaskTracker.update_task_status(
            task_id,
            TaskStatus.FAILURE,
            error=str(exc) or "DATASOURCE_UPLOAD_FAILED",
        )
        _delete_upload_storage(task_metadata)
        raise
    if not _queue_datasource_task(
        task_id,
        (
            "LensNode upload interrupted; resuming from the last "
            "acknowledged byte."
        ),
    ):
        release_datasource_lock(datasource.uuid, token=task_id)
        return 0
    _refresh_datasource_lock(
        datasource.uuid,
        task_id,
        get_datasource_upload_timeout_s(),
    )
    return 0


@transaction.atomic
def complete_datasource_conversion_task(
    task_id,
    result,
    connection_id=None,
    lensnode_uuid=None,
    stop_only=False,
):
    """Complete managed workspace conversion from LensNode callback."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    task = (
        TaskExecution.objects.select_for_update().filter(task_id=task_id, module="lens_datasource_conversion").first()
    )
    if task is None:
        return None
    metadata = task.metadata or {}
    if lensnode_uuid:
        if str(metadata.get("lensnode_uuid") or "") != str(lensnode_uuid):
            return None
        if not connection_id or not LensNode.objects.filter(uuid=lensnode_uuid, connection_id=connection_id).exists():
            return None
    owner_connection_id = metadata.get("lensnode_connection_id") or ""
    rebound_terminal = False
    if connection_id and owner_connection_id and owner_connection_id != connection_id:
        rebound_terminal = task.status in TaskStatus.get_completed_statuses() and bool(lensnode_uuid)
        if not rebound_terminal:
            return None
    datasource_uuid = metadata.get("datasource_uuid")
    if result.get("datasource_uuid") and str(result["datasource_uuid"]) != str(datasource_uuid):
        return None
    if result.get("task_id") and str(result["task_id"]) != str(task_id):
        return None
    if rebound_terminal and metadata.get("stop_confirmation_state") != "confirmed":
        metadata = {**metadata, "lensnode_connection_id": str(connection_id)}
        task.metadata = metadata
    stop_metadata = conversion_stop_evidence(task, result, connection_id, lensnode_uuid)
    if stop_only or task.status in TaskStatus.get_completed_statuses():
        if stop_only and not stop_metadata and metadata.get("stop_confirmation_state") != "confirmed":
            return None
        if not stop_only and result.get("conversion_summary") and "conversion_summary" not in metadata:
            stop_metadata["conversion_summary"] = result["conversion_summary"]
        if stop_metadata:
            task.metadata = {**metadata, **stop_metadata}
            task.save(update_fields=["metadata"])
        if not stop_only and datasource_uuid:
            release_datasource_lock(datasource_uuid, token=metadata.get("lock_token") or task_id)
        return task
    datasource = DataSource.objects.filter(uuid=datasource_uuid).first()
    status_value = str(result.get("status") or "failed").lower()
    status_map = {
        "success": (TaskStatus.SUCCESS, "succeeded", ""),
        "cancelled": (
            TaskStatus.REVOKED,
            "cancelled",
            "DATASOURCE_CONVERSION_CANCELLED",
        ),
        "failed": (
            TaskStatus.FAILURE,
            "failed",
            "DATASOURCE_CONVERSION_FAILED",
        ),
    }
    task_status, overall_status, default_error = status_map.get(
        status_value,
        status_map["failed"],
    )
    error = str(result.get("error") or default_error)
    completion_reason = str(result.get("completion_reason") or error or status_value)
    conversion_summary = result.get("conversion_summary") or {}
    task_result = {
        "overall_status": overall_status,
        "conversion_summary": conversion_summary,
    }
    newer_conversion_exists = TaskExecution.objects.filter(
        module="lens_datasource_conversion",
        metadata__datasource_uuid=str(datasource_uuid),
        created_at__gt=task.created_at,
    ).exists()
    if datasource is not None and not newer_conversion_exists:
        datasource.last_conversion_status = task_status
        datasource.last_conversion_at = timezone.now()
        datasource.save(
            update_fields=[
                "last_conversion_status",
                "last_conversion_at",
                "updated_at",
            ]
        )
        if task_status == TaskStatus.SUCCESS:
            record_datasource_versions(datasource)
    lock_token = metadata.get("lock_token") or task_id
    if datasource_uuid:
        release_datasource_lock(datasource_uuid, token=lock_token)
    step_status = "done" if task_status == TaskStatus.SUCCESS else "failed"
    completion_metadata = _datasource_step_metadata(
        task_id,
        "completed" if task_status == TaskStatus.SUCCESS else overall_status,
        step_status,
        (
            "Managed workspace conversion completed."
            if task_status == TaskStatus.SUCCESS
            else error
        ),
        progress_percent=100,
    )
    completion_metadata["conversion_summary"] = conversion_summary
    completion_metadata["completion_reason"] = completion_reason
    completion_metadata.update(stop_metadata)
    if not stop_metadata and metadata.get("stop_confirmation_state") != "confirmed":
        completion_metadata["stop_confirmation_state"] = "unconfirmed"
    if task_status == TaskStatus.SUCCESS:
        completion_metadata.update(
            {
                "phase": "COMPLETED",
                "overall_progress_percent": 100,
                "phase_progress": {
                    "current": 1,
                    "total": 1,
                    "unit": "steps",
                },
                "progress_counts": {
                    "total": int(conversion_summary.get("total") or 0),
                    "candidates": int(conversion_summary.get("candidates") or 0),
                    "processed": int(conversion_summary.get("total") or 0),
                    "converted": int(
                        conversion_summary.get("converted")
                        or conversion_summary.get("success")
                        or 0
                    ),
                    "failed": int(conversion_summary.get("failed") or 0),
                    "skipped": int(conversion_summary.get("skipped") or 0),
                    "unsupported": int(conversion_summary.get("unsupported") or 0),
                },
                "last_substantive_progress_at": timezone.now().isoformat(),
            }
        )
    if task_status == TaskStatus.REVOKED and not stop_metadata:
        completion_metadata["stop_confirmation_source"] = str(
            result.get("stop_confirmation_source") or "lensnode_callback"
        )
    return TaskTracker.update_task_status(
        task_id,
        task_status,
        result=task_result,
        error=error or None,
        metadata=completion_metadata,
    )


def complete_datasource_upload_task(
    task_id,
    result,
    connection_id=None,
):
    """Complete a managed workspace upload from a LensNode callback."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    task = TaskExecution.objects.filter(task_id=task_id).first()
    if task is None:
        return None
    metadata = task.metadata or {}
    datasource = DataSource.objects.filter(
        uuid=metadata.get("datasource_uuid")
    ).first()
    owner_connection_id = metadata.get("lensnode_connection_id") or ""
    if (
        connection_id
        and owner_connection_id
        and owner_connection_id != connection_id
        and task.status not in TaskStatus.get_completed_statuses()
    ):
        return task

    if task.status in TaskStatus.get_completed_statuses():
        release_datasource_lock(
            metadata.get("datasource_uuid"),
            token=metadata.get("lock_token") or task_id,
        )
        _delete_upload_storage(metadata)
        return TaskTracker.update_task_status(
            task_id,
            task.status,
            metadata={"upload_result": result},
        )

    status_value = str(result.get("status") or "failed").lower()
    status_map = {
        "success": (TaskStatus.SUCCESS, ""),
        "cancelled": (
            TaskStatus.REVOKED,
            "DATASOURCE_UPLOAD_CANCELLED",
        ),
        "failed": (TaskStatus.FAILURE, "DATASOURCE_UPLOAD_FAILED"),
    }
    task_status, default_error = status_map.get(
        status_value,
        status_map["failed"],
    )
    error = str(result.get("error") or default_error)
    release_datasource_lock(
        metadata.get("datasource_uuid"),
        token=metadata.get("lock_token") or task_id,
    )
    _delete_upload_storage(metadata)
    completion_metadata = {"upload_result": result}
    if result.get("duplicate"):
        completion_metadata["duplicate"] = True
        completion_metadata["duplicate_path"] = str(
            result.get("duplicate_path") or ""
        )
    completion_metadata["progress_message"] = (
        (
            "Duplicate file skipped."
            if result.get("duplicate")
            else "Upload completed."
        )
        if task_status == TaskStatus.SUCCESS
        else error
    )
    if task_status == TaskStatus.SUCCESS:
        completion_metadata["progress_message_code"] = (
            "datasource_upload_duplicate"
            if result.get("duplicate")
            else "datasource_upload_completed"
        )
        usage = result.get("storage_usage") or {}
        if usage and datasource is not None:
            datasource.storage_usage = usage
            datasource.save(update_fields=["storage_usage", "updated_at"])
            item = (
                datasource.items.filter(status="active")
                .order_by("uuid")
                .first()
            )
            if item is not None:
                item.storage_usage = usage
                item.save(update_fields=["storage_usage", "updated_at"])
    return TaskTracker.update_task_status(
        task_id,
        task_status,
        result=result,
        error=error or None,
        metadata=completion_metadata,
    )


def _dispatch_upload_task(task_id, datasource_uuid, storage_name, filename):
    """Serialize publishing of a completed upload across dispatchers."""

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    with transaction.atomic():
        task = TaskExecution.objects.select_for_update().filter(
            task_id=task_id,
            module="lens_datasource_upload",
            status=TaskStatus.PENDING,
            metadata__chunked_session=True,
        ).first()
        if task is None:
            return False
        metadata = dict(task.metadata or {})
        if metadata.get("upload_enqueued"):
            return False
        if not metadata.get("upload_dispatch_pending"):
            return False
        if _expire_queued_datasource_task(task_id):
            return False
        datasource_upload_task.apply_async(
            args=[datasource_uuid, storage_name, filename],
            task_id=task_id,
            retry=False,
        )
        metadata["upload_dispatch_pending"] = False
        metadata["upload_enqueued"] = True
        task.metadata = metadata
        task.save(update_fields=["metadata"])
    return True


def _dispatch_pending_uploads():
    """Publish completed uploads from their durable pending records."""

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    pending = TaskExecution.objects.filter(
        module="lens_datasource_upload",
        status=TaskStatus.PENDING,
        metadata__chunked_session=True,
        metadata__upload_dispatch_pending=True,
    )
    dispatched = 0
    for task in pending:
        metadata = dict(task.metadata or {})
        storage_name = str(metadata.get("storage_name") or "")
        filename = str(metadata.get("filename") or "")
        datasource_uuid = str(metadata.get("datasource_uuid") or "")
        if not storage_name or not filename or not datasource_uuid:
            continue
        try:
            if _dispatch_upload_task(
                task.task_id,
                datasource_uuid,
                storage_name,
                filename,
            ):
                dispatched += 1
        except Exception:
            logger.exception(
                "Failed to dispatch pending upload task %s", task.task_id
            )
    return dispatched


@shared_task(name="lens.dispatch_pending_uploads", queue="lens")
def dispatch_pending_uploads():
    """Publish completed uploads independently of HTTP request deadlines."""

    return _dispatch_pending_uploads()


@shared_task(name="lens.cleanup_abandoned_uploads", queue="lens")
def cleanup_abandoned_upload_tasks():
    """Discard chunked upload sessions that were never completed.

    A browser crash or a dropped connection can leave a pending session
    with a partial file on storage. Only sessions still PENDING, older
    than the retention window, and never handed to the transfer worker
    are reclaimed; enqueued tasks are left for the Celery worker.
    """

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    setting = GlobalSetting.objects.filter(
        key="lens.datasource_upload.session_ttl_seconds"
    ).first()
    try:
        ttl = max(int(setting.value), 3600)
    except (AttributeError, TypeError, ValueError):
        ttl = 24 * 3600
    cutoff = timezone.now() - timedelta(seconds=ttl)
    candidates = TaskExecution.objects.filter(
        module="lens_datasource_upload",
        status=TaskStatus.PENDING,
        created_at__lt=cutoff,
    )
    cleaned = 0
    for candidate in candidates:
        with transaction.atomic():
            task = TaskExecution.objects.select_for_update().filter(
                pk=candidate.pk,
                status=TaskStatus.PENDING,
            ).first()
            if task is None:
                continue
            metadata = dict(task.metadata or {})
            if (
                metadata.get("upload_enqueued")
                or metadata.get("upload_dispatch_pending")
                or not metadata.get("chunked_session")
            ):
                continue
            if metadata.get("storage_name"):
                _delete_upload_storage(metadata)
            TaskTracker.update_task_status(
                task.task_id,
                TaskStatus.REVOKED,
                error="DATASOURCE_UPLOAD_ABANDONED",
                metadata={"progress_message": "DATASOURCE_UPLOAD_ABANDONED"},
            )
            cleaned += 1
    return cleaned


def resolve_datasource_conversion_task_id(request_id, content):
    """Resolve a managed workspace conversion task from callback data."""

    task_id = content.get("task_id") or ""
    if task_id:
        if request_id:
            expected_task_id = cache.get(f"lens:datasource_conversion_request:{request_id}")
            if expected_task_id and str(expected_task_id) != str(task_id):
                return ""
            from agentcore_task.adapters.django.models import TaskExecution

            owner = TaskExecution.objects.filter(
                module="lens_datasource_conversion", metadata__datasource_conversion_request_id=request_id
            ).first()
            if owner is not None and owner.task_id != task_id:
                return ""
        return task_id
    cached_task_id = cache.get(f"lens:datasource_conversion_request:{request_id}")
    if cached_task_id:
        return cached_task_id

    from agentcore_task.adapters.django.models import TaskExecution

    task = TaskExecution.objects.filter(
        module="lens_datasource_conversion",
        metadata__datasource_conversion_request_id=request_id,
    ).first()
    return task.task_id if task else ""


def resolve_datasource_upload_task_id(request_id, content):
    """Resolve an upload task from a LensNode callback."""

    task_id = content.get("task_id") or ""
    if task_id:
        return task_id
    cached_task_id = cache.get(f"lens:datasource_upload_request:{request_id}")
    if cached_task_id:
        return cached_task_id
    from agentcore_task.adapters.django.models import TaskExecution

    task = TaskExecution.objects.filter(
        module="lens_datasource_upload",
        metadata__datasource_upload_request_id=request_id,
    ).first()
    return task.task_id if task else ""


def complete_datasource_sync_task(task_id, result):
    """Complete a datasource sync after LensNode reports final status."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    task = TaskExecution.objects.filter(task_id=task_id).first()
    if task is None:
        return None
    metadata = task.metadata or {}
    datasource_uuid = metadata.get("datasource_uuid")
    datasource = DataSource.objects.filter(uuid=datasource_uuid).first()
    record = None
    if datasource is not None:
        record = _get_or_create_source_sync_record(datasource)

    status_value = str(result.get("status") or "failed").lower()
    success = status_value == "success"
    cancelled = status_value == "cancelled"
    error = result.get("error")
    if not error and result.get("failed_repositories"):
        error = "; ".join(
            str(item.get("error") or "LENS_SOURCE_SYNC_FAILED")
            for item in result["failed_repositories"]
        )
    if not error:
        error = (
            "DATASOURCE_SYNC_CANCELLED"
            if cancelled
            else "LENS_SOURCE_SYNC_FAILED"
        )
    changed = result.get("changed")
    if changed is None:
        changed = result.get("synced")
    metrics = {
        "synced": int(result.get("synced") or 0),
        "files": int(result.get("files") or 0),
        "folders": int(result.get("folders") or 0),
        "failed": int(result.get("failed") or 0),
        "scanned": int(result.get("scanned") or 0),
        "changed": int(changed or 0),
        "skipped": int(result.get("skipped") or 0),
        "deleted": int(result.get("deleted") or 0),
        "documents": int(result.get("documents") or 0),
        "by_extension": result.get("by_extension") or {},
        "by_type": result.get("by_type") or {},
        "details": result.get("details") or {},
        "details_truncated": result.get("details_truncated") or {},
        "repository_summaries": result.get("repository_summaries") or [],
        "failed_repositories": result.get("failed_repositories") or [],
        "partial_success": bool(result.get("partial_success")),
        "storage_usage": result.get("storage_usage") or {},
        "target_path": result.get("target_path")
        or (datasource.target_path if datasource else ""),
    }
    conversion_summary = result.get("conversion_summary") or {}
    warnings = list(result.get("warnings") or [])
    if result.get("partial_success"):
        warnings.append("DATASOURCE_SYNC_PARTIAL_SUCCESS")
    warnings.extend(conversion_summary.get("warnings") or [])
    if conversion_summary.get("failed"):
        warnings.append("CONVERSION_PARTIAL_FAILED")
    if warnings:
        metrics["warnings"] = list(dict.fromkeys(warnings))
    result_metrics = {
        key: value
        for key, value in metrics.items()
        if key not in {"details", "details_truncated"}
    }
    if task.status in TaskStatus.get_completed_statuses():
        summary_update = {"sync_summary": metrics}
        if conversion_summary:
            summary_update["conversion_summary"] = conversion_summary
        if warnings:
            summary_update["warnings"] = list(dict.fromkeys(warnings))
        if success and not task.result:
            return TaskTracker.update_task_status(
                task_id,
                task.status,
                result=result_metrics,
                metadata=summary_update,
            )
        return TaskTracker.update_task_status(
            task_id,
            task.status,
            metadata=summary_update,
        )

    if datasource is not None:
        if success:
            usage = metrics.get("storage_usage") or {}
            update_fields = ["last_error", "last_synced_at", "updated_at"]
            if usage:
                item = (
                    datasource.items.filter(status="active")
                    .order_by("uuid")
                    .first()
                )
                if item is not None:
                    item.storage_usage = usage
                    item.save(update_fields=["storage_usage", "updated_at"])
                datasource.storage_usage = usage
                update_fields.append("storage_usage")
            datasource.last_error = ""
            datasource.last_synced_at = timezone.now()
            datasource.save(update_fields=update_fields)
        elif not cancelled:
            datasource.last_error = error
            datasource.save(update_fields=["last_error", "updated_at"])

    if record is not None:
        record.last_status = (
            ScheduledTask.Status.SUCCESS if success else ScheduledTask.Status.FAILED
        )
        record.last_error = "" if success or cancelled else error
        record.last_run_at = timezone.now()
        record.last_metrics = result_metrics if success else {}
        record.save(
            update_fields=[
                "last_status",
                "last_error",
                "last_run_at",
                "last_metrics",
            ]
        )

    lock_token = metadata.get("lock_token")
    if datasource_uuid and lock_token:
        release_datasource_lock(
            datasource_uuid,
            token=lock_token,
        )

    if success:
        completion_metadata = _datasource_step_metadata(
            task_id,
            "completed",
            "done",
            "Datasource sync completed.",
            progress_percent=100,
        )
        completion_metadata["sync_summary"] = metrics
        if conversion_summary:
            completion_metadata["conversion_summary"] = conversion_summary
        if warnings:
            completion_metadata["warnings"] = list(dict.fromkeys(warnings))
        return TaskTracker.update_task_status(
            task_id,
            TaskStatus.SUCCESS,
            result=result_metrics,
            metadata=completion_metadata,
        )

    if cancelled:
        return TaskTracker.update_task_status(
            task_id,
            TaskStatus.REVOKED,
            error=error,
            metadata={
                **_datasource_step_metadata(
                    task_id,
                    "cancelled",
                    "failed",
                    error,
                ),
                "completion_reason": str(result.get("completion_reason") or error),
                "stop_confirmation_source": str(
                    result.get("stop_confirmation_source") or "lensnode_callback"
                ),
            },
        )

    failure_attempts = int(metadata.get("failure_retry_attempts") or 0) + 1
    failure_backoff = DATASOURCE_FAILURE_BACKOFF_SECONDS[
        min(failure_attempts - 1, len(DATASOURCE_FAILURE_BACKOFF_SECONDS) - 1)
    ]
    failure_metadata = _datasource_step_metadata(
        task_id,
        "failed",
        "failed",
        error,
    )
    failure_metadata.update(
        {
            "failure_retry_attempts": failure_attempts,
            "failure_next_retry_at": (
                timezone.now() + timedelta(seconds=failure_backoff)
            ).isoformat(),
        }
    )
    return TaskTracker.update_task_status(
        task_id,
        TaskStatus.FAILURE,
        error=error,
        metadata=failure_metadata,
    )


def resolve_datasource_sync_task_id(request_id, content):
    """Resolve a datasource sync task id from callback content."""

    task_id = content.get("task_id") or ""
    if task_id:
        return task_id

    cached_task_id = cache.get(f"lens:datasource_sync_request:{request_id}")
    if cached_task_id:
        return cached_task_id

    from agentcore_task.adapters.django.models import TaskExecution

    task = TaskExecution.objects.filter(
        module="lens_datasource",
        metadata__datasource_sync_request_id=request_id,
    ).first()
    return task.task_id if task else ""


def acquire_datasource_lock(datasource_uuid, token, ttl_s=600):
    """Acquire an expiring sync lock for one datasource."""

    key = f"lens:datasource-sync:{datasource_uuid}"
    acquired = cache.add(key, token, timeout=ttl_s)
    if not acquired and _release_orphaned_datasource_lock(datasource_uuid):
        acquired = cache.add(key, token, timeout=ttl_s)
    if not acquired:
        raise SourceSyncBusy("LENS_SOURCE_SYNC_BUSY")
    return token


def _release_orphaned_datasource_lock(datasource_uuid):
    """Release a datasource lock that no running task still owns."""

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    key = f"lens:datasource-sync:{datasource_uuid}"
    lock_token = cache.get(key)
    if not lock_token:
        return True

    running_statuses = _datasource_active_statuses(TaskStatus)
    owner_exists = TaskExecution.objects.filter(
        module__in=DATASOURCE_OPERATION_MODULES,
        status__in=running_statuses,
        metadata__datasource_uuid=str(datasource_uuid),
        metadata__lock_token=lock_token,
    ).exists()
    if owner_exists:
        return False

    return release_datasource_lock(datasource_uuid, token=lock_token)


def release_datasource_lock(datasource_uuid, token=None):
    """Release a datasource sync lock when ownership is known."""

    released = False
    if datasource_uuid:
        key = f"lens:datasource-sync:{datasource_uuid}"
        if token is None or cache.get(key) == token:
            cache.delete(key)
            released = True
    if token is not None:
        from agentcore_task.adapters.django.models import TaskExecution

        task = TaskExecution.objects.filter(task_id=token).first()
        if task is not None:
            released = _release_datasource_capacity(task) or released
    return released


def reconcile_orphaned_datasource_conversions(
    lensnode_uuid,
    connection_id,
    active_operations,
):
    """Rebind datasource work after a LensNode reconnect.

    A missing active_operations report identifies a pre-protocol LensNode.
    Preserve its reconnect behavior by rebinding its active work; an empty
    report from a capable LensNode means the work is unreported instead.
    """

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    active_statuses = _datasource_active_statuses(TaskStatus)
    tasks = TaskExecution.objects.filter(
        module__in=DATASOURCE_OPERATION_MODULES,
        metadata__lensnode_uuid=str(lensnode_uuid),
    ).filter(Q(status__in=active_statuses) | Q(module="lens_datasource_conversion", status=TaskStatus.REVOKED))
    legacy_node = active_operations is None
    operations = {
        str(item.get("task_id")): item
        for item in (active_operations or [])
        if isinstance(item, dict) and item.get("task_id")
    }
    rebound_count = 0
    for task in tasks:
        metadata = dict(task.metadata or {})
        if task.module == "lens_datasource_conversion" and task.status == TaskStatus.REVOKED:
            _retry_conversion_stop(task.pk, connection_id=connection_id)
            continue
        # A task already bound to this connection needs no rebinding. Do this
        # in Python rather than an ``.exclude`` filter: a JSON key that is
        # absent (older tasks that never recorded a connection id) is dropped
        # by that filter, which would strand exactly the orphans we must heal.
        if metadata.get("lensnode_connection_id") == str(connection_id):
            continue
        operation = operations.get(task.task_id)
        expected_operation = (
            "sync"
            if task.module == "lens_datasource"
            else ("upload" if task.module == "lens_datasource_upload" else "conversion")
        )
        if metadata.get(DATASOURCE_ADMISSION_STATE) == DATASOURCE_QUEUED:
            metadata["lensnode_connection_id"] = str(connection_id)
            metadata["reconnected_at"] = timezone.now().isoformat()
            metadata.pop("datasource_orphan_confirmation_connection_id", None)
            task.metadata = metadata
            task.save(update_fields=["metadata"])
            continue
        if legacy_node or (
            operation
            and str(operation.get("datasource_uuid"))
            == str(metadata.get("datasource_uuid"))
            and operation.get("operation") == expected_operation
        ):
            metadata["lensnode_connection_id"] = str(connection_id)
            metadata["reconnected_at"] = timezone.now().isoformat()
            if operation:
                metadata["last_lensnode_operation"] = operation
            metadata.pop("datasource_orphan_confirmation_connection_id", None)
            task.metadata = metadata
            task.save(update_fields=["metadata"])
            rebound_count += 1
            continue
        if metadata.get("lensnode_connection_id") != str(connection_id):
            # The operation may have completed while the socket was down. Its
            # buffered terminal frame is sent after hello, so let the new
            # connection deliver it during the confirmation window.
            metadata["lensnode_connection_id"] = str(connection_id)
            metadata["datasource_orphan_confirmation_connection_id"] = str(
                connection_id
            )
            task.metadata = metadata
            task.save(update_fields=["metadata"])
            _schedule_datasource_orphan_confirmation(
                task.task_id,
                connection_id,
            )
    return rebound_count


@transaction.atomic
def _retry_conversion_stop(task_pk, connection_id=None, now=None):
    """Rebind and retry one revoked task without inferring shutdown from absence."""

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    from .services import cancel_datasource_conversion_on_lensnode

    task = TaskExecution.objects.select_for_update().get(pk=task_pk)
    metadata = dict(task.metadata or {})
    if task.status != TaskStatus.REVOKED or metadata.get("stop_confirmation_state") == "confirmed":
        return False
    lensnode_uuid = metadata.get("lensnode_uuid")
    if not lensnode_uuid:
        return False
    node = LensNode.objects.filter(uuid=lensnode_uuid).first()
    if node is None:
        return False
    if connection_id is None:
        if node.status != LensNode.Status.ONLINE or not node.connection_id:
            return False
        requested_at = _parse_iso_datetime(metadata.get("stop_confirmation_requested_at"))
        now = now or timezone.now()
        if requested_at and (now - requested_at).total_seconds() < 30:
            return False
        connection_id = node.connection_id
    metadata.update(
        {
            "lensnode_connection_id": str(connection_id),
            "stop_confirmation_state": "unconfirmed",
            "stop_confirmation_requested_at": (now or timezone.now()).isoformat(),
        }
    )
    task.metadata = metadata
    task.save(update_fields=["metadata"])
    cancel_datasource_conversion_on_lensnode(node, task.task_id)
    return True


def reconcile_cancelled_conversion_stops(now=None):
    """Periodically resend lost stop requests, including after a worker restart."""

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    pending = TaskExecution.objects.filter(module="lens_datasource_conversion", status=TaskStatus.REVOKED).filter(
        Q(metadata__stop_confirmation_state__isnull=True) | Q(metadata__stop_confirmation_state="unconfirmed")
    )
    return sum(_retry_conversion_stop(pk, now=now) for pk in pending.values_list("pk", flat=True))


def _schedule_datasource_orphan_confirmation(task_id, connection_id):
    """Delay failure while LensNode delivers any buffered terminal frame."""

    from .services import get_reconcile_confirm_grace_seconds

    try:
        confirm_orphaned_datasource_conversion.apply_async(
            args=[task_id, str(connection_id)],
            countdown=get_reconcile_confirm_grace_seconds(),
        )
    except Exception:
        logger.exception(
            "Failed to schedule datasource orphan confirmation for task %s",
            task_id,
        )


@shared_task(
    name="lens.confirm_orphaned_datasource_conversion",
    queue="lens",
    ignore_result=True,
)
def confirm_orphaned_datasource_conversion(task_id, connection_id):
    """Fail unreported datasource work after the reconnect grace period."""

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    task = TaskExecution.objects.filter(task_id=task_id).first()
    if task is None:
        return False
    metadata = dict(task.metadata or {})
    if metadata.get("datasource_orphan_confirmation_connection_id") != str(
        connection_id
    ):
        return False
    now = timezone.now()
    is_upload = task.module == "lens_datasource_upload"
    datasource_uuid = metadata.get("datasource_uuid")
    is_sync = task.module == "lens_datasource"
    error = (
        "DATASOURCE_SYNC_ORPHANED"
        if is_sync
        else (
            "DATASOURCE_UPLOAD_ORPHANED"
            if is_upload
            else "DATASOURCE_CONVERSION_ORPHANED"
        )
    )
    checkpoint = conversion_checkpoint_from_metadata(metadata)
    metadata.update(
        {
            "recovery_reason": "LENSNODE_ACTIVE_OPERATION_UNREPORTED",
            "recovery_retryable": True,
            "reconciled_at": now.isoformat(),
            "completion_reason": error,
            "stop_confirmation_source": "lensnode_active_operations_absent",
        }
    )
    if checkpoint:
        metadata[CONVERSION_CHECKPOINT_KEY] = checkpoint
    updated = TaskExecution.objects.filter(
        pk=task.pk,
        status__in=_datasource_active_statuses(TaskStatus),
        metadata__datasource_orphan_confirmation_connection_id=str(connection_id),
    ).update(
        status=TaskStatus.FAILURE,
        finished_at=now,
        error=error,
        metadata=metadata,
    )
    if not updated:
        return False
    datasource = DataSource.objects.filter(uuid=datasource_uuid).first()
    if datasource is not None:
        if is_sync:
            record = _get_or_create_source_sync_record(datasource)
            record.last_status = ScheduledTask.Status.FAILED
            record.last_error = error
            record.last_run_at = now
            record.save(
                update_fields=[
                    "last_status",
                    "last_error",
                    "last_run_at",
                ]
            )
            datasource.last_error = error
            datasource.save(update_fields=["last_error", "updated_at"])
        else:
            datasource.last_conversion_status = TaskStatus.FAILURE
            datasource.last_conversion_at = now
            datasource.save(
                update_fields=[
                    "last_conversion_status",
                    "last_conversion_at",
                    "updated_at",
                ]
            )
    release_datasource_lock(
        datasource_uuid,
        token=metadata.get("lock_token") or task.task_id,
    )
    if is_upload:
        _delete_upload_storage(metadata)
    return True


def conversion_checkpoint_from_metadata(metadata):
    """Return the latest safe conversion checkpoint recorded for a task.

    Newer tasks persist an explicit ``conversion_checkpoint`` as progress
    arrives. Tasks written by an older application version are still
    recoverable: their progress lives in ``progress_counts`` /
    ``conversion_summary`` / ``last_substantive_progress_at``, so derive a
    checkpoint from those keys instead of treating them as unrecoverable.
    """

    metadata = metadata or {}
    checkpoint = metadata.get(CONVERSION_CHECKPOINT_KEY)
    if isinstance(checkpoint, dict) and checkpoint:
        return dict(checkpoint)
    counts = metadata.get("progress_counts") or {}
    summary = metadata.get("conversion_summary") or {}
    last_substantive_at = metadata.get("last_substantive_progress_at")
    if not (counts or summary or last_substantive_at):
        return None
    processed = counts.get("processed")
    if processed is None and summary:
        processed = sum(
            int(summary.get(key) or 0)
            for key in ("converted", "skipped", "failed")
        )
    return {
        "phase": metadata.get("phase") or "",
        "overall_progress_percent": metadata.get("overall_progress_percent"),
        "processed": processed,
        "total": counts.get("total") or summary.get("total"),
        "converted": counts.get("converted") or summary.get("converted"),
        "skipped": counts.get("skipped") or summary.get("skipped"),
        "failed": counts.get("failed") or summary.get("failed"),
        "at": last_substantive_at or metadata.get("last_progress_at") or "",
    }


def _lensnode_reports_conversion_operation(lensnode, task_id):
    """Return whether a LensNode still reports an active conversion task."""

    if lensnode is None:
        return False
    for operation in lensnode.active_datasource_operations or []:
        if not isinstance(operation, dict):
            continue
        if str(operation.get("task_id") or "") != str(task_id):
            continue
        if operation.get("operation") in (None, "", "conversion"):
            return True
    return False


def describe_datasource_conversion_recovery(task, lensnode=None):
    """Describe whether a managed conversion task can still be recovered.

    The caller needs to distinguish the original executor still owning the
    work (``lensnode_executor``), a safe checkpoint being available after the
    executor is gone (``checkpoint``), and neither being recoverable
    (``restart_required``).
    """

    from agentcore_task.constants import TaskStatus

    metadata = dict(task.metadata or {})
    if lensnode is None:
        lensnode = LensNode.objects.filter(
            uuid=metadata.get("lensnode_uuid")
        ).first()
    node_online = bool(lensnode and lensnode.status == LensNode.Status.ONLINE)
    completed = task.status in TaskStatus.get_completed_statuses()
    operation_active = node_online and _lensnode_reports_conversion_operation(
        lensnode,
        task.task_id,
    )
    checkpoint = conversion_checkpoint_from_metadata(metadata)
    completion_reason = str(metadata.get("completion_reason") or task.error or "")
    orphaned = (
        completion_reason == CONVERSION_RECOVERY_ORPHAN_ERROR
        or str(task.error or "") == CONVERSION_RECOVERY_ORPHAN_ERROR
        or bool(metadata.get("recovery_reason"))
    )
    recovery = {
        "task_id": task.task_id,
        "datasource_uuid": str(metadata.get("datasource_uuid") or ""),
        "status": task.status,
        "error": str(task.error or ""),
        "orphaned": orphaned,
        "lensnode_uuid": str(metadata.get("lensnode_uuid") or ""),
        "lensnode_online": node_online,
        "checkpoint": checkpoint,
        "resumable": False,
        "resumed": False,
        "resume_source": None,
        "restart_required": False,
        "reason": "",
    }
    if task.status == TaskStatus.SUCCESS:
        recovery["reason"] = "CONVERSION_ALREADY_COMPLETED"
        return recovery
    if task.status == TaskStatus.REVOKED:
        recovery["reason"] = "CONVERSION_CANCELLED"
        return recovery
    if operation_active or (not completed and node_online):
        recovery.update(
            resumable=True,
            resume_source="lensnode_executor",
            reason="EXECUTOR_ACTIVE",
        )
        return recovery
    datasource = None
    if checkpoint and node_online:
        datasource = DataSource.objects.filter(uuid=metadata.get("datasource_uuid")).first()
    if checkpoint and node_online and datasource and nodes_available_to_tenant(datasource.tenant_id).filter(
        pk=lensnode.pk
    ).exists():
        recovery.update(
            resumable=True,
            resume_source="checkpoint",
            reason="CHECKPOINT_AVAILABLE",
        )
        return recovery
    if checkpoint or not completed:
        recovery["reason"] = "LENSNODE_UNAVAILABLE"
        return recovery
    recovery.update(
        restart_required=True,
        reason="EXECUTOR_AND_CHECKPOINT_UNAVAILABLE",
    )
    return recovery


def _conversion_resume_response(
    task,
    resumable,
    resumed,
    resume_source=None,
    reason="",
    restart_required=False,
    original_task_id=None,
):
    """Build the stable recovery contract payload for one resume request."""

    return {
        "task_id": task.task_id,
        "original_task_id": original_task_id or task.task_id,
        "resumable": bool(resumable),
        "resumed": bool(resumed),
        "resume_source": resume_source,
        "restart_required": bool(restart_required),
        "reason": reason,
        "status": task.status,
    }


def _rebind_orphaned_conversion(task, lensnode, metadata):
    """Restore an orphaned conversion that its executor still owns."""

    from agentcore_task.constants import TaskStatus

    now = timezone.now()
    metadata = dict(metadata or {})
    lock_token = metadata.get("lock_token") or task.task_id
    datasource_uuid = str(metadata.get("datasource_uuid") or "")
    if task.error:
        metadata["resumed_from_error"] = str(task.error)
    metadata["lensnode_connection_id"] = str(lensnode.connection_id or "")
    metadata["resumed_at"] = now.isoformat()
    metadata["resume_source"] = "lensnode_executor"
    metadata.pop("datasource_orphan_confirmation_connection_id", None)
    metadata.pop("recovery_reason", None)
    metadata.pop("recovery_retryable", None)
    task.status = TaskStatus.STARTED
    task.error = ""
    task.finished_at = None
    task.metadata = metadata
    task.save(update_fields=["status", "error", "finished_at", "metadata"])
    if datasource_uuid:
        DataSource.objects.filter(uuid=datasource_uuid).update(
            last_conversion_status=TaskStatus.STARTED,
            updated_at=now,
        )
    acquire_datasource_lock(
        datasource_uuid,
        token=lock_token,
        ttl_s=get_datasource_sync_timeout_s(),
    )
    return task


def _dispatch_conversion_resume(
    datasource,
    task,
    lensnode,
    metadata,
    checkpoint,
    created_by=None,
):
    """Start a new conversion that continues from the latest safe checkpoint."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.constants import TaskStatus

    resume_task_id = uuid.uuid4().hex
    celery_task_id = uuid.uuid4().hex
    acquire_datasource_lock(
        datasource.uuid,
        token=resume_task_id,
        ttl_s=get_datasource_sync_timeout_s(),
    )
    conversion = dict(metadata.get("conversion") or {})
    resume_task = register_datasource_conversion_task(
        datasource,
        resume_task_id,
        conversion,
        force=False,
        created_by=created_by,
        metadata={
            "celery_task_id": celery_task_id,
            CONVERSION_RESUME_OF_KEY: str(task.task_id),
            "resumed_from_checkpoint": True,
            "resume_source": "checkpoint",
            "resume_requested_at": timezone.now().isoformat(),
            CONVERSION_CHECKPOINT_KEY: dict(checkpoint or {}),
            "original_force": bool(metadata.get("force")),
            "lock_token": resume_task_id,
            "lensnode_connection_id": str(lensnode.connection_id or ""),
        },
    )
    datasource.last_conversion_status = TaskStatus.PENDING
    datasource.save(update_fields=["last_conversion_status", "updated_at"])
    TaskTracker.update_task_status(
        task.task_id,
        task.status,
        metadata={
            "resumed_by": resume_task_id,
            "resumed_at": timezone.now().isoformat(),
        },
    )
    _append_datasource_task_step(
        resume_task_id,
        "resume",
        "queued",
        "Resuming managed workspace conversion from the latest safe checkpoint.",
        task_status=TaskStatus.PENDING,
    )
    transaction.on_commit(
        lambda: datasource_conversion_task.apply_async(
            args=[str(datasource.uuid), conversion, False, resume_task_id],
            task_id=celery_task_id,
        )
    )
    return _conversion_resume_response(
        resume_task,
        resumable=True,
        resumed=True,
        resume_source="checkpoint",
        reason="CHECKPOINT_AVAILABLE",
        original_task_id=task.task_id,
    )


def resume_datasource_conversion(datasource, task, created_by=None):
    """Idempotently resume an orphaned managed workspace conversion.

    The request is serialized on the datasource row so repeated calls never
    create duplicate conversions. When the original executor still owns the
    work it is rebound to the node's current connection; otherwise a new task
    continues from the latest safe checkpoint. Dispatch is refused with an
    explicit ``restart_required`` result when neither is recoverable.
    """

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    active_statuses = _datasource_active_statuses(TaskStatus)
    try:
        with transaction.atomic():
            # Match conversion dispatch, completion and cancellation lock order.
            task = TaskExecution.objects.select_for_update().get(pk=task.pk)
            datasource = DataSource.objects.select_for_update().get(pk=datasource.pk)
            metadata = dict(task.metadata or {})
            if task.status == TaskStatus.SUCCESS:
                return _conversion_resume_response(
                    task,
                    resumable=False,
                    resumed=False,
                    reason="CONVERSION_ALREADY_COMPLETED",
                )
            if task.status == TaskStatus.REVOKED:
                return _conversion_resume_response(
                    task,
                    resumable=False,
                    resumed=False,
                    reason="CONVERSION_CANCELLED",
                )
            existing = (
                TaskExecution.objects.filter(
                    module="lens_datasource_conversion",
                    metadata__datasource_uuid=str(datasource.uuid),
                    metadata__resume_of=str(task.task_id),
                    status__in=active_statuses,
                )
                .order_by("-created_at")
                .first()
            )
            if existing is not None:
                return _conversion_resume_response(
                    existing,
                    resumable=True,
                    resumed=True,
                    resume_source="checkpoint",
                    reason="ALREADY_RESUMED",
                    original_task_id=task.task_id,
                )
            active_task = (
                TaskExecution.objects.filter(
                    module="lens_datasource_conversion",
                    metadata__datasource_uuid=str(datasource.uuid),
                    status__in=active_statuses,
                )
                .exclude(task_id=task.task_id)
                .order_by("-created_at")
                .first()
            )
            if active_task is not None:
                return _conversion_resume_response(
                    active_task,
                    resumable=True,
                    resumed=False,
                    reason="CONVERSION_ALREADY_RUNNING",
                    original_task_id=task.task_id,
                )
            lensnode = datasource.lensnode
            if lensnode is None and metadata.get("lensnode_uuid"):
                lensnode = LensNode.objects.filter(
                    uuid=metadata.get("lensnode_uuid")
                ).first()
            node_online = bool(
                lensnode and lensnode.status == LensNode.Status.ONLINE
            )
            operation_active = node_online and (
                _lensnode_reports_conversion_operation(lensnode, task.task_id)
            )
            checkpoint = conversion_checkpoint_from_metadata(metadata)
            if task.status not in TaskStatus.get_completed_statuses():
                if not node_online:
                    return _conversion_resume_response(
                        task,
                        resumable=False,
                        resumed=False,
                        reason="LENSNODE_UNAVAILABLE",
                        original_task_id=task.task_id,
                    )
                _rebind_orphaned_conversion(task, lensnode, metadata)
                return _conversion_resume_response(
                    task,
                    resumable=True,
                    resumed=True,
                    resume_source="lensnode_executor",
                    reason="EXECUTOR_ACTIVE",
                    original_task_id=task.task_id,
                )
            if operation_active:
                _rebind_orphaned_conversion(task, lensnode, metadata)
                return _conversion_resume_response(
                    task,
                    resumable=True,
                    resumed=True,
                    resume_source="lensnode_executor",
                    reason="EXECUTOR_ACTIVE",
                    original_task_id=task.task_id,
                )
            if not node_online:
                return _conversion_resume_response(
                    task,
                    resumable=bool(checkpoint),
                    resumed=False,
                    reason="LENSNODE_UNAVAILABLE",
                    original_task_id=task.task_id,
                )
            if not checkpoint:
                return _conversion_resume_response(
                    task,
                    resumable=False,
                    resumed=False,
                    restart_required=True,
                    reason="EXECUTOR_AND_CHECKPOINT_UNAVAILABLE",
                    original_task_id=task.task_id,
                )
            if not nodes_available_to_tenant(datasource.tenant_id).filter(pk=lensnode.pk).exists():
                return _conversion_resume_response(
                    task,
                    resumable=False,
                    resumed=False,
                    reason="LENSNODE_UNAVAILABLE",
                    original_task_id=task.task_id,
                )
            return _dispatch_conversion_resume(
                datasource,
                task,
                lensnode,
                metadata,
                checkpoint,
                created_by=created_by,
            )
    except SourceSyncBusy:
        return _conversion_resume_response(
            task,
            resumable=True,
            resumed=False,
            reason="CONVERSION_ALREADY_RUNNING",
            original_task_id=task.task_id,
        )


def cleanup_stale_datasource_sync_tasks(startup=False):
    """Cancel timed-out datasource work and release orphaned locks.

    Datasource work is completed by LensNode callback after this Celery task
    has dispatched it. A worker restart does not mean the external work was
    interrupted, so startup cleanup still honors the configured timeout.
    """

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    from .services import (
        cancel_datasource_conversion_on_lensnode,
        cancel_datasource_sync_on_lensnode,
        cancel_datasource_upload_on_lensnode,
    )

    now = timezone.now()
    reconcile_cancelled_conversion_stops(now)
    orphaned_count = 0
    timeout_s = get_datasource_sync_timeout_s()
    conversion_cutoff = now - timedelta(seconds=get_datasource_conversion_timeout_s())
    upload_cutoff = now - timedelta(seconds=get_datasource_upload_timeout_s())
    cutoff = now - timedelta(seconds=timeout_s)
    running_statuses = _datasource_active_statuses(TaskStatus)
    executing_statuses = [
        status for status in running_statuses if status != TaskStatus.PENDING
    ]

    queue_timeout_ids = set(_stale_queued_datasource_task_ids(now))
    stale = TaskExecution.objects.filter(
        module__in=[
            "lens_datasource",
            "lens_datasource_conversion",
            "lens_datasource_upload",
        ],
        metadata__datasource_uuid__isnull=False,
    ).filter(
        Q(status__in=executing_statuses, started_at__lt=cutoff)
        & ~Q(module="lens_datasource_conversion")
        | Q(
            status__in=executing_statuses,
            started_at__isnull=True,
            created_at__lt=cutoff,
        )
        | Q(
            module="lens_datasource_conversion",
            status__in=executing_statuses,
            started_at__lt=conversion_cutoff,
        )
        | Q(
            module="lens_datasource_upload",
            status__in=executing_statuses,
            started_at__lt=upload_cutoff,
        )
        | Q(pk__in=queue_timeout_ids)
    )

    failed_count = 0
    for task in stale:
        metadata = dict(task.metadata or {})
        datasource_uuid = metadata.get("datasource_uuid")
        datasource = DataSource.objects.filter(uuid=datasource_uuid).first()
        is_conversion = task.module == "lens_datasource_conversion"
        is_upload = task.module == "lens_datasource_upload"
        queued_timeout = task.pk in queue_timeout_ids
        if queued_timeout:
            failed_count += int(_expire_queued_datasource_task(task.task_id, now))
            continue
        error = (
            "DATASOURCE_QUEUE_TIMEOUT"
            if queued_timeout
            else (
                "DATASOURCE_CONVERSION_TIMEOUT"
                if is_conversion
                else (
                    "DATASOURCE_UPLOAD_TIMEOUT"
                    if is_upload
                    else "LENS_SOURCE_SYNC_TIMEOUT"
                )
            )
        )
        if (
            is_conversion
            and not queued_timeout
            and task.status != DATASOURCE_CANCELLING_STATUS
        ):
            if datasource is not None:
                datasource.last_conversion_status = DATASOURCE_CANCELLING_STATUS
                datasource.save(update_fields=["last_conversion_status", "updated_at"])
            metadata["timeout_cancel_requested_at"] = now.isoformat()
            metadata["cancellation_state"] = DATASOURCE_CANCELLING_STATUS
            task.status = DATASOURCE_CANCELLING_STATUS
            task.error = ""
            task.metadata = metadata
            task.save(update_fields=["status", "error", "metadata"])
            cancel_datasource_conversion_on_lensnode(
                datasource.lensnode if datasource is not None else None,
                task.task_id,
            )
            continue
        if is_conversion:
            continue
        if datasource is not None:
            if is_upload:
                cancel_datasource_upload_on_lensnode(
                    datasource.lensnode,
                    task.task_id,
                )
            else:
                cancel_datasource_sync_on_lensnode(
                    datasource.lensnode,
                    task.task_id,
                )
            if not is_upload:
                record = _get_or_create_source_sync_record(datasource)
                record.last_status = ScheduledTask.Status.FAILED
                record.last_error = error
                record.last_run_at = now
                record.save(
                    update_fields=[
                        "last_status",
                        "last_error",
                        "last_run_at",
                    ]
                )
        release_datasource_lock(
            datasource_uuid,
            token=metadata.get("lock_token") or task.task_id,
        )
        metadata["timeout_cancelled_at"] = now.isoformat()
        if is_upload:
            _delete_upload_storage(metadata)
        task.status = TaskStatus.FAILURE
        task.finished_at = now
        task.error = error
        task.metadata = metadata
        task.save(update_fields=["status", "finished_at", "error", "metadata"])
        failed_count += 1

    completed = TaskExecution.objects.filter(
        module__in=[
            "lens_datasource",
            "lens_datasource_conversion",
            "lens_datasource_upload",
        ],
        status__in=[
            *TaskStatus.get_completed_statuses(),
            *LEGACY_DATASOURCE_COMPLETED_STATUSES,
        ],
        metadata__datasource_uuid__isnull=False,
        metadata__lock_token__isnull=False,
        finished_at__gte=cutoff,
    )
    released_count = 0
    for task in completed:
        metadata = task.metadata or {}
        datasource_uuid = metadata.get("datasource_uuid")
        released = release_datasource_lock(
            datasource_uuid,
            token=metadata.get("lock_token"),
        )
        if released:
            released_count += 1
        if released and task.status in [
            TaskStatus.FAILURE,
            TaskStatus.REVOKED,
        ]:
            datasource = DataSource.objects.filter(uuid=datasource_uuid).first()
            if datasource is not None:
                if task.module == "lens_datasource_conversion":
                    cancel_datasource_conversion_on_lensnode(
                        datasource.lensnode,
                        task.task_id,
                    )
                elif task.module == "lens_datasource_upload":
                    cancel_datasource_upload_on_lensnode(
                        datasource.lensnode,
                        task.task_id,
                    )
                else:
                    cancel_datasource_sync_on_lensnode(
                        datasource.lensnode,
                        task.task_id,
                    )

    requeued_count = _requeue_stale_queued_datasource_tasks(now)
    cancel_confirmed_count = _finalize_stale_cancelling_datasource_tasks(now)

    queued_tasks = TaskExecution.objects.filter(
        module__in=DATASOURCE_OPERATION_MODULES,
        status=TaskStatus.PENDING,
        metadata__admission_state=DATASOURCE_QUEUED,
    ).order_by("created_at")
    oldest_queued = queued_tasks.first()
    oldest_age = (
        max(0, int((now - oldest_queued.created_at).total_seconds()))
        if oldest_queued and oldest_queued.created_at
        else 0
    )
    queue_metrics = {
        "queued": queued_tasks.count(),
        "oldest_age_seconds": oldest_age,
        "queue_timeout_seconds": DATASOURCE_QUEUE_TIMEOUT_SECONDS,
        "nodes": {},
    }
    for node in LensNode.objects.filter(
        status=LensNode.Status.ONLINE,
    ).only("uuid", "labels"):
        node_id = str(node.uuid)
        node_queued = queued_tasks.filter(
            metadata__lensnode_uuid=node_id,
        ).count()
        capacity = _datasource_capacity(node)
        occupied = sum(
            cache.get(_datasource_capacity_slot_key(node_id, slot)) is not None
            for slot in range(capacity)
        )
        queue_metrics["nodes"][node_id] = {
            "queued": node_queued,
            "capacity": capacity,
            "occupied": occupied,
        }

    return {
        "failed": failed_count,
        "locks_released": released_count,
        "orphaned": orphaned_count,
        "requeued": requeued_count,
        "cancel_confirmed": cancel_confirmed_count,
        "queue": queue_metrics,
        "timeout_s": timeout_s,
        "startup": startup,
    }


@transaction.atomic
def _finalize_stale_cancelling_datasource_tasks(now):
    """Force-finish cancels whose LensNode stop confirmation never arrives.

    A dispatched task whose cancellation command is lost (the node dropped
    before delivery) would otherwise stay CANCELLING forever, holding its
    lock and capacity slot. After a short confirm window we finish it locally;
    the best-effort node cancel is re-sent and any late callback is ignored.
    """

    from agentcore_task.adapters.django.models import TaskExecution
    from agentcore_task.constants import TaskStatus

    from .services import (
        cancel_datasource_conversion_on_lensnode,
        cancel_datasource_sync_on_lensnode,
        cancel_datasource_upload_on_lensnode,
        get_reconcile_confirm_grace_seconds,
    )

    grace = get_reconcile_confirm_grace_seconds()
    tasks = TaskExecution.objects.select_for_update().filter(
        module__in=DATASOURCE_OPERATION_MODULES,
        status=DATASOURCE_CANCELLING_STATUS,
    )
    confirmed = 0
    for task in tasks:
        metadata = dict(task.metadata or {})
        requested = (
            _parse_iso_datetime(
                metadata.get("manual_revoked_at")
                or metadata.get("timeout_cancel_requested_at")
            )
            or task.started_at
            or task.created_at
        )
        if requested is not None and (now - requested).total_seconds() < grace:
            continue
        is_conversion = task.module == "lens_datasource_conversion"
        is_upload = task.module == "lens_datasource_upload"
        error = (
            "DATASOURCE_CONVERSION_CANCELLED"
            if is_conversion
            else (
                "DATASOURCE_UPLOAD_CANCELLED"
                if is_upload
                else "DATASOURCE_SYNC_CANCELLED"
            )
        )
        datasource_uuid = metadata.get("datasource_uuid")
        datasource = DataSource.objects.filter(uuid=datasource_uuid).first()
        if datasource is not None:
            if is_conversion:
                cancel_datasource_conversion_on_lensnode(
                    datasource.lensnode,
                    task.task_id,
                )
            elif is_upload:
                cancel_datasource_upload_on_lensnode(
                    datasource.lensnode,
                    task.task_id,
                )
            else:
                cancel_datasource_sync_on_lensnode(
                    datasource.lensnode,
                    task.task_id,
                )
        release_datasource_lock(
            datasource_uuid,
            token=metadata.get("lock_token") or task.task_id,
        )
        metadata["completion_reason"] = error
        if not is_conversion or metadata.get("stop_confirmation_state") != "confirmed":
            metadata["stop_confirmation_source"] = "cancel_grace_expired"
            if is_conversion:
                metadata["stop_confirmation_state"] = "unconfirmed"
        task.status = TaskStatus.REVOKED
        task.finished_at = now
        task.error = error
        task.metadata = metadata
        task.save(update_fields=["status", "finished_at", "error", "metadata"])
        confirmed += 1
    return confirmed


def _datasource_task_metadata(datasource, trigger):
    """Return unified task metadata for datasource synchronization."""

    lensnode = datasource.lensnode
    config = datasource.config or {}
    sync_policy = datasource.sync_policy or {}
    conversion = sync_policy.get("conversion") or {}
    return {
        "type": "datasource",
        "trigger": trigger,
        "queue_priority": DATASOURCE_QUEUE_PRIORITIES.get(trigger, 50),
        "datasource_uuid": str(datasource.uuid),
        "datasource_name": datasource.name,
        "source_type": datasource.source_type,
        "repo_url": config.get("repo_url", ""),
        "branch": config.get("branch", ""),
        "auth_scheme": config.get("auth_scheme", ""),
        "document_url": config.get("document_url", ""),
        "app_token": config.get("app_token", ""),
        "doc_ids": config.get("doc_ids", []),
        "sync_mode": config.get("sync_mode", ""),
        "folder_url": config.get("folder_url", ""),
        "folder_token": config.get("folder_token", ""),
        "recursive": config.get("recursive", True),
        "max_depth": config.get("max_depth", ""),
        "credential_configured": bool(datasource.credential_id),
        "lensnode_uuid": str(lensnode.uuid) if lensnode else "",
        "lensnode_name": lensnode.name if lensnode else "",
        "lensnode_connection_id": lensnode.connection_id if lensnode else "",
        "target_path": datasource.target_path,
        "sync_policy": sync_policy,
        "conversion": conversion,
        "conversion_enabled": _conversion_enabled(conversion),
        "sync_interval_seconds": (sync_policy).get("interval_seconds"),
        "steps": [],
        "logs": [],
    }


def _conversion_enabled(conversion):
    """Return whether datasource conversion is enabled."""

    return bool(
        conversion.get("document")
        or conversion.get("image")
        or conversion.get("embedded_image")
    )


def _append_datasource_task_step(
    task_id,
    name,
    status,
    message,
    task_status=None,
):
    """Append one datasource task step to TaskExecution metadata."""

    from agentcore_task.adapters.django import TaskTracker
    from agentcore_task.constants import TaskStatus

    TaskTracker.update_task_status(
        task_id,
        task_status or TaskStatus.STARTED,
        metadata=_datasource_step_metadata(task_id, name, status, message),
    )


def _datasource_step_metadata(
    task_id,
    name,
    status,
    message,
    progress_percent=None,
):
    """Return metadata with an appended datasource task step."""

    from agentcore_task.adapters.django.models import TaskExecution

    task = TaskExecution.objects.filter(task_id=task_id).first()
    metadata = dict(task.metadata or {}) if task else {}
    steps = list(metadata.get("steps") or [])
    steps = steps[-99:]
    steps.append(
        {
            "name": name,
            "status": status,
            "message": message,
            "timestamp": timezone.now().isoformat(),
        }
    )
    result = {
        "steps": steps,
        "progress_step": name,
        "progress_message": message,
    }
    if progress_percent is not None:
        result["progress_percent"] = progress_percent
    return result


class SourceSyncBusy(RuntimeError):
    """Raised when a datasource already has an active sync lock."""


@contextmanager
def datasource_lock(datasource_uuid, ttl_s=600):
    """Acquire an expiring sync lock for one datasource."""

    token = uuid.uuid4().hex
    acquire_datasource_lock(datasource_uuid, token=token, ttl_s=ttl_s)
    try:
        yield
    finally:
        release_datasource_lock(datasource_uuid, token=token)


@shared_task(
    name="lens.check_lensnode_disconnect_grace_period",
    queue="lens",
    ignore_result=True,
)
def check_lensnode_disconnect_grace_period(lensnode_uuid, disconnected_at_iso):
    """Fail a node's runs only if it stays disconnected past the grace window.

    Scheduled once (with a countdown) by LensNodeConsumer.disconnect(). A brief
    WebSocket drop (e.g. a blue/green API recycle) must not fail runs the node
    is still executing, so failure is deferred here. disconnected_at_iso pins
    this to the disconnect episode that scheduled it: if the node reconnected
    (and maybe dropped again) since, disconnected_at has moved on and this
    stale check no-ops, leaving the newer disconnect's own check to handle it.

    Separate from the periodic idle reaper (lensnode_cleanup_task): that
    backstops genuinely stuck runs on live nodes, this handles a confirmed-gone
    node — different purposes, not merged.
    """

    scheduled_at = parse_datetime(disconnected_at_iso)

    def is_same_episode():
        # Tolerant compare: a DB that truncates sub-second precision (or any
        # round-trip skew) must not make the episode pin spuriously mismatch.
        # Real disconnects are always seconds apart (reconnect backoff), so a
        # 1s window identifies the episode unambiguously.
        if node.disconnected_at is None or scheduled_at is None:
            return False
        return abs((node.disconnected_at - scheduled_at).total_seconds()) <= 1

    try:
        node = LensNode.objects.get(uuid=lensnode_uuid)
    except LensNode.DoesNotExist:
        return

    if node.status == LensNode.Status.ONLINE:
        logger.info(
            "LensNode %s reconnected within the grace period; nothing to do",
            lensnode_uuid,
        )
        return

    if not is_same_episode():
        logger.info(
            "LensNode %s disconnected again since this check was scheduled; "
            "deferring to that episode's own check",
            lensnode_uuid,
        )
        return

    from .services import mark_active_runs_awaiting_resume

    # Lock the node while rechecking the episode and transitioning its runs.
    # A reconnect updates this same row, so the lock makes the outcome
    # deterministic: whichever operation commits first wins the episode.
    with transaction.atomic():
        node_lock = {"no_key": True} if connection.vendor == "postgresql" else {}
        node = LensNode.objects.select_for_update(**node_lock).filter(uuid=lensnode_uuid).first()
        if node is None or node.status == LensNode.Status.ONLINE or not is_same_episode():
            return
        logger.warning(
            "LensNode %s still disconnected after the grace period; reconciling "
            "its RUNNING/STREAMING runs",
            lensnode_uuid,
        )
        mark_active_runs_awaiting_resume(lensnode_uuid)
        connection_id = node.connection_id
    reconcile_orphaned_datasource_conversions(
        lensnode_uuid,
        connection_id,
        [],
    )


@shared_task(
    name="lens.confirm_reconcile_orphan",
    queue="lens",
    ignore_result=True,
)
def confirm_reconcile_orphan(
    run_uuid,
    expected_admission_id=None,
    expected_dispatch_id=None,
    expected_lensnode_uuid=None,
    expected_connection_id=None,
    expected_last_activity_at=None,
):
    """Handle a missing Run only if it is still non-terminal after the confirm window.

    Scheduled (with a countdown) by
    lens.services.schedule_reconcile_orphan_confirmation when a reconnecting
    node's hello doesn't report the run as active. LensNode redelivers
    run_done at-least-once through a durable outbox, so a run that finished
    during the drop reaches a terminal state through the normal completion
    path before this fires. Pin the node connection and execution generation
    so a delayed confirmation cannot park or fail a newer dispatch. Old
    unpinned messages are ignored; the idle reaper remains their backstop.

    The run stays RUNNING with resume_by set rather than introducing a new
    persisted status that an older blue/green rollback cannot understand.
    """

    if expected_lensnode_uuid is None:
        return
    now = timezone.now()
    from .services import (
        fail_interrupted_acp_run,
        get_reconcile_confirm_grace_seconds,
        get_run_resume_deadline,
    )

    activity_cutoff = now - timedelta(seconds=get_reconcile_confirm_grace_seconds())
    stale_activity = Q(last_activity_at__isnull=True) | Q(
        last_activity_at__lte=activity_cutoff
    )
    with transaction.atomic():
        node_lock = {"no_key": True} if connection.vendor == "postgresql" else {}
        node = LensNode.objects.select_for_update(**node_lock).filter(uuid=expected_lensnode_uuid).first()
        if node is None or (expected_connection_id is not None and node.connection_id != expected_connection_id):
            return
        run = (
            Run.objects.select_for_update(of=("self",))
            .select_related("lensnode")
            .filter(
                uuid=run_uuid,
                lensnode=node,
                status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
                resume_by__isnull=True,
                admission_id=expected_admission_id,
                last_activity_at=expected_last_activity_at,
            )
            .filter(stale_activity)
            .first()
        )
        if run is None:
            return
        execution = RunExecution.objects.select_for_update().filter(run=run).first()
        if execution is None or str(execution.dispatch_id or "") != str(expected_dispatch_id or ""):
            return
        now = timezone.now()
        if fail_interrupted_acp_run(run, execution, now):
            return
        resume_by = get_run_resume_deadline(run, now=now)
        updates = {"status": Run.Status.RUNNING, "resume_by": resume_by, "updated_at": now}
        if resume_by <= now:
            updates.update(
                status=Run.Status.FAILED,
                error="LENSNODE_RESUME_EXPIRED",
                resume_by=None,
                finished_at=now,
            )
        updated = Run.objects.filter(pk=run.pk).update(**updates)
        if updated:
            from .services import fail_running_steps_for_runs, release_undispatched_run_reservations

            if resume_by <= now:
                run.status = Run.Status.FAILED
                release_undispatched_run_reservations(run)
                transaction.on_commit(lambda: cancel_run_on_lensnode(run))
            fail_running_steps_for_runs([run.id])
            if resume_by <= now:
                RunExecution.objects.filter(
                    run_id=run.id,
                    status__in=[
                        RunExecution.Status.QUEUED,
                        RunExecution.Status.DISPATCHED,
                        RunExecution.Status.RUNNING,
                    ],
                ).update(status=RunExecution.Status.FAILED, finished_at=now)
        transaction.on_commit(lambda: _finish_reconcile_orphan(run, resume_by, now, expected_connection_id))


def _finish_reconcile_orphan(run, resume_by, now, expected_connection_id):
    """Schedule follow-up work only after the orphan transition commits."""

    from .services import schedule_awaiting_run_expiration

    if resume_by <= now:
        from .alerts import schedule_run_alert_evaluation

        schedule_run_alert_evaluation(run.uuid)
    logger.warning(
        "Run %s still non-terminal after the reconcile confirm grace window; %s",
        run.uuid,
        "parking it as awaiting resume" if resume_by > now else "its original timeout has expired",
    )
    if resume_by > now:
        schedule_awaiting_run_expiration(run.uuid, resume_by)
    if resume_by > now and LensNode.objects.filter(pk=run.lensnode_id, status=LensNode.Status.ONLINE).exists():
        from .services import resume_awaiting_runs_for_lensnode

        resume_awaiting_runs_for_lensnode(run.lensnode.uuid, connection_id=expected_connection_id)


@shared_task(
    name="lens.expire_awaiting_run",
    queue="lens",
    ignore_result=True,
)
def expire_awaiting_run(run_uuid):
    """Fail one parked Run when its precise resume deadline passes."""

    now = timezone.now()
    run = (
        Run.objects.filter(
            uuid=run_uuid,
            status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
            resume_by__isnull=False,
        )
        .values("id", "resume_by")
        .first()
    )
    if run is None:
        return 0
    if run["resume_by"] > now:
        from .services import schedule_awaiting_run_expiration

        schedule_awaiting_run_expiration(run_uuid, run["resume_by"])
        return 0
    with transaction.atomic():
        locked = Run.objects.select_for_update(of=("self",)).filter(
            id=run["id"],
            status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
            resume_by__lte=now,
        ).first()
        if locked is None:
            return 0
        updated = Run.objects.filter(pk=locked.pk).update(
            status=Run.Status.FAILED,
            error="LENSNODE_RESUME_EXPIRED",
            resume_by=None,
            finished_at=now,
            updated_at=now,
        )
        from .services import fail_running_steps_for_runs, release_undispatched_run_reservations

        locked.status = Run.Status.FAILED
        release_undispatched_run_reservations(locked)
        transaction.on_commit(lambda: cancel_run_on_lensnode(locked))
        fail_running_steps_for_runs([locked.id])
        RunExecution.objects.filter(
            run_id=locked.id,
            status__in=[
                RunExecution.Status.QUEUED,
                RunExecution.Status.DISPATCHED,
                RunExecution.Status.RUNNING,
            ],
        ).update(status=RunExecution.Status.FAILED, finished_at=now)
    if not updated:
        return 0
    from .alerts import schedule_run_alert_evaluation

    schedule_run_alert_evaluation(run_uuid)
    return 1


@shared_task(
    name="lens.retry_awaiting_run_resume",
    queue="lens",
    ignore_result=True,
)
def retry_awaiting_run_resume(run_uuid):
    """Retry checkpoint admission while its bounded deadline remains valid."""

    run = (
        Run.objects.select_related("lensnode")
        .filter(
            uuid=run_uuid,
            status=Run.Status.RUNNING,
            resume_by__gt=timezone.now(),
        )
        .first()
    )
    if run is None or run.lensnode is None:
        return 0
    from .services import resume_awaiting_runs_for_lensnode

    return resume_awaiting_runs_for_lensnode(run.lensnode.uuid)


@shared_task(name="lens.lensnode_health", queue="lens")
def lensnode_health_task():
    """Check LensNode heartbeats and command-channel round trips."""

    if not _is_global_task_enabled(ScheduledTask.TaskType.LENSNODE_HEALTH):
        return 0

    record = _get_or_create_global_record(ScheduledTask.TaskType.LENSNODE_HEALTH)
    record.last_status = ScheduledTask.Status.RUNNING
    record.last_error = ""
    record.last_run_at = timezone.now()
    record.save(update_fields=["last_status", "last_error", "last_run_at"])

    setting = GlobalSetting.objects.filter(
        key="lensnode.health.offline_threshold_s"
    ).first()
    threshold_s = int(setting.value if setting else 60)
    probe_setting = GlobalSetting.objects.filter(
        key="lensnode.health.probe_timeout_s"
    ).first()
    try:
        probe_timeout_s = max(
            int(probe_setting.value),
            1,
        )
    except (AttributeError, TypeError, ValueError):
        probe_timeout_s = LENSNODE_HEALTH_PROBE_TIMEOUT_S_DEFAULT
    now = timezone.now()
    cutoff = now - timedelta(seconds=threshold_s)
    stale_nodes = list(
        LensNode.objects.filter(
            status__in=[
                LensNode.Status.ONLINE,
                LensNode.Status.UNRESPONSIVE,
            ],
            last_heartbeat_at__lt=cutoff,
        ).only("pk", "uuid")
    )
    updated = 0
    from .services import schedule_lensnode_disconnect_grace_check

    for node in stale_nodes:
        transitioned = LensNode.objects.filter(
            pk=node.pk,
            status__in=[
                LensNode.Status.ONLINE,
                LensNode.Status.UNRESPONSIVE,
            ],
            last_heartbeat_at__lt=cutoff,
        ).update(
            status=LensNode.Status.OFFLINE,
            connection_id="",
            disconnected_at=now,
            updated_at=now,
        )
        if transitioned:
            updated += 1
            schedule_lensnode_disconnect_grace_check(node.uuid, now)

    responsive_nodes = LensNode.objects.filter(
        status__in=[LensNode.Status.ONLINE, LensNode.Status.UNRESPONSIVE],
        last_heartbeat_at__gte=cutoff,
    ).only(
        "pk",
        "uuid",
        "status",
        "connection_id",
        "last_heartbeat_at",
        "labels",
    )
    unresponsive = 0
    recovered = 0
    probe_jobs = []
    for node in responsive_nodes:
        if not _supports_health_probe(node):
            continue
        probe_started_at = timezone.now()
        started = LensNode.objects.filter(
            pk=node.pk,
            status__in=[
                LensNode.Status.ONLINE,
                LensNode.Status.UNRESPONSIVE,
            ],
            connection_id=node.connection_id,
            last_heartbeat_at__gte=cutoff,
        ).update(
            last_health_probe_at=probe_started_at,
            updated_at=probe_started_at,
        )
        if not started:
            continue
        probe_jobs.append((node, probe_started_at))

    worker_count = min(LENSNODE_HEALTH_PROBE_WORKERS, len(probe_jobs))
    with ThreadPoolExecutor(max_workers=worker_count or 1) as executor:
        futures = {
            executor.submit(_probe_lensnode, node, probe_timeout_s): (
                node,
                probe_started_at,
            )
            for node, probe_started_at in probe_jobs
        }
        for future in as_completed(futures):
            node, probe_started_at = futures[future]
            try:
                probe_ok = future.result()
            except Exception:
                logger.warning(
                    "LensNode health probe worker failed lensnode=%s",
                    node.uuid,
                    exc_info=True,
                )
                probe_ok = None
            if probe_ok is None:
                continue
            target_status = (
                LensNode.Status.ONLINE
                if probe_ok
                else LensNode.Status.UNRESPONSIVE
            )
            probe_completed_at = timezone.now()
            update = {
                "status": target_status,
                "last_health_probe_at": probe_completed_at,
                "updated_at": probe_completed_at,
            }
            if probe_ok:
                update["last_health_probe_success_at"] = probe_completed_at
            transitioned = LensNode.objects.filter(
                pk=node.pk,
                status__in=[
                    LensNode.Status.ONLINE,
                    LensNode.Status.UNRESPONSIVE,
                ],
                connection_id=node.connection_id,
                last_health_probe_at=probe_started_at,
            ).update(**update)
            if transitioned and node.status != target_status:
                if probe_ok:
                    recovered += 1
                else:
                    unresponsive += 1

    from .protected_run_delivery import expire_stale_queued_runs

    expire_stale_queued_runs()
    datasource_sync_metrics = cleanup_stale_datasource_sync_tasks()

    record.last_status = ScheduledTask.Status.SUCCESS
    record.last_metrics = {
        "offline": updated,
        "unresponsive": unresponsive,
        "recovered": recovered,
        "threshold_s": threshold_s,
        "probe_timeout_s": probe_timeout_s,
        "datasource_sync": datasource_sync_metrics,
    }
    record.last_run_at = timezone.now()
    record.save(update_fields=["last_status", "last_metrics", "last_run_at"])
    return updated + unresponsive + recovered


def _supports_health_probe(lensnode):
    """Return whether a LensNode advertises the health probe protocol."""

    return bool((lensnode.labels or {}).get("health_probe_v1"))


def _probe_lensnode(lensnode, timeout_s):
    """Return probe result, or None when infrastructure is unavailable."""

    try:
        channel_layer = get_channel_layer()
    except Exception:
        logger.warning(
            "LensNode health probe channel layer unavailable",
            exc_info=True,
        )
        return None
    if channel_layer is None:
        return None
    request_id = uuid.uuid4().hex
    cache_key = f"lens:lensnode_health:{lensnode.uuid}:{request_id}"
    try:
        cache.delete(cache_key)
        async_to_sync(channel_layer.group_send)(
            lensnode_group_name(lensnode.uuid),
            {
                "type": "lensnode.command",
                "payload": {
                    "type": "health_probe",
                    "request_id": request_id,
                },
            },
        )
    except Exception:
        logger.warning(
            "LensNode health probe dispatch failed lensnode=%s",
            lensnode.uuid,
            exc_info=True,
        )
        return None

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            if cache.get(cache_key):
                cache.delete(cache_key)
                return True
        except Exception:
            logger.warning(
                "LensNode health probe result lookup failed lensnode=%s",
                lensnode.uuid,
                exc_info=True,
            )
            return None
        time.sleep(DATASOURCE_RESULT_POLL_S)
    return False


RUN_ABSOLUTE_TIMEOUT_SECONDS = 14400


def _run_snapshot_timeout_s(run):
    """Return the wall-clock budget frozen on a run's execution snapshot."""

    try:
        execution = run.execution
    except RunExecution.DoesNotExist:
        return 0
    value = getattr(execution, "run_timeout_s", None)
    return value if isinstance(value, int) and value > 0 else 0


def _run_is_stale(run, now, idle_cutoff, absolute_timeout_s):
    """Recheck a run's live timestamps after acquiring its row lock."""

    if run.status not in [Run.Status.RUNNING, Run.Status.STREAMING] or run.resume_by is not None:
        return False
    lease = getattr(run, "protectedrunpreprocessing", None)
    if lease is not None and lease.matches(run) and lease.deadline_at > now:
        return False
    last_activity = run.last_activity_at or run.started_at or run.created_at
    if last_activity is None or last_activity < idle_cutoff:
        return True
    started_at = run.started_at or run.created_at
    timeout_s = max(absolute_timeout_s, _run_snapshot_timeout_s(run))
    return started_at is not None and started_at < now - timedelta(seconds=timeout_s)


@shared_task(name="lens.lensnode_cleanup", queue="lens")
def lensnode_cleanup_task():
    """Fail stale non-terminal runs that no LensNode has completed."""

    if not _is_global_task_enabled(ScheduledTask.TaskType.LENSNODE_CLEANUP):
        return 0

    record = _get_or_create_global_record(ScheduledTask.TaskType.LENSNODE_CLEANUP)
    record.last_status = ScheduledTask.Status.RUNNING
    record.last_error = ""
    record.last_run_at = timezone.now()
    record.save(update_fields=["last_status", "last_error", "last_run_at"])

    # Reap runs that went silent (idle), not ones that are simply long but
    # still streaming: a live run refreshes last_activity_at continuously,
    # so a long answer survives as long as it keeps producing output. The
    # absolute timeout is a deliberately generous runaway ceiling that
    # still bounds a run which never stops emitting; raise it if you expect
    # single answers to legitimately exceed it.
    #
    # The ceiling must not reuse lensnode.defaults.timeout: that setting is
    # the "task overtime period" default of 600s in the admin UI, so reading
    # it here killed every healthy run older than ten minutes whenever the
    # hourly cleanup pass ran. Each run already freezes its own wall-clock
    # budget on its execution snapshot, so the effective ceiling is the
    # larger of the two.
    idle_setting = GlobalSetting.objects.filter(
        key="lensnode.defaults.idle_timeout"
    ).first()
    idle_timeout_s = int(idle_setting.value if idle_setting else 300)
    ceiling_setting = GlobalSetting.objects.filter(
        key="lensnode_cleanup.run_absolute_timeout_s"
    ).first()
    try:
        absolute_timeout_s = (
            int(ceiling_setting.value)
            if ceiling_setting
            else RUN_ABSOLUTE_TIMEOUT_SECONDS
        )
    except (TypeError, ValueError):
        absolute_timeout_s = RUN_ABSOLUTE_TIMEOUT_SECONDS
    absolute_timeout_s = max(1, absolute_timeout_s)
    now = timezone.now()
    idle_cutoff = now - timedelta(seconds=idle_timeout_s)
    active_runs = list(
        Run.objects.filter(
            status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
            resume_by__isnull=True,
        )
        .select_related("execution", "protectedrunpreprocessing", "session")
        .order_by("pk")
    )
    stale_ids = [
        run.pk
        for run in active_runs
        if _run_is_stale(run, now, idle_cutoff, absolute_timeout_s)
    ]
    with transaction.atomic():
        stale_runs = []
        locked_runs = (
            Run.objects.select_for_update(of=("self",))
            .select_related("execution", "protectedrunpreprocessing", "session")
            .filter(pk__in=stale_ids)
            .order_by("pk")
        )
        for run in locked_runs:
            if _run_is_stale(run, timezone.now(), idle_cutoff, absolute_timeout_s):
                stale_runs.append(run)
        stale_ids = [run.pk for run in stale_runs]
        count = len(stale_runs)
        if count:
            from .services import fail_running_steps_for_runs, release_undispatched_run_reservations

            fail_running_steps_for_runs(stale_ids)
            Run.objects.filter(pk__in=stale_ids).update(
                status=Run.Status.FAILED,
                error="LENS_RUN_TIMEOUT",
                finished_at=now,
                updated_at=now,
            )
            for run in stale_runs:
                run.status = Run.Status.FAILED
                release_undispatched_run_reservations(run)
    if stale_runs:
        from .alerts import schedule_run_alert_evaluation

        for run in stale_runs:
            transaction.on_commit(lambda run=run: cancel_run_on_lensnode(run))
            transaction.on_commit(lambda run=run: schedule_run_alert_evaluation(run.uuid))
    # Fail awaiting-resume runs whose node never came back before the resume
    # deadline (see services.get_awaiting_resume_ttl_hours).
    with transaction.atomic():
        expired_resume_runs = list(
            Run.objects.select_for_update(of=("self",))
            .filter(
                status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
                resume_by__lt=now,
            )
            .order_by("pk")
        )
        expired_resume_ids = [run.id for run in expired_resume_runs]
        expired_count = len(expired_resume_ids)
        if expired_count:
            from .services import fail_running_steps_for_runs, release_undispatched_run_reservations

            fail_running_steps_for_runs(expired_resume_ids)
            Run.objects.filter(pk__in=expired_resume_ids).update(
                status=Run.Status.FAILED,
                error="LENSNODE_RESUME_EXPIRED",
                resume_by=None,
                finished_at=now,
                updated_at=now,
            )
            for run in expired_resume_runs:
                run.status = Run.Status.FAILED
                release_undispatched_run_reservations(run)
                transaction.on_commit(lambda run=run: cancel_run_on_lensnode(run))
    if expired_resume_runs:
        from .alerts import schedule_run_alert_evaluation

        for run in expired_resume_runs:
            schedule_run_alert_evaluation(run.uuid)
    RunExecution.objects.filter(
        run__status=Run.Status.FAILED,
        status__in=[
            RunExecution.Status.QUEUED,
            RunExecution.Status.DISPATCHED,
            RunExecution.Status.RUNNING,
        ],
    ).update(
        status=RunExecution.Status.FAILED,
        finished_at=timezone.now(),
    )
    datasource_sync_metrics = cleanup_stale_datasource_sync_tasks()

    record.last_status = ScheduledTask.Status.SUCCESS
    record.last_metrics = {
        "failed": count,
        "resume_expired": expired_count,
        "idle_timeout_s": idle_timeout_s,
        "absolute_timeout_s": absolute_timeout_s,
        "datasource_sync": datasource_sync_metrics,
    }
    record.last_run_at = timezone.now()
    record.save(update_fields=["last_status", "last_metrics", "last_run_at"])
    return count


DELEGATED_SESSION_REAP_GRACE = timedelta(hours=1)


def _reap_terminal_delegated_sessions(now=None):
    """Delete coordinating Sessions of already-terminal delegated Runs.

    Delegated Runs are transient. Their child Sessions are normally removed
    when the parent Run finishes; this sweeps children that were still active
    at that moment (cancelled, then finished later) once a short grace window
    has elapsed and every Run they own is terminal.
    """

    now = now or timezone.now()
    cutoff = now - DELEGATED_SESSION_REAP_GRACE
    terminal_statuses = [
        Run.Status.AWAITING_USER_INPUT,
        Run.Status.DONE,
        Run.Status.FAILED,
        Run.Status.CANCELLED,
    ]
    candidate_session_ids = set(
        Run.objects.filter(
            parent_run__isnull=False,
            parent_run__status__in=terminal_statuses,
            parent_run__finished_at__lt=cutoff,
        ).values_list("session_id", flat=True)
    )
    if not candidate_session_ids:
        return 0
    active_session_ids = set(
        Run.objects.filter(session_id__in=candidate_session_ids)
        .exclude(status__in=terminal_statuses)
        .values_list("session_id", flat=True)
    )
    protected_run_ids = runs_with_unreleased_reservations_and_ancestors()
    protected_session_ids = set(
        Run.objects.filter(pk__in=protected_run_ids).values_list("session_id", flat=True)
    )
    reaped_session_ids = candidate_session_ids - active_session_ids
    reaped_session_ids -= protected_session_ids
    if reaped_session_ids:
        # Runs first: ``Run.input_message`` PROTECTs the Messages that a
        # Session delete would otherwise cascade into.
        Run.objects.filter(session_id__in=reaped_session_ids).delete()
        Session.objects.filter(pk__in=reaped_session_ids).delete()
    return len(reaped_session_ids)


@shared_task(name="lens.cleanup_task_results", queue="lens")
def cleanup_task_results_task(batch_size=5000, max_batches=200):
    """Delete Celery result rows past CELERY_RESULT_EXPIRES in bounded batches."""

    from django_celery_results.models import TaskResult

    expires_s = int(getattr(settings, "CELERY_RESULT_EXPIRES", 0) or 0)
    if expires_s <= 0:
        return 0
    cutoff = timezone.now() - timedelta(seconds=expires_s)
    deleted_total = 0
    for _ in range(max_batches):
        ids = list(
            TaskResult.objects.filter(date_created__lt=cutoff)
            .values_list("pk", flat=True)[:batch_size]
        )
        if not ids:
            break
        deleted, _ = TaskResult.objects.filter(pk__in=ids).delete()
        deleted_total += deleted
        if len(ids) < batch_size:
            break
    return deleted_total


@shared_task(name="lens.run_retention", queue="lens")
def run_retention_task():
    """Celery entrypoint for deleting old terminal runs."""

    if not _is_global_task_enabled(ScheduledTask.TaskType.RUN_RETENTION):
        return 0

    record = _get_or_create_global_record(ScheduledTask.TaskType.RUN_RETENTION)
    record.last_status = ScheduledTask.Status.RUNNING
    record.last_error = ""
    record.last_run_at = timezone.now()
    record.save(update_fields=["last_status", "last_error", "last_run_at"])

    setting = GlobalSetting.objects.filter(key="retention.run_days").first()
    retention_days = setting.value if setting else 30
    cutoff = timezone.now() - timedelta(days=int(retention_days))

    try:
        reaped_delegated = _reap_terminal_delegated_sessions(now=timezone.now())

        terminal_runs = Run.objects.filter(
            status__in=[
                Run.Status.AWAITING_USER_INPUT,
                Run.Status.DONE,
                Run.Status.FAILED,
                Run.Status.CANCELLED,
            ],
            finished_at__lt=cutoff,
        ).exclude(
            pk__in=runs_with_unreleased_reservations_and_ancestors()
        )
        run_ids = list(terminal_runs.values_list("id", flat=True))
        evaluation_session_ids = list(terminal_runs.filter(
            source=Run.Source.EVALUATION, session__source=Session.Source.EVALUATION
        ).values_list("session_id", flat=True))
        run_snapshot_ids = list(
            ExecutionSnapshot.objects.filter(run_id__in=run_ids).values_list(
                "id",
                flat=True,
            )
        )
        datasource_snapshot_ids = list(
            ExecutionSnapshot.objects.filter(
                run__isnull=True,
                created_at__lt=cutoff,
            ).values_list("id", flat=True)
        )
        snapshot_ids = run_snapshot_ids + datasource_snapshot_ids
        with transaction.atomic():
            from .evaluation.engine.batch import finalize_evaluation_results_for_retention

            finalize_evaluation_results_for_retention(run_ids)
            if snapshot_ids:
                CredentialLease.objects.filter(
                    snapshot_id__in=snapshot_ids
                ).delete()
                PluginInvocation.objects.filter(
                    snapshot_id__in=snapshot_ids
                ).delete()
                ExecutionSnapshot.objects.filter(id__in=snapshot_ids).delete()

            # RunDiagnostic references its evidence with PROTECT, so deleting
            # the Run first would try to cascade into that evidence and raise
            # ProtectedError. Remove the diagnostics explicitly before the
            # runs, and keep every destructive step in one transaction so a
            # later failure cannot drop diagnostics for surviving runs.
            RunDiagnostic.objects.filter(run_id__in=run_ids).delete()

            deleted, _ = terminal_runs.delete()
            Session.objects.filter(
                id__in=evaluation_session_ids, source=Session.Source.EVALUATION, run__isnull=True
            ).delete()
    except Exception as exc:
        record.last_status = ScheduledTask.Status.FAILED
        record.last_error = f"{type(exc).__name__}: {exc}"[:2000]
        record.last_run_at = timezone.now()
        record.save(update_fields=["last_status", "last_error", "last_run_at"])
        raise

    record.last_status = ScheduledTask.Status.SUCCESS
    record.last_metrics = {
        "deleted": deleted,
        "plugin_snapshots_deleted": len(snapshot_ids),
        "retention_days": retention_days,
        "delegated_sessions_reaped": reaped_delegated,
    }
    record.last_run_at = timezone.now()
    record.save(update_fields=["last_status", "last_metrics", "last_run_at"])
    return deleted


@shared_task(name="lens.document_attachment_cleanup", queue="lens")
def document_attachment_cleanup_task():
    """Delete source files whose fixed temporary retention has elapsed."""

    from .document_attachments import cleanup_expired_document_files

    return cleanup_expired_document_files()


@shared_task(name="lens.execute_alert_diagnosis", queue="lens")
def execute_alert_diagnosis_task(diagnosis_uuid):
    """Execute one analysis under the deadline supplied by its durable job."""

    from .alert_diagnostics import execute_alert_diagnosis

    return execute_alert_diagnosis(diagnosis_uuid)


@shared_task(name="lens.dispatch_alerts", queue="lens")
def dispatch_alerts_task():
    """Recover durable occurrences and deliver a bounded batch of due alerts."""

    from .alert_diagnostics import dispatch_alert_diagnoses
    from .alerts import process_alert_outbox, reconcile_alert_sources, send_alert_delivery
    from .models import AlertDelivery

    reconcile_alert_sources()
    process_alert_outbox()
    dispatch_alert_diagnoses()
    now = timezone.now()
    exhausted = AlertDelivery.objects.filter(
        status="sending", attempts__gte=5, claimed_at__lt=now - timedelta(minutes=5)
    )
    exhausted_events = list(exhausted.values_list("event_id", flat=True))
    exhausted.update(status="failed", error_message="Delivery worker lease expired after final attempt")
    if exhausted_events:
        from .alerts import _refresh_event_status
        from .models import AlertEvent

        for event in AlertEvent.objects.filter(pk__in=exhausted_events):
            _refresh_event_status(event)
    due = AlertDelivery.objects.filter(
        Q(status="pending", next_attempt_at__lte=now)
        | Q(status="sending", claimed_at__lt=now - timedelta(minutes=5))
    ).order_by("next_attempt_at")[:25]
    for delivery_uuid in due.values_list("uuid", flat=True):
        send_alert_delivery(delivery_uuid)


@shared_task(name="lens.cleanup_chatgpt_authorizations")
def cleanup_chatgpt_authorizations():
    """Delete expired OAuth requests and unused authorization codes."""
    from lens.models import ChatGPTAuthorization

    return ChatGPTAuthorization.objects.filter(expires_at__lte=timezone.now()).delete()[0]


@shared_task(name="lens.automation_tick", ignore_result=True)
def automation_tick():
    """Dispatch tenant automation occurrences from Celery Beat."""

    from .automation import tick
    from .automation_notifications import dispatch_deliveries
    from .automation_reports import reconcile_reports

    if settings.AUTOMATION_EXECUTION_ENABLED:
        tick()
    reconcile_reports()
    dispatch_deliveries()


@shared_task(name="lens.automation_deliver", queue="lens-v2", ignore_result=True)
def automation_deliver(delivery_id):
    """Send one channel delivery, independently of the Run and other channels."""

    from .automation_notifications import deliver_once

    deliver_once(delivery_id)
