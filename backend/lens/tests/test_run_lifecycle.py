import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from datetime import timedelta
from threading import Event
from unittest import skipUnless
from unittest.mock import AsyncMock, patch

from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from lens.consumers import LensNodeConsumer
from lens.execution import _admit_queued_run
from lens.models import (
    Assistant,
    LensNode,
    Run,
    RunDispatchAttempt,
    RunExecution,
    RunStep,
    RunTenantReservation,
    Session,
)
from lens.runtime_capabilities import CAPABILITY_LABEL
from lens.runtime_catalog import CODEX, CODEX_CONNECTION
from lens.runtime_events import public_step_detail
from lens.services import (
    acknowledge_run_admitted,
    acknowledge_run_checkpoint_ready,
    create_execution_run,
    fail_active_runs_for_lensnode,
    finish_lensnode_run,
    mark_active_runs_awaiting_resume,
    record_run_dispatch_attempt,
    release_undispatched_run_reservations,
    reconcile_lensnode_active_runs,
    record_lensnode_run_activity,
    record_lensnode_run_event,
    resume_awaiting_run,
    resume_awaiting_runs_for_lensnode,
    touch_run_activity,
)
from lens.tasks import (
    _run_is_stale,
    confirm_reconcile_orphan,
    expire_awaiting_run,
    lensnode_cleanup_task,
)
from lens.tests.runtime_fixtures import runtime_node

User = get_user_model()


