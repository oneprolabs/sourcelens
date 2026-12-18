"""Review historical automation runs and publish tested instruction revisions."""

import re

from django.db.models import Count, F, Q
from django.utils.dateparse import parse_datetime

from .automation import project_execution, start_trial
from .automation_reports import _can_publish_partial
from .models import AutomationExecution, AutomationInstructionRevision, Run, Session
from .runtime_events import sanitize_termination_detail
from .services import _canonical_hash, _llm_config_hash

TRACE_EVENTS = ("tool.completed", "tool.failed", "tool.blocked", "skill.loaded", "skill.read", "tool")
TERMINAL = (Run.Status.DONE, Run.Status.FAILED, Run.Status.CANCELLED, Run.Status.AWAITING_USER_INPUT)
CREDENTIAL_PATTERN = re.compile(
    r"(?im)^.*(?:\b(?:authorization|cookie|password|secret|api[_ -]?key|token|access[_ -]?token"
    r"|refresh[_ -]?token|client[_ -]?secret)[\"']?\s*[:=]"
    r"|\bBearer\s+[A-Za-z0-9._-]+|\b(?:gh[pousr]_|github_pat_|sk-|xox[baprs]-)[\w-]{8,}"
    r"|-----BEGIN [\w ]*PRIVATE KEY|://[^/\s]+:[^/\s]+@).*$"
)


class TuningConflict(Exception):
    """The selected configuration or trial can no longer be applied."""


def scoped_runs(task):
    """Require the same tenant on the task, execution, Run and source messages."""

    return (
        task.executions.filter(
            run__source=Run.Source.AUTOMATION,
            run__tenant_id=task.tenant_id,
            run__session__tenant_id=task.tenant_id,
            run__session__source=Session.Source.AUTOMATION,
            run__session__assistant__tenant_id=task.tenant_id,
        )
        .filter(run__input_message__session_id=F("run__session_id"))
        .filter(Q(run__output_message__isnull=True) | Q(run__output_message__session_id=F("run__session_id")))
        .select_related("run__execution", "run__input_message", "run__output_message")
    )


def tuning_base(task):
    """Fingerprint configuration relevant to a trial without returning its contents."""

    assistant = task.assistant
    return _canonical_hash(
        {
            "task": [str(task.uuid), task.updated_at.isoformat(), task.instruction],
            "assistant": str(assistant.updated_at) if assistant else "",
            "model": _llm_config_hash(assistant.agent_model_ref) if assistant and assistant.agent_model_ref else "",
            "skills": [
                [str(value) for value in row]
                for row in assistant.skill_bindings.order_by("pk").values_list(
                    "pk", "enabled", "skill_id", "skill__enabled", "skill__package_hash", "skill__updated_at"
                )
            ] if assistant else [],
            "connections": [
                [str(value) for value in row]
                for row in assistant.plugin_bindings.order_by("pk").values_list(
                    "pk", "enabled", "connection_id", "connection__status",
                    "connection__allowed_scope", "connection__secret_version_id", "tools",
                )
            ] if assistant else [],
            "sources": [
                [str(value) for value in row]
                for row in assistant.datasource_bindings.order_by("pk").values_list(
                    "pk", "datasource_id", "datasource__updated_at", "item_id", "item__updated_at"
                )
            ] if assistant else [],
        }
    )


def _runtime(run):
    execution = getattr(run, "execution", None)
    return execution.runtime_snapshot if execution else {}


def _reference_time(execution):
    raw = _runtime(execution.run).get("automation_reference_time")
    try:
        value = parse_datetime(raw) if isinstance(raw, str) else None
    except ValueError:
        value = None
    if value is not None and value.utcoffset() is not None:
        return value.isoformat()
    return None


def _files(run):
    return run.output_files.filter(
        tenant_id=run.tenant_id, session_id=run.session_id, assistant_id=run.session.assistant_id,
        message_id=run.output_message_id, byte_size__gt=0,
    ).exclude(file="")


