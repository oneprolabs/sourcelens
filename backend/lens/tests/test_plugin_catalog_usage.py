"""Platform-only connector usage counts derived from tenant bindings."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile, Tenant, TenantDelegation, TenantMembership
from lens.models import Assistant, AssistantMCP, AssistantPluginBinding, Connection, MCPServer


class PluginCatalogUsageTests(TestCase):
    """Counts are distinct, tenant-consistent and restricted to the platform."""

    def setUp(self):
        self.platform = get_user_model().objects.create_user(username="plugin-usage-platform")
        Profile.objects.update_or_create(user=self.platform, defaults={"platform_role": "super_admin"})
        self.tenant = Tenant.objects.create(name="Plugin usage A", slug="plugin-usage-a")
        self.other_tenant = Tenant.objects.create(name="Plugin usage B", slug="plugin-usage-b")
        self.admin = get_user_model().objects.create_user(username="plugin-usage-tenant")
        TenantMembership.objects.create(tenant=self.tenant, user=self.admin, role="tenant_admin")
        self.client = APIClient()
        self.client.force_authenticate(self.platform)
        self.url = "/api/lens/admin/plugins/usage/"

    def test_distinct_connections_and_assistants_across_binding_paths(self):
        connection = Connection.objects.create(tenant=self.tenant, name="One", plugin_key="github", endpoint="")
        second = Connection.objects.create(tenant=self.tenant, name="Two", plugin_key="github", endpoint="")
        Connection.objects.create(
            tenant=self.other_tenant,
            name="Three",
            plugin_key="github",
            endpoint="",
            status=Connection.Status.DISABLED,
        )
        Connection.objects.create(name="Legacy", plugin_key="github", endpoint="")
        assistant = Assistant.objects.create(name="One", slug="plugin-usage-one", tenant=self.tenant)
        another = Assistant.objects.create(name="Two", slug="plugin-usage-two", tenant=self.tenant)
        disabled = Assistant.objects.create(name="Disabled", slug="plugin-usage-disabled", tenant=self.tenant)
        foreign = Assistant.objects.create(name="Foreign", slug="plugin-usage-foreign", tenant=self.other_tenant)
        archived = Assistant.objects.create(
            name="Archived", slug="plugin-usage-archived", tenant=self.tenant, status=Assistant.Status.ARCHIVED
        )
        AssistantPluginBinding.objects.create(assistant=assistant, connection=connection)
        AssistantPluginBinding.objects.create(assistant=assistant, connection=second)
        AssistantPluginBinding.objects.create(assistant=foreign, connection=connection)
        AssistantPluginBinding.objects.create(assistant=archived, connection=connection)
        AssistantPluginBinding.objects.create(assistant=disabled, connection=connection, enabled=False)
        adapter = MCPServer.objects.create(
            name="Adapter", tenant=self.tenant, transport=MCPServer.Transport.PLUGIN, connection=connection
        )
        AssistantMCP.objects.create(assistant=assistant, mcp=adapter)
        AssistantMCP.objects.create(assistant=another, mcp=adapter)
        AssistantMCP.objects.create(assistant=foreign, mcp=adapter)

        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response.data["github"], {"tenant_count": 2, "assistant_count": 3})

    def test_tenant_admin_and_delegated_platform_admin_cannot_read_global_counts(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.force_authenticate(self.platform)
        delegation = TenantDelegation.objects.create(
            platform_user=self.platform,
            tenant=self.tenant,
            mode="readonly",
            expires_at=timezone.now() + timedelta(hours=1),
        )
        self.client.credentials(HTTP_X_DELEGATION_ID=str(delegation.uuid))
        self.assertEqual(self.client.get(self.url).status_code, 403)
