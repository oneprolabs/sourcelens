import logging
import uuid
from contextlib import contextmanager
from datetime import timedelta
from functools import partial

from django.db import connection, transaction
from django.utils import timezone

from .document_attachments import get_run_document_attachments
from .lensnode_auth import requires_protected_run_start
from .models import (
    LensNode,
    MessageAttachment,
    ProtectedRunEnqueue,
    ProtectedRunPreprocessing,
    Run,
    RunDispatchAttempt,
    RunExecution,
    RunStep,
    RunTenantReservation,
    Session,
)
from .node_access import nodes_available_to_tenant
from .protected_run_delivery import (
    PREPROCESSING_LEASE,
    REDELIVERY_INTERVAL,
    RUN_QUEUE_TIMEOUT,
    expire_preprocessing_run,
    expire_queued_run,
    keep_preprocessing_lease,
    lock_live_preprocessing_lease,
)
from .execution_profiles import run_uses_report_delivery
from .runtime_capabilities import SNAPSHOT_KEY, frozen_runtime
from .runtime_catalog import TESTPLANIT
from .runtime_connections import is_subscription_snapshot
from .services import (
    LensNodeDispatchError,
    MultimodalPreprocessingError,
    _requeue_unstarted_run,
    analyze_multimodal_intent,
    build_loaded_plugin_skills,
    build_loaded_plugins,
    build_loaded_skills,
    dispatch_run_to_lensnode,
    finish_lensnode_run,
    get_run_resume_deadline,
    release_undispatched_run_reservations,
    rewrite_query,
    run_execution_question,
    validate_assistant_dispatch,
    validate_execution_authority,
    validate_run_dispatch,
)

logger = logging.getLogger(__name__)


FIRST_DISPATCH_NODE_WAIT = RUN_QUEUE_TIMEOUT


def _defer_first_dispatch(run, expected_document_count, delivery_id, *, admission_id=None):
    """Keep an undispatched Run queued while its assigned node is unavailable."""

    with transaction.atomic():
        locked = Run.objects.select_for_update(of=("self",)).select_related("lensnode", "session").get(pk=run.pk)
        expected = Run.Status.RUNNING if admission_id is not None else Run.Status.QUEUED
        if (
            locked.status != expected or locked.admission_id != admission_id
            or locked.lensnode_id != run.lensnode_id or locked.lensnode is None
            or not locked.lensnode.is_approved or locked.lensnode.token_revoked
            or locked.tenant_id != locked.session.tenant_id
            or not nodes_available_to_tenant(locked.tenant_id).filter(pk=locked.lensnode_id).exists()
            or RunDispatchAttempt.objects.filter(run=locked).exists()
        ):
            return False
        execution = RunExecution.objects.select_for_update().filter(run=locked).first()
        if (
            execution is None or execution.lensnode_id != locked.lensnode_id
            or execution.status != RunExecution.Status.QUEUED or execution.dispatch_id is not None
            or execution.admitted_at is not None or execution.checkpoint_ready_at is not None
        ):
            return False
        lease = None
        intent = None
        if delivery_id is not None:
            if admission_id is None:
                intent = ProtectedRunEnqueue.objects.select_for_update().filter(run=locked, pk=delivery_id).first()
                if intent is None:
                    return False
            else:
                lease = lock_live_preprocessing_lease(locked)
                if lease is None:
                    return False
        now = timezone.now()
        if now >= locked.created_at + FIRST_DISPATCH_NODE_WAIT:
            expire_preprocessing_run(locked, now, error="LENSNODE_QUEUE_TIMEOUT")
            if intent is not None:
                intent.delete()
        elif admission_id is not None:
            if not _requeue_unstarted_run(locked, execution, now, preprocessing=lease):
                return False
            RunStep.objects.filter(run=locked, sequence=1, detail__error="LENSNODE_OFFLINE").delete()
        elif delivery_id is None:
            from .tasks import enqueue_answer_run_task

            transaction.on_commit(partial(
                enqueue_answer_run_task, locked.uuid, expected_document_count,
                countdown=int(REDELIVERY_INTERVAL.total_seconds()),
            ))
        if lease is not None:
            lease.delete()
        run.status = locked.status
        run.error = locked.error
        return True


