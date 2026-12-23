"""Exercise the protected Run route against legacy sockets and concurrent claims."""

import hashlib
import hmac
import json
import multiprocessing
import os
import uuid
from asyncio import wait_for
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest import skipUnless
from unittest.mock import AsyncMock, patch

from asgiref.sync import async_to_sync
from channels.db import database_sync_to_async
from channels.layers import InMemoryChannelLayer
from django.contrib.auth import get_user_model
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from accounts.models import AgentToken, Tenant
from lens.consumers import LensNodeConsumer
from lens.execution import (
    RunAdmissionSuperseded,
    _admit_queued_run,
    _build_execution_graph,
    _lensnode_dispatch,
    _mark_run_failed,
)
from lens.lensnode_auth import hash_lensnode_token, issue_lensnode_token
from lens.models import (
    Assistant,
    LensNode,
    Message,
    ProtectedRunEnqueue,
    ProtectedRunPreprocessing,
    ProtectedRunStart,
    Run,
    RunDispatchAttempt,
    RunExecution,
    RunStep,
    RunTenantReservation,
    Session,
)
from lens.protected_run_delivery import recover_preprocessing, renew_preprocessing_lease, schedule_protected_run_start
from lens.runtime_capabilities import SNAPSHOT_KEY
from lens.services import (
    LensNodeDispatchError,
    acknowledge_run_admitted,
    claim_protected_run_start,
    create_delegated_run,
    dispatch_run_to_lensnode,
    lensnode_group_name,
    mark_active_runs_awaiting_resume,
    protected_run_start_group_name,
    record_run_dispatch_stopped,
    resume_awaiting_run,
)
from lens.tasks import (
    ANSWER_RUN_DOCUMENT_COUNT_HEADER,
    dispatch_pending_protected_runs,
    enqueue_answer_run_task,
    execute_answer_run,
    execute_answer_run_v2,
    lensnode_cleanup_task,
)
from lens.tests.runtime_fixtures import runtime_contract, runtime_node


