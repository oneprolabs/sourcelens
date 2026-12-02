"""Node load history records observed workload without inventing gaps."""

from datetime import timedelta
from unittest.mock import patch

from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile, Tenant, TenantMembership
from core.asgi import application
from lens.lensnode_auth import issue_lensnode_token
from lens.models import Assistant, LensNode, Message, Run, Session
from lens.node_load_history import load_history, record_node_load_sample


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class NodeLoadHistoryTests(TestCase):
    """Sample and expose bounded, platform-only node workload history."""

    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(username="load-admin", is_staff=True)
        Profile.objects.update_or_create(user=self.user, defaults={"platform_role": "super_admin"})
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.node = LensNode.objects.create(name="Load node", enrollment_status="approved")
        self.other = LensNode.objects.create(name="Other node", enrollment_status="approved")
        assistant = Assistant.objects.create(name="Load assistant", slug="load-assistant", lensnode=self.node)
        session = Session.objects.create(assistant=assistant, user=self.user)
        self.message = Message.objects.create(session=session, role="user", sequence=1)
        self.session = session
        self.now = timezone.now().replace(second=0, microsecond=0)
        self.url = f"/api/lens/admin/lensnodes/{self.node.uuid}/load-history/"

    def run_with_status(self, node, status):
        return Run.objects.create(session=self.session, input_message=self.message, lensnode=node, status=status)

    def test_samples_count_only_running_and_streaming_for_one_node(self):
        self.run_with_status(self.node, Run.Status.RUNNING)
        self.run_with_status(self.node, Run.Status.STREAMING)
        self.run_with_status(self.node, Run.Status.QUEUED)
        self.run_with_status(self.other, Run.Status.RUNNING)
        record_node_load_sample(self.node.pk, self.node.uuid, self.now - timedelta(minutes=2))
        self.run_with_status(self.node, Run.Status.RUNNING)
        record_node_load_sample(self.node.pk, self.node.uuid, self.now - timedelta(minutes=2))
        record_node_load_sample(self.node.pk, self.node.uuid, self.now)
        with patch("lens.node_load_history.timezone.now", return_value=self.now):
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        samples = response.data["samples"]
        self.assertEqual(len(samples), 60)
        self.assertEqual([point["active_run_count"] for point in samples[-3:]], [2, None, 3])
        self.assertEqual(samples[-1]["timestamp"], self.now.isoformat())
        self.assertIsNone(samples[0]["active_run_count"])

    def test_node_history_is_restricted_to_platform_administrators(self):
        tenant = Tenant.objects.create(name="Tenant", slug="node-load-tenant")
        user = get_user_model().objects.create_user(username="load-tenant-admin")
        TenantMembership.objects.create(tenant=tenant, user=user, role="tenant_admin")
        self.client.force_authenticate(user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_authenticate(self.user)
        with patch("lens.views.lensnodes.is_delegated_request", return_value=True):
            self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_cache_failure_does_not_break_sampling_caller(self):
        with patch("lens.node_load_history.cache.add", side_effect=ConnectionError):
            record_node_load_sample(self.node.pk, self.node.uuid, self.now)

    def test_cache_read_failure_is_reported(self):
        with patch("lens.node_load_history.cache.get_many", side_effect=ConnectionError):
            self.assertEqual(self.client.get(self.url).status_code, 503)


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class NodeLoadHeartbeatTests(TransactionTestCase):
    """A real LensNode heartbeat creates a load sample."""

    def test_heartbeat_records_sample(self):
        cache.clear()
        node = LensNode.objects.create(name="Heartbeat node", enrollment_status="approved")
        token = issue_lensnode_token(node)

        async def send_heartbeat():
            communicator = WebsocketCommunicator(application, f"/ws/lens/lensnodes/?token={token}")
            connected, _ = await communicator.connect()
            self.assertTrue(connected)
            await communicator.receive_json_from()
            await communicator.send_json_to({"type": "heartbeat"})
            self.assertEqual((await communicator.receive_json_from())["type"], "heartbeat_ack")
            await communicator.disconnect()

        async_to_sync(send_heartbeat)()
        samples = [sample for sample in load_history(node.uuid)[-2:] if sample["sampled_at"] is not None]
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0]["active_run_count"], 0)
