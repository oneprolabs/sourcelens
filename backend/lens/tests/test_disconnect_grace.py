import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from unittest import skipUnless
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from core.asgi import application
from lens.lensnode_auth import issue_lensnode_token
from lens.models import (
    Assistant,
    DataSource,
    GlobalSetting,
    LensNode,
    Run,
    RunDispatchAttempt,
    RunExecution,
    Session,
)
from lens.runtime_capabilities import CAPABILITY_LABEL, SNAPSHOT_KEY, runtime_requirement
from lens.services import (
    LENSNODE_DISCONNECT_GRACE_SECONDS_DEFAULT,
    RECONCILE_CONFIRM_GRACE_SECONDS_DEFAULT,
    create_execution_run,
    get_lensnode_disconnect_grace_seconds,
    get_awaiting_resume_ttl_hours,
    get_reconcile_confirm_grace_seconds,
)
from lens.tasks import (
    check_lensnode_disconnect_grace_period,
    register_datasource_conversion_task,
)
from lens.tests.runtime_fixtures import runtime_node
from lens.runtime_catalog import DEFAULT_CONNECTION

User = get_user_model()


class LensNodeDisconnectGraceTests(TransactionTestCase):
    """Grace-period handling for LensNode WebSocket disconnects.

    A disconnect (e.g. a blue/green API recycle) must not fail the node's
    in-flight runs immediately; only a node still gone after the grace window
    does.
    """

    def setUp(self):
        self.user = User.objects.create_user(
            username="grace-user",
            email="grace-user@example.com",
            password="pass12345",
        )
        self.lensnode = runtime_node(
            name="Grace LensNode",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            workspace_path="/workspace",
            available_dirs=[{"path": "/workspace/repo"}],
            tasks=[{"name": "knowledge_qa"}],
            labels={
                "run_checkpoint_resume": True,
                "run_checkpoint_ttl_hours": 24,
            },
        )
        self.assistant = Assistant.objects.create(
            name="Advisor",
            slug="advisor",
            lensnode=self.lensnode,
            selected_task="knowledge_qa",
            selected_dirs=[{"path": "/workspace/repo"}],
        )
        self.session = Session.objects.create(
            assistant=self.assistant,
            user=self.user,
            title="",
        )

    def _make_running_run(self):
        run = create_execution_run(session=self.session, question="q", enqueue=False)
        run.status = Run.Status.RUNNING
        run.started_at = timezone.now()
        run.save(update_fields=["status", "started_at"])
        return run

    def test_dispatch_identity_stays_with_first_socket_after_replacement(self):
        token = issue_lensnode_token(self.lensnode)
        run = self._make_running_run()
        dispatch_id = uuid.uuid4()
        run.execution.dispatch_id = dispatch_id
        run.execution.save(update_fields=["dispatch_id"])
        attempt = RunDispatchAttempt.objects.create(
            run=run, lensnode=self.lensnode, dispatch_id=dispatch_id
        )
        async_to_sync(self._dispatch_identity_after_replacement)(
            token, run.uuid, dispatch_id, run.execution.runtime_snapshot[SNAPSHOT_KEY],
        )
        attempt.refresh_from_db()
        self.assertTrue(attempt.delivery_connection_id)
        self.assertEqual(attempt.delivery_executor_instance_id, "old-process")

    def test_dispatch_waits_for_hello_then_binds_the_executor(self):
        token = issue_lensnode_token(self.lensnode)
        run = self._make_running_run()
        dispatch_id = uuid.uuid4()
        run.execution.dispatch_id = dispatch_id
        run.execution.save(update_fields=["dispatch_id"])
        attempt = RunDispatchAttempt.objects.create(run=run, lensnode=self.lensnode, dispatch_id=dispatch_id)
        async_to_sync(self._dispatch_after_hello)(token, run.uuid, dispatch_id, run.execution.runtime_snapshot[SNAPSHOT_KEY])
        attempt.refresh_from_db()
        self.assertEqual(attempt.delivery_executor_instance_id, "early-process")

    def test_dispatch_binds_the_reported_workspace_and_it_cannot_change(self):
        token = issue_lensnode_token(self.lensnode)
        run = self._make_running_run()
        dispatch_id, workspace_id = uuid.uuid4(), uuid.uuid4()
        run.execution.dispatch_id = dispatch_id
        run.execution.save(update_fields=["dispatch_id"])
        attempt = RunDispatchAttempt.objects.create(run=run, lensnode=self.lensnode, dispatch_id=dispatch_id)
        async_to_sync(self._dispatch_after_hello)(
            token, run.uuid, dispatch_id, run.execution.runtime_snapshot[SNAPSHOT_KEY], workspace_id,
        )
        attempt.refresh_from_db()
        self.assertEqual(attempt.delivery_workspace_id, str(workspace_id))

    async def _dispatch_after_hello(self, token, run_uuid, dispatch_id, runtime, workspace_id=None):
        from channels.layers import get_channel_layer
        from channels.testing import WebsocketCommunicator
        from lens.services import lensnode_group_name

        url = f"/ws/lens/lensnodes/?token={token}&executor_instance_id=early-process"
        if workspace_id:
            url += f"&workspace_id={workspace_id}"
        socket = WebsocketCommunicator(application, url)
        self.assertTrue((await socket.connect())[0])
        await socket.receive_json_from()
        payload = {
            "type": "run_start", "run_uuid": str(run_uuid), "dispatch_id": str(dispatch_id),
            "delivery_fence_v1": True, SNAPSHOT_KEY: runtime,
        }
        event = {"type": "lensnode.command", "payload": payload}
        group = lensnode_group_name(self.lensnode.uuid)
        await get_channel_layer().group_send(group, event)
        self.assertTrue(await socket.receive_nothing(timeout=0.2))
        hello = {
            "type": "hello", "executor_instance_id": "early-process", "labels": self.lensnode.labels,
            "active_runs": [str(run_uuid)],
        }
        if workspace_id:
            hello["workspace_id"] = str(workspace_id)
        await socket.send_json_to(hello)
        self.assertEqual((await socket.receive_json_from())["type"], "hello_ack")
        await get_channel_layer().group_send(group, event)
        self.assertEqual(await socket.receive_json_from(), payload)
        changed = {"workspace_id": str(uuid.uuid4())} if workspace_id else {"executor_instance_id": "different-process"}
        await socket.send_json_to({**hello, **changed})
        self.assertEqual(await socket.receive_output(), {"type": "websocket.close", "code": 4400})
        await socket.disconnect()

    async def _dispatch_identity_after_replacement(self, token, run_uuid, dispatch_id, runtime):
        from channels.layers import get_channel_layer
        from channels.testing import WebsocketCommunicator
        from lens.services import lensnode_group_name

        old = WebsocketCommunicator(application, f"/ws/lens/lensnodes/?token={token}")
        new = WebsocketCommunicator(application, f"/ws/lens/lensnodes/?token={token}")
        self.assertTrue((await old.connect())[0])
        await old.receive_json_from()
        await old.send_json_to(
            {
                "type": "hello",
                "executor_instance_id": "old-process",
                "active_runs": [str(run_uuid)],
                "labels": self.lensnode.labels,
            }
        )
        self.assertEqual((await old.receive_json_from())["type"], "hello_ack")
        payload = {
            "type": "run_start",
            "run_uuid": str(run_uuid),
            "dispatch_id": str(dispatch_id),
            "delivery_fence_v1": True,
            SNAPSHOT_KEY: runtime,
        }
        event = {"type": "lensnode.command", "payload": payload}
        await get_channel_layer().group_send(
            lensnode_group_name(self.lensnode.uuid), event
        )
        self.assertEqual(await old.receive_json_from(), payload)
        await get_channel_layer().group_send(
            lensnode_group_name(self.lensnode.uuid), event
        )
        self.assertEqual(await old.receive_json_from(), payload)
        self.assertTrue((await new.connect())[0])
        await new.receive_json_from()
        await get_channel_layer().group_send(
            lensnode_group_name(self.lensnode.uuid), event
        )
        self.assertTrue(await new.receive_nothing(timeout=0.2))
        self.assertTrue(await old.receive_nothing(timeout=0.2))
        await old.disconnect()
        await new.disconnect()

    def test_grace_seconds_default_and_override(self):
        self.assertEqual(
            get_lensnode_disconnect_grace_seconds(),
            LENSNODE_DISCONNECT_GRACE_SECONDS_DEFAULT,
        )
        GlobalSetting.objects.create(key="lensnode.disconnect_grace_s", value=42)
        self.assertEqual(get_lensnode_disconnect_grace_seconds(), 42)

    def test_reconcile_confirm_grace_seconds_default_and_override(self):
        self.assertEqual(RECONCILE_CONFIRM_GRACE_SECONDS_DEFAULT, 10)
        self.assertEqual(
            get_reconcile_confirm_grace_seconds(),
            RECONCILE_CONFIRM_GRACE_SECONDS_DEFAULT,
        )
        GlobalSetting.objects.create(key="lensnode.reconcile_confirm_grace_s", value=7)
        self.assertEqual(get_reconcile_confirm_grace_seconds(), 7)

    def test_resume_ttl_is_capped_by_node_retention(self):
        GlobalSetting.objects.create(key="lensnode.resume_ttl_h", value=48)
        self.lensnode.labels["run_checkpoint_ttl_hours"] = 12
        self.lensnode.save(update_fields=["labels"])

        self.assertEqual(
            get_awaiting_resume_ttl_hours(self.lensnode),
            12,
        )

    def test_check_parks_runs_when_still_offline(self):
        run = self._make_running_run()
        stamp = timezone.now()
        self.lensnode.status = LensNode.Status.OFFLINE
        self.lensnode.disconnected_at = stamp
        self.lensnode.save(update_fields=["status", "disconnected_at"])

        check_lensnode_disconnect_grace_period(
            str(self.lensnode.uuid), stamp.isoformat()
        )

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertIsNotNone(run.resume_by)

    def test_check_confirms_active_conversion_when_node_stays_offline(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = register_datasource_conversion_task(
            datasource,
            "offline-conversion",
            {"document": True},
        )
        task.status = "STARTED"
        task.metadata["lensnode_connection_id"] = "old-connection"
        task.save(update_fields=["status", "metadata"])
        stamp = timezone.now()
        self.lensnode.status = LensNode.Status.OFFLINE
        self.lensnode.connection_id = ""
        self.lensnode.disconnected_at = stamp
        self.lensnode.save(update_fields=["status", "connection_id", "disconnected_at"])

        with patch(
            "lens.tasks.confirm_orphaned_datasource_conversion.apply_async"
        ) as apply_async:
            check_lensnode_disconnect_grace_period(
                str(self.lensnode.uuid),
                stamp.isoformat(),
            )

        task.refresh_from_db()
        self.assertEqual(
            task.metadata["datasource_orphan_confirmation_connection_id"],
            "",
        )
        apply_async.assert_called_once()

    def test_check_expires_run_past_original_wall_clock_budget(self):
        run = self._make_running_run()
        run.started_at = timezone.now() - timedelta(seconds=61)
        run.execution.run_timeout_s = 60
        run.execution.status = RunExecution.Status.RUNNING
        run.execution.save(update_fields=["run_timeout_s", "status"])
        run.save(update_fields=["started_at"])
        stamp = timezone.now()
        self.lensnode.status = LensNode.Status.OFFLINE
        self.lensnode.disconnected_at = stamp
        self.lensnode.save(update_fields=["status", "disconnected_at"])

        check_lensnode_disconnect_grace_period(
            str(self.lensnode.uuid), stamp.isoformat()
        )

        run.refresh_from_db()
        run.execution.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.error, "LENSNODE_RESUME_EXPIRED")
        self.assertIsNone(run.resume_by)
        self.assertEqual(run.execution.status, RunExecution.Status.FAILED)

    def test_check_fails_run_when_node_cannot_resume_checkpoint(self):
        run = self._make_running_run()
        stamp = timezone.now()
        self.lensnode.status = LensNode.Status.OFFLINE
        self.lensnode.disconnected_at = stamp
        self.lensnode.labels = {}
        self.lensnode.save(update_fields=["status", "disconnected_at", "labels"])

        check_lensnode_disconnect_grace_period(
            str(self.lensnode.uuid), stamp.isoformat()
        )

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.error, "LENSNODE_DISCONNECTED")
        self.assertIsNone(run.resume_by)

    def test_check_noops_when_node_reconnected(self):
        run = self._make_running_run()
        stamp = timezone.now()
        # Still ONLINE (reconnected within the window) with disconnected_at
        # cleared — the check must leave the run running.
        self.lensnode.status = LensNode.Status.ONLINE
        self.lensnode.disconnected_at = None
        self.lensnode.save(update_fields=["status", "disconnected_at"])

        check_lensnode_disconnect_grace_period(
            str(self.lensnode.uuid), stamp.isoformat()
        )

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)

    @skipUnless(
        connection.vendor == "postgresql", "Row-lock concurrency requires PostgreSQL"
    )
    def test_check_does_not_fail_run_when_reconnect_wins(self):
        run = self._make_running_run()
        stamp = timezone.now()
        self.lensnode.status = LensNode.Status.OFFLINE
        self.lensnode.disconnected_at = stamp
        self.lensnode.labels = {}
        self.lensnode.save(update_fields=["status", "disconnected_at", "labels"])
        check_reached_lock = Event()

        def observe_query(execute, sql, params, many, context):
            if ("FOR UPDATE" in sql or "FOR NO KEY UPDATE" in sql) and (
                'FROM "lens_lensnode"' in sql or 'FROM "lens_run"' in sql
            ):
                check_reached_lock.set()
            return execute(sql, params, many, context)

        def check():
            close_old_connections()
            try:
                with connection.execute_wrapper(observe_query):
                    check_lensnode_disconnect_grace_period(
                        str(self.lensnode.uuid), stamp.isoformat()
                    )
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                LensNode.objects.filter(pk=self.lensnode.pk).update(
                    status=LensNode.Status.ONLINE, disconnected_at=None
                )
                future = pool.submit(check)
                self.assertTrue(
                    check_reached_lock.wait(15), "grace check did not reach a row lock"
                )
            future.result(timeout=20)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.assertEqual(run.error, "")

    @skipUnless(
        connection.vendor == "postgresql", "Row-lock concurrency requires PostgreSQL"
    )
    def test_grace_check_does_not_deadlock_with_dispatch_recording(self):
        run = self._make_running_run()
        stamp = timezone.now()
        LensNode.objects.filter(pk=self.lensnode.pk).update(
            status=LensNode.Status.OFFLINE, disconnected_at=stamp, labels={}
        )
        check_waiting_for_run = Event()

        def observe_query(execute, sql, params, many, context):
            if 'FROM "lens_run"' in sql and "FOR UPDATE" in sql:
                check_waiting_for_run.set()
            return execute(sql, params, many, context)

        def check():
            close_old_connections()
            try:
                with connection.execute_wrapper(observe_query):
                    check_lensnode_disconnect_grace_period(
                        str(self.lensnode.uuid), stamp.isoformat()
                    )
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Run.objects.select_for_update().get(pk=run.pk)
                future = pool.submit(check)
                self.assertTrue(
                    check_waiting_for_run.wait(15),
                    "grace check did not reach the Run lock",
                )
                with connection.cursor() as cursor:
                    cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
                RunDispatchAttempt.objects.create(
                    run=run, lensnode=self.lensnode, dispatch_id=uuid.uuid4()
                )
            future.result(timeout=20)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.dispatch_attempts.count(), 1)

    def test_check_noops_on_stale_episode(self):
        run = self._make_running_run()
        scheduled_stamp = timezone.now()
        # A newer disconnect moved disconnected_at on; this stale check, pinned
        # to the earlier episode, must defer to the newer one and no-op.
        self.lensnode.status = LensNode.Status.OFFLINE
        self.lensnode.disconnected_at = scheduled_stamp + timezone.timedelta(seconds=5)
        self.lensnode.save(update_fields=["status", "disconnected_at"])

        check_lensnode_disconnect_grace_period(
            str(self.lensnode.uuid), scheduled_stamp.isoformat()
        )

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)

    def test_check_noops_for_unknown_node(self):
        import uuid

        # Must not raise for a node that no longer exists.
        check_lensnode_disconnect_grace_period(
            str(uuid.uuid4()), timezone.now().isoformat()
        )

    def test_disconnect_defers_instead_of_failing_runs(self):
        token = issue_lensnode_token(self.lensnode)
        run = self._make_running_run()

        with patch(
            "lens.tasks.check_lensnode_disconnect_grace_period.apply_async"
        ) as apply_async:
            async_to_sync(self._connect_then_disconnect)(token)

        # Run is NOT failed on disconnect; instead a grace check was scheduled.
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.lensnode.refresh_from_db()
        self.assertEqual(self.lensnode.status, LensNode.Status.OFFLINE)
        self.assertIsNotNone(self.lensnode.disconnected_at)
        self.assertTrue(apply_async.called)
        kwargs = apply_async.call_args.kwargs
        self.assertEqual(kwargs["args"][0], str(self.lensnode.uuid))
        self.assertIn("countdown", kwargs)

    def test_disconnect_schedules_check_when_health_task_cleared_owner(self):
        # If lensnode_health_task marked the node OFFLINE and cleared
        # connection_id before the socket finally closes, disconnect()'s CAS on
        # connection_id misses — but it must still schedule the grace check so
        # a genuinely-dead node's runs are failed, not left RUNNING.
        token = issue_lensnode_token(self.lensnode)
        run = self._make_running_run()

        with patch(
            "lens.tasks.check_lensnode_disconnect_grace_period.apply_async"
        ) as apply_async:
            async_to_sync(self._connect_clear_owner_then_disconnect)(token)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.RUNNING)
        self.lensnode.refresh_from_db()
        self.assertIsNotNone(self.lensnode.disconnected_at)
        self.assertTrue(apply_async.called)

    def test_superseded_connection_cannot_reclaim_node_with_heartbeat(self):
        token = issue_lensnode_token(self.lensnode)
        async_to_sync(self._superseded_connection_report)(token, "heartbeat")

    def test_superseded_hello_cannot_reconcile_or_replace_node_report(self):
        token = issue_lensnode_token(self.lensnode)
        with patch("lens.consumers.reconcile_lensnode_active_runs") as reconcile:
            async_to_sync(self._superseded_connection_report)(token, "hello")
        reconcile.assert_not_called()

    def test_replacement_socket_requires_its_own_runtime_report(self):
        token = issue_lensnode_token(self.lensnode)
        async_to_sync(self._versioned_start_after_replacement)(token)
        self.lensnode.refresh_from_db()
        self.assertNotIn(CAPABILITY_LABEL, self.lensnode.labels)
        self.assertTrue(self.lensnode.labels["run_checkpoint_resume"])

    async def _versioned_start_after_replacement(self, token):
        from channels.layers import get_channel_layer
        from channels.testing import WebsocketCommunicator

        from lens.services import lensnode_group_name

        contract = runtime_requirement("knowledge_qa", runtime_id="deep-agents", profile="interactive")
        contract.update(revision="release-r1", target_node_uuid=str(self.lensnode.uuid),
                        connection_ref=str(DEFAULT_CONNECTION), connection_version=1)
        labels = {**self.lensnode.labels, CAPABILITY_LABEL: [{
            "runtime_id": contract["runtime_id"], "api_version": 2, "revision": contract["revision"],
            "supports": [{
                "task": contract["task"], "profile": contract["profile"], "features": [],
                "model_modes": [contract["model_mode"]],
            }],
        }]}
        path = f"/ws/lens/lensnodes/?token={token}"
        old = WebsocketCommunicator(application, path)
        replacement = WebsocketCommunicator(application, path)
        self.assertTrue((await old.connect())[0])
        await old.receive_json_from()
        await old.send_json_to({"type": "hello", "labels": labels})
        self.assertEqual((await old.receive_json_from())["type"], "hello_ack")

        payload = {"type": "run_start", "run_uuid": str(uuid.uuid4()), SNAPSHOT_KEY: contract}
        group = lensnode_group_name(self.lensnode.uuid)
        event = {"type": "lensnode.command", "payload": payload}
        await get_channel_layer().group_send(group, event)
        self.assertEqual(await old.receive_json_from(), payload)

        self.assertTrue((await replacement.connect())[0])
        await replacement.receive_json_from()
        await get_channel_layer().group_send(group, event)
        self.assertTrue(await replacement.receive_nothing(timeout=0.2))
        await replacement.send_json_to({"type": "hello"})
        self.assertEqual((await replacement.receive_json_from())["type"], "hello_ack")
        await get_channel_layer().group_send(group, event)
        self.assertTrue(await replacement.receive_nothing(timeout=0.2))
        await old.disconnect()
        await replacement.disconnect()

    def test_superseded_connection_does_not_receive_new_commands(self):
        token = issue_lensnode_token(self.lensnode)
        run = self._make_running_run()
        async_to_sync(self._superseded_connection_command)(token, run.execution.runtime_snapshot[SNAPSHOT_KEY])

    def test_superseded_connection_cannot_satisfy_health_probe(self):
        token = issue_lensnode_token(self.lensnode)
        async_to_sync(self._superseded_health_probe)(token)

    def test_connection_reconnects_after_health_check_clears_owner(self):
        token = issue_lensnode_token(self.lensnode)
        async_to_sync(self._heartbeat_after_owner_cleared)(token)

    async def _heartbeat_after_owner_cleared(self, token):
        from channels.db import database_sync_to_async
        from channels.testing import WebsocketCommunicator

        communicator = WebsocketCommunicator(
            application, f"/ws/lens/lensnodes/?token={token}"
        )
        self.assertTrue((await communicator.connect())[0])
        await communicator.receive_json_from()
        await database_sync_to_async(
            LensNode.objects.filter(pk=self.lensnode.pk).update
        )(status=LensNode.Status.OFFLINE, connection_id="")
        await communicator.send_json_to({"type": "heartbeat"})
        self.assertEqual(
            await communicator.receive_output(),
            {"type": "websocket.close", "code": 4409},
        )
        await communicator.disconnect()
        replacement = WebsocketCommunicator(
            application, f"/ws/lens/lensnodes/?token={token}"
        )
        self.assertTrue((await replacement.connect())[0])
        await replacement.receive_json_from()
        await replacement.send_json_to({"type": "heartbeat"})
        self.assertEqual(
            (await replacement.receive_json_from())["type"], "heartbeat_ack"
        )
        node = await database_sync_to_async(LensNode.objects.get)(pk=self.lensnode.pk)
        self.assertEqual(node.status, LensNode.Status.ONLINE)
        self.assertTrue(node.connection_id)
        await replacement.disconnect()

    async def _superseded_health_probe(self, token):
        from channels.db import database_sync_to_async
        from channels.testing import WebsocketCommunicator
        from django.core.cache import cache

        old = WebsocketCommunicator(application, f"/ws/lens/lensnodes/?token={token}")
        new = WebsocketCommunicator(application, f"/ws/lens/lensnodes/?token={token}")
        self.assertTrue((await old.connect())[0])
        await old.receive_json_from()
        self.assertTrue((await new.connect())[0])
        await new.receive_json_from()
        request_id = "owner-probe"
        key = f"lens:lensnode_health:{self.lensnode.uuid}:{request_id}"
        await old.send_json_to({"type": "health_probe_ack", "request_id": request_id})
        await old.send_json_to({"type": "heartbeat"})
        await old.receive_json_from()
        self.assertIsNone(await database_sync_to_async(cache.get)(key))
        await new.send_json_to({"type": "health_probe_ack", "request_id": request_id})
        await new.send_json_to({"type": "heartbeat"})
        await new.receive_json_from()
        self.assertTrue(await database_sync_to_async(cache.get)(key))
        await old.disconnect()
        await new.disconnect()

    async def _superseded_connection_command(self, token, runtime):
        from channels.layers import get_channel_layer
        from channels.testing import WebsocketCommunicator
        from lens.services import lensnode_group_name

        old = WebsocketCommunicator(application, f"/ws/lens/lensnodes/?token={token}")
        new = WebsocketCommunicator(application, f"/ws/lens/lensnodes/?token={token}")
        self.assertTrue((await old.connect())[0])
        await old.receive_json_from()
        self.assertTrue((await new.connect())[0])
        await new.receive_json_from()
        await new.send_json_to({"type": "hello", "labels": self.lensnode.labels})
        self.assertEqual((await new.receive_json_from())["type"], "hello_ack")
        payload = {"type": "run_start", "run_uuid": "example", SNAPSHOT_KEY: runtime}
        await get_channel_layer().group_send(
            lensnode_group_name(self.lensnode.uuid),
            {"type": "lensnode.command", "payload": payload},
        )
        self.assertEqual(await new.receive_json_from(), payload)
        self.assertTrue(await old.receive_nothing(timeout=0.2))
        cancel = {"type": "run_cancel", "run_uuid": "example"}
        await get_channel_layer().group_send(
            lensnode_group_name(self.lensnode.uuid),
            {"type": "lensnode.command", "payload": cancel},
        )
        self.assertEqual(await old.receive_json_from(), cancel)
        self.assertEqual(await new.receive_json_from(), cancel)
        await old.disconnect()
        await new.disconnect()

    async def _superseded_connection_report(self, token, frame_type):
        from channels.db import database_sync_to_async
        from channels.testing import WebsocketCommunicator

        old = WebsocketCommunicator(application, f"/ws/lens/lensnodes/?token={token}")
        new = WebsocketCommunicator(application, f"/ws/lens/lensnodes/?token={token}")
        self.assertTrue((await old.connect())[0])
        await old.receive_json_from()
        old_owner = await database_sync_to_async(
            lambda: LensNode.objects.get(pk=self.lensnode.pk).connection_id
        )()
        self.assertTrue((await new.connect())[0])
        await new.receive_json_from()
        new_owner = await database_sync_to_async(
            lambda: LensNode.objects.get(pk=self.lensnode.pk).connection_id
        )()
        self.assertNotEqual(old_owner, new_owner)
        await old.send_json_to({"type": frame_type, "labels": {"source": "old"}})
        response = await old.receive_output()
        node = await database_sync_to_async(LensNode.objects.get)(pk=self.lensnode.pk)
        self.assertEqual(node.connection_id, new_owner)
        self.assertNotEqual(node.labels, {"source": "old"})
        self.assertEqual(response["type"], "websocket.send")
        self.assertIn('"superseded": true', response["text"])
        from channels.layers import get_channel_layer
        from lens.services import lensnode_group_name

        cancel = {"type": "run_cancel", "run_uuid": "example"}
        await get_channel_layer().group_send(
            lensnode_group_name(self.lensnode.uuid),
            {"type": "lensnode.command", "payload": cancel},
        )
        self.assertEqual(await old.receive_json_from(), cancel)
        self.assertEqual(await new.receive_json_from(), cancel)
        await old.disconnect()
        await new.disconnect()

    async def _connect_then_disconnect(self, token):
        from channels.testing import WebsocketCommunicator

        communicator = WebsocketCommunicator(
            application,
            f"/ws/lens/lensnodes/?token={token}",
        )
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.receive_json_from()
        await communicator.disconnect()

    async def _connect_clear_owner_then_disconnect(self, token):
        from channels.db import database_sync_to_async
        from channels.testing import WebsocketCommunicator

        communicator = WebsocketCommunicator(
            application,
            f"/ws/lens/lensnodes/?token={token}",
        )
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.receive_json_from()
        # Simulate lensnode_health_task getting there first.
        await database_sync_to_async(
            LensNode.objects.filter(uuid=self.lensnode.uuid).update
        )(status=LensNode.Status.OFFLINE, connection_id="")
        await communicator.disconnect()
