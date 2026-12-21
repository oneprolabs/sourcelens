"""Schedule and authorize unattended assistant runs."""

from datetime import timedelta
from zoneinfo import ZoneInfo

from accounts.models import TenantApiKey
from accounts.principals import ApiKeyPrincipal
from django.db import transaction
from django.utils import timezone

from .assistant_lifecycle import AssistantNotRunnableError, create_assistant_session
from .automation_schedule import next_occurrence
from .lensnode_auth import requires_protected_run_start
from .model_scope import authorized_model_ref
from .models import (
    Assistant,
    AutomationDelivery,
    AutomationExecution,
    AutomationTask,
    DataSource,
    LensNode,
    Run,
    Session,
)
from .node_access import nodes_available_to_tenant
from .plugins.registry import READ_ONLY_TOOL_CAPABILITIES
from .services import (
    LensNodeDispatchError,
    build_loaded_plugin_skills,
    build_loaded_plugins,
    build_loaded_skills,
    create_execution_run,
    supports_acp_runtime,
    task_names,
)
from .session_deletion import delete_sessions

LATE_GRACE = timedelta(minutes=5)
BUSY_RUNS = (Run.Status.QUEUED, Run.Status.RUNNING, Run.Status.STREAMING)
TESTPLANIT_TASK_NAMES = {"测试质量日报", "TestPlanIt Quality Report"}
TESTPLANIT_PACKAGE = "testplanit-quality-dashboard"
TESTPLANIT_PACKAGE_HASH = "c16d79433f048ae3727b4e215af5e1d7f617417af026dd2bf563ea93bb23470e"
TESTPLANIT_ENV_NAMES = (
    "TESTPLANIT_URL", "TESTPLANIT_TOKEN", "GITHUB_PROJECT", "GITHUB_TOKEN",
    "JIRA_URL", "JIRA_NAME", "JIRA_PWD", "QUALITY_PROJECT_MAP",
)


class AutomationExecutionDeletionBlocked(Exception):
    """The execution cannot safely be removed."""