def _admit_queued_run(run, *, delivery_id=None):
    """Atomically reserve one tenant slot before starting a queued Run."""

    with transaction.atomic():
        node_lock = {"no_key": True} if connection.vendor == "postgresql" else {}
        node = LensNode.objects.select_for_update(**node_lock).filter(pk=run.lensnode_id).first()
        locked = (
            Run.objects.select_for_update(of=("self",))
            .select_related(
                "session", "session__assistant", "lensnode", "execution", "input_message", "output_message"
            )
            .get(pk=run.pk)
        )
        if locked.status != Run.Status.QUEUED or locked.lensnode_id != run.lensnode_id:
            return locked, False
        if locked.source == Run.Source.AUTOMATION:
            from .automation import validate_automation_run

            validate_automation_run(locked)
        if expire_queued_run(locked.pk):
            locked.refresh_from_db()
            return locked, False
        intent = None
        now = timezone.now()
        if delivery_id is not None:
            if (
                node is None or not requires_protected_run_start(node.auth_token_hash)
                or locked.tenant_id != locked.session.tenant_id
                or ProtectedRunPreprocessing.objects.filter(run=locked).exists()
            ):
                return locked, False
            intent = ProtectedRunEnqueue.objects.filter(run=locked, pk=delivery_id).first()
            if intent is None:
                return locked, False
            if locked.started_at is not None and get_run_resume_deadline(locked, now=now) <= now:
                expire_preprocessing_run(locked, now)
                intent.delete()
                return locked, False
        if RunTenantReservation.objects.filter(
            run_uuid=locked.uuid, released_at__isnull=True
        ).exists():
            return locked, False
        limit = node.tenant_concurrency_limit if node else None
        if limit is not None:
            reservations = RunTenantReservation.objects.filter(
                lensnode_id=node.pk,
                tenant_id=locked.tenant_id,
                released_at__isnull=True,
            )
            legacy_active = Run.objects.filter(
                lensnode_id=node.pk,
                tenant_id=locked.tenant_id,
                status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
            ).exclude(uuid__in=reservations.values("run_uuid")).count()
            if reservations.count() + legacy_active >= limit:
                return locked, False
            reservation, created = RunTenantReservation.objects.get_or_create(
                run_uuid=locked.uuid,
                lensnode=node,
                defaults={"tenant_id": locked.tenant_id},
            )
            if not created:
                reservation.tenant_id = locked.tenant_id
                reservation.acquired_at = timezone.now()
                reservation.released_at = None
                reservation.save(update_fields=["tenant_id", "acquired_at", "released_at"])
        locked.status = Run.Status.RUNNING
        locked.admission_id = uuid.uuid4()
        locked.started_at = locked.started_at or now
        locked.last_activity_at = now
        locked.save(update_fields=["status", "admission_id", "started_at", "last_activity_at", "updated_at"])
        if intent is not None:
            deadline = get_run_resume_deadline(locked, now=now)
            ProtectedRunPreprocessing.objects.create(
                admission_id=locked.admission_id,
                run=locked,
                lensnode=node,
                tenant_id=locked.tenant_id,
                expected_document_count=intent.expected_document_count,
                lease_expires_at=min(now + PREPROCESSING_LEASE, deadline),
                deadline_at=deadline,
            )
            intent.delete()
        return locked, True


def _document_analysis_prompt(run):
    """Return the document-only prompt in the user's AI language."""

    language = str(run.session.preferred_language or "").lower()
    if language.startswith("zh"):
        return "请分析所附文档"
    return "Analyze the attached document."


class LensExecutionError(Exception):
    """Base exception for Lens execution failures."""


class RunAdmissionSuperseded(Exception):
    """Stop an execution whose admission was replaced by a later attempt."""


@contextmanager
def run_step(run, step_type, sequence):
    """Create and finalize a RunStep around one execution phase."""

    with transaction.atomic():
        locked_run = Run.objects.select_for_update().get(pk=run.pk)
        if (
            locked_run.admission_id != run.admission_id
            or locked_run.status not in {Run.Status.RUNNING, Run.Status.STREAMING}
        ):
            raise RunAdmissionSuperseded
        step, _ = RunStep.objects.update_or_create(
            run=run,
            sequence=sequence,
            defaults={
                "step_type": step_type,
                "status": RunStep.Status.RUNNING,
                "detail": {},
            },
        )
    try:
        yield step
    except Exception as exc:
        with transaction.atomic():
            locked_run = Run.objects.select_for_update().get(pk=run.pk)
            if (
                locked_run.admission_id == run.admission_id
                and locked_run.status in {Run.Status.RUNNING, Run.Status.STREAMING}
            ):
                step.status = RunStep.Status.FAILED
                step.detail = {
                    **step.detail,
                    "status": "failed",
                    "error": getattr(exc, "code", str(exc)),
                }
                if hasattr(exc, "reason"):
                    step.detail["reason"] = exc.reason
                step.save(update_fields=["status", "detail", "updated_at"])
        raise
    else:
        with transaction.atomic():
            locked_run = Run.objects.select_for_update().get(pk=run.pk)
            if (
                locked_run.admission_id != run.admission_id
                or locked_run.status not in {Run.Status.RUNNING, Run.Status.STREAMING}
            ):
                raise RunAdmissionSuperseded
            step.status = RunStep.Status.DONE
            step.save(update_fields=["status", "detail", "updated_at"])


