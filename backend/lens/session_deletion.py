"""Delete conversation records in dependency order and clean storage after commit."""

import logging

from django.db import transaction
from rest_framework.exceptions import APIException

from lens.document_attachments import delete_session_document_attachments
from lens.models import (
    CredentialLease,
    ExecutionSnapshot,
    PluginInvocation,
    Run,
    RunDiagnostic,
    RunTenantReservation,
    Session,
    SessionCleanupOperation,
)

logger = logging.getLogger(__name__)


class SessionDeletionBlocked(APIException):
    """A node slot still needs the session's execution records."""

    status_code = 409
    default_detail = {
        "code": "SESSION_PENDING_EXECUTION",
        "detail": "The session has execution capacity that has not yet been released.",
    }


def has_reserved_session_runs(session_ids, *, lock=False):
    """Check session Runs and descendants, locking the tree before deletion."""

    pending = Run.objects.filter(session_id__in=session_ids)
    seen = set()
    while True:
        if lock:
            pending = pending.select_for_update(of=("self",))
        rows = list(pending.order_by("pk").values_list("pk", "uuid"))
        rows = [(pk, run_uuid) for pk, run_uuid in rows if pk not in seen]
        if not rows:
            return False
        seen.update(pk for pk, _ in rows)
        if RunTenantReservation.objects.filter(
            run_uuid__in=[run_uuid for _, run_uuid in rows], released_at__isnull=True
        ).exists():
            return True
        pending = Run.objects.filter(parent_run_id__in=[pk for pk, _ in rows]).exclude(pk__in=seen)


def _clean_session_storage(sessions):
    """Remove temporary documents and wake the durable remote cleanup outbox."""

    for session_uuid, user_id in sessions:
        try:
            delete_session_document_attachments(session_uuid, user_id=user_id)
        except Exception:
            logger.exception("Unable to purge temporary documents for Session %s", session_uuid)
    try:
        from lens.tasks import session_workspace_cleanup_task

        session_workspace_cleanup_task.delay()
    except Exception:
        logger.warning(
            "Session cleanup dispatch failed; durable operations remain pending",
            exc_info=True,
        )


@transaction.atomic
def delete_sessions(queryset):
    """Remove protected run dependents before sessions while retaining published shares."""

    sessions = list(queryset.select_for_update().only("pk", "uuid", "user_id", "tenant_id").order_by("uuid"))
    if not sessions:
        return
    session_ids = [session.pk for session in sessions]
    if has_reserved_session_runs(session_ids, lock=True):
        raise SessionDeletionBlocked
    runs = Run.objects.filter(session_id__in=session_ids)
    targets = set(runs.exclude(lensnode=None).values_list("session__uuid", "lensnode__uuid"))
    targets.update(runs.filter(execution__isnull=False).values_list("session__uuid", "execution__lensnode__uuid"))
    tenant_ids = {session.uuid: session.tenant_id for session in sessions}
    SessionCleanupOperation.objects.bulk_create(
        [
            SessionCleanupOperation(
                session_uuid=session_uuid, lensnode_uuid=node_uuid, tenant_uuid=tenant_ids[session_uuid],
            )
            for session_uuid, node_uuid in targets
        ],
        ignore_conflicts=True,
    )
    for session_uuid, tenant_uuid in tenant_ids.items():
        if tenant_uuid is not None:
            SessionCleanupOperation.objects.filter(session_uuid=session_uuid, tenant_uuid__isnull=True).update(
                tenant_uuid=tenant_uuid,
            )
    snapshots = ExecutionSnapshot.objects.filter(run__in=runs)
    CredentialLease.objects.filter(snapshot__in=snapshots).delete()
    PluginInvocation.objects.filter(snapshot__in=snapshots).delete()
    PluginInvocation.objects.filter(run__in=runs).delete()
    snapshots.delete()
    RunDiagnostic.objects.filter(run__in=runs).delete()
    runs.delete()
    Session.objects.filter(pk__in=session_ids).delete()
    cleanup = [(session.uuid, session.user_id) for session in sessions]
    transaction.on_commit(lambda: _clean_session_storage(cleanup))