def evidence(execution):
    """Project only known runtime facts, without raw responses, arguments or secrets."""

    run = execution.run
    runtime = _runtime(run)
    state = sanitize_termination_detail(run.termination_detail)
    skill_snapshot = getattr(getattr(run, "execution", None), "loaded_skills", None)
    counts = dict(
        run.trace_events.filter(tenant_id=run.tenant_id, event_type__in=TRACE_EVENTS)
        .values("event_type").annotate(total=Count("pk")).values_list("event_type", "total")
    )
    return {
        "status": execution.status,
        "outcome": run.outcome,
        "termination": state,
        "trace": counts,
        "attachments": _files(run).count() if run.output_message_id else 0,
        "workspace_guide": (
            bool(runtime["workspace_guide"]) if "workspace_guide" in runtime else None
        ),
        "skill_count": len(skill_snapshot) if skill_snapshot is not None else None,
    }


def trial_result(execution):
    """Return bounded outputs to the administrator, never to the suggestion model."""

    run = execution.run
    runtime_tuning = _runtime(run).get("automation_tuning", {}) if run else {}
    state, reason = project_execution(execution)
    usable = bool(
        run and execution.finished_at and run.output_message_id and (
            execution.status == AutomationExecution.Status.COMPLETED
            or (
                _can_publish_partial(run, (run.termination_detail or {}).get("assessment", {}))
                and _files(run).exists()
            )
        )
    )
    return {
        "uuid": execution.uuid,
        "variant": execution.tuning_variant,
        "base": runtime_tuning.get("base"),
        "instruction": run.input_message.content if run else "",
        "status": state,
        "reason": reason if reason.startswith("AUTOMATION_") else "",
        "usable": usable,
        "finished": execution.finished_at is not None,
        "run_uuid": run.uuid if run else None,
        "summary": run.output_message.content[:2000] if run and run.output_message else "",
        "evidence": evidence(execution) if run else None,
    }


def revision_data(revision):
    """Describe only instruction fields changed by this revision."""

    return {
        "uuid": revision.uuid,
        "created_at": revision.created_at,
        "actor": revision.actor.get_username() if revision.actor else "",
        "before": revision.before,
        "after": revision.after,
        "is_rollback": bool(revision.restored_revision_id),
        "baseline_run_uuid": getattr(getattr(revision.baseline, "run", None), "uuid", None),
        "candidate_run_uuid": getattr(getattr(revision.trial, "run", None), "uuid", None),
    }


def _trials(task, source, queryset=None):
    return (queryset if queryset is not None else scoped_runs(task)).filter(
        kind=AutomationExecution.Kind.TRIAL,
        tuning_variant__in=("baseline", "candidate"),
        run__execution__runtime_snapshot__automation_tuning__source=str(source.uuid),
    )


def workbench(task, source):
    """Build the comparison workspace around one completed run."""

    run = source.run
    refs = getattr(getattr(run, "execution", None), "loaded_skills", None)
    latest = {}
    trials = _trials(task, source)
    for variant in ("baseline", "candidate"):
        entry = trials.filter(tuning_variant=variant).first()
        if entry is not None:
            latest[variant] = trial_result(entry)
    return {
        "base": tuning_base(task),
        "instruction": task.instruction,
        "source": {
            "uuid": source.uuid,
            "run_uuid": run.uuid,
            "report_uuid": getattr(getattr(source, "report", None), "uuid", None),
            "instruction": run.input_message.content,
            "reference_time": _reference_time(source),
            "evidence": evidence(source),
            "workspace_guide": _runtime(run).get("workspace_guide"),
            "skills": [
                {"name": item.get("skill_name") or item.get("name"), "version": item.get("version")}
                for item in (refs or []) if isinstance(item, dict)
            ],
        },
        "trials": latest,
        "revisions": [
            revision_data(revision)
            for revision in task.instruction_revisions.select_related("actor", "baseline__run", "trial__run")[:20]
        ],
    }