def _mark_run_failed(run, exc, admitted, admission_id=None, *, delivery_id=None):
    """Persist terminal failure state for a run."""

    with transaction.atomic():
        locked = (
            Run.objects.select_for_update(of=("self",)).select_related("execution").get(pk=run.pk)
        )
        expected = {Run.Status.RUNNING, Run.Status.STREAMING} if admitted else {Run.Status.QUEUED}
        if locked.status not in expected:
            return locked
        if admitted and locked.admission_id != (admission_id or run.admission_id):
            return locked
        lease = None
        if admitted and delivery_id is not None:
            lease = lock_live_preprocessing_lease(locked)
            if lease is None:
                return locked
        if not admitted and delivery_id is not None and not ProtectedRunEnqueue.objects.filter(
            run=locked, pk=delivery_id,
        ).exists():
            return locked
        locked.status = Run.Status.FAILED
        locked.error = str(exc)
        locked.finished_at = timezone.now()
        locked.save(update_fields=["status", "error", "finished_at", "updated_at"])
        if hasattr(locked, "execution"):
            locked.execution.status = RunExecution.Status.FAILED
            locked.execution.finished_at = locked.finished_at
            locked.execution.save(update_fields=["status", "finished_at"])
        release_undispatched_run_reservations(locked)
        if lease is not None:
            lease.delete()
        run = locked
    from .alerts import schedule_run_alert_evaluation

    schedule_run_alert_evaluation(run.uuid)



