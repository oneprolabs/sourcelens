import asyncio
import copy
import hashlib
import json
import logging
import math
import re
import uuid
from datetime import timedelta
from functools import partial
from time import sleep

from asgiref.sync import async_to_sync, sync_to_async
from channels.layers import get_channel_layer
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import Count, Exists, F, Max, OuterRef, Q, prefetch_related_objects
from django.utils import timezone

from accounts.delegation import is_delegated_request
from accounts.models import AgentToken, TenantApiKey, TenantMembership, normalize_answer_language
from accounts.principals import ApiKeyPrincipal

from .assistant_lifecycle import (
    AssistantNotRunnableError,
    lock_assistant_for_new_work,
    lock_work_user,
    smart_collaboration_assistants,
)
from .attachments import (
    AttachmentError,
    attachment_data_url,
    bind_attachments_to_message,
)
from .citations import sanitize_planned_evidence, sanitize_run_citations
from .document_attachments import (
    bind_document_attachments_to_run,
    get_run_document_attachments,
    get_run_document_expectation,
    get_session_document_attachments,
    set_run_document_expectation,
)
from .environment_variables import (
    declared_environment_references,
    expand_environment_references,
)
from .execution_profiles import (
    ACP_REPORT,
    EXECUTION_PROFILES,
    STANDARD,
    TESTPLANIT_PACKAGE,
    TESTPLANIT_REPORT,
    build_report_acp_resources,
    execution_profile,
    report_node_supported,
    run_uses_report_delivery,
    testplanit_github_environment,
    testplanit_report_skill,
)
from .lensnode_auth import hash_lensnode_token, requires_protected_run_start, sign_protected_run_start
from .llm import (
    VISION_SUPPORTED,
    model_supports_vision,
    run_completion,
    run_completion_multimodal,
)
from .model_scope import default_model_ref
from .models import (
    Assistant,
    ChatGPTInvocation,
    DataSourceDeployment,
    EnvironmentVariableSet,
    GlobalSetting,
    LensNode,
    Message,
    MessageAttachment,
    ProtectedRunPreprocessing,
    ProtectedRunStart,
    Run,
    RunDispatchAttempt,
    RunExecution,
    RunOutputFile,
    RunStopConfirmation,
    RunTenantReservation,
    RunStep,
    RunTraceExport,
    RuntimeConnection,
    Session,
)
from .node_access import nodes_available_to_tenant
from .plugins.decisions import (
    default_control_gates,
    resolve_decision_analyses,
    resolve_decision_gates,
)
from .plugins.registry import RETIRED_PLUGIN_KEYS, installed_plugin
from .routing_descriptions import build_routing_description
from .runtime_capabilities import SNAPSHOT_KEY, frozen_runtime, match_runtime, runtime_requirement
from .runtime_catalog import (
    INSTANCE_MANAGED,
    execution_profile_for_snapshot,
    missing_platform_model_error,
    resolve_execution_profile,
)
from .runtime_connections import (
    CONNECTION_UNAVAILABLE,
    SUBSCRIPTION_LABEL,
    SUBSCRIPTION_MODEL_UNAVAILABLE,
    SUBSCRIPTION_SCOPE,
    SUBSCRIPTION_UNAVAILABLE,
    admitted_runtime,
    connection_allows_run,
    is_subscription_node,
    is_subscription_snapshot,
    subscription_authorization,
    subscription_default_model,
    subscription_model_options,
)
from .runtime_events import public_step_detail, sanitize_termination_detail
from .session_lifecycle import lock_active_session
from .session_titles import fallback_session_title
from .trace_context import root_observation_id_for_run, trace_id_for_run

logger = logging.getLogger(__name__)

TERMINAL_RUN_STATUSES = {
    Run.Status.AWAITING_USER_INPUT,
    Run.Status.DONE,
    Run.Status.FAILED,
    Run.Status.CANCELLED,
}
# The async SSE stream mirrors live answer content from a cache key that the
# control-plane consumer refreshes on every output frame, so tokens reach the
# client at low latency without polling the database. Status, steps, and
# terminal state are still reconciled from the database on a slower cadence,
# which also repairs any mirror update that was missed. The sync fallback
# below keeps polling the database directly.
STREAM_POLL_INTERVAL_SECONDS = 0.3
STREAM_LIVE_POLL_INTERVAL_SECONDS = 0.03
STREAM_STATE_POLL_INTERVAL_SECONDS = 0.25
STREAM_PING_INTERVAL_SECONDS = 15
RUN_LIVE_CACHE_TTL_SECONDS = 300

BUSY_RETRY_INTERVAL_S = 5
BUSY_RETRY_WINDOW_S = 120
DOCUMENT_ATTACHMENT_CAPABILITY = "run_document_attachments"
RUN_CHECKPOINT_RESUME_CAPABILITY = "run_checkpoint_resume"
RUN_CHECKPOINT_TTL_HOURS_CAPABILITY = "run_checkpoint_ttl_hours"
RUN_ADMISSION_CHECKPOINT_CAPABILITY = "run_admission_checkpoint_v1"

HISTORY_MAX_PAIRS = 20
HISTORY_MAX_MESSAGE_CHARS = 2000
CLARIFICATION_MAX_PAIRS = 5
CLARIFICATION_MAX_ANSWER_CHARS = 4000
HISTORY_MAX_TOTAL_CHARS = 32000
CLARIFICATION_MAX_ORIGINAL_CHARS = HISTORY_MAX_TOTAL_CHARS
CLARIFICATION_MAX_PROMPT_CHARS = 20000
HISTORY_ARTIFACT_MAX_FILES = 3
MAX_DELEGATION_DEPTH = 3
MAX_SUBAGENTS_PER_RUN = 8

QUERY_REWRITE_HISTORY_TURNS = 3
QUERY_REWRITE_MAX_CHARS = 400


def get_history_budget():
    """Return the conversation history replay budget.

    Admin-tunable via the GlobalSetting key ``lens.history_budget`` holding
    a JSON object with optional ``pairs``, ``message_chars``, and
    ``total_chars`` keys. Missing or invalid values fall back to the module
    defaults so a bad setting can never break history replay.
    """

    setting = GlobalSetting.objects.filter(key="lens.history_budget").first()
    value = setting.value if setting else {}
    if not isinstance(value, dict):
        value = {}
    return {
        "pairs": _bounded_int(value, "pairs", HISTORY_MAX_PAIRS, 1, 20),
        "message_chars": _bounded_int(
            value,
            "message_chars",
            HISTORY_MAX_MESSAGE_CHARS,
            200,
            20000,
        ),
        "total_chars": _bounded_int(
            value,
            "total_chars",
            HISTORY_MAX_TOTAL_CHARS,
            500,
            100000,
        ),
    }


def _bounded_int(mapping, key, default, minimum, maximum):
    """Return an int setting clamped to a safe range, or the default."""

    try:
        value = int(mapping.get(key) or default)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(value, maximum))


QUERY_REWRITE_SYSTEM = (
    "You rewrite a user's latest question into ONE concise, self-contained "
    "search query for a document and code knowledge base. Resolve pronouns "
    'and references ("it", "that", "the above") using the conversation. '
    "Keep entity, product, feature and command names. Prefer the terminology "
    "the documents likely use, and fix obvious typos or homophones toward the "
    "domain term. If the question is already clear and self-contained, return "
    "it unchanged. Answer in the SAME language as the question. Output ONLY "
    "the rewritten query text — no quotes, no explanation."
)


MULTIMODAL_INTENT_MAX_CHARS = 600
MULTIMODAL_INTENT_SYSTEM = (
    "You analyze a user's troubleshooting question that includes one or "
    "more screenshots/images plus text. Combine both into ONE concise, "
    "self-contained query for a code and document knowledge base. "
    "Transcribe any error messages, stack traces, log lines, identifiers, "
    "component or file names, and visible UI state from the images into "
    "text, and merge them with the user's wording. Resolve references "
    '("it", "this error", "the above") using the conversation. Keep '
    "entity, product, feature and command names. Answer in the SAME "
    "language as the question. Output ONLY the resulting query text — no "
    "quotes, no explanation."
)


class LensNodeDispatchError(RuntimeError):
    """Raised when a run cannot be dispatched to its LensNode."""


class MultimodalPreprocessingError(RuntimeError):
    """Raised when image preprocessing cannot produce a safe query."""

    code = "IMAGE_PREPROCESSING_FAILED"

    def __init__(self, reason):
        self.reason = reason
        self.code = {
            "ATTACHMENT_UNREADABLE": "IMAGE_ATTACHMENT_UNREADABLE",
            "MODEL_NOT_VISION_CAPABLE": "MODEL_NOT_VISION_CAPABLE",
            "VISION_MODEL_NOT_CONFIGURED": "VISION_MODEL_NOT_CONFIGURED",
            "PROVIDER_QUOTA_EXCEEDED": "VISION_PROVIDER_QUOTA_EXCEEDED",
            "PROVIDER_UNAVAILABLE": "VISION_PROVIDER_UNAVAILABLE",
            "MODEL_CONFIGURATION_INVALID": ("VISION_MODEL_CONFIGURATION_INVALID"),
        }.get(reason, "IMAGE_PREPROCESSING_FAILED")
        super().__init__(self.code)


def lensnode_group_name(lensnode_uuid):
    """Return the Channels group name for a LensNode."""

    return f"lens.lensnode.{lensnode_uuid}"


def protected_run_start_group_name(lensnode_uuid):
    """Keep protected starts off the group consumed by legacy sockets."""

    return f"lens.lensnode.runs.v2.{lensnode_uuid}"


def run_live_cache_key(run_uuid):
    """Return the cache key mirroring a Run's live output content."""

    return f"lens:run-live:{run_uuid}"


def invalidate_skill_cache(skill_uuid):
    """Ask every online LensNode to remove one Skill cache directory."""

    channel_layer = get_channel_layer()
    if channel_layer is None:
        logger.warning(
            "Cannot invalidate Skill cache %s without a channel layer.",
            skill_uuid,
        )
        return

    nodes = LensNode.objects.filter(
        status=LensNode.Status.ONLINE,
        enrollment_status__in=LensNode.approved_statuses(),
        token_revoked=False,
    ).values_list("uuid", flat=True)
    for lensnode_uuid in nodes:
        try:
            async_to_sync(channel_layer.group_send)(
                lensnode_group_name(lensnode_uuid),
                {
                    "type": "lensnode.command",
                    "payload": {
                        "type": "skill_cache_invalidate",
                        "skill_uuid": str(skill_uuid),
                    },
                },
            )
        except Exception:
            logger.exception(
                "Failed to invalidate Skill cache %s on LensNode %s.",
                skill_uuid,
                lensnode_uuid,
            )


LENSNODE_DISCONNECT_GRACE_SECONDS_DEFAULT = 180


def get_lensnode_disconnect_grace_seconds():
    """Return how long a disconnected node keeps its runs before they fail.

    A blue/green API deploy recycles the container a node is connected to, so
    a WebSocket drop is not proof the node's in-flight runs failed — the node
    reconnects on an interval. Only a node still gone after this window has its
    RUNNING/STREAMING runs marked failed (see
    lens.tasks.check_lensnode_disconnect_grace_period). Admin-tunable via the
    GlobalSetting key ``lensnode.disconnect_grace_s``.
    """

    setting = GlobalSetting.objects.filter(key="lensnode.disconnect_grace_s").first()
    try:
        value = int(
            setting.value if setting else LENSNODE_DISCONNECT_GRACE_SECONDS_DEFAULT
        )
    except (TypeError, ValueError):
        return LENSNODE_DISCONNECT_GRACE_SECONDS_DEFAULT
    return max(1, value)


def schedule_lensnode_disconnect_grace_check(lensnode_uuid, disconnected_at):
    """Schedule the one-shot check that fails a node's runs if it stays gone
    past the grace window.

    Kept here (not in the consumer) so the scheduling policy is a service, not
    transport logic. Uses a Celery countdown task, not an in-process timer: the
    API process itself is what gets recycled on a blue/green switch, so an
    asyncio timer would die with it — the Celery worker is a separate process.
    disconnected_at pins the check to this disconnect episode.

    apply_async talks to the broker; wrap it so a broker hiccup at disconnect
    time can't raise out of the consumer's disconnect() — the periodic idle
    reaper (lens.lensnode_cleanup) remains the backstop for a genuinely dead
    node whose check never got scheduled.
    """

    from .tasks import check_lensnode_disconnect_grace_period

    grace_s = get_lensnode_disconnect_grace_seconds()
    try:
        check_lensnode_disconnect_grace_period.apply_async(
            args=[str(lensnode_uuid), disconnected_at.isoformat()],
            countdown=grace_s,
        )
    except Exception:
        logger.exception(
            "Failed to schedule disconnect grace check for lensnode %s; "
            "its runs will be reaped by the idle sweep instead",
            lensnode_uuid,
        )


AWAITING_RESUME_TTL_HOURS = 24


def get_awaiting_resume_ttl_hours(lensnode=None):
    """Return how long an orphaned run waits for its node to come back.

    Admin-tunable via the GlobalSetting key ``lensnode.resume_ttl_h``. Once
    the deadline passes, the run is failed by the idle sweep instead of
    waiting indefinitely for a node that may never return. The deadline is
    capped by the node's advertised local checkpoint retention so the control
    plane never promises a resume after the checkpoint may have been deleted.
    """

    setting = GlobalSetting.objects.filter(key="lensnode.resume_ttl_h").first()
    try:
        value = int(setting.value if setting else AWAITING_RESUME_TTL_HOURS)
    except (TypeError, ValueError):
        value = AWAITING_RESUME_TTL_HOURS
    labels = lensnode.labels if lensnode else {}
    try:
        node_ttl = float(
            labels.get(
                RUN_CHECKPOINT_TTL_HOURS_CAPABILITY,
                AWAITING_RESUME_TTL_HOURS,
            )
            if isinstance(labels, dict)
            else AWAITING_RESUME_TTL_HOURS
        )
    except (TypeError, ValueError):
        node_ttl = AWAITING_RESUME_TTL_HOURS
    if not math.isfinite(node_ttl):
        node_ttl = AWAITING_RESUME_TTL_HOURS
    return min(max(1, value), max(1, node_ttl))


def get_run_resume_deadline(run, now=None):
    """Bound checkpoint retention by the Run's original wall-clock budget."""

    current = now or timezone.now()
    ttl_deadline = current + timedelta(
        hours=get_awaiting_resume_ttl_hours(run.lensnode)
    )
    if run.started_at is None:
        return ttl_deadline
    try:
        execution = run.execution
    except RunExecution.DoesNotExist:
        return ttl_deadline
    timeout_s = execution.run_timeout_s
    if not timeout_s:
        timeout_s = run_timeout_for_rounds(execution.agent_rounds)
    run_deadline = run.started_at + timedelta(seconds=timeout_s)
    return min(ttl_deadline, run_deadline)


def schedule_awaiting_run_expiration(run_uuid, resume_by):
    """Schedule precise expiry for one checkpoint-resumable Run."""

    from .tasks import expire_awaiting_run

    countdown_s = max((resume_by - timezone.now()).total_seconds(), 0)
    try:
        expire_awaiting_run.apply_async(
            args=[str(run_uuid)],
            countdown=countdown_s,
        )
    except Exception:
        logger.exception(
            "Failed to schedule awaiting-resume expiration for run %s; "
            "it will be reaped by the idle sweep instead",
            run_uuid,
        )


def fail_active_runs_for_lensnode(lensnode_uuid):
    """Fail active runs when their node cannot provide durable resume."""

    now = timezone.now()
    with transaction.atomic():
        runs = list(
            Run.objects.select_for_update(of=("self",))
            .filter(
                lensnode__uuid=lensnode_uuid,
                status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
            )
            .exclude(protectedrunpreprocessing__admission_id=F("admission_id"))
            .order_by("pk")
        )
        if not runs:
            return 0
        run_ids = [run.id for run in runs]
        Run.objects.filter(id__in=run_ids).update(
            status=Run.Status.FAILED,
            error="LENSNODE_DISCONNECTED",
            resume_by=None,
            finished_at=now,
            updated_at=now,
        )
        RunExecution.objects.filter(
            run_id__in=run_ids,
            status__in=[RunExecution.Status.QUEUED, RunExecution.Status.DISPATCHED, RunExecution.Status.RUNNING],
        ).update(status=RunExecution.Status.FAILED, finished_at=now)
        for run in runs:
            run.status = Run.Status.FAILED
            release_undispatched_run_reservations(run)
        fail_running_steps_for_runs(run_ids)
    from .alerts import schedule_run_alert_evaluation

    for run in runs:
        schedule_run_alert_evaluation(run.uuid)
    return len(run_ids)


def mark_active_runs_awaiting_resume(lensnode_uuid):
    """Mark a confirmed-gone node's active runs as awaiting resume.

    Called from the grace-period check once a node is confirmed still gone
    (see lens.tasks.check_lensnode_disconnect_grace_period), NOT directly on
    every disconnect — a brief drop during a blue/green switch must not fail
    runs the node is still executing and will report on reconnect. The
    status=RUNNING/STREAMING filter is itself the guard against a run that
    finished (left those states) while the node was reconnecting.

    Waiting is represented by RUNNING plus a non-null resume_by deadline.
    Older application versions therefore continue to count the Run as active
    during a blue/green rollback instead of silently ignoring a new status.
    """

    lensnode = LensNode.objects.filter(uuid=lensnode_uuid).first()
    if not supports_run_checkpoint_resume(lensnode):
        return fail_active_runs_for_lensnode(lensnode_uuid)

    now = timezone.now()
    runs = list(
        Run.objects.filter(
            lensnode__uuid=lensnode_uuid,
            status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
        ).exclude(protectedrunpreprocessing__admission_id=F("admission_id"))
        .select_related("execution", "lensnode").order_by("pk")
    )
    if not runs:
        return 0
    updated_ids = []
    expired_ids = []
    expired_uuids = []
    scheduled_expirations = []
    for run in runs:
        resume_by = get_run_resume_deadline(run, now=now)
        updates = {
            "status": Run.Status.RUNNING,
            "resume_by": resume_by,
            "updated_at": now,
        }
        if resume_by <= now:
            updates.update(
                status=Run.Status.FAILED,
                error="LENSNODE_RESUME_EXPIRED",
                resume_by=None,
                finished_at=now,
            )
        with transaction.atomic():
            active = Run.objects.filter(
                id=run.id,
                admission_id=run.admission_id,
                status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
            )
            updated = active.update(**updates)
            if updated:
                if resume_by <= now:
                    run.status = Run.Status.FAILED
                    release_undispatched_run_reservations(run)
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
        if not updated:
            continue
        updated_ids.append(run.id)
        if resume_by <= now:
            expired_ids.append(run.id)
            expired_uuids.append(run.uuid)
        else:
            scheduled_expirations.append((run.uuid, resume_by))
    if expired_ids:
        from .alerts import schedule_run_alert_evaluation

        for run_uuid in expired_uuids:
            schedule_run_alert_evaluation(run_uuid)
    for run_uuid, resume_by in scheduled_expirations:
        transaction.on_commit(
            lambda run_uuid=run_uuid, resume_by=resume_by: schedule_awaiting_run_expiration(run_uuid, resume_by)
        )
    return len(updated_ids)


def _requeue_unstarted_run(run, execution, now, *, preprocessing=None):
    """Retire the old admission under the Run lock before publishing a retry."""

    protected = requires_protected_run_start(run.lensnode.auth_token_hash)
    if preprocessing is None and ProtectedRunPreprocessing.objects.filter(run=run).exists():
        # Reconnect cannot replace an admission owned by the preprocessing scanner.
        return False
    if protected and any(
        not _is_unclaimed_protected_dispatch(attempt)
        for attempt in RunDispatchAttempt.objects.filter(run=run)
    ):
        # No admitted frame does not imply that the signed command never started.
        return False
    run.status = Run.Status.QUEUED
    run.resume_by = None
    run.last_activity_at = now
    run.error = ""
    run.outcome = ""
    run.termination_detail = {}
    run.admission_id = None
    run.save(
        update_fields=[
            "status", "resume_by", "last_activity_at", "error", "outcome",
            "termination_detail", "admission_id", "updated_at",
        ]
    )
    release_undispatched_run_reservations(run)
    execution.status = RunExecution.Status.QUEUED
    execution.dispatch_id = None
    execution.admitted_at = None
    execution.checkpoint_ready_at = None
    execution.save(update_fields=["status", "dispatch_id", "admitted_at", "checkpoint_ready_at"])
    expected_count = preprocessing.expected_document_count if preprocessing is not None else None
    if protected and expected_count is None:
        frozen_count = (execution.runtime_snapshot or {}).get("document_attachment_count")
        if type(frozen_count) is int and frozen_count >= 0:
            expected_count = frozen_count
    if expected_count is None:
        expected_count = get_run_document_expectation(run.uuid)
    _schedule_answer_run_enqueue(run, expected_count if expected_count is not None else -1)
    return True


def resume_awaiting_run(run_id):
    """Resume one parked Run when its LensNode is online and compatible."""

    with transaction.atomic():
        run = (
            Run.objects.select_related(
                "execution",
                "input_message",
                "lensnode",
            )
            .select_for_update(of=("self",))
            .filter(id=run_id)
            .first()
        )
        if (
            run is None
            or run.lensnode is None
            or run.lensnode.status != LensNode.Status.ONLINE
            or run.status not in [Run.Status.RUNNING, Run.Status.STREAMING]
            or run.resume_by is None
            or run.resume_by <= timezone.now()
        ):
            return False
        if run.tenant_id != run.session.tenant_id or not nodes_available_to_tenant(run.tenant_id).filter(
            pk=run.lensnode_id
        ).exists():
            return False
        execution = RunExecution.objects.select_for_update().get(run=run)
        if not _matches_runtime_for_recovery(run, execution, run.lensnode):
            return False
        now = timezone.now()
        if execution.status in [
            RunExecution.Status.QUEUED,
            RunExecution.Status.DISPATCHED,
        ]:
            return _requeue_unstarted_run(run, execution, now)
        if execution.status != RunExecution.Status.RUNNING:
            return False
        if not supports_run_checkpoint_resume(run.lensnode):
            return False
        if (
            supports_run_admission_checkpoint(run.lensnode)
            and execution.checkpoint_ready_at is None
        ):
            return False
        run.status = Run.Status.STREAMING
        run.last_activity_at = now
        run.save(update_fields=["status", "last_activity_at", "updated_at"])
        execution.dispatch_id = uuid.uuid4()
        if not _stage_protected_checkpoint_resume(run, execution):
            execution.save(update_fields=["dispatch_id"])
            dispatch_id = execution.dispatch_id
            transaction.on_commit(
                lambda: dispatch_run_to_lensnode(
                    run,
                    run_execution_question(run),
                    resume=True,
                    dispatch_id=dispatch_id,
                )
            )
    return True


