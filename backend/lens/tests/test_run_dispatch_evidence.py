"""Exercise the durable Run dispatch and stop protocol."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest import skipUnless
from unittest.mock import AsyncMock, patch

from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import close_old_connections, connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from lens.consumers import LensNodeConsumer
from lens.execution import RunAdmissionSuperseded, _admit_queued_run, run_step
from lens.models import (
    Assistant,
    LensNode,
    Message,
    Run,
    RunDispatchAttempt,
    RunExecution,
    RunStopConfirmation,
    RunStep,
    RunTenantReservation,
    RunTraceEvent,
    Session,
)
from lens.runtime_capabilities import SNAPSHOT_KEY
from lens.tests.runtime_fixtures import runtime_contract, runtime_node
from lens.services import (
    acknowledge_run_admitted,
    append_lensnode_output,
    cancel_run_on_lensnode,
    claim_run_dispatch_delivery,
    record_run_dispatch_attempt,
    record_run_dispatch_stopped,
    record_run_stop_confirmation,
    retry_terminal_run_stops,
    run_live_cache_key,
)


class RunDispatchEvidenceTests(TransactionTestCase):
    def setUp(self):
        self.node = runtime_node(name="Evidence node")
        self.other_node = LensNode.objects.create(name="Other node")
        self.user = get_user_model().objects.create_user(username="evidence-user")
        self.assistant = Assistant.objects.create(
            name="Evidence", slug="evidence", lensnode=self.node
        )
        self.session = Session.objects.create(assistant=self.assistant, user=self.user)
        message = Message.objects.create(
            session=self.session, role=Message.Role.USER, content="Question", sequence=1
        )
        self.run = Run.objects.create(
            session=self.session,
            input_message=message,
            lensnode=self.node,
            status=Run.Status.RUNNING,
        )
        self.dispatch_id = uuid.uuid4()
        self.execution = RunExecution.objects.create(
            run=self.run,
            lensnode=self.node,
            task="general_chat",
            dispatch_id=self.dispatch_id,
            status=RunExecution.Status.DISPATCHED,
            runtime_snapshot={SNAPSHOT_KEY: runtime_contract(self.run)},
        )
        self.attempt = RunDispatchAttempt.objects.create(
            run=self.run,
            lensnode=self.node,
            dispatch_id=self.dispatch_id,
        )
        self.instance_id = uuid.uuid4().hex
        self.frame = {
            "type": "run_stopped",
            "run_uuid": str(self.run.uuid),
            "stop_confirmed_at": timezone.now().isoformat(),
            "executor_instance_id": self.instance_id,
            "started_executions": [
                {
                    "dispatch_id": str(self.dispatch_id),
                    "executor_instance_id": self.instance_id,
                }
            ],
        }

    def test_dispatch_stop_requires_exact_delivery_identity_and_terminal_run(self):
        workspace_id = str(uuid.uuid4())
        self.attempt.delivery_connection_id = "connection"
        self.attempt.delivery_workspace_id = workspace_id
        self.attempt.delivery_executor_instance_id = self.instance_id
        self.attempt.save(update_fields=[
            "delivery_connection_id", "delivery_workspace_id", "delivery_executor_instance_id"
        ])
        frame = {
            "dispatch_id": str(self.dispatch_id), "workspace_id": workspace_id,
            "executor_instance_id": self.instance_id, "stop_confirmed_at": timezone.now().isoformat(),
        }
        self.assertFalse(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, frame))
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
        for field, value in [("workspace_id", str(uuid.uuid4())), ("executor_instance_id", "other")]:
            self.assertFalse(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, {**frame, field: value}))
        self.assertTrue(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, frame))
        self.assertTrue(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, frame))
        self.attempt.refresh_from_db()
        self.assertIsNotNone(self.attempt.stopped_at)
        self.assertEqual(self.attempt.dispatch_stopped_at.isoformat(), frame["stop_confirmed_at"])

    @skipUnless(connection.vendor == "postgresql", "Row-lock concurrency requires PostgreSQL")
    def test_dispatch_stop_does_not_deadlock_with_delivery_claim(self):
        workspace_id = str(uuid.uuid4())
        self.node.connection_id = "current"
        self.node.auth_token_hash = "current-hash"
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(update_fields=["connection_id", "auth_token_hash", "enrollment_status"])
        self.assertTrue(claim_run_dispatch_delivery(
            self.run.uuid, self.dispatch_id, self.node.uuid, "current", "current-hash", self.instance_id, workspace_id,
        ))
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
        frame = {
            "dispatch_id": str(self.dispatch_id), "workspace_id": workspace_id,
            "executor_instance_id": self.instance_id, "stop_confirmed_at": timezone.now().isoformat(),
        }
        waiting_for_run = Event()

        def observe_query(execute, sql, params, many, context):
            if 'FROM "lens_run"' in sql and "FOR UPDATE" in sql:
                waiting_for_run.set()
            return execute(sql, params, many, context)

        def claim_again():
            close_old_connections()
            try:
                with connection.execute_wrapper(observe_query):
                    return claim_run_dispatch_delivery(
                        self.run.uuid, self.dispatch_id, self.node.uuid, "current", "current-hash",
                        self.instance_id, workspace_id,
                    )
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Run.objects.select_for_update().get(pk=self.run.pk)
                future = pool.submit(claim_again)
                self.assertTrue(waiting_for_run.wait(10), "delivery claim did not reach the Run lock")
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '3s'")
                self.assertTrue(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, frame))
            self.assertFalse(future.result(timeout=10))
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.dispatch_stopped_at.isoformat(), frame["stop_confirmed_at"])

    def test_conflicting_executor_is_recorded_without_advancing_current_dispatch(self):
        self.attempt.delivery_executor_instance_id = self.instance_id
        self.attempt.save(update_fields=["delivery_executor_instance_id"])
        conflicting_instance = uuid.uuid4().hex
        for _ in range(2):
            self.assertFalse(acknowledge_run_admitted(
                self.run.uuid, self.dispatch_id, self.node.uuid, conflicting_instance,
            ))
        self.attempt.refresh_from_db()
        self.execution.refresh_from_db()
        self.assertEqual(self.attempt.executor_instance_ids, [conflicting_instance])
        self.assertEqual(self.execution.status, RunExecution.Status.DISPATCHED)
        self.assertIsNone(self.execution.admitted_at)
        self.assertTrue(acknowledge_run_admitted(self.run.uuid, self.dispatch_id, self.node.uuid, self.instance_id))
        self.execution.refresh_from_db()
        self.assertEqual(self.execution.status, RunExecution.Status.RUNNING)

    def test_aggregate_stop_does_not_create_dispatch_stop_evidence(self):
        self.assertTrue(record_run_stop_confirmation(self.run.uuid, self.node.uuid, self.frame))
        self.attempt.refresh_from_db()
        self.assertIsNotNone(self.attempt.stopped_at)
        self.assertIsNone(self.attempt.dispatch_stopped_at)

    def test_cancel_sends_bound_dispatch_identities_to_each_node(self):
        workspace_id = str(uuid.uuid4())
        self.attempt.delivery_connection_id = "connection"
        self.attempt.delivery_workspace_id = workspace_id
        self.attempt.delivery_executor_instance_id = self.instance_id
        self.attempt.save(update_fields=[
            "delivery_connection_id", "delivery_workspace_id", "delivery_executor_instance_id"
        ])
        with patch("lens.services.get_channel_layer", return_value=object()), patch(
            "lens.services._publish_lensnode_message"
        ) as publish:
            cancel_run_on_lensnode(self.run)
        payload = publish.call_args.args[2]["payload"]
        self.assertEqual(payload["dispatch_stops"], [{
            "dispatch_id": str(self.dispatch_id), "workspace_id": workspace_id,
            "executor_instance_id": self.instance_id,
        }])

    def test_dispatch_stops_are_independent_across_workspaces_and_keep_reservation(self):
        first_workspace = str(uuid.uuid4())
        second_workspace = str(uuid.uuid4())
        self.attempt.delivery_connection_id = "first-connection"
        self.attempt.delivery_workspace_id = first_workspace
        self.attempt.delivery_executor_instance_id = self.instance_id
        self.attempt.save(update_fields=[
            "delivery_connection_id", "delivery_workspace_id", "delivery_executor_instance_id"
        ])
        second = RunDispatchAttempt.objects.create(
            run=self.run, lensnode=self.node, dispatch_id=uuid.uuid4(),
            delivery_connection_id="second-connection", delivery_workspace_id=second_workspace,
            delivery_executor_instance_id="second-executor",
        )
        reservation = RunTenantReservation.objects.create(run_uuid=self.run.uuid, lensnode=self.node)
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
        frame = {
            "dispatch_id": str(self.dispatch_id), "workspace_id": first_workspace,
            "executor_instance_id": self.instance_id, "stop_confirmed_at": timezone.now().isoformat(),
        }
        self.assertTrue(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, frame))
        second.refresh_from_db()
        reservation.refresh_from_db()
        self.assertIsNone(second.stopped_at)
        self.assertIsNone(reservation.released_at)

        second_frame = {
            **frame, "dispatch_id": str(second.dispatch_id), "workspace_id": second_workspace,
            "executor_instance_id": second.delivery_executor_instance_id,
        }
        self.assertTrue(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, second_frame))
        second.refresh_from_db()
        reservation.refresh_from_db()
        self.assertIsNotNone(second.stopped_at)
        self.assertIsNone(reservation.released_at)

    def test_late_unknown_executor_invalidates_dispatch_stop_evidence(self):
        workspace_id = str(uuid.uuid4())
        self.attempt.delivery_connection_id = "connection"
        self.attempt.delivery_workspace_id = workspace_id
        self.attempt.delivery_executor_instance_id = self.instance_id
        self.attempt.save(update_fields=[
            "delivery_connection_id", "delivery_workspace_id", "delivery_executor_instance_id"
        ])
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
        frame = {
            "dispatch_id": str(self.dispatch_id), "workspace_id": workspace_id,
            "executor_instance_id": self.instance_id, "stop_confirmed_at": timezone.now().isoformat(),
        }
        self.assertTrue(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, frame))
        late_instance = uuid.uuid4().hex
        self.assertFalse(acknowledge_run_admitted(self.run.uuid, self.dispatch_id, self.node.uuid, late_instance))
        self.attempt.refresh_from_db()
        self.assertIn(late_instance, self.attempt.executor_instance_ids)
        self.assertIsNone(self.attempt.stopped_at)
        self.assertIsNone(self.attempt.dispatch_stopped_at)
        self.assertFalse(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, frame))

    def test_late_bound_admission_does_not_invalidate_dispatch_stop(self):
        """A reordered admission from the bound executor cannot erase its stop."""

        workspace_id = str(uuid.uuid4())
        self.attempt.delivery_connection_id = "connection"
        self.attempt.delivery_workspace_id = workspace_id
        self.attempt.delivery_executor_instance_id = self.instance_id
        self.attempt.save(update_fields=[
            "delivery_connection_id", "delivery_workspace_id", "delivery_executor_instance_id"
        ])
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
        frame = {
            "dispatch_id": str(self.dispatch_id), "workspace_id": workspace_id,
            "executor_instance_id": self.instance_id, "stop_confirmed_at": timezone.now().isoformat(),
        }
        self.assertTrue(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, frame))
        self.assertFalse(acknowledge_run_admitted(self.run.uuid, self.dispatch_id, self.node.uuid, self.instance_id))
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.executor_instance_ids, [self.instance_id])
        self.assertEqual(self.attempt.dispatch_stopped_at.isoformat(), frame["stop_confirmed_at"])
        self.assertTrue(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, frame))

    def test_dispatch_stop_is_acknowledged_only_from_bound_workspace(self):
        workspace_id = str(uuid.uuid4())
        self.attempt.delivery_connection_id = "connection"
        self.attempt.delivery_workspace_id = workspace_id
        self.attempt.delivery_executor_instance_id = self.instance_id
        self.attempt.save(update_fields=[
            "delivery_connection_id", "delivery_workspace_id", "delivery_executor_instance_id"
        ])
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
        frame = {
            "type": "run_dispatch_stopped", "run_uuid": str(self.run.uuid),
            "dispatch_id": str(self.dispatch_id), "workspace_id": workspace_id,
            "executor_instance_id": self.instance_id, "stop_confirmed_at": timezone.now().isoformat(),
        }
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer._is_token_valid = AsyncMock(return_value=True)
        consumer.send_json = AsyncMock()
        consumer._workspace_id = str(uuid.uuid4())
        async_to_sync(consumer.receive_json)(frame)
        consumer.send_json.assert_not_awaited()
        consumer._workspace_id = workspace_id
        async_to_sync(consumer.receive_json)(frame)
        consumer.send_json.assert_awaited_once_with({
            "type": "run_dispatch_stopped_ack", "run_uuid": str(self.run.uuid),
            "dispatch_id": str(self.dispatch_id), "stop_confirmed_at": frame["stop_confirmed_at"],
        })

    def test_terminal_stop_retry_resends_bound_dispatch_identity(self):
        workspace_id = str(uuid.uuid4())
        self.attempt.delivery_connection_id = "connection"
        self.attempt.delivery_workspace_id = workspace_id
        self.attempt.delivery_executor_instance_id = self.instance_id
        self.attempt.save(update_fields=[
            "delivery_connection_id", "delivery_workspace_id", "delivery_executor_instance_id"
        ])
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
        with patch("lens.services.get_channel_layer", return_value=object()), patch(
            "lens.services._publish_lensnode_message"
        ) as publish:
            self.assertEqual(retry_terminal_run_stops(self.node.uuid), 1)
        payload = publish.call_args.args[2]["payload"]
        self.assertEqual(payload["dispatch_stops"], [{
            "dispatch_id": str(self.dispatch_id), "workspace_id": workspace_id,
            "executor_instance_id": self.instance_id,
        }])

    def test_aggregate_confirmation_does_not_prevent_dispatch_stop_retry(self):
        workspace_id = str(uuid.uuid4())
        self.attempt.delivery_connection_id = "connection"
        self.attempt.delivery_workspace_id = workspace_id
        self.attempt.delivery_executor_instance_id = self.instance_id
        self.attempt.save(update_fields=[
            "delivery_connection_id", "delivery_workspace_id", "delivery_executor_instance_id"
        ])
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
        self.assertTrue(record_run_stop_confirmation(
            self.run.uuid, self.node.uuid, {**self.frame, "workspace_id": workspace_id}
        ))
        with patch("lens.services.get_channel_layer", return_value=object()), patch(
            "lens.services._publish_lensnode_message"
        ) as publish:
            self.assertEqual(retry_terminal_run_stops(self.node.uuid), 1)
        self.assertEqual(publish.call_args.args[2]["payload"]["dispatch_stops"], [{
            "dispatch_id": str(self.dispatch_id), "workspace_id": workspace_id,
            "executor_instance_id": self.instance_id,
        }])
        self.assertTrue(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, {
            "dispatch_id": str(self.dispatch_id), "workspace_id": workspace_id,
            "executor_instance_id": self.instance_id, "stop_confirmed_at": timezone.now().isoformat(),
        }))
        with patch("lens.services.get_channel_layer", return_value=object()):
            self.assertEqual(retry_terminal_run_stops(self.node.uuid), 0)

    def test_admission_records_executor_identity_and_is_idempotent(self):
        for _ in range(2):
            self.assertTrue(
                acknowledge_run_admitted(
                    self.run.uuid, self.dispatch_id, self.node.uuid, self.instance_id
                )
            )
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.executor_instance_ids, [self.instance_id])

    def test_superseded_admission_does_not_replace_new_step_result(self):
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED)
        old_run, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)

        with self.assertRaises(RunAdmissionSuperseded):
            with run_step(old_run, RunStep.StepType.RETRIEVAL, 1) as old_step:
                Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED)
                new_run, admitted = _admit_queued_run(self.run)
                self.assertTrue(admitted)
                with run_step(new_run, RunStep.StepType.RETRIEVAL, 1) as new_step:
                    new_step.detail = {"result": "new"}
                old_step.detail = {"result": "old"}

        step = RunStep.objects.get(run=self.run, sequence=1)
        self.assertEqual(step.status, RunStep.Status.DONE)
        self.assertEqual(step.detail, {"result": "new"})

    def test_cancellation_is_not_overwritten_by_late_step_completion(self):
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED)
        run, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)

        with self.assertRaises(RunAdmissionSuperseded):
            with run_step(run, RunStep.StepType.RETRIEVAL, 1):
                Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
                RunStep.objects.filter(run=self.run, sequence=1).update(status=RunStep.Status.FAILED)

        self.assertEqual(RunStep.objects.get(run=self.run, sequence=1).status, RunStep.Status.FAILED)

    def test_dispatch_can_be_delivered_only_to_its_first_connection(self):
        self.node.connection_id = "old-connection"
        self.node.auth_token_hash = "current-hash"
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(
            update_fields=["connection_id", "auth_token_hash", "enrollment_status"]
        )
        args = (self.run.uuid, self.dispatch_id, self.node.uuid)
        self.assertTrue(
            claim_run_dispatch_delivery(*args, "old-connection", "current-hash")
        )
        self.assertTrue(
            claim_run_dispatch_delivery(*args, "old-connection", "current-hash")
        )
        LensNode.objects.filter(pk=self.node.pk).update(connection_id="new-connection")
        self.assertFalse(
            claim_run_dispatch_delivery(*args, "new-connection", "current-hash")
        )
        self.assertFalse(
            claim_run_dispatch_delivery(*args, "old-connection", "current-hash")
        )
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.delivery_connection_id, "old-connection")

    def test_delivery_records_receiving_executor_before_its_admission_ack(self):
        self.node.connection_id = "current"
        self.node.auth_token_hash = "current-hash"
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(
            update_fields=["connection_id", "auth_token_hash", "enrollment_status"]
        )
        args = (
            self.run.uuid,
            self.dispatch_id,
            self.node.uuid,
            "current",
            "current-hash",
        )
        self.assertTrue(
            claim_run_dispatch_delivery(*args, executor_instance_id=self.instance_id)
        )
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.delivery_executor_instance_id, self.instance_id)
        self.assertTrue(
            claim_run_dispatch_delivery(*args, executor_instance_id=self.instance_id)
        )
        self.assertFalse(
            claim_run_dispatch_delivery(*args, executor_instance_id=uuid.uuid4().hex)
        )

    def test_delivery_binds_workspace_and_rejects_a_different_identity(self):
        self.node.connection_id = "current"
        self.node.auth_token_hash = "current-hash"
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(update_fields=["connection_id", "auth_token_hash", "enrollment_status"])
        workspace_id = str(uuid.uuid4())
        args = (self.run.uuid, self.dispatch_id, self.node.uuid, "current", "current-hash", self.instance_id)

        self.assertTrue(claim_run_dispatch_delivery(*args, workspace_id=workspace_id))
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.delivery_workspace_id, workspace_id)
        self.assertTrue(claim_run_dispatch_delivery(*args, workspace_id=workspace_id))
        self.assertFalse(claim_run_dispatch_delivery(*args, workspace_id=str(uuid.uuid4())))
        self.assertFalse(claim_run_dispatch_delivery(*args, workspace_id=""))

    def test_stop_confirmation_must_match_the_bound_workspace(self):
        workspace_id = str(uuid.uuid4())
        self.attempt.delivery_executor_instance_id = self.instance_id
        self.attempt.delivery_workspace_id = workspace_id
        self.attempt.save(update_fields=["delivery_executor_instance_id", "delivery_workspace_id"])

        self.assertFalse(record_run_stop_confirmation(self.run.uuid, self.node.uuid, self.frame))
        self.assertFalse(record_run_stop_confirmation(
            self.run.uuid, self.node.uuid, {**self.frame, "workspace_id": str(uuid.uuid4())}
        ))
        self.attempt.refresh_from_db()
        self.assertIsNone(self.attempt.stopped_at)
        self.assertTrue(record_run_stop_confirmation(
            self.run.uuid, self.node.uuid, {**self.frame, "workspace_id": workspace_id}
        ))

    def test_one_workspace_cannot_confirm_a_delivery_to_another_workspace(self):
        first_workspace, second_workspace = str(uuid.uuid4()), str(uuid.uuid4())
        self.attempt.delivery_executor_instance_id = self.instance_id
        self.attempt.delivery_workspace_id = first_workspace
        self.attempt.save(update_fields=["delivery_executor_instance_id", "delivery_workspace_id"])
        other_id, other_instance = uuid.uuid4(), uuid.uuid4().hex
        other = RunDispatchAttempt.objects.create(
            run=self.run, lensnode=self.node, dispatch_id=other_id,
            delivery_executor_instance_id=other_instance, delivery_workspace_id=second_workspace,
        )
        frame = {
            **self.frame,
            "workspace_id": first_workspace,
            "started_executions": [
                *self.frame["started_executions"],
                {"dispatch_id": str(other_id), "executor_instance_id": other_instance},
            ],
        }

        self.assertFalse(record_run_stop_confirmation(self.run.uuid, self.node.uuid, frame))
        self.attempt.refresh_from_db()
        other.refresh_from_db()
        self.assertIsNone(self.attempt.stopped_at)
        self.assertIsNone(other.stopped_at)

    def test_stop_evidence_cannot_omit_unacknowledged_delivery(self):
        self.node.connection_id = "old-connection"
        self.node.auth_token_hash = "current-hash"
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(
            update_fields=["connection_id", "auth_token_hash", "enrollment_status"]
        )
        args = (self.run.uuid, self.dispatch_id, self.node.uuid)
        self.assertTrue(
            claim_run_dispatch_delivery(
                *args, "old-connection", "current-hash", self.instance_id
            )
        )
        other_id = uuid.uuid4()
        other_instance = uuid.uuid4().hex
        self.execution.dispatch_id = other_id
        self.execution.save(update_fields=["dispatch_id"])
        other = RunDispatchAttempt.objects.create(
            run=self.run, lensnode=self.node, dispatch_id=other_id
        )
        LensNode.objects.filter(pk=self.node.pk).update(connection_id="new-connection")
        self.assertTrue(
            claim_run_dispatch_delivery(
                self.run.uuid,
                other_id,
                self.node.uuid,
                "new-connection",
                "current-hash",
                other_instance,
            )
        )
        self.assertFalse(
            record_run_stop_confirmation(self.run.uuid, self.node.uuid, self.frame)
        )
        self.assertFalse(RunStopConfirmation.objects.exists())
        self.attempt.refresh_from_db()
        other.refresh_from_db()
        self.assertIsNone(self.attempt.stopped_at)
        self.assertIsNone(other.stopped_at)
        complete = {
            **self.frame,
            "started_executions": [
                *self.frame["started_executions"],
                {"dispatch_id": str(other_id), "executor_instance_id": other_instance},
            ],
        }
        self.assertTrue(record_run_stop_confirmation(self.run.uuid, self.node.uuid, complete))

    def test_stop_evidence_cannot_add_an_unrelated_executor_to_a_bound_delivery(self):
        self.node.connection_id = "current"
        self.node.auth_token_hash = "current-hash"
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(
            update_fields=["connection_id", "auth_token_hash", "enrollment_status"]
        )
        self.assertTrue(
            claim_run_dispatch_delivery(
                self.run.uuid,
                self.dispatch_id,
                self.node.uuid,
                "current",
                "current-hash",
                self.instance_id,
            )
        )
        wrong = uuid.uuid4().hex
        frame = {
            **self.frame,
            "started_executions": [
                *self.frame["started_executions"],
                {"dispatch_id": str(self.dispatch_id), "executor_instance_id": wrong},
            ],
        }
        self.assertFalse(
            record_run_stop_confirmation(self.run.uuid, self.node.uuid, frame)
        )
        self.assertFalse(RunStopConfirmation.objects.exists())

    def test_dispatch_delivery_rejects_cancellation_and_stale_identity(self):
        self.node.connection_id = "current"
        self.node.auth_token_hash = "current-hash"
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(
            update_fields=["connection_id", "auth_token_hash", "enrollment_status"]
        )
        args = (self.run.uuid, self.dispatch_id, self.node.uuid)
        self.assertFalse(claim_run_dispatch_delivery(*args, "stale", "current-hash"))
        self.assertFalse(claim_run_dispatch_delivery(*args, "current", "wrong-hash"))
        self.run.status = Run.Status.CANCELLED
        self.run.save(update_fields=["status"])
        self.assertFalse(claim_run_dispatch_delivery(*args, "current", "current-hash"))
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.delivery_connection_id, "")

    def test_dispatch_delivery_rejects_invalid_or_superseded_dispatch(self):
        self.node.connection_id = "current"
        self.node.auth_token_hash = "current-hash"
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(
            update_fields=["connection_id", "auth_token_hash", "enrollment_status"]
        )
        self.assertFalse(
            claim_run_dispatch_delivery(
                "invalid", self.dispatch_id, self.node.uuid, "current", "current-hash"
            )
        )
        self.execution.dispatch_id = uuid.uuid4()
        self.execution.save(update_fields=["dispatch_id"])
        self.assertFalse(
            claim_run_dispatch_delivery(
                self.run.uuid,
                self.dispatch_id,
                self.node.uuid,
                "current",
                "current-hash",
            )
        )
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.delivery_connection_id, "")

    def test_old_worker_can_insert_dispatch_without_connection_field(self):
        old_dispatch_id = uuid.uuid4()
        prepared_id = RunDispatchAttempt._meta.get_field(
            "dispatch_id"
        ).get_db_prep_value(old_dispatch_id, connection)
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO lens_rundispatchattempt "
                "(run_id, lensnode_id, dispatch_id, executor_instance_ids, dispatched_at) "
                "VALUES (%s, %s, %s, %s, %s)",
                [self.run.pk, self.node.pk, prepared_id, "[]", timezone.now()],
            )
        old_attempt = RunDispatchAttempt.objects.get(dispatch_id=old_dispatch_id)
        self.assertEqual(old_attempt.delivery_connection_id, "")
        self.assertEqual(old_attempt.delivery_workspace_id, "")

    def test_stop_confirmation_is_persisted_idempotently_even_after_cancellation(self):
        self.run.status = Run.Status.CANCELLED
        self.run.save(update_fields=["status"])
        for _ in range(2):
            self.assertTrue(
                record_run_stop_confirmation(self.run.uuid, self.node.uuid, self.frame)
            )
        confirmation = RunStopConfirmation.objects.get(run=self.run, lensnode=self.node)
        self.attempt.refresh_from_db()
        self.assertEqual(
            confirmation.started_executions, self.frame["started_executions"]
        )
        self.assertIsNotNone(self.attempt.stopped_at)

    def test_wrong_node_unknown_dispatch_or_malformed_stop_is_rejected(self):
        self.assertFalse(
            record_run_stop_confirmation(
                self.run.uuid, self.other_node.uuid, self.frame
            )
        )
        unknown = {
            **self.frame,
            "started_executions": [
                {
                    "dispatch_id": str(uuid.uuid4()),
                    "executor_instance_id": self.instance_id,
                }
            ],
        }
        self.assertFalse(
            record_run_stop_confirmation(self.run.uuid, self.node.uuid, unknown)
        )
        self.assertFalse(
            record_run_stop_confirmation(
                self.run.uuid,
                self.node.uuid,
                {**self.frame, "stop_confirmed_at": "invalid"},
            )
        )
        self.assertFalse(RunStopConfirmation.objects.exists())

    def test_duplicate_with_different_confirmation_is_rejected(self):
        self.assertTrue(
            record_run_stop_confirmation(self.run.uuid, self.node.uuid, self.frame)
        )
        changed = {**self.frame, "stop_confirmed_at": timezone.now().isoformat()}
        self.assertFalse(
            record_run_stop_confirmation(self.run.uuid, self.node.uuid, changed)
        )

    def test_stop_fence_blocks_later_control_plane_dispatch(self):
        self.assertTrue(
            record_run_stop_confirmation(self.run.uuid, self.node.uuid, self.frame)
        )
        self.assertFalse(
            record_run_dispatch_attempt(self.run.uuid, uuid.uuid4(), self.node.uuid)
        )
        self.assertEqual(self.run.dispatch_attempts.count(), 1)

    def test_terminal_run_cannot_create_another_dispatch_attempt(self):
        self.run.status = Run.Status.CANCELLED
        self.run.save(update_fields=["status"])
        self.assertFalse(
            record_run_dispatch_attempt(self.run.uuid, uuid.uuid4(), self.node.uuid)
        )

    def test_stale_delivery_cannot_create_another_dispatch_attempt(self):
        self.assertFalse(
            record_run_dispatch_attempt(self.run.uuid, uuid.uuid4(), self.node.uuid)
        )

    def test_requeued_run_rejects_late_dispatch_recording(self):
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED)
        dispatch_id = uuid.uuid4()
        RunExecution.objects.filter(run=self.run).update(dispatch_id=dispatch_id)

        self.assertFalse(record_run_dispatch_attempt(self.run.uuid, dispatch_id, self.node.uuid))
        self.assertFalse(RunDispatchAttempt.objects.filter(dispatch_id=dispatch_id).exists())

    def test_old_admission_cannot_record_dispatch_after_readmission(self):
        old_admission = uuid.uuid4()
        Run.objects.filter(pk=self.run.pk).update(admission_id=uuid.uuid4())
        dispatch_id = uuid.uuid4()
        RunExecution.objects.filter(run=self.run).update(dispatch_id=dispatch_id)

        self.assertFalse(record_run_dispatch_attempt(
            self.run.uuid, dispatch_id, self.node.uuid, expected_admission_id=old_admission
        ))
        self.assertFalse(RunDispatchAttempt.objects.filter(dispatch_id=dispatch_id).exists())

    def test_cancellation_requests_a_stop_confirmation(self):
        with patch("lens.services.get_channel_layer", return_value=object()), patch(
            "lens.services._publish_lensnode_message"
        ) as publish:
            cancel_run_on_lensnode(self.run)
        self.assertTrue(publish.call_args.args[2]["payload"]["confirm_stopped"])

    def test_legacy_run_cancellation_does_not_request_unverifiable_confirmation(self):
        self.attempt.delete()
        with patch("lens.services.get_channel_layer", return_value=object()), patch(
            "lens.services._publish_lensnode_message"
        ) as publish:
            cancel_run_on_lensnode(self.run)
        self.assertNotIn("confirm_stopped", publish.call_args.args[2]["payload"])

    def test_cancellation_reaches_previous_node_after_rebinding(self):
        self.run.lensnode = self.other_node
        self.run.save(update_fields=["lensnode"])
        with patch("lens.services.get_channel_layer", return_value=object()), patch(
            "lens.services._publish_lensnode_message"
        ) as publish:
            cancel_run_on_lensnode(self.run)
        commands = {
            call.args[1]: call.args[2]["payload"] for call in publish.call_args_list
        }
        self.assertEqual(set(commands), {self.node.uuid, self.other_node.uuid})
        self.assertTrue(commands[self.node.uuid]["confirm_stopped"])
        self.assertNotIn("confirm_stopped", commands[self.other_node.uuid])

    def test_cancellation_reaches_previous_node_if_binding_was_cleared(self):
        self.run.lensnode = None
        self.run.save(update_fields=["lensnode"])
        with patch("lens.services.get_channel_layer", return_value=object()), patch(
            "lens.services._publish_lensnode_message"
        ) as publish:
            cancel_run_on_lensnode(self.run)
        self.assertEqual(publish.call_args.args[1], self.node.uuid)

    def test_reconnect_retries_unconfirmed_cancel_without_repeating_confirmed_runs(
        self,
    ):
        self.run.status = Run.Status.CANCELLED
        self.run.save(update_fields=["status"])
        with patch("lens.services.get_channel_layer", return_value=object()), patch(
            "lens.services._publish_lensnode_message"
        ) as publish:
            self.assertEqual(retry_terminal_run_stops(self.other_node.uuid), 0)
            self.assertEqual(retry_terminal_run_stops(self.node.uuid), 1)
            self.assertEqual(
                publish.call_args.args[2]["payload"]["run_uuid"], str(self.run.uuid)
            )
            self.assertTrue(
                record_run_stop_confirmation(self.run.uuid, self.node.uuid, self.frame)
            )
            self.assertEqual(retry_terminal_run_stops(self.node.uuid), 0)

    def test_reconnect_retries_stop_for_control_plane_expiration_only(self):
        cases = [
            (Run.Status.FAILED, "LENS_RUN_TIMEOUT", 1),
            (Run.Status.FAILED, "LENSNODE_RESUME_EXPIRED", 1),
            (Run.Status.FAILED, "LENSNODE_DISCONNECTED", 1),
            (Run.Status.FAILED, "LENS_RUN_FAILED", 0),
            (Run.Status.DONE, "LENS_RUN_TIMEOUT", 0),
            (Run.Status.RUNNING, "LENS_RUN_TIMEOUT", 0),
        ]
        with patch("lens.services.get_channel_layer", return_value=object()), patch(
            "lens.services._publish_lensnode_message"
        ) as publish:
            for run_status, error, expected in cases:
                with self.subTest(status=run_status, error=error):
                    Run.objects.filter(pk=self.run.pk).update(
                        status=run_status, error=error
                    )
                    publish.reset_mock()
                    self.assertEqual(retry_terminal_run_stops(self.node.uuid), expected)
                    self.assertEqual(publish.call_count, expected)
                    if expected:
                        self.assertTrue(
                            publish.call_args.args[2]["payload"]["confirm_stopped"]
                        )

    def test_reconnect_retries_completed_reservation_only_on_its_node(self):
        workspace_id = str(uuid.uuid4())
        self.attempt.delivery_connection_id = "connection"
        self.attempt.delivery_workspace_id = workspace_id
        self.attempt.delivery_executor_instance_id = self.instance_id
        self.attempt.save(update_fields=[
            "delivery_connection_id", "delivery_workspace_id", "delivery_executor_instance_id"
        ])
        reservation = RunTenantReservation.objects.create(run_uuid=self.run.uuid, lensnode=self.node)
        with patch("lens.services.get_channel_layer", return_value=object()), patch(
            "lens.services._publish_lensnode_message"
        ) as publish:
            for run_status in [Run.Status.DONE, Run.Status.FAILED]:
                with self.subTest(status=run_status):
                    Run.objects.filter(pk=self.run.pk).update(status=run_status, error="LENS_RUN_FAILED")
                    publish.reset_mock()
                    self.assertEqual(retry_terminal_run_stops(self.other_node.uuid), 0)
                    self.assertEqual(retry_terminal_run_stops(self.node.uuid), 1)
                    self.assertEqual(publish.call_args.args[2]["payload"]["dispatch_stops"], [{
                        "dispatch_id": str(self.dispatch_id), "workspace_id": workspace_id,
                        "executor_instance_id": self.instance_id,
                    }])
            Run.objects.filter(pk=self.run.pk).update(status=Run.Status.AWAITING_USER_INPUT)
            self.assertEqual(retry_terminal_run_stops(self.node.uuid), 0)
            reservation.released_at = timezone.now()
            reservation.save(update_fields=["released_at"])
            Run.objects.filter(pk=self.run.pk).update(status=Run.Status.DONE)
            self.assertEqual(retry_terminal_run_stops(self.node.uuid), 0)

    def test_reconnect_retry_rotates_past_an_unconfirmed_run(self):
        other_message = Message.objects.create(
            session=self.session,
            role=Message.Role.USER,
            content="Another",
            sequence=2,
        )
        other_run = Run.objects.create(
            session=self.session,
            input_message=other_message,
            lensnode=self.node,
            status=Run.Status.CANCELLED,
        )
        RunDispatchAttempt.objects.create(
            run=other_run, lensnode=self.node, dispatch_id=uuid.uuid4()
        )
        self.run.status = Run.Status.CANCELLED
        self.run.save(update_fields=["status"])
        with patch("lens.services.get_channel_layer", return_value=object()), patch(
            "lens.services._publish_lensnode_message"
        ) as publish:
            self.assertEqual(retry_terminal_run_stops(self.node.uuid, limit=1), 1)
            self.assertEqual(retry_terminal_run_stops(self.node.uuid, limit=1), 1)
            delivered = [
                call.args[2]["payload"]["run_uuid"] for call in publish.call_args_list
            ]
        self.assertEqual(set(delivered), {str(self.run.uuid), str(other_run.uuid)})

    def test_stop_cannot_omit_an_admitted_older_dispatch(self):
        older = RunDispatchAttempt.objects.create(
            run=self.run, lensnode=self.node, dispatch_id=uuid.uuid4()
        )
        older.executor_instance_ids = [uuid.uuid4().hex]
        older.save(update_fields=["executor_instance_ids"])
        self.assertFalse(
            record_run_stop_confirmation(self.run.uuid, self.node.uuid, self.frame)
        )
        self.attempt.refresh_from_db()
        self.assertIsNone(self.attempt.stopped_at)

    def test_late_unknown_executor_invalidates_stopped_attempt(self):
        self.assertTrue(
            record_run_stop_confirmation(self.run.uuid, self.node.uuid, self.frame)
        )
        late_instance = uuid.uuid4().hex
        self.assertFalse(
            acknowledge_run_admitted(
                self.run.uuid, self.dispatch_id, self.node.uuid, late_instance
            )
        )
        self.attempt.refresh_from_db()
        self.assertIn(late_instance, self.attempt.executor_instance_ids)
        self.assertIsNone(self.attempt.stopped_at)

    def test_reconnect_retries_cancellation_when_stop_evidence_was_invalidated(self):
        self.run.status = Run.Status.CANCELLED
        self.run.save(update_fields=["status"])
        self.assertTrue(
            record_run_stop_confirmation(self.run.uuid, self.node.uuid, self.frame)
        )
        self.assertFalse(
            acknowledge_run_admitted(
                self.run.uuid, self.dispatch_id, self.node.uuid, uuid.uuid4().hex
            )
        )
        with patch("lens.services.get_channel_layer", return_value=object()), patch(
            "lens.services._publish_lensnode_message"
        ) as publish:
            self.assertEqual(retry_terminal_run_stops(self.node.uuid), 1)
        self.assertEqual(
            publish.call_args.args[2]["payload"]["run_uuid"], str(self.run.uuid)
        )

    def test_late_admission_records_old_attempt_without_changing_current_state(self):
        self.execution.dispatch_id = uuid.uuid4()
        self.execution.save(update_fields=["dispatch_id"])
        self.assertFalse(
            acknowledge_run_admitted(
                self.run.uuid, self.dispatch_id, self.node.uuid, self.instance_id
            )
        )
        self.attempt.refresh_from_db()
        self.execution.refresh_from_db()
        self.assertEqual(self.attempt.executor_instance_ids, [self.instance_id])
        self.assertEqual(self.execution.status, RunExecution.Status.DISPATCHED)

    def test_original_node_can_report_stop_after_run_is_rebound(self):
        self.run.lensnode = self.other_node
        self.run.save(update_fields=["lensnode"])
        self.assertTrue(
            record_run_stop_confirmation(self.run.uuid, self.node.uuid, self.frame)
        )
        self.assertTrue(
            RunStopConfirmation.objects.filter(
                run=self.run, lensnode=self.node
            ).exists()
        )

    def test_original_node_can_report_late_admission_after_run_is_rebound(self):
        self.run.lensnode = self.other_node
        self.run.save(update_fields=["lensnode"])
        self.assertFalse(
            acknowledge_run_admitted(
                self.run.uuid, self.dispatch_id, self.node.uuid, self.instance_id
            )
        )
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.executor_instance_ids, [self.instance_id])

    def test_consumer_acknowledges_only_persisted_confirmation(self):
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer.send_json = AsyncMock()
        consumer._is_token_valid = AsyncMock(return_value=True)
        async_to_sync(consumer.receive_json)(self.frame)
        consumer.send_json.assert_awaited_once_with(
            {
                "type": "run_stopped_ack",
                "run_uuid": str(self.run.uuid),
                "stop_confirmed_at": self.frame["stop_confirmed_at"],
            }
        )
        self.assertTrue(RunStopConfirmation.objects.filter(run=self.run).exists())

    def test_consumer_rejects_stop_after_node_token_revocation(self):
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer._is_token_valid = AsyncMock(return_value=False)
        consumer.send_json = AsyncMock()
        consumer.close = AsyncMock()
        async_to_sync(consumer.receive_json)(self.frame)
        consumer.close.assert_awaited_once_with(code=4401)
        consumer.send_json.assert_not_awaited()
        self.assertFalse(RunStopConfirmation.objects.exists())

    def test_consumer_rejects_a_stop_from_a_different_workspace_connection(self):
        workspace_id = str(uuid.uuid4())
        self.attempt.delivery_workspace_id = workspace_id
        self.attempt.save(update_fields=["delivery_workspace_id"])
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer._workspace_id = str(uuid.uuid4())
        consumer._is_token_valid = AsyncMock(return_value=True)
        consumer.send_json = AsyncMock()

        async_to_sync(consumer.receive_json)({**self.frame, "workspace_id": workspace_id})

        consumer.send_json.assert_not_awaited()
        self.attempt.refresh_from_db()
        self.assertIsNone(self.attempt.stopped_at)
        self.assertFalse(RunStopConfirmation.objects.exists())

    def test_old_terminal_frame_cannot_finish_a_new_dispatch(self):
        new_dispatch_id = uuid.uuid4()
        self.execution.dispatch_id = new_dispatch_id
        self.execution.save(update_fields=["dispatch_id"])
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer.send_json = AsyncMock()

        async_to_sync(consumer._handle_run_done)(
            {
                "run_uuid": str(self.run.uuid),
                "dispatch_id": str(self.dispatch_id),
                "status": Run.Status.DONE,
            }
        )

        self.run.refresh_from_db()
        self.execution.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.RUNNING)
        self.assertEqual(self.execution.dispatch_id, new_dispatch_id)
        consumer.send_json.assert_awaited_once_with(
            {
                "type": "run_done_ack",
                "run_uuid": str(self.run.uuid),
                "dispatch_id": str(self.dispatch_id),
                "discard_only": True,
            }
        )

    def test_terminal_frame_from_other_node_cannot_finish_current_dispatch(self):
        consumer = LensNodeConsumer()
        consumer.lensnode = self.other_node
        consumer.send_json = AsyncMock()

        async_to_sync(consumer._handle_run_done)(
            {
                "run_uuid": str(self.run.uuid),
                "dispatch_id": str(self.dispatch_id),
                "status": Run.Status.DONE,
            }
        )

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.RUNNING)
        consumer.send_json.assert_awaited_once_with(
            {
                "type": "run_done_ack",
                "run_uuid": str(self.run.uuid),
                "dispatch_id": str(self.dispatch_id),
                "discard_only": True,
            }
        )

    def test_current_dispatch_terminal_frame_finishes_and_is_acknowledged(self):
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer.send_json = AsyncMock()

        async_to_sync(consumer._handle_run_done)(
            {
                "run_uuid": str(self.run.uuid),
                "dispatch_id": str(self.dispatch_id),
                "status": Run.Status.DONE,
            }
        )

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.DONE)
        consumer.send_json.assert_awaited_once_with(
            {"type": "run_done_ack", "run_uuid": str(self.run.uuid), "dispatch_id": str(self.dispatch_id)}
        )

    def test_queued_run_rejects_old_dispatch_terminal_frame(self):
        self.run.status = Run.Status.QUEUED
        self.run.save(update_fields=["status"])
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer.send_json = AsyncMock()

        async_to_sync(consumer._handle_run_done)(
            {
                "run_uuid": str(self.run.uuid),
                "dispatch_id": str(self.dispatch_id),
                "status": Run.Status.DONE,
            }
        )

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.QUEUED)
        self.assertTrue(consumer.send_json.await_args.args[0]["discard_only"])

    def test_old_dispatch_cannot_change_current_output_or_steps(self):
        output = Message.objects.create(
            session=self.session, role=Message.Role.ASSISTANT, content="new answer", sequence=2
        )
        self.run.output_message = output
        self.run.save(update_fields=["output_message"])
        self.execution.dispatch_id = uuid.uuid4()
        self.execution.save(update_fields=["dispatch_id"])
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        frame = {"run_uuid": str(self.run.uuid), "dispatch_id": str(self.dispatch_id)}

        async_to_sync(consumer._handle_run_output)({**frame, "final_content": "old answer"})
        async_to_sync(consumer._handle_run_event)(
            {**frame, "step_type": "retrieval", "status": "running", "detail": {"message": "old"}}
        )

        output.refresh_from_db()
        self.execution.refresh_from_db()
        self.assertEqual(output.content, "new answer")
        self.assertEqual(self.execution.status, RunExecution.Status.DISPATCHED)
        self.assertFalse(RunStep.objects.filter(run=self.run).exists())

    def test_current_dispatch_can_change_output_and_steps(self):
        output = Message.objects.create(
            session=self.session, role=Message.Role.ASSISTANT, content="", sequence=2
        )
        self.run.output_message = output
        self.run.save(update_fields=["output_message"])
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        frame = {"run_uuid": str(self.run.uuid), "dispatch_id": str(self.dispatch_id)}

        async_to_sync(consumer._handle_run_event)(
            {**frame, "step_type": "retrieval", "status": "running", "detail": {"message": "current"}}
        )
        async_to_sync(consumer._handle_run_output)({**frame, "content_delta": "answer"})

        output.refresh_from_db()
        self.execution.refresh_from_db()
        self.assertEqual(output.content, "answer")
        self.assertEqual(self.execution.status, RunExecution.Status.RUNNING)
        self.assertTrue(RunStep.objects.filter(run=self.run).exists())

    def test_rolled_back_output_does_not_enter_live_cache(self):
        output = Message.objects.create(
            session=self.session, role=Message.Role.ASSISTANT, content="answer", sequence=2
        )
        self.run.output_message = output
        self.run.save(update_fields=["output_message"])
        key = run_live_cache_key(str(self.run.uuid))
        cache.delete(key)
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                append_lensnode_output(
                    self.run.uuid,
                    content_delta=" uncommitted",
                    expected_dispatch_id=self.dispatch_id,
                    expected_lensnode_uuid=self.node.uuid,
                )
                raise RuntimeError("rollback")
        output.refresh_from_db()
        self.assertEqual(output.content, "answer")
        self.assertIsNone(cache.get(key))

    def test_output_cache_drops_callback_when_dispatch_changes_before_commit(self):
        output = Message.objects.create(
            session=self.session, role=Message.Role.ASSISTANT, content="answer", sequence=2
        )
        self.run.output_message = output
        self.run.save(update_fields=["output_message"])
        key = run_live_cache_key(str(self.run.uuid))
        cache.delete(key)
        with transaction.atomic():
            append_lensnode_output(
                self.run.uuid,
                content_delta=" old",
                expected_dispatch_id=self.dispatch_id,
                expected_lensnode_uuid=self.node.uuid,
            )
            RunExecution.objects.filter(pk=self.execution.pk).update(dispatch_id=uuid.uuid4())
        self.assertIsNone(cache.get(key))

    def test_wrong_node_or_queued_dispatch_cannot_change_output_or_steps(self):
        output = Message.objects.create(
            session=self.session, role=Message.Role.ASSISTANT, content="answer", sequence=2
        )
        self.run.output_message = output
        self.run.save(update_fields=["output_message"])
        consumer = LensNodeConsumer()
        consumer.lensnode = self.other_node
        frame = {"run_uuid": str(self.run.uuid), "dispatch_id": str(self.dispatch_id)}
        async_to_sync(consumer._handle_run_output)({**frame, "final_content": "wrong node"})
        async_to_sync(consumer._handle_run_event)({**frame, "status": "running"})
        consumer.lensnode = self.node
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED)
        async_to_sync(consumer._handle_run_output)({**frame, "final_content": "old queue"})
        async_to_sync(consumer._handle_run_event)({**frame, "status": "running"})
        output.refresh_from_db()
        self.assertEqual(output.content, "answer")
        self.assertFalse(RunStep.objects.filter(run=self.run).exists())

    def test_invalid_dispatch_frame_is_rejected(self):
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer.send_json = AsyncMock()
        frame = {"run_uuid": str(self.run.uuid), "dispatch_id": "invalid"}
        async_to_sync(consumer._handle_run_output)({**frame, "content_delta": "ignored"})
        async_to_sync(consumer._handle_run_event)({**frame, "status": "running"})
        self.assertEqual(consumer.send_json.await_count, 2)
        self.assertFalse(RunStep.objects.filter(run=self.run).exists())

    def test_old_dispatch_trace_is_discarded_and_acknowledged_separately(self):
        self.execution.dispatch_id = uuid.uuid4()
        self.execution.save(update_fields=["dispatch_id"])
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer.send_json = AsyncMock()
        event = {
            "event_id": str(uuid.uuid4()),
            "sequence": 1,
            "attempt": 1,
            "event_type": "run.started",
            "timestamp": timezone.now().isoformat(),
            "payload": {},
        }
        async_to_sync(consumer._handle_run_trace_events)(
            {"run_uuid": str(self.run.uuid), "dispatch_id": str(self.dispatch_id), "events": [event]}
        )
        self.assertFalse(RunTraceEvent.objects.filter(run=self.run).exists())
        consumer.send_json.assert_awaited_once_with({
            "type": "run_trace_events_ack", "run_uuid": str(self.run.uuid),
            "dispatch_id": str(self.dispatch_id), "last_sequence": 1,
            "inserted_count": 0, "duplicate_count": 0, "discard_only": True,
        })

    def test_current_dispatch_trace_is_persisted_and_acknowledged(self):
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer.send_json = AsyncMock()
        event = {
            "event_id": str(uuid.uuid4()), "sequence": 1, "attempt": 1,
            "event_type": "run.started", "timestamp": timezone.now().isoformat(), "payload": {},
        }
        async_to_sync(consumer._handle_run_trace_events)(
            {"run_uuid": str(self.run.uuid), "dispatch_id": str(self.dispatch_id), "events": [event]}
        )
        self.assertEqual(RunTraceEvent.objects.filter(run=self.run).count(), 1)
        self.assertEqual(consumer.send_json.await_args.args[0]["dispatch_id"], str(self.dispatch_id))

    def test_recovery_trace_continues_after_persisted_cursor(self):
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer.send_json = AsyncMock()
        def frame(dispatch_id, sequence):
            return {
                "run_uuid": str(self.run.uuid), "dispatch_id": str(dispatch_id), "events": [{
                    "event_id": str(uuid.uuid4()), "sequence": sequence, "attempt": 1,
                    "event_type": "run.started", "timestamp": timezone.now().isoformat(), "payload": {},
                }],
            }
        async_to_sync(consumer._handle_run_trace_events)(frame(self.dispatch_id, 1))
        next_dispatch = uuid.uuid4()
        self.execution.dispatch_id = next_dispatch
        self.execution.save(update_fields=["dispatch_id"])
        async_to_sync(consumer._handle_run_trace_events)(frame(self.dispatch_id, 2))
        async_to_sync(consumer._handle_run_trace_events)(frame(next_dispatch, 2))
        self.assertEqual(
            list(RunTraceEvent.objects.filter(run=self.run).values_list("sequence", flat=True)), [1, 2]
        )
        self.assertTrue(consumer.send_json.await_args_list[1].args[0]["discard_only"])
        self.assertEqual(consumer.send_json.await_args_list[2].args[0]["inserted_count"], 1)

    def test_busy_resume_is_acknowledged_without_cleaning_active_checkpoint(self):
        self.run.resume_by = timezone.now() + timezone.timedelta(minutes=2)
        self.run.save(update_fields=["resume_by"])
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer.send_json = AsyncMock()
        with patch("lens.tasks.retry_awaiting_run_resume.apply_async"):
            async_to_sync(consumer._handle_run_done)(
                {
                    "run_uuid": str(self.run.uuid),
                    "dispatch_id": str(self.dispatch_id),
                    "status": Run.Status.FAILED,
                    "error": "LENSNODE_BUSY",
                }
            )
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.RUNNING)
        consumer.send_json.assert_awaited_once_with({
            "type": "run_done_ack",
            "run_uuid": str(self.run.uuid),
            "dispatch_id": str(self.dispatch_id),
            "discard_only": True,
        })