class RunLifecycleTests(TransactionTestCase):
    def setUp(self):
        expiration_patcher = patch(
            "lens.tasks.expire_awaiting_run.apply_async"
        )
        self.expiration_apply_async = expiration_patcher.start()
        self.addCleanup(expiration_patcher.stop)
        self.user = User.objects.create_user(
            username="rl-user",
            email="rl-user@example.com",
            password="pass12345",
        )
        self.lensnode = runtime_node(
            name="Local LensNode",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            workspace_path="/workspace",
            labels={"run_checkpoint_resume": True},
        )
        self.assistant = Assistant.objects.create(
            name="Code Advisor",
            slug="code-advisor",
            lensnode=self.lensnode,
            selected_task="knowledge_qa",
        )
        self.session = Session.objects.create(
            assistant=self.assistant, user=self.user
        )

    def _run(self, status, started_delta, activity_delta):
        """Create a run with explicit status and timestamps."""

        run = create_execution_run(
            session=self.session, question="q", enqueue=False
        )
        now = timezone.now()
        Run.objects.filter(pk=run.pk).update(
            status=status,
            started_at=now - started_delta,
            last_activity_at=(
                None if activity_delta is None else now - activity_delta
            ),
        )
        run.refresh_from_db()
        return run

    def _mark_execution_running(self, run):
        """Mark a fixture as admitted by its LensNode."""

        run.execution.status = RunExecution.Status.RUNNING
        run.execution.admitted_at = timezone.now()
        run.execution.save(update_fields=["status", "admitted_at"])

    def _acp_run(self):
        """Create an admitted ACP Run missing a checkpoint."""
        entry = self.lensnode.labels[CAPABILITY_LABEL][0]
        self.lensnode.labels[CAPABILITY_LABEL] = [entry, {**entry, "runtime_id": CODEX}]
        self.lensnode.save(update_fields=["labels"])
        self.assistant.runtime_connection_id = CODEX_CONNECTION
        self.assistant.save(update_fields=["runtime_connection"])
        run = self._run(Run.Status.STREAMING, timedelta(minutes=5), timedelta(minutes=5))
        self._mark_execution_running(run)
        return run

    def _confirm_reconcile_orphan(self, run):
        """Confirm the currently observed generation of a Run."""

        run.refresh_from_db()
        return confirm_reconcile_orphan(
            str(run.uuid),
            expected_lensnode_uuid=str(run.lensnode.uuid),
            expected_connection_id=run.lensnode.connection_id,
            expected_admission_id=str(run.admission_id) if run.admission_id else None,
            expected_dispatch_id=str(run.execution.dispatch_id) if run.execution.dispatch_id else None,
            expected_last_activity_at=run.last_activity_at.isoformat() if run.last_activity_at else None,
        )

    def _reserve_run(self, run, dispatched=False):
        """Create a held tenant slot, optionally proving node delivery."""

        RunTenantReservation.objects.create(
            run_uuid=run.uuid,
            lensnode=self.lensnode,
            tenant=run.tenant,
        )
        if dispatched:
            RunDispatchAttempt.objects.create(
                run=run,
                lensnode=self.lensnode,
                dispatch_id=uuid.uuid4(),
            )

    def test_touch_run_activity_throttles(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(seconds=60),
            timedelta(seconds=3),
        )
        before = run.last_activity_at
        touch_run_activity(run.pk)
        run.refresh_from_db()
        self.assertEqual(run.last_activity_at, before)  # fresh -> no write

        Run.objects.filter(pk=run.pk).update(
            last_activity_at=timezone.now() - timedelta(seconds=30)
        )
        touch_run_activity(run.pk)
        run.refresh_from_db()
        self.assertLess(
            (timezone.now() - run.last_activity_at).total_seconds(), 5
        )

    def test_record_run_event_drops_late_event_for_terminal_run(self):
        run = self._run(
            Run.Status.FAILED,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )

        step = record_lensnode_run_event(
            run.uuid, "retrieval", "running", {"message": "late"}
        )

        self.assertIsNone(step)
        self.assertEqual(run.steps.count(), 0)

    def test_record_run_event_persists_for_active_run(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(seconds=10),
            timedelta(seconds=10),
        )

        step = record_lensnode_run_event(
            run.uuid, "retrieval", "running", {"message": "progress"}
        )

        self.assertIsNotNone(step)
        self.assertEqual(run.steps.count(), 1)

    def test_plan_event_history_exposes_the_server_observation_time(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(seconds=10),
            timedelta(seconds=10),
        )
        observed_at = timezone.now().replace(microsecond=123000)
        detail = {
            "event_type": "plan.updated",
            "visibility": "user",
            "payload": {"revision": 1, "steps": []},
            "_plan_observed_at": "2000-01-01T00:00:00+00:00",
        }
        with patch("lens.services.timezone.now", return_value=observed_at):
            step = record_lensnode_run_event(run.uuid, "general_chat", "running", detail)
        step.refresh_from_db()

        events = public_step_detail(step.detail)["events"]
        self.assertEqual(events[0]["ts"], observed_at.isoformat(timespec="milliseconds"))
        self.assertNotIn("_plan_observed_at", events[0])
        self.assertNotIn("ts", public_step_detail({"events": [{**detail, "_plan_observed_at": "invalid"}]})["events"][0])

    def test_record_run_activity_refreshes_active_run(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=10),
            timedelta(minutes=10),
        )
        dispatch_id = uuid.uuid4()
        run.execution.dispatch_id = dispatch_id
        run.execution.status = RunExecution.Status.RUNNING
        run.execution.save(update_fields=["dispatch_id", "status"])

        self.assertTrue(
            record_lensnode_run_activity(
                run.uuid, dispatch_id, self.lensnode.uuid
            )
        )

        run.refresh_from_db()
        self.assertLess(
            (timezone.now() - run.last_activity_at).total_seconds(), 5
        )

    def test_record_run_activity_rejects_stale_dispatch_and_wrong_node(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=10),
            timedelta(minutes=10),
        )
        dispatch_id = uuid.uuid4()
        run.execution.dispatch_id = dispatch_id
        run.execution.status = RunExecution.Status.RUNNING
        run.execution.save(update_fields=["dispatch_id", "status"])
        other_lensnode = runtime_node(
            name="Other LensNode",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            workspace_path="/other-workspace",
        )

        self.assertFalse(
            record_lensnode_run_activity(
                run.uuid, uuid.uuid4(), self.lensnode.uuid
            )
        )
        self.assertFalse(
            record_lensnode_run_activity(
                run.uuid, dispatch_id, other_lensnode.uuid
            )
        )

    def test_record_run_activity_rejects_terminal_run(self):
        run = self._run(
            Run.Status.FAILED,
            timedelta(minutes=10),
            timedelta(minutes=10),
        )
        dispatch_id = uuid.uuid4()
        run.execution.dispatch_id = dispatch_id
        run.execution.status = RunExecution.Status.RUNNING
        run.execution.save(update_fields=["dispatch_id", "status"])

        self.assertFalse(
            record_lensnode_run_activity(
                run.uuid, dispatch_id, self.lensnode.uuid
            )
        )

    def test_finish_lensnode_run_persists_awaiting_user_input(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(seconds=10),
            timedelta(seconds=10),
        )
        request = {
            "request_id": "clarification-1",
            "question": "Which environment should I inspect?",
            "reason": "ambiguous_scope",
            "answer_type": "text",
        }

        finish_lensnode_run(
            run.uuid,
            Run.Status.AWAITING_USER_INPUT,
            outcome=Run.Outcome.BLOCKED,
            termination_detail={
                "reason": "needs_user_input",
                "request": request,
            },
        )

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.AWAITING_USER_INPUT)
        self.assertEqual(run.termination_detail["reason"], "needs_user_input")
        self.assertEqual(run.execution.status, RunExecution.Status.COMPLETED)

    def test_first_running_event_marks_dispatched_execution_admitted(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(seconds=10),
            timedelta(seconds=10),
        )
        run.execution.status = RunExecution.Status.DISPATCHED
        run.execution.save(update_fields=["status"])

        record_lensnode_run_event(
            run.uuid,
            "retrieval",
            "running",
            {"message": "accepted"},
        )

        run.execution.refresh_from_db()
        self.assertEqual(
            run.execution.status,
            RunExecution.Status.RUNNING,
        )
        self.assertIsNotNone(run.execution.admitted_at)

    def test_queued_running_event_does_not_mark_execution_admitted(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(seconds=10),
            timedelta(seconds=10),
        )
        run.execution.status = RunExecution.Status.DISPATCHED
        run.execution.save(update_fields=["status"])

        record_lensnode_run_event(
            run.uuid,
            "retrieval",
            "running",
            {
                "queue_state": "QUEUED",
                "message": "Waiting for LensNode execution capacity.",
            },
        )

        run.execution.refresh_from_db()
        self.assertEqual(
            run.execution.status,
            RunExecution.Status.DISPATCHED,
        )
        self.assertIsNone(run.execution.admitted_at)

    def test_stale_dispatch_acknowledgements_are_ignored(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(seconds=10),
            timedelta(seconds=10),
        )
        current_dispatch_id = uuid.uuid4()
        run.execution.status = RunExecution.Status.DISPATCHED
        run.execution.dispatch_id = current_dispatch_id
        run.execution.save(update_fields=["status", "dispatch_id"])

        admitted = acknowledge_run_admitted(
            run.uuid,
            uuid.uuid4(),
            self.lensnode.uuid,
        )
        checkpoint_ready = acknowledge_run_checkpoint_ready(
            run.uuid,
            uuid.uuid4(),
            self.lensnode.uuid,
        )

        run.execution.refresh_from_db()
        self.assertFalse(admitted)
        self.assertFalse(checkpoint_ready)
        self.assertEqual(
            run.execution.status,
            RunExecution.Status.DISPATCHED,
        )
        self.assertIsNone(run.execution.admitted_at)
        self.assertIsNone(run.execution.checkpoint_ready_at)

    def test_consumer_routes_admission_protocol_frames(self):
        consumer = LensNodeConsumer()
        consumer._handle_run_admitted = AsyncMock()
        consumer._handle_run_checkpoint_ready = AsyncMock()
        admitted_frame = {
            "type": "run_admitted",
            "run_uuid": str(uuid.uuid4()),
            "dispatch_id": str(uuid.uuid4()),
        }
        checkpoint_frame = {
            "type": "run_checkpoint_ready",
            "run_uuid": str(uuid.uuid4()),
            "dispatch_id": str(uuid.uuid4()),
        }

        async_to_sync(consumer.receive_json)(admitted_frame)
        async_to_sync(consumer.receive_json)(checkpoint_frame)

        consumer._handle_run_admitted.assert_awaited_once_with(
            admitted_frame
        )
        consumer._handle_run_checkpoint_ready.assert_awaited_once_with(
            checkpoint_frame
        )

    def test_consumer_routes_activity_heartbeat_as_admission_frame(self):
        consumer = LensNodeConsumer()
        consumer.lensnode = self.lensnode
        with patch("lens.consumers.record_lensnode_run_activity") as record_activity:
            frame = {
                "type": "run_admitted",
                "run_uuid": str(uuid.uuid4()),
                "dispatch_id": str(uuid.uuid4()),
                "activity_heartbeat": True,
            }
            async_to_sync(consumer._handle_run_admitted)(frame)

        record_activity.assert_called_once_with(
            uuid.UUID(frame["run_uuid"]), frame["dispatch_id"], self.lensnode.uuid
        )

    def test_current_dispatch_acknowledgements_are_idempotent(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(seconds=10),
            timedelta(seconds=10),
        )
        dispatch_id = uuid.uuid4()
        run.execution.status = RunExecution.Status.DISPATCHED
        run.execution.dispatch_id = dispatch_id
        run.execution.save(update_fields=["status", "dispatch_id"])

        self.assertTrue(
            acknowledge_run_admitted(
                run.uuid,
                dispatch_id,
                self.lensnode.uuid,
            )
        )
        self.assertTrue(
            acknowledge_run_checkpoint_ready(
                run.uuid,
                dispatch_id,
                self.lensnode.uuid,
            )
        )
        run.execution.refresh_from_db()
        admitted_at = run.execution.admitted_at
        checkpoint_ready_at = run.execution.checkpoint_ready_at

        self.assertTrue(
            acknowledge_run_admitted(
                run.uuid,
                dispatch_id,
                self.lensnode.uuid,
            )
        )
        self.assertTrue(
            acknowledge_run_checkpoint_ready(
                run.uuid,
                dispatch_id,
                self.lensnode.uuid,
            )
        )

        run.execution.refresh_from_db()
        self.assertEqual(
            run.execution.status,
            RunExecution.Status.RUNNING,
        )
        self.assertEqual(run.execution.admitted_at, admitted_at)
        self.assertEqual(
            run.execution.checkpoint_ready_at,
            checkpoint_ready_at,
        )

    def test_checkpoint_ready_before_admission_records_both_states(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(seconds=10),
            timedelta(seconds=10),
        )
        dispatch_id = uuid.uuid4()
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        run.execution.status = RunExecution.Status.DISPATCHED
        run.execution.dispatch_id = dispatch_id
        run.execution.save(update_fields=["status", "dispatch_id"])

        acknowledged = acknowledge_run_checkpoint_ready(
            run.uuid,
            dispatch_id,
            self.lensnode.uuid,
        )

        run.refresh_from_db()
        run.execution.refresh_from_db()
        self.assertTrue(acknowledged)
        self.assertEqual(
            run.execution.status,
            RunExecution.Status.RUNNING,
        )
        self.assertIsNotNone(run.execution.admitted_at)
        self.assertIsNotNone(run.execution.checkpoint_ready_at)
        self.assertIsNone(run.resume_by)

    def test_dispatch_acknowledgement_from_wrong_lensnode_is_ignored(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(seconds=10),
            timedelta(seconds=10),
        )
        dispatch_id = uuid.uuid4()
        run.execution.status = RunExecution.Status.DISPATCHED
        run.execution.dispatch_id = dispatch_id
        run.execution.save(update_fields=["status", "dispatch_id"])
        other_lensnode = runtime_node(
            name="Other LensNode",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            workspace_path="/other-workspace",
        )

        acknowledged = acknowledge_run_checkpoint_ready(
            run.uuid,
            dispatch_id,
            other_lensnode.uuid,
        )

        run.execution.refresh_from_db()
        self.assertFalse(acknowledged)
        self.assertEqual(
            run.execution.status,
            RunExecution.Status.DISPATCHED,
        )
        self.assertIsNone(run.execution.admitted_at)
        self.assertIsNone(run.execution.checkpoint_ready_at)

    def test_first_resume_event_acknowledges_node_admission(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(seconds=10),
            timedelta(seconds=10),
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])

        record_lensnode_run_event(
            run.uuid,
            "retrieval",
            "running",
            {"message": "accepted"},
        )

        run.refresh_from_db()
        self.assertIsNone(run.resume_by)

    def test_idle_reaper_fails_silent_run(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=10),
            timedelta(minutes=10),
        )

        with patch("lens.tasks.cancel_run_on_lensnode") as cancel_run:
            lensnode_cleanup_task()

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.error, "LENS_RUN_TIMEOUT")
        cancel_run.assert_called_once()
        self.assertEqual(cancel_run.call_args.args[0].pk, run.pk)

    def test_idle_reaper_cancels_only_stale_active_run_once(self):
        stale = self._run(
            Run.Status.STREAMING, timedelta(minutes=10), timedelta(minutes=10)
        )
        fresh = self._run(
            Run.Status.STREAMING, timedelta(minutes=10), timedelta(seconds=5)
        )
        finished = self._run(
            Run.Status.DONE, timedelta(minutes=10), timedelta(minutes=10)
        )

        with patch("lens.tasks.cancel_run_on_lensnode") as cancel_run:
            lensnode_cleanup_task()
            lensnode_cleanup_task()

        self.assertEqual([call.args[0].pk for call in cancel_run.call_args_list], [stale.pk])
        fresh.refresh_from_db()
        finished.refresh_from_db()
        self.assertEqual(fresh.status, Run.Status.STREAMING)
        self.assertEqual(finished.status, Run.Status.DONE)

    def test_idle_reaper_fails_queued_execution_snapshot(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=10),
            timedelta(minutes=10),
        )
        self.assertEqual(run.execution.status, RunExecution.Status.QUEUED)

        lensnode_cleanup_task()

        run.refresh_from_db()
        run.execution.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.execution.status, RunExecution.Status.FAILED)
        self.assertIsNotNone(run.execution.finished_at)

    def test_idle_reaper_keeps_long_but_active_run(self):
        # Long-running (90 min, past the old 1h cap) but still streaming
        # output a few seconds ago: it must survive on activity alone.
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=90),
            timedelta(seconds=5),
        )

        lensnode_cleanup_task()

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)

    def test_idle_reaper_rechecks_status_after_stale_scan(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=10),
            timedelta(minutes=10),
        )
        calls = {"count": 0}

        def recheck(current, *args):
            calls["count"] += 1
            result = _run_is_stale(current, *args)
            if calls["count"] == 1:
                Run.objects.filter(pk=run.pk).update(status=Run.Status.DONE)
            return result

        with patch("lens.tasks._run_is_stale", side_effect=recheck), patch(
            "lens.tasks.cancel_run_on_lensnode"
        ) as cancel_run:
            lensnode_cleanup_task()

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.DONE)
        cancel_run.assert_not_called()

    def test_idle_reaper_rechecks_activity_after_stale_scan(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=10),
            timedelta(minutes=10),
        )
        calls = {"count": 0}

        def recheck(current, *args):
            calls["count"] += 1
            result = _run_is_stale(current, *args)
            if calls["count"] == 1:
                Run.objects.filter(pk=run.pk).update(last_activity_at=timezone.now())
            return result

        with patch("lens.tasks._run_is_stale", side_effect=recheck), patch(
            "lens.tasks.cancel_run_on_lensnode"
        ) as cancel_run:
            lensnode_cleanup_task()

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        cancel_run.assert_not_called()

    def test_cleanup_ignores_task_overtime_setting_for_run_reaping(self):
        # The admin "task overtime period" defaults to 600s. It governs node
        # tasks, not Runs: a 17-minute run that is still streaming must not be
        # killed just because the hourly cleanup pass happened to run.
        from lens.models import GlobalSetting

        GlobalSetting.objects.create(key="lensnode.defaults.timeout", value=600)
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=17),
            timedelta(seconds=10),
        )

        lensnode_cleanup_task()

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)

    def test_cleanup_fails_run_past_its_absolute_ceiling(self):
        from lens.models import GlobalSetting

        GlobalSetting.objects.create(
            key="lensnode_cleanup.run_absolute_timeout_s",
            value=600,
        )
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=17),
            timedelta(seconds=10),
        )
        run.execution.run_timeout_s = None
        run.execution.save(update_fields=["run_timeout_s"])

        lensnode_cleanup_task()

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.error, "LENS_RUN_TIMEOUT")

    def test_cleanup_never_reaps_below_the_run_snapshot_budget(self):
        from lens.models import GlobalSetting

        GlobalSetting.objects.create(
            key="lensnode_cleanup.run_absolute_timeout_s",
            value=600,
        )
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=17),
            timedelta(seconds=10),
        )

        lensnode_cleanup_task()

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)

    def test_reconcile_schedules_confirmation_instead_of_failing_inline(self):
        # LensNode redelivers run_done at-least-once through a durable
        # outbox, so a run absent from a fresh hello's active list may just
        # be finishing, not dead — reconcile must not fail it on the spot.
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        run.execution.status = RunExecution.Status.RUNNING
        run.execution.save(update_fields=["status"])

        with patch(
            "lens.tasks.confirm_reconcile_orphan.apply_async"
        ) as apply_async:
            count = reconcile_lensnode_active_runs(self.lensnode.uuid, [])

        run.refresh_from_db()
        self.assertEqual(count, 1)
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertTrue(apply_async.called)
        kwargs = apply_async.call_args.kwargs
        self.assertEqual(kwargs["args"][0], str(run.uuid))
        self.assertIn("countdown", kwargs)

    def test_reconcile_skips_run_already_awaiting_resume(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])

        with patch(
            "lens.tasks.confirm_reconcile_orphan.apply_async"
        ) as apply_async:
            count = reconcile_lensnode_active_runs(self.lensnode.uuid, [])

        self.assertEqual(count, 0)
        apply_async.assert_not_called()

    def test_reconcile_confirmation_is_enqueued_after_commit(self):
        run = self._run(Run.Status.STREAMING, timedelta(minutes=5), timedelta(minutes=5))
        self._mark_execution_running(run)

        with patch("lens.tasks.confirm_reconcile_orphan.apply_async") as apply_async:
            with transaction.atomic():
                self.assertEqual(reconcile_lensnode_active_runs(self.lensnode.uuid, []), 1)
                apply_async.assert_not_called()
            apply_async.assert_called_once()

    def test_reconcile_confirmation_is_not_enqueued_after_rollback(self):
        run = self._run(Run.Status.STREAMING, timedelta(minutes=5), timedelta(minutes=5))
        self._mark_execution_running(run)

        with patch("lens.tasks.confirm_reconcile_orphan.apply_async") as apply_async:
            with self.assertRaisesRegex(RuntimeError, "rollback"):
                with transaction.atomic():
                    reconcile_lensnode_active_runs(self.lensnode.uuid, [])
                    raise RuntimeError("rollback")
            apply_async.assert_not_called()

    def test_reconcile_keeps_claimed_and_defers_fresh_run(self):
        claimed = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=5),
            timedelta(minutes=1),
        )
        fresh = self._run(
            Run.Status.RUNNING,
            timedelta(seconds=10),
            timedelta(seconds=10),
        )
        for run in (claimed, fresh):
            run.execution.status = RunExecution.Status.RUNNING
            run.execution.save(update_fields=["status"])

        with patch(
            "lens.tasks.confirm_reconcile_orphan.apply_async"
        ) as apply_async:
            count = reconcile_lensnode_active_runs(
                self.lensnode.uuid, [str(claimed.uuid)]
            )

        claimed.refresh_from_db()
        fresh.refresh_from_db()
        self.assertEqual(count, 1)
        self.assertEqual(claimed.status, Run.Status.STREAMING)
        self.assertEqual(fresh.status, Run.Status.RUNNING)
        apply_async.assert_called_once()
        kwargs = apply_async.call_args.kwargs
        self.assertEqual(kwargs["args"], [str(fresh.uuid)])
        self.assertGreater(kwargs["countdown"], 40)

    def test_reconcile_skips_fresh_run_on_legacy_node(self):
        self.lensnode.labels.pop("run_checkpoint_resume")
        self.lensnode.save(update_fields=["labels"])
        fresh = self._run(
            Run.Status.RUNNING,
            timedelta(seconds=10),
            timedelta(seconds=10),
        )
        fresh.execution.status = RunExecution.Status.RUNNING
        fresh.execution.save(update_fields=["status"])

        with patch(
            "lens.tasks.confirm_reconcile_orphan.apply_async"
        ) as apply_async:
            count = reconcile_lensnode_active_runs(self.lensnode.uuid, [])

        fresh.refresh_from_db()
        self.assertEqual(count, 0)
        self.assertEqual(fresh.status, Run.Status.RUNNING)
        apply_async.assert_not_called()

    def test_reconcile_skips_run_that_has_not_been_dispatched(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )

        with patch(
            "lens.tasks.confirm_reconcile_orphan.apply_async"
        ) as apply_async:
            count = reconcile_lensnode_active_runs(self.lensnode.uuid, [])

        self.assertEqual(run.execution.status, RunExecution.Status.QUEUED)
        self.assertEqual(count, 0)
        apply_async.assert_not_called()

    def test_confirm_reconcile_orphan_parks_still_running_run(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        self.lensnode.status = LensNode.Status.OFFLINE
        self.lensnode.save(update_fields=["status"])
        self._mark_execution_running(run)

        self._confirm_reconcile_orphan(run)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertIsNotNone(run.resume_by)

    def test_confirm_reconcile_orphan_finalizes_running_steps(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        step = RunStep.objects.create(
            run=run,
            step_type=RunStep.StepType.GENERAL_CHAT,
            sequence=1,
            status=RunStep.Status.RUNNING,
        )
        self._mark_execution_running(run)

        self._confirm_reconcile_orphan(run)

        step.refresh_from_db()
        self.assertEqual(step.status, RunStep.Status.FAILED)

    def test_acp_reconnect_confirms_missing_run_before_resuming_it(self):
        run = self._acp_run()
        with patch("lens.tasks.confirm_reconcile_orphan.apply_async") as confirm:
            self.assertEqual(reconcile_lensnode_active_runs(self.lensnode.uuid, []), 1)
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)

        with patch("lens.services.dispatch_run_to_lensnode") as dispatch:
            confirm_reconcile_orphan(*confirm.call_args.kwargs["args"], **confirm.call_args.kwargs["kwargs"])
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertEqual(run.error, "")
        self.assertIsNotNone(run.resume_by)
        self.assertEqual(run.execution.status, RunExecution.Status.RUNNING)
        dispatch.assert_called_once()
        self.assertEqual(dispatch.call_args.kwargs["resume"], True)
        self.expiration_apply_async.assert_called_once()

    def test_acp_reconnect_keeps_run_reported_active(self):
        run = self._acp_run()
        with patch("lens.tasks.confirm_reconcile_orphan.apply_async") as confirm:
            self.assertEqual(reconcile_lensnode_active_runs(self.lensnode.uuid, [str(run.uuid)]), 0)
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertIsNone(run.resume_by)
        confirm.assert_not_called()

    def test_confirm_reconcile_orphan_skips_recent_resume_activity(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=5),
            timedelta(seconds=1),
        )

        self._confirm_reconcile_orphan(run)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertIsNone(run.resume_by)

    def test_old_orphan_confirmation_does_not_park_a_new_dispatch(self):
        run = self._run(Run.Status.STREAMING, timedelta(minutes=5), timedelta(minutes=5))
        self._mark_execution_running(run)
        run.admission_id = uuid.uuid4()
        run.save(update_fields=["admission_id"])
        run.execution.dispatch_id = uuid.uuid4()
        run.execution.save(update_fields=["dispatch_id"])

        with patch("lens.tasks.confirm_reconcile_orphan.apply_async") as scheduled:
            reconcile_lensnode_active_runs(self.lensnode.uuid, [])
        args = scheduled.call_args.kwargs["args"]
        kwargs = scheduled.call_args.kwargs.get("kwargs", {})
        RunExecution.objects.filter(run=run).update(dispatch_id=uuid.uuid4())

        confirm_reconcile_orphan(*args, **kwargs)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertIsNone(run.resume_by)

    def test_old_orphan_confirmation_does_not_park_a_new_admission(self):
        run = self._run(Run.Status.STREAMING, timedelta(minutes=5), timedelta(minutes=5))
        self._mark_execution_running(run)
        run.admission_id = uuid.uuid4()
        run.save(update_fields=["admission_id"])
        run.execution.dispatch_id = uuid.uuid4()
        run.execution.save(update_fields=["dispatch_id"])

        with patch("lens.tasks.confirm_reconcile_orphan.apply_async") as scheduled:
            reconcile_lensnode_active_runs(self.lensnode.uuid, [])
        args = scheduled.call_args.kwargs["args"]
        kwargs = scheduled.call_args.kwargs.get("kwargs", {})
        Run.objects.filter(pk=run.pk).update(admission_id=uuid.uuid4())

        confirm_reconcile_orphan(*args, **kwargs)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertIsNone(run.resume_by)

    def test_old_orphan_confirmation_ignores_a_new_connection(self):
        run = self._run(Run.Status.STREAMING, timedelta(minutes=5), timedelta(minutes=5))
        self._mark_execution_running(run)
        LensNode.objects.filter(pk=self.lensnode.pk).update(connection_id="old-connection")
        with patch("lens.tasks.confirm_reconcile_orphan.apply_async") as scheduled:
            reconcile_lensnode_active_runs(self.lensnode.uuid, [], connection_id="old-connection")
        args = scheduled.call_args.kwargs["args"]
        kwargs = scheduled.call_args.kwargs["kwargs"]
        LensNode.objects.filter(pk=self.lensnode.pk).update(connection_id="new-connection")

        confirm_reconcile_orphan(*args, **kwargs)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertIsNone(run.resume_by)

    def test_old_orphan_confirmation_ignores_later_active_report(self):
        run = self._run(Run.Status.STREAMING, timedelta(minutes=10), timedelta(minutes=10))
        self._mark_execution_running(run)
        LensNode.objects.filter(pk=self.lensnode.pk).update(connection_id="same-connection")
        with patch("lens.tasks.confirm_reconcile_orphan.apply_async") as scheduled:
            reconcile_lensnode_active_runs(self.lensnode.uuid, [], connection_id="same-connection")
        args = scheduled.call_args.kwargs["args"]
        kwargs = scheduled.call_args.kwargs["kwargs"]
        reconcile_lensnode_active_runs(self.lensnode.uuid, [str(run.uuid)], connection_id="same-connection")
        run.refresh_from_db()
        self.assertGreater(run.last_activity_at, timezone.now() - timedelta(seconds=5))

        later = timezone.now() + timedelta(minutes=2)
        with patch("lens.tasks.timezone.now", return_value=later):
            confirm_reconcile_orphan(*args, **kwargs)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertIsNone(run.resume_by)

    def test_unpinned_legacy_orphan_confirmation_does_not_change_run(self):
        run = self._run(Run.Status.STREAMING, timedelta(minutes=5), timedelta(minutes=5))
        self._mark_execution_running(run)

        confirm_reconcile_orphan(str(run.uuid))

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertIsNone(run.resume_by)

    @skipUnless(connection.vendor == "postgresql", "Row-lock concurrency requires PostgreSQL")
    def test_orphan_confirmation_waits_for_a_new_dispatch(self):
        run = self._run(Run.Status.STREAMING, timedelta(minutes=5), timedelta(minutes=5))
        self._mark_execution_running(run)
        run.execution.dispatch_id = uuid.uuid4()
        run.execution.save(update_fields=["dispatch_id"])
        with patch("lens.tasks.confirm_reconcile_orphan.apply_async") as scheduled:
            reconcile_lensnode_active_runs(self.lensnode.uuid, [])
        args = scheduled.call_args.kwargs["args"]
        kwargs = scheduled.call_args.kwargs["kwargs"]
        waiting = Event()

        def observe_query(execute, sql, params, many, context):
            if 'FROM "lens_run"' in sql and "FOR UPDATE" in sql:
                waiting.set()
            return execute(sql, params, many, context)

        def confirm():
            close_old_connections()
            try:
                with connection.execute_wrapper(observe_query):
                    confirm_reconcile_orphan(*args, **kwargs)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Run.objects.select_for_update().get(pk=run.pk)
                future = pool.submit(confirm)
                self.assertTrue(waiting.wait(15), "confirmation did not reach the Run lock")
                RunExecution.objects.filter(run=run).update(dispatch_id=uuid.uuid4())
            future.result(timeout=20)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertIsNone(run.resume_by)

    def test_mark_active_runs_awaiting_resume_finalizes_steps(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        step = RunStep.objects.create(
            run=run,
            step_type=RunStep.StepType.GENERAL_CHAT,
            sequence=1,
            status=RunStep.Status.RUNNING,
        )

        mark_active_runs_awaiting_resume(self.lensnode.uuid)

        run.refresh_from_db()
        step.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertIsNotNone(run.resume_by)
        self.assertEqual(step.status, RunStep.Status.FAILED)
        self.expiration_apply_async.assert_called_once()

    def test_mark_active_runs_awaiting_resume_skips_terminal_runs(self):
        done = self._run(
            Run.Status.DONE,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )

        mark_active_runs_awaiting_resume(self.lensnode.uuid)

        done.refresh_from_db()
        self.assertEqual(done.status, Run.Status.DONE)

    def test_disconnect_grace_parks_admitted_acp_and_unstarted_work_awaiting_resume(self):
        admitted = self._acp_run()
        pending = self._acp_run()
        RunExecution.objects.filter(run=pending).update(status=RunExecution.Status.DISPATCHED, admitted_at=None)

        mark_active_runs_awaiting_resume(self.lensnode.uuid)

        admitted.refresh_from_db()
        self.assertEqual(admitted.status, Run.Status.RUNNING)
        self.assertEqual(admitted.error, "")
        self.assertIsNotNone(admitted.resume_by)
        self.assertEqual(admitted.execution.status, RunExecution.Status.RUNNING)
        pending.refresh_from_db()
        self.assertEqual(pending.status, Run.Status.RUNNING)
        self.assertIsNotNone(pending.resume_by)
        self.assertEqual(pending.execution.status, RunExecution.Status.DISPATCHED)
        self.assertEqual(self.expiration_apply_async.call_count, 2)

    def test_disconnect_without_node_checkpoints_finalizes_acp_execution(self):
        run = self._acp_run()
        self.lensnode.labels = {}
        self.lensnode.save(update_fields=["labels"])

        mark_active_runs_awaiting_resume(self.lensnode.uuid)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertIsNone(run.resume_by)
        self.assertEqual(run.execution.status, RunExecution.Status.FAILED)

    def test_reconnect_resumes_previously_parked_acp(self):
        run = self._acp_run()
        Run.objects.filter(pk=run.pk).update(
            status=Run.Status.RUNNING, resume_by=timezone.now() + timedelta(minutes=5)
        )
        with patch("lens.services.dispatch_run_to_lensnode") as dispatch:
            self.assertTrue(resume_awaiting_run(run.pk))

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertIsNotNone(run.resume_by)
        dispatch.assert_called_once()
        self.assertEqual(dispatch.call_args.kwargs["resume"], True)

    def test_reconnect_fails_previously_parked_acp_without_checkpoint_resume(self):
        run = self._acp_run()
        Run.objects.filter(pk=run.pk).update(
            status=Run.Status.RUNNING, resume_by=timezone.now() + timedelta(minutes=5)
        )
        self.lensnode.labels = {}
        self.lensnode.save(update_fields=["labels"])
        with patch("lens.services.dispatch_run_to_lensnode") as dispatch:
            self.assertFalse(resume_awaiting_run(run.pk))
            resume_awaiting_runs_for_lensnode(self.lensnode.uuid)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.error, "LENSNODE_RESUME_UNSUPPORTED")
        self.assertIsNone(run.resume_by)
        self.assertEqual(run.execution.status, RunExecution.Status.FAILED)
        dispatch.assert_not_called()

    def test_awaiting_resume_expiration_is_not_scheduled_after_rollback(self):
        run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))

        with self.assertRaisesRegex(RuntimeError, "rollback"), transaction.atomic():
            mark_active_runs_awaiting_resume(self.lensnode.uuid)
            self.expiration_apply_async.assert_not_called()
            raise RuntimeError("rollback")

        run.refresh_from_db()
        self.assertIsNone(run.resume_by)
        self.expiration_apply_async.assert_not_called()

    def test_resume_awaiting_runs_redispatch(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        self._mark_execution_running(run)

        with patch(
            "lens.services.dispatch_run_to_lensnode"
        ) as dispatch:
            count = resume_awaiting_runs_for_lensnode(
                self.lensnode.uuid
            )

        run.refresh_from_db()
        self.assertEqual(count, 1)
        self.assertEqual(dispatch.call_count, 1)
        args, kwargs = dispatch.call_args
        self.assertEqual(str(args[0].uuid), str(run.uuid))
        self.assertEqual(kwargs["resume"], True)
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertIsNotNone(run.resume_by)

    def test_superseded_hello_cannot_resume_a_run(self):
        run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        self._mark_execution_running(run)
        self.lensnode.connection_id = "new-connection"
        self.lensnode.save(update_fields=["connection_id"])

        with patch("lens.services.dispatch_run_to_lensnode") as dispatch:
            count = resume_awaiting_runs_for_lensnode(
                self.lensnode.uuid, [], connection_id="old-connection"
            )

        run.refresh_from_db()
        self.assertEqual(count, 0)
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertIsNotNone(run.resume_by)
        dispatch.assert_not_called()

    def test_current_hello_can_resume_a_run(self):
        run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        self._mark_execution_running(run)
        self.lensnode.connection_id = "current-connection"
        self.lensnode.save(update_fields=["connection_id"])

        with patch("lens.services.dispatch_run_to_lensnode") as dispatch:
            count = resume_awaiting_runs_for_lensnode(
                self.lensnode.uuid, [], connection_id="current-connection"
            )

        self.assertEqual(count, 1)
        dispatch.assert_called_once()

    @skipUnless(connection.vendor == "postgresql", "PostgreSQL row locks required")
    def test_resume_waits_for_connection_handover(self):
        run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        self._mark_execution_running(run)
        self.lensnode.connection_id = "old-connection"
        self.lensnode.save(update_fields=["connection_id"])
        started = Event()

        def recover():
            close_old_connections()
            try:
                started.set()
                return resume_awaiting_runs_for_lensnode(
                    self.lensnode.uuid, [], connection_id="old-connection"
                )
            finally:
                close_old_connections()

        with patch("lens.services.dispatch_run_to_lensnode") as dispatch, ThreadPoolExecutor() as executor:
            with transaction.atomic():
                node = LensNode.objects.select_for_update(no_key=True).get(pk=self.lensnode.pk)
                future = executor.submit(recover)
                self.assertTrue(started.wait(5))
                with self.assertRaises(FutureTimeoutError):
                    future.result(timeout=0.5)
                node.connection_id = "new-connection"
                node.save(update_fields=["connection_id"])
            self.assertEqual(future.result(timeout=5), 0)
            dispatch.assert_not_called()

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertIsNotNone(run.resume_by)

    def test_manual_resume_redispatches_only_the_selected_run(self):
        selected = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        selected.resume_by = timezone.now() + timedelta(hours=1)
        selected.save(update_fields=["resume_by"])
        self._mark_execution_running(selected)
        other = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        other.resume_by = timezone.now() + timedelta(hours=1)
        other.save(update_fields=["resume_by"])
        self._mark_execution_running(other)

        with patch("lens.services.dispatch_run_to_lensnode") as dispatch:
            resumed = resume_awaiting_run(selected.pk)

        selected.refresh_from_db()
        other.refresh_from_db()
        self.assertTrue(resumed)
        self.assertEqual(selected.status, Run.Status.STREAMING)
        self.assertEqual(other.status, Run.Status.RUNNING)
        dispatch.assert_called_once()
        self.assertEqual(dispatch.call_args.args[0].pk, selected.pk)

    def test_manual_resume_rejects_an_offline_node(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        self._mark_execution_running(run)
        self.lensnode.status = LensNode.Status.OFFLINE
        self.lensnode.save(update_fields=["status"])

        with patch("lens.services.dispatch_run_to_lensnode") as dispatch:
            resumed = resume_awaiting_run(run.pk)

        self.assertFalse(resumed)
        dispatch.assert_not_called()

    def test_never_admitted_run_is_requeued_through_normal_dispatch_once(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        run.execution.status = RunExecution.Status.DISPATCHED
        run.execution.dispatch_id = uuid.uuid4()
        run.execution.save(update_fields=["status", "dispatch_id"])

        with (
            patch(
                "lens.services.get_run_document_expectation",
                return_value=2,
            ),
            patch("lens.tasks.enqueue_answer_run_task") as enqueue,
        ):
            first = resume_awaiting_runs_for_lensnode(self.lensnode.uuid)
            second = resume_awaiting_runs_for_lensnode(self.lensnode.uuid)

        run.refresh_from_db()
        run.execution.refresh_from_db()
        self.assertEqual((first, second), (1, 0))
        self.assertEqual(run.status, Run.Status.QUEUED)
        self.assertIsNone(run.resume_by)
        self.assertEqual(
            run.execution.status,
            RunExecution.Status.QUEUED,
        )
        self.assertIsNone(run.execution.dispatch_id)
        enqueue.assert_called_once_with(run.uuid, 2)

    def test_requeued_recovery_releases_only_undispatched_reservations(self):
        self.lensnode.tenant_concurrency_limit = 1
        self.lensnode.save(update_fields=["tenant_concurrency_limit"])
        for manual in (False, True):
            for dispatched in (False, True):
                with self.subTest(manual=manual, dispatched=dispatched):
                    run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
                    run.resume_by = timezone.now() + timedelta(hours=1)
                    run.admission_id = uuid.uuid4()
                    run.save(update_fields=["resume_by", "admission_id"])
                    reservation = RunTenantReservation.objects.create(
                        run_uuid=run.uuid, lensnode=self.lensnode, tenant_id=run.tenant_id
                    )
                    run.execution.status = RunExecution.Status.DISPATCHED
                    run.execution.dispatch_id = uuid.uuid4()
                    run.execution.save(update_fields=["status", "dispatch_id"])
                    if dispatched:
                        RunDispatchAttempt.objects.create(
                            run=run, lensnode=self.lensnode, dispatch_id=run.execution.dispatch_id
                        )
                    with patch("lens.tasks.enqueue_answer_run_task"):
                        result = (
                            resume_awaiting_run(run.pk)
                            if manual
                            else resume_awaiting_runs_for_lensnode(self.lensnode.uuid)
                        )
                    self.assertTrue(result)
                    run.refresh_from_db()
                    self.assertIsNone(run.admission_id)
                    reservation.refresh_from_db()
                    self.assertEqual(reservation.released_at is None, dispatched)
                    if not dispatched:
                        _, admitted = _admit_queued_run(run)
                        self.assertTrue(admitted)
                    reservation.delete()
                    run.delete()

    def test_admitted_run_without_checkpoint_readiness_keeps_awaiting(self):
        self.lensnode.labels["run_admission_checkpoint_v1"] = True
        self.lensnode.save(update_fields=["labels"])
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        run.execution.status = RunExecution.Status.RUNNING
        run.execution.dispatch_id = uuid.uuid4()
        run.execution.admitted_at = timezone.now()
        run.execution.save(
            update_fields=["status", "dispatch_id", "admitted_at"]
        )

        with patch("lens.services.dispatch_run_to_lensnode") as dispatch:
            count = resume_awaiting_runs_for_lensnode(self.lensnode.uuid)

        run.refresh_from_db()
        run.execution.refresh_from_db()
        self.assertEqual(count, 0)
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertIsNotNone(run.resume_by)
        self.assertEqual(
            run.execution.status,
            RunExecution.Status.RUNNING,
        )
        dispatch.assert_not_called()

    def test_checkpoint_ready_run_resumes_with_fresh_dispatch_id(self):
        self.lensnode.labels["run_admission_checkpoint_v1"] = True
        self.lensnode.save(update_fields=["labels"])
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        old_dispatch_id = uuid.uuid4()
        ready_at = timezone.now() - timedelta(minutes=1)
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        run.execution.status = RunExecution.Status.RUNNING
        run.execution.dispatch_id = old_dispatch_id
        run.execution.admitted_at = ready_at
        run.execution.checkpoint_ready_at = ready_at
        run.execution.save(
            update_fields=[
                "status",
                "dispatch_id",
                "admitted_at",
                "checkpoint_ready_at",
            ]
        )

        with patch(
            "lens.services.dispatch_run_to_lensnode"
        ) as dispatch:
            count = resume_awaiting_runs_for_lensnode(self.lensnode.uuid)

        run.execution.refresh_from_db()
        self.assertEqual(count, 1)
        self.assertNotEqual(run.execution.dispatch_id, old_dispatch_id)
        self.assertEqual(
            dispatch.call_args.kwargs["dispatch_id"],
            run.execution.dispatch_id,
        )
        self.assertTrue(dispatch.call_args.kwargs["resume"])

    def test_resume_skips_run_reported_active_by_reconnected_node(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])

        with patch(
            "lens.services.dispatch_run_to_lensnode"
        ) as dispatch:
            count = resume_awaiting_runs_for_lensnode(
                self.lensnode.uuid,
                [str(run.uuid)],
            )

        run.refresh_from_db()
        self.assertEqual(count, 0)
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertIsNotNone(run.resume_by)
        dispatch.assert_not_called()

    def test_resume_claim_prevents_reentrant_duplicate_dispatch(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        self._mark_execution_running(run)
        nested_counts = []

        def dispatch_once(*args, **kwargs):
            del args, kwargs
            if not nested_counts:
                nested_counts.append(
                    resume_awaiting_runs_for_lensnode(self.lensnode.uuid)
                )

        with patch(
            "lens.services.dispatch_run_to_lensnode",
            side_effect=dispatch_once,
        ) as dispatch:
            count = resume_awaiting_runs_for_lensnode(
                self.lensnode.uuid
            )

        self.assertEqual(count, 1)
        self.assertEqual(nested_counts, [0])
        self.assertEqual(dispatch.call_count, 1)

    def test_new_node_report_retries_unacknowledged_resume_claim(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=5),
            timedelta(minutes=1),
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        self._mark_execution_running(run)
        LensNode.objects.filter(pk=self.lensnode.pk).update(
            updated_at=timezone.now()
        )

        with patch(
            "lens.services.dispatch_run_to_lensnode"
        ) as dispatch:
            count = resume_awaiting_runs_for_lensnode(
                self.lensnode.uuid
            )

        self.assertEqual(count, 1)
        dispatch.assert_called_once()

    def test_confirm_orphan_resumes_when_node_is_still_online(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        self._mark_execution_running(run)

        with patch(
            "lens.services.dispatch_run_to_lensnode"
        ) as dispatch:
            self._confirm_reconcile_orphan(run)

        run.refresh_from_db()
        self.assertEqual(dispatch.call_count, 1)
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertIsNotNone(run.resume_by)

    def test_confirm_orphan_does_not_schedule_or_dispatch_after_rollback(self):
        run = self._run(Run.Status.STREAMING, timedelta(minutes=5), timedelta(minutes=5))
        self._mark_execution_running(run)

        with patch("lens.services.dispatch_run_to_lensnode") as dispatch:
            with self.assertRaisesRegex(RuntimeError, "rollback"):
                with transaction.atomic():
                    self._confirm_reconcile_orphan(run)
                    raise RuntimeError("rollback")
            dispatch.assert_not_called()
        self.expiration_apply_async.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        self.assertIsNone(run.resume_by)

    def test_resume_awaiting_runs_keeps_run_parked_on_failure(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        self._mark_execution_running(run)

        with patch(
            "lens.services.dispatch_run_to_lensnode",
            side_effect=Exception("boom"),
        ):
            count = resume_awaiting_runs_for_lensnode(
                self.lensnode.uuid
            )

        run.refresh_from_db()
        self.assertEqual(count, 0)
        self.assertEqual(run.status, Run.Status.RUNNING)

    def test_resume_fails_safely_when_node_lacks_capability(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        self._mark_execution_running(run)
        self.lensnode.labels = {}
        self.lensnode.save(update_fields=["labels"])

        with patch("lens.services.dispatch_run_to_lensnode") as dispatch:
            count = resume_awaiting_runs_for_lensnode(self.lensnode.uuid)

        run.refresh_from_db()
        self.assertEqual(count, 0)
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.error, "LENSNODE_RESUME_UNSUPPORTED")
        self.assertIsNone(run.resume_by)
        dispatch.assert_not_called()

    def test_resume_busy_response_keeps_run_awaiting(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(hours=1),
            timedelta(minutes=5),
        )
        deadline = timezone.now() + timedelta(hours=1)
        run.resume_by = deadline
        run.save(update_fields=["resume_by"])

        with patch(
            "lens.tasks.retry_awaiting_run_resume.apply_async"
        ) as retry:
            record_lensnode_run_event(
                run.uuid,
                "retrieval",
                "failed",
                {"error": "LENSNODE_BUSY"},
            )
            finish_lensnode_run(
                run.uuid,
                Run.Status.FAILED,
                error="LENSNODE_BUSY",
            )

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertEqual(run.resume_by, deadline)
        retry.assert_called_once_with(
            args=[str(run.uuid)],
            countdown=5,
        )

    def test_resume_draining_response_keeps_run_awaiting(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(hours=1),
            timedelta(minutes=5),
        )
        deadline = timezone.now() + timedelta(hours=1)
        run.resume_by = deadline
        run.save(update_fields=["resume_by"])

        with patch(
            "lens.tasks.retry_awaiting_run_resume.apply_async"
        ) as retry:
            finish_lensnode_run(
                run.uuid,
                Run.Status.FAILED,
                error="LENSNODE_DRAINING",
            )

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertEqual(run.resume_by, deadline)
        retry.assert_called_once_with(
            args=[str(run.uuid)],
            countdown=5,
        )

    def test_busy_resume_retry_is_not_sent_if_transaction_rolls_back(self):
        run = self._run(Run.Status.STREAMING, timedelta(hours=1), timedelta(minutes=5))
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        with patch("lens.tasks.retry_awaiting_run_resume.apply_async") as retry:
            with self.assertRaises(RuntimeError):
                with transaction.atomic():
                    finish_lensnode_run(run.uuid, Run.Status.FAILED, error="LENSNODE_BUSY")
                    raise RuntimeError("rollback")
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.STREAMING)
        retry.assert_not_called()

    def test_buffered_terminal_frame_clears_resume_deadline(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])

        finish_lensnode_run(run.uuid, Run.Status.DONE)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.DONE)
        self.assertIsNone(run.resume_by)

    def test_busy_resume_result_is_not_acknowledged_as_terminal(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(hours=1),
            timedelta(minutes=5),
        )
        consumer = LensNodeConsumer()
        consumer.send_json = AsyncMock()

        with patch(
            "lens.consumers.finish_lensnode_run",
            return_value=run,
        ):
            async_to_sync(consumer._handle_run_done)(
                {
                    "run_uuid": str(run.uuid),
                    "status": Run.Status.FAILED,
                    "error": "LENSNODE_BUSY",
                }
            )

        consumer.send_json.assert_not_awaited()

    def test_cancelled_completion_race_is_acknowledged(self):
        run = self._run(
            Run.Status.CANCELLED,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        consumer = LensNodeConsumer()
        consumer.send_json = AsyncMock()

        with patch(
            "lens.consumers.finish_lensnode_run",
            return_value=run,
        ):
            async_to_sync(consumer._handle_run_done)(
                {
                    "run_uuid": str(run.uuid),
                    "status": Run.Status.DONE,
                }
            )

        consumer.send_json.assert_awaited_once_with(
            {
                "type": "run_done_ack",
                "run_uuid": str(run.uuid),
            }
        )

    def test_terminal_frame_atomically_persists_long_final_output(self):
        run = self._run(
            Run.Status.STREAMING,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )
        final_content = "完整报告" * 2500
        consumer = LensNodeConsumer()
        consumer.send_json = AsyncMock()

        async_to_sync(consumer._handle_run_done)(
            {
                "run_uuid": str(run.uuid),
                "status": Run.Status.DONE,
                "outcome": Run.Outcome.COMPLETED,
                "final_content": final_content,
                "citations": [],
                "planned_evidence": {"sufficient": True},
            }
        )

        run.refresh_from_db()
        self.assertEqual(run.output_message.content, final_content)
        self.assertEqual(run.planned_evidence, {"sufficient": True})
        consumer.send_json.assert_awaited_once_with(
            {
                "type": "run_done_ack",
                "run_uuid": str(run.uuid),
            }
        )

    def test_idle_reaper_expires_stale_awaiting_resume(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(hours=25),
            timedelta(hours=25),
        )
        run.resume_by = timezone.now() - timedelta(hours=1)
        run.save(update_fields=["resume_by"])
        step = RunStep.objects.create(
            run=run,
            step_type=RunStep.StepType.GENERAL_CHAT,
            sequence=1,
            status=RunStep.Status.RUNNING,
        )

        lensnode_cleanup_task()

        run.refresh_from_db()
        step.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.error, "LENSNODE_RESUME_EXPIRED")
        self.assertEqual(step.status, RunStep.Status.FAILED)

    @skipUnless(connection.vendor == "postgresql", "Row-lock concurrency requires PostgreSQL")
    def test_resume_expiration_does_not_fail_steps_when_completion_wins(self):
        run = self._run(Run.Status.RUNNING, timedelta(hours=1), timedelta(hours=1))
        run.resume_by = timezone.now() - timedelta(seconds=1)
        run.save(update_fields=["resume_by"])
        step = RunStep.objects.create(
            run=run,
            step_type=RunStep.StepType.GENERAL_CHAT,
            sequence=1,
            status=RunStep.Status.RUNNING,
        )
        cleanup_reached_update = Event()

        def observe_query(execute, sql, params, many, context):
            if 'UPDATE "lens_runstep"' in sql or (
                'FROM "lens_run"' in sql and "FOR UPDATE" in sql and '"resume_by"' in sql
            ):
                cleanup_reached_update.set()
            return execute(sql, params, many, context)

        def cleanup():
            close_old_connections()
            try:
                with connection.execute_wrapper(observe_query):
                    lensnode_cleanup_task()
            finally:
                close_old_connections()

        with patch("lens.alerts.schedule_run_alert_evaluation") as alert, ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Run.objects.filter(pk=run.pk).update(status=Run.Status.DONE, resume_by=None)
                future = pool.submit(cleanup)
                self.assertTrue(cleanup_reached_update.wait(15), "cleanup did not reach the competing update")
            future.result(timeout=20)

        run.refresh_from_db()
        step.refresh_from_db()
        self.assertEqual(run.status, Run.Status.DONE)
        self.assertEqual(step.status, RunStep.Status.RUNNING)
        alert.assert_not_called()

    @skipUnless(connection.vendor == "postgresql", "Row-lock concurrency requires PostgreSQL")
    def test_disconnect_failure_does_not_overwrite_concurrent_completion(self):
        run = self._run(Run.Status.RUNNING, timedelta(minutes=1), timedelta(minutes=1))
        step = RunStep.objects.create(
            run=run,
            step_type=RunStep.StepType.GENERAL_CHAT,
            sequence=1,
            status=RunStep.Status.RUNNING,
        )
        failure_reached_update = Event()

        def observe_query(execute, sql, params, many, context):
            if 'UPDATE "lens_run"' in sql or ('FROM "lens_run"' in sql and "FOR UPDATE" in sql):
                failure_reached_update.set()
            return execute(sql, params, many, context)

        def fail_disconnected():
            close_old_connections()
            try:
                with connection.execute_wrapper(observe_query):
                    return fail_active_runs_for_lensnode(self.lensnode.uuid)
            finally:
                close_old_connections()

        with patch("lens.alerts.schedule_run_alert_evaluation") as alert, ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Run.objects.filter(pk=run.pk).update(status=Run.Status.DONE)
                future = pool.submit(fail_disconnected)
                self.assertTrue(failure_reached_update.wait(15), "disconnect failure did not reach the update")
            self.assertEqual(future.result(timeout=20), 0)

        run.refresh_from_db()
        step.refresh_from_db()
        self.assertEqual(run.status, Run.Status.DONE)
        self.assertEqual(step.status, RunStep.Status.RUNNING)
        alert.assert_not_called()

    def test_deadline_task_expires_one_awaiting_resume_run(self):
        run = self._run(
            Run.Status.RUNNING,
            timedelta(hours=1),
            timedelta(hours=1),
        )
        run.resume_by = timezone.now() - timedelta(seconds=1)
        run.save(update_fields=["resume_by"])

        count = expire_awaiting_run(str(run.uuid))

        run.refresh_from_db()
        run.execution.refresh_from_db()
        self.assertEqual(count, 1)
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.error, "LENSNODE_RESUME_EXPIRED")
        self.assertIsNone(run.resume_by)
        self.assertEqual(run.execution.status, RunExecution.Status.FAILED)

    def test_resume_expiry_requests_stop_only_after_commit(self):
        run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
        run.resume_by = timezone.now() - timedelta(seconds=1)
        run.save(update_fields=["resume_by"])
        self._reserve_run(run, dispatched=True)

        with patch("lens.tasks.cancel_run_on_lensnode") as cancel:
            with transaction.atomic():
                self.assertEqual(expire_awaiting_run(str(run.uuid)), 1)
                cancel.assert_not_called()
            self.assertEqual(cancel.call_args.args[0].uuid, run.uuid)

    def test_resume_expiry_does_not_request_stop_on_rollback(self):
        run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
        run.resume_by = timezone.now() - timedelta(seconds=1)
        run.save(update_fields=["resume_by"])
        self._reserve_run(run, dispatched=True)

        with patch("lens.tasks.cancel_run_on_lensnode") as cancel:
            with self.assertRaisesRegex(RuntimeError, "rollback"):
                with transaction.atomic():
                    expire_awaiting_run(str(run.uuid))
                    raise RuntimeError("rollback")
            cancel.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)

    def test_cleanup_requests_stop_for_each_expired_resume(self):
        runs = [self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5)) for _ in range(2)]
        for run in runs:
            run.resume_by = timezone.now() - timedelta(seconds=1)
            run.save(update_fields=["resume_by"])
            self._reserve_run(run, dispatched=True)

        with patch("lens.tasks.cancel_run_on_lensnode") as cancel:
            with transaction.atomic():
                lensnode_cleanup_task()
                cancel.assert_not_called()
            self.assertEqual({call.args[0].uuid for call in cancel.call_args_list}, {run.uuid for run in runs})

    def test_reconcile_expiry_requests_stop_after_commit(self):
        run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
        self._reserve_run(run, dispatched=True)
        with patch("lens.services.get_run_resume_deadline", return_value=timezone.now() - timedelta(seconds=1)):
            with patch("lens.tasks.cancel_run_on_lensnode") as cancel:
                with transaction.atomic():
                    self._confirm_reconcile_orphan(run)
                    cancel.assert_not_called()
                self.assertEqual(cancel.call_args.args[0].uuid, run.uuid)

    def test_confirm_reconcile_orphan_noops_if_already_terminal(self):
        # The normal completion path (a late but durably-delivered run_done)
        # won the race and finished the run before this fired.
        run = self._run(
            Run.Status.DONE,
            timedelta(minutes=5),
            timedelta(minutes=5),
        )

        self._confirm_reconcile_orphan(run)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.DONE)
        self.assertEqual(run.error, "")

    def test_confirm_reconcile_orphan_noops_for_unknown_run(self):
        # Must not raise for a run_uuid that no longer exists.
        confirm_reconcile_orphan(str(uuid.uuid4()))

    def test_disconnect_failure_releases_only_undispatched_reservations(self):
        for dispatched in (False, True):
            with self.subTest(dispatched=dispatched):
                run = self._run(
                    Run.Status.RUNNING,
                    timedelta(minutes=5),
                    timedelta(minutes=5),
                )
                self._reserve_run(run, dispatched=dispatched)

                fail_active_runs_for_lensnode(self.lensnode.uuid)

                reservation = RunTenantReservation.objects.get(run_uuid=run.uuid)
                self.assertEqual(reservation.released_at is None, dispatched)

    def test_resume_deadline_expiry_releases_only_undispatched_reservations(self):
        for dispatched in (False, True):
            with self.subTest(dispatched=dispatched):
                run = self._run(
                    Run.Status.RUNNING,
                    timedelta(minutes=5),
                    timedelta(minutes=5),
                )
                run.resume_by = timezone.now() - timedelta(seconds=1)
                run.save(update_fields=["resume_by"])
                self._reserve_run(run, dispatched=dispatched)

                expire_awaiting_run(str(run.uuid))

                reservation = RunTenantReservation.objects.get(run_uuid=run.uuid)
                self.assertEqual(reservation.released_at is None, dispatched)

    def test_idle_cleanup_releases_only_undispatched_reservations(self):
        for dispatched in (False, True):
            with self.subTest(dispatched=dispatched):
                run = self._run(
                    Run.Status.STREAMING,
                    timedelta(minutes=10),
                    timedelta(minutes=10),
                )
                self._reserve_run(run, dispatched=dispatched)

                with patch("lens.tasks.cancel_run_on_lensnode"):
                    lensnode_cleanup_task()

                reservation = RunTenantReservation.objects.get(run_uuid=run.uuid)
                self.assertEqual(reservation.released_at is None, dispatched)

    def test_awaiting_cleanup_releases_only_undispatched_reservations(self):
        for dispatched in (False, True):
            with self.subTest(dispatched=dispatched):
                run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
                run.resume_by = timezone.now() - timedelta(seconds=1)
                run.save(update_fields=["resume_by"])
                self._reserve_run(run, dispatched=dispatched)

                lensnode_cleanup_task()

                reservation = RunTenantReservation.objects.get(run_uuid=run.uuid)
                self.assertEqual(reservation.released_at is None, dispatched)

    def test_disconnect_expired_resume_releases_only_undispatched_reservations(self):
        for dispatched in (False, True):
            with self.subTest(dispatched=dispatched):
                run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
                self._reserve_run(run, dispatched=dispatched)

                with patch("lens.services.get_run_resume_deadline", return_value=timezone.now() - timedelta(seconds=1)):
                    mark_active_runs_awaiting_resume(self.lensnode.uuid)

                reservation = RunTenantReservation.objects.get(run_uuid=run.uuid)
                self.assertEqual(reservation.released_at is None, dispatched)

    def test_reconcile_expired_resume_releases_only_undispatched_reservations(self):
        for dispatched in (False, True):
            with self.subTest(dispatched=dispatched):
                run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
                self._reserve_run(run, dispatched=dispatched)

                with patch("lens.services.get_run_resume_deadline", return_value=timezone.now() - timedelta(seconds=1)):
                    self._confirm_reconcile_orphan(run)

                reservation = RunTenantReservation.objects.get(run_uuid=run.uuid)
                self.assertEqual(reservation.released_at is None, dispatched)

    @skipUnless(connection.vendor == "postgresql", "Row-lock concurrency requires PostgreSQL")
    def test_resume_expiry_waits_for_dispatch_before_releasing_reservation(self):
        run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
        run.resume_by = timezone.now() - timedelta(seconds=1)
        run.save(update_fields=["resume_by"])
        dispatch_id = uuid.uuid4()
        RunExecution.objects.filter(run=run).update(dispatch_id=dispatch_id)
        self._reserve_run(run)
        waiting = Event()

        def observe_query(execute, sql, params, many, context):
            if 'FROM "lens_run"' in sql and "FOR UPDATE" in sql:
                waiting.set()
            return execute(sql, params, many, context)

        def expire():
            close_old_connections()
            try:
                with connection.execute_wrapper(observe_query):
                    return expire_awaiting_run(str(run.uuid))
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Run.objects.select_for_update().get(pk=run.pk)
                future = pool.submit(expire)
                self.assertTrue(waiting.wait(15), "expiry did not wait for the Run lock")
                self.assertTrue(record_run_dispatch_attempt(run.uuid, dispatch_id, self.lensnode.uuid))
            self.assertEqual(future.result(timeout=20), 1)

        reservation = RunTenantReservation.objects.get(run_uuid=run.uuid)
        self.assertIsNone(reservation.released_at)

    def test_resume_expiry_rolls_back_if_reservation_release_fails(self):
        run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
        run.resume_by = timezone.now() - timedelta(seconds=1)
        run.save(update_fields=["resume_by"])
        self._reserve_run(run)

        with patch("lens.services.release_undispatched_run_reservations", side_effect=RuntimeError("failure")):
            with self.assertRaisesRegex(RuntimeError, "failure"):
                expire_awaiting_run(str(run.uuid))

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertIsNotNone(run.resume_by)
        self.assertIsNone(RunTenantReservation.objects.get(run_uuid=run.uuid).released_at)

    @skipUnless(connection.vendor == "postgresql", "Row-lock concurrency requires PostgreSQL")
    def test_dispatch_waits_for_expiry_and_cannot_start_after_slot_release(self):
        run = self._run(Run.Status.RUNNING, timedelta(minutes=5), timedelta(minutes=5))
        run.resume_by = timezone.now() - timedelta(seconds=1)
        run.save(update_fields=["resume_by"])
        dispatch_id = uuid.uuid4()
        RunExecution.objects.filter(run=run).update(dispatch_id=dispatch_id)
        self._reserve_run(run)
        expiry_locked = Event()
        allow_expiry = Event()
        dispatch_waiting = Event()

        def pause_release(locked_run):
            expiry_locked.set()
            if not allow_expiry.wait(15):
                raise RuntimeError("expiry timed out")
            return release_undispatched_run_reservations(locked_run)

        def expire():
            close_old_connections()
            try:
                return expire_awaiting_run(str(run.uuid))
            finally:
                close_old_connections()

        def observe_query(execute, sql, params, many, context):
            if 'FROM "lens_run"' in sql and "FOR UPDATE" in sql:
                dispatch_waiting.set()
            return execute(sql, params, many, context)

        def dispatch():
            close_old_connections()
            try:
                with connection.execute_wrapper(observe_query):
                    return record_run_dispatch_attempt(run.uuid, dispatch_id, self.lensnode.uuid)
            finally:
                close_old_connections()

        with patch("lens.services.release_undispatched_run_reservations", side_effect=pause_release):
            with ThreadPoolExecutor(max_workers=2) as pool:
                expiry = pool.submit(expire)
                self.assertTrue(expiry_locked.wait(15), "expiry did not acquire the Run lock")
                attempt = pool.submit(dispatch)
                try:
                    self.assertTrue(dispatch_waiting.wait(15), "dispatch did not wait for the Run lock")
                finally:
                    allow_expiry.set()
                self.assertEqual(expiry.result(timeout=20), 1)
                self.assertFalse(attempt.result(timeout=20))

        self.assertIsNotNone(RunTenantReservation.objects.get(run_uuid=run.uuid).released_at)
        self.assertFalse(RunDispatchAttempt.objects.filter(run=run).exists())

    def test_normal_completion_releases_only_undispatched_reservations(self):
        for dispatched in (False, True):
            with self.subTest(dispatched=dispatched):
                run = self._run(Run.Status.RUNNING, timedelta(seconds=1), timedelta(seconds=1))
                self._reserve_run(run, dispatched=dispatched)

                finish_lensnode_run(run.uuid, Run.Status.DONE)

                reservation = RunTenantReservation.objects.get(run_uuid=run.uuid)
                self.assertEqual(reservation.released_at is None, dispatched)

    def test_busy_retry_releases_only_undispatched_reservations(self):
        for dispatched in (False, True):
            with self.subTest(dispatched=dispatched):
                run = self._run(Run.Status.RUNNING, timedelta(seconds=1), timedelta(seconds=1))
                Run.objects.filter(pk=run.pk).update(admission_id=uuid.uuid4())
                self._reserve_run(run, dispatched=dispatched)

                with patch("lens.tasks.enqueue_answer_run_task"):
                    finish_lensnode_run(run.uuid, Run.Status.FAILED, error="LENSNODE_BUSY")

                run.refresh_from_db()
                reservation = RunTenantReservation.objects.get(run_uuid=run.uuid)
                self.assertEqual(run.status, Run.Status.QUEUED)
                self.assertIsNone(run.admission_id)
                self.assertEqual(reservation.released_at is None, dispatched)

    def test_busy_retry_is_not_enqueued_after_rollback(self):
        run = self._run(Run.Status.RUNNING, timedelta(seconds=1), timedelta(seconds=1))
        self._reserve_run(run)

        with patch("lens.tasks.enqueue_answer_run_task") as enqueue:
            with self.assertRaisesRegex(RuntimeError, "rollback"), transaction.atomic():
                finish_lensnode_run(run.uuid, Run.Status.FAILED, error="LENSNODE_BUSY")
                enqueue.assert_not_called()
                raise RuntimeError("rollback")

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertIsNone(RunTenantReservation.objects.get(run_uuid=run.uuid).released_at)
        enqueue.assert_not_called()
