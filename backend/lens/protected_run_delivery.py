"""Persist protected Run delivery independently from its queue transport."""

import logging
from contextlib import contextmanager
from datetime import timedelta
from functools import partial
from threading import Event, Thread

from django.db import DatabaseError, connections, transaction
from django.db.models import Q
from django.db.models.functions import Least, Now
from django.utils import timezone

from .lensnode_auth import requires_protected_run_start
from .models import (
    ProtectedRunEnqueue,
    ProtectedRunPreprocessing,
    ProtectedRunStart,
    Run,
    RunDispatchAttempt,
    RunExecution,
    RunTenantReservation,
)

logger = logging.getLogger(__name__)
REDELIVERY_INTERVAL = timedelta(seconds=30)
PREPROCESSING_LEASE = timedelta(minutes=2)


def renew_preprocessing_lease(admission_id):
    """Extend a live lease by database time without touching the Run row."""

    return ProtectedRunPreprocessing.objects.filter(
        pk=admission_id, lease_expires_at__gt=Now(), deadline_at__gt=Now(),
    ).update(lease_expires_at=Least(Now() + PREPROCESSING_LEASE, "deadline_at"))


@contextmanager
def keep_preprocessing_lease(admission_id):
    """Renew while a protected task is synchronously preparing its first dispatch."""

    if admission_id is None:
        yield
        return
    stopped = Event()

    def renew():
        try:
            while not stopped.wait(REDELIVERY_INTERVAL.total_seconds()):
                if not renew_preprocessing_lease(admission_id):
                    return
        except DatabaseError:
            logger.warning("Unable to renew protected preprocessing lease %s", admission_id, exc_info=True)
        finally:
            connections.close_all()

    worker = Thread(target=renew, daemon=True, name="protected-run-preprocessing")
    worker.start()
    try:
        yield
    finally:
        stopped.set()


def lock_live_preprocessing_lease(run):
    """Check the worker's lease after taking the Run lock."""

    lease = ProtectedRunPreprocessing.objects.select_for_update().filter(pk=run.admission_id, run=run).first()
    if (
        lease is None or not lease.matches(run) or lease.lease_expires_at <= timezone.now()
        or run.lensnode is None or not requires_protected_run_start(run.lensnode.auth_token_hash)
    ):
        return None
    return lease


RUN_QUEUE_TIMEOUT = timedelta(minutes=10)


def expire_preprocessing_run(run, now, *, error="LENS_RUN_TIMEOUT"):
    """Fail an undispatched Run whose original execution budget is exhausted."""

    from .alerts import schedule_run_alert_evaluation
    from .services import fail_running_steps_for_runs, release_undispatched_run_reservations

    run.status = Run.Status.FAILED
    run.error = error
    run.finished_at = now
    run.resume_by = None
    run.save(update_fields=["status", "error", "finished_at", "resume_by", "updated_at"])
    RunExecution.objects.filter(run=run).update(status=RunExecution.Status.FAILED, finished_at=now)
    fail_running_steps_for_runs([run.pk])
    release_undispatched_run_reservations(run)
    transaction.on_commit(partial(schedule_run_alert_evaluation, run.uuid), robust=True)


@transaction.atomic
def expire_queued_run(run_id, now=None):
    """Fail a never-started Run if its queue deadline has elapsed."""

    now = now or timezone.now()
    run = Run.objects.select_for_update(of=("self",)).filter(pk=run_id).first()
    if not run or run.status != Run.Status.QUEUED or run.started_at is not None:
        return False
    if run.created_at > now - RUN_QUEUE_TIMEOUT:
        return False
    expire_preprocessing_run(run, now, error="LENSNODE_QUEUE_TIMEOUT")
    ProtectedRunEnqueue.objects.filter(run=run).delete()
    return True


def expire_stale_queued_runs():
    """Fail expired queued Runs even when their delivery messages are lost."""

    now = timezone.now()
    ids = Run.objects.filter(
        status=Run.Status.QUEUED, started_at__isnull=True, created_at__lte=now - RUN_QUEUE_TIMEOUT
    ).values_list("pk", flat=True)
    return sum(expire_queued_run(run_id, now) for run_id in ids.iterator())


