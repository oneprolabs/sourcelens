"""Regression coverage for bounded LensNode list reads."""

import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuditLog, Profile, Tenant, TenantMembership
from accounts.principals import ApiKeyPrincipal
from lens.models import (
    Assistant, DataSource, DataSourceItem, LensNode, LensNodePolicy, Message, Run, RunTraceEvent, Session,
    TenantNodePolicy, TenantNodeSelection,
)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    CHANNEL_LAYERS={"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}},
)
class LensNodeReadPerformanceTests(TestCase):
    """Keep list costs bounded while retaining storage and workload semantics."""

    def setUp(self):
        """Authenticate an administrator and prepare one node and session."""

        self.user = get_user_model().objects.create_user(username="node-performance-admin", is_staff=True)
        Profile.objects.update_or_create(user=self.user, defaults={"platform_role": "super_admin"})
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.node = LensNode.objects.create(name="A node", status=LensNode.Status.ONLINE)
        assistant = Assistant.objects.create(name="Node assistant", slug="node-performance", lensnode=self.node)
        self.session = Session.objects.create(assistant=assistant, user=self.user)
        self.message = Message.objects.create(session=self.session, role=Message.Role.USER, sequence=1)

    def _run(self, node=None, **kwargs):
        """Create persisted workload without dispatching a background task."""

        return Run.objects.create(
            session=self.session,
            input_message=self.message,
            lensnode=node or self.node,
            **kwargs,
        )

    def _event(self, run, sequence, payload, event_type="model.completed"):
        """Record a realistic model observation with a unique sequence."""

        return RunTraceEvent.objects.create(
            run=run,
            event_id=uuid.uuid4(),
            sequence=sequence,
            event_type=event_type,
            timestamp=timezone.now(),
            payload=payload,
        )

    def _list(self, **params):
        """Fetch the public admin list contract."""

        response = self.client.get("/api/lens/admin/lensnodes/", {"page_size": 100, **params})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_list_filters_before_pagination_preserving_fleet_summary(self):
        """Search and health filters apply globally, while summary remains fleet-wide."""

        LensNode.objects.create(name="Beta offline", status=LensNode.Status.OFFLINE)
        LensNode.objects.create(name="Gamma offline", status=LensNode.Status.OFFLINE)
        page = self._list(status="offline", search="beta", page_size=1)
        self.assertEqual(page["count"], 1)
        self.assertEqual(page["results"][0]["name"], "Beta offline")
        self.assertEqual(page["fleet_summary"]["online"], 1)
        self.assertEqual(page["fleet_summary"]["offline"], 2)
        self.assertEqual(self._list(status="unknown")["count"], 0)

    def test_tenant_concurrency_is_read_only_until_enforcement_is_complete(self):
        """Expose the stored value without enabling configuration via generic updates."""
        self.assertIsNone(self._list()["results"][0]["tenant_concurrency_limit"])
        response = self.client.patch(
            f"/api/lens/admin/lensnodes/{self.node.uuid}/",
            {"tenant_concurrency_limit": 2},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.node.refresh_from_db()
        self.assertIsNone(self.node.tenant_concurrency_limit)
        self.node.tenant_concurrency_limit = 6
        self.node.save(update_fields=["tenant_concurrency_limit"])
        self.assertEqual(self._list()["results"][0]["tenant_concurrency_limit"], 6)

    def test_shared_unhealthy_summary_and_filter_use_the_same_scope(self):
        """Count distinct tenant bindings independently of paging and exclude private or pending nodes."""
        first = Tenant.objects.create(name="First tenant", slug="alert-first")
        second = Tenant.objects.create(name="Second tenant", slug="alert-second")
        offline = LensNode.objects.create(
            name="Alert offline", status=LensNode.Status.OFFLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
        )
        unhealthy = LensNode.objects.create(
            name="Alert unhealthy", status=LensNode.Status.UNRESPONSIVE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
        )
        private = LensNode.objects.create(
            name="Alert private", status=LensNode.Status.OFFLINE, owner_tenant=first,
            enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
        )
        pending = LensNode.objects.create(name="Alert pending", status=LensNode.Status.OFFLINE)
        for node, tenant, slug, status in [
            (offline, first, "alert-first-one", "active"),
            (unhealthy, first, "alert-first-two", "active"),
            (unhealthy, second, "alert-second", "active"),
            (offline, first, "alert-archived", "archived"),
            (private, first, "alert-private", "active"),
            (pending, first, "alert-pending", "active"),
            (offline, None, "alert-unowned", "active"),
        ]:
            Assistant.objects.create(tenant=tenant, lensnode=node, name=slug, slug=slug, status=status)

        data = self._list(status="shared_unhealthy", page_size=1)
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["fleet_summary"]["shared_unhealthy"], 2)
        self.assertEqual(data["fleet_summary"]["shared_unhealthy_tenants"], 2)
        self.assertEqual(data["fleet_summary"]["shared_unhealthy_assistants"], 3)
        self.assertEqual(
            {row["uuid"] for row in self._list(status="shared_unhealthy")["results"]},
            {str(offline.uuid), str(unhealthy.uuid)},
        )
        self.assertEqual(self._list(search="no-match")["fleet_summary"]["shared_unhealthy"], 2)

    def test_node_visibility_counts_platform_grants_not_tenant_selections(self):
        """Legacy, explicit and empty grants remain separate from selection."""
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(update_fields=["enrollment_status"])
        legacy = Tenant.objects.create(name="Legacy", slug="visibility-legacy")
        selected = Tenant.objects.create(name="Selected", slug="visibility-selected")
        denied = Tenant.objects.create(name="Denied", slug="visibility-denied")
        suspended = Tenant.objects.create(name="Suspended", slug="visibility-suspended", status="suspended")
        TenantNodePolicy.objects.create(tenant=selected).nodes.add(self.node)
        TenantNodePolicy.objects.create(tenant=denied)
        TenantNodePolicy.objects.create(tenant=suspended).nodes.add(self.node)
        TenantNodeSelection.objects.create(tenant=legacy)
        private = LensNode.objects.create(
            name="Private", owner_tenant=selected, enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED
        )
        pending = LensNode.objects.create(name="Pending")
        private_pending = LensNode.objects.create(name="Private pending", owner_tenant=selected)

        rows = {row["uuid"]: row for row in self._list()["results"]}
        self.assertEqual(rows[str(self.node.uuid)]["visibility"], {
            "kind": "shared", "tenant_count": Tenant.objects.filter(node_policy__isnull=True).count() + 2,
        })
        self.assertEqual(rows[str(private.uuid)]["visibility"], {
            "kind": "private", "tenant_name": "Selected", "tenant_count": 1,
        })
        self.assertEqual(rows[str(pending.uuid)]["visibility"], {"kind": "pending", "tenant_count": 0})
        self.assertEqual(rows[str(private_pending.uuid)]["visibility"], {"kind": "pending", "tenant_count": 0})

    def test_visibility_filter_uses_actual_grants_before_pagination(self):
        """Separate current grant coverage, private nodes and unapproved nodes."""
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(update_fields=["enrollment_status"])
        first = Tenant.objects.create(name="First", slug="filter-visibility-first")
        second = Tenant.objects.create(name="Second", slug="filter-visibility-second")
        all_node = LensNode.objects.create(name="All grants", enrollment_status=LensNode.EnrollmentStatus.APPROVED)
        partial = LensNode.objects.create(name="Partial grants", enrollment_status=LensNode.EnrollmentStatus.APPROVED)
        none = LensNode.objects.create(name="No grants", enrollment_status=LensNode.EnrollmentStatus.APPROVED)
        first_policy = TenantNodePolicy.objects.create(tenant=first)
        second_policy = TenantNodePolicy.objects.create(tenant=second)
        first_policy.nodes.add(all_node, partial)
        second_policy.nodes.add(all_node)
        for tenant in Tenant.objects.exclude(pk__in=[first.pk, second.pk]):
            TenantNodePolicy.objects.get_or_create(tenant=tenant)[0].nodes.add(all_node)
        private = LensNode.objects.create(
            name="Private grant", owner_tenant=first, enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED
        )
        pending = LensNode.objects.create(name="Pending grant")
        rejected = LensNode.objects.create(name="Rejected grant", enrollment_status=LensNode.EnrollmentStatus.REJECTED)
        for value, expected in [
            ("all", {str(all_node.uuid)}),
            ("partial", {str(partial.uuid)}),
            ("none", {str(self.node.uuid), str(none.uuid)}),
            ("private", {str(private.uuid)}),
            ("unapproved", {str(pending.uuid), str(rejected.uuid)}),
        ]:
            response = self._list(visibility=value, page_size=1)
            self.assertEqual(response["count"], len(expected))
            self.assertEqual(
                {row["uuid"] for row in self._list(visibility=value)["results"]}, expected
            )
            self.assertEqual(response["fleet_summary"]["online"], 1)
        self.assertEqual(self._list(visibility="none", search="no grants")["count"], 1)
        self.assertEqual(self._list(visibility="none", status="online")["count"], 1)
        self.assertEqual(self._list(visibility="invalid")["count"], 0)

    def test_visibility_filter_treats_absent_policy_as_granted(self):
        """Legacy tenants count as granted and an empty tenant directory is all covered."""
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(update_fields=["enrollment_status"])
        Tenant.objects.all().delete()
        self.assertEqual(self._list(visibility="all")["count"], 1)
        self.assertEqual(self._list(visibility="none")["count"], 0)
        Tenant.objects.create(name="Legacy", slug="filter-visibility-legacy")
        self.assertEqual(self._list(visibility="all")["count"], 1)
        for tenant in Tenant.objects.all():
            TenantNodePolicy.objects.create(tenant=tenant)
        self.assertEqual(self._list(visibility="none")["count"], 1)

    def test_visibility_filter_selects_explicit_policy_intent(self):
        """Filter by policy independently of the current number of grants."""
        tenant = Tenant.objects.create(name="Policy filter tenant", slug="policy-filter-tenant")
        second_tenant = Tenant.objects.create(name="Policy filter tenant 2", slug="policy-filter-tenant-2")
        nodes = {}
        for name in ["whitelist", "empty whitelist", "blacklist", "empty blacklist"]:
            nodes[name] = LensNode.objects.create(
                name=f"Filter {name}", enrollment_status=LensNode.EnrollmentStatus.APPROVED
            )
        for name, mode in [
            ("whitelist", LensNodePolicy.Mode.WHITELIST),
            ("empty whitelist", LensNodePolicy.Mode.WHITELIST),
            ("blacklist", LensNodePolicy.Mode.BLACKLIST),
            ("empty blacklist", LensNodePolicy.Mode.BLACKLIST),
        ]:
            policy = LensNodePolicy.objects.create(node=nodes[name], mode=mode)
            if not name.startswith("empty"):
                policy.tenants.add(tenant)
            if name == "blacklist":
                policy.tenants.add(second_tenant)
        private = LensNode.objects.create(
            name="Filter private", owner_tenant=tenant,
            enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
        )
        LensNodePolicy.objects.create(node=private, mode=LensNodePolicy.Mode.WHITELIST)

        for value, names in [
            ("whitelist", ["whitelist", "empty whitelist"]),
            ("blacklist", ["blacklist"]),
        ]:
            expected = {str(nodes[name].uuid) for name in names}
            self.assertEqual({row["uuid"] for row in self._list(visibility=value)["results"]}, expected)
            self.assertEqual(self._list(visibility=value, page_size=1)["count"], len(expected))
        self.assertEqual(self._list(visibility="blacklist", search="empty")["count"], 0)
        self.assertEqual(self._list(visibility="blacklist", status="online")["count"], 0)
        self.assertEqual(self._list(visibility="blacklist", status="offline")["count"], 1)

    def test_node_policy_is_consistent_in_list_filters_and_tenant_detail(self):
        """Node policy overrides legacy grants everywhere the platform displays them."""
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(update_fields=["enrollment_status"])
        tenants = [Tenant.objects.create(name=f"Override {i}", slug=f"override-{i}") for i in range(2)]
        for tenant in Tenant.objects.all():
            TenantNodePolicy.objects.get_or_create(tenant=tenant)[0].nodes.add(self.node)
        policy = LensNodePolicy.objects.create(node=self.node, mode="whitelist")
        policy.tenants.add(tenants[0])
        row = next(row for row in self._list()["results"] if row["uuid"] == str(self.node.uuid))
        self.assertEqual(row["visibility"]["tenant_count"], 1)
        self.assertEqual(row["visibility"]["policy_mode"], "whitelist")
        self.assertEqual(row["visibility"]["listed_tenant_count"], 1)
        self.assertEqual(self._list(visibility="partial")["count"], 1)
        self.assertEqual(self._list(visibility="all")["count"], 0)
        response = self.client.get(f"/api/lens/admin/lensnodes/{self.node.uuid}/visibility/", {"page_size": 100})
        rows = {row["uuid"]: row for row in response.data["results"]}
        self.assertTrue(rows[str(tenants[0].uuid)]["granted"])
        self.assertFalse(rows[str(tenants[1].uuid)]["granted"])
        policy.mode = "blacklist"
        policy.save(update_fields=["mode"])
        row = next(row for row in self._list()["results"] if row["uuid"] == str(self.node.uuid))
        self.assertEqual(row["visibility"]["tenant_count"], Tenant.objects.count() - 1)
        self.assertEqual(row["visibility"]["policy_mode"], "blacklist")
        self.assertEqual(row["visibility"]["listed_tenant_count"], 1)

    def test_node_policy_endpoint_is_versioned_and_platform_only(self):
        """Policy writes validate tenant identifiers and reject stale edits."""
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(update_fields=["enrollment_status"])
        tenant = Tenant.objects.create(name="Policy tenant", slug="policy-endpoint")
        url = f"/api/lens/admin/lensnodes/{self.node.uuid}/policy/"
        initial = self.client.get(url)
        self.assertEqual(initial.data, {"mode": "legacy", "version": 0, "tenant_ids": []})
        visibility_url = f"/api/lens/admin/lensnodes/{self.node.uuid}/visibility/"
        visibility = self.client.get(visibility_url, {"page_size": 100}).data
        self.assertEqual(visibility["policy_mode"], "legacy")
        tenant_snapshot = [row["uuid"] for row in visibility["results"]]
        saved = self.client.put(
            url,
            {"mode": "whitelist", "tenant_ids": [str(tenant.uuid)], "tenant_snapshot": tenant_snapshot, "version": 0},
            format="json",
        )
        self.assertEqual(saved.status_code, 200, saved.data)
        self.assertEqual(saved.data["version"], 1)
        self.assertEqual(self.client.get(visibility_url).data["policy_mode"], "whitelist")
        self.assertTrue(AuditLog.objects.filter(action="node.policy", actor_user=self.user).exists())
        conflict = self.client.put(
            url, {"mode": "blacklist", "tenant_ids": [], "tenant_snapshot": tenant_snapshot, "version": 0}, format="json"
        )
        self.assertEqual(conflict.status_code, 409)
        missing = self.client.put(
            url,
            {
                "mode": "whitelist",
                "tenant_ids": ["00000000-0000-0000-0000-000000000000"],
                "tenant_snapshot": tenant_snapshot,
                "version": 1,
            },
            format="json",
        )
        self.assertEqual(missing.status_code, 400)
        Tenant.objects.create(name="New tenant", slug="policy-new-tenant")
        changed_directory = self.client.put(
            url,
            {"mode": "blacklist", "tenant_ids": [], "tenant_snapshot": tenant_snapshot, "version": 1},
            format="json",
        )
        self.assertEqual(changed_directory.status_code, 409)
        with patch("accounts.delegation.is_delegated_request", return_value=True):
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.put(url, {}, format="json").status_code, 403)
        user = get_user_model().objects.create_user(username="node-policy-tenant-admin")
        TenantMembership.objects.create(tenant=tenant, user=user, role="tenant_admin", status="active")
        self.client.force_authenticate(user)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.put(url, {}, format="json").status_code, 403)
        principal = ApiKeyPrincipal(SimpleNamespace(pk=1, tenant=tenant))
        self.client.force_authenticate(principal)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.put(url, {}, format="json").status_code, 403)

    def test_node_policy_rejects_private_and_unapproved_nodes(self):
        """Only approved shared nodes have editable platform policies."""
        tenant = Tenant.objects.create(name="Private owner", slug="policy-private-owner")
        nodes = [
            LensNode.objects.create(name="Private", owner_tenant=tenant, enrollment_status="private_approved"),
            LensNode.objects.create(name="Pending", enrollment_status="pending"),
            LensNode.objects.create(name="Rejected", enrollment_status="rejected"),
        ]
        for node in nodes:
            with self.subTest(node=node.name):
                url = f"/api/lens/admin/lensnodes/{node.uuid}/policy/"
                self.assertEqual(self.client.get(url).status_code, 400)
                self.assertEqual(self.client.put(url, {}, format="json").status_code, 400)
        self.assertFalse(LensNodePolicy.objects.filter(node__in=nodes).exists())

    def test_node_visibility_details_report_grants_and_paginate(self):
        """Absent policies grant access; empty policies and selections do not change that rule."""
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(update_fields=["enrollment_status"])
        legacy = Tenant.objects.create(name="A legacy", slug="detail-legacy")
        granted = Tenant.objects.create(name="B granted", slug="detail-granted", status="suspended")
        denied = Tenant.objects.create(name="C denied", slug="detail-denied")
        TenantNodePolicy.objects.create(tenant=granted).nodes.add(self.node)
        TenantNodePolicy.objects.create(tenant=denied)
        TenantNodeSelection.objects.create(tenant=legacy)
        url = f"/api/lens/admin/lensnodes/{self.node.uuid}/visibility/"
        response = self.client.get(url, {"page_size": 2})
        self.assertEqual(response.status_code, 200, response.data)
        first = response.data
        self.assertEqual(first["kind"], "shared")
        self.assertEqual(first["count"], Tenant.objects.count())
        self.assertLessEqual(len(first["results"]), 2)
        response = self.client.get(url, {"page_size": 100})
        rows = {row["name"]: row for row in response.data["results"]}
        self.assertTrue(rows[legacy.name]["granted"])
        self.assertTrue(rows[granted.name]["granted"])
        self.assertEqual(rows[granted.name]["status"], "suspended")
        self.assertFalse(rows[denied.name]["granted"])

    def test_node_visibility_details_handle_private_and_pending(self):
        """Private nodes expose only their owner; pending nodes have no grant."""
        owner = Tenant.objects.create(name="Owner", slug="detail-owner", status="suspended")
        private = LensNode.objects.create(
            name="Private detail", owner_tenant=owner, enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED
        )
        pending = LensNode.objects.create(name="Pending detail", owner_tenant=owner)
        private_response = self.client.get(f"/api/lens/admin/lensnodes/{private.uuid}/visibility/")
        self.assertEqual(private_response.status_code, 200)
        self.assertEqual(private_response.data["kind"], "private")
        self.assertEqual(private_response.data["count"], 1)
        self.assertEqual(private_response.data["results"][0]["status"], "suspended")
        pending_response = self.client.get(f"/api/lens/admin/lensnodes/{pending.uuid}/visibility/")
        self.assertEqual(pending_response.status_code, 200)
        self.assertEqual(pending_response.data["kind"], "pending")
        self.assertEqual(pending_response.data["count"], 0)

    def test_node_visibility_details_are_platform_only(self):
        """A tenant administrator cannot enumerate other tenants."""
        tenant = Tenant.objects.create(name="Tenant", slug="detail-access")
        user = get_user_model().objects.create_user(username="detail-tenant-admin")
        TenantMembership.objects.create(tenant=tenant, user=user, role="tenant_admin", status="active")
        self.client.force_authenticate(user)
        response = self.client.get(f"/api/lens/admin/lensnodes/{self.node.uuid}/visibility/")
        self.assertEqual(response.status_code, 403)
        response = self.client.get("/api/lens/admin/lensnodes/", {"visibility": "partial"})
        self.assertEqual(response.status_code, 403)

    def test_node_usage_counts_actual_bindings_and_current_runs(self):
        """Counts reflect persisted usage even if a tenant's grant is later removed."""
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(update_fields=["enrollment_status"])
        tenant = Tenant.objects.create(name="Usage tenant", slug="node-usage")
        other = Tenant.objects.create(name="Other tenant", slug="node-usage-other")
        TenantNodePolicy.objects.create(tenant=tenant)
        assistant = Assistant.objects.create(
            tenant=tenant, name="Bound", slug="node-usage-bound", lensnode=self.node
        )
        Assistant.objects.create(
            tenant=tenant, name="Archived", slug="node-usage-archived", lensnode=self.node, status="archived"
        )
        session = Session.objects.create(tenant=tenant, assistant=assistant, user=self.user)
        message = Message.objects.create(session=session, role=Message.Role.USER, sequence=1)
        for run_status in [Run.Status.RUNNING, Run.Status.STREAMING, Run.Status.QUEUED, Run.Status.DONE]:
            Run.objects.create(tenant=tenant, session=session, input_message=message, lensnode=self.node, status=run_status)
        Run.objects.create(
            tenant=other, session=session, input_message=message, lensnode=self.node, status=Run.Status.RUNNING
        )

        response = self.client.get(f"/api/lens/admin/lensnodes/{self.node.uuid}/usage/")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"], [{
            "uuid": str(tenant.uuid), "name": tenant.name, "assistant_count": 1,
            "active_run_count": 2, "queued_run_count": 1,
        }])

    def test_list_counts_bound_assistants_using_the_usage_scope(self):
        """List totals match tenant usage, including disabled but excluding archived or unowned assistants."""
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(update_fields=["enrollment_status"])
        owner = Tenant.objects.create(name="List owner", slug="node-list-owner")
        foreign = Tenant.objects.create(name="List foreign", slug="node-list-foreign")
        private = LensNode.objects.create(
            name="Private list", owner_tenant=owner, enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED
        )
        empty = LensNode.objects.create(name="Empty list", enrollment_status=LensNode.EnrollmentStatus.APPROVED)
        pending = LensNode.objects.create(name="Pending list")
        for node, tenant, slug, status, enabled in [
            (self.node, owner, "list-bound-1", "active", True),
            (self.node, foreign, "list-bound-2", "active", False),
            (self.node, owner, "list-archived", "archived", True),
            (private, owner, "list-private-owner", "active", True),
            (private, foreign, "list-private-foreign", "active", True),
            (pending, owner, "list-pending", "active", True),
        ]:
            Assistant.objects.create(
                tenant=tenant, name=slug, slug=slug, lensnode=node, status=status, is_enabled=enabled
            )
        self._run(status=Run.Status.RUNNING)
        self._run(status=Run.Status.RUNNING)

        rows = {row["uuid"]: row for row in self._list()["results"]}
        self.assertEqual(rows[str(self.node.uuid)]["active_assistant_count"], 2)
        self.assertEqual(rows[str(self.node.uuid)]["active_run_count"], 2)
        self.assertEqual(rows[str(private.uuid)]["active_assistant_count"], 1)
        self.assertEqual(rows[str(empty.uuid)]["active_assistant_count"], 0)
        self.assertEqual(rows[str(pending.uuid)]["active_assistant_count"], 0)
        usage = self.client.get(f"/api/lens/admin/lensnodes/{self.node.uuid}/usage/").data
        self.assertEqual(sum(row["assistant_count"] for row in usage["results"]), 2)

    def test_node_usage_requires_platform_access_and_handles_private_pending(self):
        """Usage is platform-only and private nodes exclude unrelated tenants."""
        owner = Tenant.objects.create(name="Owner usage", slug="node-usage-owner")
        foreign = Tenant.objects.create(name="Foreign usage", slug="node-usage-foreign")
        node = LensNode.objects.create(
            name="Private usage", owner_tenant=owner, enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED
        )
        for tenant in [owner, foreign]:
            Assistant.objects.create(tenant=tenant, name=tenant.name, slug=tenant.slug, lensnode=node)
        url = f"/api/lens/admin/lensnodes/{node.uuid}/usage/"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["name"] for row in response.data["results"]], [owner.name])
        with patch("lens.views.lensnodes.is_delegated_request", return_value=True):
            self.assertEqual(self.client.get(url).status_code, 403)
        user = get_user_model().objects.create_user(username="node-usage-tenant-admin")
        TenantMembership.objects.create(tenant=owner, user=user, role="tenant_admin", status="active")
        self.client.force_authenticate(user)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_authenticate(self.user)
        node.enrollment_status = LensNode.EnrollmentStatus.PENDING
        node.save(update_fields=["enrollment_status"])
        self.assertEqual(self.client.get(url).data, {"kind": "pending", "count": 0, "results": []})

    def test_node_usage_paginates_tenants_without_duplicate_rows(self):
        """A second page remains stable when tenants have multiple bound assistants."""
        self.node.enrollment_status = LensNode.EnrollmentStatus.APPROVED
        self.node.save(update_fields=["enrollment_status"])
        tenants = [Tenant.objects.create(name=f"Usage {i:02d}", slug=f"usage-page-{i}") for i in range(25)]
        for tenant in tenants:
            for index in range(2):
                Assistant.objects.create(
                    tenant=tenant, name=f"Assistant {index}", slug=f"{tenant.slug}-{index}", lensnode=self.node
                )
        url = f"/api/lens/admin/lensnodes/{self.node.uuid}/usage/"
        first = self.client.get(url, {"page": 1}).data
        second = self.client.get(url, {"page": 2}).data
        self.assertEqual(first["count"], 25)
        self.assertEqual(len(first["results"]), 20)
        self.assertEqual(len(second["results"]), 5)
        self.assertEqual(len({row["uuid"] for row in first["results"] + second["results"]}), 25)
        self.assertTrue(all(row["assistant_count"] == 2 for row in first["results"] + second["results"]))

        self.client.force_authenticate(self.user)
        with patch("lens.views.lensnodes.is_delegated_request", return_value=True):
            response = self.client.get(f"/api/lens/admin/lensnodes/{self.node.uuid}/visibility/")
        self.assertEqual(response.status_code, 403)

    def test_list_query_count_is_bounded_as_nodes_datasources_and_items_grow(self):
        """Adding related resources must not add one query per resource."""

        datasource = DataSource.objects.create(name="Initial", source_type="git", lensnode=self.node)
        DataSourceItem.objects.create(datasource=datasource, name="Initial item", source_type="git", storage_key="a")
        with CaptureQueriesContext(connection) as small:
            initial = self._list()
        self.assertEqual(len(initial["results"]), 1)

        nodes = [self.node] + [LensNode.objects.create(name=f"Node {index}") for index in range(4)]
        for node in nodes:
            for index in range(3):
                datasource = DataSource.objects.create(name=f"Datasource {index}", source_type="git", lensnode=node)
                DataSourceItem.objects.bulk_create([
                    DataSourceItem(
                        datasource=datasource,
                        name=f"Item {item_index}",
                        source_type="git",
                        storage_key=str(item_index),
                        storage_usage={"total_bytes": 10},
                    )
                    for item_index in range(4)
                ])

        with CaptureQueriesContext(connection) as large:
            expanded = self._list()

        self.assertEqual(len(expanded["results"]), 5)
        self.assertEqual(sum(len(row["datasources"]) for row in expanded["results"]), 16)
        self.assertLessEqual(
            len(large),
            len(small) + 1,
            f"List queries grew from {len(small)} to {len(large)} for five nodes and sixteen datasources",
        )

    def test_token_totals_preserve_integer_coercion_and_ignore_unrelated_events(self):
        """Legacy token values remain tolerant and isolated by node and event type."""

        run = self._run()
        values = [17, "13", 3.9, True, -20, "-5", "bad", "2.5", None, {}, [], 0, 10**30, " +9 "]
        for sequence, value in enumerate(values, start=1):
            self._event(run, sequence, {"usage": {"total_tokens": value}})
        self._event(run, 20, {"usage": None})
        self._event(run, 21, {})
        self._event(run, 22, {"usage": {"total_tokens": 999}}, event_type="model.started")
        other = LensNode.objects.create(name="B node")
        self._event(self._run(node=other), 1, {"usage": {"total_tokens": 5000}})

        data = self._list()
        rows = {row["uuid"]: row for row in data["results"]}

        self.assertEqual(rows[str(self.node.uuid)]["total_tokens"], 10**30 + 43)
        self.assertEqual(rows[str(other.uuid)]["total_tokens"], 5000)

    def test_token_summary_does_not_transfer_complete_event_payloads(self):
        """A token-only list must not read model prompts and outputs from JSON."""

        self._event(
            self._run(),
            1,
            {"usage": {"total_tokens": 8}, "output": "x" * 100_000},
        )

        with CaptureQueriesContext(connection) as captured:
            data = self._list()

        self.assertEqual(data["results"][0]["total_tokens"], 8)
        trace_queries = [query["sql"] for query in captured if '"lens_runtraceevent"' in query["sql"]]
        self.assertTrue(trace_queries)
        for sql in trace_queries:
            projection = sql.partition(" FROM ")[0].removeprefix("SELECT ")
            self.assertNotRegex(
                projection,
                r'(?:^|,\s*)"lens_runtraceevent"\."payload"(?:\s+AS\s+"[^"]+")?(?:\s*,|\s*$)',
            )

    def test_regular_token_totals_use_a_single_trace_scan(self):
        """Skip the unusual-value scan when every token value is a regular integer."""

        run = self._run()
        for sequence in range(1, 6):
            self._event(run, sequence, {"usage": {"total_tokens": sequence}})

        with CaptureQueriesContext(connection) as captured:
            data = self._list()

        trace_queries = [query for query in captured if '"lens_runtraceevent"' in query["sql"]]
        self.assertEqual(len(trace_queries), 1)
        self.assertEqual(data["results"][0]["total_tokens"], 15)

    def test_storage_usage_and_fleet_workload_remain_correct_when_paginated(self):
        """Active item sums, stored fallback, and fleet-wide totals stay intact."""

        measured = DataSource.objects.create(
            name="Measured", source_type="git", lensnode=self.node, storage_usage={"total_bytes": 999}
        )
        for key, status, usage in [
            ("first", "active", {"raw_bytes": "10", "derived_bytes": 2, "total_bytes": 12}),
            ("second", "active", {"raw_bytes": 20, "derived_bytes": 3, "total_bytes": 23}),
            ("empty", "active", {}),
            ("disabled", "disabled", {"total_bytes": 999}),
        ]:
            DataSourceItem.objects.create(
                datasource=measured, name=key, source_type="git", storage_key=key, status=status, storage_usage=usage
            )
        fallback = DataSource.objects.create(
            name="Fallback",
            source_type="git",
            lensnode=self.node,
            storage_usage={"raw_bytes": 5, "derived_bytes": 1, "total_bytes": 6, "status": "partial"},
        )
        DataSourceItem.objects.create(datasource=fallback, name="Unmeasured", source_type="git", storage_key="empty")
        empty = DataSource.objects.create(name="Empty", source_type="git", lensnode=self.node)
        DataSource.objects.create(name="Disabled", source_type="git", lensnode=self.node, status="disabled")
        draining = LensNode.objects.create(name="B draining", status=LensNode.Status.DRAINING)
        self._run(status=Run.Status.QUEUED)
        self._run(status=Run.Status.RUNNING, resume_by=timezone.now() + timedelta(minutes=10))
        self._run(status=Run.Status.STREAMING, resume_by=timezone.now() - timedelta(minutes=10))
        self._run(status=Run.Status.DONE)
        self._run(status=Run.Status.FAILED)
        self._run(node=draining, status=Run.Status.QUEUED)

        data = self._list(page_size=1)
        row = data["results"][0]
        sources = {source["uuid"]: source for source in row["datasources"]}

        self.assertEqual(row["uuid"], str(self.node.uuid))
        self.assertEqual(len(sources), 3)
        self.assertEqual(
            sources[str(measured.uuid)]["storage_usage"],
            {"raw_bytes": 30, "derived_bytes": 5, "total_bytes": 35, "status": "complete"},
        )
        self.assertEqual(sources[str(fallback.uuid)]["storage_usage"], fallback.storage_usage)
        self.assertEqual(sources[str(empty.uuid)]["storage_usage"], {})
        for field, expected in {
            "active_run_count": 2,
            "queued_run_count": 1,
            "awaiting_resume_count": 1,
            "total_run_count": 5,
            "succeeded_run_count": 1,
            "failed_run_count": 1,
        }.items():
            self.assertEqual(row[field], expected, field)
        self.assertIsNotNone(row["last_run_at"])
        self.assertEqual(
            data["fleet_summary"],
            {
                "total": 2,
                "online": 1,
                "unresponsive": 0,
                "offline": 0,
                "draining": 1,
                "shared_unhealthy": 0,
                "shared_unhealthy_tenants": 0,
                "shared_unhealthy_assistants": 0,
                "active_runs": 2,
                "queued_runs": 2,
                "awaiting_resume": 1,
            },
        )
