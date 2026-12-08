"""Exercise atomic global settings writes through the platform admin API."""

from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django_celery_beat.models import PeriodicTask
from rest_framework.test import APIClient

from accounts.models import AuditLog, Profile, Tenant, TenantMembership
from lens.models import GlobalSetting, ScheduledTask
from lens.periodic_tasks import sync_global_periodic_task
from lens.views.global_settings import GlobalSettingViewSet


class GlobalSettingsBatchTests(TestCase):
    url = "/api/lens/admin/global-settings/"
    interval_key = "run_retention.interval_seconds"
    policy_key = "auth.registration_policy"
    task_name = "lens-run-retention"

    def setUp(self):
        self.admin = User.objects.create_user(username="batch-platform-admin")
        Profile.objects.filter(user=self.admin).update(platform_role=Profile.PlatformRole.SUPER_ADMIN)
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.tenant = Tenant.objects.create(name="Batch fixture", slug="batch-fixture")
        self.policy = {
            "mode": "join_tenant",
            "tenant_uuid": str(self.tenant.pk),
            "allow_all_domains": True,
        }
        GlobalSetting.objects.update_or_create(key=self.interval_key, defaults={"value": 300})
        GlobalSetting.objects.update_or_create(key=self.policy_key, defaults={"value": {"mode": "invite_only"}})
        sync_global_periodic_task(ScheduledTask.TaskType.RUN_RETENTION)

    def save(self, policy):
        return self.client.patch(
            self.url,
            {"settings": [{"key": self.interval_key, "value": 600}, {"key": self.policy_key, "value": policy}]},
            format="json",
        )

    def assert_unchanged(self):
        self.assertEqual(GlobalSetting.objects.get(pk=self.interval_key).value, 300)
        self.assertEqual(GlobalSetting.objects.get(pk=self.policy_key).value, {"mode": "invite_only"})
        self.assertEqual(PeriodicTask.objects.get(name=self.task_name).interval.every, 300)
        self.assertFalse(AuditLog.objects.filter(action="global_setting.update", actor_user=self.admin).exists())

    def test_commits_both_settings_and_the_derived_schedule(self):
        response = self.save(self.policy)
        self.assertEqual(response.status_code, 200, response.data)
        expected_policy = {**self.policy, "allowed_domains": []}
        self.assertEqual(
            {row["key"]: row["value"] for row in response.data},
            {self.interval_key: 600, self.policy_key: expected_policy},
        )
        self.assertEqual(GlobalSetting.objects.get(pk=self.interval_key).value, 600)
        self.assertEqual(GlobalSetting.objects.get(pk=self.policy_key).value, expected_policy)
        self.assertEqual(PeriodicTask.objects.get(name=self.task_name).interval.every, 600)
        self.assertEqual(
            set(
                AuditLog.objects.filter(action="global_setting.update", actor_user=self.admin).values_list(
                    "resource_id", flat=True
                )
            ),
            {self.interval_key, self.policy_key},
        )

    def test_invalid_policy_is_rejected_before_either_setting_is_written(self):
        with patch.object(GlobalSetting, "save", autospec=True) as save:
            response = self.save({**self.policy, "allow_all_domains": "true"})
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn(self.policy_key, response.data["settings"])
        save.assert_not_called()
        self.assert_unchanged()

    def test_failure_after_writes_rolls_back_settings_schedule_and_audit(self):
        record_change = GlobalSettingViewSet._record_change

        def fail_after_policy_write(view, setting):
            if setting.key == self.policy_key:
                self.assertEqual(GlobalSetting.objects.get(pk=self.interval_key).value, 600)
                self.assertEqual(GlobalSetting.objects.get(pk=self.policy_key).value["mode"], "join_tenant")
                self.assertEqual(PeriodicTask.objects.get(name=self.task_name).interval.every, 600)
                return None
            return record_change(view, setting)

        self.client.raise_request_exception = False
        with patch.object(GlobalSettingViewSet, "_record_change", fail_after_policy_write):
            response = self.save(self.policy)
        self.assertEqual(response.status_code, 500)
        self.assert_unchanged()

    def test_tenant_admin_cannot_use_the_batch_endpoint(self):
        admin = User.objects.create_user(username="batch-tenant-admin")
        TenantMembership.objects.create(tenant=self.tenant, user=admin, role=TenantMembership.Role.TENANT_ADMIN)
        self.client.force_authenticate(admin)
        self.assertEqual(self.save(self.policy).status_code, 403)
        self.assert_unchanged()

    def test_duplicate_keys_are_rejected(self):
        response = self.client.patch(
            self.url, {"settings": [{"key": self.interval_key, "value": 600}] * 2}, format="json"
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assert_unchanged()
