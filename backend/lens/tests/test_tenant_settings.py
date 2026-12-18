"""Tenant-scoped settings for Smart Collaboration coordination models."""

import uuid
from datetime import timedelta

from agentcore_metering.adapters.django.models import LLMConfig
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuditLog, Profile, Tenant, TenantDelegation, TenantMembership
from lens.models import (
    Assistant,
    GlobalSetting,
    LensNode,
    LLMConfigScope,
    Run,
    Session,
    TenantSetting,
)

KEY = "lens.smart_collaboration.model_ref"
URL = "/api/lens/admin/tenant-settings/"


class TenantSettingTests(TestCase):
    """Tenant administrators own Smart Collaboration model settings."""

    def setUp(self):
        self.a = Tenant.objects.create(name="Settings A", slug="settings-a")
        self.b = Tenant.objects.create(name="Settings B", slug="settings-b")
        users = get_user_model()
        self.admin = users.objects.create_user(username="settings-admin", is_staff=True)
        self.member = users.objects.create_user(username="settings-member")
        self.platform = users.objects.create_user(username="settings-platform")
        Profile.objects.update_or_create(
            user=self.platform,
            defaults={"platform_role": Profile.PlatformRole.SUPER_ADMIN},
        )
        Profile.objects.filter(user=self.admin).update(platform_role="")
        Profile.objects.filter(user=self.member).update(platform_role="")
        TenantMembership.objects.create(user=self.admin, tenant=self.a, role="tenant_admin")
        TenantMembership.objects.create(user=self.member, tenant=self.a)
        self.default_model_a = self.model(self.a, "11111111-1111-1111-1111-111111111111", is_default=True)
        self.selected_model_a = self.model(self.a, "22222222-2222-2222-2222-222222222222")
        self.model_a_second = self.model(self.a, "33333333-3333-3333-3333-333333333333")
        self.model_b = self.model(self.b, "44444444-4444-4444-4444-444444444444")
        self.disabled_model_a = self.model(
            self.a,
            "55555555-5555-5555-5555-555555555555",
            is_active=False,
        )
        self.platform_model = self.model(None, "66666666-6666-6666-6666-666666666666")
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.node = LensNode.objects.create(
            name="Settings node",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            tasks=[{"name": "general_chat"}],
        )
        self.assistant = Assistant.objects.create(
            tenant=self.a,
            name="Direct Assistant",
            slug="settings-direct-assistant",
            lensnode=self.node,
            visibility=Assistant.Visibility.PUBLIC,
            selected_task="general_chat",
        )

    def model(self, tenant, ref, is_active=True, is_default=False):
        """Create one owned LLM configuration."""

        config = LLMConfig.objects.create(
            uuid=uuid.UUID(ref),
            provider="openai",
            model_type=LLMConfig.MODEL_TYPE_LLM,
            config={"model": "gpt-4o-mini"},
            is_active=is_active,
            is_default=is_default,
        )
        LLMConfigScope.objects.create(config=config, tenant=tenant)
        return config

    def create_setting(self, value="", tenant=None):
        """Create a tenant setting directly through the API."""

        response = self.client.post(
            URL,
            {"key": KEY, "value": value, "description": "Smart coordinator"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response

    def hidden_coordinator(self, tenant=None):
        """Return the hidden Smart Collaboration coordinator for a tenant."""

        return Assistant.objects.get(
            tenant=tenant or self.a,
            slug__in=[
                f"__system-smart-collaboration__-{(tenant or self.a).pk}",
                "__system-smart-collaboration__",
            ],
        )

    def test_tenant_admin_manages_setting_and_refreshes_hidden_coordinator(self):
        """Create, update, clear, and refresh derived coordinator state."""

        created = self.create_setting(str(self.selected_model_a.uuid))
        self.assertEqual(created.data["key"], KEY)
        self.assertEqual(created.data["value"], str(self.selected_model_a.uuid))
        setting = TenantSetting.objects.get(tenant=self.a, key=KEY)
        self.assertEqual(setting.value, str(self.selected_model_a.uuid))
        coordinator = self.hidden_coordinator()
        self.assertTrue(coordinator.is_system)
        self.assertEqual(coordinator.agent_model_ref, self.selected_model_a.uuid)
        audit = AuditLog.objects.get(action="tenant_setting.create")
        self.assertEqual(audit.tenant, self.a)
        self.assertEqual(audit.resource_id, KEY)
        self.assertNotIn(str(self.selected_model_a.uuid), str(audit.metadata))

        updated = self.client.patch(
            f"{URL}{KEY}/",
            {"value": str(self.model_a_second.uuid)},
            format="json",
        )
        self.assertEqual(updated.status_code, 200, updated.data)
        coordinator.refresh_from_db()
        self.assertEqual(coordinator.agent_model_ref, self.model_a_second.uuid)
        self.assertEqual(
            Assistant.objects.filter(tenant=self.a, is_system=True).count(),
            1,
        )
        self.assertTrue(AuditLog.objects.filter(action="tenant_setting.update").exists())

        cleared = self.client.patch(
            f"{URL}{KEY}/",
            {"value": ""},
            format="json",
        )
        self.assertEqual(cleared.status_code, 200, cleared.data)
        coordinator.refresh_from_db()
        self.assertEqual(coordinator.agent_model_ref, self.default_model_a.uuid)

        listed = self.client.get(URL)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.data), 1)
        self.assertEqual(listed.data[0]["key"], KEY)

    def test_tenant_setting_validates_tenant_owned_active_models(self):
        """Foreign, platform, inactive, malformed and unknown values are rejected."""

        for value in (
            str(self.model_b.uuid),
            str(self.disabled_model_a.uuid),
            str(self.platform_model.uuid),
            "not-a-uuid",
            123,
        ):
            with self.subTest(value=value):
                response = self.client.post(
                    URL,
                    {"key": KEY, "value": value},
                    format="json",
                )
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn("value", response.data)
        response = self.client.post(
            URL,
            {"key": "lens.unknown.setting", "value": ""},
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("key", response.data)
        self.assertFalse(TenantSetting.objects.exists())

    def test_tenant_member_and_undelegated_platform_admin_are_denied(self):
        """Only active tenant admins or valid delegations can manage settings."""

        for user in (self.member, self.platform):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(URL).status_code, 403)
            self.assertEqual(
                self.client.post(URL, {"key": KEY, "value": ""}, format="json").status_code,
                403,
            )

    def test_delegated_platform_access_is_audited_and_readonly_blocks_writes(self):
        """Operational delegations write for the tenant; readonly ones only read."""

        delegation = TenantDelegation.objects.create(
            platform_user=self.platform,
            tenant=self.a,
            mode="operational",
            expires_at=timezone.now() + timedelta(hours=1),
        )
        headers = {"HTTP_X_DELEGATION_ID": str(delegation.uuid)}
        self.client.force_authenticate(self.platform)
        response = self.client.post(
            URL,
            {"key": KEY, "value": str(self.selected_model_a.uuid)},
            format="json",
            **headers,
        )
        self.assertEqual(response.status_code, 201, response.data)
        audit = AuditLog.objects.get(action="tenant_setting.create")
        self.assertEqual(audit.tenant, self.a)
        self.assertEqual(audit.actor_user, self.platform)
        self.assertEqual(audit.delegation, delegation)

        delegation.mode = "readonly"
        delegation.save(update_fields=["mode"])
        self.assertEqual(self.client.get(URL, **headers).status_code, 200)
        self.assertEqual(
            self.client.patch(
                f"{URL}{KEY}/",
                {"value": str(self.model_a_second.uuid)},
                format="json",
                **headers,
            ).status_code,
            403,
        )
        self.assertEqual(self.client.delete(f"{URL}{KEY}/", **headers).status_code, 403)
        setting = TenantSetting.objects.get(tenant=self.a, key=KEY)
        self.assertEqual(setting.value, str(self.selected_model_a.uuid))

    def test_tenant_setting_is_isolated_across_tenants(self):
        """Another tenant cannot read or modify this tenant's setting."""

        TenantSetting.objects.create(
            tenant=self.b,
            key=KEY,
            value=str(self.model_b.uuid),
        )
        self.assertEqual(self.client.get(URL).data, [])
        self.assertEqual(self.client.get(f"{URL}{KEY}/").status_code, 404)
        self.create_setting(str(self.selected_model_a.uuid))
        setting_b = TenantSetting.objects.get(tenant=self.b, key=KEY)
        self.assertEqual(setting_b.value, str(self.model_b.uuid))
        response = self.client.post(
            URL,
            {"key": KEY, "value": str(self.model_a_second.uuid)},
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self.client.delete(f"{URL}{KEY}/").status_code, 204)
        self.assertFalse(TenantSetting.objects.filter(tenant=self.a).exists())
        self.assertTrue(TenantSetting.objects.filter(tenant=self.b).exists())

    def test_clearing_last_model_removes_stale_coordinator_reference(self):
        """Deleting the setting without any available tenant LLM clears stale model state."""

        legacy = Assistant.objects.create(
            tenant=self.a,
            name="Smart Collaboration",
            slug="__system-smart-collaboration__",
            capability=Assistant.Capability.GENERAL_CHAT,
            agent_model_ref=self.selected_model_a.uuid,
            is_system=True,
        )
        TenantSetting.objects.create(
            tenant=self.a,
            key=KEY,
            value=str(self.selected_model_a.uuid),
        )
        for model in (self.default_model_a, self.selected_model_a, self.model_a_second):
            model.is_active = False
            model.save(update_fields=["is_active"])
        response = self.client.delete(f"{URL}{KEY}/")
        self.assertEqual(response.status_code, 204, response.data)
        legacy.refresh_from_db()
        self.assertIsNone(legacy.agent_model_ref)
        self.assertTrue(AuditLog.objects.filter(action="tenant_setting.delete").exists())

    def test_existing_session_runs_use_refreshed_tenant_model(self):
        """Existing Smart sessions pick up setting changes on their next Run."""

        legacy = Assistant.objects.create(
            tenant=self.a,
            name="Smart Collaboration",
            slug="__system-smart-collaboration__",
            capability=Assistant.Capability.GENERAL_CHAT,
            agent_model_ref=self.selected_model_a.uuid,
            is_system=True,
        )
        session = Session.objects.create(
            tenant=self.a,
            assistant=legacy,
            user=self.admin,
            routing_mode=Session.RoutingMode.SMART,
            allowed_assistant_uuids=[str(self.assistant.uuid)],
        )
        self.create_setting(str(self.selected_model_a.uuid))
        self.assertEqual(Assistant.objects.filter(tenant=self.a, is_system=True).count(), 1)
        self.assertEqual(self.hidden_coordinator().pk, legacy.pk)

        self.client.patch(
            f"{URL}{KEY}/",
            {"value": str(self.model_a_second.uuid)},
            format="json",
        )
        legacy.refresh_from_db()
        self.assertEqual(legacy.agent_model_ref, self.model_a_second.uuid)
        run_response = self.client.post(
            f"/api/lens/sessions/{session.uuid}/runs/",
            {"question": "Coordinate after update.", "enqueue": False},
            format="json",
        )
        self.assertEqual(run_response.status_code, 201, run_response.data)
        run = Run.objects.get(uuid=run_response.data["uuid"])
        self.assertEqual(
            run.execution.runtime_snapshot["model_refs"]["agent"],
            str(self.model_a_second.uuid),
        )

        new_session = self.client.post(
            "/api/lens/sessions/",
            {
                "routing_mode": "smart",
                "allowed_assistant_uuids": [str(self.assistant.uuid)],
            },
            format="json",
        )
        self.assertEqual(new_session.status_code, 201, new_session.data)
        self.assertEqual(
            str(Session.objects.get(uuid=new_session.data["uuid"]).assistant.agent_model_ref),
            str(self.model_a_second.uuid),
        )

    def test_platform_global_setting_rejects_smart_collaboration_model(self):
        """The platform setting API no longer writes the tenant-owned key."""

        self.client.force_authenticate(self.platform)
        for response in (
            self.client.post(
                "/api/lens/admin/global-settings/",
                {"key": KEY, "value": str(self.platform_model.uuid)},
                format="json",
            ),
            self.client.patch(
                f"/api/lens/admin/global-settings/{KEY}/",
                {"value": str(self.platform_model.uuid)},
                format="json",
            ),
            self.client.patch(
                "/api/lens/admin/global-settings/",
                {"settings": [{"key": KEY, "value": str(self.platform_model.uuid)}]},
                format="json",
            ),
        ):
            self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(GlobalSetting.objects.filter(key=KEY).exists())