def execution_finished(execution):
    """Require a finalized occurrence and no active underlying Run."""

    return execution.finished_at is not None and (
        execution.run is None or execution.run.status not in BUSY_RUNS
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


def _execution_principal(task):
    """Bind the task to a non-login machine identity scoped to exactly its assistant."""

    assistant_uuid = str(task.assistant.uuid)
    if task.execution_key_id is None:
        task.execution_key = TenantApiKey.objects.create(
            tenant=task.tenant,
            name=f"Automation {task.uuid}",
            purpose=TenantApiKey.Purpose.AUTOMATION,
            key_prefix="automation",
            key_hash=f"automation:{task.uuid}",
            scope=TenantApiKey.Scope.SELECTED,
            assistant_uuids=[assistant_uuid],
        )
        task.save(update_fields=["execution_key"])
    return task.execution_key


def automation_testplanit_skill(task):
    """Freeze the approved package and its active tenant credential binding."""

    if task.name.strip() not in TESTPLANIT_TASK_NAMES:
        return None
    if task.assistant is None or task.assistant.capability != "general_chat" or task.assistant.use_acp:
        raise LensNodeDispatchError("AUTOMATION_RUNTIME_UNSUPPORTED")

    skills = [
        skill for skill in build_loaded_skills(task.assistant)
        if skill["skill_package_name"] == TESTPLANIT_PACKAGE and skill["package_hash"] == TESTPLANIT_PACKAGE_HASH
    ]
    if len(skills) != 1:
        raise LensNodeDispatchError("AUTOMATION_TOOL_GRANT_REQUIRED")
    skill = skills[0]
    if not task.assistant.skill_bindings.filter(
        enabled=True,
        skill__uuid=skill["skill_uuid"],
        environment_variable_set__uuid=skill["environment_variable_set_uuid"],
        environment_variable_set__tenant_id=task.tenant_id,
        environment_variable_set__enabled=True,
    ).exists():
        raise LensNodeDispatchError("AUTOMATION_TOOL_GRANT_REQUIRED")
    return {
        "skill_uuid": skill["skill_uuid"],
        "skill_package_name": TESTPLANIT_PACKAGE,
        "package_hash": TESTPLANIT_PACKAGE_HASH,
        "content_hash": TESTPLANIT_PACKAGE_HASH,
        "environment_variable_set_uuid": skill["environment_variable_set_uuid"],
        "definition": {"environment": [{"name": name} for name in TESTPLANIT_ENV_NAMES]},
    }


def validate_automation_assistant(tenant, assistant, *, testplanit=False):
    """Return the authorized model and bindings for unattended execution."""

    if (
        tenant.status != "active"
        or not assistant
        or assistant.tenant_id != tenant.pk
        or assistant.is_system
        or not assistant.is_enabled
        or assistant.status != Assistant.Status.ACTIVE
    ):
        raise LensNodeDispatchError("AUTOMATION_ASSISTANT_UNAVAILABLE")
    if assistant.routing_mode != Assistant.Mode.DIRECT or (assistant.use_acp and not assistant.can_use_acp):
        raise LensNodeDispatchError("AUTOMATION_RUNTIME_UNSUPPORTED")
    if assistant.mcp_bindings.filter(enabled=True).exists() or (
        not assistant.use_acp and not testplanit
        and (assistant.plugin_bindings.exists() or assistant.skill_bindings.exists())
    ):
        raise LensNodeDispatchError("AUTOMATION_TOOL_GRANT_REQUIRED")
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


def build_automation_acp_resources(assistant):
    """Freeze only tenant-bound read tools and Skill instructions, without Skill secrets."""

    plugins = build_loaded_plugins(assistant, freeze_scope=True)
    for plugin in plugins:
        plugin["tools"] = [
            tool for tool in plugin["tools"]
            if tool["side_effect"] == "none" and tool["capability"] in READ_ONLY_TOOL_CAPABILITIES
        ]
    skills = build_loaded_skills(assistant)
    for skill in skills:
        skill.pop("environment_variable_set_uuid", None)
        skill["definition"] = {
            key: value for key, value in skill["definition"].items()
            if key not in {"environment", "api", "transforms"}
        }
    skills.extend(build_loaded_plugin_skills(assistant, loaded_plugins=plugins))
    return plugins, skills


def automation_node_allowed(node, tenant_id, capability, *, use_acp=False):
    """Require isolated storage, read-only execution and durable admission."""

    return (
        node is not None
        and node.status == LensNode.Status.ONLINE
        and node.is_approved
        and not node.token_revoked
        and (node.labels or {}).get("tenant_storage_v1") is True
        and (node.labels or {}).get("chatgpt_read_only_v1") is True
        and (not use_acp or (
            (node.labels or {}).get("acp_automation_v1") is True and supports_acp_runtime(node, capability)
        ))
        and requires_protected_run_start(node.auth_token_hash)
        and capability in task_names(node)
        and nodes_available_to_tenant(tenant_id).filter(pk=node.pk).exists()
    )


def validate_automation_run(run):
    """Recheck live authorization before preprocessing and before node start."""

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
    if execution.kind == AutomationExecution.Kind.SCHEDULED:
        if not task.enabled:
            raise LensNodeDispatchError("AUTOMATION_PAUSED")
        if task.schedule_armed_at and execution.scheduled_at <= task.schedule_armed_at:
            raise LensNodeDispatchError("AUTOMATION_SCHEDULE_CHANGED")
    testplanit_skill = automation_testplanit_skill(task)
    _, bindings = validate_automation_assistant(task.tenant, task.assistant, testplanit=bool(testplanit_skill))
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
        or principal.key.assistant_uuids != [str(task.assistant.uuid)]
    ):
        raise LensNodeDispatchError("AUTOMATION_IDENTITY_UNAVAILABLE")
    runtime = run.execution
    snapshot = runtime.runtime_snapshot or {}
    use_acp = snapshot.get("use_acp") is True
    if (snapshot.get("testplanit_automation_v1") is True) != bool(testplanit_skill):
        raise LensNodeDispatchError("AUTOMATION_TOOL_GRANT_REQUIRED")
    if testplanit_skill:
        if (run.lensnode.labels or {}).get("testplanit_automation_v1") is not True:
            raise LensNodeDispatchError("AUTOMATION_NODE_UNAVAILABLE")
        if runtime.loaded_skills != [testplanit_skill] or runtime.loaded_plugins or runtime.loaded_mcps:
            raise LensNodeDispatchError("AUTOMATION_TOOL_GRANT_REQUIRED")
    if task.assistant.use_acp != use_acp:
        raise LensNodeDispatchError("AUTOMATION_RUNTIME_UNSUPPORTED")
    if not automation_node_allowed(run.lensnode, task.tenant_id, task.assistant.capability, use_acp=use_acp):
        raise LensNodeDispatchError("AUTOMATION_NODE_UNAVAILABLE")
    if use_acp:
        plugins, skills = build_automation_acp_resources(task.assistant)
        if runtime.loaded_plugins != plugins or runtime.loaded_skills != skills or runtime.loaded_mcps:
            raise LensNodeDispatchError("AUTOMATION_TOOL_GRANT_REQUIRED")
    allowed = {(binding.datasource_id, binding.item_id) for binding in bindings}
    for source in run.session.datasource_snapshots.select_related("item"):
        if ((source.datasource_id, source.item_id) not in allowed and (source.datasource_id, None) not in allowed) or (
            source.item and source.item.status != "active"
        ):
            raise LensNodeDispatchError("AUTOMATION_DATA_SOURCE_REVOKED")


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
            testplanit_skill = automation_testplanit_skill(task)
            validate_automation_assistant(task.tenant, task.assistant, testplanit=bool(testplanit_skill))
            key = _execution_principal(task)
            if (
                key.tenant_id != task.tenant_id
                or key.purpose != TenantApiKey.Purpose.AUTOMATION
                or key.scope != TenantApiKey.Scope.SELECTED
                or key.status != TenantApiKey.Status.ACTIVE
                or (key.expires_at and key.expires_at <= timezone.now())
            ):
                raise LensNodeDispatchError("AUTOMATION_IDENTITY_UNAVAILABLE")
            selected = [str(task.assistant.uuid)]
            if key.assistant_uuids != selected:
                raise LensNodeDispatchError("AUTOMATION_IDENTITY_UNAVAILABLE")
            principal = ApiKeyPrincipal(key)
            session = create_assistant_session(
                task.assistant.uuid, principal, task.name, source=Session.Source.AUTOMATION
            )
            run = create_execution_run(session, task.instruction, user=principal, enqueue=True)
            reference_time = execution.scheduled_at or execution.created_at
            run.execution.runtime_snapshot.update(
                automation_task_name=task.name,
                automation_reference_time=reference_time.astimezone(ZoneInfo(task.schedule["time_zone"])).isoformat(),
            )
            fields = ["runtime_snapshot"]
            if testplanit_skill:
                if (run.lensnode.labels or {}).get("testplanit_automation_v1") is not True:
                    raise LensNodeDispatchError("AUTOMATION_NODE_UNAVAILABLE")
                run.execution.runtime_snapshot["testplanit_automation_v1"] = True
                run.execution.loaded_skills = [testplanit_skill]
                run.execution.loaded_plugins = []
                run.execution.loaded_mcps = []
                fields += ["loaded_skills", "loaded_plugins", "loaded_mcps"]
            run.execution.save(update_fields=fields)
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
        reason = run.error if run.error.startswith("AUTOMATION_") else "AUTOMATION_RUN_FAILED"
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