def _lensnode_dispatch(state):
    """LangGraph node for creating a snapshot and dispatching to LensNode."""

    run = state["run"]
    assistant = run.session.assistant
    validate_assistant_dispatch(assistant)
    question = run_execution_question(run)
    execution = RunExecution.objects.filter(run=run).first()
    snapshot = execution.runtime_snapshot if execution else {}
    contract = snapshot.get(SNAPSHOT_KEY)
    if not frozen_runtime(contract):
        raise LensNodeDispatchError("RUNTIME_UNAVAILABLE")
    subscription = is_subscription_snapshot(snapshot)
    report_delivery = run_uses_report_delivery(run, snapshot)
    testplanit_automation = (
        contract["runtime_id"] == TESTPLANIT
        or snapshot.get("testplanit_automation_v1") is True
    )
    preprocess_model = snapshot.get("model_refs", {}).get("preprocess")
    selected_image_uuids = set(snapshot.get("session_attachment_uuids", []))
    has_images = MessageAttachment.objects.filter(
        session=run.session,
        kind=MessageAttachment.Kind.IMAGE,
        uuid__in=selected_image_uuids,
    ).exists()
    subject_documents = get_run_document_attachments(run.uuid)
    expected_document_count = int(state.get("expected_document_count") or 0)
    if expected_document_count < 0:
        raise LensNodeDispatchError("DOCUMENT_ATTACHMENT_STATE_UNAVAILABLE")
    if len(subject_documents) < expected_document_count:
        raise LensNodeDispatchError("DOCUMENT_ATTACHMENT_UNAVAILABLE")
    has_documents = bool(subject_documents)
    if subscription and (has_images or has_documents):
        raise LensNodeDispatchError("ACP_SUBSCRIPTION_SCOPE")
    if has_images:
        with run_step(run, RunStep.StepType.MULTIMODAL, 0) as step:
            analysis = analyze_multimodal_intent(run)
            question = (
                "已成功接收并分析用户上传的图片。以下是视觉模型从图片中"
                "提取的关键信息，请基于这些图片证据回答当前问题，不要声称"
                "没有上传图片。图片识别结果已经包含在下面；不要因为工作区"
                "中没有图片文件而否认这张上传图片，也不要为图片问题搜索工作区：\n"
                f"{analysis['question']}"
            )
            step.detail = {
                "rewritten": analysis["rewritten"],
                "original": analysis.get(
                    "original", run.input_message.content
                ),
                "query": question,
                "image_count": analysis.get("image_count", 0),
                "status": analysis.get("status", "succeeded"),
            }
            if analysis.get("usage"):
                step.detail["usage"] = analysis["usage"]
    elif not subscription and not testplanit_automation and preprocess_model and (question or "").strip():
        with run_step(run, RunStep.StepType.QUERY_REWRITE, 0) as step:
            rewrite = rewrite_query(run)
            question = rewrite["question"]
            step.detail = {
                "rewritten": rewrite["rewritten"],
                "original": rewrite.get("original", run.input_message.content),
                "query": question,
            }
            if rewrite.get("usage"):
                step.detail["usage"] = rewrite["usage"]
            if rewrite.get("error"):
                step.detail["error"] = rewrite["error"]
    if has_images and not (question or "").strip():
        # Image-only question whose vision preprocess yielded nothing
        # (e.g. the multimodal call failed). Give the node a usable prompt
        # rather than dispatching an empty query.
        question = "请分析所附图片中的问题"
    if has_documents and not (question or "").strip():
        question = _document_analysis_prompt(run)
    with run_step(run, RunStep.StepType.RETRIEVAL, 1) as step:
        protected = run.lensnode_id is not None and requires_protected_run_start(run.lensnode.auth_token_hash)
        with transaction.atomic():
            locked = Run.objects.select_for_update(of=("self",)).select_related("session", "lensnode").get(pk=run.pk)
            if (
                locked.status not in {Run.Status.RUNNING, Run.Status.STREAMING}
                or locked.admission_id != run.admission_id
                or locked.lensnode_id != run.lensnode_id
            ):
                raise RunAdmissionSuperseded
            lease = None
            if state.get("tracked_preprocessing"):
                lease = lock_live_preprocessing_lease(locked)
                if lease is None:
                    raise RunAdmissionSuperseded
            chatgpt_read_only = locked.session.source == Session.Source.CHATGPT
            execution = RunExecution.objects.select_for_update().filter(run=locked).first()
            locked_snapshot = (execution.runtime_snapshot or {}) if execution else {}
            if not execution or not frozen_runtime(locked_snapshot.get(SNAPSHOT_KEY)):
                raise LensNodeDispatchError("RUNTIME_UNAVAILABLE")
            locked_report_delivery = run_uses_report_delivery(locked, locked_snapshot)
            if chatgpt_read_only:
                if locked_snapshot.get("chatgpt_read_only_v1") is not True:
                    raise LensNodeDispatchError("LENSNODE_UNAVAILABLE")
                execution.loaded_plugins = []
                execution.loaded_skills = []
                execution.loaded_mcps = []
                execution.save(update_fields=["loaded_skills", "loaded_plugins", "loaded_mcps"])
            elif not subscription and not locked_report_delivery:
                execution.loaded_plugins = build_loaded_plugins(assistant)
                execution.loaded_skills = build_loaded_skills(assistant)
                execution.loaded_skills.extend(
                    build_loaded_plugin_skills(
                        assistant,
                        loaded_plugins=execution.loaded_plugins,
                    )
                )
                execution.save(update_fields=["loaded_skills", "loaded_plugins"])
            run.execution = execution
            run.lensnode = locked.lensnode
            validate_run_dispatch(run)
            execution.status = RunExecution.Status.DISPATCHED
            execution.started_at = execution.started_at or timezone.now()
            execution.dispatch_id = uuid.uuid4()
            execution.admitted_at = None
            execution.checkpoint_ready_at = None
            execution.save(
                update_fields=[
                    "status",
                    "started_at",
                    "dispatch_id",
                    "admitted_at",
                    "checkpoint_ready_at",
                ]
            )
            if protected:
                dispatch_run_to_lensnode(
                    run, question, subject_documents=subject_documents, dispatch_id=execution.dispatch_id,
                )
            if lease is not None:
                lease.delete()
        if not protected:
            dispatch_run_to_lensnode(
                run, question, subject_documents=subject_documents, dispatch_id=execution.dispatch_id,
            )
        step.detail = {
            "lensnode_uuid": str(run.lensnode.uuid),
            "task": execution.task,
            "target_dirs": execution.target_dirs,
            "dispatched": True,
        }
    return state


def _lensnode_inline_done(state):
    """Complete an inline test run without waiting for an external LensNode."""

    run = state["run"]
    answer = (
        f"Dispatched {run.execution.task} to "
        f"{run.lensnode.name}."
    )
    with transaction.atomic():
        with run_step(run, RunStep.StepType.ANSWER, 2) as step:
            step.detail = {
                "answer_length": len(answer),
                "inline": True,
            }
        with run_step(run, RunStep.StepType.STREAM, 3) as step:
            run.output_message.content = answer
            run.output_message.run = run
            run.output_message.save(update_fields=["content", "run"])
            step.detail = {"content_length": len(answer)}
        finish_lensnode_run(run.uuid, Run.Status.DONE)
    return state


