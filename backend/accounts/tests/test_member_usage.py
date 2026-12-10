"""Member usage statistics must reflect only the current tenant's real data."""

from datetime import timedelta
from unittest.mock import patch

from agentcore_metering.adapters.django.models import LLMUsage
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantMembership
from lens.assistant_usage import assistant_question_runs
from lens.models import Assistant, LLMUsageScope, Message, Run, Session, SharedQA


class MemberUsageTests(TestCase):
    """Exercise authorization, tenant boundaries, and 30-day usage totals."""

    def setUp(self):
        self.tenant = Tenant.objects.create(name="Usage A", slug="member-usage-a")
        self.foreign = Tenant.objects.create(name="Usage B", slug="member-usage-b")
        self.admin = get_user_model().objects.create_user(username="usage-admin")
        self.member = get_user_model().objects.create_user(username="usage-member")
        self.other = get_user_model().objects.create_user(username="usage-foreign")
        TenantMembership.objects.create(tenant=self.tenant, user=self.admin, role="tenant_admin")
        TenantMembership.objects.create(tenant=self.tenant, user=self.member, role="member")
        TenantMembership.objects.create(tenant=self.foreign, user=self.other, role="tenant_admin")
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.assistant = Assistant.objects.create(tenant=self.tenant, name="A", slug="usage-a")
        self.session = Session.objects.create(tenant=self.tenant, user=self.member, assistant=self.assistant)
        self.message = Message.objects.create(session=self.session, role="user", content="Question", sequence=1)
        self.run = Run.objects.create(tenant=self.tenant, session=self.session, input_message=self.message)
        Run.objects.create(tenant=self.tenant, session=self.session, input_message=self.message, retry_of_run=self.run)
        Run.objects.create(tenant=self.foreign, session=self.session, input_message=self.message)
        token = LLMUsage.objects.create(user=self.member, model="example", total_tokens=42)
        LLMUsageScope.objects.create(usage=token, tenant=self.tenant)
        foreign_token = LLMUsage.objects.create(user=self.member, model="example", total_tokens=900)
        LLMUsageScope.objects.create(usage=foreign_token, tenant=self.foreign)
        SharedQA.objects.create(assistant=self.assistant, run=self.run, published_by=self.member, token="usage-share")
        SharedQA.objects.create(
            assistant=self.assistant, run=self.run, published_by=self.member, token="hidden-share", status="hidden"
        )

    def test_usage_aggregates_real_tenant_data_and_deduplicates_retries(self):
        """The chart and totals count only the authorized tenant's user questions."""
        response = self.client.get(f"/api/v1/tenant/members/{self.member.pk}/usage")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["questions_30d"], 1)
        self.assertEqual(response.data["tokens_30d"], 42)
        self.assertEqual(response.data["shares"], 1)
        self.assertEqual(len(response.data["daily_questions"]), 14)
        self.assertEqual(sum(item["count"] for item in response.data["daily_questions"]), 1)
        self.assertEqual(response.data["daily_questions"][-1]["date"], str(timezone.localdate()))

    def test_usage_rejects_other_tenant_and_non_admin(self):
        """Neither another tenant's identities nor ordinary members are exposed."""
        self.assertEqual(self.client.get(f"/api/v1/tenant/members/{self.other.pk}/usage").status_code, 404)
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get(f"/api/v1/tenant/members/{self.admin.pk}/usage").status_code, 403)

    def test_chatgpt_questions_contribute_to_member_and_assistant_usage(self):
        """Count the distinct connector session source as a user question."""
        session = Session.objects.create(
            tenant=self.tenant, user=self.member, assistant=self.assistant, source=Session.Source.CHATGPT,
        )
        question = Message.objects.create(session=session, role=Message.Role.USER, content="Question", sequence=1)
        run = Run.objects.create(tenant=self.tenant, session=session, input_message=question)
        response = self.client.get(f"/api/v1/tenant/members/{self.member.pk}/usage")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["questions_30d"], 2)
        self.assertTrue(assistant_question_runs(self.tenant, [self.assistant.pk]).filter(pk=run.pk).exists())

    def test_revoked_authority_and_api_key_claim_are_rejected(self):
        """The endpoint rechecks current authority, including during a concurrent revocation."""
        TenantMembership.objects.filter(user=self.admin).update(status="disabled")
        url = f"/api/v1/tenant/members/{self.member.pk}/usage"
        self.assertEqual(self.client.get(url).status_code, 403)
        with patch("accounts.services.member_management.CanManageTenantMembers.has_permission", return_value=True):
            self.assertEqual(self.client.get(url).status_code, 403)
        TenantMembership.objects.filter(user=self.admin).update(status="active")
        self.client.force_authenticate(self.admin, token={"principal_type": "tenant_api_key"})
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_future_runs_and_cross_tenant_sessions_do_not_count(self):
        """Both run and conversation tenant must match and future activity is excluded."""
        foreign_assistant = Assistant.objects.create(tenant=self.foreign, name="B", slug="usage-b")
        foreign_session = Session.objects.create(tenant=self.foreign, user=self.member, assistant=foreign_assistant)
        foreign_message = Message.objects.create(session=foreign_session, role="user", content="Foreign", sequence=1)
        Run.objects.create(tenant=self.tenant, session=foreign_session, input_message=foreign_message)
        future_run = Run.objects.create(tenant=self.tenant, session=self.session, input_message=self.message)
        Run.objects.filter(pk=future_run.pk).update(created_at=timezone.now() + timedelta(days=1))
        response = self.client.get(f"/api/v1/tenant/members/{self.member.pk}/usage")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["questions_30d"], 1)
        self.assertEqual(sum(item["count"] for item in response.data["daily_questions"]), 1)

    def test_old_questions_are_excluded(self):
        """Old runs do not contribute to the 30-day total or the daily chart."""
        Run.objects.filter(session=self.session).update(created_at=timezone.now() - timedelta(days=40))
        response = self.client.get(f"/api/v1/tenant/members/{self.member.pk}/usage")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["questions_30d"], 0)
        self.assertEqual(sum(item["count"] for item in response.data["daily_questions"]), 0)
