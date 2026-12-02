"""Platform-only task operations and effective scheduler configuration."""

from datetime import datetime
from datetime import timezone as utc_timezone
from unittest.mock import patch

from agentcore_task.adapters.django.models import TaskConfig, TaskExecution
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from django_celery_beat.models import PeriodicTask
from rest_framework.test import APIClient

from accounts.models import AuditLog, Profile, Tenant, TenantMembership
from lens.models import DataSource


class PlatformTaskTests(TestCase):
    """Exercise permissions through every public agentcore task route."""

    @classmethod
    def setUpTestData(cls):
        """Create an explicit platform role and unrelated tenant staff."""
        cls.platform = get_user_model().objects.create_user(username="task-platform")
        Profile.objects.update_or_create(user=cls.platform, defaults={"platform_role": "super_admin"})
        cls.staff = get_user_model().objects.create_user(username="task-staff", is_staff=True)
        cls.member = get_user_model().objects.create_user(username="task-member")
        cls.tenant = Tenant.objects.create(name="Task tenant", slug="task-tenant")
        TenantMembership.objects.create(tenant=cls.tenant, user=cls.staff, role="tenant_admin")
        cls.datasource = DataSource.objects.create(name="Task source", tenant=cls.tenant, source_type="git")
        cls.task = TaskExecution.objects.create(
            task_id="platform-task",
            task_name="lens.tasks.sync_datasource",
            module="lens_datasource",
            created_by=cls.staff,
            task_args=["secret"],
            task_kwargs={"password": "secret"},
            traceback="private traceback",
            result={"secret": "value"},
            metadata={"datasource_uuid": str(cls.datasource.uuid), "progress_percent": 42, "secret": "value"},
        )

    def setUp(self):
        """Use a fresh API client for each role."""
        self.client = APIClient()
        self.client.force_authenticate(self.platform)

    def test_tenant_staff_and_anonymous_cannot_access_any_global_task_route(self):
        """Owner filters, format suffixes and inherited actions cannot bypass role checks."""
        base = "/api/v1/tasks/executions/"
        routes = [
            base,
            base + "?my_tasks=false",
            base + "?my_tasks=false&include_status_counts=true",
            base + "?created_by=1",
            base + "?timezone=UTC&created_by=invalid&task_name=bad%00name",
            base + "?timezone=UTC&start_date=invalid",
            base + "stats/",
            base + "stats/?timezone=UTC&created_by=invalid&task_name=bad%00name",
            base + "stats/?timezone=UTC&start_date=invalid",
            base + "filter-options/",
            base + "my-tasks/",
            base + "status/?task_id=platform-task&sync=true",
            base + "by-task-id/platform-task/",
            base + f"{self.task.pk}/",
            "/api/v1/tasks/executions.json",
            "/api/v1/tasks/config/",
        ]
        for user, code in [(self.staff, 403), (self.member, 403), (None, 401)]:
            self.client.force_authenticate(user)
            for route in routes:
                with self.subTest(user=user, route=route):
                    self.assertEqual(self.client.get(route).status_code, code)
            self.assertEqual(self.client.post(base + f"{self.task.pk}/sync/").status_code, code)
            self.assertEqual(self.client.patch("/api/v1/tasks/config/", {"retention_days": 60}).status_code, code)

    def test_sync_actions_are_platform_accessible_and_audited_without_task_bodies(self):
        """Each explicit or read-triggered Celery synchronization is recorded."""
        base = "/api/v1/tasks/executions/"
        with patch(
            "agentcore_task.adapters.django.views.task.TaskTracker.sync_task_from_celery", return_value=self.task
        ):
            response = self.client.post(base + f"{self.task.pk}/sync/?my_tasks=false")
        self.assertEqual(response.status_code, 200)
        with patch("agentcore_task.adapters.django.views.task.TaskTracker.get_task", return_value=self.task):
            self.assertEqual(self.client.get(base + "status/?task_id=platform-task").status_code, 200)
            self.assertEqual(self.client.get(base + "by-task-id/platform-task/").status_code, 200)
        logs = AuditLog.objects.filter(resource_type="task")
        self.assertEqual(logs.count(), 3)
        for log in logs:
            self.assertEqual(log.actor_user_id, self.platform.pk)
            self.assertNotIn("secret", str(log.metadata))

    def test_list_filters_keyword_status_and_selected_user_before_pagination(self):
        """Search and user selection apply to the complete platform collection."""

        other = TaskExecution.objects.create(
            task_id="other-123", task_name="cleanup", module="metering", created_by=self.member, status="SUCCESS"
        )
        url = "/api/v1/tasks/executions/"
        for keyword in ("platform-task", "sync_data", "datasource"):
            response = self.client.get(url, {"my_tasks": "false", "keyword": keyword})
            self.assertEqual([row["id"] for row in response.data["results"]], [self.task.pk])
        response = self.client.get(url, {"my_tasks": "false", "created_by": self.member.pk, "status": "SUCCESS"})
        self.assertEqual([row["id"] for row in response.data["results"]], [other.pk])
        response = self.client.get(url, {"my_tasks": "false", "created_by": self.staff.pk, "keyword": "other"})
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(self.client.get(url, {"my_tasks": "false", "created_by": "invalid"}).status_code, 400)

    def test_list_status_counts_use_all_matching_pages_and_ignore_only_status(self):
        """Count the filtered collection even when another status or page is selected."""
        url = "/api/v1/tasks/executions/"
        inside = datetime(2026, 11, 27, 22, tzinfo=utc_timezone.utc)
        outside = datetime(2026, 11, 27, 14, tzinfo=utc_timezone.utc)
        defaults = {
            "module": "metering",
            "task_name": "cleanup",
            "created_by": self.member,
        }
        for index, (status, overrides, when) in enumerate(
            [
                ("SUCCESS", {}, inside),
                ("SUCCESS", {}, inside),
                ("FAILURE", {}, inside),
                ("RETRY", {}, inside),
                ("FAILURE", {"created_by": self.staff}, inside),
                ("FAILURE", {"module": "lens"}, inside),
                ("FAILURE", {"task_name": "index"}, inside),
                ("FAILURE", {"task_id": "outside-keyword"}, inside),
                ("FAILURE", {}, outside),
            ]
        ):
            values = {**defaults, "task_id": f"scoped-task-{index}", "status": status, **overrides}
            task = TaskExecution.objects.create(**values)
            TaskExecution.objects.filter(pk=task.pk).update(created_at=when)

        params = {
            "my_tasks": "false",
            "created_by": self.member.pk,
            "timezone": "Asia/Shanghai",
            "start_date": "2026-11-28",
            "end_date": "2026-11-28",
            "module": "metering",
            "task_name": "cleanup",
            "keyword": "scoped-task",
            "page_size": 1,
        }
        self.assertNotIn("status_counts", self.client.get(url, params).data)
        params["include_status_counts"] = "true"
        counts = {"all": 4, "success": 2, "failure": 1, "started": 0, "pending": 0}
        response = self.client.get(url, {**params, "status": "SUCCESS", "page": 2})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual([row["status"] for row in response.data["results"]], ["SUCCESS"])
        self.assertEqual(response.data["status_counts"], counts)

        response = self.client.get(url, {**params, "status": "PENDING"})
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])
        self.assertEqual(response.data["status_counts"], counts)

        response = self.client.get(url, {**params, "keyword": "unmatched"})
        self.assertEqual(response.data["status_counts"], dict.fromkeys(counts, 0))

    def test_list_and_stats_share_owner_scope_with_and_without_timezone(self):
        """Explicit owners always narrow results; omitted filters retain legacy scope."""
        own = TaskExecution.objects.create(
            task_id="own-task", task_name="cleanup", module="metering", created_by=self.platform
        )
        missing_id = max(self.platform.pk, self.staff.pk, self.member.pk) + 1
        base = "/api/v1/tasks/executions/"
        for zone in (None, "Asia/Shanghai"):
            tz_params = {"timezone": zone} if zone else {}
            for flag in (None, "true", "false"):
                flags = {**tz_params, **({"my_tasks": flag} if flag is not None else {})}
                for user_id, expected in (
                    (None, [own.pk] if flag is None else [own.pk, self.task.pk]),
                    ("", [own.pk] if flag is None else [own.pk, self.task.pk]),
                    (self.staff.pk, [self.task.pk]),
                    (missing_id, []),
                ):
                    with self.subTest(zone=zone, flag=flag, user_id=user_id):
                        params = {**flags, **({"created_by": user_id} if user_id is not None else {})}
                        listed = self.client.get(base, params)
                        stats = self.client.get(base + "stats/", params)
                        self.assertEqual(listed.status_code, 200)
                        self.assertEqual(stats.status_code, 200)
                        self.assertEqual(listed.data["count"], len(expected))
                        self.assertCountEqual([row["id"] for row in listed.data["results"]], expected)
                        self.assertEqual(stats.data["total"], len(expected))
                        self.assertEqual(
                            sum(group["total"] for group in stats.data["by_module"].values()), len(expected)
                        )

    def test_stale_owner_keeps_stat_series_empty(self):
        """A deleted owner leaves zero-filled totals and buckets, even with live tasks."""
        former_owner = get_user_model().objects.create_user(username="former-task-owner")
        owner_id = former_owner.pk
        former_owner.delete()
        base = "/api/v1/tasks/executions/"
        for params in ({}, {"timezone": "UTC"}):
            with self.subTest(params=params):
                response = self.client.get(
                    base + "stats/",
                    {**params, "created_by": owner_id, "my_tasks": "false", "granularity": "day"},
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["total"], 0)
                self.assertEqual(response.data["by_task_name"], {})
                self.assertEqual(len(response.data["series"]), 24)
                self.assertTrue(
                    all(row["count"] == row["success"] == row["failure"] == 0 for row in response.data["series"])
                )

    def test_invalid_owner_returns_field_error_for_every_scope(self):
        """A malformed owner is never treated as an absent filter."""
        self.client.raise_request_exception = False
        base = "/api/v1/tasks/executions/"
        for path in (base, base + "stats/"):
            for zone in (None, "UTC"):
                for flag in (None, "true", "FALSE"):
                    with self.subTest(path=path, zone=zone, flag=flag):
                        params = {"created_by": "invalid"}
                        if zone is not None:
                            params["timezone"] = zone
                        if flag is not None:
                            params["my_tasks"] = flag
                        response = self.client.get(path, params)
                        self.assertEqual(response.status_code, 400)
                        self.assertIn("created_by", response.data)

    def test_null_characters_in_task_filters_return_field_errors(self):
        """Reject invalid database text before it reaches PostgreSQL."""
        self.client.raise_request_exception = False
        base = "/api/v1/tasks/executions/"
        filters = ("module", "task_name")
        for path, fields in (
            (base, (*filters, "status", "keyword", "search", "config_platform", "config_key")),
            (base + "stats/", filters),
        ):
            for zone in (None, "UTC"):
                for field in fields:
                    with self.subTest(path=path, zone=zone, field=field):
                        params = {"my_tasks": "false", field: "invalid\x00text"}
                        if zone is not None:
                            params["timezone"] = zone
                        response = self.client.get(path, params)
                        self.assertEqual(response.status_code, 400)
                        self.assertIn(field, response.data)

    def test_filter_options_include_unique_history_and_exact_name_filter(self):
        """Choices cover all task history and names select exact matching executions."""
        for index, (module, name) in enumerate(
            [("metering", "cleanup"), ("metering", "cleanup"), ("other", "cleanup_extra")]
        ):
            TaskExecution.objects.create(task_id=f"choice-{index}", task_name=name, module=module)
        response = self.client.get("/api/v1/tasks/executions/filter-options/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["modules"], ["lens_datasource", "metering", "other"])
        self.assertEqual(response.data["task_names"], ["cleanup", "cleanup_extra", "lens.tasks.sync_datasource"])
        listing = self.client.get(
            "/api/v1/tasks/executions/", {"my_tasks": "false", "module": "metering", "task_name": "cleanup"}
        )
        self.assertEqual(listing.data["count"], 2)

    def test_creator_choices_cover_only_real_historical_owners(self):
        """Platform history includes platform, legacy and tenant owners without disclosing other accounts."""

        users = get_user_model()
        legacy = users.objects.create_user(username="task-legacy-owner", email="task-private@example.test")
        unused = users.objects.create_user(username="task-without-executions")
        other_tenant = Tenant.objects.create(name="Other task tenant", slug="other-task-tenant")
        TenantMembership.objects.create(tenant=other_tenant, user=self.member, role="member")
        self.member.is_active = False
        self.member.save(update_fields=["is_active"])
        for index, owner in enumerate((self.platform, self.platform, self.member, legacy, None)):
            TaskExecution.objects.create(
                task_id=f"owner-choice-{index}",
                task_name="owner-choice",
                module="owner-module",
                created_by=owner,
            )
        TaskExecution.objects.filter(created_by=legacy).update(created_at=datetime(2020, 1, 1, tzinfo=utc_timezone.utc))

        base = "/api/v1/tasks/executions/"
        legacy_admin = users.objects.create_superuser(username="task-directory-admin")
        self.client.force_authenticate(legacy_admin)
        legacy_directory = self.client.get("/api/v1/management/users/", {"compact": "true"})
        self.assertEqual(legacy_directory.status_code, 200)
        self.assertCountEqual([row["id"] for row in legacy_directory.data["results"]], [legacy.pk, unused.pk])

        self.client.force_authenticate(self.platform)
        options = self.client.get(base + "filter-options/")
        self.assertEqual(options.status_code, 200)
        expected = [(legacy, 1), (self.member, 1), (self.platform, 2), (self.staff, 1)]
        self.assertEqual(
            options.data.get("owners"),
            [{"id": owner.pk, "username": owner.username} for owner, _ in expected],
        )
        for owner, count in expected:
            with self.subTest(owner=owner.username):
                query = {"my_tasks": "false", "created_by": owner.pk, "timezone": "Asia/Shanghai"}
                self.assertEqual(self.client.get(base, query).data["count"], count)
                self.assertEqual(self.client.get(base + "stats/", query).data["total"], count)

    def test_stats_series_include_success_and_failure_status_buckets(self):
        """Expose real status counts for the dashboard's two trend series."""

        for status in ("SUCCESS", "FAILURE"):
            TaskExecution.objects.create(
                task_id=f"platform-task-series-{status}",
                task_name="series-task",
                module="series",
                created_by=self.platform,
                status=status,
            )
        response = self.client.get(
            "/api/v1/tasks/executions/stats/",
            {"my_tasks": "false", "granularity": "day"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("success", response.data["series"][0])
        self.assertIn("failure", response.data["series"][0])
        self.assertEqual(sum(item["success"] for item in response.data["series"]), 1)
        self.assertEqual(sum(item["failure"] for item in response.data["series"]), 1)

    def test_status_series_respects_dates_user_module_and_granularity(self):
        """Counts follow the same filters and fixed buckets as existing task totals."""

        for index, (status, user, module, day) in enumerate(
            [
                ("SUCCESS", self.staff, "series", 3),
                ("FAILURE", self.staff, "series", 3),
                ("SUCCESS", self.member, "series", 3),
                ("FAILURE", self.staff, "other", 3),
                ("FAILURE", self.staff, "series", 4),
                ("PENDING", self.staff, "series", 3),
            ]
        ):
            task = TaskExecution.objects.create(
                task_id=f"platform-task-bucket-{index}",
                task_name="series-task",
                module=module,
                created_by=user,
                status=status,
            )
            TaskExecution.objects.filter(pk=task.pk).update(
                created_at=datetime(2026, 11, day, 12, 0, tzinfo=utc_timezone.utc)
            )
        url = "/api/v1/tasks/executions/stats/"
        for granularity, start, end, label in (
            ("day", "2026-11-03", "2026-11-03", "12:00"),
            ("month", "2026-11-03", "2026-11-03", "2026-11-03"),
            ("year", "2026-11-03", "2026-11-03", "2026-11"),
        ):
            with self.subTest(granularity=granularity):
                response = self.client.get(
                    url,
                    {
                        "my_tasks": "false",
                        "created_by": self.staff.pk,
                        "module": "series",
                        "start_date": start,
                        "end_date": end,
                        "granularity": granularity,
                    },
                )
                self.assertEqual(response.status_code, 200)
                item = next(item for item in response.data["series"] if item["bucket"] == label)
                self.assertEqual((item["count"], item["success"], item["failure"]), (3, 1, 1))
                self.assertEqual(sum(item["success"] for item in response.data["series"]), 1)
                self.assertEqual(sum(item["failure"] for item in response.data["series"]), 1)

    def test_timezone_series_uses_local_calendar_boundaries_and_status_counts(self):
        """A local midnight includes the preceding UTC afternoon in every aggregate."""

        for index, (status, created_at) in enumerate(
            (
                ("SUCCESS", datetime(2026, 11, 22, 16, 15, tzinfo=utc_timezone.utc)),
                ("FAILURE", datetime(2026, 11, 23, 15, 59, tzinfo=utc_timezone.utc)),
                ("SUCCESS", datetime(2026, 11, 23, 16, 0, tzinfo=utc_timezone.utc)),
            )
        ):
            task = TaskExecution.objects.create(
                task_id=f"platform-task-timezone-{index}",
                task_name="timezone-task",
                module="timezone",
                created_by=self.platform,
                status=status,
            )
            TaskExecution.objects.filter(pk=task.pk).update(created_at=created_at)

        response = self.client.get(
            "/api/v1/tasks/executions/stats/",
            {
                "my_tasks": "false",
                "created_by": self.platform.pk,
                "module": "timezone",
                "start_date": "2026-11-23",
                "end_date": "2026-11-23",
                "granularity": "day",
                "timezone": "Asia/Shanghai",
            },
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((response.data["total"], response.data["success"], response.data["failure"]), (2, 1, 1))
        self.assertEqual(response.data["by_module"]["timezone"]["total"], 2)
        self.assertEqual(response.data["by_task_name"]["timezone-task"]["success"], 1)
        bucket = {item["bucket"]: item for item in response.data["series"]}
        self.assertEqual((bucket["00:00"]["count"], bucket["00:00"]["success"]), (1, 1))
        self.assertEqual((bucket["23:00"]["count"], bucket["23:00"]["failure"]), (1, 1))
        for granularity, label in (("month", "2026-11-23"), ("year", "2026-11")):
            response = self.client.get(
                "/api/v1/tasks/executions/stats/",
                {
                    "module": "timezone",
                    "start_date": "2026-11-23",
                    "end_date": "2026-11-23",
                    "granularity": granularity,
                    "timezone": "Asia/Shanghai",
                    "my_tasks": "false",
                },
            )
            item = next(item for item in response.data["series"] if item["bucket"] == label)
            self.assertEqual((item["count"], item["success"], item["failure"]), (2, 1, 1))

        legacy = self.client.get(
            "/api/v1/tasks/executions/stats/",
            {
                "module": "timezone",
                "start_date": "2026-11-23",
                "end_date": "2026-11-23",
                "granularity": "day",
                "my_tasks": "false",
            },
        )
        self.assertEqual(next(item for item in legacy.data["series"] if item["bucket"] == "16:00")["success"], 1)

    def test_timezone_series_handles_daylight_saving_hour_changes(self):
        """Repeated local hours merge, while skipped hours remain zero."""

        for index, instant in enumerate(
            (
                datetime(2026, 11, 1, 5, 15, tzinfo=utc_timezone.utc),
                datetime(2026, 11, 1, 6, 15, tzinfo=utc_timezone.utc),
                datetime(2026, 3, 8, 7, 15, tzinfo=utc_timezone.utc),
            )
        ):
            task = TaskExecution.objects.create(
                task_id=f"platform-task-dst-{index}", task_name="dst", module="dst", status="SUCCESS"
            )
            TaskExecution.objects.filter(pk=task.pk).update(created_at=instant)
        for date, hour, count in (("2026-11-01", "01:00", 2), ("2026-03-08", "02:00", 0)):
            response = self.client.get(
                "/api/v1/tasks/executions/stats/",
                {
                    "module": "dst",
                    "my_tasks": "false",
                    "start_date": date,
                    "end_date": date,
                    "granularity": "day",
                    "timezone": "America/New_York",
                },
            )
            self.assertEqual(response.status_code, 200)
            item = next(item for item in response.data["series"] if item["bucket"] == hour)
            self.assertEqual((item["count"], item["success"]), (count, count))

    def test_timezone_stats_reject_an_invalid_iana_name(self):
        """The optional timezone parameter has a stable validation error."""

        response = self.client.get(
            "/api/v1/tasks/executions/stats/",
            {"my_tasks": "false", "granularity": "day", "timezone": "Not/AZone"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("timezone", response.data)

    def test_local_task_dates_reject_invalid_explicit_bounds_on_both_routes(self):
        """Invalid bounds cannot silently turn local-calendar queries into wider ones."""
        base = "/api/v1/tasks/executions/"
        for params in (
            {"start_date": "invalid"},
            {"end_date": "2026-02-29"},
            {"start_date": "2026-11-23trailing", "end_date": "20261123"},
        ):
            with self.subTest(params=params):
                query = {"timezone": "UTC", "created_by": self.staff.pk, **params}
                listed = self.client.get(base, query)
                stats = self.client.get(base + "stats/", {**query, "granularity": "day"})
                self.assertEqual(listed.status_code, 400, listed.data)
                self.assertEqual(stats.status_code, 400, stats.data)
                self.assertEqual(set(listed.data), set(params))
                self.assertEqual(listed.data, stats.data)

    def test_local_task_dates_keep_leap_day_boundaries(self):
        """An inclusive leap day starts at local midnight and ends before the next day."""
        before = datetime(2024, 2, 28, 15, 59, tzinfo=utc_timezone.utc)
        first = datetime(2024, 2, 28, 16, 0, tzinfo=utc_timezone.utc)
        last = datetime(2024, 2, 29, 15, 59, tzinfo=utc_timezone.utc)
        after = datetime(2024, 2, 29, 16, 0, tzinfo=utc_timezone.utc)
        for index, value in enumerate((before, first, last, after)):
            task = TaskExecution.objects.create(task_id=f"leap-{index}", task_name="leap", module="leap")
            TaskExecution.objects.filter(pk=task.pk).update(created_at=value)
        base = "/api/v1/tasks/executions/"
        scope = {"my_tasks": "false", "module": "leap", "timezone": "Asia/Shanghai"}
        query = {**scope, "start_date": "2024-02-29", "end_date": "2024-02-29"}
        listed = self.client.get(base, query)
        stats = self.client.get(base + "stats/", {**query, "granularity": "day"})
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(stats.status_code, 200)
        self.assertCountEqual([row["task_id"] for row in listed.data["results"]], ["leap-1", "leap-2"])
        self.assertEqual(stats.data["total"], 2)
        self.assertEqual(sum(bucket["count"] for bucket in stats.data["series"]), 2)

        open_end = {**scope, "start_date": "2024-02-29", "end_date": " "}
        self.assertEqual(self.client.get(base, open_end).data["count"], 3)
        self.assertEqual(self.client.get(base + "stats/", open_end).data["total"], 3)

    def test_legacy_task_dates_still_allow_ignored_bounds_and_timestamp_prefixes(self):
        """Without a timezone, keep the vendor's permissive date query behavior."""
        TaskExecution.objects.filter(pk=self.task.pk).update(
            created_at=datetime(2026, 11, 23, 17, tzinfo=utc_timezone.utc)
        )
        later = TaskExecution.objects.create(
            task_id="legacy-later", task_name=self.task.task_name, module=self.task.module
        )
        TaskExecution.objects.filter(pk=later.pk).update(created_at=datetime(2026, 11, 24, 0, tzinfo=utc_timezone.utc))
        base = "/api/v1/tasks/executions/"
        for optional_zone in ({}, {"timezone": ""}):
            with self.subTest(optional_zone=optional_zone):
                query = {
                    **optional_zone,
                    "my_tasks": "false",
                    "module": self.task.module,
                    "start_date": "invalid",
                    "end_date": "2026-11-23T09:00:00Z",
                }
                listed = self.client.get(base, query)
                stats = self.client.get(base + "stats/", query)
                self.assertEqual(listed.status_code, 200)
                self.assertEqual(stats.status_code, 200)
                self.assertEqual([row["id"] for row in listed.data["results"]], [self.task.pk])
                self.assertEqual(stats.data["total"], 1)

    def test_task_stats_handle_cross_midnight_clock_rollback(self):
        """A repeated midnight can move a task back into the previous calendar day."""
        for index, instant in enumerate(
            (
                datetime(2009, 11, 1, 2, 20, tzinfo=utc_timezone.utc),
                datetime(2009, 11, 1, 2, 30, 30, tzinfo=utc_timezone.utc),
                datetime(2009, 11, 1, 2, 40, tzinfo=utc_timezone.utc),
                datetime(2009, 11, 1, 3, 40, tzinfo=utc_timezone.utc),
            )
        ):
            task = TaskExecution.objects.create(task_id=f"rollback-{index}", task_name="rollback", module="rollback")
            TaskExecution.objects.filter(pk=task.pk).update(created_at=instant)
        for date, expected in (("2009-10-31", 2), ("2009-11-01", 2)):
            response = self.client.get(
                "/api/v1/tasks/executions/stats/",
                {
                    "module": "rollback",
                    "my_tasks": "false",
                    "timezone": "America/St_Johns",
                    "start_date": date,
                    "end_date": date,
                    "granularity": "day",
                },
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data["total"], expected)
            self.assertEqual(sum(bucket["count"] for bucket in response.data["series"]), expected)

    def test_list_dates_follow_requested_timezone_and_match_stats(self):
        """List and statistics select the same local-day records at a midnight rollback."""
        for index, instant in enumerate(
            (
                datetime(2009, 11, 1, 2, 20, tzinfo=utc_timezone.utc),
                datetime(2009, 11, 1, 2, 30, 30, tzinfo=utc_timezone.utc),
                datetime(2009, 11, 1, 2, 40, tzinfo=utc_timezone.utc),
                datetime(2009, 11, 1, 3, 40, tzinfo=utc_timezone.utc),
            )
        ):
            task = TaskExecution.objects.create(task_id=f"list-zone-{index}", task_name="list-zone", module="list-zone")
            TaskExecution.objects.filter(pk=task.pk).update(created_at=instant)
        base = "/api/v1/tasks/executions/"
        params = {
            "module": "list-zone",
            "my_tasks": "false",
            "timezone": "America/St_Johns",
            "start_date": "2009-10-31",
            "end_date": "2009-10-31",
        }
        listing = self.client.get(base, params)
        stats = self.client.get(base + "stats/", {**params, "granularity": "day"})
        self.assertEqual(listing.status_code, 200)
        self.assertEqual({row["task_id"] for row in listing.data["results"]}, {"list-zone-0", "list-zone-2"})
        self.assertEqual(listing.data["count"], stats.data["total"])
        self.assertEqual(self.client.get(base, {**params, "timezone": "Not/AZone"}).status_code, 400)

    def test_list_timezone_respects_user_filters_and_keeps_legacy_utc(self):
        """An explicit time zone changes calendar boundaries without changing old callers."""
        for index, (user, instant) in enumerate(
            (
                (self.staff, datetime(2026, 11, 22, 16, 15, tzinfo=utc_timezone.utc)),
                (self.member, datetime(2026, 11, 23, 15, 0, tzinfo=utc_timezone.utc)),
                (self.staff, datetime(2026, 11, 23, 16, 0, tzinfo=utc_timezone.utc)),
            )
        ):
            task = TaskExecution.objects.create(
                task_id=f"shanghai-{index}", task_name="zone-task", module="zone-task", created_by=user
            )
            TaskExecution.objects.filter(pk=task.pk).update(created_at=instant)
        url = "/api/v1/tasks/executions/"
        params = {
            "module": "zone-task",
            "my_tasks": "false",
            "start_date": "2026-11-23",
            "end_date": "2026-11-23",
        }
        local = self.client.get(url, {**params, "timezone": "Asia/Shanghai"})
        self.assertEqual({row["task_id"] for row in local.data["results"]}, {"shanghai-0", "shanghai-1"})
        scoped = self.client.get(url, {**params, "timezone": "Asia/Shanghai", "created_by": self.staff.pk})
        self.assertEqual([row["task_id"] for row in scoped.data["results"]], ["shanghai-0"])
        legacy = self.client.get(url, params)
        self.assertEqual({row["task_id"] for row in legacy.data["results"]}, {"shanghai-1", "shanghai-2"})

    def test_invalid_config_is_atomic_and_unknown_fields_are_rejected(self):
        """A bad cron must not persist the earlier valid numeric field."""
        url = "/api/v1/tasks/config/"
        before = self.client.get(url).data
        for payload in [
            {"retention_days": 70, "cleanup_crontab": "not a cron"},
            {"retention_days": 70, "max_retries": 5},
            {"cleanup_crontab": ""},
        ]:
            self.assertEqual(self.client.patch(url, payload, format="json").status_code, 400)
            self.assertEqual(self.client.get(url).data, before)
        self.assertFalse(TaskConfig.objects.filter(key="retention_days").exists())
        self.assertFalse(AuditLog.objects.filter(resource_type="task_config").exists())

    def test_config_updates_real_beat_schedule_and_preserves_cron_when_disabled(self):
        """The switch controls scheduling, while all four parameters survive reloads."""
        payload = {
            "timeout_minutes": 17,
            "retention_days": 90,
            "cleanup_crontab": "15 3 * * *",
            "mark_timeout_crontab": "*/10 * * * *",
            "cleanup_enabled": False,
            "mark_timeout_enabled": True,
        }
        response = self.client.patch("/api/v1/tasks/config/", payload, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        for key, value in payload.items():
            self.assertEqual(response.data[key], value)
        task = PeriodicTask.objects.get(name="agentcore-task-cleanup-old-executions")
        self.assertFalse(task.enabled)
        self.assertEqual(task.crontab.minute, "15")
        self.assertEqual(task.crontab.hour, "3")
        self.assertEqual(TaskConfig.objects.get(scope="global", user=None, key="retention_days").value, 90)
        self.client.patch("/api/v1/tasks/config/", {"cleanup_enabled": True}, format="json")
        task.refresh_from_db()
        self.assertTrue(task.enabled)
        self.assertEqual(task.crontab.minute, "15")
        self.assertEqual(AuditLog.objects.filter(resource_type="task_config").count(), 2)
        audit = self.client.get("/api/v1/platform/audit", {"action": "task_config"})
        self.assertEqual(audit.status_code, 200)
        self.assertEqual(audit.data["count"], 2)

    def test_unchanged_cron_preserves_scheduler_history_and_operator_options(self):
        """An unrelated parameter save must not reset an existing schedule's execution clock."""
        self.client.patch("/api/v1/tasks/config/", {"cleanup_enabled": True}, format="json")
        task = PeriodicTask.objects.get(name="agentcore-task-cleanup-old-executions")
        last_run = timezone.now()
        task.last_run_at = last_run
        task.queue = "maintenance"
        task.kwargs = '{"custom": true}'
        task.save()
        response = self.client.patch(
            "/api/v1/tasks/config/", {"timeout_minutes": 15, "cleanup_crontab": "0 2 * * *"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        task.refresh_from_db()
        self.assertEqual(task.last_run_at, last_run)
        self.assertEqual(task.queue, "maintenance")
        self.assertEqual(task.kwargs, '{"custom": true}')

    def test_database_failure_rolls_back_config_and_schedule_together(self):
        """A schedule persistence error cannot leave partially saved configuration."""
        with patch("django_celery_beat.models.PeriodicTask.save", side_effect=RuntimeError("save failed")):
            with self.assertRaises(RuntimeError):
                self.client.patch(
                    "/api/v1/tasks/config/", {"retention_days": 80, "cleanup_enabled": False}, format="json"
                )
        self.assertFalse(TaskConfig.objects.filter(key="retention_days").exists())

    @override_settings(AGENTCORE_TASK_CLEANUP_ENABLED=False)
    def test_runtime_disabled_cleanup_cannot_be_falsely_enabled(self):
        """The UI cannot claim success when the worker configuration forbids cleanup."""
        self.assertFalse(self.client.get("/api/v1/tasks/config/").data["cleanup_enabled"])
        response = self.client.patch("/api/v1/tasks/config/", {"cleanup_enabled": True}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_datasource_task_projection_is_scoped_and_omits_execution_payloads(self):
        """Tenant progress reads remain available without access to global task details."""
        self.client.force_authenticate(self.staff)
        root = f"/api/lens/admin/datasources/{self.datasource.uuid}/sync-tasks/"
        response = self.client.get(root + f"{self.task.pk}/")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["metadata"]["progress_percent"], 42)
        for field in ["task_args", "task_kwargs", "traceback", "result", "error"]:
            self.assertNotIn(field, response.data)
        self.assertNotIn("secret", response.data["metadata"])
        listing = self.client.get(root)
        self.assertNotIn("secret", listing.data["results"][0]["metadata"])
        filtered = self.client.get(root + f"{self.task.pk}/?metadata_fields=secret")
        self.assertEqual(filtered.data["metadata"], {})
        other_source = DataSource.objects.create(name="Other", source_type="git", tenant=self.tenant)
        self.assertEqual(
            self.client.get(f"/api/lens/admin/datasources/{other_source.uuid}/sync-tasks/{self.task.pk}/").status_code,
            404,
        )
        outsider = get_user_model().objects.create_user(username="task-outsider", is_staff=True)
        other_tenant = Tenant.objects.create(name="Other", slug="task-other")
        TenantMembership.objects.create(tenant=other_tenant, user=outsider, role="tenant_admin")
        self.client.force_authenticate(outsider)
        self.assertEqual(self.client.get(root + f"{self.task.pk}/").status_code, 404)
        TenantMembership.objects.filter(user=outsider).delete()
        self.client.force_authenticate(get_user_model().objects.get(pk=outsider.pk))
        self.assertEqual(self.client.get(root + f"{self.task.pk}/").status_code, 403)