class ProtectedRunDeliveryTests(TransactionTestCase):
    def setUp(self):
        self.token = "slv2." + uuid.uuid4().hex
        self.executor = uuid.uuid4().hex
        self.workspace = str(uuid.uuid4())
        self.nonce = str(uuid.uuid4())
        self.node = runtime_node(
            name="Protected node", enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            auth_token_hash=hash_lensnode_token(self.token), connection_id="current",
        )
        user = get_user_model().objects.create_user(username="protected-user")
        assistant = Assistant.objects.create(name="Protected", slug="protected", lensnode=self.node, owner_user=user)
        session = Session.objects.create(assistant=assistant, user=user)
        message = Message.objects.create(session=session, role=Message.Role.USER, content="Question", sequence=1)
        self.run = Run.objects.create(
            session=session, input_message=message, lensnode=self.node,
            status=Run.Status.RUNNING, admission_id=uuid.uuid4(),
        )
        self.execution = RunExecution.objects.create(
            run=self.run, lensnode=self.node, task="general_chat", dispatch_id=uuid.uuid4(),
            runtime_snapshot={SNAPSHOT_KEY: runtime_contract(self.run)},
        )
        self.attempt = RunDispatchAttempt.objects.create(
            run=self.run, lensnode=self.node, dispatch_id=self.execution.dispatch_id,
            protected_admission_id=self.run.admission_id,
        )
        self.payload = {
            "type": "run_start_v2", "run_uuid": str(self.run.uuid), "dispatch_id": str(self.execution.dispatch_id),
            "admission_id": str(self.run.admission_id), SNAPSHOT_KEY: runtime_contract(self.run),
        }

    def claim(self, payload=None, channel="current", executor=None, workspace=None):
        return claim_protected_run_start(
            payload or self.payload, self.node.uuid, channel, self.token,
            executor or self.executor, workspace or self.workspace, self.nonce,
        )

    def commit_and_crash(self, operation):
        """Exit the real producer process after commit, before its publish callbacks."""

        def run_then_exit():
            with transaction.atomic():
                transaction.on_commit(lambda: os._exit(17))
                if not operation():
                    os._exit(18)

        connection.close()
        process = multiprocessing.get_context("fork").Process(target=run_then_exit)
        process.start()
        try:
            process.join(10)
            self.assertEqual(process.exitcode, 17)
        finally:
            if process.is_alive():
                process.kill()
                process.join(5)

    def queue_for_preprocessing(self, expected_document_count=0, tenant=None):
        """Stage a real protected delivery without a broker consumer."""

        self.attempt.delete()
        LensNode.objects.filter(pk=self.node.pk).update(
            status=LensNode.Status.ONLINE, tenant_concurrency_limit=1, tasks=[{"name": self.execution.task}],
        )
        RunExecution.objects.filter(pk=self.execution.pk).update(dispatch_id=None)
        Session.objects.filter(pk=self.run.session_id).update(tenant=tenant, routing_mode=Session.RoutingMode.SMART)
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED, tenant=tenant, admission_id=None)
        self.run.refresh_from_db()
        with patch.object(execute_answer_run_v2, "apply_async"):
            enqueue_answer_run_task(self.run.uuid, expected_document_count)
        return ProtectedRunEnqueue.objects.get(run=self.run)

    def expire_lease(self, admission_id):
        ProtectedRunPreprocessing.objects.filter(pk=admission_id).update(
            lease_expires_at=timezone.now() - timezone.timedelta(seconds=1),
        )

    def test_unresponsive_node_keeps_the_first_delivery_queued_until_recovery(self):
        intent = self.queue_for_preprocessing()
        LensNode.objects.filter(pk=self.node.pk).update(status=LensNode.Status.UNRESPONSIVE)
        message = {"delivery_id": str(intent.pk)}

        execute_answer_run_v2.apply(args=[str(self.run.uuid)], kwargs=message, throw=True)
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.QUEUED)
        self.assertFalse(RunDispatchAttempt.objects.filter(run=self.run).exists())
        self.assertFalse(RunTenantReservation.objects.filter(run_uuid=self.run.uuid, released_at=None).exists())
        self.assertTrue(ProtectedRunEnqueue.objects.filter(pk=intent.pk).exists())

        LensNode.objects.filter(pk=self.node.pk).update(status=LensNode.Status.ONLINE)
        with patch("lens.protected_run_delivery.publish_protected_run_start") as publish:
            execute_answer_run_v2.apply(args=[str(self.run.uuid)], kwargs=message, throw=True)
            execute_answer_run_v2.apply(args=[str(self.run.uuid)], kwargs=message, throw=True)
        self.assertEqual(RunDispatchAttempt.objects.filter(run=self.run).count(), 1)
        publish.assert_called_once()

    def test_health_change_after_admission_requeues_without_a_dispatch(self):
        from lens.services import validate_run_dispatch

        intent = self.queue_for_preprocessing()

        def lose_probe(run):
            LensNode.objects.filter(pk=self.node.pk).update(status=LensNode.Status.UNRESPONSIVE)
            run.lensnode.refresh_from_db()
            validate_run_dispatch(run)

        with patch("lens.execution.validate_run_dispatch", side_effect=lose_probe), patch.object(
            execute_answer_run_v2, "apply_async",
        ):
            execute_answer_run_v2.apply(
                args=[str(self.run.uuid)], kwargs={"delivery_id": str(intent.pk)}, throw=True,
            )
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.QUEUED)
        self.assertIsNone(self.run.admission_id)
        self.assertNotEqual(ProtectedRunEnqueue.objects.get(run=self.run).pk, intent.pk)
        self.assertFalse(RunDispatchAttempt.objects.filter(run=self.run).exists())
        self.assertFalse(RunTenantReservation.objects.filter(run_uuid=self.run.uuid, released_at=None).exists())

    def test_first_delivery_expires_if_node_does_not_recover(self):
        intent = self.queue_for_preprocessing()
        LensNode.objects.filter(pk=self.node.pk).update(status=LensNode.Status.UNRESPONSIVE)
        Run.objects.filter(pk=self.run.pk).update(created_at=timezone.now() - timezone.timedelta(minutes=11))

        execute_answer_run_v2.apply(
            args=[str(self.run.uuid)], kwargs={"delivery_id": str(intent.pk)}, throw=True,
        )
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.FAILED)
        self.assertEqual(self.run.error, "LENSNODE_QUEUE_TIMEOUT")
        self.assertFalse(ProtectedRunEnqueue.objects.filter(run=self.run).exists())
        self.assertFalse(RunDispatchAttempt.objects.filter(run=self.run).exists())

    def test_old_api_token_rotation_cannot_downgrade_protected_node(self):
        legacy_hash = hashlib.sha256(b"legacy-token").hexdigest()
        with self.assertRaises(IntegrityError), transaction.atomic():
            LensNode.objects.filter(pk=self.node.pk).update(auth_token_hash=legacy_hash, token_revoked=False)
        self.node.refresh_from_db()
        self.assertEqual(self.node.auth_token_hash, hash_lensnode_token(self.token))
        with transaction.atomic():
            self.assertTrue(issue_lensnode_token(self.node).startswith("slv2."))
            transaction.set_rollback(True)
        self.node.refresh_from_db()
        self.assertEqual(self.node.auth_token_hash, hash_lensnode_token(self.token))
        self.assertTrue(self.claim())

    def test_old_worker_cannot_admit_protected_run_without_new_generation(self):
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED, admission_id=None)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Run.objects.filter(pk=self.run.pk).update(status=Run.Status.RUNNING, started_at=timezone.now())
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.QUEUED)
        self.assertTrue(_admit_queued_run(self.run)[1])

    def test_old_api_task_is_forwarded_to_isolated_queue_by_new_worker(self):
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED, admission_id=None)
        with patch.object(execute_answer_run_v2, "apply_async") as publish:
            execute_answer_run.apply(
                args=[str(self.run.uuid)], headers={ANSWER_RUN_DOCUMENT_COUNT_HEADER: 3}, throw=True,
            )
            enqueue_answer_run_task(self.run.uuid, 3)
        publish.assert_called_once()
        broker_routes = execute_answer_run.app.amqp.router
        legacy = broker_routes.route({"queue": execute_answer_run.queue}, execute_answer_run.name)
        protected = broker_routes.route({"queue": execute_answer_run_v2.queue}, execute_answer_run_v2.name)
        self.assertEqual(legacy["queue"].name, "lens")
        self.assertEqual(protected["queue"].name, "lens-v2")
        self.assertEqual(publish.call_args.kwargs["headers"], {ANSWER_RUN_DOCUMENT_COUNT_HEADER: 3})

    def test_old_auth_and_legacy_dispatch_cannot_start_protected_node(self):
        legacy_hash = hashlib.sha256(self.token.encode()).hexdigest()
        self.assertFalse(LensNode.objects.filter(auth_token_hash=legacy_hash).exists())
        consumer = LensNodeConsumer()
        consumer.scope = {"query_string": (
            f"token={self.token}&executor_instance_id={self.executor}&workspace_id={self.workspace}"
            f"&run_start_nonce={self.nonce}"
        ).encode()}
        consumer.channel_name = "current"
        consumer.channel_layer = InMemoryChannelLayer()
        consumer.accept = AsyncMock()
        consumer.send_json = AsyncMock()

        async def exercise():
            await consumer.connect()
            await consumer.channel_layer.group_send(lensnode_group_name(self.node.uuid), {
                "type": "lensnode.command", "payload": {**self.payload, "type": "run_start"},
            })
            legacy = await wait_for(consumer.channel_layer.receive(consumer.channel_name), 3)
            await consumer.lensnode_command(legacy)
            self.assertEqual(consumer.send_json.await_count, 1)
            await consumer.receive_json({
                "type": "hello", "labels": self.node.labels, "executor_instance_id": self.executor,
                "workspace_id": self.workspace, "active_runs": [str(self.run.uuid)],
            })
            self.assertEqual(consumer.send_json.await_args.args[0]["type"], "hello_ack")
            await database_sync_to_async(dispatch_run_to_lensnode)(
                self.run, "Question", subject_documents=[], dispatch_id=self.execution.dispatch_id,
            )
            event = await wait_for(consumer.channel_layer.receive(consumer.channel_name), 3)
            await consumer.lensnode_run_start_v2(event)

        with (
            patch("lens.consumers.session_workspace_cleanup_task.delay"),
            patch("lens.services.get_channel_layer", return_value=consumer.channel_layer),
        ):
            async_to_sync(exercise)()
        self.assertEqual(consumer.send_json.await_count, 3)
        command = consumer.send_json.call_args.args[0]
        self.assertEqual(command["type"], "run_start_v2")
        identity = [
            str(self.run.uuid), str(self.run.admission_id), str(self.execution.dispatch_id),
            self.workspace, self.executor, self.nonce,
        ]
        signed = b"lensnode.run_start_v2:" + json.dumps(identity).encode()
        self.assertEqual(command["start_proof"], hmac.digest(self.token.encode(), signed, "sha256").hex())
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.delivery_workspace_id, self.workspace)

    def test_stale_or_rolled_back_claim_cannot_mint_start_proof(self):
        stale = {**self.payload, "admission_id": str(uuid.uuid4())}
        self.assertIsNone(self.claim(stale))
        different_connection = {**self.payload[SNAPSHOT_KEY], "connection_ref": str(uuid.uuid4())}
        self.assertIsNone(self.claim({**self.payload, SNAPSHOT_KEY: different_connection}))
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.claim()
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.delivery_connection_id, "")
        Run.objects.filter(pk=self.run.pk).update(admission_id=uuid.uuid4())
        self.assertIsNone(self.claim())
        Run.objects.filter(pk=self.run.pk).update(admission_id=self.run.admission_id)
        self.assertTrue(self.claim())

    def test_first_claim_rejects_agent_token_revoked_after_dispatch(self):
        session = self.run.session
        token, _ = AgentToken.issue(session.user, expires_at=None)
        self.execution.runtime_snapshot["agent_token_ref"] = str(token.pk)
        self.execution.save(update_fields=["runtime_snapshot"])
        AgentToken.objects.filter(pk=token.pk).update(revoked_at=timezone.now())

        self.assertIsNone(self.claim())

        self.run.refresh_from_db()
        self.attempt.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.FAILED)
        self.assertEqual(self.run.error, "EXECUTION_IDENTITY_UNAVAILABLE")
        self.assertEqual(self.attempt.delivery_connection_id, "")

    def test_rolled_back_dispatch_is_not_published(self):
        self.attempt.delete()
        with patch("lens.services.get_channel_layer") as get_channel_layer:
            publish = get_channel_layer.return_value.group_send = AsyncMock()
            with transaction.atomic():
                dispatch_run_to_lensnode(
                    self.run, "Question", subject_documents=[], dispatch_id=self.execution.dispatch_id,
                )
                self.assertTrue(RunDispatchAttempt.objects.filter(dispatch_id=self.execution.dispatch_id).exists())
                self.assertTrue(ProtectedRunStart.objects.filter(
                    attempt__dispatch_id=self.execution.dispatch_id,
                ).exists())
                transaction.set_rollback(True)
            publish.assert_not_awaited()
        self.assertFalse(RunDispatchAttempt.objects.filter(dispatch_id=self.execution.dispatch_id).exists())
        self.assertFalse(ProtectedRunStart.objects.filter(attempt__dispatch_id=self.execution.dispatch_id).exists())

    def test_reconnect_cannot_claim_fresh_dispatch_from_a_copied_workspace(self):
        self.assertTrue(self.claim())
        LensNode.objects.filter(pk=self.node.pk).update(connection_id="replacement")
        RunExecution.objects.filter(pk=self.execution.pk).update(dispatch_id=uuid.uuid4())
        self.execution.refresh_from_db()
        attempt = RunDispatchAttempt.objects.create(
            run=self.run, lensnode=self.node, dispatch_id=self.execution.dispatch_id,
            protected_admission_id=self.run.admission_id,
        )
        payload = {**self.payload, "dispatch_id": str(self.execution.dispatch_id)}
        executor = uuid.uuid4().hex
        self.assertIsNone(self.claim(payload, "replacement", executor, str(uuid.uuid4())))
        self.assertIsNone(self.claim(payload, "replacement", executor, self.workspace))
        self.assertIsNone(self.claim(payload, "replacement", self.executor, str(uuid.uuid4())))
        attempt.refresh_from_db()
        self.assertEqual(attempt.delivery_connection_id, "")
        self.assertTrue(self.claim(payload, "replacement", self.executor, self.workspace))
        attempt.refresh_from_db()
        self.assertEqual(attempt.delivery_connection_id, "replacement")

    def test_protected_stop_and_slot_release_commit_together(self):
        LensNode.objects.filter(pk=self.node.pk).update(tenant_concurrency_limit=1)
        reservation = RunTenantReservation.objects.create(run_uuid=self.run.uuid, lensnode=self.node)
        self.assertTrue(self.claim())
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
        frame = {
            "dispatch_id": str(self.execution.dispatch_id), "workspace_id": self.workspace,
            "executor_instance_id": self.executor, "stop_confirmed_at": timezone.now().isoformat(),
        }
        self.assertFalse(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, frame))

        def record_stop():
            return record_run_dispatch_stopped(
                self.run.uuid, self.node.uuid, frame, protected_token_hash=self.node.auth_token_hash,
                protected_executor_instance_id=self.executor,
            )

        with transaction.atomic():
            self.assertTrue(record_stop())
            reservation.refresh_from_db()
            self.assertIsNotNone(reservation.released_at)
            transaction.set_rollback(True)
        self.attempt.refresh_from_db()
        reservation.refresh_from_db()
        self.assertIsNone(self.attempt.dispatch_stopped_at)
        self.assertIsNone(reservation.released_at)
        self.assertTrue(record_stop())
        self.assertTrue(record_stop())
        waiting = Run.objects.create(
            session=self.run.session, input_message=self.run.input_message, lensnode=self.node,
            status=Run.Status.QUEUED,
        )
        run, admitted = _admit_queued_run(waiting)
        self.assertTrue(admitted)
        self.assertEqual(run.status, Run.Status.RUNNING)
        reservation.refresh_from_db()
        self.assertIsNotNone(reservation.released_at)
        self.assertIsNone(self.claim())

    def test_legacy_attempt_prevents_releasing_confirmed_protected_run(self):
        reservation = RunTenantReservation.objects.create(run_uuid=self.run.uuid, lensnode=self.node)
        RunDispatchAttempt.objects.create(run=self.run, lensnode=self.node, dispatch_id=uuid.uuid4())
        self.assertTrue(self.claim())
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
        self.assertTrue(record_run_dispatch_stopped(self.run.uuid, self.node.uuid, {
            "dispatch_id": str(self.execution.dispatch_id), "workspace_id": self.workspace,
            "executor_instance_id": self.executor, "stop_confirmed_at": timezone.now().isoformat(),
        }, protected_token_hash=self.node.auth_token_hash, protected_executor_instance_id=self.executor))
        reservation.refresh_from_db()
        self.assertIsNone(reservation.released_at)

    def test_recovery_requeues_only_before_a_protected_start_was_claimed(self):
        LensNode.objects.filter(pk=self.node.pk).update(status=LensNode.Status.ONLINE, tenant_concurrency_limit=1)
        Run.objects.filter(pk=self.run.pk).update(resume_by=timezone.now() + timezone.timedelta(minutes=5))
        RunExecution.objects.filter(pk=self.execution.pk).update(status=RunExecution.Status.DISPATCHED)
        reservation = RunTenantReservation.objects.create(run_uuid=self.run.uuid, lensnode=self.node)
        with patch("lens.tasks.execute_answer_run_v2.apply_async") as publish:
            self.assertTrue(resume_awaiting_run(self.run.pk))
            publish.assert_called_once()
        self.assertIsNone(self.claim())
        reservation.refresh_from_db()
        self.assertIsNotNone(reservation.released_at)
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.QUEUED)
        self.assertIsNone(self.run.admission_id)
        run, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)
        next_dispatch = uuid.uuid4()
        RunExecution.objects.filter(pk=self.execution.pk).update(
            status=RunExecution.Status.DISPATCHED, dispatch_id=next_dispatch,
        )
        RunDispatchAttempt.objects.create(
            run=run, lensnode=self.node, dispatch_id=next_dispatch, protected_admission_id=run.admission_id,
        )
        self.assertTrue(self.claim({
            **self.payload, "dispatch_id": str(next_dispatch), "admission_id": str(run.admission_id),
        }))
        Run.objects.filter(pk=run.pk).update(resume_by=timezone.now() + timezone.timedelta(minutes=5))
        with patch("lens.tasks.execute_answer_run_v2.apply_async") as publish:
            self.assertFalse(resume_awaiting_run(run.pk))
            publish.assert_not_called()
        reservation.refresh_from_db()
        self.assertIsNone(reservation.released_at)

    @skipUnless(connection.vendor == "postgresql", "The crash process needs the same PostgreSQL database")
    def test_committed_requeue_survives_process_death_before_publish(self):
        LensNode.objects.filter(pk=self.node.pk).update(status=LensNode.Status.ONLINE)
        Run.objects.filter(pk=self.run.pk).update(resume_by=timezone.now() + timezone.timedelta(minutes=5))
        RunExecution.objects.filter(pk=self.execution.pk).update(
            status=RunExecution.Status.DISPATCHED,
            runtime_snapshot={**self.execution.runtime_snapshot, "document_attachment_count": 3},
        )
        self.commit_and_crash(lambda: resume_awaiting_run(self.run.pk))
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.QUEUED)

        with (
            patch.object(execute_answer_run_v2, "apply_async") as protected,
            patch.object(execute_answer_run, "apply_async") as legacy,
        ):
            self.assertEqual(dispatch_pending_protected_runs(), 1)
            self.assertEqual(dispatch_pending_protected_runs(), 0)
        legacy.assert_not_called()
        self.assertEqual(protected.call_args.kwargs["headers"], {ANSWER_RUN_DOCUMENT_COUNT_HEADER: 3})

    @skipUnless(connection.vendor == "postgresql", "The crashed process must share a persistent database")
    def test_crash_after_admission_recovers_before_first_dispatch(self):
        tenant = Tenant.objects.create(name="First tenant", slug="preprocess-first")
        other_tenant = Tenant.objects.create(name="Other tenant", slug="preprocess-other")
        intent = self.queue_for_preprocessing(2, tenant)
        other_session = Session.objects.create(
            assistant=self.run.session.assistant, user=self.run.session.user, tenant=other_tenant,
        )
        other_message = Message.objects.create(
            session=other_session, role=Message.Role.USER, content="Other question", sequence=1,
        )
        other_run = Run.objects.create(
            session=other_session, input_message=other_message, tenant=other_tenant, lensnode=self.node,
        )
        _, admitted = _admit_queued_run(other_run)
        self.assertTrue(admitted)

        self.commit_and_crash(lambda: _admit_queued_run(self.run, delivery_id=intent.pk)[1])
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.RUNNING)
        original_admission = self.run.admission_id
        original_start = self.run.started_at
        self.assertFalse(ProtectedRunEnqueue.objects.filter(pk=intent.pk).exists())
        self.assertFalse(RunDispatchAttempt.objects.filter(run=self.run).exists())
        self.assertTrue(RunTenantReservation.objects.filter(run_uuid=self.run.uuid, released_at=None).exists())

        self.expire_lease(original_admission)
        gate = Barrier(2)

        def scan():
            close_old_connections()
            try:
                gate.wait(timeout=10)
                return dispatch_pending_protected_runs()
            finally:
                connection.close()

        with patch.object(execute_answer_run_v2, "apply_async") as send, ThreadPoolExecutor(max_workers=2) as pool:
            competing_scans = [pool.submit(scan) for _ in range(2)]
            for result in competing_scans:
                result.result(timeout=15)
            send.assert_called_once()

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.QUEUED)
        self.assertIsNone(self.run.admission_id)
        replacement = ProtectedRunEnqueue.objects.get(run=self.run)
        self.assertNotEqual(replacement.pk, intent.pk)
        self.assertEqual(replacement.expected_document_count, 2)
        self.assertEqual(self.run.tenant_id, tenant.pk)
        self.assertEqual(self.run.lensnode_id, self.node.pk)
        self.assertFalse(RunTenantReservation.objects.filter(run_uuid=self.run.uuid, released_at=None).exists())
        self.assertTrue(RunTenantReservation.objects.filter(
            run_uuid=other_run.uuid, tenant=other_tenant, released_at=None,
        ).exists())

        with patch("lens.execution._build_execution_graph") as build_graph:
            execute_answer_run_v2.apply(
                args=[str(self.run.uuid)], kwargs={"delivery_id": str(intent.pk)}, throw=True,
            )
            build_graph.assert_not_called()
        resumed, admitted = _admit_queued_run(self.run, delivery_id=replacement.pk)
        self.assertTrue(admitted)
        self.assertNotEqual(resumed.admission_id, original_admission)
        self.assertEqual(resumed.started_at, original_start)

    def test_live_lease_is_renewed_and_not_reaped_then_stale_worker_cannot_dispatch_or_fail_run(self):
        intent = self.queue_for_preprocessing()
        worker_run, admitted = _admit_queued_run(self.run, delivery_id=intent.pk)
        self.assertTrue(admitted)
        nearing_expiry = timezone.now() + timezone.timedelta(seconds=15)
        ProtectedRunPreprocessing.objects.filter(pk=worker_run.admission_id).update(lease_expires_at=nearing_expiry)
        self.assertEqual(renew_preprocessing_lease(worker_run.admission_id), 1)
        lease = ProtectedRunPreprocessing.objects.get(pk=worker_run.admission_id)
        self.assertGreater(lease.lease_expires_at, nearing_expiry)
        Run.objects.filter(pk=self.run.pk).update(last_activity_at=timezone.now() - timezone.timedelta(minutes=10))
        self.assertEqual(lensnode_cleanup_task(), 0)
        self.assertEqual(mark_active_runs_awaiting_resume(self.node.uuid), 0)
        self.assertEqual(dispatch_pending_protected_runs(), 0)

        self.expire_lease(worker_run.admission_id)
        self.assertEqual(renew_preprocessing_lease(worker_run.admission_id), 0)
        with self.assertRaises(RunAdmissionSuperseded):
            _lensnode_dispatch({"run": worker_run, "tracked_preprocessing": True})
        _mark_run_failed(worker_run, RuntimeError("late error"), True, delivery_id=intent.pk)
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.RUNNING)
        self.assertFalse(RunDispatchAttempt.objects.filter(run=self.run).exists())
        with patch.object(execute_answer_run_v2, "apply_async"):
            self.assertTrue(recover_preprocessing(worker_run.admission_id))
        replacement = ProtectedRunEnqueue.objects.get(run=self.run)
        replacement_run, admitted = _admit_queued_run(self.run, delivery_id=replacement.pk)
        self.assertTrue(admitted)
        _mark_run_failed(worker_run, RuntimeError("late error"), True, delivery_id=intent.pk)
        replacement_run.refresh_from_db()
        self.assertEqual(replacement_run.status, Run.Status.RUNNING)
        self.assertNotEqual(replacement_run.admission_id, worker_run.admission_id)
        self.assertFalse(RunStep.objects.filter(run=self.run, status=RunStep.Status.RUNNING).exists())

    def test_first_dispatch_rollback_keeps_preprocessing_recoverable(self):
        intent = self.queue_for_preprocessing()
        worker_run, admitted = _admit_queued_run(self.run, delivery_id=intent.pk)
        self.assertTrue(admitted)

        def stage_then_abort(*args, **kwargs):
            schedule_protected_run_start(*args, **kwargs)
            raise RuntimeError("abort first dispatch")

        with patch("lens.protected_run_delivery.schedule_protected_run_start", side_effect=stage_then_abort):
            with self.assertRaisesMessage(RuntimeError, "abort first dispatch"):
                _lensnode_dispatch({"run": worker_run, "tracked_preprocessing": True})
        self.assertTrue(ProtectedRunPreprocessing.objects.filter(pk=worker_run.admission_id).exists())
        self.assertFalse(RunDispatchAttempt.objects.filter(run=self.run).exists())
        self.execution.refresh_from_db()
        self.assertIsNone(self.execution.dispatch_id)
        self.expire_lease(worker_run.admission_id)
        with patch.object(execute_answer_run_v2, "apply_async"):
            self.assertTrue(recover_preprocessing(worker_run.admission_id))

    def test_recovery_rejects_any_current_dispatch_or_mismatched_tenant(self):
        tenant = Tenant.objects.create(name="First tenant", slug="preprocess-first")
        other_tenant = Tenant.objects.create(name="Other tenant", slug="preprocess-other")
        intent = self.queue_for_preprocessing(tenant=tenant)
        worker_run, admitted = _admit_queued_run(self.run, delivery_id=intent.pk)
        self.assertTrue(admitted)
        self.expire_lease(worker_run.admission_id)
        Session.objects.filter(pk=self.run.session_id).update(tenant=other_tenant)
        self.assertFalse(recover_preprocessing(worker_run.admission_id))
        Session.objects.filter(pk=self.run.session_id).update(tenant=tenant)
        ProtectedRunPreprocessing.objects.filter(pk=worker_run.admission_id).update(retry_after=None)
        RunDispatchAttempt.objects.create(
            run=self.run, lensnode=self.node, dispatch_id=uuid.uuid4(), protected_admission_id=worker_run.admission_id,
        )
        self.assertFalse(recover_preprocessing(worker_run.admission_id))
        self.assertFalse(ProtectedRunEnqueue.objects.filter(run=self.run).exists())
        self.assertTrue(RunTenantReservation.objects.filter(
            run_uuid=self.run.uuid, tenant_id=tenant.pk, released_at=None,
        ).exists())

    def test_preprocessing_deadline_fails_without_enqueuing_or_resetting_run(self):
        intent = self.queue_for_preprocessing()
        RunExecution.objects.filter(pk=self.execution.pk).update(run_timeout_s=10)
        worker_run, admitted = _admit_queued_run(self.run, delivery_id=intent.pk)
        self.assertTrue(admitted)
        after_deadline = worker_run.started_at + timezone.timedelta(seconds=11)
        with patch("django.utils.timezone.now", return_value=after_deadline), patch.object(
            execute_answer_run_v2, "apply_async",
        ) as send:
            self.assertTrue(recover_preprocessing(worker_run.admission_id))
            send.assert_not_called()
        self.run.refresh_from_db()
        self.execution.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.FAILED)
        self.assertEqual(self.run.error, "LENS_RUN_TIMEOUT")
        self.assertEqual(self.run.started_at, worker_run.started_at)
        self.assertEqual(self.execution.status, RunExecution.Status.FAILED)
        self.assertFalse(RunTenantReservation.objects.filter(run_uuid=self.run.uuid, released_at=None).exists())

    @skipUnless(connection.vendor == "postgresql", "Dispatch/recovery row-lock race requires PostgreSQL")
    def test_first_dispatch_holds_run_lock_and_removes_recovery_intent(self):
        intent = self.queue_for_preprocessing()
        worker_run, admitted = _admit_queued_run(self.run, delivery_id=intent.pk)
        self.assertTrue(admitted)
        dispatch_locked = Event()
        release_dispatch = Event()
        recovery_started = Event()
        current_time = timezone.now()
        after_expiry = current_time + timezone.timedelta(minutes=3)

        def stage(*args, **kwargs):
            schedule_protected_run_start(*args, **kwargs)
            dispatch_locked.set()
            if not release_dispatch.wait(10):
                raise TimeoutError("recovery did not arrive")

        def dispatch():
            try:
                return _lensnode_dispatch({"run": worker_run, "tracked_preprocessing": True})
            finally:
                connection.close()

        def recover():
            try:
                recovery_started.set()
                return recover_preprocessing(worker_run.admission_id)
            finally:
                connection.close()

        with patch("lens.protected_run_delivery.schedule_protected_run_start", side_effect=stage), patch(
            "lens.protected_run_delivery.publish_protected_run_start",
        ), ThreadPoolExecutor(max_workers=2) as pool:
            sending = pool.submit(dispatch)
            try:
                self.assertTrue(dispatch_locked.wait(10))
                with patch("django.utils.timezone.now", return_value=after_expiry):
                    scanning = pool.submit(recover)
                    self.assertTrue(recovery_started.wait(10))
                    release_dispatch.set()
                    sending.result(timeout=10)
                    self.assertFalse(scanning.result(timeout=10))
            finally:
                release_dispatch.set()
        self.assertFalse(ProtectedRunPreprocessing.objects.filter(pk=worker_run.admission_id).exists())
        self.assertTrue(ProtectedRunStart.objects.filter(attempt__run=self.run).exists())
        self.assertFalse(ProtectedRunEnqueue.objects.filter(run=self.run).exists())
        self.assertTrue(RunTenantReservation.objects.filter(run_uuid=self.run.uuid, released_at=None).exists())

    def test_publish_failure_retains_intent_and_rollback_does_not_create_one(self):
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED, admission_id=None)
        with transaction.atomic(), patch.object(execute_answer_run_v2, "apply_async") as send:
            enqueue_answer_run_task(self.run.uuid, 2)
            self.assertTrue(ProtectedRunEnqueue.objects.filter(run=self.run).exists())
            transaction.set_rollback(True)
        send.assert_not_called()
        self.assertFalse(ProtectedRunEnqueue.objects.filter(run=self.run).exists())
        with patch.object(execute_answer_run_v2, "apply_async", side_effect=ConnectionError("broker down")):
            with self.assertLogs("lens.protected_run_delivery", level="WARNING"):
                enqueue_answer_run_task(self.run.uuid, 2)
        intent = ProtectedRunEnqueue.objects.get(run=self.run)
        ProtectedRunEnqueue.objects.filter(pk=intent.pk).update(next_attempt_at=timezone.now())
        with patch.object(execute_answer_run_v2, "apply_async") as send:
            self.assertEqual(dispatch_pending_protected_runs(), 1)
            self.assertEqual(send.call_args.kwargs["kwargs"], {"delivery_id": str(intent.pk)})

    def test_protected_task_cannot_admit_after_run_moves_to_a_legacy_node(self):
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED, admission_id=None)
        with patch.object(execute_answer_run_v2, "apply_async"):
            enqueue_answer_run_task(self.run.uuid, 0)
        intent = ProtectedRunEnqueue.objects.get(run=self.run)
        legacy = runtime_node(name="Legacy destination")
        Run.objects.filter(pk=self.run.pk).update(lensnode=legacy)
        self.run.refresh_from_db()
        self.assertFalse(_admit_queued_run(self.run, delivery_id=intent.pk)[1])
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.QUEUED)

    @skipUnless(connection.vendor == "postgresql", "The crash process needs the same PostgreSQL database")
    def test_checkpoint_resume_replays_after_producer_death_until_admitted(self):
        self.assertTrue(self.claim())
        now = timezone.now()
        LensNode.objects.filter(pk=self.node.pk).update(
            status=LensNode.Status.ONLINE, labels={**self.node.labels, "run_checkpoint_resume": True},
        )
        Run.objects.filter(pk=self.run.pk).update(resume_by=now + timezone.timedelta(minutes=5))
        RunExecution.objects.filter(pk=self.execution.pk).update(
            status=RunExecution.Status.RUNNING, admitted_at=now, checkpoint_ready_at=now,
        )
        self.commit_and_crash(lambda: resume_awaiting_run(self.run.pk))
        self.execution.refresh_from_db()
        self.assertNotEqual(self.execution.dispatch_id, self.attempt.dispatch_id)
        self.assertIsNone(self.execution.admitted_at)
        self.assertIsNone(self.claim())  # Superseded dispatch cannot mint a credential.
        intent = ProtectedRunStart.objects.get(attempt__dispatch_id=self.execution.dispatch_id)
        with patch("lens.services.get_channel_layer") as channel:
            publish = channel.return_value.group_send = AsyncMock()
            self.assertEqual(dispatch_pending_protected_runs(), 1)
            group, event = publish.await_args.args
            self.assertEqual(group, protected_run_start_group_name(self.node.uuid))
            self.assertTrue(event["payload"]["resume"])
            self.assertTrue(self.claim(event["payload"]))
            # A broker or API failure after the binding but before frame delivery can retry on this socket.
            ProtectedRunStart.objects.filter(pk=intent.pk).update(next_attempt_at=timezone.now())
            self.assertEqual(dispatch_pending_protected_runs(), 1)
            self.assertEqual(publish.await_args.args[1]["payload"]["dispatch_id"], str(self.execution.dispatch_id))
            self.assertTrue(acknowledge_run_admitted(
                self.run.uuid, self.execution.dispatch_id, self.node.uuid, executor_instance_id=self.executor,
            ))
            ProtectedRunStart.objects.filter(pk=intent.pk).update(next_attempt_at=timezone.now())
            self.assertEqual(dispatch_pending_protected_runs(), 0)
            self.assertEqual(publish.await_count, 2)
        self.assertFalse(ProtectedRunStart.objects.filter(pk=intent.pk).exists())

    def test_stop_frame_requires_bound_workspace_and_original_executor(self):
        reservation = RunTenantReservation.objects.create(run_uuid=self.run.uuid, lensnode=self.node)
        self.assertTrue(self.claim())
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
        frame = {
            "type": "run_dispatch_stopped", "run_uuid": str(self.run.uuid),
            "dispatch_id": str(self.execution.dispatch_id), "workspace_id": self.workspace,
            "executor_instance_id": self.executor, "stop_confirmed_at": timezone.now().isoformat(),
        }
        consumer = LensNodeConsumer()
        consumer.lensnode = self.node
        consumer._run_start_nonce = self.nonce
        consumer._token_hash = self.node.auth_token_hash
        consumer._workspace_id = str(uuid.uuid4())
        consumer._executor_instance_id = self.executor
        consumer.send_json = AsyncMock()
        async_to_sync(consumer.receive_json)(frame)
        consumer.send_json.assert_not_awaited()
        reservation.refresh_from_db()
        self.assertIsNone(reservation.released_at)
        consumer._workspace_id = self.workspace
        consumer._executor_instance_id = uuid.uuid4().hex
        async_to_sync(consumer.receive_json)(frame)
        consumer.send_json.assert_not_awaited()
        reservation.refresh_from_db()
        self.assertIsNone(reservation.released_at)
        consumer._executor_instance_id = self.executor
        async_to_sync(consumer.receive_json)(frame)
        self.assertEqual(consumer.send_json.await_args.args[0]["type"], "run_dispatch_stopped_ack")
        reservation.refresh_from_db()
        self.assertIsNotNone(reservation.released_at)

    def test_same_node_child_cannot_wait_for_the_single_slot_held_by_its_parent(self):
        LensNode.objects.filter(pk=self.node.pk).update(status=LensNode.Status.ONLINE, tenant_concurrency_limit=1)
        reservation = RunTenantReservation.objects.create(run_uuid=self.run.uuid, lensnode=self.node)
        child = Assistant.objects.create(
            name="Child", slug="protected-child", lensnode=self.node, visibility=Assistant.Visibility.PUBLIC,
        )
        Session.objects.filter(pk=self.run.session_id).update(routing_mode=Session.RoutingMode.SMART)
        RunExecution.objects.filter(pk=self.execution.pk).update(
            runtime_snapshot={**self.execution.runtime_snapshot, "subagents": [{"uuid": str(child.uuid)}]},
        )
        with self.assertRaisesMessage(LensNodeDispatchError, "SUBAGENT_TENANT_CAPACITY_UNAVAILABLE"):
            create_delegated_run(self.run, child.uuid, "Question", delegation_key="child")
        self.assertFalse(Run.objects.filter(parent_run=self.run).exists())
        reservation.refresh_from_db()
        self.assertIsNone(reservation.released_at)

    @skipUnless(connection.vendor == "postgresql", "Row-lock concurrency requires PostgreSQL")
    def test_competing_publishers_and_duplicate_tasks_only_admit_one_generation(self):
        intent = self.queue_for_preprocessing()
        ProtectedRunEnqueue.objects.filter(pk=intent.pk).update(next_attempt_at=timezone.now())

        def race(operation):
            gate = Barrier(2)

            def run():
                close_old_connections()
                try:
                    gate.wait(timeout=10)
                    return operation()
                finally:
                    close_old_connections()

            with ThreadPoolExecutor(max_workers=2) as pool:
                start = [pool.submit(run) for _ in range(2)]
                return [item.result(timeout=15) for item in start]

        with patch.object(execute_answer_run_v2, "apply_async") as send:
            self.assertEqual(sum(race(dispatch_pending_protected_runs)), 1)
        message = send.call_args.kwargs

        def deliver():
            return execute_answer_run_v2.apply(args=message["args"], kwargs=message["kwargs"], throw=True)

        with patch("lens.execution._build_execution_graph") as graph, patch(
            "lens.protected_run_delivery.publish_protected_run_start",
        ):
            graph.return_value.invoke.side_effect = _lensnode_dispatch
            race(deliver)
            graph.return_value.invoke.assert_called_once()
        self.run.refresh_from_db()
        self.assertIsNotNone(self.run.admission_id)
        self.assertFalse(ProtectedRunEnqueue.objects.filter(pk=intent.pk).exists())
        self.assertTrue(ProtectedRunStart.objects.filter(attempt__run=self.run).exists())
        self.assertFalse(ProtectedRunPreprocessing.objects.filter(run=self.run).exists())
        reservations = RunTenantReservation.objects.filter(run_uuid=self.run.uuid, released_at__isnull=True)
        self.assertEqual(reservations.count(), 1)

        # The old task may still be in the broker when an unstarted Run is requeued again.
        Run.objects.filter(pk=self.run.pk).update(resume_by=timezone.now() + timezone.timedelta(minutes=5))
        with patch.object(execute_answer_run_v2, "apply_async"):
            self.assertTrue(resume_awaiting_run(self.run.pk))
        new_intent = ProtectedRunEnqueue.objects.get(run=self.run)
        self.assertNotEqual(new_intent.pk, intent.pk)
        with patch("lens.execution._build_execution_graph") as graph:
            deliver()
            graph.assert_not_called()
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.QUEUED)

    @skipUnless(connection.vendor == "postgresql", "Row-lock concurrency requires PostgreSQL")
    def test_recovery_and_late_claim_cannot_both_win(self):
        LensNode.objects.filter(pk=self.node.pk).update(status=LensNode.Status.ONLINE)
        Run.objects.filter(pk=self.run.pk).update(resume_by=timezone.now() + timezone.timedelta(minutes=5))
        RunExecution.objects.filter(pk=self.execution.pk).update(status=RunExecution.Status.DISPATCHED)
        reservation = RunTenantReservation.objects.create(run_uuid=self.run.uuid, lensnode=self.node)
        gate = Barrier(2)

        def race(operation):
            close_old_connections()
            try:
                gate.wait(timeout=10)
                return bool(operation())
            finally:
                close_old_connections()

        with patch("lens.tasks.execute_answer_run_v2.apply_async"), ThreadPoolExecutor(max_workers=2) as pool:
            claim = pool.submit(race, self.claim)
            requeue = pool.submit(race, lambda: resume_awaiting_run(self.run.pk))
            self.assertNotEqual(claim.result(timeout=15), requeue.result(timeout=15))
        reservation.refresh_from_db()
        self.assertEqual(reservation.released_at is not None, requeue.result())

    @skipUnless(connection.vendor == "postgresql", "Row-lock concurrency requires PostgreSQL")
    def test_competing_workspaces_cannot_claim_one_dispatch(self):
        gate = Barrier(2)
        other_workspace = str(uuid.uuid4())

        def attempt(workspace, executor):
            close_old_connections()
            try:
                gate.wait(timeout=10)
                return self.claim(workspace=workspace, executor=executor)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(attempt, self.workspace, self.executor)
            second = pool.submit(attempt, other_workspace, uuid.uuid4().hex)
            self.assertEqual(sum(bool(f.result(timeout=15)) for f in (first, second)), 1)
        self.attempt.refresh_from_db()
        self.assertIn(self.attempt.delivery_workspace_id, {self.workspace, other_workspace})