@transaction.atomic
def recover_preprocessing(admission_id):
    """Retry an expired admission only when no node could have started it."""

    from .services import (
        TERMINAL_RUN_STATUSES,
        _is_unclaimed_protected_dispatch,
        _requeue_unstarted_run,
        fail_running_steps_for_runs,
    )

    run = Run.objects.select_for_update(of=("self",)).select_related("session", "lensnode").filter(
        protectedrunpreprocessing__pk=admission_id,
    ).first()
    if run is None:
        return False
    lease = ProtectedRunPreprocessing.objects.select_for_update().filter(pk=admission_id, run=run).first()
    now = timezone.now()
    if lease is None or lease.lease_expires_at > now or (lease.retry_after is not None and lease.retry_after > now):
        return False
    other_reservation = RunTenantReservation.objects.filter(run_uuid=run.uuid, released_at__isnull=True).exclude(
        lensnode_id=lease.lensnode_id, tenant_id=lease.tenant_id,
    ).exists()
    if run.status in TERMINAL_RUN_STATUSES and lease.matches(run) and not other_reservation:
        lease.delete()
        return False
    execution = RunExecution.objects.select_for_update().filter(run=run).first()
    if (
        run.status != Run.Status.RUNNING or not lease.matches(run)
        or run.lensnode is None or not requires_protected_run_start(run.lensnode.auth_token_hash)
        or execution is None or execution.lensnode_id != lease.lensnode_id
        or execution.status != RunExecution.Status.QUEUED or execution.dispatch_id is not None
        or execution.admitted_at is not None or execution.checkpoint_ready_at is not None
        or any(
            attempt.protected_admission_id == lease.admission_id or not _is_unclaimed_protected_dispatch(attempt)
            for attempt in RunDispatchAttempt.objects.filter(run=run)
        )
        or other_reservation
    ):
        lease.retry_after = now + PREPROCESSING_LEASE
        lease.save(update_fields=["retry_after"])
        logger.warning("Protected preprocessing recovery withheld for admission %s", admission_id)
        return False
    if lease.deadline_at <= now:
        expire_preprocessing_run(run, now)
    else:
        fail_running_steps_for_runs([run.pk])
        if not _requeue_unstarted_run(run, execution, now, preprocessing=lease):
            return False
    lease.delete()
    return True


@transaction.atomic
def schedule_protected_run_enqueue(run_uuid, expected_document_count):
    """Persist a queue request before committing the caller's Run transition."""

    run = Run.objects.select_for_update(of=("self",)).select_related("lensnode").filter(uuid=run_uuid).first()
    if (
        run is None or run.status != Run.Status.QUEUED or run.lensnode is None
        or not requires_protected_run_start(run.lensnode.auth_token_hash)
    ):
        return
    intent, _ = ProtectedRunEnqueue.objects.get_or_create(
        run=run, defaults={"expected_document_count": expected_document_count},
    )
    transaction.on_commit(partial(publish_protected_run_enqueue, intent.pk), robust=True)


def publish_protected_run_enqueue(intent_id):
    """Lease one publish attempt; a broker send does not consume the intent."""

    now = timezone.now()
    with transaction.atomic():
        intent = ProtectedRunEnqueue.objects.select_for_update().filter(
            pk=intent_id, next_attempt_at__lte=now,
        ).first()
        if intent is None:
            return False
        run = intent.run
        if run.status != Run.Status.QUEUED or not run.lensnode_id or not requires_protected_run_start(
            run.lensnode.auth_token_hash,
        ):
            intent.delete()
            return False
        intent.next_attempt_at = now + REDELIVERY_INTERVAL
        intent.save(update_fields=["next_attempt_at"])

    from .tasks import ANSWER_RUN_DOCUMENT_COUNT_HEADER, execute_answer_run_v2

    try:
        execute_answer_run_v2.apply_async(
            args=[str(run.uuid)],
            kwargs={"delivery_id": str(intent.pk)},
            retry=False,
            headers={ANSWER_RUN_DOCUMENT_COUNT_HEADER: intent.expected_document_count},
        )
    except Exception:
        logger.warning("Unable to publish protected Run enqueue %s", intent.pk, exc_info=True)
        return False
    return True


@transaction.atomic
def schedule_protected_run_start(run, question, dispatch_id, resume, subject_documents):
    """Commit the start inputs and dispatch identity together."""

    from .document_attachments import get_run_document_attachments
    from .services import LensNodeDispatchError, record_run_dispatch_attempt

    if not record_run_dispatch_attempt(
        run.uuid, dispatch_id, run.lensnode.uuid, expected_admission_id=run.admission_id,
    ):
        raise LensNodeDispatchError("INVALID_RUN_DISPATCH_ID")
    attempt = RunDispatchAttempt.objects.get(dispatch_id=dispatch_id)
    if subject_documents is None:
        subject_documents = get_run_document_attachments(run.uuid)
        expected_count = (run.execution.runtime_snapshot or {}).get("document_attachment_count")
        if type(expected_count) is int and len(subject_documents) < expected_count:
            raise LensNodeDispatchError("DOCUMENT_ATTACHMENT_UNAVAILABLE")
    intent, _ = ProtectedRunStart.objects.get_or_create(
        attempt=attempt,
        defaults={
            "question": question,
            "document_uuids": [str(item["uuid"]) for item in subject_documents],
            "resume": resume,
        },
    )
    transaction.on_commit(partial(publish_protected_run_start, intent.pk), robust=True)