def resume_awaiting_runs_for_lensnode(
    lensnode_uuid,
    reported_active_run_uuids=(),
    connection_id=None,
):
    """Re-dispatch a reconnected node's awaiting-resume runs.

    Runs whose node died mid-answer keep RUNNING plus a resume deadline, with
    their checkpoints preserved on the node's workspace volume. When the node
    reconnects (fresh hello), each such run is dispatched again with the
    same run_uuid; the node's checkpointer resumes the run from its last
    checkpoint instead of starting over.

    Runs reported active by the reconnecting node are not re-dispatched. This
    includes both executions that survived the connection drop and completed
    runs whose durable terminal frame is still waiting in the node outbox.
    A failed dispatch is unexpected; the run is kept waiting so a later
    reconnect retries it.
    """

    reported_active = {str(run_uuid) for run_uuid in reported_active_run_uuids or ()}
    lensnode = LensNode.objects.filter(uuid=lensnode_uuid).first()
    if lensnode is None:
        return 0

    report_at = lensnode.updated_at
    awaiting_status = (
        Q(status=Run.Status.RUNNING)
        | Q(
            status=Run.Status.STREAMING,
            last_activity_at__lt=report_at,
        )
        | Q(
            status=Run.Status.STREAMING,
            last_activity_at__isnull=True,
        )
    )
    run_ids = (
        Run.objects.filter(
            lensnode__uuid=lensnode_uuid,
            resume_by__gt=timezone.now(),
        )
        .exclude(uuid__in=reported_active)
        .filter(awaiting_status)
        .values_list("id", flat=True)
    )
    recovered = 0
    for run_id in run_ids:
        try:
            with transaction.atomic():
                if connection_id is not None:
                    node_lock = {"no_key": True} if connection.vendor == "postgresql" else {}
                    lensnode = LensNode.objects.select_for_update(**node_lock).filter(uuid=lensnode_uuid).first()
                    if lensnode is None or lensnode.connection_id != connection_id:
                        return recovered
                run = (
                    Run.objects.select_related(
                        "execution",
                        "input_message",
                    )
                    .select_for_update(of=("self",))
                    .filter(
                        id=run_id,
                        lensnode__uuid=lensnode_uuid,
                    )
                    .first()
                )
                claimed_on_current_report = bool(
                    run is not None
                    and run.status == Run.Status.STREAMING
                    and (
                        run.last_activity_at is None
                        or run.last_activity_at >= report_at
                    )
                )
                if (
                    run is None
                    or run.status not in [Run.Status.RUNNING, Run.Status.STREAMING]
                    or claimed_on_current_report
                    or run.resume_by is None
                    or run.resume_by <= timezone.now()
                ):
                    continue
                if run.tenant_id != run.session.tenant_id or not nodes_available_to_tenant(run.tenant_id).filter(
                    pk=run.lensnode_id
                ).exists():
                    continue
                now = timezone.now()
                execution = (
                    RunExecution.objects.select_for_update().filter(run=run).first()
                )
                if execution is None:
                    continue
                if execution.status in [
                    RunExecution.Status.QUEUED,
                    RunExecution.Status.DISPATCHED,
                ]:
                    if _matches_runtime_for_recovery(run, execution, lensnode) and _requeue_unstarted_run(
                        run, execution, now,
                    ):
                        logger.warning(
                            "never-admitted run requeued run_uuid=%s lensnode_uuid=%s",
                            run.uuid,
                            lensnode_uuid,
                        )
                        recovered += 1
                    continue
                if execution.status != RunExecution.Status.RUNNING:
                    continue
                if not supports_run_checkpoint_resume(lensnode):
                    run.status = Run.Status.FAILED
                    run.error = "LENSNODE_RESUME_UNSUPPORTED"
                    run.resume_by = None
                    run.finished_at = now
                    run.save(
                        update_fields=[
                            "status",
                            "error",
                            "resume_by",
                            "finished_at",
                            "updated_at",
                        ]
                    )
                    execution.status = RunExecution.Status.FAILED
                    execution.finished_at = now
                    execution.save(update_fields=["status", "finished_at"])
                    fail_running_steps_for_runs([run.id])
                    from .alerts import schedule_run_alert_evaluation

                    schedule_run_alert_evaluation(run.uuid)
                    logger.error(
                        "run resume rejected run_uuid=%s lensnode_uuid=%s "
                        "reason=LENSNODE_RESUME_UNSUPPORTED",
                        run.uuid,
                        lensnode_uuid,
                    )
                    continue
                if not _matches_runtime_for_recovery(run, execution, lensnode):
                    continue
                if (
                    supports_run_admission_checkpoint(lensnode)
                    and execution.checkpoint_ready_at is None
                ):
                    # The node admitted the run but has not published its
                    # durable checkpoint yet (e.g. a cold-start model/KB
                    # load). Keep it parked rather than failing: the run is
                    # still being prepared, and resuming without a
                    # checkpoint is unsafe. The checkpoint-ready
                    # acknowledgement clears resume_by and the node carries
                    # on with the run; the awaiting-resume deadline bounds
                    # the wait if the checkpoint never arrives.
                    logger.info(
                        "run resume deferred until checkpoint ready "
                        "run_uuid=%s lensnode_uuid=%s",
                        run.uuid,
                        lensnode_uuid,
                    )
                    continue
                previous_status, previous_activity = run.status, run.last_activity_at
                run.status = Run.Status.STREAMING
                run.last_activity_at = now
                run.save(update_fields=["status", "last_activity_at", "updated_at"])
                execution.dispatch_id = uuid.uuid4()
                if not _stage_protected_checkpoint_resume(run, execution):
                    execution.save(update_fields=["dispatch_id"])
                    transaction.on_commit(
                        lambda run_uuid=run.uuid, dispatch_id=execution.dispatch_id, claimed_at=now,
                        previous_status=previous_status, previous_activity=previous_activity: _dispatch_resumed_run(
                            run_uuid, dispatch_id, claimed_at, previous_status, previous_activity,
                        )
                    )
        except Exception:
            logger.exception(
                "run %s: resume dispatch failed; keeping it awaiting",
                run_id,
            )
            continue
        logger.info(
            "run resume attempted run_uuid=%s lensnode_uuid=%s " "dispatch_id=%s",
            run.uuid,
            lensnode_uuid,
            execution.dispatch_id,
        )
        recovered += 1
    return recovered


def _matches_runtime_for_recovery(run, execution, node):
    """Keep the original admission parked when its frozen runtime cannot run."""

    snapshot = execution.runtime_snapshot or {}
    try:
        validate_runtime_dispatch(run, node, snapshot, resume=execution.status == RunExecution.Status.RUNNING)
    except LensNodeDispatchError:
        return False
    return snapshot[SNAPSHOT_KEY]["task"] == execution.task


def _stage_protected_checkpoint_resume(run, execution):
    """Keep the new dispatch identity and its start intent in the same transaction."""

    if not requires_protected_run_start(run.lensnode.auth_token_hash):
        return False
    execution.admitted_at = None
    execution.save(update_fields=["dispatch_id", "admitted_at"])
    run.execution = execution
    dispatch_run_to_lensnode(run, run_execution_question(run), resume=True, dispatch_id=execution.dispatch_id)
    return True


def _dispatch_resumed_run(run_uuid, dispatch_id, claimed_at, previous_status, previous_activity):
    """Dispatch a committed resume and restore an unchanged claim on failure."""

    run = Run.objects.select_related("session", "session__assistant", "lensnode", "execution").get(uuid=run_uuid)
    try:
        dispatch_run_to_lensnode(run, run_execution_question(run), resume=True, dispatch_id=dispatch_id)
    except Exception:
        Run.objects.filter(
            uuid=run_uuid,
            status=Run.Status.STREAMING,
            last_activity_at=claimed_at,
            resume_by__isnull=False,
            execution__dispatch_id=dispatch_id,
        ).update(status=previous_status, last_activity_at=previous_activity, updated_at=timezone.now())
        raise


def fail_running_steps_for_runs(run_ids, status=RunStep.Status.FAILED):
    """Finalize in-flight steps for runs failed outside the step context.

    Out-of-band failure paths (lensnode disconnect, orphan reconcile, idle
    sweep) update the Run row directly, so their RUNNING RunStep rows would
    otherwise stay RUNNING forever and disagree with the terminal Run state.
    The caller may use ``DONE`` when the out-of-band terminal result succeeded.
    """

    return RunStep.objects.filter(
        run_id__in=run_ids,
        status=RunStep.Status.RUNNING,
    ).update(status=status, updated_at=timezone.now())


RECONCILE_GRACE_SECONDS = 60
RECONCILE_CONFIRM_GRACE_SECONDS_DEFAULT = 10


def get_reconcile_confirm_grace_seconds():
    """Return how long a reconnect-unreported run waits before being failed.

    A node's ``hello`` on reconnect reports its currently in-flight runs, but
    LensNode redelivers ``run_done`` at-least-once through a durable outbox
    (``LensNodeClient._send_loop``) — a run that finished during the drop is
    legitimately absent from that snapshot while its already-computed answer
    is still safely queued for delivery. Failing it immediately discards a
    correct answer that was moments from arriving. This window gives the
    normal completion path a chance to land first (see
    lens.tasks.confirm_reconcile_orphan). Admin-tunable via the GlobalSetting
    key ``lensnode.reconcile_confirm_grace_s``.
    """

    setting = GlobalSetting.objects.filter(
        key="lensnode.reconcile_confirm_grace_s"
    ).first()
    try:
        value = int(
            setting.value if setting else RECONCILE_CONFIRM_GRACE_SECONDS_DEFAULT
        )
    except (TypeError, ValueError):
        return RECONCILE_CONFIRM_GRACE_SECONDS_DEFAULT
    return max(1, value)


def schedule_reconcile_orphan_confirmation(
    run_uuid,
    minimum_countdown_s=0,
    admission_id=None,
    dispatch_id=None,
    lensnode_uuid=None,
    connection_id=None,
    last_activity_at=None,
):
    """Schedule the delayed check that fails a run if it's still non-terminal.

    Called from reconcile_lensnode_active_runs for each candidate instead of
    failing it inline, so a run that legitimately finished during the drop
    gets a chance to reach a terminal state through the normal completion
    path (see get_reconcile_confirm_grace_seconds) before being written off.

    apply_async talks to the broker; wrap it so a broker hiccup can't raise
    out of the consumer's hello handler — the periodic idle reaper
    (lens.lensnode_cleanup) remains the backstop if scheduling fails.
    """

    from .tasks import confirm_reconcile_orphan

    countdown_s = max(
        get_reconcile_confirm_grace_seconds(),
        minimum_countdown_s,
    )
    try:
        confirm_reconcile_orphan.apply_async(
            args=[str(run_uuid)],
            kwargs={
                "expected_admission_id": str(admission_id) if admission_id else None,
                "expected_dispatch_id": str(dispatch_id) if dispatch_id else None,
                "expected_lensnode_uuid": str(lensnode_uuid) if lensnode_uuid else None,
                "expected_connection_id": connection_id,
                "expected_last_activity_at": last_activity_at.isoformat() if last_activity_at else None,
            },
            countdown=countdown_s,
        )
    except Exception:
        logger.exception(
            "Failed to schedule reconcile-orphan confirmation for run %s; "
            "it will be reaped by the idle sweep instead",
            run_uuid,
        )


def reconcile_lensnode_active_runs(lensnode_uuid, active_run_uuids, connection_id=None):
    """Schedule an orphan check for this node's runs it is no longer running.

    On (re)connect a LensNode reports the runs it is actively executing. A
    RUNNING/STREAMING run assigned to the node that the node does not claim
    is a candidate orphan (e.g. the control plane restarted mid-answer and
    the terminal frame was delayed on the dropped socket) — but LensNode
    redelivers at-least-once on reconnect, so a run that just finished is
    legitimately unreported while its result is still in flight. Rather than
    failing candidates inline, this schedules a delayed confirmation per
    candidate so the normal completion path gets a chance to resolve it
    first (see schedule_reconcile_orphan_confirmation). A run that was just
    dispatched is checked only after it reaches the age guard, so a fast node
    restart cannot make it disappear from both reconciliation and resume.
    """

    active = {str(value) for value in (active_run_uuids or [])}
    now = timezone.now()
    with transaction.atomic():
        node_lock = {"no_key": True} if connection.vendor == "postgresql" else {}
        lensnode = LensNode.objects.select_for_update(**node_lock).filter(uuid=lensnode_uuid).first()
        if lensnode is None or (connection_id is not None and lensnode.connection_id != connection_id):
            return 0
        now = timezone.now()
        Run.objects.filter(
            lensnode=lensnode,
            uuid__in=active,
            status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
        ).update(last_activity_at=now)
        candidates = Run.objects.filter(
            lensnode=lensnode,
            status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
            execution__status__in=[RunExecution.Status.DISPATCHED, RunExecution.Status.RUNNING],
            resume_by__isnull=True,
        ).exclude(uuid__in=active)
        if not supports_run_checkpoint_resume(lensnode):
            age_cutoff = now - timedelta(seconds=RECONCILE_GRACE_SECONDS)
            candidates = candidates.filter(Q(started_at__isnull=True) | Q(started_at__lte=age_cutoff))
        candidates = list(candidates.values_list(
            "uuid", "started_at", "admission_id", "execution__dispatch_id", "last_activity_at"
        ))
    count = 0
    for run_uuid, started_at, admission_id, dispatch_id, last_activity_at in candidates:
        run_age_s = (
            max((now - started_at).total_seconds(), 0) if started_at is not None else 0
        )
        transaction.on_commit(
            partial(
                schedule_reconcile_orphan_confirmation,
                run_uuid,
                minimum_countdown_s=max(RECONCILE_GRACE_SECONDS - run_age_s, 0),
                admission_id=admission_id,
                dispatch_id=dispatch_id,
                lensnode_uuid=lensnode_uuid,
                connection_id=connection_id,
                last_activity_at=last_activity_at,
            )
        )
        count += 1
    return count


def _next_sequence(session):
    """Return next message sequence for a session."""

    last_sequence = session.message_set.aggregate(Max("sequence"))["sequence__max"]
    return (last_sequence or 0) + 1


def _attachment_name_tokens(name):
    """Return normalized searchable tokens from an attachment name."""

    return {token.lower() for token in re.split(r"[^\w]+", name or "") if token}


def _clearly_referenced_attachment_kind(question):
    """Return the kind of attachment clearly referenced by the question."""

    lowered = (question or "").lower()
    english_prefix = (
        r"(?:this|that|(?:the\s+)?previous|earlier|uploaded|attached)"
    )
    if re.search(
        rf"\b{english_prefix}\s+(?:image|picture|photo)\b",
        lowered,
    ):
        return "image"
    if re.search(
        rf"\b{english_prefix}\s+(?:document|file|pdf|docx|xlsx|pptx)\b",
        lowered,
    ):
        return "document"
    chinese_reference = any(
        marker in lowered
        for marker in (
            "这张",
            "这个",
            "这份",
            "该",
            "那张",
            "那个",
            "之前",
            "刚才",
            "上一个",
            "上述",
            "上传的",
        )
    )
    if chinese_reference and any(
        marker in lowered for marker in ("图片", "图像", "照片")
    ):
        return "image"
    if chinese_reference and any(
        marker in lowered
        for marker in ("文档", "文件", "pdf", "docx", "xlsx", "pptx")
    ):
        return "document"
    return None


def select_session_attachment_context(session, question, explicit_uuids=None):
    """Select current or clearly referenced attachments for a new Run."""

    explicit = {str(value) for value in explicit_uuids or []}
    images = list(
        MessageAttachment.objects.filter(session=session).order_by(
            "-created_at",
            "-pk",
        )
    )
    documents = get_session_document_attachments(session.uuid)
    candidates = [
        {
            "uuid": str(item.uuid),
            "kind": "image",
            "name": item.original_name,
            "created_at": item.created_at,
        }
        for item in images
    ] + [
        {
            "uuid": item["uuid"],
            "kind": "document",
            "name": item["original_name"],
            "created_at": item.get("created_at", ""),
        }
        for item in documents
    ]
    selected = [item for item in candidates if item["uuid"] in explicit]
    historical = [item for item in candidates if item["uuid"] not in explicit]
    if explicit:
        return selected
    requested_kind = _clearly_referenced_attachment_kind(question)
    if not historical:
        return selected

    question_tokens = _attachment_name_tokens(question)
    named = [
        item
        for item in historical
        if question_tokens & _attachment_name_tokens(item["name"])
    ]
    if named:
        return selected + named

    if requested_kind:
        same_kind = [item for item in historical if item["kind"] == requested_kind]
        # Never substitute an attachment of another kind.  A request for a
        # document must not accidentally inherit an older image (or vice
        # versa) when the requested attachment has expired or is unavailable.
        if not same_kind:
            raise AttachmentError("ATTACHMENT_NOT_FOUND")
        return selected + same_kind[:1]
    historical_documents = [
        item for item in historical if item["kind"] == "document"
    ]
    if historical_documents:
        return selected + sorted(
            historical_documents,
            key=lambda item: (item.get("created_at", ""), item["uuid"]),
            reverse=True,
        )[:1]
    return selected


def _explicit_answer_language(question):
    """Return the language explicitly requested by the current message."""

    text = str(question or "").strip().lower()
    if not text:
        return None
    chinese_request = re.search(
        r"(?:用|使用|切换到|切換到|改用|改成|请用|請用)"
        r"(?:简体中文|簡體中文|中文|普通话|普通話)"
        r"(?:回答|回复|回覆|作答|答复|答覆)?",
        text,
    )
    if chinese_request and re.search(
        r"(?:回答|回复|回覆|作答|答复|答覆|语言|語言)|^请|^請",
        text,
    ):
        return "zh-CN"
    chinese_english_request = re.search(
        r"(?:用|使用|切换到|切換到|改用|改成|请用|請用)"
        r"(?:英文|英语|英語)"
        r"(?:回答|回复|回覆|作答|答复|答覆)?",
        text,
    )
    if chinese_english_request:
        return "en-US"
    english_request = re.search(
        r"(?:answer|respond|reply|write|speak|use|switch)"
        r"(?:\s+(?:in|to))?\s+(?:english|en-us|en)\b",
        text,
    )
    if english_request:
        return "en-US"
    english_chinese_request = re.search(
        r"(?:answer|respond|reply|write|speak|use|switch)"
        r"(?:\s+(?:in|to))?\s+(?:chinese|simplified chinese|中文)",
        text,
    )
    if english_chinese_request:
        return "zh-CN"
    return None


def _latest_session_answer_language(session):
    """Return the latest resolved language stored for a Session."""

    latest_run = (
        Run.objects.filter(session=session)
        .select_related("execution")
        .order_by("-input_message__sequence", "-pk")
        .first()
    )
    if latest_run is None:
        return None
    try:
        execution = latest_run.execution
    except RunExecution.DoesNotExist:
        execution = None
    if execution is None:
        return None
    snapshot = execution.runtime_snapshot or {}
    return snapshot.get("answer_language")


def resolve_run_answer_language(session, question, retry_of_run=None):
    """Resolve one Run language without allowing context to override intent."""

    if retry_of_run is not None:
        try:
            execution = retry_of_run.execution
        except RunExecution.DoesNotExist:
            execution = None
        if execution is not None:
            snapshot = execution.runtime_snapshot or {}
            retry_language = snapshot.get("answer_language")
            if retry_language:
                return normalize_answer_language(retry_language)

    explicit_language = _explicit_answer_language(question)
    if explicit_language:
        return explicit_language

    session_language = _latest_session_answer_language(session)
    if session_language:
        return normalize_answer_language(session_language)

    return normalize_answer_language(session.preferred_language)


@transaction.atomic
def create_execution_run(
    session,
    question,
    idempotency_key="",
    retry_of_run=None,
    enqueue=True,
    attachment_uuids=None,
    user=None,
    parent_run=None,
    routing_assistant_uuid=None,
    routing_assistant_uuids=None,
    agent_rounds=None,
    deep_thinking=None,
    request_source=None,
    run_source=None,
    evaluation_lensnode=None,
    evaluation_snapshot=None,
    internal_runtime_id=None,
    reference_time=None,
    agent_token_ref=None,
):
    """Create a queued run for LensNode execution."""

    lock_work_user(user or session.execution_principal)
    if session.api_key_id:
        user = session.execution_principal
        if session.tenant_id != user.tenant.pk:
            raise AssistantNotRunnableError
    assistant = lock_assistant_for_new_work(session.assistant, user)
    session = lock_active_session(session)
    if assistant.is_system and (
        session.routing_mode != Session.RoutingMode.SMART or assistant.tenant_id != session.tenant_id
    ):
        raise AssistantNotRunnableError
    session.assistant = assistant
    chatgpt_read_only = session.source == Session.Source.CHATGPT
    profile = execution_profile(assistant)
    if profile not in EXECUTION_PROFILES:
        raise LensNodeDispatchError("EXECUTION_PROFILE_UNAVAILABLE")
    if chatgpt_read_only and (
        profile != STANDARD or assistant.routing_mode != Assistant.Mode.DIRECT or attachment_uuids or parent_run
    ):
        raise AssistantNotRunnableError
    if session.source == Session.Source.AUTOMATION and (
        session.api_key_id is None or session.api_key.purpose != TenantApiKey.Purpose.AUTOMATION
        or run_source not in (None, Run.Source.AUTOMATION)
    ):
        raise AssistantNotRunnableError
    run_source = Run.Source.USER if chatgpt_read_only else run_source or session.source or Run.Source.USER

    explicit_routing_assistant_uuids = (
        routing_assistant_uuids
        if routing_assistant_uuids is not None
        else ([routing_assistant_uuid] if routing_assistant_uuid is not None else None)
    )
    if not explicit_routing_assistant_uuids:
        explicit_routing_assistant_uuids = None
    routing_assistant_uuids = _validated_routing_assistant_uuids(
        session,
        user or session.execution_principal,
        explicit_routing_assistant_uuids,
    )

    answer_language = resolve_run_answer_language(
        session,
        question,
        retry_of_run,
    )

    if idempotency_key:
        existing = (
            Run.objects.filter(
                session=session,
                idempotency_key=idempotency_key,
            )
            .select_related("output_message")
            .first()
        )
        if existing:
            return existing

    requested_attachment_uuids = [str(value) for value in (attachment_uuids or [])]
    selected_context = select_session_attachment_context(
        session,
        question,
        requested_attachment_uuids,
    )
    validate_retry_run(session, retry_of_run)
    attachment_features = {
        "subject_documents" if item["kind"] == "document" else "input_images"
        for item in selected_context
    }
    previous_execution = getattr(retry_of_run, "execution", None)
    previous = (previous_execution.runtime_snapshot or {}) if previous_execution else {}
    task = execution_task_for_capability(assistant.capability)
    resolved_profile = resolve_execution_profile(assistant.runtime_id, profile) if profile != STANDARD else None
    if profile != STANDARD and (
        assistant.tenant_id != session.tenant_id
        or not session.tenant_id
        or session.routing_mode != Session.RoutingMode.DIRECT
        or resolved_profile is None
        or (
            resolved_profile[1].requires_capability is not None
            and assistant.capability != resolved_profile[1].requires_capability
        )
    ):
        raise LensNodeDispatchError("EXECUTION_PROFILE_UNAVAILABLE")
    if selected_context and resolved_profile is not None and not resolved_profile[1].attachments:
        raise LensNodeDispatchError("EXECUTION_PROFILE_ATTACHMENTS_UNSUPPORTED")
    if run_source == Run.Source.EVALUATION:
        runtime_profile = "evaluation"
    elif resolved_profile is not None:
        runtime_profile = resolved_profile[1].runtime_profile
    elif chatgpt_read_only:
        runtime_profile = "external_read_only"
    else:
        runtime_profile = "interactive"
    internal_override = (
        resolved_profile[0].runtime_id
        if resolved_profile is not None and resolved_profile[1].overrides_connection
        else None
    )
    if run_source == Run.Source.EVALUATION:
        agent_runtime = (evaluation_snapshot or {}).get(SNAPSHOT_KEY)
    elif retry_of_run:
        agent_runtime = previous.get(SNAPSHOT_KEY)
        if not frozen_runtime(agent_runtime):
            raise LensNodeDispatchError("RUNTIME_UNAVAILABLE")
    else:
        agent_runtime = admitted_runtime(
            assistant, session.tenant_id, task, runtime_profile,
            features=attachment_features,
            internal_runtime_id=internal_runtime_id or internal_override,
            session_model_ref=session.model_ref,
            session_subscription_model_id=session.subscription_model_id,
        )
    if not agent_runtime or (
        (retry_of_run or evaluation_snapshot) and not connection_allows_run(agent_runtime, session.tenant_id)
    ):
        raise LensNodeDispatchError(CONNECTION_UNAVAILABLE)
    if agent_runtime.get("profile") != runtime_profile or agent_runtime.get("task") != task:
        raise LensNodeDispatchError("RUNTIME_UNAVAILABLE")
    connection_node_uuid = agent_runtime.get("target_node_uuid")
    subscription = agent_runtime.get("model_mode") == INSTANCE_MANAGED
    authorization = None
    subscription_node = None
    if subscription:
        selected_model = agent_runtime.get("subscription_model_id")
        if (
            run_source != Run.Source.USER or runtime_profile != "interactive" or parent_run or evaluation_lensnode
            or explicit_routing_assistant_uuids or selected_context or requested_attachment_uuids
            or assistant.routing_mode != Assistant.Mode.DIRECT or task != "general_chat"
        ):
            raise LensNodeDispatchError(SUBSCRIPTION_SCOPE)
        connection = (
            RuntimeConnection.objects
            .select_for_update(of=("self",))
            .filter(
                uuid=agent_runtime.get("connection_ref"),
                tenant_id=session.tenant_id,
                enabled=True,
                model_source=INSTANCE_MANAGED,
            )
            .first()
        )
        candidate = connection.lensnode if connection and connection.lensnode_id else None
        if candidate and candidate.owner_tenant_id == session.tenant_id:
            authorization = subscription_authorization(candidate)
        if not authorization or (retry_of_run and authorization != agent_runtime.get("subscription_authorization")):
            raise LensNodeDispatchError(SUBSCRIPTION_UNAVAILABLE)
        if connection_node_uuid and (not candidate or str(candidate.uuid) != connection_node_uuid):
            raise LensNodeDispatchError(CONNECTION_UNAVAILABLE)
        if selected_model and selected_model not in subscription_model_options(candidate):
            raise LensNodeDispatchError(SUBSCRIPTION_MODEL_UNAVAILABLE)
        if not match_runtime(candidate, agent_runtime):
            raise LensNodeDispatchError(SUBSCRIPTION_UNAVAILABLE)
        subscription_node = candidate
        if not retry_of_run and not selected_model:
            default_subscription = subscription_default_model(subscription_node)
            if default_subscription:
                agent_runtime = {**agent_runtime, "subscription_model_id": default_subscription}
    agent_runtime = {**agent_runtime, "features": sorted(set(agent_runtime["features"]) | attachment_features)}
    requires_document_attachments = any(
        item["kind"] == "document" for item in selected_context
    )
    lensnode = subscription_node or evaluation_lensnode or select_execution_lensnode(
        assistant,
        require_document_attachments=requires_document_attachments,
        run_source=run_source,
        tenant_id=session.tenant_id,
        agent_runtime=agent_runtime,
        connection_node_uuid=connection_node_uuid,
    )
    if connection_node_uuid and str(lensnode.uuid) != connection_node_uuid:
        raise LensNodeDispatchError(CONNECTION_UNAVAILABLE)
    agent_runtime = match_runtime(lensnode, agent_runtime)
    if agent_runtime is None:
        raise LensNodeDispatchError("RUNTIME_UNAVAILABLE")
    if profile != STANDARD and not report_node_supported(lensnode, profile):
        raise LensNodeDispatchError("REPORT_NODE_UNAVAILABLE")
    if chatgpt_read_only and not supports_chatgpt_read_only(lensnode):
        raise LensNodeDispatchError("LENSNODE_UNAVAILABLE")
    if not nodes_available_to_tenant(session.tenant_id).filter(pk=lensnode.pk).exists() or (
        not subscription and is_subscription_node(lensnode)
    ):
        raise LensNodeDispatchError("LENSNODE_UNAVAILABLE")
    if (
        parent_run is not None
        and parent_run.lensnode_id == lensnode.pk
        and parent_run.tenant_id == session.tenant_id
        and lensnode.tenant_concurrency_limit == 1
        and requires_protected_run_start(lensnode.auth_token_hash)
        and RunTenantReservation.objects.filter(
            run_uuid=parent_run.uuid, lensnode=lensnode, tenant_id=session.tenant_id,
            released_at__isnull=True,
        ).exists()
    ):
        # The parent keeps executing while awaiting its child; it cannot lend this slot.
        raise LensNodeDispatchError("SUBAGENT_TENANT_CAPACITY_UNAVAILABLE")

    if not session.title_manually_edited and not session.message_set.exists():
        fallback_title = fallback_session_title(question)
        if fallback_title:
            session.title = fallback_title
            session.title_generation_status = (
                Session.TitleGenerationStatus.SKIPPED if subscription else Session.TitleGenerationStatus.PENDING
            )
            session.save(
                update_fields=[
                    "title",
                    "title_generation_status",
                    "updated_at",
                ]
            )

    input_message = Message.objects.create(
        session=session,
        role=Message.Role.USER,
        content=question,
        sequence=_next_sequence(session),
    )
    output_message = Message.objects.create(
        session=session,
        role=Message.Role.ASSISTANT,
        content="",
        sequence=input_message.sequence + 1,
    )
    run = Run.objects.create(
        tenant=session.tenant,
        session=session,
        status=Run.Status.QUEUED,
        input_message=input_message,
        output_message=output_message,
        retry_of_run=retry_of_run,
        lensnode=lensnode,
        idempotency_key=idempotency_key,
        parent_run=parent_run,
        source=run_source,
    )
    if chatgpt_read_only and retry_of_run:
        grant_id = ChatGPTInvocation.objects.filter(run=retry_of_run).values_list("grant_id", flat=True).first()
        if grant_id is not None:
            ChatGPTInvocation.objects.create(run=run, grant_id=grant_id)
    input_message.run = run
    input_message.save(update_fields=["run"])
    if not subscription and not session.datasource_snapshots.exists():
        from .datasource.routing import (
            DatasourceRoutingError,
            selected_bindings,
        )
        from .datasource.snapshots import (
            DatasourceSnapshotError,
            capture_session_datasources,
        )

        try:
            bindings = selected_bindings(assistant, question)
            capture_session_datasources(session, assistant, bindings=bindings)
        except (DatasourceRoutingError, DatasourceSnapshotError) as exc:
            raise LensNodeDispatchError(str(exc)) from exc
    create_run_execution_snapshot(
        run,
        answer_language=answer_language,
        agent_rounds=agent_rounds,
        deep_thinking=deep_thinking,
        routing_assistant_uuids=routing_assistant_uuids,
        routing_assistant_explicit=(explicit_routing_assistant_uuids is not None),
        chatgpt_read_only=chatgpt_read_only,
        agent_runtime={
            **agent_runtime,
            "target_node_uuid": str(lensnode.uuid),
            **({"subscription_authorization": authorization} if subscription else {}),
        },
        frozen_models=previous if retry_of_run else evaluation_snapshot,
        reference_time=reference_time,
        agent_token_ref=run_agent_token_ref(parent_run) if parent_run else agent_token_ref,
    )
    if explicit_routing_assistant_uuids:
        _set_routing_execution_question(
            run,
            explicit_routing_assistant_uuids,
        )
    attachment_order = {
        value: order for order, value in enumerate(requested_attachment_uuids)
    }
    image_uuids = bind_attachments_to_message(
        session,
        input_message,
        requested_attachment_uuids,
        order_by_uuid=attachment_order,
    )
    document_uuids = [
        item["uuid"] for item in selected_context if item["kind"] == "document"
    ]
    if document_uuids and not supports_document_attachments(run.lensnode):
        raise AttachmentError("DOCUMENT_ATTACHMENTS_UNSUPPORTED_BY_LENSNODE")
    documents = bind_document_attachments_to_run(
        session,
        run,
        document_uuids,
        order_by_uuid=attachment_order,
    )
    document_uuid_set = {item["uuid"] for item in documents}
    selected_image_uuids = {
        item["uuid"] for item in selected_context if item["kind"] == "image"
    }
    requested_document_uuids = {
        value
        for value in requested_attachment_uuids
        if value not in selected_image_uuids
    }
    if not requested_document_uuids.issubset(document_uuid_set):
        raise AttachmentError("ATTACHMENT_NOT_FOUND")

    document_count = len(documents)
    execution = run.execution
    runtime_snapshot = dict(execution.runtime_snapshot or {})
    if request_source:
        runtime_snapshot["request_source"] = request_source
    runtime_snapshot["session_attachment_uuids"] = [
        item["uuid"] for item in selected_context if item["kind"] == "image"
    ]
    runtime_snapshot["direct_attachment_uuids"] = requested_attachment_uuids
    runtime_snapshot["document_attachment_count"] = document_count
    execution.runtime_snapshot = runtime_snapshot
    execution.save(update_fields=["runtime_snapshot"])

    set_run_document_expectation(run.uuid, document_count)
    if enqueue:
        _schedule_answer_run_enqueue(run, document_count)

    return run


