"""Schedule assistant runs and manage occurrence lifecycle."""

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from accounts.models import TenantApiKey
from accounts.principals import ApiKeyPrincipal
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .assistant_lifecycle import AssistantNotRunnableError, create_assistant_session
from .automation_schedule import next_occurrence
from .model_scope import authorized_model_ref
from .models import (
    Assistant,
    AutomationDelivery,
    AutomationExecution,
    AutomationTask,
    DataSource,
    Run,
    Session,
)
from .services import (
    LensNodeDispatchError,
    create_execution_run,
)
from .runtime_events import public_run_error
from .session_deletion import delete_sessions

LATE_GRACE = timedelta(minutes=5)
BUSY_RUNS = (Run.Status.QUEUED, Run.Status.RUNNING, Run.Status.STREAMING)


class AutomationExecutionDeletionBlocked(Exception):
    """The execution cannot safely be removed."""


class AutomationBackfillBlocked(Exception):
    """The supplied slot cannot be started as a formal backfill."""


def execution_finished(execution):
    """Require a finalized occurrence and no active underlying Run."""

    return execution.finished_at is not None and (
        execution.run is None or execution.run.status not in BUSY_RUNS
    )


def execution_can_backfill(execution):
    """Only replace an unsuccessful finalized attempt without a published report."""
    return (
        execution.publishes
        and execution_finished(execution)
        and execution.status in {AutomationExecution.Status.FAILED, AutomationExecution.Status.SKIPPED}
        and not hasattr(execution, "report")
    )


def delete_automation_execution(task, execution):
    """Remove one occurrence and its private outputs under the task and execution locks."""

    if not execution_finished(execution):
        raise AutomationExecutionDeletionBlocked("AUTOMATION_DELETE_ACTIVE")
    if execution.run_id:
        session = (
            Session.objects.select_for_update()
            .filter(
                pk=execution.run.session_id,
                tenant_id=task.tenant_id,
                source=Session.Source.AUTOMATION,
                api_key_id=task.execution_key_id,
                user__isnull=True,
            )
            .first()
        )
        if session is None:
            raise AutomationExecutionDeletionBlocked("AUTOMATION_DELETE_SCOPE_CHANGED")
        runs = list(Run.objects.select_for_update().filter(session=session).order_by("pk"))
        if len(runs) != 1 or runs[0].pk != execution.run_id:
            raise AutomationExecutionDeletionBlocked("AUTOMATION_DELETE_SCOPE_CHANGED")
        run = runs[0]
        if run.source != Run.Source.AUTOMATION or run.tenant_id != task.tenant_id:
            raise AutomationExecutionDeletionBlocked("AUTOMATION_DELETE_SCOPE_CHANGED")
        if run.status in BUSY_RUNS:
            raise AutomationExecutionDeletionBlocked("AUTOMATION_DELETE_ACTIVE")

    # Lock pending deliveries too so a worker cannot claim one during deletion.
    delivery_states = list(execution.deliveries.select_for_update().order_by("pk").values_list("status", flat=True))
    if AutomationDelivery.Status.SENDING in delivery_states:
        raise AutomationExecutionDeletionBlocked("AUTOMATION_DELETE_ACTIVE")
    if execution.run_id:
        delete_sessions(Session.objects.filter(pk=session.pk))
    execution.delete()


def configure_schedule(task, enabled, *, reset=False, now=None):
    """Keep an indexed UTC cursor; enabling does not backfill disabled time."""

    if task.enabled == enabled and not reset:
        return
    task.enabled = enabled
    task.schedule_armed_at = (now or timezone.now()) if enabled else None
    task.next_run_at = next_occurrence(task.schedule, task.schedule_armed_at) if enabled else None
    task.save(update_fields=["enabled", "next_run_at", "schedule_armed_at", "updated_at"])


