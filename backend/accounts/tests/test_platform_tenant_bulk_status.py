"""Platform tenant status transitions preserve onboarding and delegation boundaries."""

from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuditLog, Profile, Tenant, TenantDelegation, TenantMembership


class PlatformTenantBulkStatusTests(TestCase):
    """Only platform administrators may transition already activated tenants."""

    url = "/api/v1/platform/tenants/bulk-status"

    def setUp(self):
        self.platform = get_user_model().objects.create_user(username="bulk-platform")
        Profile.objects.filter(user=self.platform).update(platform_role=Profile.PlatformRole.SUPER_ADMIN)
        self.member = get_user_model().objects.create_user(username="bulk-member")
        self.active = Tenant.objects.create(name="Active", slug="bulk-active")
        self.pending = Tenant.objects.create(name="Pending", slug="bulk-pending", status="pending")
        self.suspended = Tenant.objects.create(name="Suspended", slug="bulk-suspended", status="suspended")
        TenantMembership.objects.create(tenant=self.active, user=self.member, role="tenant_admin")
        self.client = APIClient()
        self.client.force_authenticate(self.platform)

    def payload(self, action, *tenants):
        return {
            "action": action,
            "tenants": [
                {"uuid": str(t.pk), "status": t.status, "updated_at": t.updated_at.isoformat()} for t in tenants
            ],
        }

    def test_suspend_and_restore_keep_pending_tenant_pending(self):
        delegation = TenantDelegation.objects.create(
            tenant=self.active, platform_user=self.platform, expires_at=timezone.now() + timedelta(hours=1)
        )
        response = self.client.post(self.url, self.payload("suspend", self.active, self.pending), format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((response.data["changed"], response.data["skipped"]), (1, 1))
        self.active.refresh_from_db()
        self.pending.refresh_from_db()
        delegation.refresh_from_db()
        self.assertEqual(self.active.status, "suspended")
        self.assertEqual(self.pending.status, "pending")
        self.assertEqual(delegation.status, "revoked")
        self.assertTrue(AuditLog.objects.filter(action="tenant.suspend", tenant=self.active).exists())
        member_client = APIClient()
        member_client.force_authenticate(self.member)
        self.assertEqual(member_client.get("/api/v1/tenant").status_code, 403)

        response = self.client.post(self.url, self.payload("activate", self.active, self.pending), format="json")
        self.assertEqual((response.data["changed"], response.data["skipped"]), (1, 1))
        self.active.refresh_from_db()
        self.pending.refresh_from_db()
        delegation.refresh_from_db()
        self.assertEqual(self.active.status, "active")
        self.assertEqual(self.pending.status, "pending")
        self.assertEqual(delegation.status, "revoked")
        self.assertEqual(member_client.get("/api/v1/tenant").status_code, 200)

    def test_stale_or_unknown_selection_rejects_entire_batch(self):
        stale = self.payload("suspend", self.active, self.suspended)
        stale["tenants"][1]["status"] = "active"
        for payload in (
            stale,
            self.payload("suspend", self.active)
            | {
                "tenants": self.payload("suspend", self.active)["tenants"]
                + [{"uuid": str(uuid4()), "status": "active", "updated_at": self.active.updated_at.isoformat()}]
            },
        ):
            response = self.client.post(self.url, payload, format="json")
            self.assertEqual(response.status_code, 409, response.data)
            self.active.refresh_from_db()
            self.assertEqual(self.active.status, "active")

    def test_rejects_unauthorized_delegated_and_invalid_requests(self):
        other = APIClient()
        other.force_authenticate(self.member)
        self.assertEqual(other.post(self.url, self.payload("suspend", self.active), format="json").status_code, 403)
        delegation = self.client.post(f"/api/v1/platform/tenants/{self.active.pk}/delegate", {}, format="json")
        delegated = APIClient()
        delegated.force_authenticate(self.platform)
        delegated.credentials(HTTP_X_DELEGATION_ID=delegation.data["delegation_id"])
        self.assertEqual(delegated.post(self.url, self.payload("suspend", self.active), format="json").status_code, 403)
        for payload in (
            {"action": "activate", "tenants": []},
            self.payload("delete", self.active),
            self.payload("suspend", self.active, self.active),
        ):
            self.assertEqual(self.client.post(self.url, payload, format="json").status_code, 400)
        self.active.refresh_from_db()
        self.assertEqual(self.active.status, "active")

    def test_status_returned_to_its_prior_value_still_conflicts(self):
        payload = self.payload("suspend", self.active)
        Tenant.objects.filter(pk=self.active.pk).update(updated_at=timezone.now() + timedelta(seconds=1))
        response = self.client.post(self.url, payload, format="json")
        self.assertEqual(response.status_code, 409, response.data)
        self.active.refresh_from_db()
        self.assertEqual(self.active.status, "active")

    @patch("accounts.views.platform.record_audit", return_value=None)
    def test_audit_failure_rolls_back_changes(self, _audit):
        response = self.client.post(self.url, self.payload("suspend", self.active), format="json")
        self.assertEqual(response.status_code, 503, response.data)
        self.active.refresh_from_db()
        self.assertEqual(self.active.status, "active")