def _set_routing_execution_question(run, assistant_uuids):
    """Store the mention-free prompt without changing the visible message."""

    assistant_names_by_uuid = {
        str(uuid): name
        for uuid, name in Assistant.objects.filter(
            uuid__in=assistant_uuids
        ).values_list("uuid", "name")
    }
    assistant_names = [
        assistant_names_by_uuid.get(str(uuid), "") for uuid in assistant_uuids
    ]
    assistant_names = [name for name in assistant_names if name]
    if not assistant_names:
        return
    visible_question = run.input_message.content or ""
    names = "|".join(
        re.escape(name) for name in sorted(assistant_names, key=len, reverse=True)
    )
    pattern = rf"^(?:@(?:{names})(?=\s|$)\s*)+"
    execution_question = re.sub(pattern, "", visible_question, count=1)
    snapshot = dict(run.execution.runtime_snapshot or {})
    snapshot["routing_question"] = execution_question
    run.execution.runtime_snapshot = snapshot
    run.execution.save(update_fields=["runtime_snapshot"])


def _validated_routing_assistant_uuids(session, user, selected_uuids=None):
    """Recheck the live access scope before freezing a smart Run."""

    if session.routing_mode != Session.RoutingMode.SMART:
        if selected_uuids is not None:
            raise AssistantNotRunnableError
        return None
    allowed = smart_collaboration_assistants(
        user,
        session.allowed_assistant_uuids,
        allow_empty=True,
    )
    allowed_ids = {str(item.uuid) for item in allowed}
    if selected_uuids is not None:
        normalized = [str(uuid) for uuid in selected_uuids]
        if not set(normalized).issubset(allowed_ids):
            raise AssistantNotRunnableError
        return normalized
    return sorted(allowed_ids)


def run_agent_token_ref(run):
    """Read the submitting credential identifier from the server-owned snapshot."""

    execution = getattr(run, "execution", None)
    snapshot = (execution.runtime_snapshot or {}) if execution else {}
    return snapshot.get("agent_token_ref")


def run_execution_question(run):
    """Return this Run's prompt for agent execution, not chat display."""

    snapshot = getattr(getattr(run, "execution", None), "runtime_snapshot", {})
    if not isinstance(snapshot, dict):
        snapshot = {}
    question = str(snapshot.get("routing_question", run.input_message.content) or "")
    reference_time = snapshot.get("automation_reference_time")
    if reference_time and snapshot.get("execution_profile") == STANDARD:
        return f"Task reference time: {reference_time}. Use this time for relative dates in the task.\n\n{question}"
    return question


def select_execution_lensnode(
    assistant,
    *,
    agent_runtime,
    require_document_attachments=False,
    run_source=Run.Source.USER,
    tenant_id=None,
    connection_node_uuid=None,
):
    """Return the bound node or the least-loaded compatible online node."""

    if run_source == Run.Source.EVALUATION:
        from lens.evaluation.engine.runner import (
            evaluation_candidate_nodes,
            evaluation_node_capacity,
        )

        candidates = evaluation_candidate_nodes(
            assistant, tenant_id=tenant_id, agent_runtime=agent_runtime,
            connection_node_uuid=connection_node_uuid,
        )
        if not candidates:
            raise LensNodeDispatchError(
                "LENSNODE_EVALUATION_NODE_UNAVAILABLE"
            )
        available = [
            node
            for node in candidates
            if evaluation_node_capacity(node) > 0
        ]
        if not available:
            raise LensNodeDispatchError("LENSNODE_EVALUATION_NODE_BUSY")
        return sorted(
            available,
            key=lambda node: (
                0 if node.pool == LensNode.Pool.EVALUATION else 1,
                -evaluation_node_capacity(node),
                node.created_at,
            ),
        )[0]
    candidates = _compatible_execution_lensnodes(
        assistant,
        run_source=run_source,
        tenant_id=tenant_id,
        connection_node_uuid=connection_node_uuid,
        require_report_support=False,
    )
    if assistant.lensnode_id:
        candidates = [node for node in candidates if node.pk == assistant.lensnode_id]
    if not candidates:
        raise LensNodeDispatchError(CONNECTION_UNAVAILABLE if connection_node_uuid else "LENSNODE_UNAVAILABLE")
    profile = execution_profile(assistant)
    if profile != STANDARD:
        report_candidates = [node for node in candidates if report_node_supported(node, profile)]
        if not report_candidates:
            raise LensNodeDispatchError("REPORT_NODE_UNAVAILABLE")
        candidates = report_candidates
    candidates = [
        node for node in candidates
        if (not require_document_attachments or supports_document_attachments(node))
        and match_runtime(node, agent_runtime)
    ]
    if require_document_attachments and not candidates:
        raise AttachmentError("DOCUMENT_ATTACHMENTS_UNSUPPORTED_BY_LENSNODE")
    if agent_runtime["profile"] == "external_read_only":
        candidates = [node for node in candidates if supports_chatgpt_read_only(node)]
    if not candidates:
        raise LensNodeDispatchError("RUNTIME_UNAVAILABLE")
    return min(candidates, key=lambda item: (item.active_runs, item.created_at))


def _bound_datasource_lensnode_ids(assistant):
    """Return node ids hosting every datasource bound to the Assistant.

    ``None`` means the Assistant has no datasource bindings, so scheduling is
    unconstrained. An empty set means the bound datasources share no host and
    the Run cannot be placed.
    """

    node_ids = None
    bindings = assistant.datasource_bindings.select_related("datasource")
    for binding in bindings:
        datasource = binding.datasource
        available = set(
            datasource.deployments.values_list("lensnode_id", flat=True)
        )
        if datasource.lensnode_id:
            available.add(datasource.lensnode_id)
        node_ids = available if node_ids is None else node_ids & available
    return node_ids


def _execution_ready_node_filter():
    """Match online nodes eligible for automatic Run placement."""
    return Q(
        status=LensNode.Status.ONLINE,
        enrollment_status__in=LensNode.approved_statuses(),
        token_revoked=False,
    )


def _compatible_execution_lensnodes(
    assistant,
    *,
    require_document_attachments=False,
    run_source=Run.Source.USER,
    tenant_id=None,
    connection_node_uuid=None,
    agent_runtime=None,
    require_report_support=True,
):
    """Return online nodes that can execute an unbound Assistant."""

    candidates = []
    queryset = LensNode.objects.filter(_execution_ready_node_filter(), acp_subscription_only=False).exclude(
        labels__has_key=SUBSCRIPTION_LABEL,
    ).annotate(
        active_runs=Count(
            "runs",
            filter=Q(
                runs__status__in=[
                    Run.Status.QUEUED,
                    Run.Status.RUNNING,
                    Run.Status.STREAMING,
                ]
            ),
        )
    )
    queryset = nodes_available_to_tenant(tenant_id, queryset)
    if connection_node_uuid:
        queryset = queryset.filter(uuid=connection_node_uuid)
    if run_source == Run.Source.EVALUATION:
        queryset = queryset.filter(pool=LensNode.Pool.EVALUATION)
    profile = execution_profile(assistant)

    bound_node_ids = _bound_datasource_lensnode_ids(assistant)
    if bound_node_ids is not None:
        queryset = queryset.filter(pk__in=bound_node_ids)
    for lensnode in queryset:
        if (
            require_report_support
            and profile != STANDARD
            and not report_node_supported(lensnode, profile)
        ):
            continue
        if agent_runtime is not None and not match_runtime(lensnode, agent_runtime):
            continue
        if execution_task_for_capability(assistant.capability) not in task_names(
            lensnode
        ):
            continue
        if require_document_attachments and not supports_document_attachments(lensnode):
            continue
        candidates.append(lensnode)
    return candidates


@transaction.atomic
def create_delegated_run(
    parent_run,
    assistant_uuid,
    question,
    delegation_key="",
    delegation_group_key="",
):
    """Create one attempt in a logical delegated task."""

    lock_work_user(parent_run.session.execution_principal)
    parent_run = (
        Run.objects.select_for_update(of=("self",))
        .select_related(
            "session",
            "session__user",
            "session__api_key__tenant",
        )
        .get(pk=parent_run.pk)
    )
    if parent_run.session.routing_mode != Session.RoutingMode.SMART:
        raise LensNodeDispatchError("SUBAGENT_NOT_ALLOWED")
    if parent_run.parent_run_id:
        raise LensNodeDispatchError("SUBAGENT_NESTED_DISABLED")
    if parent_run.status not in {
        Run.Status.RUNNING,
        Run.Status.STREAMING,
    }:
        raise LensNodeDispatchError("PARENT_RUN_NOT_ACTIVE")
    try:
        parent_execution = parent_run.execution
    except RunExecution.DoesNotExist:
        parent_execution = RunExecution.objects.filter(run=parent_run).first()
    if parent_execution is None:
        raise LensNodeDispatchError("PARENT_RUN_EXECUTION_MISSING")
    if parent_execution.status in {
        RunExecution.Status.COMPLETED,
        RunExecution.Status.FAILED,
        RunExecution.Status.CANCELLED,
    }:
        raise LensNodeDispatchError("PARENT_RUN_NOT_ACTIVE")
    ancestry = set()
    current = parent_run
    depth = 0
    while current is not None:
        if current.pk in ancestry or depth >= MAX_DELEGATION_DEPTH:
            raise LensNodeDispatchError("SUBAGENT_DEPTH_EXCEEDED")
        ancestry.add(current.pk)
        current = current.parent_run
        depth += 1

    configured = (parent_run.execution.runtime_snapshot or {}).get("subagents") or []
    allowed = {str(item.get("uuid")) for item in configured if isinstance(item, dict)}
    if str(assistant_uuid) not in allowed:
        raise LensNodeDispatchError("SUBAGENT_NOT_ALLOWED")
    coordinator = parent_run.session.assistant
    if coordinator.mode_handler.supports_members and not coordinator.is_system and not (
        coordinator.collaboration_members.filter(uuid=assistant_uuid).exists()
    ):
        raise LensNodeDispatchError("SUBAGENT_NOT_ALLOWED")
    if delegation_key:
        existing = Run.objects.filter(
            parent_run=parent_run,
            idempotency_key=f"delegation:{delegation_key}"[:128],
        ).first()
        if existing is not None:
            return existing
    delegation_group_key = str(delegation_group_key or delegation_key or "")[:96]
    previous_attempt = None
    if delegation_group_key:
        previous_attempt = (
            Run.objects.filter(
                parent_run=parent_run,
                session__assistant__uuid=assistant_uuid,
                execution__runtime_snapshot__delegation_group_key=(
                    delegation_group_key
                ),
            )
            .select_related("session")
            .order_by("created_at", "pk")
            .last()
        )
        if previous_attempt is not None and previous_attempt.status in {
            Run.Status.QUEUED,
            Run.Status.RUNNING,
            Run.Status.STREAMING,
            Run.Status.AWAITING_USER_INPUT,
        }:
            return previous_attempt
    assistant = (
        Assistant.objects.visible_to(parent_run.session.execution_principal)
        .filter(
            visibility__in=[
                Assistant.Visibility.PUBLIC,
                Assistant.Visibility.TENANT,
                Assistant.Visibility.PRIVATE,
            ],
            uuid=assistant_uuid,
            capability__in=[
                Assistant.Capability.GENERAL_CHAT,
                Assistant.Capability.CODE_ANALYSIS,
                Assistant.Capability.KNOWLEDGE_QA,
            ],
            status=Assistant.Status.ACTIVE,
            is_enabled=True,
            is_system=False,
        )
        .first()
    )
    if assistant is None:
        raise LensNodeDispatchError("SUBAGENT_UNAVAILABLE")
    if assistant.pk in {
        item.session.assistant_id
        for item in Run.objects.filter(pk__in=ancestry).select_related("session")
    }:
        raise LensNodeDispatchError("SUBAGENT_CYCLE")
    if previous_attempt is None:
        session = Session.objects.create(
            tenant=parent_run.tenant,
            assistant=assistant,
            user=parent_run.session.user,
            api_key=parent_run.session.api_key,
            title=f"Delegated: {parent_run.uuid}",
            title_manually_edited=True,
        )
    else:
        session = previous_attempt.session
    delegated = create_execution_run(
        session=session,
        question=str(question or "")[:20000],
        enqueue=True,
        parent_run=parent_run,
        retry_of_run=previous_attempt,
        idempotency_key=(
            f"delegation:{delegation_key}"[:128] if delegation_key else ""
        ),
    )
    runtime_snapshot = dict(delegated.execution.runtime_snapshot or {})
    runtime_snapshot["delegation_group_key"] = delegation_group_key
    delegated.execution.runtime_snapshot = runtime_snapshot
    delegated.execution.save(update_fields=["runtime_snapshot"])
    return delegated


def validate_retry_run(session, retry_of_run):
    """Reject Retry links outside the Session or with an existing cycle."""

    if retry_of_run is None:
        return
    seen = set()
    current = retry_of_run
    while current is not None:
        if current.session_id != session.pk:
            raise ValueError("Retry Run must belong to the same Session.")
        if current.pk in seen:
            raise ValueError("Retry Run chain contains a cycle.")
        seen.add(current.pk)
        if current.retry_of_run_id is None:
            return
        current = Run.objects.only(
            "pk",
            "session_id",
            "retry_of_run_id",
        ).get(pk=current.retry_of_run_id)


def _enqueue_answer_run(run_uuid, expected_document_count=0):
    """Enqueue a run after transaction commit."""

    from .tasks import enqueue_answer_run_task

    enqueue_answer_run_task(run_uuid, expected_document_count)


def _schedule_answer_run_enqueue(run, expected_document_count):
    """Commit protected queue intent with the Run; leave the legacy route unchanged."""

    if run.lensnode_id and requires_protected_run_start(run.lensnode.auth_token_hash):
        from .protected_run_delivery import schedule_protected_run_enqueue

        schedule_protected_run_enqueue(run.uuid, expected_document_count)
    else:
        transaction.on_commit(partial(_enqueue_answer_run, run.uuid, expected_document_count))


def supports_document_attachments(lensnode):
    """Return whether a LensNode advertised transient document support."""

    labels = lensnode.labels if lensnode else {}
    return bool(
        isinstance(labels, dict) and labels.get(DOCUMENT_ATTACHMENT_CAPABILITY) is True
    )


def assistant_supports_document_attachments(assistant, *, tenant_id=None):
    """Return whether an Assistant can execute with Run documents."""

    connection = assistant.runtime_connection
    if assistant.runtime_model_mode == INSTANCE_MANAGED or not connection.enabled or (
        connection.tenant_id is not None and connection.tenant_id != tenant_id
    ):
        return False
    requirement = runtime_requirement(
        execution_task_for_capability(assistant.capability), runtime_id=connection.runtime_id,
        profile="interactive", features=("subject_documents",), model_mode=assistant.runtime_model_mode,
    )
    candidates = _compatible_execution_lensnodes(
        assistant, require_document_attachments=True, tenant_id=tenant_id,
        connection_node_uuid=connection.lensnode.uuid if connection.lensnode_id else None,
        agent_runtime=requirement,
    )
    return any(not assistant.lensnode_id or node.pk == assistant.lensnode_id for node in candidates)


def document_attachment_support_by_assistant(assistants, *, tenant_id=None):
    """Check node grants and datasource placement for a page of assistants."""
    candidates = list(assistants)
    if not candidates:
        return {}
    prefetch_related_objects(candidates, "runtime_connection__lensnode", "datasource_bindings__datasource")
    nodes = list(
        nodes_available_to_tenant(tenant_id)
        .filter(_execution_ready_node_filter(), acp_subscription_only=False)
        .exclude(labels__has_key=SUBSCRIPTION_LABEL)
    )
    source_node_ids = {}
    for assistant in candidates:
        for binding in assistant.datasource_bindings.all():
            datasource = binding.datasource
            available = source_node_ids.setdefault(datasource.pk, set())
            if datasource.lensnode_id:
                available.add(datasource.lensnode_id)
    if source_node_ids:
        for source_id, node_id in DataSourceDeployment.objects.filter(
            datasource_id__in=source_node_ids,
        ).values_list("datasource_id", "lensnode_id"):
            source_node_ids[source_id].add(node_id)

    support = {}
    for assistant in candidates:
        connection = assistant.runtime_connection
        if assistant.runtime_model_mode == INSTANCE_MANAGED or not connection.enabled or (
            connection.tenant_id is not None and connection.tenant_id != tenant_id
        ):
            support[assistant.pk] = False
            continue
        task = execution_task_for_capability(assistant.capability)
        requirement = runtime_requirement(
            task,
            runtime_id=connection.runtime_id,
            profile="interactive",
            features=("subject_documents",),
            model_mode=assistant.runtime_model_mode,
        )
        bound_node_ids = None
        for binding in assistant.datasource_bindings.all():
            available = set(source_node_ids.get(binding.datasource_id, ()))
            bound_node_ids = available if bound_node_ids is None else bound_node_ids & available
        profile = execution_profile(assistant)
        supported = False
        for node in nodes:
            if connection.lensnode_id and node.pk != connection.lensnode_id:
                continue
            if bound_node_ids is not None and node.pk not in bound_node_ids:
                continue
            if profile != STANDARD and not report_node_supported(node, profile):
                continue
            if not match_runtime(node, requirement):
                continue
            if task not in task_names(node):
                continue
            if not supports_document_attachments(node):
                continue
            if assistant.lensnode_id and node.pk != assistant.lensnode_id:
                continue
            supported = True
            break
        support[assistant.pk] = supported
    return support


def supports_run_checkpoint_resume(lensnode):
    """Return whether a LensNode can safely continue a checkpointed Run."""

    labels = lensnode.labels if lensnode else {}
    return bool(
        isinstance(labels, dict)
        and labels.get(RUN_CHECKPOINT_RESUME_CAPABILITY) is True
    )


def supports_run_admission_checkpoint(lensnode):
    """Return whether a LensNode acknowledges admission and checkpoints."""

    labels = lensnode.labels if lensnode else {}
    return bool(
        isinstance(labels, dict)
        and labels.get(RUN_ADMISSION_CHECKPOINT_CAPABILITY) is True
    )


def _enqueue_session_title_generation(session_uuid, run_uuid):
    """Enqueue semantic title generation after the answer is committed."""

    from .tasks import (
        SESSION_TITLE_TASK_EXPIRY_SECONDS,
        generate_session_title,
    )

    generate_session_title.apply_async(
        args=[str(session_uuid), str(run_uuid)],
        expires=SESSION_TITLE_TASK_EXPIRY_SECONDS,
    )


def analyze_multimodal_intent(run):
    """Fold a run's image attachments and text into one search query.

    Calls the assistant's multimodal model with the current question and
    attached images, returning a consolidated textual query that drives
    retrieval and the node answer. Skips preprocessing when it is not
    applicable and fails the run when a configured multimodal request cannot
    produce an image-aware query.
    """

    model_ref = (run.execution.runtime_snapshot or {}).get("model_refs", {}).get("multimodal")
    original = run_execution_question(run)
    selected_uuids = set(
        (run.execution.runtime_snapshot or {}).get(
            "session_attachment_uuids",
            [],
        )
    )
    attachments = list(
        MessageAttachment.objects.filter(
            session=run.session,
            kind=MessageAttachment.Kind.IMAGE,
            uuid__in=selected_uuids,
        ).order_by("created_at", "pk")
    )
    if not selected_uuids:
        attachments = list(
            run.input_message.attachments.filter(kind=MessageAttachment.Kind.IMAGE)
        )
    if not attachments:
        return {
            "question": original,
            "rewritten": False,
            "image_count": 0,
            "status": "skipped",
        }
    if not model_ref:
        raise MultimodalPreprocessingError("VISION_MODEL_NOT_CONFIGURED")

    image_data_urls = []
    for attachment in attachments:
        data_url = attachment_data_url(attachment)
        if data_url:
            image_data_urls.append(data_url)
    if not image_data_urls:
        raise MultimodalPreprocessingError("ATTACHMENT_UNREADABLE")
    try:
        supports_vision = model_supports_vision(model_ref)
    except Exception as exc:
        logger.warning(
            "multimodal model capability check failed for run %s: %s",
            run.uuid,
            exc,
        )
        raise MultimodalPreprocessingError("MODEL_CONFIGURATION_INVALID") from exc
    if supports_vision not in (True, VISION_SUPPORTED):
        raise MultimodalPreprocessingError("MODEL_NOT_VISION_CAPABLE")

    user_text = (
        f"User question: {original or '(no text, analyze the image)'}\n\n"
        + "Combined search query:"
    )
    try:
        result = run_completion_multimodal(
            model_ref=model_ref,
            system=MULTIMODAL_INTENT_SYSTEM,
            user_text=user_text,
            image_data_urls=image_data_urls,
            node_name="lens.multimodal_intent",
            user_id=run.session.user_id,
            run_uuid=run.uuid,
        )
    except Exception as exc:
        logger.warning("multimodal intent failed for run %s: %s", run.uuid, exc)
        message = str(exc).lower()
        if "429" in message or "quota" in message or "rate limit" in message:
            reason = "PROVIDER_QUOTA_EXCEEDED"
        elif "400" in message or "invalid_parameter" in message:
            reason = "MODEL_CONFIGURATION_INVALID"
        elif "timeout" in message or "unavailable" in message:
            reason = "PROVIDER_UNAVAILABLE"
        else:
            reason = "MODEL_REQUEST_FAILED"
        raise MultimodalPreprocessingError(reason) from exc

    text = " ".join((result.content or "").split())[:MULTIMODAL_INTENT_MAX_CHARS]
    if not text:
        raise MultimodalPreprocessingError("EMPTY_MODEL_RESPONSE")
    return {
        "question": text,
        "rewritten": text != (original or "").strip(),
        "original": original,
        "image_count": len(image_data_urls),
        "usage": result.usage,
        "status": "succeeded",
    }