def _execution_scope(task):
    """Scope a task to its Assistant and explicitly configured tenant collaborators."""

    assistant = task.assistant
    selected = [str(assistant.uuid)]
    if assistant.routing_mode == Assistant.Mode.SMART:
        selected.extend(str(value) for value in assistant.collaboration_members.filter(
            tenant_id=task.tenant_id,
            status=Assistant.Status.ACTIVE,
            is_enabled=True,
            is_system=False,
            routing_mode=Assistant.Mode.DIRECT,
        ).order_by("uuid").values_list("uuid", flat=True))
    return selected


def _execution_principal(task, selected):
    """Bind the task to a non-login machine identity with an explicit Assistant scope."""

    if task.execution_key_id is None:
        task.execution_key = TenantApiKey.objects.create(
            tenant=task.tenant,
            name=f"Automation {task.uuid}",
            purpose=TenantApiKey.Purpose.AUTOMATION,
            key_prefix="automation",
            key_hash=f"automation:{task.uuid}",
            scope=TenantApiKey.Scope.SELECTED,
            assistant_uuids=selected,
        )
        task.save(update_fields=["execution_key"])
    return task.execution_key


def _validate_task_assistant(tenant, assistant):
    """Require an active Assistant owned by the task tenant."""

    if (
        tenant.status != "active"
        or not assistant
        or assistant.tenant_id != tenant.pk
        or assistant.is_system
        or not assistant.is_enabled
        or assistant.status != Assistant.Status.ACTIVE
    ):
        raise LensNodeDispatchError("AUTOMATION_ASSISTANT_UNAVAILABLE")


def validate_automation_assistant(tenant, assistant):
    """Resolve the configuration used by the task instruction editor."""

    _validate_task_assistant(tenant, assistant)
    bindings = list(assistant.datasource_bindings.select_related("datasource", "item"))
    for binding in bindings:
        if (
            binding.datasource.tenant_id != tenant.pk
            or binding.datasource.status != DataSource.Status.ACTIVE
            or (
                binding.item
                and (binding.item.status != "active" or binding.item.datasource_id != binding.datasource_id)
            )
        ):
            raise LensNodeDispatchError("AUTOMATION_DATA_SOURCE_UNAVAILABLE")
    try:
        model_ref = authorized_model_ref(assistant.agent_model_ref, tenant)
    except ValueError:
        raise LensNodeDispatchError("AUTOMATION_MODEL_UNAVAILABLE") from None
    return model_ref, bindings


def validate_automation_run(run, *, check_schedule=True):
    """Recheck occurrence state and the task credential before node start."""

    execution = (
        AutomationExecution.objects.select_related(
            "task__assistant",
            "task__tenant",
            "task__execution_key",
        )
        .filter(run=run)
        .first()
    )
    if execution is None:
        raise LensNodeDispatchError("AUTOMATION_EXECUTION_UNAVAILABLE")
    task = execution.task
    if check_schedule and execution.kind == AutomationExecution.Kind.SCHEDULED:
        if not task.enabled:
            raise LensNodeDispatchError("AUTOMATION_PAUSED")
        if task.schedule_armed_at and execution.scheduled_at <= task.schedule_armed_at:
            raise LensNodeDispatchError("AUTOMATION_SCHEDULE_CHANGED")
    _validate_task_assistant(task.tenant, task.assistant)
    principal = run.session.execution_principal
    if (
        run.tenant_id != task.tenant_id
        or run.session.tenant_id != task.tenant_id
        or run.session.assistant_id != task.assistant_id
        or run.session.user_id is not None
        or not isinstance(principal, ApiKeyPrincipal)
        or run.session.api_key_id != task.execution_key_id
        or principal.key.purpose != TenantApiKey.Purpose.AUTOMATION
        or not principal.is_active
        or principal.tenant.pk != task.tenant_id
        or principal.key.scope != TenantApiKey.Scope.SELECTED
        or principal.key.assistant_uuids != _execution_scope(task)
    ):
        raise LensNodeDispatchError("AUTOMATION_IDENTITY_UNAVAILABLE")