def publish_protected_run_start(intent_id):
    """Resend only the current start until the node acknowledges admission."""

    from .document_attachments import get_run_document_attachments
    from .services import LensNodeDispatchError, dispatch_run_to_lensnode

    now = timezone.now()
    with transaction.atomic():
        intent = ProtectedRunStart.objects.select_for_update().filter(
            pk=intent_id, next_attempt_at__lte=now,
        ).first()
        if intent is None:
            return False
        attempt = intent.attempt
        run = Run.objects.select_related("execution", "lensnode", "session__assistant").get(pk=attempt.run_id)
        execution = getattr(run, "execution", None)
        admitted = bool(
            execution is not None and execution.admitted_at is not None
            and attempt.delivery_executor_instance_id
            and attempt.delivery_executor_instance_id in (attempt.executor_instance_ids or [])
        )
        if (
            run.status not in {Run.Status.RUNNING, Run.Status.STREAMING}
            or run.lensnode_id != attempt.lensnode_id or run.admission_id != attempt.protected_admission_id
            or attempt.stopped_at is not None or execution is None or execution.dispatch_id != attempt.dispatch_id
            or admitted or (run.resume_by is not None and run.resume_by <= now)
        ):
            intent.delete()
            return False
        intent.next_attempt_at = now + REDELIVERY_INTERVAL
        intent.save(update_fields=["next_attempt_at"])

    try:
        documents = {}
        if intent.document_uuids:
            documents = {str(item["uuid"]): item for item in get_run_document_attachments(run.uuid)}
            if not all(document_uuid in documents for document_uuid in intent.document_uuids):
                raise LensNodeDispatchError("DOCUMENT_ATTACHMENT_UNAVAILABLE")
        dispatch_run_to_lensnode(
            run, intent.question, [documents[document_uuid] for document_uuid in intent.document_uuids],
            resume=intent.resume, dispatch_id=attempt.dispatch_id, _replay_protected_start=True,
        )
    except LensNodeDispatchError as exc:
        if str(exc).startswith("ACP_SUBSCRIPTION_") or (
            run.source == Run.Source.AUTOMATION and str(exc).startswith("AUTOMATION_")
        ):
            from .services import _is_unclaimed_protected_dispatch, fail_unclaimed_run_start

            with transaction.atomic():
                locked = Run.objects.select_for_update().get(pk=run.pk)
                current = RunDispatchAttempt.objects.select_for_update().get(pk=attempt.pk)
                if (
                    locked.status in {Run.Status.RUNNING, Run.Status.STREAMING}
                    and locked.admission_id == current.protected_admission_id
                    and _is_unclaimed_protected_dispatch(current)
                ):
                    fail_unclaimed_run_start(locked, locked.execution, exc)
                    ProtectedRunStart.objects.filter(pk=intent_id).delete()
        else:
            logger.warning("Unable to publish protected Run start %s", attempt.dispatch_id, exc_info=True)
        return False
    except Exception:
        logger.warning("Unable to publish protected Run start %s", attempt.dispatch_id, exc_info=True)
        return False
    return True


def dispatch_due_protected_run_deliveries(limit=100):
    """Replay bounded groups of due requests with separate budgets for each transport."""

    now = timezone.now()
    admissions = list(ProtectedRunPreprocessing.objects.filter(
        Q(retry_after__isnull=True) | Q(retry_after__lte=now), lease_expires_at__lte=now,
    ).order_by("lease_expires_at", "pk").values_list("pk", flat=True)[:limit])
    for admission_id in admissions:
        recover_preprocessing(admission_id)
    count = 0
    for model, publish in (
        (ProtectedRunEnqueue, publish_protected_run_enqueue),
        (ProtectedRunStart, publish_protected_run_start),
    ):
        ids = list(model.objects.filter(
            next_attempt_at__lte=now,
        ).order_by("next_attempt_at", "pk").values_list("pk", flat=True)[:limit])
        count += sum(publish(intent_id) for intent_id in ids)
    return count
