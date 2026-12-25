"""Protect the persisted automation configuration and tenant boundaries."""

import json
from unittest.mock import patch

from agentcore_metering.adapters.django.models import LLMConfig
from agentcore_notifier.adapters.django.models import NotificationChannel
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from litellm import ModelResponse, Timeout
from rest_framework.test import APIClient

from accounts.models import AuditLog, Tenant, TenantGroup, TenantMembership
from lens.model_scope import runtime_model_tenant
from lens.models import (
    Assistant,
    AssistantDataSourceBinding,
    AssistantMCP,
    AssistantSkill,
    AutomationExecution,
    AutomationTask,
    DataSource,
    DataSourceItem,
    LLMConfigScope,
    LLMUsageScope,
    MCPServer,
    NotificationChannelScope,
    Run,
    Session,
    Skill,
)

ROOT = "/api/lens/admin/automation-tasks/"
OPTIMIZE = f"{ROOT}optimize-instruction/"
PROVIDER = "lens.automation_instructions.LLMTracker.call_and_track"


class AutomationTaskTests(TestCase):
    """Exercise the private tenant management API without running assistants."""

    @classmethod
    def setUpTestData(cls):
        cls.a = Tenant.objects.create(name="Automation A", slug="automation-a")
        cls.b = Tenant.objects.create(name="Automation B", slug="automation-b")
        cls.admin = cls.user(cls.a, "automation-admin", "tenant_admin")
        cls.other = cls.user(cls.b, "automation-other", "tenant_admin")
        cls.member = cls.user(cls.a, "automation-member", "member")
        cls.assistant = Assistant.objects.create(tenant=cls.a, name="Project assistant", slug="project-automation")
        cls.foreign = Assistant.objects.create(tenant=cls.b, name="Foreign assistant", slug="foreign-automation")
        cls.group = cls.group_for(cls.a, "Project")
        cls.second_group = cls.group_for(cls.a, "Delivery")
        cls.foreign_group = cls.group_for(cls.b, "Foreign")
        cls.channel = cls.channel_for(cls.a, "Reports")
        cls.email_channel = cls.channel_for(cls.a, "Email reports", kind="email")
        cls.foreign_channel = cls.channel_for(cls.b, "Foreign")
        cls.disabled_channel = cls.channel_for(cls.a, "Disabled", enabled=False)

    @staticmethod
    def user(tenant, username, role):
        """Create one authenticated tenant principal."""
        user = get_user_model().objects.create_user(username=username)
        TenantMembership.objects.create(tenant=tenant, user=user, role=role)
        return user

    @staticmethod
    def group_for(tenant, name):
        """Create a real tenant group."""
        return TenantGroup.objects.create(tenant=tenant, name=name, auth_group=Group.objects.create(name=name))

    @staticmethod
    def channel_for(tenant, name, enabled=True, kind="webhook"):
        """Create a managed channel containing a secret that must not be returned."""
        channel = NotificationChannel.objects.create(
            name=name, channel_type=kind, is_active=enabled, config={"secret": "configuration-only"}
        )
        NotificationChannelScope.objects.create(channel=channel, tenant=tenant)
        return channel

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def payload(self, **overrides):
        """Return a valid configuration unless a test overrides it."""
        return {
            "name": "Delivery report",
            "assistant_uuid": self.assistant.uuid,
            "instruction": "Summarize the scheduled delivery checks.",
            "schedule": {
                "frequency": "weekly",
                "mode": "fixed",
                "time_zone": "Asia/Shanghai",
                "time": "09:30",
                "weekday": 1,
            },
            "audience": "group",
            "group_uuids": [self.group.uuid, self.second_group.uuid],
            "channel_uuids": [self.channel.uuid, self.email_channel.uuid],
            **overrides,
        }

    def test_create_and_update_configuration(self):
        response = self.client.post(ROOT, self.payload(), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        detail_url = f"{ROOT}{response.data['uuid']}/"
        fetched = self.client.get(detail_url)
        self.assertEqual(fetched.status_code, 200, fetched.data)
        self.assertEqual(fetched.data["schedule"]["time"], "09:30")
        self.assertEqual({row["name"] for row in fetched.data["groups"]}, {"Project", "Delivery"})
        self.assertEqual({row["name"] for row in fetched.data["channels"]}, {"Reports", "Email reports"})
        self.assertNotIn("configuration-only", str(fetched.data))
        changed = self.client.patch(detail_url, {"audience": "assistant", "group_uuids": []}, format="json")
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(changed.data["audience"], "assistant")
        self.assertEqual(changed.data["groups"], [])
        listed = self.client.get(ROOT, {"search": "Project assistant"})
        self.assertEqual(listed.data["count"], 1)
        audit = AuditLog.objects.filter(resource_id=response.data["uuid"]).order_by("created_at")
        self.assertEqual([entry.action for entry in audit], ["automation_task.create", "automation_task.update"])
        self.assertTrue(all(entry.tenant_id == self.a.pk and not entry.metadata for entry in audit))

    def test_tenant_owned_references_and_eligible_channels_only(self):
        for field, value in (
            ("assistant_uuid", self.foreign.uuid),
            ("group_uuids", [self.foreign_group.uuid]),
            ("channel_uuids", [self.foreign_channel.uuid]),
            ("channel_uuids", [self.disabled_channel.uuid]),
        ):
            with self.subTest(field=field, value=value):
                response = self.client.post(ROOT, self.payload(**{field: value}), format="json")
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn(field, response.data)
        catalog = self.client.get(f"{ROOT}catalog/")
        self.assertEqual(catalog.status_code, 200, catalog.data)
        self.assertEqual([row["name"] for row in catalog.data["assistants"]], [self.assistant.name])
        self.assertEqual(
            {row["name"] for row in catalog.data["channels"]}, {self.channel.name, self.email_channel.name}
        )
        self.assertNotIn("configuration-only", str(catalog.data))

    def test_other_tenants_and_members_cannot_manage_tasks(self):
        owned = self.client.post(ROOT, self.payload(), format="json")
        self.assertEqual(owned.status_code, 201, owned.data)
        detail_url = f"{ROOT}{owned.data['uuid']}/"
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(ROOT).data["count"], 0)
        self.assertEqual(self.client.get(detail_url).status_code, 404)
        self.assertEqual(self.client.get(f"{ROOT}{'-' * 36}/").status_code, 404)
        self.assertEqual(self.client.patch(detail_url, {"name": "Intrusion"}, format="json").status_code, 404)
        self.client.force_authenticate(self.member)
        self.assertEqual(self.client.get(ROOT).status_code, 403)
        self.assertEqual(self.client.get(f"{ROOT}catalog/").status_code, 403)
        self.assertEqual(self.client.post(ROOT, self.payload(), format="json").status_code, 403)

    def configure_optimizer_model(self, tenant, name="gpt-4o-mini"):
        """Set the assistant's model explicitly so ownership is checked on every request."""

        model = LLMConfig.objects.create(
            scope=LLMConfig.Scope.GLOBAL, provider="openai", config={"model": name, "api_key": "test-key"}
        )
        LLMConfigScope.objects.create(config=model, tenant=tenant)
        self.assistant.agent_model_ref = model.uuid
        self.assistant.save(update_fields=["agent_model_ref"])
        return model

    def optimize(self, **overrides):
        """Post a draft without creating a task first."""

        return self.client.post(
            OPTIMIZE,
            {"assistant_uuid": self.assistant.uuid, "instruction": "检查昨天的交付情况", **overrides},
            format="json",
        )

    def test_instruction_optimization_uses_scoped_model_and_only_bound_display_labels(self):
        foreign_model = self.configure_optimizer_model(self.b, "gpt-4o")
        model = self.configure_optimizer_model(self.a)
        if hasattr(model, "fallback"):
            model.fallback = {"model_uuids": [str(foreign_model.uuid)]}
            model.save(update_fields=["fallback"])
        source = DataSource.objects.create(
            tenant=self.a, name="Delivery tracker", source_type="jira", config={"secret": "source-secret"}
        )
        item = DataSourceItem.objects.create(
            datasource=source,
            name="Milestones",
            source_type="jira",
            storage_key="private/path",
            config={"secret": "item-secret"},
        )
        AssistantDataSourceBinding.objects.create(
            assistant=self.assistant, datasource=source, item=item, mount_name="tracker"
        )
        DataSource.objects.create(tenant=self.a, name="Unbound tracker", source_type="jira")

        now = 0

        def complete(**kwargs):
            nonlocal now
            self.assertEqual(runtime_model_tenant({}), self.a)
            now += 35
            if kwargs["timeout"] <= now:
                raise Timeout("Provider timed out", model="gpt-4o-mini", llm_provider="openai")
            return ModelResponse(
                model="gpt-4o-mini",
                choices=[
                    {
                        "message": {"role": "assistant", "content": " 检查上一个自然日的交付情况。 "},
                        "finish_reason": "stop",
                    }
                ],
                usage={"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42},
            )

        tracker = "agentcore_metering.adapters.django.trackers.llm"
        with (
            patch("litellm.completion", side_effect=complete) as provider,
            patch(f"{tracker}.dispatch_chat", create=True) as native_fallback,
            patch("lens.automation_instructions.time") as optimizer_clock,
            patch("lens.model_failover_budget.time") as budget_clock,
        ):
            optimizer_clock.monotonic.side_effect = budget_clock.monotonic.side_effect = lambda: now
            response = self.optimize(optimization_focus="  明确统计窗口  ")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, {"instruction": "检查上一个自然日的交付情况。"})
        provider.assert_called_once()
        native_fallback.assert_not_called()
        params = provider.call_args.kwargs
        self.assertEqual(params["model"].rsplit("/", 1)[-1], "gpt-4o-mini")
        self.assertLessEqual(params["timeout"], 90)
        self.assertNotIn("reasoning_effort", params)
        self.assertFalse(params.get("tools"))
        self.assertEqual(
            json.loads(params["messages"][1]["content"]),
            {
                "assistant": {"name": self.assistant.name, "capability": "general_chat"},
                "draft": "检查昨天的交付情况",
                "optimization_focus": "明确统计窗口",
                "read_only_sources": [{"name": "Delivery tracker", "type": "jira", "item": "Milestones"}],
            },
        )
        self.assertTrue(LLMUsageScope.objects.filter(tenant=self.a).exists())
        for model_class in (AutomationTask, AutomationExecution, Run, Session):
            self.assertFalse(model_class.objects.exists())

    def test_instruction_optimization_disables_deepseek_v4_thinking_for_the_rewrite_only(self):
        model = self.configure_optimizer_model(self.a, "deepseek/deepseek-v4.1-flash-1017/bcace")
        model.provider = "agione"
        model.config = {**model.config, "api_base": "https://gateway.example.test/api"}
        model.save(update_fields=["provider", "config"])
        result = ModelResponse(
            model="deepseek/deepseek-v4.1-flash-1017/bcace",
            choices=[
                {
                    "message": {"role": "assistant", "content": "检查上一个自然日的交付情况。"},
                    "finish_reason": "stop",
                }
            ],
            usage={"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42},
        )
        with patch("litellm.completion", return_value=result) as provider:
            response = self.optimize()
        self.assertEqual(response.status_code, 200, response.data)
        provider.assert_called_once()
        params = provider.call_args.kwargs
        self.assertEqual(params["model"], "openai/deepseek/deepseek-v4.1-flash-1017/bcace")
        self.assertEqual(params["extra_body"]["thinking"], {"type": "disabled"})
        self.assertLessEqual(params["timeout"], 45)
        model.refresh_from_db()
        self.assertNotIn("thinking", model.config)

    def test_instruction_optimization_accepts_bound_skills_without_acp(self):
        self.configure_optimizer_model(self.a)
        self.assertEqual(self.assistant.runtime_id, "deep-agents")
        skill = Skill.objects.create(
            tenant=self.a, name="Test quality", definition={"instructions": "Summarize QA results."}
        )
        AssistantSkill.objects.create(assistant=self.assistant, skill=skill)
        result = ModelResponse(
            model="gpt-4o-mini",
            choices=[
                {
                    "message": {"role": "assistant", "content": "汇总上一个自然日的测试质量。"},
                    "finish_reason": "stop",
                }
            ],
            usage={"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42},
        )
        with patch("litellm.completion", return_value=result):
            response = self.optimize()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, {"instruction": "汇总上一个自然日的测试质量。"})

    def test_instruction_optimization_accepts_bound_mcp(self):
        self.configure_optimizer_model(self.a)
        mcp = MCPServer.objects.create(
            tenant=self.a, name="Bound MCP", transport=MCPServer.Transport.URL, endpoint="https://example.test/mcp"
        )
        AssistantMCP.objects.create(assistant=self.assistant, mcp=mcp)
        result = ModelResponse(
            model="gpt-4o-mini",
            choices=[
                {
                    "message": {"role": "assistant", "content": "检查上一个自然日的交付情况。"},
                    "finish_reason": "stop",
                }
            ],
            usage={"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42},
        )
        with patch("litellm.completion", return_value=result):
            response = self.optimize()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, {"instruction": "检查上一个自然日的交付情况。"})

    def test_instruction_optimization_rejects_unscoped_requests_before_provider_call(self):
        self.configure_optimizer_model(self.b)
        with patch(PROVIDER) as provider:
            response = self.optimize(assistant_uuid=self.foreign.uuid)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data["reason"], "AUTOMATION_ASSISTANT_UNAVAILABLE")
            self.assertEqual(self.optimize().data["reason"], "AUTOMATION_MODEL_UNAVAILABLE")
            for draft in ("  ", "a" * 20_001):
                self.assertEqual(self.optimize(instruction=draft).status_code, 400)
            self.assertEqual(self.optimize(optimization_focus="a" * 501).status_code, 400)
            self.client.force_authenticate(self.member)
            self.assertEqual(self.optimize().status_code, 403)
        provider.assert_not_called()

    def test_instruction_optimization_rejects_failed_or_incomplete_suggestions(self):
        self.configure_optimizer_model(self.a)
        results = [
            RuntimeError("Private provider error"),
            ({"content": " "}, {}),
            ({"content": "Partial", "finish_reason": "length"}, {}),
        ]
        with patch(PROVIDER, side_effect=results):
            for _result in results:
                response = self.optimize()
                self.assertEqual(response.status_code, 502)
                self.assertEqual(response.data, {"reason": "INSTRUCTION_OPTIMIZATION_FAILED"})

    def test_instruction_optimization_reports_provider_timeout(self):
        self.configure_optimizer_model(self.a)
        error = Timeout("Private provider timeout", model="gpt-4o-mini", llm_provider="openai")
        with patch(PROVIDER, side_effect=error):
            response = self.optimize()
        self.assertEqual(response.status_code, 504)
        self.assertEqual(response.data, {"reason": "INSTRUCTION_OPTIMIZATION_TIMEOUT"})

    def test_invalid_schedule_or_empty_group_are_rejected(self):
        response = self.client.post(ROOT, self.payload(group_uuids=[]), format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("group_uuids", response.data)
        for schedule in (
            {"frequency": "weekly", "mode": "fixed", "time_zone": "Asia/Shanghai", "time": "09:00"},
            {"frequency": "daily", "mode": "fixed", "time_zone": "Mars/Test", "time": "09:00"},
            {
                "frequency": "weekdays",
                "mode": "hourly",
                "time_zone": "Asia/Shanghai",
                "window_start": "09:00",
                "window_end": "09:00",
                "interval_hours": 2,
            },
        ):
            with self.subTest(schedule=schedule):
                response = self.client.post(ROOT, self.payload(schedule=schedule), format="json")
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn("schedule", response.data)

    def test_clock_fields_reject_minute_digits_that_the_scheduler_cannot_parse(self):
        fixed = {"frequency": "daily", "mode": "fixed", "time_zone": "UTC", "time": "09:30"}
        hourly = {
            "frequency": "daily",
            "mode": "hourly",
            "time_zone": "UTC",
            "window_start": "09:30",
            "window_end": "18:00",
            "interval_hours": 2,
        }
        for schedule, field in ((fixed, "time"), (hourly, "window_start"), (hourly, "window_end")):
            with self.subTest(field=field):
                response = self.client.post(ROOT, self.payload(schedule={**schedule, field: "09:3４"}), format="json")
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn(field, response.data["schedule"])

    def test_hourly_schedule_is_normalized_and_patch_requires_complete_schedule(self):
        schedule = {
            "frequency": "weekdays",
            "mode": "hourly",
            "time_zone": "Asia/Shanghai",
            "window_start": "22:00",
            "window_end": "05:00",
            "interval_hours": 2,
        }
        response = self.client.post(ROOT, self.payload(schedule={**schedule, "time": "10:00"}), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["schedule"], schedule)
        detail_url = f"{ROOT}{response.data['uuid']}/"
        rejected = self.client.patch(detail_url, {"schedule": {"window_end": "06:00"}}, format="json")
        self.assertEqual(rejected.status_code, 400, rejected.data)
        self.assertEqual(self.client.get(detail_url).data["schedule"], schedule)
