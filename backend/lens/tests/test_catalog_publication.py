"""Platform catalog publication is atomic and scoped to official resources."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import close_old_connections
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuditLog, Profile, Tenant, TenantDelegation, TenantMembership
from lens.models import Assistant, AssistantMCP, AssistantSkill, MCPServer, Skill, TenantMCPServer, TenantSkill
from lens.services import build_loaded_mcps, build_loaded_skills


class CatalogPublicationTests(TestCase):
    """Only platform administrators may publish a stable selection."""

    def setUp(self):
        self.platform = get_user_model().objects.create_user(username="publication-platform")
        Profile.objects.update_or_create(user=self.platform, defaults={"platform_role": "super_admin"})
        tenant = Tenant.objects.create(name="Publication", slug="publication")
        self.tenant_admin = get_user_model().objects.create_user(username="publication-tenant")
        TenantMembership.objects.create(user=self.tenant_admin, tenant=tenant, role="tenant_admin")
        self.private = Skill.objects.create(name="Private", tenant=tenant, enabled=False)
        self.skill = Skill.objects.create(name="Official skill", enabled=False)
        self.mcp = MCPServer.objects.create(name="Official MCP", transport="url", enabled=False)
        self.client = APIClient()
        self.client.force_authenticate(self.platform)

    @staticmethod
    def selection(resource):
        """Capture the resource state the operator selected."""

        return {"uuid": str(resource.uuid), "updated_at": resource.updated_at.isoformat()}

    def test_publish_and_unpublish_both_catalog_types(self):
        for path, resource in [("skills", self.skill), ("mcp-servers", self.mcp)]:
            with self.subTest(path=path):
                url = f"/api/lens/admin/{path}/bulk-publication/"
                response = self.client.post(url, {"items": [self.selection(resource)], "enabled": True}, format="json")
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data, {"updated": 1, "skipped": 0})
                resource.refresh_from_db()
                self.assertTrue(resource.enabled)
                self.assertTrue(
                    AuditLog.objects.filter(
                        action=f"catalog.{'skill' if path == 'skills' else 'mcp'}.publication",
                        resource_id=str(resource.uuid),
                    ).exists()
                )
                response = self.client.post(url, {"items": [self.selection(resource)], "enabled": False}, format="json")
                self.assertEqual(response.status_code, 200, response.data)
                resource.refresh_from_db()
                self.assertFalse(resource.enabled)

    def test_tenant_admin_cannot_publish_official_or_private_resources(self):
        self.client.force_authenticate(self.tenant_admin)
        url = "/api/lens/admin/skills/bulk-publication/"
        for resource in (self.skill, self.private):
            response = self.client.post(url, {"items": [self.selection(resource)], "enabled": True}, format="json")
            self.assertEqual(response.status_code, 403, response.data)
            resource.refresh_from_db()
            self.assertFalse(resource.enabled)

    def test_foreign_or_stale_item_rejects_the_whole_selection(self):
        url = "/api/lens/admin/skills/bulk-publication/"
        second = Skill.objects.create(name="Second official", enabled=False)
        stale = {"uuid": str(second.uuid), "updated_at": (second.updated_at - timedelta(seconds=1)).isoformat()}
        for bad in [self.selection(self.private), stale]:
            response = self.client.post(
                url, {"items": [self.selection(self.skill), bad], "enabled": True}, format="json"
            )
            self.assertIn(response.status_code, (404, 409), response.data)
            self.skill.refresh_from_db()
            second.refresh_from_db()
            self.assertFalse(self.skill.enabled)
            self.assertFalse(second.enabled)

    def test_invalid_or_duplicate_items_are_rejected(self):
        url = "/api/lens/admin/skills/bulk-publication/"
        for payload in [
            {"items": [], "enabled": True},
            {"items": [self.selection(self.skill)] * 2, "enabled": True},
            {"items": [self.selection(self.skill)] * 101, "enabled": True},
            {"items": [self.selection(self.skill)], "enabled": "false"},
        ]:
            response = self.client.post(url, payload, format="json")
            self.assertEqual(response.status_code, 400, response.data)
        self.skill.refresh_from_db()
        self.assertFalse(self.skill.enabled)

    def test_unpublish_excludes_bound_resources_and_republish_restores_them(self):
        tenant = self.private.tenant
        assistant = Assistant.objects.create(name="Catalog", slug="publication-assistant", tenant=tenant)
        AssistantSkill.objects.create(assistant=assistant, skill=self.skill)
        AssistantMCP.objects.create(assistant=assistant, mcp=self.mcp)
        TenantSkill.objects.create(tenant=tenant, skill=self.skill, enabled=True)
        TenantMCPServer.objects.create(tenant=tenant, mcp=self.mcp, enabled=True)
        for path, resource, loaded in [
            ("skills", self.skill, build_loaded_skills),
            ("mcp-servers", self.mcp, build_loaded_mcps),
        ]:
            url = f"/api/lens/admin/{path}/bulk-publication/"
            self.assertEqual(loaded(assistant), [])
            response = self.client.post(url, {"items": [self.selection(resource)], "enabled": True}, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(len(loaded(assistant)), 1)
            resource.refresh_from_db()
            response = self.client.post(url, {"items": [self.selection(resource)], "enabled": False}, format="json")
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(loaded(assistant), [])

    def test_unchanged_resources_are_reported_as_skipped(self):
        response = self.client.post(
            "/api/lens/admin/skills/bulk-publication/",
            {"items": [self.selection(self.skill)], "enabled": False},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, {"updated": 0, "skipped": 1})

    def test_audit_failure_rolls_back_publication(self):
        with patch("lens.views.catalog.record_audit", return_value=None):
            response = self.client.post(
                "/api/lens/admin/skills/bulk-publication/",
                {"items": [self.selection(self.skill)], "enabled": True},
                format="json",
            )
        self.assertEqual(response.status_code, 503, response.data)
        self.skill.refresh_from_db()
        self.assertFalse(self.skill.enabled)

    def test_readonly_delegation_cannot_modify_platform_catalog(self):
        delegation = TenantDelegation.objects.create(
            platform_user=self.platform,
            tenant=self.private.tenant,
            mode="readonly",
            expires_at=timezone.now() + timedelta(hours=1),
        )
        self.client.credentials(HTTP_X_DELEGATION_ID=str(delegation.uuid), HTTP_X_CATALOG_SCOPE="official")
        response = self.client.post(
            "/api/lens/admin/skills/bulk-publication/",
            {"items": [self.selection(self.skill)], "enabled": True},
            format="json",
        )
        self.assertEqual(response.status_code, 403, response.data)
        self.skill.refresh_from_db()
        self.assertFalse(self.skill.enabled)


class CatalogPublicationConcurrencyTests(TransactionTestCase):
    """A concurrent publication cannot reuse a stale selection."""

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_requests_accept_one_selection_only(self):
        user = get_user_model().objects.create_user(username="publication-race")
        Profile.objects.update_or_create(user=user, defaults={"platform_role": "super_admin"})
        skill = Skill.objects.create(name="Race", enabled=False)
        payload = {"items": [CatalogPublicationTests.selection(skill)], "enabled": True}
        barrier = Barrier(2)

        def publish():
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user)
                barrier.wait(timeout=10)
                return client.post("/api/lens/admin/skills/bulk-publication/", payload, format="json").status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(lambda _: publish(), range(2)))
        self.assertEqual(sorted(responses), [200, 409])
        skill.refresh_from_db()
        self.assertTrue(skill.enabled)