def build_loaded_skills(assistant):
    """Snapshot active skill bindings for LensNode dispatch."""

    from lens.catalog import usable_catalog_resources
    from lens.models import Skill

    usable = usable_catalog_resources(Skill.objects.all(), assistant.tenant)
    loaded = []
    for binding in assistant.skill_bindings.select_related(
        "skill", "environment_variable_set"
    ).filter(
        enabled=True,
        skill__enabled=True,
        skill__in=usable,
    ):
        skill = binding.skill
        content_hash = skill.package_hash or _content_hash(skill.definition)
        loaded.append(
            {
                "skill_uuid": str(skill.uuid),
                "skill_package_name": skill.package_name,
                "skill_name": skill.name,
                "skill_kind": skill.kind,
                "version": skill.version,
                "content_hash": content_hash,
                "definition": skill.definition,
                "package_hash": skill.package_hash,
                "package_size": skill.package_size,
                "package_manifest": skill.package_manifest,
                "load_config": binding.load_config,
                "environment_variable_set_uuid": (
                    str(binding.environment_variable_set.uuid)
                    if binding.environment_variable_set
                    else None
                ),
            }
        )
    return loaded


def build_loaded_mcps(assistant):
    """Snapshot active MCP bindings for LensNode dispatch."""

    from lens.catalog import usable_catalog_resources
    from lens.models import MCPServer

    usable = usable_catalog_resources(MCPServer.objects.all(), assistant.tenant)
    loaded = []
    for binding in assistant.mcp_bindings.select_related(
        "mcp", "environment_variable_set"
    ).filter(enabled=True, mcp__in=usable).exclude(mcp__transport="plugin"):
        loaded.append(
            {
                "mcp_uuid": str(binding.mcp.uuid),
                "mcp_name": binding.mcp.name,
                "version": binding.mcp.version,
                "content_hash": _content_hash(
                    {
                        "transport": binding.mcp.transport,
                        "endpoint": binding.mcp.endpoint,
                        "config": binding.mcp.config,
                        "environment": binding.mcp.environment,
                    }
                ),
                "transport": binding.mcp.transport,
                "endpoint": binding.mcp.endpoint,
                "config": binding.mcp.config,
                "load_config": binding.load_config,
                "environment_schema": binding.mcp.environment,
                "environment_variable_set_uuid": (
                    str(binding.environment_variable_set.uuid)
                    if binding.environment_variable_set
                    else None
                ),
            }
        )
    return loaded


def build_loaded_plugins(assistant, *, freeze_scope=False):
    """Snapshot non-sensitive Plugin tool bindings for LensNode dispatch."""

    from lens.catalog import usable_catalog_resources
    from lens.models import MCPServer

    usable_mcps = usable_catalog_resources(MCPServer.objects.all(), assistant.tenant)
    loaded = []
    plugins = {}
    direct_bindings = assistant.plugin_bindings.select_related(
        "connection__secret_version__material"
    ).filter(
        enabled=True,
        connection__status="active",
        connection__tenant=assistant.tenant,
    ).order_by("connection__plugin_key", "connection__uuid")
    adapter_bindings = assistant.mcp_bindings.select_related(
        "mcp__connection__secret_version__material"
    ).filter(
        enabled=True,
        mcp__enabled=True,
        mcp__in=usable_mcps,
        mcp__transport="plugin",
        mcp__connection__status="active",
        mcp__connection__tenant=assistant.tenant,
    ).order_by(
        "mcp__connection__plugin_key",
        "mcp__connection__uuid",
    )
    bindings = [
        (
            binding.connection,
            None,
            True,
            binding.decision_gates or {},
            binding.decision_analyses or {},
            binding.decision_auto,
        )
        for binding in direct_bindings
    ]
    bindings.extend(
        (binding.mcp.connection, binding.mcp.tools, False, {}, {}, False)
        for binding in adapter_bindings
    )
    for (
        connection,
        selected_tool_keys,
        use_all_tools,
        gate_config,
        analysis_config,
        decision_auto,
    ) in bindings:
        if connection.plugin_key in RETIRED_PLUGIN_KEYS:
            continue
        secret_version = connection.secret_version
        if secret_version is not None and (
            secret_version.status != "active"
            or secret_version.material.status != "active"
        ):
            continue
        plugin = plugins.get(connection.plugin_key)
        if plugin is None:
            plugin = installed_plugin(connection.plugin_key)
            plugins[connection.plugin_key] = plugin
        if decision_auto:
            gate_config = default_control_gates(
                plugin, assistant.capability
            )
            analysis_config = {}
        definitions = {
            tool.key: tool
            for tool in plugin.tools
        }
        tool_keys = (
            [tool.key for tool in plugin.tools]
            if use_all_tools
            else (selected_tool_keys or [])
        )
        tools = []
        for key in tool_keys:
            tool = definitions.get(key)
            if tool is None:
                continue
            tools.append(
                {
                    "key": tool.key,
                    "description": tool.description,
                    "capability": tool.capability,
                    "capability_family": tool.capability_family,
                    "side_effect": tool.side_effect,
                    "exposure": tool.exposure,
                    "input_schema": tool.input_schema,
                }
            )
        if tools or gate_config or analysis_config:
            entry = {
                "connection_uuid": str(connection.uuid),
                "plugin_key": plugin.key,
                "plugin_display_name": plugin.display_name,
                "plugin_version": plugin.version,
                "protocol_version": plugin.protocol_version,
                "plugin_description": plugin.description,
                "assistant_guidance": plugin.assistant_guidance,
                "allowed_scope": _public_plugin_scope(
                    connection.allowed_scope
                ),
                "tools": tools,
            }
            if freeze_scope:
                entry["allowed_scope_hash"] = _content_hash(connection.allowed_scope)
            if gate_config:
                entry["decision_gates"] = resolve_decision_gates(
                    plugin,
                    gate_config,
                )
            if analysis_config:
                entry["decision_analyses"] = resolve_decision_analyses(
                    plugin,
                    analysis_config,
                )
            loaded.append(entry)
    return loaded


def build_decision_gates(loaded_plugins):
    """Return frozen Decision gate bindings for one LensNode command."""

    return [
        {
            "plugin_key": item.get("plugin_key", ""),
            "plugin_version": item.get("plugin_version", ""),
            "connection_uuid": item.get("connection_uuid", ""),
            "gates": item.get("decision_gates") or {},
        }
        for item in loaded_plugins or []
        if item.get("decision_gates")
    ]


def build_decision_analyses(loaded_plugins):
    """Return frozen Decision analysis bindings for one LensNode command."""

    return [
        {
            "plugin_key": item.get("plugin_key", ""),
            "plugin_version": item.get("plugin_version", ""),
            "connection_uuid": item.get("connection_uuid", ""),
            "analyses": item.get("decision_analyses") or {},
        }
        for item in loaded_plugins or []
        if item.get("decision_analyses")
    ]


def build_loaded_plugin_skills(assistant, loaded_plugins=None):
    """Build an advisory virtual Skill for each Plugin Connection."""

    loaded_plugins = (
        build_loaded_plugins(assistant)
        if loaded_plugins is None
        else loaded_plugins
    )
    virtual_skills = []
    seen_connections = set()
    for plugin in loaded_plugins:
        if not isinstance(plugin, dict):
            continue
        plugin_key = str(plugin.get("plugin_key") or "").strip()
        connection_uuid = str(plugin.get("connection_uuid") or "").strip()
        version = str(plugin.get("plugin_version") or "").strip()
        if not plugin_key or not connection_uuid or not version:
            continue
        if connection_uuid in seen_connections:
            continue
        seen_connections.add(connection_uuid)
        guidance = plugin.get("assistant_guidance") or {}
        if not isinstance(guidance, dict):
            guidance = {}
        summary = str(
            guidance.get("summary")
            or plugin.get("plugin_description")
            or plugin.get("plugin_display_name")
            or plugin_key
        ).strip()[:600]
        when_to_use = [
            str(value).strip()[:240]
            for value in (guidance.get("when_to_use") or [])[:8]
            if str(value).strip()
        ]
        topics = []
        for topic in (guidance.get("topics") or [])[:24]:
            if not isinstance(topic, dict):
                continue
            key = str(topic.get("key") or "").strip()[:64]
            topic_summary = str(topic.get("summary") or "").strip()[:600]
            details = str(topic.get("details") or "").strip()[:6000]
            if key:
                topics.append(
                    {
                        "key": key,
                        "summary": topic_summary,
                        "details": details,
                    }
                )
        model_tools = [
            item
            for item in (plugin.get("tools") or [])
            if isinstance(item, dict)
            and item.get("exposure", "model") != "internal"
        ]
        if not model_tools:
            continue
        tools = [
            {
                "description": str(item.get("description") or "")[:600],
                "capability": str(item.get("capability") or "")[:128],
                "side_effect": str(item.get("side_effect") or "")[:32],
            }
            for item in model_tools
        ]
        descriptor = {
            "plugin_virtual": True,
            "plugin_key": plugin_key,
            "plugin_display_name": str(
                plugin.get("plugin_display_name") or plugin_key
            )[:160],
            "plugin_version": version,
            "description": summary,
            "summary": summary,
            "when_to_use": when_to_use,
            "topics": topics,
            "tools": tools,
            "allowed_scope": plugin.get("allowed_scope") or {},
        }
        content_hash = _content_hash(descriptor)
        scope_tag = hashlib.sha256(
            connection_uuid.encode("utf-8")
        ).hexdigest()[:12]
        virtual_skills.append(
            {
                "skill_uuid": str(
                    uuid.uuid5(
                        uuid.NAMESPACE_URL,
                        "sourcelens:plugin-skill:" + connection_uuid,
                    )
                ),
                "skill_package_name": (
                    f"plugin-virtual-{plugin_key}-{scope_tag}"
                ),
                "skill_name": (
                    f"{descriptor['plugin_display_name']} Plugin"
                ),
                "skill_kind": "plugin_virtual",
                "version": version,
                "content_hash": content_hash,
                "definition": descriptor,
                "package_hash": None,
                "package_size": 0,
                "package_manifest": {
                    "file_count": 4,
                    "directories": ["references"],
                },
                "load_config": {"mode": "context", "inject": True},
            }
        )
    return virtual_skills


def _public_plugin_scope(scope):
    """Return bounded, non-sensitive Connection scope for Skill references."""

    sensitive = {
        "secret",
        "token",
        "password",
        "credential",
        "material",
        "endpoint",
        "url",
    }

    def clean(value, key=""):
        lowered = key.lower()
        if any(term in lowered for term in sensitive):
            return None
        if isinstance(value, dict):
            result = {}
            for item_key, item_value in value.items():
                cleaned = clean(item_value, str(item_key))
                if cleaned is not None:
                    result[str(item_key)[:64]] = cleaned
            return result
        if isinstance(value, list):
            return [
                cleaned
                for item in value[:200]
                if (cleaned := clean(item, key)) is not None
            ]
        if isinstance(value, (str, int, float, bool)):
            return str(value)[:500] if isinstance(value, str) else value
        return None

    return clean(copy.deepcopy(scope)) or {}


def _content_hash(value):
    """Return a stable sha256 hash for JSON-serializable content."""

    payload = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


_UNSCOPED_ENVIRONMENT = object()


def resolve_loaded_skill_environment(loaded_skills, *, tenant_id=_UNSCOPED_ENVIRONMENT, assistant=None):
    """Add decrypted per-Skill values to an ephemeral runtime payload."""

    runtime_skills = []
    for skill in loaded_skills or []:
        runtime_skill = dict(skill)
        variable_set_uuid = skill.get("environment_variable_set_uuid")
        variable_set = None
        if variable_set_uuid:
            candidates = EnvironmentVariableSet.objects.filter(uuid=variable_set_uuid, enabled=True)
            if tenant_id is not _UNSCOPED_ENVIRONMENT:
                candidates = candidates.filter(tenant_id=tenant_id)
            variable_set = candidates.first()
        values = variable_set.get_values() if variable_set else {}
        declarations = (skill.get("definition") or {}).get("environment") or []
        declared_names = {
            item.get("name")
            for item in declarations
            if isinstance(item, dict) and item.get("name")
        }
        runtime_skill["environment"] = {
            name: str(values[name]) for name in declared_names if name in values
        }
        if (
            assistant is not None
            and runtime_skill.get("skill_package_name") == TESTPLANIT_PACKAGE
            and execution_profile(assistant) == TESTPLANIT_REPORT
        ):
            runtime_skill["environment"] = testplanit_github_environment(assistant, runtime_skill["environment"])
        runtime_skills.append(runtime_skill)
    return runtime_skills


def resolve_loaded_mcp_environment(loaded_mcps, *, tenant_id=_UNSCOPED_ENVIRONMENT):
    """Add decrypted per-MCP values to an ephemeral runtime payload."""

    runtime_mcps = []
    for mcp in loaded_mcps or []:
        runtime_mcp = dict(mcp)
        variable_set_uuid = mcp.get("environment_variable_set_uuid")
        variable_set = None
        if variable_set_uuid:
            candidates = EnvironmentVariableSet.objects.filter(uuid=variable_set_uuid, enabled=True)
            if tenant_id is not _UNSCOPED_ENVIRONMENT:
                candidates = candidates.filter(tenant_id=tenant_id)
            variable_set = candidates.first()
        values = variable_set.get_values() if variable_set else {}
        declarations = mcp.get("environment_schema") or []
        declared_names = {
            item.get("name")
            for item in declarations
            if isinstance(item, dict) and item.get("name")
        }
        runtime_mcp["environment"] = {
            name: str(values[name]) for name in declared_names if name in values
        }
        references = declared_environment_references(
            {
                "endpoint": mcp.get("endpoint"),
                "config": mcp.get("config") or {},
            },
            declarations,
        )
        runtime_mcp["endpoint"] = expand_environment_references(
            mcp.get("endpoint"),
            runtime_mcp["environment"],
        )
        runtime_mcp["config"] = expand_environment_references(
            mcp.get("config") or {},
            runtime_mcp["environment"],
        )
        runtime_mcp["environment_resolved"] = all(
            str(runtime_mcp["environment"].get(name) or "") for name in references
        )
        runtime_mcps.append(runtime_mcp)
    return runtime_mcps


def _runtime_subagents(subagents, tenant_id):
    """Resolve sensitive environment values only for each selected subagent."""

    return [
        {
            **subagent,
            "loaded_skills": resolve_loaded_skill_environment(
                subagent.get("loaded_skills"), tenant_id=tenant_id,
            ),
            "loaded_mcps": resolve_loaded_mcp_environment(subagent.get("loaded_mcps"), tenant_id=tenant_id),
        }
        for subagent in subagents
        if isinstance(subagent, dict)
    ]


def task_names(lensnode):
    """Return task names reported by a LensNode."""

    names = set()
    for task in lensnode.tasks or []:
        if isinstance(task, dict) and task.get("name"):
            names.add(task["name"])
    return names


def execution_task_for_capability(capability):
    """Return the LensNode execution task for an Assistant capability."""

    return capability


def available_dir_paths(lensnode):
    """Return directory paths reported by a LensNode."""

    paths = set()
    for item in lensnode.available_dirs or []:
        if isinstance(item, str):
            paths.add(item)
        elif isinstance(item, dict) and item.get("path"):
            paths.add(item["path"])
    return paths


def validate_assistant_dispatch(assistant):
    """Check current availability before preparation and dispatch of queued work."""

    assistant.refresh_from_db(fields=["status", "is_enabled", "is_system", "tenant_id"])
    if assistant.status != Assistant.Status.ACTIVE:
        raise LensNodeDispatchError("ASSISTANT_ARCHIVED")
    if not assistant.is_enabled:
        raise LensNodeDispatchError("ASSISTANT_DISABLED")


def validate_execution_authority(run):
    """Check the live principal and resource grants behind a queued execution snapshot."""

    session = run.session
    assistant = session.assistant
    execution = getattr(run, "execution", None)
    snapshot = (execution.runtime_snapshot or {}) if execution else {}
    validate_assistant_dispatch(assistant)
    if run.tenant_id != session.tenant_id or (run.tenant_id and run.tenant.status != "active"):
        raise LensNodeDispatchError("EXECUTION_TENANT_UNAVAILABLE")
    now = timezone.now()
    agent_token_ref = snapshot.get("agent_token_ref")
    if agent_token_ref is not None:
        token_id = _parse_dispatch_id(agent_token_ref)
        if token_id is None or not AgentToken.objects.filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now),
            pk=token_id, user_id=session.user_id, revoked_at__isnull=True,
        ).exists():
            raise LensNodeDispatchError("EXECUTION_IDENTITY_UNAVAILABLE")
    if session.source == Session.Source.CHATGPT:
        if not ChatGPTInvocation.objects.filter(
            run=run,
            grant__revoked_at__isnull=True,
            grant__expires_at__gt=now,
            grant__membership__user_id=session.user_id,
            grant__membership__tenant_id=session.tenant_id,
            grant__membership__status=TenantMembership.Status.ACTIVE,
            grant__membership__auth_version=F("grant__membership_version"),
        ).exists():
            raise LensNodeDispatchError("EXECUTION_IDENTITY_UNAVAILABLE")
    if session.user_id:
        personal_user = (
            get_user_model().objects.filter(
                pk=session.user_id,
                is_active=True,
            ).first()
        )
        if personal_user is None:
            raise LensNodeDispatchError("EXECUTION_IDENTITY_UNAVAILABLE")
        if assistant.is_system:
            personally_authorized = (
                session.routing_mode == Session.RoutingMode.SMART
                and assistant.tenant_id == session.tenant_id
                and (
                    session.tenant_id is None or TenantMembership.objects.filter(
                        user_id=personal_user.pk, tenant_id=session.tenant_id, status=TenantMembership.Status.ACTIVE,
                    ).exists()
                )
            )
        else:
            personally_authorized = assistant.is_runnable_by(personal_user)
        if not personally_authorized:
            raise LensNodeDispatchError("EXECUTION_IDENTITY_UNAVAILABLE")
    if session.api_key_id:
        key = TenantApiKey.objects.select_related("tenant").filter(pk=session.api_key_id).first()
        if key is None or key.tenant_id != run.tenant_id or not assistant.is_runnable_by(ApiKeyPrincipal(key)):
            raise LensNodeDispatchError("EXECUTION_IDENTITY_UNAVAILABLE")

    rows = list(session.datasource_snapshots.select_related("datasource", "item"))
    if rows:
        allowed = set(assistant.datasource_bindings.values_list("datasource_id", "item_id"))
        for row in rows:
            if (
                row.datasource.tenant_id != assistant.tenant_id
                or ((row.datasource_id, row.item_id) not in allowed and (row.datasource_id, None) not in allowed)
                or (row.item and (row.item.status != "active" or row.item.datasource_id != row.datasource_id))
            ):
                raise LensNodeDispatchError("EXECUTION_DATASOURCE_REVOKED")

    profile = snapshot.get("execution_profile")
    if profile is None and run_uses_report_delivery(run, snapshot):
        profile = execution_profile_for_snapshot(snapshot)
    if profile in {ACP_REPORT, TESTPLANIT_REPORT}:
        from .model_scope import authorized_model_ref

        try:
            authorized_model_ref(snapshot.get("model_refs", {}).get("agent"), run.tenant)
        except ValueError:
            raise LensNodeDispatchError("EXECUTION_MODEL_UNAVAILABLE") from None
        if "execution_profile" in snapshot and execution_profile(assistant) != profile:
            raise LensNodeDispatchError("EXECUTION_PROFILE_CHANGED")
        if not run.lensnode or not report_node_supported(run.lensnode, profile):
            raise LensNodeDispatchError("REPORT_NODE_UNAVAILABLE")
    if snapshot.get("testplanit_automation_v1") is True:
        if execution.loaded_skills != [testplanit_report_skill(assistant)]:
            raise LensNodeDispatchError("TESTPLANIT_REPORT_PACKAGE_UNAUTHORIZED")
    elif profile == ACP_REPORT:
        plugins, skills = build_report_acp_resources(assistant)
        if execution.loaded_plugins != plugins or execution.loaded_skills != skills:
            raise LensNodeDispatchError("EXECUTION_RESOURCE_REVOKED")
    elif profile == STANDARD and not snapshot.get("chatgpt_read_only_v1"):
        skills = build_loaded_skills(assistant)
        current_skills = {item["skill_uuid"]: item for item in skills}
        current_mcps = {item["mcp_uuid"]: item for item in build_loaded_mcps(assistant)}
        if any(
            current_skills.get(item["skill_uuid"]) != item
            for item in execution.loaded_skills
            if item.get("skill_uuid") and item.get("skill_kind") != "plugin_virtual"
        ) or any(current_mcps.get(item.get("mcp_uuid")) != item for item in execution.loaded_mcps):
            raise LensNodeDispatchError("EXECUTION_RESOURCE_REVOKED")


def validate_run_dispatch(run):
    """Validate current runtime state and the frozen execution snapshot."""

    validate_assistant_dispatch(run.session.assistant)
    lensnode = run.lensnode
    execution = run.execution
    if lensnode is None:
        raise LensNodeDispatchError("LENSNODE_REQUIRED")
    if lensnode.status == LensNode.Status.DRAINING:
        raise LensNodeDispatchError("LENSNODE_DRAINING")
    if lensnode.status != LensNode.Status.ONLINE:
        raise LensNodeDispatchError("LENSNODE_OFFLINE")
    if not lensnode.is_approved:
        raise LensNodeDispatchError("LENSNODE_NOT_APPROVED")
    if lensnode.token_revoked:
        raise LensNodeDispatchError("LENSNODE_TOKEN_REVOKED")
    if execution.task not in task_names(lensnode):
        raise LensNodeDispatchError("LENSNODE_TASK_UNAVAILABLE")

    runtime_skills = resolve_loaded_skill_environment(
        execution.loaded_skills, tenant_id=run.tenant_id, assistant=run.session.assistant,
    )
    runtime_mcps = resolve_loaded_mcp_environment(execution.loaded_mcps, tenant_id=run.tenant_id)
    if execution.task != "general_chat" or run.session.routing_mode == Session.RoutingMode.SMART:
        available = available_dir_paths(lensnode)
        for item in execution.target_dirs or []:
            if item.get("path") not in available:
                raise LensNodeDispatchError("LENSNODE_DIR_UNAVAILABLE")

    validate_loaded_environments(runtime_skills, runtime_mcps, execution.loaded_mcps)


def validate_loaded_environments(runtime_skills, runtime_mcps, loaded_mcps):
    """Validate required and referenced values in an ephemeral runtime projection."""

    for skill in runtime_skills:
        declarations = (skill.get("definition") or {}).get("environment") or []
        required = {
            item["name"]
            for item in declarations
            if isinstance(item, dict) and item.get("required") and item.get("name")
        }
        values = skill.get("environment") or {}
        if any(not str(values.get(name) or "") for name in required):
            raise LensNodeDispatchError("SKILL_ENVIRONMENT_REQUIRED")

    for mcp, snapshot_mcp in zip(
        runtime_mcps,
        loaded_mcps or [],
        strict=True,
    ):
        declarations = mcp.get("environment_schema") or []
        required = {
            item["name"]
            for item in declarations
            if isinstance(item, dict) and item.get("required") and item.get("name")
        }
        values = mcp.get("environment") or {}
        referenced = declared_environment_references(
            {
                "endpoint": snapshot_mcp.get("endpoint"),
                "config": snapshot_mcp.get("config") or {},
            },
            declarations,
        )
        if any(not str(values.get(name) or "") for name in required | referenced):
            raise LensNodeDispatchError("MCP_ENVIRONMENT_REQUIRED")


TOKEN_BUDGET_PROFILES = {
    Assistant.TokenBudgetProfile.STANDARD: {
        "max_tokens": 200000,
        "final_reserve_tokens": 40000,
    },
    Assistant.TokenBudgetProfile.DEEP: {
        "max_tokens": 500000,
        "final_reserve_tokens": 75000,
    },
    Assistant.TokenBudgetProfile.UNLIMITED: {
        "max_tokens": 0,
        "final_reserve_tokens": 0,
    },
}

