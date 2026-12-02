"""Verify concurrent delivery cannot start the same queued Run twice."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event, Lock
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from accounts.models import Tenant
from lens.execution import (
    RunAdmissionSuperseded,
    _admit_queued_run,
    _lensnode_dispatch,
    _mark_run_failed,
    execute_answer_run,
    run_step,
)
from lens.models import (
    Assistant,
    LensNode,
    Message,
    Run,
    RunDispatchAttempt,
    RunExecution,
    RunStep,
    RunTenantReservation,
    Session,
)
from lens.services import cancel_descendant_runs, claim_run_dispatch_delivery
from lens.session_deletion import SessionDeletionBlocked, delete_sessions
from lens.views.sessions import RunViewSet


@skipUnless(
    connection.vendor == "postgresql", "Row-lock concurrency requires PostgreSQL"
)
class RunAdmissionConcurrencyTests(TransactionTestCase):
    """Use separate database connections to exercise competing deliveries."""

    def setUp(self):
        self.node = LensNode.objects.create(name="Admission test")
        self.user = get_user_model().objects.create_user(username="admission-test")
        self.assistant = Assistant.objects.create(
            name="Admission", slug="admission-test", lensnode=self.node
        )
        self.session = Session.objects.create(assistant=self.assistant, user=self.user)
        self.message = Message.objects.create(
            session=self.session, role=Message.Role.USER, content="Question", sequence=1
        )
        self.run = Run.objects.create(
            session=self.session, input_message=self.message, lensnode=self.node
        )

    def _assert_dispatch_recording_does_not_deadlock(self, action):
        waiting_for_run = Event()

        def observe_query(execute, sql, params, many, context):
            if 'FROM "lens_run"' in sql and "FOR UPDATE" in sql:
                waiting_for_run.set()
            return execute(sql, params, many, context)

        def acquire():
            close_old_connections()
            try:
                with connection.execute_wrapper(observe_query):
                    return action()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Run.objects.select_for_update().get(pk=self.run.pk)
                future = pool.submit(acquire)
                self.assertTrue(
                    waiting_for_run.wait(15), "action did not reach the Run lock"
                )
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL lock_timeout = '3s'")
                    cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
                RunDispatchAttempt.objects.create(
                    run=self.run, lensnode=self.node, dispatch_id=uuid.uuid4()
                )
            return future.result(timeout=20)

    def test_admission_does_not_deadlock_with_dispatch_recording(self):
        _, admitted = self._assert_dispatch_recording_does_not_deadlock(
            lambda: _admit_queued_run(self.run)
        )
        self.assertTrue(admitted)

    def test_session_delete_waits_for_admission_and_preserves_reservation(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        waiting_for_run = Event()

        def observe_query(execute, sql, params, many, context):
            if 'FROM "lens_run"' in sql and "FOR UPDATE" in sql:
                waiting_for_run.set()
            return execute(sql, params, many, context)

        def delete():
            close_old_connections()
            try:
                with connection.execute_wrapper(observe_query):
                    try:
                        delete_sessions(Session.objects.filter(pk=self.session.pk))
                    except SessionDeletionBlocked:
                        return "blocked"
                    return "deleted"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Run.objects.select_for_update().get(pk=self.run.pk)
                future = pool.submit(delete)
                self.assertTrue(waiting_for_run.wait(15))
                _, admitted = _admit_queued_run(self.run)
                self.assertTrue(admitted)
            self.assertEqual(future.result(timeout=20), "blocked")
        self.assertTrue(Run.objects.filter(pk=self.run.pk).exists())
        self.assertTrue(RunTenantReservation.objects.filter(run_uuid=self.run.uuid, released_at__isnull=True).exists())

    def test_delivery_claim_does_not_deadlock_with_dispatch_recording(self):
        self.run.status = Run.Status.RUNNING
        self.run.save(update_fields=["status"])
        self.node.connection_id = "current"
        self.node.auth_token_hash = "current-hash"
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(
            update_fields=["connection_id", "auth_token_hash", "enrollment_status"]
        )
        dispatch_id = uuid.uuid4()
        RunExecution.objects.create(
            run=self.run,
            lensnode=self.node,
            task="general_chat",
            dispatch_id=dispatch_id,
        )
        RunDispatchAttempt.objects.create(
            run=self.run, lensnode=self.node, dispatch_id=dispatch_id
        )
        claimed = self._assert_dispatch_recording_does_not_deadlock(
            lambda: claim_run_dispatch_delivery(
                self.run.uuid, dispatch_id, self.node.uuid, "current", "current-hash"
            )
        )
        self.assertTrue(claimed)

    def test_duplicate_delivery_dispatches_one_time(self):
        barrier = Barrier(2)
        calls = []
        calls_lock = Lock()

        def prepare(_run):
            barrier.wait(timeout=10)
            return True

        class Graph:
            def invoke(self, state):
                with calls_lock:
                    calls.append(state["run"].pk)

        def deliver():
            close_old_connections()
            try:
                run = Run.objects.select_related("session__assistant").get(
                    pk=self.run.pk
                )
                execute_answer_run(run)
            finally:
                close_old_connections()

        with patch(
            "lens.datasource.routing.prepare_run_datasources", side_effect=prepare
        ), patch("lens.execution._build_execution_graph", return_value=Graph()):
            with ThreadPoolExecutor(max_workers=2) as executor:
                list(executor.map(lambda _: deliver(), range(2)))

        self.assertEqual(calls, [self.run.pk])
        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.STREAMING)

    def test_cancel_does_not_overwrite_a_run_completed_after_lookup(self):
        self.run.status = Run.Status.RUNNING
        self.run.save(update_fields=["status"])
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.DONE)
        view = RunViewSet()
        with patch.object(view, "get_object", return_value=self.run), patch.object(
            view, "get_serializer_context", return_value={}
        ), patch(
            "lens.views.sessions.RunSerializer", return_value=SimpleNamespace(data={})
        ), patch(
            "lens.views.sessions.cancel_run_on_lensnode"
        ) as cancel:
            view.cancel(None, uuid=self.run.uuid)

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.DONE)
        cancel.assert_not_called()

    def test_cancelled_during_preparation_is_not_dispatched(self):
        def prepare(run):
            Run.objects.filter(pk=run.pk).update(status=Run.Status.CANCELLED)
            return True

        with patch(
            "lens.datasource.routing.prepare_run_datasources", side_effect=prepare
        ), patch("lens.execution._build_execution_graph") as build_graph:
            execute_answer_run(self.run)

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.CANCELLED)
        build_graph.assert_not_called()

    def test_rebinding_during_preparation_is_requeued(self):
        other_node = LensNode.objects.create(name="Rebound node")

        def prepare(run):
            Run.objects.filter(pk=run.pk).update(lensnode=other_node)
            return True

        with patch(
            "lens.datasource.routing.prepare_run_datasources", side_effect=prepare
        ), patch("lens.execution._build_execution_graph") as build_graph, patch(
            "lens.tasks.enqueue_answer_run_task"
        ) as enqueue:
            execute_answer_run(self.run)

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.QUEUED)
        self.assertEqual(self.run.lensnode_id, other_node.pk)
        build_graph.assert_not_called()
        enqueue.assert_called_once()

    def test_cancelled_after_dispatch_is_not_restored_to_streaming(self):
        original_refresh = Run.refresh_from_db
        dispatched = False

        class Graph:
            def invoke(self, _state):
                nonlocal dispatched
                dispatched = True

        def refresh(run, *args, **kwargs):
            original_refresh(run, *args, **kwargs)
            if dispatched:
                Run.objects.filter(pk=run.pk).update(status=Run.Status.CANCELLED)

        with patch(
            "lens.datasource.routing.prepare_run_datasources", return_value=True
        ), patch(
            "lens.execution._build_execution_graph", return_value=Graph()
        ), patch.object(
            Run, "refresh_from_db", autospec=True, side_effect=refresh
        ):
            execute_answer_run(self.run)

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.CANCELLED)

    def test_dispatch_error_does_not_overwrite_concurrent_cancellation(self):
        class Graph:
            def invoke(self, state):
                Run.objects.filter(pk=state["run"].pk).update(
                    status=Run.Status.CANCELLED
                )
                raise RuntimeError("dispatch failed")

        with patch(
            "lens.datasource.routing.prepare_run_datasources", return_value=True
        ), patch("lens.execution._build_execution_graph", return_value=Graph()):
            with self.assertRaisesRegex(RuntimeError, "dispatch failed"):
                execute_answer_run(self.run)

        self.run.refresh_from_db()
        self.assertEqual(self.run.status, Run.Status.CANCELLED)

    def test_node_limit_keeps_same_tenant_run_queued(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        self.run.status = Run.Status.RUNNING
        self.run.save(update_fields=["status"])

        second_message = Message.objects.create(
            session=self.session,
            role=Message.Role.USER,
            content="Second question",
            sequence=3,
        )
        queued = Run.objects.create(
            session=self.session,
            input_message=second_message,
            lensnode=self.node,
        )

        with patch(
            "lens.datasource.routing.prepare_run_datasources", return_value=True
        ), patch("lens.execution._build_execution_graph") as build_graph, patch(
            "lens.tasks.enqueue_answer_run_task"
        ) as enqueue:
            execute_answer_run(queued)

        queued.refresh_from_db()
        self.assertEqual(queued.status, Run.Status.QUEUED)
        build_graph.assert_not_called()
        enqueue.assert_called_once()

    def test_cancelled_run_keeps_its_reservation_after_status_changes(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        _, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.CANCELLED)
        message = Message.objects.create(
            session=self.session, role=Message.Role.USER, content="Next question", sequence=3
        )
        queued = Run.objects.create(session=self.session, input_message=message, lensnode=self.node)
        _, admitted = _admit_queued_run(queued)
        self.assertFalse(admitted)
        self.assertTrue(RunTenantReservation.objects.filter(run_uuid=self.run.uuid, released_at__isnull=True).exists())

    def test_reservation_survives_run_deletion(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        _, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)
        run_uuid = self.run.uuid
        Run.objects.filter(pk=self.run.pk).delete()
        self.assertTrue(RunTenantReservation.objects.filter(run_uuid=run_uuid, released_at__isnull=True).exists())

    def test_unlimited_node_does_not_reserve_quota(self):
        _, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)
        self.assertFalse(RunTenantReservation.objects.filter(run_uuid=self.run.uuid).exists())

    def test_requeued_run_with_a_previous_dispatch_cannot_reuse_reserved_slot(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        _, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)
        RunDispatchAttempt.objects.create(run=self.run, lensnode=self.node, dispatch_id=uuid.uuid4())
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED)
        _, admitted = _admit_queued_run(self.run)
        self.assertFalse(admitted)

    def test_requeued_run_does_not_reuse_an_outstanding_reservation(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        _, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED)
        _, admitted = _admit_queued_run(self.run)
        self.assertFalse(admitted)

    def test_requeued_run_can_acquire_a_previously_released_reservation(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        _, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)
        RunTenantReservation.objects.filter(run_uuid=self.run.uuid).update(released_at=timezone.now())
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED)

        _, admitted = _admit_queued_run(self.run)

        self.assertTrue(admitted)
        reservation = RunTenantReservation.objects.get(run_uuid=self.run.uuid, lensnode=self.node)
        self.assertIsNone(reservation.released_at)

    def test_old_execution_failure_cannot_overwrite_a_new_admission(self):
        old_run, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED)
        new_run, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)

        _mark_run_failed(old_run, RuntimeError("old execution failed"), True)

        new_run.refresh_from_db()
        self.assertEqual(new_run.status, Run.Status.RUNNING)
        self.assertEqual(new_run.error, "")

    def test_old_execution_cannot_mark_a_new_admission_streaming(self):
        class Graph:
            def invoke(self, state):
                Run.objects.filter(pk=state["run"].pk).update(status=Run.Status.QUEUED)
                _, admitted = _admit_queued_run(state["run"])
                self.assert_admitted = admitted

        graph = Graph()
        with patch("lens.datasource.routing.prepare_run_datasources", return_value=True), patch(
            "lens.execution._build_execution_graph", return_value=graph
        ):
            execute_answer_run(self.run)

        self.run.refresh_from_db()
        self.assertTrue(graph.assert_admitted)
        self.assertEqual(self.run.status, Run.Status.RUNNING)

    def test_old_execution_cannot_replace_new_admission_dispatch_state(self):
        old_run, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)
        execution = RunExecution.objects.create(
            run=self.run, lensnode=self.node, task="general_chat"
        )
        new_dispatch_id = uuid.uuid4()

        def readmit(_run):
            Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED)
            _, accepted = _admit_queued_run(self.run)
            self.assertTrue(accepted)
            RunExecution.objects.filter(pk=execution.pk).update(dispatch_id=new_dispatch_id)

        with patch("lens.execution.validate_assistant_dispatch", side_effect=readmit), patch(
            "lens.execution.validate_run_dispatch"
        ), patch("lens.execution.get_run_document_attachments", return_value=[]), patch(
            "lens.execution.dispatch_run_to_lensnode"
        ) as dispatch:
            with self.assertRaises(RunAdmissionSuperseded):
                _lensnode_dispatch({"run": old_run})

        execution.refresh_from_db()
        self.assertEqual(execution.dispatch_id, new_dispatch_id)
        dispatch.assert_not_called()

    def test_old_execution_cannot_replace_new_admission_step(self):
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

    def test_rebinding_to_unlimited_node_cannot_bypass_outstanding_reservation(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        _, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)
        other_node = LensNode.objects.create(name="Other node")
        Run.objects.filter(pk=self.run.pk).update(status=Run.Status.QUEUED, lensnode=other_node)
        rebound = Run.objects.get(pk=self.run.pk)
        _, admitted = _admit_queued_run(rebound)
        self.assertFalse(admitted)

    def test_cancel_before_dispatch_releases_reservation(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        _, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)
        view = RunViewSet()
        with patch.object(view, "get_object", return_value=self.run), patch.object(
            view, "get_serializer_context", return_value={}
        ), patch("lens.views.sessions.RunSerializer", return_value=SimpleNamespace(data={})), patch(
            "lens.views.sessions.cancel_run_on_lensnode"
        ):
            view.cancel(None, uuid=self.run.uuid)
        reservation = RunTenantReservation.objects.get(run_uuid=self.run.uuid)
        self.assertIsNotNone(reservation.released_at)

    def test_failure_before_dispatch_releases_reservation(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        with patch("lens.datasource.routing.prepare_run_datasources", return_value=True), patch(
            "lens.execution._build_execution_graph", side_effect=RuntimeError("failed before dispatch")
        ):
            with self.assertRaisesRegex(RuntimeError, "failed before dispatch"):
                execute_answer_run(self.run)
        reservation = RunTenantReservation.objects.get(run_uuid=self.run.uuid)
        self.assertIsNotNone(reservation.released_at)

    def test_cancel_after_dispatch_keeps_reservation(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        _, admitted = _admit_queued_run(self.run)
        self.assertTrue(admitted)
        RunDispatchAttempt.objects.create(run=self.run, lensnode=self.node, dispatch_id=uuid.uuid4())
        view = RunViewSet()
        with patch.object(view, "get_object", return_value=self.run), patch.object(
            view, "get_serializer_context", return_value={}
        ), patch("lens.views.sessions.RunSerializer", return_value=SimpleNamespace(data={})), patch(
            "lens.views.sessions.cancel_run_on_lensnode"
        ):
            view.cancel(None, uuid=self.run.uuid)
        reservation = RunTenantReservation.objects.get(run_uuid=self.run.uuid)
        self.assertIsNone(reservation.released_at)

    def test_cancelling_undispatched_child_releases_its_reservation(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        message = Message.objects.create(
            session=self.session, role=Message.Role.USER, content="Child", sequence=3
        )
        child = Run.objects.create(
            session=self.session, input_message=message, lensnode=self.node, parent_run=self.run
        )
        _, admitted = _admit_queued_run(child)
        self.assertTrue(admitted)

        cancel_descendant_runs(self.run)

        child.refresh_from_db()
        reservation = RunTenantReservation.objects.get(run_uuid=child.uuid)
        self.assertEqual(child.status, Run.Status.CANCELLED)
        self.assertIsNotNone(reservation.released_at)

    def test_cancelling_dispatched_child_keeps_its_reservation(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        message = Message.objects.create(
            session=self.session, role=Message.Role.USER, content="Child", sequence=3
        )
        child = Run.objects.create(
            session=self.session, input_message=message, lensnode=self.node, parent_run=self.run
        )
        _, admitted = _admit_queued_run(child)
        self.assertTrue(admitted)
        RunDispatchAttempt.objects.create(run=child, lensnode=self.node, dispatch_id=uuid.uuid4())

        cancel_descendant_runs(self.run)

        child.refresh_from_db()
        reservation = RunTenantReservation.objects.get(run_uuid=child.uuid)
        self.assertEqual(child.status, Run.Status.CANCELLED)
        self.assertIsNone(reservation.released_at)

    def test_cancelling_descendants_traverses_terminal_intermediate_run(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        child_message = Message.objects.create(
            session=self.session, role=Message.Role.USER, content="Child", sequence=3
        )
        child = Run.objects.create(
            session=self.session, input_message=child_message, lensnode=self.node,
            parent_run=self.run, status=Run.Status.DONE,
        )
        grandchild_message = Message.objects.create(
            session=self.session, role=Message.Role.USER, content="Grandchild", sequence=5
        )
        grandchild = Run.objects.create(
            session=self.session, input_message=grandchild_message, lensnode=self.node,
            parent_run=child,
        )
        _, admitted = _admit_queued_run(grandchild)
        self.assertTrue(admitted)

        cancelled = cancel_descendant_runs(self.run)

        grandchild.refresh_from_db()
        self.assertEqual([run.pk for run in cancelled], [grandchild.pk])
        self.assertEqual(grandchild.status, Run.Status.CANCELLED)
        self.assertIsNotNone(RunTenantReservation.objects.get(run_uuid=grandchild.uuid).released_at)

    def test_cancelling_descendant_does_not_overwrite_concurrent_completion(self):
        message = Message.objects.create(
            session=self.session, role=Message.Role.USER, content="Child", sequence=3
        )
        child = Run.objects.create(
            session=self.session, input_message=message, lensnode=self.node,
            parent_run=self.run, status=Run.Status.RUNNING,
        )
        waiting_for_child = Event()

        def observe_query(execute, sql, params, many, context):
            if '"lens_run"' in sql and ("FOR UPDATE" in sql or sql.startswith('UPDATE "lens_run"')):
                waiting_for_child.set()
            return execute(sql, params, many, context)

        def cancel():
            close_old_connections()
            try:
                with connection.execute_wrapper(observe_query):
                    return cancel_descendant_runs(self.run)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                locked_child = Run.objects.select_for_update().get(pk=child.pk)
                future = pool.submit(cancel)
                self.assertTrue(waiting_for_child.wait(15))
                locked_child.status = Run.Status.DONE
                locked_child.save(update_fields=["status"])
            cancelled = future.result(timeout=20)

        child.refresh_from_db()
        self.assertEqual(child.status, Run.Status.DONE)
        self.assertEqual(cancelled, [])

    def test_competing_runs_cannot_take_the_last_slot(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        message = Message.objects.create(
            session=self.session,
            role=Message.Role.USER,
            content="Second question",
            sequence=3,
        )
        other = Run.objects.create(
            session=self.session, input_message=message, lensnode=self.node
        )
        barrier = Barrier(2)
        calls = []
        calls_lock = Lock()

        def prepare(_run):
            barrier.wait(timeout=10)
            return True

        class Graph:
            def invoke(self, state):
                with calls_lock:
                    calls.append(state["run"].pk)

        def deliver(run_id):
            close_old_connections()
            try:
                execute_answer_run(
                    Run.objects.select_related("session__assistant").get(pk=run_id)
                )
            finally:
                close_old_connections()

        with patch(
            "lens.datasource.routing.prepare_run_datasources", side_effect=prepare
        ), patch("lens.execution._build_execution_graph", return_value=Graph()), patch(
            "lens.tasks.enqueue_answer_run_task"
        ) as enqueue:
            with ThreadPoolExecutor(max_workers=2) as executor:
                list(executor.map(deliver, [self.run.pk, other.pk]))

        self.assertEqual(len(calls), 1)
        self.assertEqual(
            set(
                Run.objects.filter(pk__in=[self.run.pk, other.pk]).values_list(
                    "status", flat=True
                )
            ),
            {Run.Status.QUEUED, Run.Status.STREAMING},
        )
        enqueue.assert_called_once()

    def test_other_tenant_has_independent_capacity(self):
        first_tenant = Tenant.objects.create(name="First", slug="first-admission")
        second_tenant = Tenant.objects.create(name="Second", slug="second-admission")
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        self.run.tenant = first_tenant
        self.run.status = Run.Status.RUNNING
        self.run.save(update_fields=["tenant", "status"])
        self.session.tenant = second_tenant
        self.session.save(update_fields=["tenant"])
        message = Message.objects.create(
            session=self.session,
            role=Message.Role.USER,
            content="Other tenant",
            sequence=3,
        )
        other = Run.objects.create(
            session=self.session,
            input_message=message,
            lensnode=self.node,
            tenant=second_tenant,
        )

        with patch(
            "lens.datasource.routing.prepare_run_datasources", return_value=True
        ), patch("lens.execution._build_execution_graph"):
            execute_answer_run(other)

        other.refresh_from_db()
        self.assertEqual(other.status, Run.Status.STREAMING)

    def test_awaiting_recovery_keeps_slot(self):
        self.node.tenant_concurrency_limit = 1
        self.node.save(update_fields=["tenant_concurrency_limit"])
        self.run.status = Run.Status.RUNNING
        self.run.resume_by = timezone.now() + timedelta(minutes=1)
        self.run.save(update_fields=["status", "resume_by"])
        message = Message.objects.create(
            session=self.session,
            role=Message.Role.USER,
            content="Next question",
            sequence=3,
        )
        queued = Run.objects.create(
            session=self.session, input_message=message, lensnode=self.node
        )

        with patch(
            "lens.datasource.routing.prepare_run_datasources", return_value=True
        ), patch("lens.execution._build_execution_graph") as build_graph, patch(
            "lens.tasks.enqueue_answer_run_task"
        ):
            execute_answer_run(queued)
            queued.refresh_from_db()
            self.assertEqual(queued.status, Run.Status.QUEUED)
            build_graph.assert_not_called()
