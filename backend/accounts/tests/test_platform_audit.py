"""Platform overview and audit log tests."""

import csv
import io
import uuid

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import AuditLog, Profile, Tenant, TenantMembership
from lens.models import Assistant, LensNode


class PlatformAuditTests(TestCase):
    """Platform super admins can read aggregates and audit records."""

    def setUp(self):
        user_model = get_user_model()
        self.platform = user_model.objects.create_user(
            username="audit-platform",
            email="audit-platform@example.com",
            password="x",
            is_staff=True,
        )
        profile, _ = Profile.objects.get_or_create(user=self.platform)
        profile.platform_role = Profile.PlatformRole.SUPER_ADMIN
        profile.save(update_fields=["platform_role"])
        self.regular = user_model.objects.create_user(
            username="audit-regular",
            email="audit-regular@example.com",
            password="x",
        )
        self.tenant = Tenant.objects.create(name="Acme", slug="acme")
        TenantMembership.objects.create(
            tenant=self.tenant,
            user=self.platform,
            role=TenantMembership.Role.TENANT_ADMIN,
        )
        Assistant.objects.create(
            name="Acme assistant",
            slug="audit-acme-assistant",
            tenant=self.tenant,
        )
        LensNode.objects.create(
            name="Audit node",
            workspace_path="/workspace",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
        )
        self.platform_client = APIClient()
        self.platform_client.force_authenticate(self.platform)
        self.regular_client = APIClient()
        self.regular_client.force_authenticate(self.regular)

    def test_overview_requires_super_admin_and_returns_counts(self):
        allowed = self.platform_client.get("/api/v1/platform/overview")
        denied = self.regular_client.get("/api/v1/platform/overview")

        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(denied.status_code, 403)
        self.assertGreaterEqual(allowed.data["tenant_count"], 1)
        self.assertGreaterEqual(allowed.data["assistant_count"], 1)
        self.assertGreaterEqual(allowed.data["node_online_count"], 1)

    def test_delegation_writes_audit_record(self):
        start = self.platform_client.post(
            f"/api/v1/platform/tenants/{self.tenant.uuid}/delegate",
            {"reason": "Support", "expires_in_minutes": 60},
            format="json",
        )
        self.assertEqual(start.status_code, 201, start.data)

        audit = self.platform_client.get(
            "/api/v1/platform/audit",
            {"action": "delegation.start"},
        )

        self.assertEqual(audit.status_code, 200)
        self.assertEqual(audit.data["count"], 1)
        row = audit.data["results"][0]
        self.assertEqual(row["tenant"]["slug"], "acme")
        self.assertEqual(row["actor"], "audit-platform")
        self.assertEqual(row["metadata"]["reason"], "Support")

    def test_audit_requires_super_admin(self):
        response = self.regular_client.get("/api/v1/platform/audit")

        self.assertEqual(response.status_code, 403)

    def test_audit_filters_and_search(self):
        self.platform_client.post(
            f"/api/v1/platform/tenants/{self.tenant.uuid}/delegate",
            {"reason": "Filter me"},
            format="json",
        )

        by_tenant = self.platform_client.get(
            "/api/v1/platform/audit",
            {"tenant": str(self.tenant.uuid)},
        )
        by_search = self.platform_client.get(
            "/api/v1/platform/audit",
            {"search": "audit-platform"},
        )

        self.assertEqual(by_tenant.data["count"], 1)
        self.assertEqual(by_search.data["count"], 1)

    def test_export_includes_all_filtered_records_and_escapes_formulas(self):
        """CSV exports the complete filtered set without exposing metadata."""
        AuditLog.objects.bulk_create(
            [
                AuditLog(
                    tenant=self.tenant,
                    actor_user=self.platform,
                    action="node.audit_test",
                    resource_type=' \t="formula"',
                    resource_id=str(index),
                    metadata={"private": "not-exported"},
                )
                for index in range(25)
            ]
        )
        AuditLog.objects.create(tenant=self.tenant, action="node.audit_test", result=AuditLog.Result.FAILED)
        AuditLog.objects.create(action="node.audit_test")
        AuditLog.objects.create(tenant=self.tenant, action="tenant.unrelated")
        filters = {
            "action": "node.",
            "tenant": str(self.tenant.uuid),
            "result": "success",
            "search": "audit-platform",
        }
        listed = self.platform_client.get("/api/v1/platform/audit", {**filters, "page_size": 2})
        self.assertEqual(listed.data["count"], 25)
        response = self.platform_client.get(
            "/api/v1/platform/audit/export",
            {**filters, "page_size": 2},
        )
        self.assertEqual(response.status_code, 200)
        body = b"".join(response.streaming_content).decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(body)))
        self.assertEqual(len(rows), 25)
        self.assertTrue(all(row["resource"].startswith('\'="formula"') for row in rows))
        self.assertEqual({row["resource"].rsplit(" ", 1)[-1] for row in rows}, {str(i) for i in range(25)})
        self.assertNotIn("not-exported", body)
        self.assertEqual(self.regular_client.get("/api/v1/platform/audit/export").status_code, 403)

    def test_search_covers_resource_identifier_and_system_actor_in_list_and_export(self):
        """Searching the displayed resource and fallback actor finds the same records in both views."""
        AuditLog.objects.create(
            action="node.update",
            actor_type=AuditLog.ActorType.SYSTEM,
            resource_type="node",
            resource_id="unique-node-8391",
        )
        for search in ("unique-node-8391", "system"):
            listing = self.platform_client.get("/api/v1/platform/audit", {"search": search})
            self.assertEqual(listing.data["count"], 1)
            export = self.platform_client.get("/api/v1/platform/audit/export", {"search": search})
            rows = list(csv.DictReader(io.StringIO(b"".join(export.streaming_content).decode("utf-8-sig"))))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["resource"], "node unique-node-8391")
            self.assertEqual(rows[0]["actor"], "system")

    def test_csv_accept_returns_download_only_for_platform_admins(self):
        """Explicit negotiation preserves platform authorization and the JSON list."""
        path = "/api/v1/platform/audit/export"
        AuditLog.objects.create(tenant=self.tenant, action="tenant.csv_accept")
        response = self.platform_client.get(path, HTTP_ACCEPT="text/csv")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="platform-audit.csv"')
        rows = list(csv.DictReader(io.StringIO(b"".join(response.streaming_content).decode("utf-8-sig"))))
        self.assertEqual([row["action"] for row in rows], ["tenant.csv_accept"])

        self.regular.is_staff = True
        self.regular.save(update_fields=["is_staff"])
        TenantMembership.objects.create(tenant=self.tenant, user=self.regular, role=TenantMembership.Role.TENANT_ADMIN)
        denied = self.regular_client.get(path, HTTP_ACCEPT="text/csv")
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied["Content-Type"], "application/json")

        listed = self.platform_client.get("/api/v1/platform/audit", HTTP_ACCEPT="application/json")
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed["Content-Type"], "application/json")
        self.assertEqual([row["action"] for row in listed.json()["data"]["results"]], ["tenant.csv_accept"])

    def test_invalid_tenant_uuid_returns_the_same_bad_request_for_list_and_export(self):
        """Malformed tenant filters are rejected before any CSV rows are streamed."""
        self.platform_client.raise_request_exception = False
        expected = {"detail": "Invalid tenant UUID."}
        for path, accept in (
            ("/api/v1/platform/audit", "application/json"),
            ("/api/v1/platform/audit/export", "application/json, text/plain, */*"),
            ("/api/v1/platform/audit/export", "text/csv"),
        ):
            with self.subTest(path=path, accept=accept):
                response = self.platform_client.get(path, {"tenant": "invalid-uuid"}, HTTP_ACCEPT=accept)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["data"], expected)

    def test_unmatched_tenant_uuid_keeps_an_empty_list_and_csv(self):
        """A valid UUID with no matches is not an invalid filter."""
        filters = {"tenant": str(uuid.uuid4())}
        listed = self.platform_client.get("/api/v1/platform/audit", filters)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.json()["data"]["results"], [])
        exported = self.platform_client.get("/api/v1/platform/audit/export", filters)
        self.assertEqual(exported.status_code, 200)
        rows = list(csv.reader(io.StringIO(b"".join(exported.streaming_content).decode("utf-8-sig"))))
        self.assertEqual(rows, [["time", "action", "tenant", "actor", "result", "resource", "ip"]])
