"""Platform tenant onboarding and initial administrator activation."""

from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import AuditLog, Profile, Tenant, TenantMembership
from accounts.services.tenant_invitations import send_invitation_email
from lens.datasource.model_access import validate_conversion_models
from lens.model_scope import authorized_model_ref
from lens.models import Assistant, DataSource, LensNode, LensNodePolicy, Skill, TenantNodePolicy
from lens.node_access import nodes_granted_to_tenant


@override_settings(CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}})
class PlatformTenantCreationTests(TestCase):
    """Onboarding reserves a tenant and activates it only through its invitation."""

    def setUp(self):
        cache.clear()
        self.platform = get_user_model().objects.create_user(username="creator", is_staff=True)
        Profile.objects.filter(user=self.platform).update(platform_role=Profile.PlatformRole.SUPER_ADMIN)
        self.client = APIClient()
        self.client.force_authenticate(self.platform)
        self.payload = {"name": "Example", "slug": "example", "admin_email": "ADMIN@example.com"}

    @patch("accounts.services.tenant_invitations.send_invitation_email")
    def test_initial_nodes_are_preserved_for_explicit_node_policies(self, send):
        allowed = LensNode.objects.create(name="Whitelist", enrollment_status="approved")
        denied = LensNode.objects.create(name="Blacklist", enrollment_status="approved")
        whitelist = LensNodePolicy.objects.create(node=allowed, mode="whitelist")
        blacklist = LensNodePolicy.objects.create(node=denied, mode="blacklist")
        response = self.client.post(
            "/api/v1/platform/tenants", {**self.payload, "node_ids": [str(allowed.uuid)]}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        tenant = Tenant.objects.get(slug="example")
        self.assertEqual(set(nodes_granted_to_tenant(tenant.pk).values_list("pk", flat=True)), {allowed.pk})
        whitelist.refresh_from_db()
        blacklist.refresh_from_db()
        self.assertEqual((whitelist.version, blacklist.version), (2, 2))

    @patch("accounts.services.tenant_invitations.EmailMultiAlternatives")
    @patch("accounts.services.tenant_invitations.get_connection")
    def test_invitation_delivery_has_bounded_smtp_timeout(self, connection, message):
        tenant = Tenant.objects.create(name="Example", slug="example")
        member = TenantMembership.objects.create(tenant=tenant, user=self.platform, role="tenant_admin")
        message.return_value.send.return_value = 1
        send_invitation_email(member, "invitation")
        connection.assert_called_once_with(timeout=10)
        self.assertEqual(message.call_args.kwargs["connection"], connection.return_value)

    @patch("accounts.services.tenant_invitations.send_invitation_email")
    def test_create_and_activate_initial_administrator(self, send):
        response = self.client.post("/api/v1/platform/tenants", self.payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        tenant = Tenant.objects.get(slug="example")
        member = TenantMembership.objects.get(tenant=tenant)
        self.assertEqual(tenant.status, Tenant.Status.PENDING)
        self.assertEqual(member.role, TenantMembership.Role.TENANT_ADMIN)
        self.assertEqual(member.status, TenantMembership.Status.INVITED)
        self.assertFalse(member.user.is_active)
        self.assertEqual(member.user.email, "admin@example.com")
        self.assertTrue(response.data["invitation_delivered"])
        self.assertTrue(AuditLog.objects.filter(action="tenant.create", tenant=tenant, actor_user=self.platform).exists())
        listed = self.client.get("/api/v1/platform/tenants", {"search": "admin@example.com"})
        self.assertEqual(listed.data["results"][0]["admin_emails"], ["admin@example.com"])
        token = send.call_args.args[1]
        accepted = APIClient().post(
            "/api/v1/auth/invitations/accept",
            {"token": token, "new_password1": "Strong-password-987!", "new_password2": "Strong-password-987!"},
            format="json",
        )
        self.assertEqual(accepted.status_code, 200, accepted.data)
        tenant.refresh_from_db()
        member.refresh_from_db()
        self.assertEqual(tenant.status, Tenant.Status.ACTIVE)
        self.assertEqual(member.status, TenantMembership.Status.ACTIVE)
        self.assertTrue(member.user.is_active)
        administrator = APIClient()
        administrator.force_authenticate(member.user)
        self.assertEqual(administrator.get("/api/v1/tenant").data["slug"], "example")
        self.assertEqual(
            self.client.post(f"/api/v1/platform/tenants/{tenant.pk}/invitation", {}, format="json").status_code,
            404,
        )

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_opening_first_admin_invitation_does_not_consume_it(self):
        """A scanner and a refresh see context; only successful acceptance consumes the link."""

        name = 'Orca & <b>QA</b> "Team"'
        created = self.client.post("/api/v1/platform/tenants", {**self.payload, "name": name}, format="json")
        self.assertEqual(created.status_code, 201)
        link = next(line for line in mail.outbox[0].body.splitlines() if "/accept-invitation#" in line)
        token = parse_qs(urlsplit(link).fragment)["token"][0]
        public = APIClient()
        context_url = "/api/v1/auth/invitations/validate"
        accept_url = "/api/v1/auth/invitations/accept"
        payload = {"token": token, "new_password1": "Strong-password-987!", "new_password2": "Strong-password-987!"}

        for _ in range(2):
            result = public.post(context_url, {"token": token, "tenant_name": "Not the tenant"}, format="json")
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.data, {"tenant_name": name})
            self.assertIn("no-store", result["Cache-Control"])
            self.assertEqual(Tenant.objects.get(slug="example").status, Tenant.Status.PENDING)
            self.assertFalse(AuditLog.objects.filter(action="member.join").exists())

        self.assertEqual(public.post(accept_url, payload, format="json").status_code, 200)
        checked = public.post(context_url, {"token": token}, format="json")
        self.assertEqual(checked.status_code, 400)
        self.assertEqual(checked.data, {"token": "INVITATION_INVALID_OR_EXPIRED"})
        self.assertEqual(public.post(accept_url, payload, format="json").status_code, 400)
        self.assertEqual(AuditLog.objects.filter(action="member.join").count(), 1)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_platform_resend_uses_the_same_branded_mail_with_a_new_link(self):
        created = self.client.post("/api/v1/platform/tenants", self.payload, format="json")
        self.assertEqual(created.status_code, 201)
        tenant = Tenant.objects.get(slug="example")
        resending = self.client.post(f"/api/v1/platform/tenants/{tenant.pk}/invitation", {}, format="json")
        self.assertEqual(resending.status_code, 200)
        self.assertTrue(resending.data["invitation_delivered"])
        self.assertEqual(len(mail.outbox), 2)
        links = []
        for message in mail.outbox:
            html = message.alternatives[0][0]
            self.assertTrue(">SourceLens</span>" in html and ">接受邀请</a>" in html)
            self.assertTrue("你受邀加入租户 Example。" in html)
            link = next(line for line in message.body.splitlines() if "/accept-invitation#" in line)
            self.assertTrue(f'href="{link}"' in html)
            links.append(link)
        self.assertTrue(links[0] != links[1])

    @patch("accounts.services.tenant_invitations.send_invitation_email")
    def test_pending_tenant_delegation_can_configure_only_its_own_resources(self, send):
        Tenant.objects.get_or_create(slug="default", defaults={"name": "Default Tenant"})
        self.client.post("/api/v1/platform/tenants", self.payload, format="json")
        tenant = Tenant.objects.get(slug="example")
        other = Tenant.objects.create(name="Other", slug="other", status=Tenant.Status.PENDING)
        Assistant.objects.create(name="Other assistant", slug="other-assistant", tenant=other, visibility="public")
        started = self.client.post(f"/api/v1/platform/tenants/{tenant.pk}/delegate", {}, format="json")
        self.assertEqual(started.status_code, 201, started.data)
        delegated = APIClient()
        delegated.force_authenticate(self.platform)
        delegated.credentials(HTTP_X_DELEGATION_ID=started.data["delegation_id"])

        for url in ("/api/v1/tenant", "/api/v1/tenant/overview", "/api/v1/admin/llm-config/all/", "/api/lens/admin/datasources/"):
            with self.subTest(url=url):
                response = delegated.get(url)
                self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(delegated.get("/api/v1/tenant/overview").data["tenant"]["status"], "pending")
        for url in ("/api/v1/tenant/members", "/api/v1/tenant/groups"):
            self.assertEqual(delegated.get(url).status_code, 403)

        model = delegated.post(
            "/api/v1/admin/llm-config/",
            {"provider": "openai", "config": {"model": "gpt-4o-mini", "api_key": "test-key"}},
            format="json",
        )
        self.assertEqual(model.status_code, 201, model.data)
        models = delegated.get("/api/v1/admin/llm-config/all/")
        self.assertEqual([item["uuid"] for item in models.data], [model.data["uuid"]])

        skill = Skill.objects.create(name="Setup skill", tenant=tenant, enabled=True)
        assistant = delegated.post(
            "/api/lens/assistants/",
            {
                "name": "Setup assistant",
                "slug": "setup-assistant",
                "agent_model_ref": model.data["uuid"],
                "skill_bindings": [{"skill_uuid": str(skill.uuid)}],
            },
            format="json",
        )
        self.assertEqual(assistant.status_code, 201, assistant.data)
        datasource = delegated.post(
            "/api/lens/admin/datasources/",
            {
                "name": "Setup source",
                "source_type": "git",
                "config": {"repo_url": "https://example.com/repo.git"},
                "sync_policy": {"conversion": {"document": True, "document_model_ref": model.data["uuid"]}},
            },
            format="json",
        )
        self.assertEqual(datasource.status_code, 201, datasource.data)
        self.assertEqual(Assistant.objects.get(uuid=assistant.data["uuid"]).tenant, tenant)
        self.assertEqual(str(Assistant.objects.get(uuid=assistant.data["uuid"]).agent_model_ref), model.data["uuid"])
        self.assertEqual(DataSource.objects.get(uuid=datasource.data["uuid"]).tenant, tenant)
        with self.assertRaisesMessage(ValueError, "Model tenant is inactive"):
            authorized_model_ref(model.data["uuid"], tenant)
        with self.assertRaisesMessage(ValueError, "Model tenant is inactive"):
            validate_conversion_models({"document_model_ref": model.data["uuid"]}, tenant)
        foreign = self.client.post(
            "/api/v1/admin/llm-config/",
            {"provider": "openai", "config": {"model": "foreign", "api_key": "test-key"}},
            format="json",
        )
        self.assertEqual(foreign.status_code, 201, foreign.data)
        denied = delegated.patch(
            f"/api/lens/assistants/{assistant.data['uuid']}/",
            {"agent_model_ref": foreign.data["uuid"]},
            format="json",
        )
        self.assertEqual(denied.status_code, 400, denied.data)
        self.assertEqual(str(Assistant.objects.get(uuid=assistant.data["uuid"]).agent_model_ref), model.data["uuid"])
        listed = delegated.get("/api/lens/assistants/", {"managed": "true"})
        self.assertEqual([row["slug"] for row in listed.data["results"]], ["setup-assistant"])
        self.assertTrue(AuditLog.objects.filter(action="delegation.operation", tenant=tenant).exists())

        accepted = APIClient().post(
            "/api/v1/auth/invitations/accept",
            {"token": send.call_args.args[1], "new_password1": "Strong-password-987!", "new_password2": "Strong-password-987!"},
            format="json",
        )
        self.assertEqual(accepted.status_code, 200, accepted.data)
        tenant.refresh_from_db()
        self.assertEqual(tenant.status, Tenant.Status.ACTIVE)
        self.assertEqual(delegated.get("/api/v1/tenant").status_code, 200)

        tenant.status = Tenant.Status.SUSPENDED
        tenant.save(update_fields=["status"])
        self.assertEqual(delegated.get("/api/v1/tenant").status_code, 403)
        self.assertEqual(self.client.post(f"/api/v1/platform/tenants/{tenant.pk}/delegate", {}, format="json").status_code, 400)

    @patch("accounts.services.tenant_invitations.send_invitation_email", side_effect=OSError("offline"))
    def test_delivery_failure_preserves_pending_tenant_for_platform_retry(self, send):
        response = self.client.post("/api/v1/platform/tenants", self.payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(response.data["invitation_delivered"])
        tenant = Tenant.objects.get(slug="example")
        self.assertEqual(tenant.status, Tenant.Status.PENDING)
        with patch("accounts.services.tenant_invitations.send_invitation_email") as retry:
            result = self.client.post(f"/api/v1/platform/tenants/{tenant.pk}/invitation", {}, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertTrue(result.data["invitation_delivered"])
        self.assertNotEqual(send.call_args.args[1], retry.call_args.args[1])
        old = APIClient().post(
            "/api/v1/auth/invitations/accept",
            {"token": send.call_args.args[1], "new_password1": "Strong-password-987!", "new_password2": "Strong-password-987!"},
            format="json",
        )
        self.assertEqual(old.status_code, 400)

    def test_creation_rejects_conflicts_and_unauthorized_users(self):
        regular = get_user_model().objects.create_user(username="regular", email="taken@example.com")
        other = APIClient()
        other.force_authenticate(regular)
        self.assertEqual(other.post("/api/v1/platform/tenants", self.payload, format="json").status_code, 403)
        for payload in (
            {**self.payload, "admin_email": "TAKEN@example.com"},
            {**self.payload, "slug": "invalid slug"},
            {**self.payload, "node_ids": ["unsupported"]},
            ["invalid"],
        ):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post("/api/v1/platform/tenants", payload, format="json").status_code, 400)
        self.assertFalse(Tenant.objects.filter(slug="example").exists())

    @patch("accounts.services.tenant_invitations.send_invitation_email")
    def test_creation_saves_explicit_node_selection_including_empty(self, send):
        approved = LensNode.objects.create(name="Approved", enrollment_status="approved")
        other = LensNode.objects.create(name="Other", enrollment_status="approved")
        response = self.client.post(
            "/api/v1/platform/tenants", {**self.payload, "node_ids": [str(approved.uuid)]}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        policy = TenantNodePolicy.objects.get(tenant__slug="example")
        self.assertEqual(list(policy.nodes.values_list("uuid", flat=True)), [approved.uuid])
        result = self.client.get("/api/v1/platform/tenants", {"search": "example"})
        self.assertEqual(result.data["results"][0]["shared_node_count"], 1)

        response = self.client.post(
            "/api/v1/platform/tenants",
            {"name": "Empty", "slug": "empty", "admin_email": "empty@example.com", "node_ids": []},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertFalse(TenantNodePolicy.objects.get(tenant__slug="empty").nodes.exists())
        self.assertEqual(send.call_count, 2)
        self.assertNotEqual(approved.pk, other.pk)

    @patch("accounts.services.tenant_invitations.send_invitation_email")
    def test_creation_rejects_unavailable_nodes_without_creating_tenant(self, send):
        approved = LensNode.objects.create(name="Approved", enrollment_status="approved")
        pending = LensNode.objects.create(name="Pending", enrollment_status="pending")
        for node_ids in (
            [str(pending.uuid)],
            ["00000000-0000-0000-0000-000000000000"],
            [str(approved.uuid), str(approved.uuid)],
            ["invalid"],
        ):
            with self.subTest(node_ids=node_ids):
                response = self.client.post("/api/v1/platform/tenants", {**self.payload, "node_ids": node_ids}, format="json")
                self.assertEqual(response.status_code, 400, response.data)
                self.assertFalse(Tenant.objects.filter(slug="example").exists())
        send.assert_not_called()
