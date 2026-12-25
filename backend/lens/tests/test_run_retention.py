from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from lens.models import (
    Assistant,
    LensNode,
    Run,
    RunDiagnostic,
    RunDiagnosticEvidence,
    RunDispatchAttempt,
    RunTenantReservation,
    ScheduledTask,
    Session,
)
from lens.services import _finalize_delegated_children, create_execution_run
from lens.tasks import _reap_terminal_delegated_sessions, run_retention_task
from lens.tests.runtime_fixtures import runtime_node

User = get_user_model()


class RunRetentionTaskTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="retention-user")
        self.lensnode = runtime_node(
            name="Retention Node",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
        )
        self.assistant = Assistant.objects.create(
            name="Retention Assistant",
            slug="retention-assistant",
            lensnode=self.lensnode,
            selected_task="knowledge_qa",
            agent_model_ref="11111111-1111-1111-1111-111111111111",
            settings={"runtime_mode": "knowledge_qa"},
        )
        self.session = Session.objects.create(
            assistant=self.assistant,
            user=self.user,
        )
        self.run = create_execution_run(
            session=self.session,
            question="Old question",
            enqueue=False,
        )
        self.run.status = Run.Status.DONE
        self.run.outcome = Run.Outcome.COMPLETED
        self.run.finished_at = timezone.now() - timedelta(days=40)
        self.run.save(
            update_fields=[
                "status",
                "outcome",
                "finished_at",
                "updated_at",
            ]
        )
        self.evidence = RunDiagnosticEvidence.objects.create(
            run=self.run,
            payload={"answer": "old"},
        )
        self.diagnostic = RunDiagnostic.objects.create(
            run=self.run,
            evidence=self.evidence,
        )

    def test_retention_deletes_runs_with_protected_diagnostic_evidence(self):
        run_retention_task()

        self.assertFalse(Run.objects.filter(pk=self.run.pk).exists())
        self.assertFalse(
            RunDiagnostic.objects.filter(pk=self.diagnostic.pk).exists()
        )
        self.assertFalse(
            RunDiagnosticEvidence.objects.filter(pk=self.evidence.pk).exists()
        )
        record = ScheduledTask.objects.get(
            task_type=ScheduledTask.TaskType.RUN_RETENTION,
            target_type__isnull=True,
            target_id__isnull=True,
        )
        self.assertEqual(record.last_status, ScheduledTask.Status.SUCCESS)
        self.assertGreaterEqual(record.last_metrics.get("deleted", 0), 1)

    def test_unreleased_delegated_reservation_preserves_stop_evidence_until_release(self):
        child_session = Session.objects.create(assistant=self.assistant, user=self.user)
        child = create_execution_run(session=child_session, question="Delegated", enqueue=False)
        child.parent_run = self.run
        child.status = Run.Status.CANCELLED
        child.finished_at = self.run.finished_at
        child.save(update_fields=["parent_run", "status", "finished_at"])
        grandchild_session = Session.objects.create(assistant=self.assistant, user=self.user)
        grandchild = create_execution_run(session=grandchild_session, question="Nested", enqueue=False)
        grandchild.parent_run = child
        grandchild.status = Run.Status.CANCELLED
        grandchild.finished_at = self.run.finished_at
        grandchild.save(update_fields=["parent_run", "status", "finished_at"])
        attempt = RunDispatchAttempt.objects.create(run=grandchild, lensnode=self.lensnode, dispatch_id=uuid4())
        reservation = RunTenantReservation.objects.create(run_uuid=grandchild.uuid, lensnode=self.lensnode)

        _finalize_delegated_children(self.run)
        self.assertTrue(Run.objects.filter(pk=child.pk).exists())
        self.assertEqual(_reap_terminal_delegated_sessions(), 0)
        run_retention_task()
        self.assertTrue(Run.objects.filter(pk=self.run.pk).exists())
        self.assertTrue(Run.objects.filter(pk=child.pk, parent_run=self.run).exists())
        self.assertTrue(Run.objects.filter(pk=grandchild.pk, parent_run=child).exists())
        self.assertTrue(RunDispatchAttempt.objects.filter(pk=attempt.pk).exists())

        reservation.released_at = timezone.now()
        reservation.save(update_fields=["released_at"])
        run_retention_task()
        self.assertFalse(Run.objects.filter(pk=grandchild.pk).exists())
        self.assertFalse(Run.objects.filter(pk=child.pk).exists())
        self.assertFalse(Run.objects.filter(pk=self.run.pk).exists())