def _build_execution_graph(dispatch):
    """Build the Lens execution LangGraph."""

    from langgraph.graph import END, StateGraph

    graph = StateGraph(dict)
    graph.add_node("dispatch", _lensnode_dispatch)
    graph.set_entry_point("dispatch")
    if dispatch:
        graph.add_edge("dispatch", END)
    else:
        graph.add_node("inline_done", _lensnode_inline_done)
        graph.add_edge("dispatch", "inline_done")
        graph.add_edge("inline_done", END)
    return graph.compile()


def execute_answer_run(
    run,
    dispatch=True,
    expected_document_count=0,
    *,
    delivery_id=None,
):
    """Execute a Lens answer run through LensNode dispatch flow."""

    run.refresh_from_db(fields=["status"])
    if run.status != Run.Status.QUEUED:
        return run
    if expire_queued_run(run.pk):
        run.refresh_from_db()
        return run
    assistant = run.session.assistant
    max_concurrency = assistant.max_concurrency
    if max_concurrency > 0:
        active_count = (
            Run.objects.filter(
                session__assistant=assistant,
                status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
            )
            .exclude(uuid=run.uuid)
            .count()
        )
        if active_count >= max_concurrency:
            logger.info(
                "run %s [%s]: assistant concurrency cap (active=%d/%d),"
                " retrying in 3s",
                run.uuid,
                assistant.slug,
                active_count,
                max_concurrency,
            )
            _retry_answer_run(run, expected_document_count, delivery_id)
            return run

    logger.info(
        "run %s [%s]: starting execution",
        run.uuid,
        assistant.slug,
    )
    admitted = False
    try:
        from .datasource.routing import prepare_run_datasources

        if (
            dispatch and run.lensnode
            and run.lensnode.status in {LensNode.Status.UNRESPONSIVE, LensNode.Status.OFFLINE}
            and _defer_first_dispatch(run, expected_document_count, delivery_id)
        ):
            return run

        if run.source == Run.Source.AUTOMATION:
            from .automation import validate_automation_run

            validate_automation_run(run)
        validate_execution_authority(run)
        prepare_options = {"delivery_id": delivery_id} if delivery_id is not None else {}
        if not prepare_run_datasources(run, **prepare_options):
            run.refresh_from_db(fields=["status"])
            if run.status == Run.Status.QUEUED:
                _retry_answer_run(run, expected_document_count, delivery_id)
            return run
        run, admitted = _admit_queued_run(run, delivery_id=delivery_id)
        if not admitted:
            if run.status == Run.Status.QUEUED:
                _retry_answer_run(run, expected_document_count, delivery_id)
            return run
        admission_id = run.admission_id

        tracked_admission = admission_id if delivery_id is not None else None
        with keep_preprocessing_lease(tracked_admission):
            graph = _build_execution_graph(dispatch)
            graph.invoke(
                {
                    "run": run,
                    "expected_document_count": expected_document_count,
                    "tracked_preprocessing": tracked_admission is not None,
                }
            )
        run.refresh_from_db()
        if dispatch and run.status not in [
            Run.Status.AWAITING_USER_INPUT,
            Run.Status.DONE,
            Run.Status.FAILED,
            Run.Status.CANCELLED,
        ]:
            Run.objects.filter(pk=run.pk, status=Run.Status.RUNNING, admission_id=admission_id).exclude(
                protectedrunpreprocessing__admission_id=admission_id,
            ).update(
                status=Run.Status.STREAMING,
                updated_at=timezone.now(),
            )
            run.refresh_from_db(fields=["status"])

    except RunAdmissionSuperseded:
        return run
    except (LensNodeDispatchError, MultimodalPreprocessingError) as exc:
        if (
            dispatch and isinstance(exc, LensNodeDispatchError) and str(exc) == "LENSNODE_OFFLINE"
            and _defer_first_dispatch(
                run, expected_document_count, delivery_id, admission_id=admission_id if admitted else None,
            )
        ):
            return run
        logger.error("run %s: dispatch failed: %s", run.uuid, exc)
        _mark_run_failed(run, exc, admitted, admission_id if admitted else None, delivery_id=delivery_id)
        raise
    except Exception as exc:
        logger.exception("run %s: unexpected execution error", run.uuid)
        _mark_run_failed(run, exc, admitted, admission_id if admitted else None, delivery_id=delivery_id)
        raise

    return run


def _retry_answer_run(run, expected_document_count, delivery_id):
    """The durable publisher already retries tracked work that was not admitted."""

    if delivery_id is None:
        from .tasks import enqueue_answer_run_task

        enqueue_answer_run_task(run.uuid, expected_document_count, countdown=3)