TOKEN_BUDGET_PROFILE_BY_AGENT_ROUNDS = {
    Assistant.AgentRounds.FLASH: Assistant.TokenBudgetProfile.STANDARD,
    Assistant.AgentRounds.FAST: Assistant.TokenBudgetProfile.STANDARD,
    Assistant.AgentRounds.BALANCED: Assistant.TokenBudgetProfile.STANDARD,
    Assistant.AgentRounds.DEEP: Assistant.TokenBudgetProfile.DEEP,
    Assistant.AgentRounds.MAX: Assistant.TokenBudgetProfile.UNLIMITED,
}

RUN_TIMEOUT_SECONDS = 3600

AGENT_TURNS_BY_ROUNDS = {
    Assistant.AgentRounds.FLASH: 5,
    Assistant.AgentRounds.FAST: 13,
    Assistant.AgentRounds.BALANCED: 26,
    Assistant.AgentRounds.DEEP: 50,
    Assistant.AgentRounds.MAX: 100,
}


def token_budget_for_profile(profile):
    """Return the bounded token budget for an Assistant profile."""

    selected = profile if profile in TOKEN_BUDGET_PROFILES else "standard"
    return {
        "profile": selected,
        **TOKEN_BUDGET_PROFILES[selected],
    }


def token_budget_profile_for_rounds(agent_rounds):
    """Return the Token budget profile bound to an execution strategy."""

    return TOKEN_BUDGET_PROFILE_BY_AGENT_ROUNDS.get(
        agent_rounds,
        Assistant.TokenBudgetProfile.STANDARD,
    )


def token_budget_for_rounds(agent_rounds):
    """Return the Token budget bound to an execution strategy."""

    return token_budget_for_profile(
        token_budget_profile_for_rounds(agent_rounds)
    )


def run_timeout_for_rounds(agent_rounds):
    """Return the system wall-clock safety boundary for a Run."""

    del agent_rounds
    return RUN_TIMEOUT_SECONDS


def max_agent_turns_for_rounds(agent_rounds):
    """Return the model-turn budget for one Assistant analysis level."""

    return AGENT_TURNS_BY_ROUNDS.get(
        agent_rounds,
        AGENT_TURNS_BY_ROUNDS[Assistant.AgentRounds.BALANCED],
    )


def tool_budget_for_assistant(assistant):
    """Return an explicit Assistant tool-call budget override, if configured."""

    settings_payload = assistant.settings
    if not isinstance(settings_payload, dict):
        return None
    tool_budget = settings_payload.get("tool_budget")
    if not isinstance(tool_budget, dict) or "max_calls" not in tool_budget:
        return None
    try:
        max_calls = int(tool_budget["max_calls"])
    except (TypeError, ValueError):
        return None
    return {"max_calls": max(max_calls, 0)}