def _model_excerpt(text, limit):
    """Bound user-authored prose and drop lines with well-known credential syntax."""

    if not isinstance(text, str):
        return None
    if "PRIVATE KEY-----" in text:
        return "[omitted]"
    return CREDENTIAL_PATTERN.sub("[omitted]", text)[:limit]


def suggestion_context(task, source, focus):
    """Copy explicit text fields and structural facts; never serialize a raw snapshot."""

    run = source.run
    execution = getattr(run, "execution", None)
    skills = []
    for item in (execution.loaded_skills if execution else [])[:12]:
        if not isinstance(item, dict):
            continue
        definition = item.get("definition")
        if not isinstance(definition, dict):
            definition = {}
        skills.append({
            "name": _model_excerpt(item.get("skill_name") or item.get("name"), 160),
            "instructions": _model_excerpt(definition.get("skill_md") or definition.get("content"), 2500),
        })
    return {
        "current_instruction": _model_excerpt(task.instruction, 20_000),
        "historical_instruction": _model_excerpt(run.input_message.content, 20_000),
        "historical_workspace_guide": _model_excerpt(_runtime(run).get("workspace_guide"), 6000),
        "historical_skills": skills if execution else None,
        "historical_answer_excerpt": _model_excerpt(
            run.output_message.content if run.output_message else None, 2500
        ),
        "run_evidence": evidence(source),
        "focus": _model_excerpt(focus, 500),
    }


def require_base(task, expected):
    if tuning_base(task) != expected:
        raise TuningConflict("AUTOMATION_TUNING_STALE")


def run_trial(task, source, *, base, variant, instruction):
    """Test the saved or a candidate instruction against the same reference time."""

    require_base(task, base)
    reference = _reference_time(source)
    if reference is None:
        raise TuningConflict("AUTOMATION_TUNING_REFERENCE_MISSING")
    if variant == "baseline":
        instruction = task.instruction
    elif not instruction or instruction == task.instruction:
        raise TuningConflict("AUTOMATION_TUNING_NO_CHANGE")
    return trial_result(start_trial(
        task,
        instruction=instruction,
        tuning={"source": str(source.uuid), "base": base, "variant": variant, "reference_time": reference},
    ))


def _require_trial(task, source, uuid, variant, base):
    trial = _trials(task, source).filter(uuid=uuid, tuning_variant=variant).first()
    if trial is None:
        raise TuningConflict("AUTOMATION_TUNING_TRIAL_REQUIRED")
    result = trial_result(trial)
    acceptable = result["usable"] if variant == "candidate" else (
        result["finished"] and trial.run.status in (Run.Status.DONE, Run.Status.FAILED)
    )
    if result["base"] != base or not acceptable:
        raise TuningConflict("AUTOMATION_TUNING_TRIAL_REQUIRED")
    return trial


def apply_revision(task, source, actor, *, base, baseline_uuid=None, trial_uuid=None, restore_uuid=None):
    """Apply the exact compared draft or append a restoration of an earlier value."""

    require_base(task, base)
    restored = baseline = trial = None
    if restore_uuid:
        restored = task.instruction_revisions.filter(uuid=restore_uuid).first()
        if restored is None:
            raise TuningConflict("AUTOMATION_TUNING_REVISION_MISSING")
        instruction = restored.before
    else:
        baseline = _require_trial(task, source, baseline_uuid, "baseline", base)
        trial = _require_trial(task, source, trial_uuid, "candidate", base)
        instruction = trial.run.input_message.content
    if instruction == task.instruction:
        raise TuningConflict("AUTOMATION_TUNING_NO_CHANGE")
    revision = AutomationInstructionRevision.objects.create(
        task=task, actor=actor, source_execution=source, baseline=baseline, trial=trial, restored_revision=restored,
        before=task.instruction, after=instruction,
    )
    task.instruction = instruction
    task.save(update_fields=["instruction", "updated_at"])
    return revision_data(revision)