def _record_end(execution, status, reason):
    """Finalize an occurrence that has no continuing Run."""

    execution.status = status
    execution.reason = reason
    execution.finished_at = timezone.now()
    execution.save(update_fields=["status", "reason", "finished_at", "updated_at"])
    if status == AutomationExecution.Status.FAILED:
        from .automation_notifications import create_deliveries

        create_deliveries(execution.task, execution)


def _start(execution):
    """Create the Run and its durable queue intent in the occurrence transaction."""

    task = execution.task
    try:
        with transaction.atomic():
            if task.assistant_id is not None:
                task.assistant = Assistant.objects.select_for_update().get(pk=task.assistant_id)
            _validate_task_assistant(task.tenant, task.assistant)
            selected = _execution_scope(task)
            key = _execution_principal(task, selected)
            if (
                key.tenant_id != task.tenant_id
                or key.purpose != TenantApiKey.Purpose.AUTOMATION
                or key.scope != TenantApiKey.Scope.SELECTED
                or key.status != TenantApiKey.Status.ACTIVE
                or (key.expires_at and key.expires_at <= timezone.now())
            ):
                raise LensNodeDispatchError("AUTOMATION_IDENTITY_UNAVAILABLE")
            if key.assistant_uuids != selected:
                if (
                    task.assistant.routing_mode != Assistant.Mode.SMART
                    or str(task.assistant.uuid) not in key.assistant_uuids
                ):
                    raise LensNodeDispatchError("AUTOMATION_IDENTITY_UNAVAILABLE")
                key.assistant_uuids = selected
                key.save(update_fields=["assistant_uuids", "updated_at"])
            principal = ApiKeyPrincipal(key)
            session = create_assistant_session(
                task.assistant.uuid, principal, task.name, source=Session.Source.AUTOMATION
            )
            reference_time = execution.reference_slot or execution.created_at
            run = create_execution_run(
                session, task.instruction, user=principal, enqueue=True,
                reference_time=reference_time.astimezone(ZoneInfo(task.schedule["time_zone"])),
            )
            run.execution.runtime_snapshot["automation_task_name"] = task.name
            run.execution.save(update_fields=["runtime_snapshot"])
            execution.run = run
            execution.save(update_fields=["run", "updated_at"])
    except (AssistantNotRunnableError, Assistant.DoesNotExist):
        _record_end(execution, AutomationExecution.Status.FAILED, "AUTOMATION_ASSISTANT_UNAVAILABLE")
    except LensNodeDispatchError as exc:
        _record_end(execution, AutomationExecution.Status.FAILED, str(exc).split(":", 1)[0][:120])
    return execution


@transaction.atomic
def start_trial(task):
    """Run immediately with isolated context and without any scheduled side effects."""

    task = (
        AutomationTask.objects.select_for_update(of=("self",))
        .select_related("tenant", "assistant", "execution_key")
        .get(pk=task.pk)
    )
    execution = AutomationExecution.objects.create(task=task, kind=AutomationExecution.Kind.TRIAL)
    if task.executions.filter(run__status__in=BUSY_RUNS).exists():
        _record_end(execution, AutomationExecution.Status.SKIPPED, "AUTOMATION_OVERLAP")
        return execution
    return _start(execution)


