"""Platform tenant statistics tests."""

from datetime import datetime, timedelta, timezone as datetime_timezone
from decimal import Decimal
from unittest.mock import patch

from agentcore_metering.adapters.django.models import LLMUsage
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile, Tenant, TenantMembership
from lens.models import Assistant, LLMUsageScope, Message, Run, Session


class PlatformTenantStatsTests(TestCase):
    """Per-tenant metrics aggregate runs, feedback, members, and usage."""

    def setUp(self):
        user_model = get_user_model()
        self.platform = user_model.objects.create_user(
            username="stats-platform",
            email="stats-platform@example.com",
            password="x",
            is_staff=True,
        )
        profile, _ = Profile.objects.get_or_create(user=self.platform)
        profile.platform_role = Profile.PlatformRole.SUPER_ADMIN
        profile.save(update_fields=["platform_role"])
        self.member = user_model.objects.create_user(
            username="stats-member",
            email="stats-member@example.com",
            password="x",
        )
        self.tenant_a = Tenant.objects.create(name="Acme", slug="acme")
        self.tenant_b = Tenant.objects.create(name="Beta", slug="beta")
        TenantMembership.objects.create(
            tenant=self.tenant_a,
            user=self.platform,
            role=TenantMembership.Role.TENANT_ADMIN,
        )
        TenantMembership.objects.create(
            tenant=self.tenant_b,
            user=self.member,
            role=TenantMembership.Role.MEMBER,
        )
        self.assistant = Assistant.objects.create(
            name="Acme assistant",
            slug="stats-acme-assistant",
            tenant=self.tenant_a,
        )
        self.session = Session.objects.create(
            assistant=self.assistant,
            user=self.platform,
            tenant=self.tenant_a,
            title="t",
        )
        self.start = timezone.now() - timedelta(minutes=30)
        self.finish = self.start + timedelta(seconds=2)
        question = Message.objects.create(
            session=self.session,
            role=Message.Role.USER,
            content="Question",
            sequence=1,
        )
        Run.objects.create(
            session=self.session,
            tenant=self.tenant_a,
            status=Run.Status.DONE,
            feedback=Run.Feedback.POSITIVE,
            input_message=question,
            started_at=self.start,
            finished_at=self.finish,
        )
        Run.objects.create(
            session=self.session,
            tenant=self.tenant_a,
            status=Run.Status.FAILED,
            input_message=question,
            started_at=self.start,
            finished_at=self.finish + timedelta(seconds=2),
        )
        Run.objects.create(
            session=self.session,
            tenant=self.tenant_a,
            status=Run.Status.RUNNING,
            input_message=question,
        )
        usage = LLMUsage.objects.create(
            user=self.platform,
            model="test-model",
            total_tokens=120,
            cost=Decimal("0.5"),
            cost_currency="USD",
        )
        LLMUsageScope.objects.create(usage=usage, tenant=self.tenant_a)
        self.client = APIClient()
        self.client.force_authenticate(self.platform)
        self.regular = APIClient()
        self.regular.force_authenticate(self.member)

    def _row(self, slug="acme", days=None):
        params = {} if days is None else {"days": days}
        response = self.client.get("/api/v1/platform/tenant-stats", params)
        self.assertEqual(response.status_code, 200, response.data)
        return next(row for row in response.data["results"] if row["slug"] == slug)

    def test_requires_super_admin(self):
        response = self.regular.get("/api/v1/platform/tenant-stats")

        self.assertEqual(response.status_code, 403)

    def test_run_health_metrics(self):
        row = self._row()

        self.assertEqual(row["run_count"], 3)
        self.assertEqual(row["failed_count"], 1)
        self.assertEqual(row["running_count"], 1)
        self.assertAlmostEqual(row["fail_rate"], 33.3)
        self.assertEqual(row["like_rate"], 100.0)
        self.assertEqual(row["active_member_count"], 1)
        self.assertEqual(row["avg_duration_ms"], 3000)
        self.assertEqual(row["p95_duration_ms"], 4000)

    def test_usage_and_member_counts(self):
        row = self._row()

        self.assertEqual(row["member_count"], 1)
        self.assertEqual(row["assistant_count"], 1)
        self.assertEqual(row["tokens"], 120)
        self.assertEqual(row["costs"].get("USD"), 0.5)

    def test_empty_tenant_has_null_rates(self):
        row = self._row("beta")

        self.assertEqual(row["run_count"], 0)
        self.assertIsNone(row["fail_rate"])
        self.assertIsNone(row["p95_duration_ms"])
        self.assertEqual(row["tokens"], 0)

    def test_runs_and_billing_share_the_inclusive_rolling_window(self):
        end = datetime(2026, 3, 9, 2, 30, tzinfo=datetime_timezone.utc)
        start = end - timedelta(days=7)
        tick = timedelta(microseconds=1)
        Run.objects.filter(tenant=self.tenant_a).update(created_at=start - tick)
        LLMUsage.objects.filter(ownership__tenant=self.tenant_a).update(created_at=start - tick)
        question = Message.objects.get(session=self.session, sequence=1)
        for timestamp, status, tokens, currency, cost in (
            (start - tick, Run.Status.FAILED, 100, "USD", "10"),
            (start, Run.Status.FAILED, 20, "EUR", "0.25"),
            (end, Run.Status.DONE, 40, "USD", "0.75"),
            (end + tick, Run.Status.FAILED, 200, "JPY", "20"),
        ):
            run = Run.objects.create(
                session=self.session,
                tenant=self.tenant_a,
                status=status,
                input_message=question,
            )
            Run.objects.filter(pk=run.pk).update(created_at=timestamp)
            usage = LLMUsage.objects.create(
                user=self.platform,
                model="test-model",
                total_tokens=tokens,
                cost=Decimal(cost),
                cost_currency=currency,
            )
            LLMUsage.objects.filter(pk=usage.pk).update(created_at=timestamp)
            LLMUsageScope.objects.create(usage=usage, tenant=self.tenant_a)

        with timezone.override("America/New_York"), patch(
            "accounts.views.platform_stats.timezone.now", return_value=end
        ):
            weekly = self._row()
            daily = self._row(days=1)

        self.assertEqual(weekly["run_count"], 2)
        self.assertEqual(weekly["fail_rate"], 50.0)
        self.assertEqual(weekly["last_active_at"], end.isoformat())
        self.assertEqual(weekly["tokens"], 60)
        self.assertEqual(weekly["costs"], {"EUR": 0.25, "USD": 0.75})
        self.assertEqual(daily["run_count"], 1)
        self.assertEqual(daily["fail_rate"], 0.0)
        self.assertEqual(daily["tokens"], 40)
        self.assertEqual(daily["costs"], {"USD": 0.75})