@transaction.atomic
def create_run_execution_snapshot(
    run,
    answer_language=None,
    routing_assistant_uuids=None,
    routing_assistant_explicit=False,
    agent_rounds=None,
    deep_thinking=None,
    chatgpt_read_only=False,
    *,
    agent_runtime,
    frozen_models=None,
    reference_time=None,
    agent_token_ref=None,
):
    """Create or return the per-run LensNode execution snapshot."""

    if not frozen_runtime(agent_runtime):
        raise LensNodeDispatchError("RUNTIME_UNAVAILABLE")
    subscription_authorization = agent_runtime.get("subscription_authorization")
    assistant = run.session.assistant
    if deep_thinking is None and agent_rounds is not None:
        deep_thinking = agent_rounds in {Assistant.AgentRounds.DEEP, Assistant.AgentRounds.MAX}
    agent_rounds = agent_rounds or assistant.agent_rounds
    token_budget = token_budget_for_profile(Assistant.TokenBudgetProfile.UNLIMITED)
    settings = assistant.settings if isinstance(assistant.settings, dict) else {}
    execution_budget = settings.get("execution_budget") or {}
    if not isinstance(execution_budget, dict):
        execution_budget = {}
    max_tokens = execution_budget.get("max_tokens", 0)
    max_turns = execution_budget.get("max_agent_turns", 0)
    max_tokens = max_tokens if type(max_tokens) is int and max_tokens >= 0 else 0
    max_turns = max_turns if type(max_turns) is int and max_turns >= 0 else 0
    if max_tokens and not subscription_authorization:
        token_budget = {"profile": "standard", "max_tokens": max_tokens, "final_reserve_tokens": max_tokens // 5}
    answer_language = normalize_answer_language(
        answer_language or run.session.preferred_language
    )
    runtime_snapshot = _build_run_runtime_snapshot(
        assistant,
        run.lensnode,
        answer_language,
        run.session,
        routing_assistant_uuids,
        routing_assistant_explicit,
        subscription=bool(subscription_authorization),
    )
    profile = execution_profile(assistant)
    runtime_snapshot["execution_profile"] = profile
    runtime_snapshot[SNAPSHOT_KEY] = agent_runtime
    if agent_token_ref is not None:
        runtime_snapshot["agent_token_ref"] = str(agent_token_ref)
    if profile != STANDARD or reference_time is not None:
        runtime_snapshot["automation_reference_time"] = (
            reference_time or timezone.localtime()
        ).isoformat()
    model_snapshot = frozen_models if frozen_models is not None else freeze_runtime_models(
        assistant, run.tenant, agent_runtime,
    )
    for key in ("model_refs", "model_config_hashes", "decision_model"):
        runtime_snapshot[key] = copy.deepcopy(model_snapshot[key])
    if not subscription_authorization:
        source_run = run.parent_run or run.retry_of_run
        if deep_thinking is None and source_run is not None and hasattr(source_run, "execution"):
            deep_thinking = (source_run.execution.runtime_snapshot or {}).get("deep_thinking")
        runtime_snapshot["deep_thinking"] = assistant.deep_thinking if deep_thinking is None else deep_thinking
        runtime_snapshot["reasoning_effort_requested"] = "high" if runtime_snapshot["deep_thinking"] else "low"
        runtime_snapshot["max_agent_turns"] = max_turns
        runtime_snapshot["tool_budget"] = tool_budget_for_assistant(assistant) or {"max_calls": 0}
    if chatgpt_read_only or profile != STANDARD:
        runtime_snapshot["chatgpt_read_only_v1"] = True
        runtime_snapshot["subagents"] = []
    loaded_mcps = []
    if subscription_authorization:
        loaded_plugins, loaded_skills = [], []
    elif profile == ACP_REPORT:
        loaded_plugins, loaded_skills = build_report_acp_resources(assistant)
        runtime_snapshot["tool_budget"] = {"max_calls": min(runtime_snapshot["tool_budget"]["max_calls"] or 80, 80)}
        runtime_snapshot["engineering_report_required"] = any(
            skill.get("skill_package_name") == "engineering-report" for skill in loaded_skills
        )
    elif chatgpt_read_only or profile == TESTPLANIT_REPORT:
        runtime_snapshot["tool_budget"] = {
            "max_calls": min(runtime_snapshot["tool_budget"]["max_calls"] or 20, 20)
        }
        runtime_snapshot["max_agent_turns"] = min(max_turns or 15, 15)
        token_limit = min(max_tokens or 20000, 20000)
        token_budget = {"profile": "standard", "max_tokens": token_limit, "final_reserve_tokens": token_limit // 5}
        loaded_plugins, loaded_skills = [], []
        if profile == TESTPLANIT_REPORT:
            runtime_snapshot["testplanit_automation_v1"] = True
            loaded_skills = [testplanit_report_skill(assistant)]
    else:
        loaded_plugins = build_loaded_plugins(assistant)
        loaded_skills = build_loaded_skills(assistant)
        loaded_skills.extend(
            build_loaded_plugin_skills(assistant, loaded_plugins=loaded_plugins)
        )
        loaded_mcps = build_loaded_mcps(assistant)
    execution, _ = RunExecution.objects.get_or_create(
        run=run,
        defaults={
            "lensnode": run.lensnode,
            "task": agent_runtime["task"],
            "loaded_skills": loaded_skills,
            "loaded_mcps": loaded_mcps,
            "loaded_plugins": loaded_plugins,
            "agent_rounds": agent_rounds,
            "run_timeout_s": run_timeout_for_rounds(agent_rounds),
            "target_dirs": [],
            "runtime_snapshot": runtime_snapshot,
            "token_budget_profile": token_budget["profile"],
            "token_budget_max_tokens": token_budget["max_tokens"],
            "token_budget_final_reserve_tokens": token_budget["final_reserve_tokens"],
            "status": RunExecution.Status.QUEUED,
        },
    )
    return execution


def _build_run_runtime_snapshot(
    assistant,
    lensnode,
    answer_language,
    session,
    routing_assistant_uuids=None,
    routing_assistant_explicit=False,
    *,
    subscription=False,
):
    """Return execution provenance that later edits cannot change."""

    from lens.decisions import build_assistant_decision_model

    default_agent_model = default_model_ref(session.tenant) if session.tenant_id and not subscription else None
    settings_payload = assistant.settings or {}
    subagents = []
    if session.routing_mode == Session.RoutingMode.SMART:
        configured = (
            routing_assistant_uuids
            if routing_assistant_uuids is not None
            else session.allowed_assistant_uuids or []
        )
        subagents = list(
            Assistant.objects.visible_to(session.execution_principal)
            .filter(
                uuid__in=configured,
                status=Assistant.Status.ACTIVE,
                is_enabled=True,
                capability__in=[
                    Assistant.Capability.GENERAL_CHAT,
                    Assistant.Capability.CODE_ANALYSIS,
                    Assistant.Capability.KNOWLEDGE_QA,
                ],
                is_system=False,
            )
            .prefetch_related(
                "skill_bindings__skill",
                "skill_bindings__environment_variable_set",
                "mcp_bindings__mcp",
                "mcp_bindings__environment_variable_set",
                "plugin_bindings__connection__secret_version__material",
            )
        )
        subagents = subagents[:MAX_SUBAGENTS_PER_RUN]
        resolved_subagents = []
        for item in subagents:
            loaded_plugins = build_loaded_plugins(item)
            loaded_skills = build_loaded_skills(item)
            loaded_skills.extend(
                build_loaded_plugin_skills(
                    item,
                    loaded_plugins=loaded_plugins,
                )
            )
            resolved_subagents.append(
                {
                    "uuid": str(item.uuid),
                    "name": item.name,
                    "description": item.description,
                    "routing_description": build_routing_description(
                        item,
                        answer_language,
                    ),
                    "capability": item.capability,
                    "task": execution_task_for_capability(item.capability),
                    "lensnode_uuid": (
                        str(item.lensnode.uuid) if item.lensnode_id else ""
                    ),
                    "target_dirs": [],
                    "workspace_guide": item.workspace_guide,
                    "agent_model_ref": str(
                        item.agent_model_ref or item.runtime_connection.default_model_ref or default_agent_model or ""
                    ),
                    "decision_model": build_assistant_decision_model(item),
                    "settings": item.settings or {},
                    "loaded_plugins": loaded_plugins,
                    "loaded_skills": loaded_skills,
                    "loaded_mcps": build_loaded_mcps(item),
                }
            )
        subagents = resolved_subagents
    return {
        "assistant_uuid": str(assistant.uuid),
        "assistant_updated_at": assistant.updated_at.isoformat(),
        "lensnode_uuid": str(lensnode.uuid) if lensnode else "",
        "lensnode_agent_version": (lensnode.agent_version if lensnode else ""),
        "answer_language": normalize_answer_language(answer_language),
        "settings": settings_payload,
        "settings_hash": _canonical_hash(settings_payload),
        "workspace_guide": assistant.workspace_guide,
        "assistant_capability": assistant.capability,
        "assistant_mode": assistant.mode,
        "routing_mode": session.routing_mode,
        "allowed_assistant_uuids": list(
            routing_assistant_uuids
            if routing_assistant_uuids is not None
            else session.allowed_assistant_uuids or []
        ),
        "subagents": subagents,
        "routing_assistant_uuids": (
            list(routing_assistant_uuids or []) if routing_assistant_explicit else []
        ),
        "routing_assistant_uuid": (
            str(routing_assistant_uuids[0])
            if routing_assistant_uuids and len(routing_assistant_uuids) == 1
            else ""
        ),
        "routing_assistant_explicit": bool(routing_assistant_explicit),
    }


def freeze_runtime_models(assistant, tenant, agent_runtime):
    """Resolve the model references once for a Run or evaluation batch."""

    from lens.decisions import build_assistant_decision_model

    subscription = agent_runtime["model_mode"] == INSTANCE_MANAGED
    default = default_model_ref(tenant) if tenant is not None and not subscription else None
    refs = {} if subscription else {
        "agent": str(
            assistant.agent_model_ref
            or agent_runtime.get("platform_session_model_ref")
            or agent_runtime.get("platform_default_model_ref")
            or default
            or ""
        ),
        "multimodal": str(assistant.multimodal_model_ref or ""),
        "preprocess": str(assistant.preprocess_model_ref or ""),
        "decision": str(assistant.decision_model_ref or ""),
    }
    return {
        "model_refs": refs,
        "model_config_hashes": {key: _llm_config_hash(ref) for key, ref in refs.items() if ref},
        "decision_model": {} if subscription else build_assistant_decision_model(assistant),
    }


def _llm_config_hash(model_ref):
    """Return a stable hash for the referenced model configuration."""

    try:
        from agentcore_metering.adapters.django.models import LLMConfig

        config = (
            LLMConfig.objects.filter(uuid=model_ref)
            .values_list(
                "config",
                flat=True,
            )
            .first()
        )
    except (ImportError, ValueError):
        return ""
    return _canonical_hash(config) if config is not None else ""


def _canonical_hash(value):
    """Return the SHA-256 of canonical JSON data."""

    serialized = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(serialized.encode()).hexdigest()


def build_run_history(run):
    """Return trusted prior Run turns in chronological order."""

    history, _ = _build_run_history_data(run)
    return history


def _question_references_historical_attachment(question):
    """Return whether the current question clearly refers to an older file."""

    lowered = (question or "").lower()
    historical_marker = any(
        marker in lowered
        for marker in (
            "previous",
            "earlier",
            "之前",
            "刚才",
            "上一个",
            "上述",
        )
    )
    return bool(
        historical_marker and _clearly_referenced_attachment_kind(question)
    )


def _run_has_attachment_context(run):
    """Return whether a prior Run used an image or document attachment."""

    has_input_attachments = getattr(run, "has_input_attachments", None)
    if has_input_attachments is None:
        has_input_attachments = run.input_message.attachments.exists()
    if has_input_attachments:
        return True
    try:
        snapshot = run.execution.runtime_snapshot or {}
    except RunExecution.DoesNotExist:
        snapshot = {}
    return bool(
        snapshot.get("session_attachment_uuids")
        or snapshot.get("document_attachment_count")
    )


def _run_has_direct_attachment(run):
    """Return whether the current message directly supplied an attachment."""

    try:
        snapshot = run.execution.runtime_snapshot or {}
    except RunExecution.DoesNotExist:
        snapshot = {}
    if "direct_attachment_uuids" in snapshot:
        return bool(snapshot["direct_attachment_uuids"])
    if run.input_message.attachments.exists():
        return True
    return bool(snapshot.get("direct_attachment_uuids"))


def build_clarification_continuation_question(run, current_question):
    """Restore the original request and answers for a clarification retry."""

    if not run.retry_of_run_id:
        return current_question
    budget = get_history_budget()
    runs_by_id = {
        item.pk: item
        for item in Run.objects.filter(
            session_id=run.session_id,
            input_message__sequence__lte=run.input_message.sequence,
        ).select_related("input_message")
    }
    current = runs_by_id.get(run.pk, run)
    turns = []
    seen = set()
    while current.pk not in seen:
        seen.add(current.pk)
        if not current.retry_of_run_id:
            break
        parent = runs_by_id.get(current.retry_of_run_id)
        if parent is None:
            break
        detail = parent.termination_detail or {}
        request = detail.get("request")
        if (
            parent.status != Run.Status.AWAITING_USER_INPUT
            or detail.get("reason") != "needs_user_input"
            or not isinstance(request, dict)
        ):
            break
        clarification_question = str(request.get("question") or "").strip()
        answer = str(current.input_message.content or "").strip()
        if not clarification_question or not answer:
            break
        turns.append(
            (
                clarification_question[: budget["message_chars"]],
                answer[:CLARIFICATION_MAX_ANSWER_CHARS],
            )
        )
        if len(turns) > min(budget["pairs"], CLARIFICATION_MAX_PAIRS):
            turns.pop()
        current = parent

    if not turns:
        return current_question
    original_question = str(current.input_message.content or "").strip()

    sections = [
        "Original user request:",
        original_question[:CLARIFICATION_MAX_ORIGINAL_CHARS]
        or "(attachment-only request)",
    ]
    selected_turns = []
    clarification_chars = 0
    for clarification_question, answer in turns:
        block = [
            "Clarification question:",
            clarification_question,
            "User clarification:",
            answer,
        ]
        block_chars = sum(len(item) for item in block)
        if clarification_chars + block_chars > budget["total_chars"]:
            continue
        selected_turns.append(block)
        clarification_chars += block_chars
    for block in reversed(selected_turns):
        sections.extend(["", *block])

    raw_question = str(run.input_message.content or "").strip()
    if current_question and current_question.strip() != raw_question:
        sections.extend(
            [
                "",
                "Current execution prompt:",
                current_question[: budget["message_chars"]],
            ]
        )
    return "\n".join(sections)[:CLARIFICATION_MAX_PROMPT_CHARS]


def build_run_history_artifacts(run):
    """Return bounded deliverables from trusted prior Run attempts."""


    all_prior_runs = list(
        Run.objects.filter(
            session=run.session,
            input_message__sequence__lt=run.input_message.sequence,
        )
        .select_related("input_message")
        .prefetch_related("output_files")
        .order_by("input_message__sequence")
    )
    runs_by_id = {item.pk: item for item in all_prior_runs}
    cutoff_sequence = run.input_message.sequence
    if run.retry_of_run_id:
        root, _ = _retry_chain_root(run, runs_by_id)
        cutoff_sequence = root.input_message.sequence
    prior_runs = [
        item for item in all_prior_runs if item.input_message.sequence < cutoff_sequence
    ]
    latest_attempts = _latest_retry_attempts(prior_runs)
    selected = []
    total_bytes = 0
    for prior in reversed(latest_attempts):
        if not _assistant_output_is_trusted(prior):
            continue
        for output in reversed(list(prior.output_files.all())):
            if output.message_id is None:
                continue
            byte_size = int(output.byte_size or 0)
            content_hash = (output.content_hash or "").lower()
            if (
                not output.file
                or len(content_hash) != 64
                or any(
                    character not in "0123456789abcdef" for character in content_hash
                )
                or byte_size > settings.DELIVERABLE_MAX_BYTES
                or total_bytes + byte_size > settings.DELIVERABLE_MAX_BYTES
            ):
                continue
            selected.append(
                {
                    "uuid": str(output.uuid),
                    "filename": output.filename,
                    "content_type": output.content_type,
                    "byte_size": byte_size,
                    "content_hash": content_hash,
                    "source_run_uuid": str(prior.uuid),
                }
            )
            total_bytes += byte_size
            if len(selected) >= HISTORY_ARTIFACT_MAX_FILES:
                return list(reversed(selected))
    return list(reversed(selected))


def build_run_history_metadata(run):
    """Return non-sensitive counts describing Run history filtering."""

    _, metadata = _build_run_history_data(run)
    return metadata


def build_run_history_manifest(run):
    """Return identifiers and hashes for history actually sent to execution."""

    _, metadata = _build_run_history_data(run)
    return metadata["included_history"]


def _build_run_history_data(run):
    """Build trusted history and the corresponding filter counts."""

    budget = get_history_budget()
    all_prior_runs = list(
        Run.objects.filter(
            session=run.session,
            input_message__sequence__lt=run.input_message.sequence,
        )
        .select_related(
            "execution",
            "input_message",
            "output_message",
        )
        .annotate(
            has_input_attachments=Exists(
                MessageAttachment.objects.filter(
                    message_id=OuterRef("input_message_id")
                )
            )
        )
        .order_by("input_message__sequence")
    )
    runs_by_id = {item.pk: item for item in all_prior_runs}
    cutoff_sequence = run.input_message.sequence
    superseded_current_attempts = 0
    if run.retry_of_run_id:
        root, superseded_current_attempts = _retry_chain_root(
            run,
            runs_by_id,
        )
        cutoff_sequence = root.input_message.sequence
    personal = is_subscription_snapshot(getattr(getattr(run, "execution", None), "runtime_snapshot", {}))
    prior_runs = [
        item for item in all_prior_runs
        if item.input_message.sequence < cutoff_sequence
        and is_subscription_snapshot(getattr(getattr(item, "execution", None), "runtime_snapshot", {})) == personal
    ]
    attachment_history_runs_removed = 0
    if _run_has_direct_attachment(run) and not (
        _question_references_historical_attachment(run.input_message.content)
    ):
        attachment_history_runs_removed = sum(
            _run_has_attachment_context(item) for item in prior_runs
        )
        prior_runs = [
            item
            for item in prior_runs
            if not _run_has_attachment_context(item)
        ]
    latest_attempts = _latest_retry_attempts(prior_runs)
    limited_pairs = []
    limited_manifests = []
    total_chars = 0
    for prior in reversed(latest_attempts):
        entries = _trusted_history_entries(
            prior,
            budget["message_chars"],
        )
        pair_chars = sum(len(item["content"]) for item in entries)
        if total_chars + pair_chars > budget["total_chars"]:
            break
        if entries:
            limited_pairs.append(entries)
            message_by_role = {
                "user": prior.input_message,
                "assistant": prior.output_message,
            }
            limited_manifests.append(
                {
                    "run_uuid": str(prior.uuid),
                    "messages": [
                        {
                            "message_uuid": str(message_by_role[item["role"]].uuid),
                            "role": item["role"],
                            "chars": len(item["content"]),
                            "sha256": hashlib.sha256(
                                item["content"].encode()
                            ).hexdigest(),
                        }
                        for item in entries
                        if message_by_role[item["role"]] is not None
                    ],
                }
            )
            total_chars += pair_chars
        if len(limited_pairs) >= budget["pairs"]:
            break
    history = [item for pair in reversed(limited_pairs) for item in pair]
    metadata = {
        "history_runs_before_filtering": len(all_prior_runs),
        "history_runs_after_filtering": len(latest_attempts),
        "superseded_retry_attempts_removed": (
            superseded_current_attempts + len(prior_runs) - len(latest_attempts)
        ),
        "non_completed_assistant_outputs_excluded": sum(
            bool(
                prior.output_message_id and (prior.output_message.content or "").strip()
            )
            and not _assistant_output_is_trusted(prior)
            for prior in latest_attempts
        ),
        "attachment_history_runs_removed": attachment_history_runs_removed,
        "included_history": list(reversed(limited_manifests)),
    }
    return history, metadata


def _retry_chain_root(run, runs_by_id):
    """Return the first Run in a valid Retry chain."""

    seen = set()
    current = run
    attempts = 0
    while current.retry_of_run_id and current.pk not in seen:
        seen.add(current.pk)
        parent = runs_by_id.get(current.retry_of_run_id)
        if parent is None:
            break
        current = parent
        attempts += 1
    return current, attempts


def _latest_retry_attempts(prior_runs):
    """Collapse each Retry chain to its latest prior attempt."""

    runs_by_id = {item.pk: item for item in prior_runs}
    latest_by_root = {}
    for prior in prior_runs:
        root_id = prior.pk
        current = prior
        seen = set()
        while current.retry_of_run_id in runs_by_id and current.pk not in seen:
            seen.add(current.pk)
            current = runs_by_id[current.retry_of_run_id]
            root_id = current.pk
        latest_by_root[root_id] = prior
    return sorted(
        latest_by_root.values(),
        key=lambda item: item.input_message.sequence,
    )


def _trusted_history_entries(run, message_chars=HISTORY_MAX_MESSAGE_CHARS):
    """Build one bounded Run turn, excluding untrusted assistant output."""

    entries = []
    question = (run.input_message.content or "").strip()
    if question:
        entries.append(
            {
                "role": Message.Role.USER,
                "content": question[:message_chars],
            }
        )
    if _assistant_output_is_trusted(run) and run.output_message_id:
        answer = (run.output_message.content or "").strip()
        if answer:
            entries.append(
                {
                    "role": Message.Role.ASSISTANT,
                    "content": answer[:message_chars],
                }
            )
    return entries


def _assistant_output_is_trusted(run):
    """Return whether a Run's assistant output is safe as history."""

    if run.status == Run.Status.DONE:
        return run.outcome in {"", Run.Outcome.COMPLETED}
    return (
        run.status == Run.Status.AWAITING_USER_INPUT
        and (run.termination_detail or {}).get("reason") == "needs_user_input"
    )


def _recent_history_context(run):
    """Return the recent turns as a 'role: content' text block."""

    history = build_run_history(run)[-(QUERY_REWRITE_HISTORY_TURNS * 2) :]
    return "\n".join(f"{item['role']}: {item['content']}" for item in history)


def rewrite_query(run):
    """Rewrite a run's question into a contextual, search-optimized query.

    Uses the assistant's preprocess model to resolve conversational
    references and normalize wording toward the documents' terminology.
    Falls back to the original question when no preprocess model is set
    or the call fails, so dispatch never blocks on this step.
    """

    model_ref = (run.execution.runtime_snapshot or {}).get("model_refs", {}).get("preprocess")
    original = run_execution_question(run)
    if not model_ref:
        return {"question": original, "rewritten": False}

    context = _recent_history_context(run)
    user = (
        f"Conversation so far:\n{context}\n\n" if context else ""
    ) + f"Latest question: {original}\n\nRewritten search query:"
    try:
        result = run_completion(
            model_ref=model_ref,
            system=QUERY_REWRITE_SYSTEM,
            user=user,
            node_name="lens.query_rewrite",
            user_id=run.session.user_id,
            run_uuid=run.uuid,
        )
    except Exception as exc:
        return {"question": original, "rewritten": False, "error": str(exc)}

    text = (result.content or "").strip()
    rewritten = " ".join(text.split())[:QUERY_REWRITE_MAX_CHARS]
    if not rewritten:
        return {
            "question": original,
            "rewritten": False,
            "usage": result.usage,
        }
    return {
        "question": rewritten,
        "rewritten": rewritten != original.strip(),
        "original": original,
        "usage": result.usage,
    }


def _publish_lensnode_message(
    channel_layer, lensnode_uuid, message, *, best_effort=False
):
    """Publish one channel-layer message.

    Failures become a ``LensNodeDispatchError`` unless ``best_effort`` is set,
    in which case they are logged and swallowed so fire-and-forget commands
    never surface as request failures.
    """

    def publish(group_name):
        try:
            async_to_sync(channel_layer.group_send)(group_name, message)
        except Exception as exc:
            logger.warning("LensNode command dispatch failed lensnode=%s: %s", lensnode_uuid, exc)
            if not best_effort:
                raise LensNodeDispatchError("LENS_CHANNEL_LAYER_UNAVAILABLE") from exc

    if message.get("type") == "lensnode.run_start_v2":
        transaction.on_commit(partial(publish, protected_run_start_group_name(lensnode_uuid)))
    else:
        publish(lensnode_group_name(lensnode_uuid))


def _run_storage_identity(run):
    """Return the namespace pinned at dispatch for later Run commands."""

    execution = getattr(run, "execution", None)
    if run.tenant_id and execution and (execution.runtime_snapshot or {}).get("tenant_storage_v1"):
        return {"tenant_uuid": str(run.tenant_id)}
    return {}


def supports_chatgpt_read_only(lensnode):
    """Require an explicitly compatible LensNode before dispatching connector work."""
    return isinstance(lensnode.labels, dict) and lensnode.labels.get("chatgpt_read_only_v1") is True


def validate_runtime_dispatch(run, node, snapshot, *, resume=False):
    """Recheck the frozen node and runtime, including tenant subscription authorization."""

    contract = snapshot.get(SNAPSHOT_KEY)
    if (
        not frozen_runtime(contract) or contract["target_node_uuid"] != str(node.uuid)
        or not match_runtime(node, contract)
    ):
        raise LensNodeDispatchError("RUNTIME_UNAVAILABLE")
    if contract["model_mode"] != INSTANCE_MANAGED:
        if is_subscription_node(node):
            raise LensNodeDispatchError(SUBSCRIPTION_UNAVAILABLE)
        return
    if resume or run.parent_run_id or run.source != Run.Source.USER or run.tenant_id != run.session.tenant_id:
        raise LensNodeDispatchError(SUBSCRIPTION_SCOPE)
    if (
        not contract.get("subscription_authorization")
        or node.owner_tenant_id != run.tenant_id
        or subscription_authorization(node) != contract["subscription_authorization"]
    ):
        raise LensNodeDispatchError(SUBSCRIPTION_UNAVAILABLE)
    if contract.get("subscription_model_id") and contract["subscription_model_id"] not in subscription_model_options(node):
        raise LensNodeDispatchError(SUBSCRIPTION_MODEL_UNAVAILABLE)


def dispatch_run_to_lensnode(
    run,
    rewritten_question,
    subject_documents=None,
    resume=False,
    dispatch_id=None,
    *,
    _replay_protected_start=False,
):
    """Send a run_start command to the connected LensNode.

    ``resume`` marks a re-dispatch of a run that already has a checkpoint on
    the node: the node skips re-injecting the question/history and continues
    the run from its last checkpoint.
    """

    if run.source == Run.Source.AUTOMATION:
        from .automation import validate_automation_run

        validate_automation_run(run, check_schedule=not resume)
    if run.tenant_id != run.session.tenant_id or not nodes_available_to_tenant(run.tenant_id).filter(
        pk=run.lensnode_id
    ).exists():
        raise LensNodeDispatchError("LENSNODE_UNAVAILABLE")
    execution = run.execution
    runtime_snapshot = dict(execution.runtime_snapshot or {})
    if not frozen_runtime(runtime_snapshot.get(SNAPSHOT_KEY)):
        raise LensNodeDispatchError("RUNTIME_UNAVAILABLE")
    protected = requires_protected_run_start(run.lensnode.auth_token_hash)
    if protected and (dispatch_id is None or run.admission_id is None):
        raise LensNodeDispatchError("INVALID_RUN_DISPATCH_ID")
    subscription = is_subscription_snapshot(runtime_snapshot)
    run.lensnode.refresh_from_db()
    validate_runtime_dispatch(run, run.lensnode, runtime_snapshot, resume=resume)
    agent_runtime = runtime_snapshot.get(SNAPSHOT_KEY)
    chatgpt_read_only = runtime_snapshot.get("chatgpt_read_only_v1") is True
    report_delivery = run_uses_report_delivery(run, runtime_snapshot)
    testplanit_report = runtime_snapshot.get("testplanit_automation_v1") is True
    if report_delivery and resume:
        raise LensNodeDispatchError("REPORT_RESUME_UNSUPPORTED")
    if chatgpt_read_only and not LensNode.objects.filter(
        pk=run.lensnode_id, labels__chatgpt_read_only_v1=True,
    ).exists():
        raise LensNodeDispatchError("LENSNODE_UNAVAILABLE")
    if agent_runtime["task"] != execution.task:
        raise LensNodeDispatchError("RUNTIME_UNAVAILABLE")
    validate_execution_authority(run)
    if protected and not _replay_protected_start:
        from .protected_run_delivery import schedule_protected_run_start

        schedule_protected_run_start(run, rewritten_question, dispatch_id, resume, subject_documents)
        return
    if _replay_protected_start and not protected:
        raise LensNodeDispatchError("INVALID_RUN_DISPATCH_ID")

    from .datasource.packages import run_datasource_snapshots

    snapshots = [] if subscription else runtime_snapshot.get("datasource_snapshots")
    snapshot_changed = False
    if snapshots is None:
        try:
            snapshots = run_datasource_snapshots(run)
        except ValueError as exc:
            raise LensNodeDispatchError(str(exc)) from exc
        runtime_snapshot["datasource_snapshots"] = snapshots
        snapshot_changed = True
    if "tenant_storage_v1" not in runtime_snapshot:
        runtime_snapshot["tenant_storage_v1"] = bool(
            not resume and run.tenant_id and (run.lensnode.labels or {}).get("tenant_storage_v1")
            and (not run.parent_run_id or _run_storage_identity(run.parent_run))
        )
        snapshot_changed = True
    scoped_storage = runtime_snapshot["tenant_storage_v1"]
    if scoped_storage and not (run.lensnode.labels or {}).get("tenant_storage_v1"):
        raise LensNodeDispatchError("LENSNODE_TENANT_STORAGE_UNAVAILABLE")
    if snapshot_changed:
        execution.runtime_snapshot = runtime_snapshot
        if protected:
            if not RunExecution.objects.filter(pk=execution.pk, dispatch_id=dispatch_id).update(
                runtime_snapshot=runtime_snapshot,
            ):
                raise LensNodeDispatchError("INVALID_RUN_DISPATCH_ID")
        else:
            execution.save(update_fields=["runtime_snapshot"])
    model_refs = runtime_snapshot.get("model_refs") or {}
    runtime_settings = runtime_snapshot.get("settings")
    if not isinstance(runtime_settings, dict):
        runtime_settings = run.session.assistant.settings
    features_payload = (
        runtime_settings.get("features") if isinstance(runtime_settings, dict) else None
    )
    if not isinstance(features_payload, dict):
        features_payload = {}
    if subject_documents is None:
        subject_documents = get_run_document_attachments(run.uuid)
    subject_documents = [
        {
            "uuid": item["uuid"],
            "original_name": item["original_name"],
            "mime_type": item["mime_type"],
            "byte_size": item["byte_size"],
            "content_hash": item["content_hash"],
        }
        for item in subject_documents
    ]
    if subject_documents and not supports_document_attachments(run.lensnode):
        raise LensNodeDispatchError("DOCUMENT_ATTACHMENTS_UNSUPPORTED_BY_LENSNODE")
    channel_layer = get_channel_layer()
    if channel_layer is None:
        raise LensNodeDispatchError("LENS_CHANNEL_LAYER_UNAVAILABLE")

    agent_rounds = (
        execution.agent_rounds
        or run.session.assistant.agent_rounds
        or Assistant.AgentRounds.BALANCED
    )
    run_timeout_s = execution.run_timeout_s or run_timeout_for_rounds(agent_rounds)
    elapsed_s = (
        max((timezone.now() - run.started_at).total_seconds(), 0)
        if run.started_at
        else 0
    )
    remaining_run_timeout_s = max(run_timeout_s - elapsed_s, 0)
    history_artifacts = (
        build_run_history_artifacts(run) if execution.task == "general_chat" and not subscription else []
    )
    answer_language = normalize_answer_language(
        runtime_snapshot.get("answer_language") or run.session.preferred_language
    )
    selected_image_uuids = set(runtime_snapshot.get("session_attachment_uuids") or [])
    image_attachments = MessageAttachment.objects.filter(
        session=run.session,
        kind=MessageAttachment.Kind.IMAGE,
        uuid__in=selected_image_uuids,
    )
    if not selected_image_uuids:
        image_attachments = run.input_message.attachments.filter(
            kind=MessageAttachment.Kind.IMAGE
        )
    image_data_urls = []
    for attachment in image_attachments.order_by("created_at", "pk"):
        data_url = attachment_data_url(attachment)
        if not data_url:
            raise LensNodeDispatchError("ATTACHMENT_UNREADABLE")
        image_data_urls.append(data_url)
    actual_features = set()
    if subject_documents:
        actual_features.add("subject_documents")
    if image_data_urls:
        actual_features.add("input_images")
    if not actual_features.issubset(agent_runtime["features"]):
        raise LensNodeDispatchError("RUNTIME_UNAVAILABLE")
    agent_model_ref = model_refs.get("multimodal" if image_data_urls else "agent") or ""
    if not subscription and not agent_model_ref:
        missing_model_error = missing_platform_model_error(agent_runtime["runtime_id"])
        if missing_model_error:
            raise LensNodeDispatchError(missing_model_error)
    rewritten_question = build_clarification_continuation_question(
        run,
        rewritten_question,
    )
    trace_cursor = run.trace_events.aggregate(
        last_sequence=Max("sequence"),
        last_attempt=Max("attempt"),
    )
    last_trace_sequence = int(trace_cursor["last_sequence"] or 0)
    last_trace_attempt = int(trace_cursor["last_attempt"] or 0)
    decision_gates = build_decision_gates(execution.loaded_plugins)
    decision_analyses = build_decision_analyses(execution.loaded_plugins)
    report_options = {}
    if report_delivery:
        report_options = {
            "automation_deliverables_v1": True,
            "automation_reference_time": runtime_snapshot.get("automation_reference_time"),
        }
        if testplanit_report:
            report_options["testplanit_automation_v1"] = True
        if "engineering_report_required" in runtime_snapshot:
            report_options["engineering_report_required"] = runtime_snapshot["engineering_report_required"]
        elif "execution_profile" not in runtime_snapshot:
            report_options["automation_task_name"] = runtime_snapshot.get("automation_task_name")
    if dispatch_id is not None and not _replay_protected_start:
        if not record_run_dispatch_attempt(
            run.uuid,
            dispatch_id,
            run.lensnode.uuid,
            expected_admission_id=run.admission_id,
        ):
            raise LensNodeDispatchError("INVALID_RUN_DISPATCH_ID")
    _publish_lensnode_message(
        channel_layer,
        run.lensnode.uuid,
        {
            "type": "lensnode.run_start_v2" if protected else "lensnode.command",
            "payload": {
                "type": "run_start_v2" if protected else "run_start",
                **({"admission_id": str(run.admission_id)} if protected else {}),
                "run_uuid": str(run.uuid),
                "session_uuid": str(run.session.uuid),
                **({"tenant_uuid": str(run.tenant_id)} if scoped_storage else {}),
                "parent_run_uuid": (
                    str(run.parent_run.uuid) if run.parent_run_id else ""
                ),
                "parent_session_uuid": (
                    str(run.parent_run.session.uuid)
                    if run.parent_run_id
                    else ""
                ),
                "dispatch_id": str(dispatch_id) if dispatch_id else None,
                "delivery_fence_v1": dispatch_id is not None,
                "trace_dispatch_fence_v1": dispatch_id is not None,
                "task": execution.task,
                SNAPSHOT_KEY: agent_runtime,
                "features": features_payload,
                **({"chatgpt_read_only_v1": True} if chatgpt_read_only else {}),
                **report_options,
                "question": rewritten_question,
                "image_data_urls": image_data_urls,
                "answer_language": answer_language,
                "subject_documents": subject_documents,
                "vision_model_ref": model_refs.get("multimodal") or "",
                "history": build_run_history(run),
                "history_artifacts": history_artifacts,
                "target_dirs": execution.target_dirs,
                "datasource_snapshots": snapshots,
                "workspace_guide": runtime_snapshot.get("workspace_guide", ""),
                "assistant_capability": runtime_snapshot.get(
                    "assistant_capability", "general_chat"
                ),
                "routing_mode": runtime_snapshot.get("routing_mode", "direct"),
                "routing_assistant_uuid": runtime_snapshot.get(
                    "routing_assistant_uuid", ""
                ),
                "routing_assistant_uuids": runtime_snapshot.get(
                    "routing_assistant_uuids", []
                ),
                "routing_assistant_explicit": bool(
                    runtime_snapshot.get("routing_assistant_explicit")
                ),
                "subagents": _runtime_subagents(runtime_snapshot.get("subagents", []), run.tenant_id),
                "loaded_skills": resolve_loaded_skill_environment(
                    execution.loaded_skills, tenant_id=run.tenant_id, assistant=run.session.assistant,
                ),
                "loaded_mcps": resolve_loaded_mcp_environment(
                    execution.loaded_mcps, tenant_id=run.tenant_id,
                ),
                "loaded_plugins": execution.loaded_plugins,
                "decision_gates": decision_gates,
                "decision_analyses": decision_analyses,
                "decision_model": runtime_snapshot.get("decision_model") or {},
                "agent_model_ref": (agent_model_ref),
                "agent_rounds": agent_rounds,
                "max_agent_turns": 0 if subscription else (
                    runtime_snapshot.get("max_agent_turns", 0)
                    if "deep_thinking" in runtime_snapshot else max_agent_turns_for_rounds(agent_rounds)
                ),
                **({"deep_thinking": runtime_snapshot["deep_thinking"]} if (
                    not subscription and "deep_thinking" in runtime_snapshot
                ) else {}),
                "resume": resume,
                "run_timeout_s": run_timeout_s,
                "remaining_run_timeout_s": remaining_run_timeout_s,
                "token_budget": {
                    "profile": execution.token_budget_profile,
                    "max_tokens": execution.token_budget_max_tokens,
                    "final_reserve_tokens": (
                        execution.token_budget_final_reserve_tokens
                    ),
                },
                "tool_budget": runtime_snapshot.get("tool_budget"),
                "trace_cursor": last_trace_sequence,
                "trace_attempt": max(
                    last_trace_attempt + (1 if resume else 0),
                    1,
                ),
                "trace_context": {
                    "trace_id": trace_id_for_run(run.uuid),
                    "root_observation_id": root_observation_id_for_run(run.uuid),
                },
                "settings": runtime_settings,
            },
        },
    )
    logger.info(
        "run command published run_uuid=%s dispatch_id=%s resume=%s",
        run.uuid,
        dispatch_id,
        resume,
    )


def cancel_run_on_lensnode(run):
    """Send a run_cancel command to the connected LensNode."""

    channel_layer = get_channel_layer()
    if channel_layer is None:
        return None
    dispatched_nodes = set(
        RunDispatchAttempt.objects.filter(run=run).values_list("lensnode__uuid", flat=True)
    )
    target_nodes = dispatched_nodes | ({run.lensnode.uuid} if run.lensnode_id else set())
    for node_uuid in target_nodes:
        dispatch_stops = [
            {
                "dispatch_id": str(attempt.dispatch_id),
                "executor_instance_id": attempt.delivery_executor_instance_id,
                "workspace_id": attempt.delivery_workspace_id,
            }
            for attempt in RunDispatchAttempt.objects.filter(
                run=run, lensnode__uuid=node_uuid,
            ).filter(
                Q(dispatch_stopped_at__isnull=True),
            ).exclude(delivery_connection_id="").exclude(delivery_executor_instance_id="").exclude(
                delivery_workspace_id=""
            )[:1024]
        ]
        _publish_lensnode_message(
            channel_layer,
            node_uuid,
            {
                "type": "lensnode.command",
                "payload": {
                    "type": "run_cancel",
                    "run_uuid": str(run.uuid),
                    **_run_storage_identity(run),
                    **({"confirm_stopped": True} if node_uuid in dispatched_nodes else {}),
                    **({"dispatch_stops": dispatch_stops} if dispatch_stops else {}),
                },
            },
            best_effort=True,
        )
    return None


@transaction.atomic
def record_run_dispatch_stopped(
    run_uuid, lensnode_uuid, frame, *, protected_token_hash="", protected_executor_instance_id="",
):
    """Record a bound stop and release only fully fenced protected work."""

    if not isinstance(frame, dict) or not isinstance(frame.get("stop_confirmed_at"), str):
        return False
    try:
        confirmed_at = timezone.datetime.fromisoformat(frame["stop_confirmed_at"])
        dispatch_id = uuid.UUID(str(frame.get("dispatch_id")))
    except (TypeError, ValueError):
        return False
    if not timezone.is_aware(confirmed_at):
        return False
    if protected_token_hash:
        node_lock = {"no_key": True} if connection.vendor == "postgresql" else {}
        if not requires_protected_run_start(protected_token_hash) or not LensNode.objects.select_for_update(
            **node_lock
        ).filter(
            uuid=lensnode_uuid, auth_token_hash=protected_token_hash, token_revoked=False,
            enrollment_status__in=LensNode.approved_statuses(),
        ).first():
            return False
    run = Run.objects.select_for_update().filter(uuid=run_uuid).first()
    if run is None or run.status not in TERMINAL_RUN_STATUSES:
        return False
    # Delivery claims lock the node before the Run; do not lock the joined node here.
    attempt = RunDispatchAttempt.objects.select_for_update(of=("self",)).filter(
        run=run, lensnode__uuid=lensnode_uuid, dispatch_id=dispatch_id,
    ).first()
    if (
        attempt is None or not attempt.delivery_connection_id
        or not attempt.delivery_workspace_id or not attempt.delivery_executor_instance_id
    ):
        return False
    if attempt.protected_admission_id is not None:
        if not protected_token_hash or protected_executor_instance_id != attempt.delivery_executor_instance_id:
            # A restart or cloned workspace can replay the ledger but does not own the original process lock.
            return False
    if (
        frame.get("workspace_id") != attempt.delivery_workspace_id
        or frame.get("executor_instance_id") != attempt.delivery_executor_instance_id
        or any(item != attempt.delivery_executor_instance_id for item in attempt.executor_instance_ids or [])
    ):
        return False
    if attempt.dispatch_stopped_at is None:
        attempt.dispatch_stopped_at = confirmed_at
        attempt.stopped_at = attempt.stopped_at or confirmed_at
        attempt.save(update_fields=["dispatch_stopped_at", "stopped_at"])
    elif attempt.dispatch_stopped_at != confirmed_at:
        return False
    if attempt.protected_admission_id is not None and all(
        other.protected_admission_id is not None
        and (other.dispatch_stopped_at is not None or _is_unclaimed_protected_dispatch(other))
        for other in RunDispatchAttempt.objects.filter(run=run, lensnode_id=attempt.lensnode_id)
    ):
        RunTenantReservation.objects.filter(
            run_uuid=run.uuid, lensnode_id=attempt.lensnode_id, released_at__isnull=True,
        ).update(released_at=timezone.now())
    return True


def _is_unclaimed_protected_dispatch(attempt):
    """A protected wire command cannot start until this binding is committed."""

    return (
        attempt.protected_admission_id is not None and not attempt.delivery_connection_id
        and not attempt.delivery_executor_instance_id and not attempt.delivery_workspace_id
        and not attempt.executor_instance_ids
    )


def release_undispatched_run_reservations(run):
    """Release reservations for nodes with no possible dispatch delivery.

    The caller must hold the Run row lock in an atomic transaction so that a
    dispatch attempt cannot be created between the check and the release. A
    requeued Run must also have its previous admission cleared.
    """

    requeued = run.status == Run.Status.QUEUED and run.admission_id is None
    if not connection.in_atomic_block or (run.status not in TERMINAL_RUN_STATUSES and not requeued):
        raise RuntimeError("A terminal or fenced queued Run must be locked before releasing reservations")
    dispatched_nodes = RunDispatchAttempt.objects.filter(run=run).exclude(
        protected_admission_id__isnull=False,
        delivery_connection_id="",
        delivery_executor_instance_id="",
        delivery_workspace_id="",
        executor_instance_ids=[],
    ).values("lensnode_id")
    reservations = RunTenantReservation.objects.filter(
        run_uuid=run.uuid, released_at__isnull=True
    ).exclude(lensnode_id__in=dispatched_nodes)
    lease = ProtectedRunPreprocessing.objects.filter(run=run).first()
    if lease is not None:
        if not requeued and not lease.matches(run):
            return 0
        reservations = reservations.filter(lensnode_id=lease.lensnode_id, tenant_id=lease.tenant_id)
    return reservations.update(released_at=timezone.now())


@transaction.atomic
def retry_terminal_run_stops(lensnode_uuid, limit=100):
    """Retry stops for cancelled, expired, or terminal reserved Runs."""

    now = timezone.now()
    unreleased_reservation = Exists(
        RunTenantReservation.objects.filter(
            run_uuid=OuterRef("run__uuid"),
            lensnode_id=OuterRef("lensnode_id"),
            released_at__isnull=True,
        )
    )
    attempts = list(
        RunDispatchAttempt.objects.select_for_update(of=("self",), skip_locked=True)
        .select_related("run", "lensnode")
        .annotate(has_unreleased_reservation=unreleased_reservation)
        .filter(
            lensnode__uuid=lensnode_uuid,
        )
        .filter(
            Q(stopped_at__isnull=True)
            | (
                Q(dispatch_stopped_at__isnull=True)
                & ~Q(delivery_connection_id="")
                & ~Q(delivery_executor_instance_id="")
                & ~Q(delivery_workspace_id="")
            ),
        )
        .filter(
            Q(run__status=Run.Status.CANCELLED)
            | Q(
                run__status=Run.Status.FAILED,
                run__error__in=[
                    "LENS_RUN_TIMEOUT",
                    "LENSNODE_RESUME_EXPIRED",
                    "LENSNODE_DISCONNECTED",
                ],
            )
            | Q(
                run__status=Run.Status.DONE,
                has_unreleased_reservation=True,
            )
            | Q(
                run__status=Run.Status.AWAITING_USER_INPUT,
                has_unreleased_reservation=True,
                protected_admission_id__isnull=False,
            )
            | Q(
                run__status=Run.Status.FAILED,
                has_unreleased_reservation=True,
            )
        )
        .order_by(F("stop_requested_at").asc(nulls_first=True), "pk")[: max(1, min(int(limit), 500))]
    )
    if not attempts:
        return 0
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return 0
    sent = 0
    seen_runs = set()
    for attempt in attempts:
        if attempt.run_id in seen_runs:
            continue
        seen_runs.add(attempt.run_id)
        dispatch_stops = [
            {
                "dispatch_id": str(item.dispatch_id),
                "executor_instance_id": item.delivery_executor_instance_id,
                "workspace_id": item.delivery_workspace_id,
            }
            for item in attempts
            if item.run_id == attempt.run_id and item.delivery_connection_id
            and item.delivery_executor_instance_id and item.delivery_workspace_id
            and item.dispatch_stopped_at is None
        ]
        _publish_lensnode_message(
            channel_layer,
            attempt.lensnode.uuid,
            {
                "type": "lensnode.command",
                "payload": {
                    "type": "run_cancel",
                    "run_uuid": str(attempt.run.uuid),
                    **_run_storage_identity(attempt.run),
                    "confirm_stopped": True,
                    **({"dispatch_stops": dispatch_stops} if dispatch_stops else {}),
                },
            },
            best_effort=True,
        )
        sent += 1
    RunDispatchAttempt.objects.filter(pk__in=[attempt.pk for attempt in attempts]).update(stop_requested_at=now)
    return sent


@transaction.atomic
def cancel_descendant_runs(root_run):
    """Cancel active descendant Runs and return their node payloads."""

    pending = [root_run.pk]
    descendants = []
    seen = set()
    while pending:
        parent_id = pending.pop()
        child_ids = list(
            Run.objects.filter(
                parent_run_id=parent_id,
                tenant_id=root_run.tenant_id,
                session__tenant_id=root_run.tenant_id,
            ).values_list("pk", flat=True)
        )
        for child_id in child_ids:
            if child_id in seen:
                continue
            seen.add(child_id)
            pending.append(child_id)
            descendants.append(child_id)
    if not descendants:
        return []
    now = timezone.now()
    runs = list(
        Run.objects.select_for_update(of=("self",))
        .select_related("lensnode")
        .filter(
            pk__in=descendants,
            tenant_id=root_run.tenant_id,
            session__tenant_id=root_run.tenant_id,
            status__in=[Run.Status.QUEUED, Run.Status.RUNNING, Run.Status.STREAMING],
        )
        .order_by("pk")
    )
    cancelled_ids = []
    for run in runs:
        run.status = Run.Status.CANCELLED
        run.resume_by = None
        run.finished_at = now
        run.save(update_fields=["status", "resume_by", "finished_at", "updated_at"])
        release_undispatched_run_reservations(run)
        cancelled_ids.append(run.pk)
    RunExecution.objects.filter(run_id__in=cancelled_ids).update(
        status=RunExecution.Status.CANCELLED,
        finished_at=now,
    )
    return runs


def cancel_datasource_sync_on_lensnode(lensnode, task_id):
    """Send a datasource_cancel command to the connected LensNode."""

    if lensnode is None or not task_id:
        return None
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return None
    _publish_lensnode_message(
        channel_layer,
        lensnode.uuid,
        {
            "type": "lensnode.command",
            "payload": {
                "type": "datasource_cancel",
                "task_id": str(task_id),
            },
        },
        best_effort=True,
    )
    return None


def cancel_datasource_upload_on_lensnode(lensnode, task_id):
    """Request cancellation of a managed workspace upload."""

    return cancel_datasource_sync_on_lensnode(lensnode, task_id)


def cancel_datasource_conversion_on_lensnode(lensnode, task_id):
    """Request safe cancellation of a managed workspace conversion."""

    if lensnode is None or not task_id:
        return None
    from agentcore_task.adapters.django.models import TaskExecution

    task = TaskExecution.objects.filter(task_id=task_id, module="lens_datasource_conversion").first()
    if task is None:
        return None
    metadata = task.metadata or {}
    if metadata.get("lensnode_uuid") and str(metadata["lensnode_uuid"]) != str(lensnode.uuid):
        return None
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return None
    _publish_lensnode_message(
        channel_layer,
        lensnode.uuid,
        {
            "type": "lensnode.command",
            "payload": {
                "type": "datasource_convert_cancel",
                "task_id": str(task_id),
                "datasource_uuid": str(metadata.get("datasource_uuid") or ""),
            },
        },
        best_effort=True,
    )
    return None


RUN_ACTIVITY_THROTTLE_SECONDS = 15


def touch_run_activity(run_pk):
    """Bump a run's last_activity_at, throttled to avoid per-token writes.

    Streamed output and node events call this on every frame; the
    conditional update only writes when the stamp is stale, so the idle
    reaper has a fresh signal without a database write per token.
    """

    now = timezone.now()
    Run.objects.filter(pk=run_pk).filter(
        Q(last_activity_at__isnull=True)
        | Q(last_activity_at__lt=now - timedelta(seconds=RUN_ACTIVITY_THROTTLE_SECONDS))
    ).update(last_activity_at=now)


@transaction.atomic
def append_lensnode_output(
    run_uuid,
    content_delta="",
    final_content=None,
    reset=False,
    citations=None,
    planned_evidence=None,
    expected_dispatch_id=None,
    expected_lensnode_uuid=None,
):
    """Persist output content streamed back from a LensNode.

    When reset is True the accumulated content is replaced by the delta
    rather than appended. Reset remains supported for older LensNodes;
    current nodes buffer tool-call turns and publish only final answers.
    """

    run = Run.objects.select_related("output_message").select_for_update(of=("self",)).filter(uuid=run_uuid).first()
    if run is None or not _matches_run_dispatch(run, expected_dispatch_id, expected_lensnode_uuid):
        return None
    if run.status in TERMINAL_RUN_STATUSES:
        return run
    if run.output_message is None:
        return run
    if final_content:
        run.output_message.content = final_content
    elif final_content is not None:
        # an empty final reconciliation must not wipe streamed content
        pass
    elif reset:
        run.output_message.content = content_delta
    else:
        run.output_message.content = f"{run.output_message.content}{content_delta}"
    run.output_message.run = run
    run.output_message.save(update_fields=["content", "run"])
    run_update_fields = []
    if citations is not None:
        run.citations = sanitize_run_citations(citations)
        run_update_fields.append("citations")
    if planned_evidence is not None:
        run.planned_evidence = sanitize_planned_evidence(planned_evidence)
        run_update_fields.append("planned_evidence")
    if run_update_fields:
        run.save(update_fields=run_update_fields)
    touch_run_activity(run.pk)
    transaction.on_commit(
        lambda run_uuid=str(run_uuid), dispatch_id=expected_dispatch_id, lensnode_uuid=expected_lensnode_uuid:
        _mirror_run_output_after_commit(run_uuid, dispatch_id, lensnode_uuid)
    )
    return run


def _mirror_run_output_after_commit(run_uuid, expected_dispatch_id=None, expected_lensnode_uuid=None):
    """Mirror committed output only when its dispatch is still current."""

    try:
        with transaction.atomic():
            run = (
                Run.objects.select_related("output_message")
                .select_for_update(of=("self",))
                .filter(uuid=run_uuid)
                .first()
            )
            if run is None or run.output_message is None or not _matches_run_dispatch(
                run, expected_dispatch_id, expected_lensnode_uuid
            ):
                return
            cache.set(run_live_cache_key(str(run_uuid)), run.output_message.content or "", RUN_LIVE_CACHE_TTL_SECONDS)
    except Exception:
        logger.warning("Unable to mirror live output for run %s", run_uuid, exc_info=True)


def _parse_dispatch_id(dispatch_id):
    """Return a UUID for a protocol dispatch identifier or None."""

    try:
        return uuid.UUID(str(dispatch_id))
    except (TypeError, ValueError, AttributeError):
        return None


def _matches_run_dispatch(run, dispatch_id, lensnode_uuid):
    """Check a message's dispatch identity while its Run row is locked."""

    if dispatch_id is None and lensnode_uuid is None:
        return True
    parsed = _parse_dispatch_id(dispatch_id)
    if parsed is None or not lensnode_uuid or run.status == Run.Status.QUEUED:
        return False
    if not LensNode.objects.filter(pk=run.lensnode_id, uuid=lensnode_uuid).exists():
        return False
    return RunExecution.objects.filter(run_id=run.pk, dispatch_id=parsed).exists()


_UNSPECIFIED_ADMISSION_ID = object()


@transaction.atomic
def record_run_dispatch_attempt(
    run_uuid, dispatch_id, lensnode_uuid, expected_admission_id=_UNSPECIFIED_ADMISSION_ID
):
    """Persist a dispatch identity before its command enters the network."""

    parsed_dispatch_id = _parse_dispatch_id(dispatch_id)
    if parsed_dispatch_id is None:
        return False
    run = Run.objects.select_for_update(of=("self",)).filter(
        uuid=run_uuid,
        lensnode__uuid=lensnode_uuid,
    ).first()
    if run is None or run.status not in {Run.Status.RUNNING, Run.Status.STREAMING}:
        return False
    if (
        expected_admission_id is not _UNSPECIFIED_ADMISSION_ID
        and run.admission_id != expected_admission_id
    ):
        return False
    execution = RunExecution.objects.select_for_update().filter(run=run).first()
    if execution is None or execution.dispatch_id != parsed_dispatch_id:
        return False
    if RunStopConfirmation.objects.filter(run=run, lensnode=run.lensnode).exists():
        return False
    protected = requires_protected_run_start(run.lensnode.auth_token_hash)
    if protected and (run.admission_id is None or expected_admission_id is _UNSPECIFIED_ADMISSION_ID):
        return False
    protected_admission_id = run.admission_id if protected else None
    attempt, created = RunDispatchAttempt.objects.get_or_create(
        dispatch_id=parsed_dispatch_id,
        defaults={"run": run, "lensnode_id": run.lensnode_id, "protected_admission_id": protected_admission_id},
    )
    return created or (
        attempt.run_id == run.pk and attempt.lensnode_id == run.lensnode_id
        and attempt.protected_admission_id == protected_admission_id
    )


@transaction.atomic
def claim_run_dispatch_delivery(
    run_uuid, dispatch_id, lensnode_uuid, connection_id, token_hash, executor_instance_id="", workspace_id="",
    *, expected_admission_id=_UNSPECIFIED_ADMISSION_ID, runtime_contract=None,
):
    """Bind a recorded dispatch to the first authenticated socket that receives it.

    A reconnect must create a fresh dispatch identity before receiving a new
    ``run_start``. This prevents a superseded socket and its replacement from
    both starting the same dispatch during a connection handover.
    """

    parsed_dispatch_id = _parse_dispatch_id(dispatch_id)
    connection_id = str(connection_id or "")
    token_hash = str(token_hash or "")
    executor_instance_id = str(executor_instance_id or "").strip()
    workspace_id = str(workspace_id or "").strip()
    if workspace_id:
        try:
            workspace_id = str(uuid.UUID(workspace_id))
        except (TypeError, ValueError, AttributeError):
            return False
    try:
        parsed_run_uuid = uuid.UUID(str(run_uuid))
    except (TypeError, ValueError, AttributeError):
        return False
    if (
        parsed_dispatch_id is None
        or not connection_id
        or len(connection_id) > 128
        or not token_hash
        or len(executor_instance_id) > 128
    ):
        return False
    node_lock = {"no_key": True} if connection.vendor == "postgresql" else {}
    node = (
        LensNode.objects.select_for_update(**node_lock)
        .filter(
            uuid=lensnode_uuid,
            connection_id=connection_id,
            auth_token_hash=token_hash,
            token_revoked=False,
            enrollment_status__in=LensNode.approved_statuses(),
        )
        .first()
    )
    if node is None:
        return False
    run = Run.objects.select_for_update().filter(uuid=parsed_run_uuid, lensnode=node).first()
    if run is None or run.status not in {Run.Status.RUNNING, Run.Status.STREAMING}:
        return False
    if expected_admission_id is not _UNSPECIFIED_ADMISSION_ID and run.admission_id != expected_admission_id:
        return False
    execution = RunExecution.objects.select_for_update().filter(run=run).first()
    if execution is None or execution.dispatch_id != parsed_dispatch_id:
        return False
    snapshot = execution.runtime_snapshot or {}
    if runtime_contract is not None and runtime_contract != snapshot.get(SNAPSHOT_KEY):
        return False
    attempt = RunDispatchAttempt.objects.select_for_update().filter(
        run=run,
        lensnode=node,
        dispatch_id=parsed_dispatch_id,
    ).first()
    if attempt is None or attempt.stopped_at is not None:
        return False
    if not attempt.delivery_connection_id:
        from .automation import validate_automation_run

        snapshot = execution.runtime_snapshot or {}
        try:
            if run.source == Run.Source.AUTOMATION:
                resuming = ProtectedRunStart.objects.filter(attempt=attempt, resume=True).exists()
                validate_automation_run(run, check_schedule=not resuming)
            if (
                snapshot.get("execution_profile")
                or run.source == Run.Source.AUTOMATION
                or snapshot.get("agent_token_ref") is not None
                or run.session.source == Session.Source.CHATGPT
            ):
                validate_execution_authority(run)
        except LensNodeDispatchError as exc:
            fail_unclaimed_run(run, execution, exc)
            return False
    protected = requires_protected_run_start(token_hash)
    if protected and (
        expected_admission_id is _UNSPECIFIED_ADMISSION_ID
        or attempt.protected_admission_id is None or attempt.protected_admission_id != run.admission_id
        or (run.resume_by is not None and run.resume_by <= timezone.now())
    ):
        return False
    if protected and RunDispatchAttempt.objects.filter(run=run).exclude(delivery_connection_id="").exclude(
        lensnode=node, delivery_workspace_id=workspace_id, delivery_executor_instance_id=executor_instance_id,
    ).exists():
        # A new process may have a copied workspace ledger and independent local locks.
        return False
    if attempt.delivery_connection_id and attempt.delivery_connection_id != connection_id:
        return False
    if attempt.delivery_executor_instance_id and attempt.delivery_executor_instance_id != executor_instance_id:
        return False
    if attempt.delivery_workspace_id and attempt.delivery_workspace_id != workspace_id:
        return False
    try:
        validate_runtime_dispatch(run, node, snapshot)
    except LensNodeDispatchError as exc:
        if not attempt.delivery_connection_id:
            fail_unclaimed_run(run, execution, exc)
        return False
    if attempt.delivery_connection_id:
        return True
    attempt.delivery_connection_id = connection_id
    attempt.delivery_executor_instance_id = executor_instance_id
    attempt.delivery_workspace_id = workspace_id
    attempt.save(update_fields=["delivery_connection_id", "delivery_executor_instance_id", "delivery_workspace_id"])
    return True


def fail_unclaimed_run(run, execution, exc):
    """End a locked Run after its first start grant was denied."""

    now = timezone.now()
    run.status = Run.Status.FAILED
    run.error = str(exc)
    run.finished_at = now
    run.save(update_fields=["status", "error", "finished_at", "updated_at"])
    execution.status = RunExecution.Status.FAILED
    execution.finished_at = now
    execution.save(update_fields=["status", "finished_at"])
    release_undispatched_run_reservations(run)
    fail_running_steps_for_runs([run.id])


@transaction.atomic(durable=True)
def claim_protected_run_start(payload, lensnode_uuid, connection_id, token, executor_id, workspace_id, nonce):
    """Return a socket-specific start proof only after the database claim commits."""

    token_hash = hash_lensnode_token(token)
    contract = payload.get(SNAPSHOT_KEY)
    if (
        payload.get("type") != "run_start_v2" or not requires_protected_run_start(token_hash)
        or not executor_id or not frozen_runtime(contract)
    ):
        return None
    fields = (payload.get("run_uuid"), payload.get("admission_id"), payload.get("dispatch_id"), workspace_id, nonce)
    parsed = tuple(_parse_dispatch_id(value) for value in fields)
    if None in parsed or tuple(map(str, parsed)) != fields:
        return None
    run_uuid, admission_id, dispatch_id, _, _ = parsed
    if not claim_run_dispatch_delivery(
        run_uuid, dispatch_id, lensnode_uuid, connection_id, token_hash, executor_id, workspace_id,
        expected_admission_id=admission_id, runtime_contract=contract,
    ):
        return None
    identity = [str(run_uuid), str(admission_id), str(dispatch_id), workspace_id, executor_id, nonce]
    return sign_protected_run_start(token, identity)


def _normalize_stop_execution(item):
    """Return the bounded identity of one node-reported execution."""

    if not isinstance(item, dict):
        return None
    dispatch_id = _parse_dispatch_id(item.get("dispatch_id"))
    executor_instance_id = item.get("executor_instance_id")
    if not isinstance(executor_instance_id, str):
        return None
    executor_instance_id = executor_instance_id.strip()
    if dispatch_id is None or not executor_instance_id or len(executor_instance_id) > 128:
        return None
    return {"dispatch_id": str(dispatch_id), "executor_instance_id": executor_instance_id}


@transaction.atomic
def record_run_stop_confirmation(run_uuid, lensnode_uuid, frame):
    """Persist stop evidence only when it names a known dispatch attempt."""

    if not isinstance(frame, dict):
        return False
    confirmed_at = frame.get("stop_confirmed_at")
    try:
        parsed_confirmed_at = timezone.datetime.fromisoformat(confirmed_at) if isinstance(confirmed_at, str) else None
    except ValueError:
        return False
    if parsed_confirmed_at is None or not timezone.is_aware(parsed_confirmed_at):
        return False
    executions = frame.get("started_executions")
    normalized = (
        [_normalize_stop_execution(item) for item in executions]
        if isinstance(executions, list) and len(executions) <= 1024
        else []
    )
    if not normalized or any(item is None for item in normalized):
        return False
    if len({(item["dispatch_id"], item["executor_instance_id"]) for item in normalized}) != len(normalized):
        return False
    run = Run.objects.select_for_update().filter(uuid=run_uuid).first()
    if run is None:
        return False
    attempt_rows = RunDispatchAttempt.objects.select_for_update(of=("self",)).filter(
        run=run, lensnode__uuid=lensnode_uuid
    )
    if not attempt_rows.exists():
        return False
    evidence_node = attempt_rows.first().lensnode
    dispatch_ids = {item["dispatch_id"] for item in normalized}
    attempts = {
        str(attempt.dispatch_id): attempt
        for attempt in attempt_rows.filter(dispatch_id__in=dispatch_ids)
    }
    if set(attempts) != dispatch_ids:
        return False
    for dispatch_id, attempt in attempts.items():
        expected_executor = attempt.delivery_executor_instance_id
        if expected_executor and any(
            item["dispatch_id"] == dispatch_id
            and item["executor_instance_id"] != expected_executor
            for item in normalized
        ):
            return False
        if attempt.delivery_workspace_id and frame.get("workspace_id") != attempt.delivery_workspace_id:
            return False
    known_attempts = list(
        RunDispatchAttempt.objects.select_for_update().filter(run=run, lensnode=evidence_node)
    )
    known_pairs = {
        (str(attempt.dispatch_id), executor_id)
        for attempt in known_attempts
        for executor_id in (attempt.executor_instance_ids or [])
    }
    known_pairs.update(
        (str(attempt.dispatch_id), attempt.delivery_executor_instance_id)
        for attempt in known_attempts
        if attempt.delivery_executor_instance_id
    )
    if not known_pairs.issubset(
        {(item["dispatch_id"], item["executor_instance_id"]) for item in normalized}
    ):
        return False
    prior = RunStopConfirmation.objects.filter(run=run, lensnode=evidence_node).first()
    if prior is not None:
        return prior.stop_confirmed_at == parsed_confirmed_at and prior.started_executions == normalized
    identities = {(item["dispatch_id"], item["executor_instance_id"]) for item in normalized}
    if any(
        (dispatch_id, executor_id) not in identities
        for dispatch_id, attempt in attempts.items()
        for executor_id in (attempt.executor_instance_ids or [])
    ):
        return False
    for item in normalized:
        attempt = attempts[item["dispatch_id"]]
        known = list(attempt.executor_instance_ids or [])
        if item["executor_instance_id"] not in known:
            known.append(item["executor_instance_id"])
            attempt.executor_instance_ids = known
        attempt.stopped_at = attempt.stopped_at or parsed_confirmed_at
        attempt.save(update_fields=["executor_instance_ids", "stopped_at"])
    RunStopConfirmation.objects.create(
        run=run,
        lensnode=evidence_node,
        executor_instance_ids=sorted({item["executor_instance_id"] for item in normalized}),
        started_executions=normalized,
        stop_confirmed_at=parsed_confirmed_at,
        source=str(frame.get("stop_confirmation_source") or "")[:64],
    )
    return True


@transaction.atomic
def _acknowledge_run_protocol_state(
    run_uuid,
    dispatch_id,
    lensnode_uuid,
    *,
    checkpoint_ready,
    executor_instance_id=None,
):
    """Persist a current dispatch acknowledgement and reject stale frames."""

    parsed_dispatch_id = _parse_dispatch_id(dispatch_id)
    if parsed_dispatch_id is None:
        logger.warning(
            "run acknowledgement ignored reason=invalid_dispatch_id "
            "run_uuid=%s lensnode_uuid=%s",
            run_uuid,
            lensnode_uuid,
        )
        return False
    run = Run.objects.select_for_update().filter(uuid=run_uuid).first()
    execution = (
        RunExecution.objects.select_for_update().filter(run=run).first()
        if run is not None
        else None
    )
    if run is None:
        return False
    attempt = RunDispatchAttempt.objects.filter(
        dispatch_id=parsed_dispatch_id, run=run, lensnode__uuid=lensnode_uuid
    ).first()
    if attempt is not None and attempt.protected_admission_id is not None and (
        not attempt.delivery_connection_id
        or (executor_instance_id and executor_instance_id != attempt.delivery_executor_instance_id)
    ):
        return False
    if attempt is not None and executor_instance_id:
        instances = list(attempt.executor_instance_ids or [])
        if executor_instance_id not in instances:
            attempt.executor_instance_ids = [*instances, str(executor_instance_id)[:128]]
            if (
                attempt.dispatch_stopped_at is not None
                and executor_instance_id == attempt.delivery_executor_instance_id
            ):
                attempt.save(update_fields=["executor_instance_ids"])
                return False
            if attempt.stopped_at is not None:
                attempt.stopped_at = None
            attempt.dispatch_stopped_at = None
            attempt.save(update_fields=["executor_instance_ids", "stopped_at", "dispatch_stopped_at"])
            if RunStopConfirmation.objects.filter(run=run, lensnode=attempt.lensnode).exists():
                logger.error(
                    "late executor invalidated Run stop evidence run_uuid=%s dispatch_id=%s",
                    run_uuid,
                    parsed_dispatch_id,
                )
                return False
        elif attempt.stopped_at is not None:
            return False
        if attempt.delivery_executor_instance_id and executor_instance_id != attempt.delivery_executor_instance_id:
            return False
    if (
        execution is None
        or execution.dispatch_id != parsed_dispatch_id
        or run.lensnode_id is None
        or str(run.lensnode.uuid) != str(lensnode_uuid)
    ):
        logger.warning(
            "stale dispatch acknowledgement ignored run_uuid=%s "
            "dispatch_id=%s lensnode_uuid=%s",
            run_uuid,
            parsed_dispatch_id,
            lensnode_uuid,
        )
        return False
    if run.status in TERMINAL_RUN_STATUSES:
        logger.warning(
            "late dispatch acknowledgement ignored run_uuid=%s "
            "dispatch_id=%s status=%s",
            run_uuid,
            parsed_dispatch_id,
            run.status,
        )
        return False

    now = timezone.now()
    update_fields = []
    if execution.status == RunExecution.Status.DISPATCHED:
        execution.status = RunExecution.Status.RUNNING
        update_fields.append("status")
    if execution.admitted_at is None:
        execution.admitted_at = now
        update_fields.append("admitted_at")
    if checkpoint_ready and execution.checkpoint_ready_at is None:
        execution.checkpoint_ready_at = now
        update_fields.append("checkpoint_ready_at")
    if update_fields:
        execution.save(update_fields=update_fields)
    if run.resume_by is not None:
        Run.objects.filter(pk=run.pk).update(
            resume_by=None,
            updated_at=now,
        )
    logger.info(
        "run %s run_uuid=%s dispatch_id=%s lensnode_uuid=%s",
        "checkpoint ready" if checkpoint_ready else "admitted",
        run_uuid,
        parsed_dispatch_id,
        lensnode_uuid,
    )
    return True


def acknowledge_run_admitted(run_uuid, dispatch_id, lensnode_uuid, executor_instance_id=None):
    """Record that the current dispatch was accepted by its LensNode."""

    return _acknowledge_run_protocol_state(
        run_uuid,
        dispatch_id,
        lensnode_uuid,
        checkpoint_ready=False,
        executor_instance_id=executor_instance_id,
    )


def acknowledge_run_checkpoint_ready(run_uuid, dispatch_id, lensnode_uuid, executor_instance_id=None):
    """Record that the current dispatch has a durable initial checkpoint."""

    return _acknowledge_run_protocol_state(
        run_uuid,
        dispatch_id,
        lensnode_uuid,
        checkpoint_ready=True,
        executor_instance_id=executor_instance_id,
    )


@transaction.atomic
def record_lensnode_run_event(
    run_uuid, step_type, status, detail, expected_dispatch_id=None, expected_lensnode_uuid=None
):
    """Persist a structured LensNode event into a RunStep row.

    Events for a run that already reached a terminal state are dropped:
    a cancelled agent thread can keep emitting for a while, and those
    late events must not rewrite the trace of a settled run. The warning
    makes orphan-thread activity observable.
    """

    run = Run.objects.select_for_update().filter(uuid=run_uuid).first()
    if run is None or not _matches_run_dispatch(run, expected_dispatch_id, expected_lensnode_uuid):
        return None
    if run.status in TERMINAL_RUN_STATUSES:
        logger.warning(
            "run %s: dropping late %s event (run already %s)",
            run_uuid,
            step_type,
            run.status,
        )
        return None
    if status == RunStep.Status.RUNNING:
        execution = RunExecution.objects.select_for_update().filter(run=run).first()
    else:
        execution = None
    queue_state = (detail or {}).get("queue_state")
    if (
        execution is not None
        and execution.status == RunExecution.Status.DISPATCHED
        and queue_state != "QUEUED"
    ):
        execution.status = RunExecution.Status.RUNNING
        execution.admitted_at = execution.admitted_at or timezone.now()
        execution.save(update_fields=["status", "admitted_at"])
        logger.info(
            "run admitted by first event run_uuid=%s dispatch_id=%s",
            run_uuid,
            execution.dispatch_id,
        )
    if run.resume_by is not None and status == RunStep.Status.RUNNING:
        Run.objects.filter(pk=run.pk, resume_by__isnull=False).update(resume_by=None)
        run.resume_by = None
    sequence = _step_sequence(step_type)
    step, _ = RunStep.objects.get_or_create(
        run=run,
        sequence=sequence,
        defaults={
            "step_type": step_type,
            "status": status,
            "detail": {},
        },
    )
    step.step_type = step_type
    step.status = status
    if (detail or {}).get("event_type") == "plan.updated":
        detail = {**detail, "_plan_observed_at": timezone.now().isoformat()}
    step.detail = {
        **(step.detail or {}),
        "events": [*(step.detail or {}).get("events", []), detail],
    }
    step.save(update_fields=["step_type", "status", "detail", "updated_at"])
    touch_run_activity(run.pk)
    return step


@transaction.atomic
def record_lensnode_run_activity(run_uuid, dispatch_id, lensnode_uuid):
    """Refresh activity for a live Run without creating a visible step."""

    parsed_dispatch_id = _parse_dispatch_id(dispatch_id)
    if parsed_dispatch_id is None:
        return False
    run = Run.objects.select_for_update().filter(
        uuid=run_uuid,
        lensnode__uuid=lensnode_uuid,
        status__in=[
            Run.Status.RUNNING,
            Run.Status.STREAMING,
        ],
    ).first()
    if run is None:
        return False
    execution = RunExecution.objects.select_for_update().filter(run=run).first()
    if execution is None or execution.dispatch_id != parsed_dispatch_id:
        return False
    touch_run_activity(run.pk)
    return True


def _resolve_lensnode_error(error):
    """Name the bound datasource behind a materialization failure.

    The LensNode reports an empty or unreadable datasource workspace as
    ``DATASOURCE_TARGET_UNAVAILABLE:<datasource_uuid>``. Resolve the
    datasource name so the chat can tell the user which bound datasource
    has no usable files instead of showing a generic retry hint.
    """

    prefix = "DATASOURCE_TARGET_UNAVAILABLE:"
    if not isinstance(error, str) or not error.startswith(prefix):
        return error
    from uuid import UUID

    from .models import DataSource

    try:
        datasource_uuid = UUID(error[len(prefix):])
    except (TypeError, ValueError):
        return error
    name = (
        DataSource.objects.filter(uuid=datasource_uuid)
        .values_list("name", flat=True)
        .first()
    )
    return f"DATASOURCE_UNAVAILABLE:{name or ''}"


@transaction.atomic
def finish_lensnode_run(
    run_uuid,
    status,
    error="",
    outcome="",
    termination_detail=None,
    final_content=None,
    citations=None,
    planned_evidence=None,
    deliverable_uuids=None,
    expected_dispatch_id=None,
    expected_lensnode_uuid=None,
):
    """Mark a LensNode-dispatched run finished."""

    try:
        run = (
            Run.objects.select_related(
                "input_message",
                "output_message",
                "session",
                "session__assistant",
                "session__user",
            )
            .select_for_update(of=("self",))
            .get(uuid=run_uuid)
        )
    except Run.DoesNotExist:
        # A terminal frame can be redelivered at-least-once after the Run
        # (e.g. a reaped transient delegated child) has already been removed.
        return None
    if not _matches_run_dispatch(run, expected_dispatch_id, expected_lensnode_uuid):
        return None
    if run.status in TERMINAL_RUN_STATUSES:
        return run
    now = timezone.now()
    error = _resolve_lensnode_error(error)

    retryable_admission_error = error == "LENSNODE_BUSY" or (
        error == "LENSNODE_DRAINING" and run.resume_by is not None
    )
    protected = run.lensnode_id and requires_protected_run_start(run.lensnode.auth_token_hash)
    if status == Run.Status.FAILED and retryable_admission_error:
        if run.resume_by is not None:
            logger.info(
                "run %s: resume admission rejected; keeping it awaiting",
                run_uuid,
            )
            run.status = Run.Status.RUNNING
            run.error = ""
            run.outcome = ""
            run.termination_detail = {}
            run.save(
                update_fields=[
                    "status",
                    "error",
                    "outcome",
                    "termination_detail",
                    "updated_at",
                ]
            )
            if run.resume_by > now:
                from .tasks import retry_awaiting_run_resume

                transaction.on_commit(
                    lambda run_uuid=str(run.uuid): retry_awaiting_run_resume.apply_async(
                        args=[run_uuid], countdown=BUSY_RETRY_INTERVAL_S
                    )
                )
            return run
        elapsed = (now - run.created_at).total_seconds()
        if elapsed < BUSY_RETRY_WINDOW_S and not protected:
            logger.warning(
                "run %s: LENSNODE_BUSY (elapsed=%.0fs < window=%ds),"
                " re-queueing in %ds",
                run_uuid,
                elapsed,
                BUSY_RETRY_WINDOW_S,
                BUSY_RETRY_INTERVAL_S,
            )
            run.status = Run.Status.QUEUED
            run.error = ""
            run.outcome = ""
            run.termination_detail = {}
            run.admission_id = None
            run.save(
                update_fields=[
                    "status",
                    "error",
                    "outcome",
                    "termination_detail",
                    "admission_id",
                    "updated_at",
                ]
            )
            release_undispatched_run_reservations(run)
            from .tasks import enqueue_answer_run_task

            expected_document_count = get_run_document_expectation(run_uuid)
            transaction.on_commit(
                lambda: enqueue_answer_run_task(
                    run_uuid,
                    expected_document_count if expected_document_count is not None else -1,
                    countdown=BUSY_RETRY_INTERVAL_S,
                )
            )
            return run
        if not protected:
            logger.error(
                "run %s: LENSNODE_BUSY retry window exceeded (elapsed=%.0fs > %ds),"
                " failing run",
                run_uuid,
                elapsed,
                BUSY_RETRY_WINDOW_S,
            )

    candidates = run.output_files.filter(message__isnull=True)
    approved = []
    if deliverable_uuids is not None:
        if not isinstance(deliverable_uuids, list):
            raise ValidationError("Invalid deliverable manifest.")
        try:
            approved = list({uuid.UUID(str(value)) for value in deliverable_uuids})
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValidationError("Invalid deliverable UUID.") from exc
        if candidates.filter(uuid__in=approved).count() != len(approved):
            raise ValidationError("Deliverables must be candidates belonging to this Run.")
    if status == Run.Status.DONE and outcome != Run.Outcome.BLOCKED:
        candidates.filter(uuid__in=approved).update(message=run.output_message)

    if status == Run.Status.AWAITING_USER_INPUT:
        run.status = Run.Status.AWAITING_USER_INPUT
        run.error = ""
        default_outcome = Run.Outcome.BLOCKED
        execution_status = RunExecution.Status.COMPLETED
    elif status == Run.Status.DONE:
        run.status = Run.Status.DONE
        run.error = ""
        default_outcome = Run.Outcome.COMPLETED
        execution_status = RunExecution.Status.COMPLETED
    else:
        run.status = Run.Status.FAILED
        run.error = error or "LENS_RUN_FAILED"
        default_outcome = Run.Outcome.BLOCKED
        execution_status = RunExecution.Status.FAILED
    valid_outcomes = {choice for choice, _ in Run.Outcome.choices}
    run.outcome = outcome if outcome in valid_outcomes else default_outcome
    run.termination_detail = sanitize_termination_detail(termination_detail or {})
    if final_content and run.output_message is not None:
        run.output_message.content = final_content
        run.output_message.run = run
        run.output_message.save(update_fields=["content", "run"])
    run_result_fields = []
    if citations is not None:
        run.citations = sanitize_run_citations(citations)
        run_result_fields.append("citations")
    if planned_evidence is not None:
        run.planned_evidence = sanitize_planned_evidence(planned_evidence)
        run_result_fields.append("planned_evidence")
    run.resume_by = None
    run.finished_at = now
    run.save(
        update_fields=[
            "status",
            "error",
            "outcome",
            "termination_detail",
            "resume_by",
            "finished_at",
            "updated_at",
            *run_result_fields,
        ]
    )
    release_undispatched_run_reservations(run)
    if protected and RunTenantReservation.objects.filter(run_uuid=run.uuid, released_at__isnull=True).exists():
        transaction.on_commit(partial(cancel_run_on_lensnode, run))

    # A terminal parent must not leave delegated work running.  This also
    # covers budget/deadline termination paths that bypass the UI cancel API.
    descendants = cancel_descendant_runs(run)
    for descendant in descendants:
        transaction.on_commit(
            lambda child=descendant: cancel_run_on_lensnode(child)
        )

    # A terminal frame can arrive after an individual step's final event (or
    # after an out-of-band cancellation). Close any remaining in-flight steps
    # so trajectory state cannot contradict the terminal Run status.
    fail_running_steps_for_runs(
        [run.pk],
        status=(
            RunStep.Status.DONE
            if run.status in {
                Run.Status.DONE,
                Run.Status.AWAITING_USER_INPUT,
            }
            else RunStep.Status.FAILED
        ),
    )

    if hasattr(run, "execution"):
        run.execution.status = execution_status
        run.execution.finished_at = now
        run.execution.save(update_fields=["status", "finished_at"])

    should_generate_title = (
        run.status == Run.Status.DONE
        and not is_subscription_snapshot(getattr(getattr(run, "execution", None), "runtime_snapshot", {}))
        and run.outcome != Run.Outcome.BLOCKED
        and run.output_message is not None
        and bool((run.output_message.content or "").strip())
        and not run.session.title_manually_edited
        and run.session.title_generation_status == Session.TitleGenerationStatus.PENDING
    )
    if should_generate_title:
        transaction.on_commit(
            lambda run_uuid=run.uuid, session_uuid=run.session.uuid: (
                _enqueue_session_title_generation(session_uuid, run_uuid)
            )
        )

    if _run_has_trace_observations(run):
        trace_export, _created = RunTraceExport.objects.get_or_create(run=run)
        transaction.on_commit(
            lambda export_uuid=trace_export.uuid: _enqueue_trace_export(export_uuid)
        )

    if run.parent_run_id is None:
        _finalize_delegated_children(run)

    if run.source == Run.Source.EVALUATION:
        from .evaluation.tasks import schedule_evaluation_case_finalize

        transaction.on_commit(
            lambda run_uuid=run.uuid: schedule_evaluation_case_finalize(run_uuid)
        )

    _promote_next_queued_run(run.session.assistant)

    if run.parent_run_id is None and run.status in {
        Run.Status.DONE,
        Run.Status.FAILED,
    }:
        from .alerts import schedule_run_alert_evaluation

        schedule_run_alert_evaluation(run.uuid)
    return run


def runs_with_unreleased_reservations_and_ancestors():
    """Keep dispatch evidence and its delegation chain until slots are released."""

    protected = set(
        Run.objects.filter(
            uuid__in=RunTenantReservation.objects.filter(released_at__isnull=True).values("run_uuid")
        ).values_list("pk", flat=True)
    )
    pending = protected
    while pending:
        parents = set(
            Run.objects.filter(pk__in=pending, parent_run__isnull=False).values_list("parent_run_id", flat=True)
        ) - protected
        protected.update(parents)
        pending = parents
    return protected


def _finalize_delegated_children(run):
    """Fold a parent Run's terminal delegated children into the parent.

    Delegated Runs are transient: instead of persisting their own Sessions,
    their results are summarized onto the parent Run and the coordinating
    child Sessions are removed once every Run they own has reached a
    terminal state. Children still active are cancelled by
    ``cancel_descendant_runs`` and reaped by the retention sweep.
    """

    children = list(
        Run.objects.filter(
            parent_run=run,
            status__in=TERMINAL_RUN_STATUSES,
        ).select_related(
            "session",
            "session__assistant",
            "input_message",
            "output_message",
        )
    )
    if not children:
        return

    results = []
    candidate_session_ids = set()
    for child in children:
        assistant = child.session.assistant
        results.append(
            {
                "assistant_uuid": str(assistant.uuid),
                "assistant_name": assistant.name[:160],
                "question": (
                    str(child.input_message.content or "")[:2000]
                    if child.input_message_id
                    else ""
                ),
                "answer": (
                    str(child.output_message.content or "")[:8000]
                    if child.output_message_id
                    else ""
                ),
                "status": child.status,
            }
        )
        candidate_session_ids.add(child.session_id)

    execution = getattr(run, "execution", None)
    if execution is not None:
        runtime_snapshot = dict(execution.runtime_snapshot or {})
        runtime_snapshot["delegated_results"] = results
        execution.runtime_snapshot = runtime_snapshot
        execution.save(update_fields=["runtime_snapshot"])

    protected_runs = runs_with_unreleased_reservations_and_ancestors()
    reaped_session_ids = [
        session_id
        for session_id in candidate_session_ids
        if not (
            Run.objects.filter(session_id=session_id)
            .exclude(status__in=TERMINAL_RUN_STATUSES)
            .exists()
        )
        and not Run.objects.filter(session_id=session_id, pk__in=protected_runs).exists()
    ]
    if reaped_session_ids:
        # Runs first: ``Run.input_message`` PROTECTs the Messages that a
        # Session delete would otherwise cascade into.
        Run.objects.filter(session_id__in=reaped_session_ids).delete()
        Session.objects.filter(pk__in=reaped_session_ids).delete()


def _enqueue_trace_export(export_uuid):
    """Enqueue optional trace export after Run state is durable."""

    from .tasks import export_run_trace_task

    export_run_trace_task.delay(str(export_uuid))


def _run_has_trace_observations(run):
    """Return whether persisted RunStep events contain an observation."""

    for detail in run.steps.values_list("detail", flat=True):
        for event in (detail or {}).get("events", []):
            if isinstance(event, dict) and isinstance(
                event.get("observation"),
                dict,
            ):
                return True
    return False


def _promote_next_queued_run(assistant):
    """Enqueue the oldest queued run for this assistant, if any.

    Evaluation batches schedule their own case Runs so node capacity stays
    under the batch quota, so they are excluded from assistant promotion.
    """

    next_run = (
        Run.objects.filter(
            session__assistant=assistant,
            status=Run.Status.QUEUED,
        )
        .exclude(source=Run.Source.EVALUATION)
        .order_by("created_at")
        .first()
    )
    if next_run:
        logger.info(
            "assistant %s: promoting queued run %s",
            assistant.slug,
            next_run.uuid,
        )
        from .tasks import enqueue_answer_run_task

        expected_document_count = get_run_document_expectation(next_run.uuid)
        enqueue_answer_run_task(
            next_run.uuid,
            (expected_document_count if expected_document_count is not None else -1),
        )


def _step_sequence(step_type):
    """Return the canonical sequence for a step type."""

    mapping = {
        RunStep.StepType.QUERY_REWRITE: 0,
        RunStep.StepType.MULTIMODAL: 1,
        RunStep.StepType.RETRIEVAL: 2,
        RunStep.StepType.GENERAL_CHAT: 3,
        RunStep.StepType.ANSWER: 4,
        RunStep.StepType.STREAM: 5,
    }
    return mapping.get(step_type, 4)


def stream_run_events(run):
    """Yield SSE event payloads for a run until it reaches a terminal state."""

    emitted_steps = set()
    emitted_content = ""
    last_status = None
    last_resume_by = None
    last_queue_position = None
    last_ping_at = timezone.now()

    run = _load_run_stream_state(run.pk)
    yield _build_sync_event(run)
    # the sync event already carries the current content; seed emitted_content
    # so the loop streams only new deltas (avoids resending it on reconnect)
    emitted_content = _run_content(run)

    while True:
        run = _load_run_stream_state(run.pk)
        content = _run_content(run)

        resume_by = run.resume_by.isoformat() if run.resume_by else None
        if run.status != last_status or resume_by != last_resume_by:
            last_status = run.status
            last_resume_by = resume_by
            yield {
                "type": "status",
                "status": run.status,
                "resume_by": resume_by,
                "ts": timezone.now().isoformat(),
            }

        if run.status == Run.Status.QUEUED:
            position = _queue_position(run)
            waiting = _datasource_waiting(run)
            node_waiting = _node_waiting(run)
            if (position, waiting, node_waiting) != last_queue_position:
                last_queue_position = (position, waiting, node_waiting)
                yield {
                    "type": "queue_position",
                    "position": position,
                    "datasource_waiting": waiting,
                    "node_waiting": node_waiting,
                    "ts": timezone.now().isoformat(),
                }
        else:
            last_queue_position = None

        for owner, step in _run_stream_steps(run):
            step_key = (
                owner.pk,
                step.sequence,
                step.status,
                step.updated_at,
            )
            if step_key not in emitted_steps:
                emitted_steps.add(step_key)
                yield _build_stream_step_event(owner, step)

        if content != emitted_content:
            if not content.startswith(emitted_content):
                emitted_content = ""
                yield {
                    "type": "token_reset",
                    "ts": timezone.now().isoformat(),
                }
            delta = content[len(emitted_content) :]
            emitted_content = content
            if delta:
                yield {
                    "type": "token",
                    "content": delta,
                    "ts": timezone.now().isoformat(),
                }

        if run.status in TERMINAL_RUN_STATUSES:
            yield _terminal_stream_event(run)
            return

        now = timezone.now()
        if (now - last_ping_at).total_seconds() >= STREAM_PING_INTERVAL_SECONDS:
            last_ping_at = now
            yield {
                "type": "ping",
                "ts": now.isoformat(),
            }

        sleep(STREAM_POLL_INTERVAL_SECONDS)


def _content_diff_events(content, emitted_content):
    """Return SSE events and the new cursor for one content change."""

    events = []
    if not content.startswith(emitted_content):
        emitted_content = ""
        events.append(
            {"type": "token_reset", "ts": timezone.now().isoformat()}
        )
    delta = content[len(emitted_content) :]
    emitted_content = content
    if delta:
        events.append(
            {
                "type": "token",
                "content": delta,
                "ts": timezone.now().isoformat(),
            }
        )
    return events, emitted_content


async def _read_live_content(live_key):
    """Return a Run's mirrored live content, or None when unavailable."""

    try:
        content = await cache.aget(live_key)
    except Exception:
        logger.debug("Live run content mirror read failed.", exc_info=True)
        return None
    return content if isinstance(content, str) else None


async def stream_run_events_async(run):
    """Yield SSE event payloads, streaming live output at low latency.

    Answer content is read from a cache mirror that the control-plane
    consumer refreshes on every output frame, so tokens reach the client
    immediately instead of waiting on a database poll. Status, steps, and
    terminal state are reconciled from the database on a slower cadence,
    which also repairs any mirror update that was missed.
    """

    emitted_steps = set()
    emitted_content = ""
    last_status = None
    last_resume_by = None
    last_queue_position = None
    last_ping_at = timezone.now()
    run_pk = run.pk
    live_key = run_live_cache_key(str(run.uuid))

    loop = asyncio.get_running_loop()

    run = await sync_to_async(_load_run_stream_state)(run_pk)
    yield _build_sync_event(run)
    # The sync event already carries the current status, resume_by, all
    # steps, and content. Seed the dedup cursors so the loop below emits
    # only genuine deltas instead of replaying the snapshot.
    emitted_content = _run_content(run)
    last_status = run.status
    last_resume_by = run.resume_by.isoformat() if run.resume_by else None
    emitted_steps = {
        (owner.pk, step.sequence, step.status, step.updated_at)
        for owner, step in _run_stream_steps(run)
    }
    next_state_poll = loop.time()

    while True:
        # Fast path: publish content from the shared mirror as it changes.
        content = await _read_live_content(live_key)
        if content is not None and content != emitted_content:
            events, emitted_content = _content_diff_events(
                content, emitted_content
            )
            for event in events:
                yield event

        # Slow path: reconcile status, steps, queue, and terminal state.
        now = loop.time()
        if now >= next_state_poll:
            next_state_poll = now + STREAM_STATE_POLL_INTERVAL_SECONDS
            run = await sync_to_async(_load_run_stream_state)(run_pk)

            resume_by = run.resume_by.isoformat() if run.resume_by else None
            if run.status != last_status or resume_by != last_resume_by:
                last_status = run.status
                last_resume_by = resume_by
                yield {
                    "type": "status",
                    "status": run.status,
                    "resume_by": resume_by,
                    "ts": timezone.now().isoformat(),
                }

            if run.status == Run.Status.QUEUED:
                position = await sync_to_async(_queue_position)(run)
                waiting = await sync_to_async(_datasource_waiting)(run)
                node_waiting = _node_waiting(run)
                if (position, waiting, node_waiting) != last_queue_position:
                    last_queue_position = (position, waiting, node_waiting)
                    yield {
                        "type": "queue_position",
                        "position": position,
                        "datasource_waiting": waiting,
                        "node_waiting": node_waiting,
                        "ts": timezone.now().isoformat(),
                    }
            else:
                last_queue_position = None

            for owner, step in _run_stream_steps(run):
                step_key = (
                    owner.pk,
                    step.sequence,
                    step.status,
                    step.updated_at,
                )
                if step_key not in emitted_steps:
                    emitted_steps.add(step_key)
                    yield _build_stream_step_event(owner, step)

            content = _run_content(run)
            if content != emitted_content:
                events, emitted_content = _content_diff_events(
                    content, emitted_content
                )
                for event in events:
                    yield event

            if run.status in TERMINAL_RUN_STATUSES:
                yield _terminal_stream_event(run)
                return

            ping_now = timezone.now()
            if (
                ping_now - last_ping_at
            ).total_seconds() >= STREAM_PING_INTERVAL_SECONDS:
                last_ping_at = ping_now
                yield {
                    "type": "ping",
                    "ts": ping_now.isoformat(),
                }

        await asyncio.sleep(
            min(
                STREAM_LIVE_POLL_INTERVAL_SECONDS,
                max(0.0, next_state_poll - loop.time()),
            )
        )


def _load_run_stream_state(run_pk):
    """Load the latest run state needed for SSE snapshots."""

    return (
        Run.objects.select_related(
            "output_message",
            "input_message",
            "lensnode",
            "session__assistant",
        )
        .prefetch_related(
            "steps",
            "delegated_runs__steps",
            "delegated_runs__input_message",
            "delegated_runs__session__assistant",
        )
        .get(pk=run_pk)
    )


def _run_stream_steps(run):
    """Return parent and direct child steps with their owning Runs."""

    result = [(run, step) for step in run.steps.all()]
    for child in run.delegated_runs.all():
        if child.tenant_id != run.tenant_id or child.session.tenant_id != run.tenant_id:
            continue
        result.extend((child, step) for step in child.steps.all())
    return sorted(
        result,
        key=lambda item: (
            item[1].updated_at,
            item[0].pk,
            item[1].sequence,
        ),
    )


def _build_stream_step_event(owner, step):
    """Build one public parent or delegated-child SSE step event."""

    detail = public_step_detail(step.detail)
    event = {
        "type": "step",
        "step": step.step_type,
        "status": step.status,
        "detail": detail,
        "sequence": step.sequence,
        "ts": timezone.now().isoformat(),
    }
    if owner.parent_run_id:
        assistant_name = owner.session.assistant.name[:160]
        delegated_task = str(owner.input_message.content or "").strip()[:2000]
        event["delegated_run_uuid"] = str(owner.uuid)
        event["assistant_name"] = assistant_name
        event["delegated_task"] = delegated_task
        for activity in detail.get("events", []):
            activity.setdefault("assistant_name", assistant_name)
            activity.setdefault("delegated_task", delegated_task)
    return event


def _queue_position(run):
    """Return the number of QUEUED runs ahead of this run for the assistant."""

    return Run.objects.filter(
        session__assistant=run.session.assistant,
        status=Run.Status.QUEUED,
        created_at__lt=run.created_at,
    ).count()


def _run_content(run):
    """Return accumulated assistant content for a run."""

    if not run.output_message:
        return ""
    return run.output_message.content


def _build_sync_event(run):
    """Build a persisted snapshot event for new or reconnected SSE clients."""

    steps = []
    for owner, step in _run_stream_steps(run):
        event = _build_stream_step_event(owner, step)
        event.pop("type", None)
        event.pop("ts", None)
        steps.append(event)
    return {
        "type": "sync",
        "status": run.status,
        "resume_by": run.resume_by.isoformat() if run.resume_by else None,
        "outcome": run.outcome,
        "termination_detail": sanitize_termination_detail(run.termination_detail),
        "steps": steps,
        "content": _run_content(run),
        "ts": timezone.now().isoformat(),
    }


def _terminal_stream_event(run):
    """Build the terminal SSE event for a run."""

    from .runtime_events import public_run_error

    if run.status == Run.Status.AWAITING_USER_INPUT:
        return {
            "type": "awaiting_user_input",
            "status": run.status,
            "outcome": run.outcome,
            "termination_detail": sanitize_termination_detail(run.termination_detail),
            "ts": timezone.now().isoformat(),
        }
    if run.status == Run.Status.FAILED:
        return {
            "type": "error",
            "status": run.status,
            "outcome": run.outcome,
            "termination_detail": sanitize_termination_detail(run.termination_detail),
            "error": {
                "code": public_run_error(run.error) or "LENS_RUN_FAILED",
                "message": "Run failed.",
            },
            "ts": timezone.now().isoformat(),
        }
    if run.status == Run.Status.CANCELLED:
        return {
            "type": "error",
            "status": run.status,
            "outcome": run.outcome,
            "termination_detail": sanitize_termination_detail(run.termination_detail),
            "error": {
                "code": "LENS_RUN_CANCELLED",
                "message": "Run was cancelled.",
            },
            "ts": timezone.now().isoformat(),
        }
    return {
        "type": "done",
        "status": run.status,
        "outcome": run.outcome,
        "termination_detail": sanitize_termination_detail(run.termination_detail),
        "ts": timezone.now().isoformat(),
    }


def _node_waiting(run):
    """Return whether the run's node is temporarily unavailable."""

    return run.lensnode_id is not None and run.lensnode.status in {
        LensNode.Status.UNRESPONSIVE,
        LensNode.Status.OFFLINE,
    }


def _datasource_waiting(run):
    """Return whether queued execution is waiting for datasource sync."""

    state = RunExecution.objects.filter(run=run).values_list(
        "runtime_snapshot", flat=True
    ).first() or {}
    return bool(state.get("datasource_waiting"))