@transaction.atomic
def start_backfill(task, *, execution_uuid=None, date=None, clock_time=None):
    """Queue an official attempt for a past task slot without changing its schedule."""
    task = (
        AutomationTask.objects.select_for_update(of=("self",))
        .select_related("tenant", "assistant", "execution_key")
        .get(pk=task.pk)
    )
    now = timezone.now()
    if execution_uuid is not None:
        original = task.executions.select_related("run", "report").filter(uuid=execution_uuid).first()
        if original is None or not execution_can_backfill(original):
            raise AutomationBackfillBlocked("AUTOMATION_BACKFILL_UNAVAILABLE")
        slot = original.reference_slot
    else:
        try:
            local = datetime.combine(date, time.fromisoformat(clock_time), ZoneInfo(task.schedule["time_zone"]))
            slot = local.astimezone(UTC)
            if (
                slot.astimezone(local.tzinfo).replace(tzinfo=None) != local.replace(tzinfo=None)
                or next_occurrence(task.schedule, slot - timedelta(microseconds=1)) != slot
            ):
                raise ValueError
        except (ValueError, OverflowError):
            raise AutomationBackfillBlocked("AUTOMATION_BACKFILL_INVALID_SLOT") from None
    if slot > now:
        raise AutomationBackfillBlocked("AUTOMATION_BACKFILL_INVALID_SLOT")
    attempts = task.executions.filter(Q(scheduled_at=slot) | Q(backfill_for=slot)).select_related("run", "report")
    if any(not execution_can_backfill(attempt) for attempt in attempts):
        raise AutomationBackfillBlocked("AUTOMATION_BACKFILL_UNAVAILABLE")
    if task.executions.filter(run__status__in=BUSY_RUNS).exists():
        raise AutomationBackfillBlocked("AUTOMATION_OVERLAP")
    execution = AutomationExecution.objects.create(task=task, kind=AutomationExecution.Kind.BACKFILL, backfill_for=slot)
    return _start(execution)


@transaction.atomic
def dispatch_task(task_id, now):
    """Materialize a due occurrence while holding the task lock across queue intent creation."""

    task = (
        AutomationTask.objects.select_for_update(skip_locked=True, of=("self",))
        .select_related("tenant", "assistant", "execution_key")
        .filter(pk=task_id, enabled=True, next_run_at__lte=now)
        .first()
    )
    if task is None:
        return None
    slot = task.next_run_at
    missed = slot < now - LATE_GRACE
    task.next_run_at = next_occurrence(task.schedule, now - LATE_GRACE - timedelta(microseconds=1) if missed else slot)
    task.save(update_fields=["next_run_at"])
    backfill = task.executions.filter(backfill_for=slot).first()
    if backfill is not None:
        return backfill
    execution, created = AutomationExecution.objects.get_or_create(
        task=task,
        scheduled_at=slot,
        defaults={"kind": AutomationExecution.Kind.SCHEDULED},
    )
    if not created:
        return execution
    if missed:
        _record_end(execution, AutomationExecution.Status.SKIPPED, "AUTOMATION_MISSED")
    elif task.executions.filter(run__status__in=BUSY_RUNS).exists():
        _record_end(execution, AutomationExecution.Status.SKIPPED, "AUTOMATION_OVERLAP")
    else:
        _start(execution)
    return execution


def project_execution(execution):
    """Show current Run state even before the background reconciler runs."""

    run = execution.run
    if run is None or execution.finished_at:
        return execution.status, execution.reason
    if run.status == Run.Status.DONE and run.outcome in ("", Run.Outcome.COMPLETED):
        return AutomationExecution.Status.COMPLETED, ""
    if run.status == Run.Status.AWAITING_USER_INPUT:
        return AutomationExecution.Status.FAILED, "AUTOMATION_REQUIRES_INPUT"
    if run.status in (Run.Status.FAILED, Run.Status.CANCELLED, Run.Status.DONE):
        if run.error in {"AUTOMATION_PAUSED", "AUTOMATION_SCHEDULE_CHANGED"}:
            return AutomationExecution.Status.SKIPPED, run.error
        reason = run.error if run.error.startswith("AUTOMATION_") else public_run_error(run.error)
        if not reason or reason == "LENS_RUN_FAILED":
            reason = "AUTOMATION_RUN_FAILED"
        return AutomationExecution.Status.FAILED, reason
    if run.status in (Run.Status.RUNNING, Run.Status.STREAMING):
        return AutomationExecution.Status.RUNNING, ""
    return AutomationExecution.Status.PENDING, ""


def tick():
    """Process due work in cursor order using the same Celery Beat job for all tasks."""

    now = timezone.now()
    keys = list(
        AutomationTask.objects.filter(enabled=True, next_run_at__lte=now)
        .order_by("next_run_at", "pk")
        .values_list("pk", flat=True)[:100]
    )
    for key in keys:
        dispatch_task(key, now)
    return len(keys)
