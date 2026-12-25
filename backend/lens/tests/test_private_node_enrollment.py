"""Tenant-owned node enrollment and approval boundaries."""

from datetime import timedelta
from importlib import import_module

from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantDelegation, TenantMembership
from core.asgi import application
from lens.datasource.services import resolve_datasource_lensnode, validate_datasource_lensnode
from lens.evaluation.engine.runner import evaluation_candidate_nodes
from lens.lensnode_auth import issue_lensnode_token, token_matches
from lens.models import Assistant, DataSource, GlobalSetting, LensNode, TenantNodePolicy
from lens.node_access import nodes_available_to_tenant
from lens.runtime_capabilities import runtime_requirement
from lens.services import LensNodeDispatchError, select_execution_lensnode
from lens.tests.runtime_fixtures import runtime_node


class PrivateNodeEnrollmentTests(TestCase):
    """Private nodes require approval and never become shared grants."""

    def setUp(self):
        self.tenant = Tenant.objects.create(name="Owner", slug="private-owner")
        self.other = Tenant.objects.create(name="Other", slug="private-other")
        self.admin = get_user_model().objects.create_user(username="private-admin")
        self.member = get_user_model().objects.create_user(username="private-member")
        self.platform = get_user_model().objects.create_superuser(username="private-platform", password="test")
        TenantMembership.objects.create(tenant=self.tenant, user=self.admin, role="tenant_admin")
        TenantMembership.objects.create(tenant=self.other, user=self.member, role="tenant_admin")
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.url = "/api/lens/admin/lensnodes/private/"

    def test_registration_approval_and_tenant_isolation(self):
        GlobalSetting.objects.create(key="lensnode.image", value="example.test/lensnode:custom")
        response = self.client.post(self.url, {"name": "  Tenant worker  "}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["image"], "example.test/lensnode:custom")
        self.assertEqual(response["Cache-Control"], "no-store")
        node = LensNode.objects.get(uuid=response.data["uuid"])
        self.assertEqual(node.name, "Tenant worker")
        self.assertEqual(node.owner_tenant, self.tenant)
        self.assertEqual(node.enrollment_status, "pending")
        self.assertTrue(token_matches(node, response.data["token"]))
        self.assertNotEqual(node.auth_token_hash, response.data["token"])
        self.assertFalse(nodes_available_to_tenant(self.tenant.pk).filter(pk=node.pk).exists())
        self.assertNotIn("token", self.client.get(self.url).data[0])
        self.assertFalse(self.client.get("/api/lens/admin/lensnodes/available/").data)

        self.client.force_authenticate(self.platform)
        self.assertEqual(self.client.post(f"/api/lens/admin/lensnodes/{node.uuid}/approve/").status_code, 200)
        node.refresh_from_db()
        self.assertEqual(node.enrollment_status, "private_approved")
        self.assertFalse(LensNode.objects.filter(pk=node.pk, enrollment_status="approved").exists())
        with self.assertRaises(IntegrityError), transaction.atomic():
            LensNode.objects.filter(pk=node.pk).update(enrollment_status="approved")
        with self.assertRaises(IntegrityError), transaction.atomic():
            LensNode.objects.create(name="Shared", enrollment_status="private_approved")
        node_url = f"/api/lens/admin/lensnodes/{node.uuid}/"
        self.assertEqual(self.client.get(node_url).data["enrollment_status"], "approved")
        self.assertEqual(self.client.patch(node_url, {"enrollment_status": "approved"}, format="json").status_code, 200)
        self.assertEqual(self.client.post(f"{node_url}issue-token/").status_code, 200)
        self.assertTrue(nodes_available_to_tenant(self.tenant.pk).filter(pk=node.pk).exists())
        self.assertFalse(nodes_available_to_tenant(self.other.pk).filter(pk=node.pk).exists())
        self.assertFalse(nodes_available_to_tenant(None).filter(pk=node.pk).exists())
        self.assertFalse(self.client.get("/api/lens/admin/lensnodes/available/").data)
        TenantNodePolicy.objects.create(tenant=self.other).nodes.add(node)
        self.assertFalse(nodes_available_to_tenant(self.other.pk).filter(pk=node.pk).exists())
        self.assertEqual(
            self.client.get("/api/lens/admin/lensnodes/available/", {"tenant_uuid": self.other.uuid}).data, []
        )

        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get(self.url).data, [])
        self.assertFalse(self.client.get("/api/lens/admin/lensnodes/available/").data)
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(self.url).data[0]["enrollment_status"], "approved")
        self.assertEqual(self.client.get("/api/lens/admin/lensnodes/available/").data[0]["uuid"], node.uuid)

    def test_dispatch_uses_private_node_only_for_its_owner(self):
        node = runtime_node(
            name="Private",
            owner_tenant=self.tenant,
            status="online",
            enrollment_status="private_approved",
            tasks=[{"name": "knowledge_qa"}],
        )
        assistant = Assistant.objects.create(
            name="Assistant", slug="private-assistant", lensnode=node, selected_task="knowledge_qa"
        )
        requirement = runtime_requirement("knowledge_qa", runtime_id=assistant.runtime_id, profile="interactive")
        self.assertEqual(select_execution_lensnode(assistant, tenant_id=self.tenant.pk, agent_runtime=requirement), node)
        self.assertEqual(evaluation_candidate_nodes(assistant, tenant_id=self.tenant.pk), [node])
        self.assertEqual(evaluation_candidate_nodes(assistant, tenant_id=self.other.pk), [])
        assistant.lensnode = None
        self.assertEqual(select_execution_lensnode(assistant, tenant_id=self.tenant.pk, agent_runtime=requirement), node)
        datasource = DataSource.objects.create(name="Private data", tenant=self.tenant)
        validate_datasource_lensnode(node, datasource=datasource)
        self.assertEqual(resolve_datasource_lensnode(datasource), node)
        with self.assertRaisesMessage(LensNodeDispatchError, "LENSNODE_UNAVAILABLE"):
            select_execution_lensnode(assistant, tenant_id=self.other.pk, agent_runtime=requirement)
        with self.assertRaisesMessage(LensNodeDispatchError, "LENSNODE_UNAVAILABLE"):
            select_execution_lensnode(assistant, tenant_id=None, agent_runtime=requirement)

    def test_roles_and_delegation(self):
        self.assertEqual(self.client.post(self.url, {"name": " "}, format="json").status_code, 400)
        self.client.force_authenticate(self.platform)
        self.assertEqual(self.client.post(self.url, {"name": "Private"}, format="json").status_code, 403)
        delegation = TenantDelegation.objects.create(
            platform_user=self.platform,
            tenant=self.tenant,
            mode="readonly",
            expires_at=timezone.now() + timedelta(hours=1),
        )
        header = {"HTTP_X_DELEGATION_ID": str(delegation.uuid)}
        self.assertEqual(self.client.get(self.url, **header).status_code, 200)
        self.assertEqual(self.client.post(self.url, {"name": "Private"}, format="json", **header).status_code, 403)
        delegation.mode = "operational"
        delegation.save(update_fields=["mode"])
        self.assertEqual(self.client.post(self.url, {"name": "Private"}, format="json", **header).status_code, 201)
        delegation.expires_at = timezone.now() - timedelta(seconds=1)
        delegation.save(update_fields=["expires_at"])
        self.assertEqual(self.client.get(self.url, **header).status_code, 403)

    def test_migration_cannot_restore_legacy_approval_with_private_nodes(self):
        LensNode.objects.create(name="Private", owner_tenant=self.tenant)
        migration = import_module("lens.migrations.0070_multitenancy")
        with self.assertRaisesMessage(RuntimeError, "Remove private nodes"):
            migration.restore_private_approvals(apps, None)


class PrivateNodeTransportTests(TransactionTestCase):
    """The issued credential is rejected until a platform approval."""

    def test_pending_token_connects_only_after_approval(self):
        tenant = Tenant.objects.create(name="Owner", slug="private-transport")
        node = LensNode.objects.create(name="Private", owner_tenant=tenant, enrollment_status="pending")
        token = issue_lensnode_token(node)

        async def try_connect():
            communicator = WebsocketCommunicator(application, f"/ws/lens/lensnodes/?token={token}")
            connected, _ = await communicator.connect()
            if connected:
                await communicator.receive_json_from()
                await communicator.send_json_to({"type": "heartbeat"})
                self.assertEqual((await communicator.receive_json_from())["type"], "heartbeat_ack")
                await communicator.disconnect()
            return connected

        self.assertFalse(async_to_sync(try_connect)())
        node.enrollment_status = "private_approved"
        node.save(update_fields=["enrollment_status"])
        self.assertTrue(async_to_sync(try_connect)())
