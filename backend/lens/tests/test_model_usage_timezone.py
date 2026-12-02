"""Calendar filtering and local-time bucketing for scoped LLM usage."""

import csv
import io
from datetime import datetime, timedelta

from agentcore_metering.adapters.django.models import LLMUsage
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Tenant, TenantDelegation, TenantMembership
from lens.model_scope import model_call_scope

ROOT = "/api/v1/admin/"


class ModelUsageTimezoneTests(TestCase):
    """Statistics, list and export operate on the same calendar window."""

    def setUp(self):
        self.tenant = Tenant.objects.create(name="Usage Calendar", slug="usage-calendar")
        self.admin = get_user_model().objects.create_user(username="usage-calendar")
        TenantMembership.objects.create(user=self.admin, tenant=self.tenant, role="tenant_admin")
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def add_usage(
        self,
        timestamp,
        tokens,
        duration=4,
        tenant=None,
        *,
        user=None,
        model="calendar-test",
    ):
        """Record a measured call at a known UTC instant."""

        created = datetime.fromisoformat(timestamp)
        with model_call_scope(tenant if tenant is not None else self.tenant):
            usage = LLMUsage.objects.create(
                user=user or self.admin,
                model=model,
                total_tokens=tokens,
                completion_tokens=tokens,
                started_at=created - timedelta(seconds=duration),
                first_chunk_at=created - timedelta(seconds=duration - 1),
                is_streaming=True,
            )
        LLMUsage.objects.filter(pk=usage.pk).update(created_at=created)

    def results_for(self, params, granularity="day"):
        """Read all three authenticated endpoints and parse the CSV."""

        stats = self.client.get(ROOT + "token-stats/", {**params, "granularity": granularity})
        page = self.client.get(ROOT + "llm-usage/", params)
        export = self.client.get(ROOT + "llm-usage/export/", params)
        for response in (stats, page, export):
            self.assertEqual(response.status_code, 200)
        raw = b"".join(export.streaming_content).decode("utf-8-sig")
        return stats.data, page.data, list(csv.DictReader(io.StringIO(raw)))

    def assert_usage_agrees(self, params, expected_tokens, granularity="day"):
        """Compare actual records, summary and both chart series."""

        stats, page, export = self.results_for(params, granularity)
        self.assertEqual(page["total"], len(expected_tokens))
        self.assertCountEqual([record["total_tokens"] for record in page["results"]], expected_tokens)
        self.assertCountEqual([int(record["total_tokens"]) for record in export], expected_tokens)
        self.assertEqual(stats["summary"]["total_calls"], len(expected_tokens))
        self.assertEqual(stats["summary"]["total_tokens"], sum(expected_tokens))
        collected = stats["series"]["items"]
        self.assertEqual(sum(row["total_tokens"] for row in collected), sum(expected_tokens))
        self.assertEqual(sum(row["total_tokens"] for row in stats["series_by_model"]), sum(expected_tokens))
        self.assertEqual(stats["expected_buckets"], [row["bucket"] for row in collected])
        return stats, page, export

    def test_calendar_day_agrees_with_list_export_and_legacy_utc(self):
        outside = Tenant.objects.create(name="Other usage", slug="other-usage")
        self.add_usage("2026-11-22T15:59:59.999999+00:00", 1)
        self.add_usage("2026-11-22T16:00:00+00:00", 2)
        self.add_usage("2026-11-23T15:59:59.999999+00:00", 4)
        self.add_usage("2026-11-23T16:00:00+00:00", 8)
        self.add_usage("2026-11-22T17:00:00+00:00", 128, tenant=outside)
        params = {"start_date": "2026-11-23", "end_date": "2026-11-23"}
        legacy, _, export = self.assert_usage_agrees(params, [4, 8])
        self.assertEqual(legacy["expected_buckets"][0], "2026-11-23T00:00:00+00:00")
        self.assertNotIn("timezone", legacy["series"])
        self.assertTrue(all(record["time"].endswith("+00:00") for record in export))

        local, page, export = self.assert_usage_agrees({**params, "timezone": "Asia/Shanghai"}, [2, 4])
        self.assertEqual(local["series"]["timezone"], "Asia/Shanghai")
        self.assertEqual(len(local["expected_buckets"]), 24)
        self.assertEqual(local["expected_buckets"][0], "2026-11-23T00:00:00")
        self.assertEqual(local["series"]["items"][0]["total_tokens"], 2)
        self.assertEqual(local["series"]["items"][23]["total_tokens"], 4)
        self.assertEqual(export[-1]["time"], "2026-11-23T00:00:00+08:00")
        self.assertEqual(page["results"][-1]["created_at"], "2026-11-22T16:00:00+00:00")

    def test_dst_merges_repeated_hour_and_fills_missing_hour(self):
        for timestamp, tokens, duration in (
            ("2026-11-01T05:30:00+00:00", 10, 2),
            ("2026-11-01T06:30:00+00:00", 20, 6),
            ("2026-03-08T06:30:00+00:00", 40, 4),
            ("2026-03-08T07:30:00+00:00", 80, 4),
        ):
            self.add_usage(timestamp, tokens, duration)

        params = {"start_date": "2026-11-01", "end_date": "2026-11-01", "timezone": "America/New_York"}
        fall, _, export = self.assert_usage_agrees(params, [10, 20])
        self.assertEqual(len(fall["expected_buckets"]), 24)
        self.assertEqual(fall["series"]["items"][1]["total_calls"], 2)
        merged = fall["series_by_model"][0]
        self.assertEqual(merged["bucket"], "2026-11-01T01:00:00")
        self.assertEqual(merged["avg_e2e_latency_sec"], 4)
        self.assertEqual(merged["avg_ttft_sec"], 1)
        self.assertEqual({row["time"] for row in export}, {"2026-11-01T01:30:00-04:00", "2026-11-01T01:30:00-05:00"})
        exact, _, _ = self.assert_usage_agrees(
            {**params, "start_date": "2026-11-01T01:15:00-05:00", "end_date": "2026-11-01T01:45:00-05:00"}, [20]
        )
        self.assertEqual(exact["expected_buckets"], ["2026-11-01T01:00:00"])

        spring, _, _ = self.assert_usage_agrees(
            {**params, "start_date": "2026-03-08", "end_date": "2026-03-08"}, [40, 80]
        )
        self.assertEqual(len(spring["expected_buckets"]), 24)
        self.assertEqual([row["total_tokens"] for row in spring["series"]["items"][1:4]], [40, 0, 80])

    def test_token_peak_and_drilldown_share_the_scoped_bucket_across_dst(self):
        other = get_user_model().objects.create_user(username="other-calendar-user")
        TenantMembership.objects.create(user=other, tenant=self.tenant, role="member")
        outside = Tenant.objects.create(name="Other Peak", slug="other-peak")
        for instant in ("04:30:00", "07:00:00", "08:30:00"):
            self.add_usage(f"2026-11-01T{instant}+00:00", 100)
        self.add_usage("2026-11-01T05:00:00+00:00", 300)
        self.add_usage("2026-11-01T06:59:59.999999+00:00", 200, user=other, model="secondary")
        self.add_usage("2026-11-01T06:00:00+00:00", 99_999, tenant=outside)

        params = {
            "start_date": "2026-11-01",
            "end_date": "2026-11-01",
            "timezone": "America/New_York",
        }
        stats, _, _ = self.results_for(params)
        peak = stats["token_peak"]
        self.assertEqual(peak["bucket"], "2026-11-01T01:00:00")
        self.assertEqual(peak["ratio"], 5)
        self.assertEqual(peak["top_user"], {"username": self.admin.username, "share": 0.6})
        self.assertEqual(peak["top_model"], "calendar-test")

        drilldown = {**params, "bucket": peak["bucket"], "bucket_granularity": "day"}
        self.assert_usage_agrees(drilldown, [300, 200])
        self.assert_usage_agrees({**drilldown, "user_id": other.pk}, [200])
        filtered, _, _ = self.results_for({**params, "user_id": self.admin.pk})
        self.assertEqual(filtered["token_peak"]["ratio"], 3)
        self.assertEqual(filtered["token_peak"]["top_user"]["share"], 1)
        sparse, _, _ = self.results_for({**params, "user_id": other.pk})
        self.assertIsNone(sparse["token_peak"])

    def test_inactive_buckets_do_not_inflate_the_token_peak(self):
        for hour, count in enumerate([100, 100, 100, 299]):
            self.add_usage(f"2026-11-01T{hour:02d}:30:00+00:00", count)
        stats, _, _ = self.results_for({"start_date": "2026-11-01", "end_date": "2026-11-01", "timezone": "UTC"})
        self.assertIsNone(stats["token_peak"])

    def test_drilldown_accepts_only_aligned_calendar_buckets(self):
        self.add_usage("2026-01-31T23:59:59+00:00", 40)
        self.add_usage("2026-02-01T00:00:00+00:00", 80)
        params = {
            "start_date": "2026-01-01",
            "end_date": "2026-02-01",
            "timezone": "UTC",
        }
        self.assert_usage_agrees(
            {**params, "bucket": "2026-01-31", "bucket_granularity": "month"},
            [40],
            "month",
        )
        self.assert_usage_agrees(
            {**params, "bucket": "2026-01-01T00:00:00", "bucket_granularity": "year"},
            [40],
            "year",
        )
        for bucket, granularity in (
            ("2026-02-30", "month"),
            ("2026-01-01T00:30:00", "day"),
            ("2026-01-01", "week"),
        ):
            response = self.client.get(
                ROOT + "llm-usage/",
                {**params, "bucket": bucket, "bucket_granularity": granularity},
            )
            self.assertEqual(response.status_code, 400)

    def test_day_and_month_buckets_use_the_requested_calendar(self):
        self.add_usage("2025-12-31T15:59:59+00:00", 1)
        self.add_usage("2025-12-31T16:00:00+00:00", 2)
        self.add_usage("2026-01-01T16:00:00+00:00", 4)
        self.add_usage("2026-01-31T16:00:00+00:00", 8)
        params = {"start_date": "2026-01-01", "end_date": "2026-02-01", "timezone": "Asia/Shanghai"}
        stats, _, _ = self.assert_usage_agrees(params, [2, 4, 8], "month")
        daily = {row["bucket"]: row["total_tokens"] for row in stats["series"]["items"]}
        self.assertEqual([daily[key] for key in ("2026-01-01", "2026-01-02", "2026-02-01")], [2, 4, 8])
        stats, _, _ = self.assert_usage_agrees({**params, "start_date": "2025-12-31"}, [1, 2, 4, 8], "year")
        monthly = {row["bucket"]: row["total_tokens"] for row in stats["series"]["items"]}
        self.assertEqual(monthly, {"2025-12-01T00:00:00": 1, "2026-01-01T00:00:00": 6, "2026-02-01T00:00:00": 8})

    def test_skipped_calendar_day_does_not_include_following_day(self):
        self.add_usage("2011-12-30T10:00:00+00:00", 1)
        params = {"timezone": "Pacific/Apia", "start_date": "2011-12-30", "end_date": "2011-12-30"}
        self.assert_usage_agrees(params, [])
        self.assert_usage_agrees({**params, "start_date": "2011-12-31", "end_date": "2011-12-31"}, [1])

    def test_rollback_across_midnight_keeps_each_record_on_its_local_day(self):
        for timestamp, tokens in (
            ("2009-11-01T02:29:00+00:00", 1),
            ("2009-11-01T02:30:00+00:00", 2),
            ("2009-11-01T02:31:00+00:00", 4),
            ("2009-11-01T03:30:00+00:00", 8),
        ):
            self.add_usage(timestamp, tokens)

        for day, tokens in (("2009-10-31", [1, 4]), ("2009-11-01", [2, 8])):
            with self.subTest(day=day):
                params = {"timezone": "America/St_Johns", "start_date": day, "end_date": day}
                stats, _, export = self.assert_usage_agrees(params, tokens)
                self.assertEqual(len(stats["expected_buckets"]), 24)
                self.assertTrue(all(row["time"].startswith(day) for row in export))

    def test_user_options_are_distinct_and_readonly_export_keeps_the_tenant_scope(self):
        user_model = get_user_model()
        platform = user_model.objects.create_superuser(username="usage-platform")
        foreign_user = user_model.objects.create_user(username="usage-foreign")
        foreign_tenant = Tenant.objects.create(name="Other usage", slug="other-usage")
        self.add_usage("2026-11-23T01:00:00+00:00", 1)
        self.add_usage("2026-11-23T02:00:00+00:00", 2)
        with model_call_scope(foreign_tenant):
            foreign_usage = LLMUsage.objects.create(model="calendar-test", user=foreign_user, total_tokens=4)
        with model_call_scope(None):
            platform_usage = LLMUsage.objects.create(model="calendar-test", user=self.admin, total_tokens=8)
        LLMUsage.objects.filter(pk__in=(foreign_usage.pk, platform_usage.pk)).update(
            created_at=datetime.fromisoformat("2026-11-23T03:00:00+00:00")
        )

        delegation = TenantDelegation.objects.create(
            platform_user=platform,
            tenant=self.tenant,
            reason="Read tenant usage",
            expires_at=timezone.now() + timedelta(minutes=5),
            mode="readonly",
        )
        self.client.force_authenticate(platform)
        self.client.credentials(HTTP_X_DELEGATION_ID=str(delegation.uuid))
        self.assertEqual(
            self.client.get(ROOT + "users/").data, [{"id": self.admin.pk, "username": self.admin.username}]
        )
        params = {
            "start_date": "2026-11-23",
            "end_date": "2026-11-23",
            "timezone": "UTC",
            "model_exact": "calendar-test",
        }
        self.assert_usage_agrees({**params, "user_id": self.admin.pk}, [1, 2])
        self.assert_usage_agrees({**params, "user_id": foreign_user.pk}, [])
        delegation.expires_at = timezone.now() - timedelta(seconds=1)
        delegation.save(update_fields=["expires_at"])
        for endpoint in ("users/", "llm-usage/models/", "llm-usage/", "llm-usage/export/"):
            with self.subTest(endpoint=endpoint):
                self.assertEqual(self.client.get(ROOT + endpoint).status_code, 403)

    def test_invalid_zone_is_rejected_by_all_date_endpoints(self):
        for endpoint in ("token-stats/", "llm-usage/", "llm-usage/export/"):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(ROOT + endpoint, {"timezone": "Not/A_Zone"})
                self.assertEqual(response.status_code, 400)
                self.assertIn("timezone", response.data)
