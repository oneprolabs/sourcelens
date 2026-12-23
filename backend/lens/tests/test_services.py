from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
import threading
from contextlib import contextmanager
from datetime import timedelta
from importlib import import_module
from pathlib import Path
from threading import Event
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from agentcore_task.adapters.django.models import TaskExecution
from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import close_old_connections, connection, transaction
from django.core.management import call_command
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature
from django.utils import timezone
from django_celery_beat.models import PeriodicTask

from core.asgi import application
from core.management.commands.register_periodic_tasks import discover_and_register
from core.periodic_registry import TASK_REGISTRY
from lens.consumers import LensNodeConsumer
from lens.datasource.routing import (
    DatasourceRoutingError,
    prepare_run_datasources,
)
from lens.datasource.services import (
    DATASOURCE_UPLOAD_CHUNK_BYTES,
    DataSourceDispatchError,
    datasource_upload_ack_key,
    datasource_upload_ready_key,
    dispatch_datasource_conversion_async,
    dispatch_datasource_sync_async,
    dispatch_datasource_upload_begin,
)
from lens.execution import execute_answer_run
from lens.lensnode_auth import issue_lensnode_token
from lens.models import (
    Assistant,
    AssistantDataSourceBinding,
    AssistantSkill,
    DataSource,
    GlobalSetting,
    LensNode,
    Message,
    MessageAttachment,
    Run,
    RunOutputFile,
    RunStep,
    ScheduledTask,
    Session,
    Skill,
)
from lens.periodic_tasks import ensure_datasource_periodic_task, register_periodic_tasks
from lens.runtime_events import (
    public_step_detail,
    sanitize_runtime_event,
    sanitize_termination_detail,
)
from lens.serializers import DataSourceSerializer, MessageSerializer, RunExecutionSerializer, RunSerializer
from lens.runtime_capabilities import SNAPSHOT_KEY, runtime_requirement
from lens.runtime_catalog import CODEX_CONNECTION
from lens.tests.runtime_fixtures import runtime_contract, runtime_node
from lens.tests.test_runtime_capabilities import runtime_labels
from lens.services import (
    AssistantNotRunnableError,
    LensNodeDispatchError,
    _build_sync_event,
    _step_sequence,
    append_lensnode_output,
    build_clarification_continuation_question,
    build_run_history,
    build_run_history_artifacts,
    cancel_run_on_lensnode,
    create_delegated_run,
    create_execution_run,
    create_run_execution_snapshot,
    dispatch_run_to_lensnode,
    finish_lensnode_run,
    max_agent_turns_for_rounds,
    rewrite_query,
    run_timeout_for_rounds,
    select_execution_lensnode,
    token_budget_for_rounds,
    validate_run_dispatch,
)
from lens.tasks import (
    CONVERSION_CHECKPOINT_KEY,
    _datasource_capacity_available,
    _datasource_capacity_slot_key,
    _format_byte_size,
    _format_duration,
    _queue_datasource_task,
    _update_upload_task_metadata,
    acquire_datasource_lock,
    cleanup_abandoned_upload_tasks,
    cleanup_stale_datasource_sync_tasks,
    complete_datasource_conversion_task,
    complete_datasource_sync_task,
    complete_datasource_upload_task,
    confirm_orphaned_datasource_conversion,
    conversion_checkpoint_from_metadata,
    datasource_conversion_task,
    datasource_lock,
    datasource_upload_task,
    describe_datasource_conversion_recovery,
    dispatch_pending_uploads,
    lensnode_health_task,
    reconcile_orphaned_datasource_conversions,
    register_datasource_conversion_task,
    register_datasource_sync_task,
    register_datasource_upload_task,
    release_datasource_lock,
    resume_datasource_conversion,
    source_sync_task,
)

User = get_user_model()

TEST_CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    },
}

TEST_CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    },
}


@override_settings(CACHES=TEST_CACHES, CHANNEL_LAYERS=TEST_CHANNEL_LAYERS)
class LensServiceTests(TransactionTestCase):
    def test_queued_answer_expired_before_dispatch_is_failed(self):
        from lens.execution import execute_answer_run

        run = create_execution_run(session=self.session, question="Question", enqueue=False)
        Run.objects.filter(pk=run.pk).update(created_at=timezone.now() - timedelta(minutes=11))
        with patch("lens.execution._build_execution_graph") as graph:
            execute_answer_run(run)
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.error, "LENSNODE_QUEUE_TIMEOUT")
        self.assertIsNotNone(run.finished_at)
        self.assertEqual(run.execution.status, "failed")
        graph.assert_not_called()

    def test_queue_sweeper_expires_only_never_started_runs(self):
        from lens.protected_run_delivery import expire_stale_queued_runs

        old = create_execution_run(session=self.session, question="Old", enqueue=False)
        resumed = create_execution_run(session=self.session, question="Resumed", enqueue=False)
        Run.objects.filter(pk__in=[old.pk, resumed.pk]).update(created_at=timezone.now() - timedelta(minutes=11))
        Run.objects.filter(pk=resumed.pk).update(started_at=timezone.now() - timedelta(minutes=5))
        expire_stale_queued_runs()
        old.refresh_from_db()
        resumed.refresh_from_db()
        self.assertEqual(old.status, Run.Status.FAILED)
        self.assertEqual(resumed.status, Run.Status.QUEUED)

    @patch("lens.services.nodes_available_to_tenant")
    @patch("lens.services._publish_lensnode_message")
    def test_run_storage_scope_is_pinned_across_resume(self, publish, available_nodes):
        """Only capable nodes receive the authoritative tenant namespace."""

        from accounts.models import Tenant

        tenant = Tenant.objects.create(name="Storage tenant", slug="storage-tenant")
        self.session.tenant = tenant
        self.session.save(update_fields=["tenant"])
        self.lensnode.labels = {
            **runtime_labels("fixture-r1", runtime_id="deep-agents", task="knowledge_qa"),
            "tenant_storage_v1": True,
        }
        self.lensnode.save(update_fields=["labels"])
        available_nodes.side_effect = lambda tenant_id, queryset=None: (
            queryset if queryset is not None else LensNode.objects.all()
        )

        scoped = create_execution_run(session=self.session, question="Analyze", enqueue=False)
        dispatch_run_to_lensnode(scoped, "Analyze")
        self.assertEqual(publish.call_args.args[2]["payload"]["tenant_uuid"], str(tenant.uuid))
        scoped.execution.refresh_from_db()
        self.assertIs(scoped.execution.runtime_snapshot["tenant_storage_v1"], True)
        dispatch_run_to_lensnode(scoped, "Analyze", resume=True)
        self.assertEqual(publish.call_args.args[2]["payload"]["tenant_uuid"], str(tenant.uuid))

        legacy = create_execution_run(session=self.session, question="Continue", enqueue=False)
        dispatch_run_to_lensnode(legacy, "Continue", resume=True)
        self.assertNotIn("tenant_uuid", publish.call_args.args[2]["payload"])
        legacy.execution.refresh_from_db()
        self.assertIs(legacy.execution.runtime_snapshot["tenant_storage_v1"], False)

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_independent_execution_budgets_are_frozen_in_both_modes(self, get_channel_layer, mock_async_to_sync):
        """Administrator budgets survive assistant edits and do not depend on reasoning."""

        for enabled in (False, True):
            self.assistant.settings = {"execution_budget": {"max_tokens": 200000, "max_agent_turns": 40}}
            self.assistant.save(update_fields=["settings"])
            run = create_execution_run(session=self.session, question="Analyze", deep_thinking=enabled, enqueue=False)
            self.assistant.settings = {}
            self.assistant.save(update_fields=["settings"])
            dispatch_run_to_lensnode(run, "Analyze")
            payload = mock_async_to_sync.return_value.call_args.args[1]["payload"]
            self.assertEqual(payload["token_budget"]["max_tokens"], 200000)
            self.assertEqual(payload["max_agent_turns"], 40)
            self.assertEqual(RunExecutionSerializer(run.execution).data["max_agent_turns"], 40)

    def test_thinking_default_override_and_continuation(self):
        """Assistant edits cannot change the chosen mode of existing or continued work."""
        self.assistant.deep_thinking = True
        self.assistant.save(update_fields=["deep_thinking"])
        parent = create_execution_run(session=self.session, question="Analyze", enqueue=False)
        self.assertIs(parent.execution.runtime_snapshot["deep_thinking"], True)
        self.assistant.deep_thinking = False
        self.assistant.save(update_fields=["deep_thinking"])
        for source in ({"parent_run": parent}, {"retry_of_run": parent}):
            continued = create_execution_run(session=self.session, question="Continue", enqueue=False, **source)
            self.assertIs(continued.execution.runtime_snapshot["deep_thinking"], True)
        override = create_execution_run(
            session=self.session,
            question="Retry normally",
            retry_of_run=parent,
            deep_thinking=False,
            enqueue=False,
        )
        self.assertIs(override.execution.runtime_snapshot["deep_thinking"], False)

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_legacy_execution_snapshot_keeps_frozen_limits(self, get_channel_layer, mock_async_to_sync):
        """Resuming work started before this change keeps its execution contract."""
        run = create_execution_run(session=self.session, question="Analyze", enqueue=False)
        execution = run.execution
        execution.runtime_snapshot.pop("deep_thinking")
        execution.runtime_snapshot.pop("tool_budget")
        execution.agent_rounds = "deep"
        execution.token_budget_profile = "deep"
        execution.token_budget_max_tokens = 500000
        execution.token_budget_final_reserve_tokens = 75000
        execution.save()
        dispatch_run_to_lensnode(run, "Analyze")
        payload = mock_async_to_sync.return_value.call_args.args[1]["payload"]
        self.assertNotIn("deep_thinking", payload)
        self.assertEqual(payload["max_agent_turns"], 50)
        self.assertEqual(payload["token_budget"]["max_tokens"], 500000)

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_deep_thinking_is_frozen_without_tier_limits(self, get_channel_layer, mock_async_to_sync):
        """Explicit mode overrides legacy tiers and remains frozen for dispatch."""
        from lens.serializers import RunCreateSerializer

        for enabled, rounds in ((False, "max"), (True, "flash")):
            with self.subTest(deep_thinking=enabled, rounds=rounds):
                serializer = RunCreateSerializer(
                    data={
                        "question": "Analyze the evidence",
                        "deep_thinking": enabled,
                        "agent_rounds": rounds,
                        "enqueue": False,
                    },
                    context={"session": self.session},
                )
                self.assertTrue(serializer.is_valid(), serializer.errors)
                run = serializer.save()
                self.assertIs(run.execution.runtime_snapshot["deep_thinking"], enabled)
                self.assertEqual(run.execution.token_budget_max_tokens, 0)
                self.assertEqual(run.execution.token_budget_final_reserve_tokens, 0)
                create_run_execution_snapshot(run, agent_runtime=runtime_contract(run), deep_thinking=not enabled)
                dispatch_run_to_lensnode(run, "Analyze the evidence")
                payload = mock_async_to_sync.return_value.call_args.args[1]["payload"]
                self.assertIs(payload["deep_thinking"], enabled)
                self.assertEqual(payload["max_agent_turns"], 0)
                self.assertEqual(payload["token_budget"]["max_tokens"], 0)
                self.assertEqual(payload["tool_budget"], {"max_calls": 0})
                self.assertEqual(payload["run_timeout_s"], 3600)

    def setUp(self):
        self.user = User.objects.create_user(
            username="lens-user",
            email="lens-user@example.com",
            password="pass12345",
        )
        self.lensnode = runtime_node(
            name="Local LensNode",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            workspace_path="/workspace",
            available_dirs=[{"path": "/workspace/repo"}],
            tasks=[
                {
                    "name": "knowledge_qa",
                    "description": "Answer code questions",
                }
            ],
        )
        self.assistant = Assistant.objects.create(
            name="Code Advisor",
            slug="code-advisor",
            lensnode=self.lensnode,
            selected_task="knowledge_qa",
            selected_dirs=[{"path": "/workspace/repo"}],
            visibility=Assistant.Visibility.PUBLIC,
        )
        self.datasource = DataSource.objects.create(
            name="Repo Cache",
            source_type="git",
            lensnode=self.lensnode,
            config={"repo_url": "https://example.com/repo.git"},
            sync_policy={"interval_seconds": 3600},
            target_path="/workspace/repo-cache",
        )
        self.session = Session.objects.create(
            assistant=self.assistant,
            user=self.user,
            title="",
        )

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_legacy_rounds_do_not_limit_new_runs(
        self, get_channel_layer, mock_async_to_sync
    ):
        """Legacy clients can send tiers without restoring their retired limits."""
        from lens.serializers import RunCreateSerializer

        self.assistant.agent_rounds = "flash"
        self.assistant.save(update_fields=["agent_rounds"])
        for rounds in Assistant.AgentRounds.values:
            with self.subTest(rounds=rounds):
                self.assistant.deep_thinking = rounds not in {"deep", "max"}
                self.assistant.save(update_fields=["deep_thinking"])
                serializer = RunCreateSerializer(
                    data={
                        "question": "Analyze this request",
                        "agent_rounds": rounds,
                        "enqueue": False,
                    },
                    context={"session": self.session},
                )
                self.assertTrue(serializer.is_valid(), serializer.errors)
                run = serializer.save()
                budget = {"profile": "unlimited", "max_tokens": 0, "final_reserve_tokens": 0}
                self.assertEqual(run.execution.agent_rounds, rounds)
                self.assertIs(run.execution.runtime_snapshot["deep_thinking"], rounds in {"deep", "max"})
                self.assertEqual(
                    run.execution.token_budget_max_tokens,
                    budget["max_tokens"],
                )
                self.assistant.refresh_from_db()
                self.assertEqual(self.assistant.agent_rounds, "flash")
                create_run_execution_snapshot(run, agent_runtime=runtime_contract(run), agent_rounds="balanced")
                run.execution.refresh_from_db()
                self.assertEqual(run.execution.agent_rounds, rounds)
                dispatch_run_to_lensnode(run, "Analyze this request")
                payload = mock_async_to_sync.return_value.call_args.args[1][
                    "payload"
                ]
                self.assertEqual(payload["agent_rounds"], rounds)
                self.assertEqual(
                    payload["max_agent_turns"],
                    0,
                )
                self.assertEqual(payload["token_budget"], budget)

        default_run = create_execution_run(
            session=self.session, question="Another question", enqueue=False
        )
        self.assertEqual(default_run.execution.agent_rounds, "flash")

    @patch(
        "lens.services.async_to_sync",
        side_effect=ConnectionError("Connection closed by server"),
    )
    @patch("lens.services.get_channel_layer")
    def test_dispatch_run_maps_channel_layer_failure(
        self, get_channel_layer, _async_to_sync
    ):
        """A channel-layer loss becomes a dispatch error, not a raw crash."""

        run = create_execution_run(
            session=self.session, question="Probe", enqueue=False
        )
        create_run_execution_snapshot(run, agent_runtime=runtime_contract(run), agent_rounds="balanced")

        with self.assertRaises(LensNodeDispatchError) as ctx:
            dispatch_run_to_lensnode(run, "Probe")

        self.assertEqual(
            str(ctx.exception), "LENS_CHANNEL_LAYER_UNAVAILABLE"
        )

    @patch(
        "lens.services.async_to_sync",
        side_effect=ConnectionError("Connection closed by server"),
    )
    @patch("lens.services.get_channel_layer")
    def test_cancel_run_swallows_channel_layer_failure(
        self, get_channel_layer, _async_to_sync
    ):
        """Cancel is fire-and-forget and must not raise on channel loss."""

        run = create_execution_run(
            session=self.session, question="Probe", enqueue=False
        )

        self.assertIsNone(cancel_run_on_lensnode(run))

    def test_request_rounds_reject_invalid_choices(self):
        """Reject invalid tiers before creating a Run."""
        from lens.serializers import RunCreateSerializer

        for rounds in ("", None, "unknown", "MAX", 100):
            with self.subTest(rounds=rounds):
                serializer = RunCreateSerializer(
                    data={"question": "Check status", "agent_rounds": rounds},
                    context={"session": self.session},
                )
                self.assertFalse(serializer.is_valid())
                self.assertIn("agent_rounds", serializer.errors)
        self.assertFalse(Run.objects.exists())

    def test_run_timeout_is_independent_of_execution_strategy(self):
        for agent_rounds in ("flash", "fast", "balanced", "deep", "max"):
            with self.subTest(agent_rounds=agent_rounds):
                self.assertEqual(
                    run_timeout_for_rounds(agent_rounds),
                    3600,
                )

    def test_max_agent_turns_follow_execution_strategy(self):
        expected = {
            "flash": 5,
            "fast": 13,
            "balanced": 26,
            "deep": 50,
            "max": 100,
        }

        for agent_rounds, max_turns in expected.items():
            with self.subTest(agent_rounds=agent_rounds):
                self.assertEqual(
                    max_agent_turns_for_rounds(agent_rounds),
                    max_turns,
                )

    def test_max_agent_turns_falls_back_to_balanced(self):
        self.assertEqual(max_agent_turns_for_rounds("unknown"), 26)
        self.assertEqual(max_agent_turns_for_rounds(None), 26)

    def test_token_budget_follows_execution_strategy(self):
        expected = {
            "flash": ("standard", 200000, 40000),
            "fast": ("standard", 200000, 40000),
            "balanced": ("standard", 200000, 40000),
            "deep": ("deep", 500000, 75000),
            "max": ("unlimited", 0, 0),
        }

        for agent_rounds, budget_values in expected.items():
            with self.subTest(agent_rounds=agent_rounds):
                budget = token_budget_for_rounds(agent_rounds)
                self.assertEqual(
                    (
                        budget["profile"],
                        budget["max_tokens"],
                        budget["final_reserve_tokens"],
                    ),
                    budget_values,
                )

    def test_unbound_assistant_uses_least_loaded_compatible_lensnode(self):
        busy_run = create_execution_run(
            session=self.session,
            question="Busy work",
            enqueue=False,
        )
        unbound = Assistant.objects.create(
            name="Scheduled Assistant",
            slug="scheduled-assistant",
            lensnode=None,
            selected_task="knowledge_qa",
        )
        idle = runtime_node(
            name="Idle LensNode",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            tasks=[{"name": "knowledge_qa"}],
        )

        selected = select_execution_lensnode(
                unbound, agent_runtime=runtime_requirement(
                    unbound.capability, runtime_id=unbound.runtime_id, profile="interactive",
                ),
            )

        self.assertEqual(selected, idle)
        self.assertEqual(busy_run.lensnode, self.lensnode)

    def test_bound_datasource_pins_execution_to_its_lensnode(self):
        """An auto-scheduled Assistant runs where its datasource lives."""

        other = runtime_node(
            name="Datasource LensNode",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            workspace_path="/workspace",
            tasks=[{"name": "knowledge_qa"}],
        )
        datasource = DataSource.objects.create(
            name="Team Uploads",
            source_type=DataSource.SourceType.UPLOAD,
            lensnode=other,
            target_path="/workspace/datasources/team-uploads",
        )
        unbound = Assistant.objects.create(
            name="Bound Assistant",
            slug="bound-assistant",
            lensnode=None,
            selected_task="knowledge_qa",
        )
        AssistantDataSourceBinding.objects.create(
            assistant=unbound,
            datasource=datasource,
            mount_name="ds_team_uploads",
        )

        selected = select_execution_lensnode(
                unbound, agent_runtime=runtime_requirement(
                    unbound.capability, runtime_id=unbound.runtime_id, profile="interactive",
                ),
            )

        self.assertEqual(selected, other)

    def test_bound_datasource_without_host_blocks_scheduling(self):
        """A datasource that has no host cannot place an automatic Run."""

        datasource = DataSource.objects.create(
            name="Unsynced Datasource",
            source_type=DataSource.SourceType.GIT,
            lensnode=None,
            target_path="/workspace/unsynced",
        )
        unbound = Assistant.objects.create(
            name="Hostless Assistant",
            slug="hostless-assistant",
            lensnode=None,
            selected_task="knowledge_qa",
        )
        AssistantDataSourceBinding.objects.create(
            assistant=unbound,
            datasource=datasource,
            mount_name="ds_unsynced",
        )

        with self.assertRaises(LensNodeDispatchError):
            select_execution_lensnode(
                unbound, agent_runtime=runtime_requirement(
                    unbound.capability, runtime_id=unbound.runtime_id, profile="interactive",
                ),
            )

    def test_delegated_run_uses_selected_assistant_lensnode(self):
        self.session.routing_mode = Session.RoutingMode.SMART
        self.session.save(update_fields=["routing_mode"])
        child_node = runtime_node(
            name="Remote LensNode",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            tasks=[{"name": "knowledge_qa"}],
        )
        child = Assistant.objects.create(
            name="Remote Assistant",
            slug="remote-assistant",
            lensnode=child_node,
            selected_task="knowledge_qa",
            visibility=Assistant.Visibility.PUBLIC,
        )
        self.session.allowed_assistant_uuids = [str(child.uuid)]
        self.session.save(update_fields=["allowed_assistant_uuids"])
        parent = create_execution_run(
            session=self.session,
            question="Investigate incident",
            enqueue=False,
        )
        parent.status = Run.Status.RUNNING
        parent.save(update_fields=["status"])
        snapshot = dict(parent.execution.runtime_snapshot)
        snapshot["subagents"] = [{"uuid": str(child.uuid)}]
        parent.execution.runtime_snapshot = snapshot
        parent.execution.save(update_fields=["runtime_snapshot"])

        delegated = create_delegated_run(
            parent,
            child.uuid,
            "Query production error rate",
            delegation_key="call-remote",
        )

        self.assertEqual(delegated.parent_run, parent)
        self.assertEqual(delegated.session.assistant, child)
        self.assertEqual(delegated.lensnode, child_node)

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_delegated_code_assistant_keeps_its_acp_runtime(self, get_channel_layer, mock_async_to_sync):
        """Smart collaboration must dispatch an ACP-enabled child as ACP."""
        from lens.models import AssistantAccess

        self.session.routing_mode = Session.RoutingMode.SMART
        self.session.save(update_fields=["routing_mode"])
        child_node = runtime_node(
            name="ACP child node", status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            tasks=[{"name": "code_analysis"}], labels=runtime_labels("fixture-r1", task="code_analysis"),
        )
        child = Assistant.objects.create(
            name="ACP child", slug="acp-child", lensnode=child_node,
            capability=Assistant.Capability.CODE_ANALYSIS,
            visibility=Assistant.Visibility.PRIVATE, runtime_connection_id=CODEX_CONNECTION, agent_model_ref=uuid4(),
        )
        AssistantAccess.objects.create(assistant=child, user=self.user)
        self.session.allowed_assistant_uuids = [str(child.uuid)]
        self.session.save(update_fields=["allowed_assistant_uuids"])
        parent = create_execution_run(session=self.session, question="Coordinate", enqueue=False)
        parent.status = Run.Status.RUNNING
        parent.save(update_fields=["status"])
        snapshot = dict(parent.execution.runtime_snapshot)
        snapshot["subagents"] = [{"uuid": str(child.uuid)}]
        parent.execution.runtime_snapshot = snapshot
        parent.execution.save(update_fields=["runtime_snapshot"])

        child_node.labels = {}
        child_node.save(update_fields=["labels"])
        with self.assertRaisesMessage(LensNodeDispatchError, "RUNTIME_UNAVAILABLE"):
            create_delegated_run(parent, child.uuid, "Analyze", delegation_key="acp-unavailable")
        child_node.labels = runtime_labels("fixture-r1", task="code_analysis")
        child_node.save(update_fields=["labels"])
        delegated = create_delegated_run(parent, child.uuid, "Analyze", delegation_key="acp-child")

        self.assertEqual(delegated.lensnode, child_node)
        self.assertEqual(delegated.execution.runtime_snapshot[SNAPSHOT_KEY]["runtime_id"], "codex")
        dispatch_run_to_lensnode(delegated, "Analyze")
        payload = mock_async_to_sync.return_value.call_args.args[1]["payload"]
        self.assertEqual(payload[SNAPSHOT_KEY]["runtime_id"], "codex")
        self.assertEqual(payload["parent_run_uuid"], str(parent.uuid))

    @patch("lens.services._publish_lensnode_message")
    def test_acp_dispatch_uses_tenant_default_model(self, publish):
        """ACP runs fall back to the tenant default model when none is explicit."""
        from accounts.models import Tenant
        from agentcore_metering.adapters.django.models import LLMConfig
        from lens.models import LLMConfigScope

        tenant = Tenant.objects.create(name="ACP model", slug="acp-model")
        self.session.tenant = tenant
        self.session.save(update_fields=["tenant"])
        self.lensnode.tasks = [{"name": "code_analysis"}]
        self.lensnode.labels = runtime_labels("fixture-r1", task="code_analysis")
        self.lensnode.save(update_fields=["tasks", "labels"])
        self.assistant.tenant = tenant
        self.assistant.visibility = Assistant.Visibility.PUBLIC
        self.assistant.capability = Assistant.Capability.CODE_ANALYSIS
        self.assistant.runtime_connection_id = CODEX_CONNECTION
        self.assistant.save(update_fields=["tenant", "visibility", "capability", "runtime_connection"])
        model = LLMConfig.objects.create(
            scope=LLMConfig.Scope.GLOBAL, provider="openai", config={"model": "chat"},
        )
        LLMConfigScope.objects.create(config=model, tenant=tenant)
        run = create_execution_run(session=self.session, question="Analyze", enqueue=False)

        self.assertEqual(run.execution.runtime_snapshot["model_refs"]["agent"], str(model.uuid))
        dispatch_run_to_lensnode(run, "Analyze")
        payload = publish.call_args.args[2]["payload"]
        self.assertEqual(payload[SNAPSHOT_KEY]["runtime_id"], "codex")
        self.assertEqual(payload["agent_model_ref"], str(model.uuid))

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_acp_general_chat_keeps_bound_mcp(self, get_channel_layer, mock_async_to_sync):
        """ACP dispatch retains authorized MCP servers for every assistant."""
        from lens.models import AssistantAccess, AssistantMCP, MCPServer

        self.lensnode.tasks = [{"name": "general_chat"}]
        self.lensnode.labels = runtime_labels("fixture-r1")
        self.lensnode.save(update_fields=["tasks", "labels"])
        self.assistant.visibility = Assistant.Visibility.PRIVATE
        self.assistant.capability = Assistant.Capability.GENERAL_CHAT
        self.assistant.runtime_connection_id = CODEX_CONNECTION
        self.assistant.agent_model_ref = uuid4()
        self.assistant.save(update_fields=["visibility", "capability", "runtime_connection", "agent_model_ref"])
        AssistantAccess.objects.create(assistant=self.assistant, user=self.user)
        mcp = MCPServer.objects.create(
            name="bound", transport=MCPServer.Transport.URL, endpoint="https://mcp.example.test/rpc",
        )
        AssistantMCP.objects.create(assistant=self.assistant, mcp=mcp)
        run = create_execution_run(session=self.session, question="Summarize", enqueue=False)

        dispatch_run_to_lensnode(run, "Summarize")
        payload = mock_async_to_sync.return_value.call_args.args[1]["payload"]
        self.assertEqual(payload[SNAPSHOT_KEY]["runtime_id"], "codex")
        self.assertEqual(payload["loaded_mcps"][0]["mcp_name"], "bound")

    def test_delegated_attempts_share_one_logical_retry_chain(self):
        self.session.routing_mode = Session.RoutingMode.SMART
        self.session.save(update_fields=["routing_mode"])
        child = Assistant.objects.create(
            name="Retry Assistant",
            slug="retry-assistant",
            lensnode=self.lensnode,
            selected_task="knowledge_qa",
            visibility=Assistant.Visibility.PUBLIC,
        )
        self.session.allowed_assistant_uuids = [str(child.uuid)]
        self.session.save(update_fields=["allowed_assistant_uuids"])
        parent = create_execution_run(
            session=self.session,
            question="Coordinate this request",
            enqueue=False,
        )
        parent.status = Run.Status.RUNNING
        parent.save(update_fields=["status"])
        snapshot = dict(parent.execution.runtime_snapshot)
        snapshot["subagents"] = [{"uuid": str(child.uuid)}]
        parent.execution.runtime_snapshot = snapshot
        parent.execution.save(update_fields=["runtime_snapshot"])

        first = create_delegated_run(
            parent,
            child.uuid,
            "Prepare the presentation",
            delegation_key="call-1",
            delegation_group_key="explicit-assistant",
        )
        first.status = Run.Status.FAILED
        first.save(update_fields=["status"])
        second = create_delegated_run(
            parent,
            child.uuid,
            "Finish and attach the presentation",
            delegation_key="call-2",
            delegation_group_key="explicit-assistant",
        )
        replay = create_delegated_run(
            parent,
            child.uuid,
            "Finish and attach the presentation",
            delegation_key="call-2",
            delegation_group_key="explicit-assistant",
        )
        separate = create_delegated_run(
            parent,
            child.uuid,
            "Check a separate data source",
            delegation_key="call-3",
            delegation_group_key="independent-task",
        )

        self.assertEqual(second.parent_run, parent)
        self.assertEqual(second.retry_of_run, first)
        self.assertEqual(second.session, first.session)
        self.assertEqual(replay, second)
        self.assertIsNone(separate.retry_of_run)
        self.assertNotEqual(separate.session, first.session)

    def test_terminal_parent_folds_delegated_children_into_parent_run(self):
        """Delegated Runs fold into the parent and drop their Sessions."""

        self.session.routing_mode = Session.RoutingMode.SMART
        self.session.save(update_fields=["routing_mode"])
        child = Assistant.objects.create(
            name="Reaped Child",
            slug="reaped-child",
            lensnode=self.lensnode,
            selected_task="knowledge_qa",
            visibility=Assistant.Visibility.PUBLIC,
        )
        self.session.allowed_assistant_uuids = [str(child.uuid)]
        self.session.save(update_fields=["allowed_assistant_uuids"])
        parent = create_execution_run(
            session=self.session,
            question="Coordinate the work",
            enqueue=False,
        )
        parent.status = Run.Status.RUNNING
        parent.save(update_fields=["status"])
        snapshot = dict(parent.execution.runtime_snapshot)
        snapshot["subagents"] = [{"uuid": str(child.uuid)}]
        parent.execution.runtime_snapshot = snapshot
        parent.execution.save(update_fields=["runtime_snapshot"])

        delegated = create_delegated_run(
            parent,
            child.uuid,
            "Do the delegated work",
            delegation_key="call-reap",
        )
        delegated.status = Run.Status.DONE
        delegated.save(update_fields=["status"])
        delegated.output_message.content = "Delegated answer"
        delegated.output_message.save(update_fields=["content"])
        child_session_id = delegated.session_id

        finish_lensnode_run(
            parent.uuid,
            Run.Status.DONE,
            final_content="Final answer",
        )

        self.assertFalse(
            Session.objects.filter(pk=child_session_id).exists()
        )
        self.assertFalse(Run.objects.filter(pk=delegated.pk).exists())
        parent = Run.objects.get(pk=parent.pk)
        results = parent.execution.runtime_snapshot.get("delegated_results")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["assistant_uuid"], str(child.uuid))
        self.assertEqual(results[0]["assistant_name"], "Reaped Child")
        self.assertEqual(results[0]["answer"], "Delegated answer")
        self.assertEqual(results[0]["status"], Run.Status.DONE)

    def test_finish_lensnode_run_returns_none_for_missing_run(self):
        """A redelivered terminal frame for a reaped Run must not raise."""

        self.assertIsNone(
            finish_lensnode_run(str(uuid4()), Run.Status.DONE)
        )

    def test_finish_lensnode_run_names_empty_datasource(self):
        """A datasource target failure names the bound datasource."""

        datasource = DataSource.objects.create(
            name="ray.sun",
            source_type=DataSource.SourceType.UPLOAD,
            plugin_key="file_upload",
        )
        run = create_execution_run(
            session=self.session,
            question="How was revenue last year?",
            enqueue=False,
        )

        finish_lensnode_run(
            run.uuid,
            Run.Status.FAILED,
            error=f"DATASOURCE_TARGET_UNAVAILABLE:{datasource.uuid}",
            outcome=Run.Outcome.BLOCKED,
        )

        run.refresh_from_db()
        self.assertEqual(run.error, "DATASOURCE_UNAVAILABLE:ray.sun")

    def _bind_datasource(self, *, name, required):
        datasource = DataSource.objects.create(
            name=name,
            source_type=DataSource.SourceType.UPLOAD,
            lensnode=self.lensnode,
        )
        AssistantDataSourceBinding.objects.create(
            assistant=self.assistant,
            datasource=datasource,
            mount_name="uploads",
            required=required,
        )
        return create_execution_run(
            session=self.session,
            question="How was revenue last year?",
            enqueue=False,
        )

    def test_prepare_run_blocks_required_empty_datasource(self):
        """A required datasource with no files fails with a named error."""

        run = self._bind_datasource(name="ray.sun", required=True)

        with patch(
            "lens.datasource.services.check_datasource_path",
            return_value={"exists": True, "is_empty": True},
        ):
            with self.assertRaises(DatasourceRoutingError) as caught:
                prepare_run_datasources(run)

        self.assertEqual(
            str(caught.exception),
            "DATASOURCE_UNAVAILABLE:ray.sun",
        )

    def test_prepare_run_skips_empty_source_when_another_is_usable(self):
        """One empty datasource does not block a run with a usable one."""

        empty = DataSource.objects.create(
            name="Empty Source",
            source_type=DataSource.SourceType.UPLOAD,
            lensnode=self.lensnode,
        )
        ready = DataSource.objects.create(
            name="Ready Source",
            source_type=DataSource.SourceType.UPLOAD,
            lensnode=self.lensnode,
        )
        AssistantDataSourceBinding.objects.create(
            assistant=self.assistant,
            datasource=empty,
            mount_name="empty",
            required=True,
        )
        AssistantDataSourceBinding.objects.create(
            assistant=self.assistant,
            datasource=ready,
            mount_name="ready",
            required=True,
        )
        run = create_execution_run(
            session=self.session,
            question="How was revenue last year?",
            enqueue=False,
        )
        def check_path(lensnode, target_path, source_type, config=None, *, datasource):
            self.assertIn(str(datasource.uuid), target_path)
            return {
                "exists": True,
                "is_empty": datasource.uuid == empty.uuid,
            }

        with patch(
            "lens.datasource.services.check_datasource_path",
            side_effect=check_path,
        ):
            prepared = prepare_run_datasources(run)

        self.assertTrue(prepared)
        run.execution.refresh_from_db()
        snapshots = run.execution.runtime_snapshot.get("datasource_snapshots")
        self.assertEqual(
            [snapshot["datasource_name"] for snapshot in snapshots],
            ["Ready Source"],
        )

    def test_prepare_run_skips_optional_empty_datasource(self):
        """An optional datasource with no files is dropped, not fatal."""

        run = self._bind_datasource(name="ray.sun", required=False)

        with patch(
            "lens.datasource.services.check_datasource_path",
            return_value={"exists": True, "is_empty": True},
        ):
            prepared = prepare_run_datasources(run)

        self.assertTrue(prepared)
        run.execution.refresh_from_db()
        self.assertEqual(
            run.execution.runtime_snapshot.get("datasource_snapshots"),
            [],
        )

    def test_prepare_run_restores_optional_datasource_when_available(self):
        """A skipped optional datasource returns once it has files again."""

        run = self._bind_datasource(name="ray.sun", required=False)

        with patch(
            "lens.datasource.services.check_datasource_path",
            return_value={"exists": True, "is_empty": True},
        ):
            prepare_run_datasources(run)
        run.execution.refresh_from_db()
        self.assertEqual(
            run.execution.runtime_snapshot.get("datasource_snapshots"),
            [],
        )

        with patch(
            "lens.datasource.services.check_datasource_path",
            return_value={"exists": True, "is_empty": False},
        ):
            prepare_run_datasources(run)
        run.execution.refresh_from_db()
        self.assertEqual(
            len(run.execution.runtime_snapshot.get("datasource_snapshots")),
            1,
        )

    def test_prepare_run_keeps_required_datasource_with_files(self):
        """A required datasource with files is left in the run snapshot."""

        run = self._bind_datasource(name="ray.sun", required=True)

        with patch(
            "lens.datasource.services.check_datasource_path",
            return_value={"exists": True, "is_empty": False},
        ):
            prepared = prepare_run_datasources(run)

        self.assertTrue(prepared)

    def test_reap_sweeps_leftover_delegated_sessions(self):
        """A child that outlived its parent is reaped by the sweep."""

        from lens.tasks import _reap_terminal_delegated_sessions

        self.session.routing_mode = Session.RoutingMode.SMART
        self.session.save(update_fields=["routing_mode"])
        child = Assistant.objects.create(
            name="Leftover Child",
            slug="leftover-child",
            lensnode=self.lensnode,
            selected_task="knowledge_qa",
            visibility=Assistant.Visibility.PUBLIC,
        )
        self.session.allowed_assistant_uuids = [str(child.uuid)]
        self.session.save(update_fields=["allowed_assistant_uuids"])
        parent = create_execution_run(
            session=self.session,
            question="Coordinate the work",
            enqueue=False,
        )
        parent.status = Run.Status.RUNNING
        parent.save(update_fields=["status"])
        snapshot = dict(parent.execution.runtime_snapshot)
        snapshot["subagents"] = [{"uuid": str(child.uuid)}]
        parent.execution.runtime_snapshot = snapshot
        parent.execution.save(update_fields=["runtime_snapshot"])

        delegated = create_delegated_run(
            parent,
            child.uuid,
            "Leftover work",
            delegation_key="call-leftover",
        )
        child_session_id = delegated.session_id
        parent.status = Run.Status.DONE
        parent.finished_at = timezone.now() - timedelta(hours=2)
        parent.save(update_fields=["status", "finished_at"])
        delegated.status = Run.Status.CANCELLED
        delegated.finished_at = timezone.now() - timedelta(hours=2)
        delegated.save(update_fields=["status", "finished_at"])

        reaped = _reap_terminal_delegated_sessions()

        self.assertEqual(reaped, 1)
        self.assertFalse(
            Session.objects.filter(pk=child_session_id).exists()
        )

    def test_parent_sync_event_aggregates_named_child_progress(self):
        self.session.routing_mode = Session.RoutingMode.SMART
        self.session.save(update_fields=["routing_mode"])
        child = Assistant.objects.create(
            name="Remote Assistant",
            slug="remote-progress-assistant",
            lensnode=self.lensnode,
            selected_task="knowledge_qa",
            visibility=Assistant.Visibility.PUBLIC,
        )
        self.session.allowed_assistant_uuids = [str(child.uuid)]
        self.session.save(update_fields=["allowed_assistant_uuids"])
        parent = create_execution_run(
            session=self.session,
            question="Investigate incident",
            enqueue=False,
        )
        parent.status = Run.Status.RUNNING
        parent.save(update_fields=["status"])
        snapshot = dict(parent.execution.runtime_snapshot)
        snapshot["subagents"] = [{"uuid": str(child.uuid)}]
        parent.execution.runtime_snapshot = snapshot
        parent.execution.save(update_fields=["runtime_snapshot"])
        delegated = create_delegated_run(
            parent,
            child.uuid,
            "Inspect logs",
            delegation_key="call-progress",
        )
        RunStep.objects.create(
            run=delegated,
            step_type=RunStep.StepType.GENERAL_CHAT,
            status=RunStep.Status.RUNNING,
            sequence=3,
            detail={
                "events": [
                    {
                        "agent_event": "tool.search.invoke",
                        "activity": "running",
                    }
                ]
            },
        )

        event = _build_sync_event(parent)

        delegated_step = next(
            step for step in event["steps"] if step.get("assistant_name")
        )
        self.assertEqual(
            delegated_step["assistant_name"],
            "Remote Assistant",
        )
        self.assertEqual(
            delegated_step["delegated_task"],
            "Inspect logs",
        )
        self.assertEqual(
            delegated_step["detail"]["events"][0]["assistant_name"],
            "Remote Assistant",
        )
        self.assertEqual(
            delegated_step["detail"]["events"][0]["delegated_task"],
            "Inspect logs",
        )
        thinking = MessageSerializer(parent.output_message).data["thinking"]
        delegated_activity = next(
            item
            for item in thinking["steps"]
            if item.get("assistant_name") == "Remote Assistant"
        )
        self.assertEqual(
            delegated_activity["delegated_task"],
            "Inspect logs",
        )

    def test_terminal_child_notifies_parent_lensnode(self):
        parent = create_execution_run(
            session=self.session,
            question="Coordinate",
            enqueue=False,
        )
        child = create_execution_run(
            session=self.session,
            question="Delegated work",
            parent_run=parent,
            enqueue=False,
        )
        child.output_message.content = "Delegated findings"
        child.output_message.save(update_fields=["content"])
        child.status = Run.Status.DONE
        child.save(update_fields=["status"])

        payload = LensNodeConsumer._delegation_done_payload(child.pk)

        self.assertEqual(payload["type"], "delegation_done")
        self.assertEqual(payload["run_uuid"], str(child.uuid))
        self.assertEqual(payload["answer"], "Delegated findings")
        self.assertEqual(payload["lensnode_uuid"], str(self.lensnode.uuid))

    def test_smart_run_rechecks_live_assistant_access(self):
        self.assistant.visibility = Assistant.Visibility.PRIVATE
        self.assistant.save(update_fields=["visibility"])
        session = Session.objects.create(
            assistant=self.assistant,
            user=self.user,
            routing_mode=Session.RoutingMode.SMART,
            allowed_assistant_uuids=[str(self.assistant.uuid)],
        )
        with self.assertRaises(AssistantNotRunnableError):
            create_execution_run(
                session=session,
                question="Must be rejected after access change",
                enqueue=False,
            )

    def test_explicit_language_request_overrides_profile_language(self):
        self.user.profile.language = "en-US"
        self.user.profile.save(update_fields=["language"])

        run = create_execution_run(
            session=self.session,
            question="请用中文回答，可以吗？",
            enqueue=False,
        )

        self.assertEqual(
            run.execution.runtime_snapshot["answer_language"],
            "zh-CN",
        )

    def test_follow_up_inherits_latest_resolved_language(self):
        self.user.profile.language = "en-US"
        self.user.profile.save(update_fields=["language"])
        first = create_execution_run(
            session=self.session,
            question="Please answer in Chinese.",
            enqueue=False,
        )

        follow_up = create_execution_run(
            session=self.session,
            question="继续",
            enqueue=False,
        )

        self.assertEqual(
            first.execution.runtime_snapshot["answer_language"],
            "zh-CN",
        )
        self.assertEqual(
            follow_up.execution.runtime_snapshot["answer_language"],
            "zh-CN",
        )

    def test_retry_inherits_original_run_language(self):
        self.user.profile.language = "en-US"
        self.user.profile.save(update_fields=["language"])
        original = create_execution_run(
            session=self.session,
            question="请用中文回答。",
            enqueue=False,
        )
        self.user.profile.language = "en-US"
        self.user.profile.save(update_fields=["language"])

        retry = create_execution_run(
            session=self.session,
            question="Retry this answer in English.",
            retry_of_run=original,
            enqueue=False,
        )

        self.assertEqual(
            retry.execution.runtime_snapshot["answer_language"],
            "zh-CN",
        )

    def test_unrelated_message_language_does_not_override_profile(self):
        self.user.profile.language = "en-US"
        self.user.profile.save(update_fields=["language"])

        run = create_execution_run(
            session=self.session,
            question="请分析这份中文文档。",
            enqueue=False,
        )

        self.assertEqual(
            run.execution.runtime_snapshot["answer_language"],
            "en-US",
        )

    def test_timeout_migration_backfills_from_current_assistant(self):
        self.assistant.agent_rounds = Assistant.AgentRounds.MAX
        self.assistant.save(update_fields=["agent_rounds"])
        run = create_execution_run(
            session=self.session,
            question="Analyze everything",
            enqueue=False,
        )
        run.execution.agent_rounds = None
        run.execution.run_timeout_s = None
        run.execution.save(update_fields=["agent_rounds", "run_timeout_s"])
        migration = import_module(
            "lens.migrations."
            "0028_runexecution_agent_rounds_runexecution_run_timeout_s"
        )

        migration.backfill_run_timeout_snapshots(apps, None)
        run.execution.refresh_from_db()

        self.assertEqual(run.execution.agent_rounds, "max")
        self.assertEqual(run.execution.run_timeout_s, 3600)

    def test_run_step_sequences_are_distinct_for_structured_steps(self):
        step_types = [
            RunStep.StepType.QUERY_REWRITE,
            RunStep.StepType.MULTIMODAL,
            RunStep.StepType.RETRIEVAL,
            RunStep.StepType.GENERAL_CHAT,
            RunStep.StepType.ANSWER,
            RunStep.StepType.STREAM,
        ]

        sequences = [_step_sequence(step_type) for step_type in step_types]

        self.assertEqual(len(sequences), len(set(sequences)))

    def test_create_execution_run_creates_queued_run_with_lensnode(self):
        run = create_execution_run(
            session=self.session,
            question="How does SSE work?",
            idempotency_key="real-run",
            enqueue=False,
        )

        self.assertEqual(run.status, "queued")
        self.assertEqual(run.lensnode, self.lensnode)
        self.assertEqual(run.input_message.role, Message.Role.USER)
        self.assertEqual(run.output_message.role, Message.Role.ASSISTANT)
        self.assertEqual(self.session.message_set.count(), 2)
        self.assertEqual(run.execution.status, "queued")
        self.assertEqual(run.execution.agent_rounds, "balanced")
        self.assertEqual(run.execution.run_timeout_s, 3600)

    def test_build_run_history_returns_prior_turns_and_skips_empty(self):
        run1 = create_execution_run(session=self.session, question="q1", enqueue=False)
        run1.output_message.content = "a1"
        run1.output_message.save(update_fields=["content"])
        run1.status = Run.Status.DONE
        run1.outcome = Run.Outcome.COMPLETED
        run1.save(update_fields=["status", "outcome"])
        # second turn left unanswered -> its empty answer must be skipped
        create_execution_run(session=self.session, question="q2", enqueue=False)
        current = create_execution_run(
            session=self.session, question="q3", enqueue=False
        )

        history = build_run_history(current)

        self.assertEqual(
            history,
            [
                {"role": "user", "content": "q1"},
                {"role": "assistant", "content": "a1"},
                {"role": "user", "content": "q2"},
            ],
        )

    def test_build_run_history_keeps_default_continuity_after_eight_turns(
        self,
    ):
        for index in range(8):
            prior = create_execution_run(
                session=self.session,
                question=(
                    "Remember continuity token CTX-ROUTE-908"
                    if index == 0
                    else f"Follow-up {index}"
                ),
                enqueue=False,
            )
            prior.output_message.content = f"Answer {index}"
            prior.output_message.save(update_fields=["content"])
            prior.status = Run.Status.DONE
            prior.outcome = Run.Outcome.COMPLETED
            prior.save(update_fields=["status", "outcome"])

        current = create_execution_run(
            session=self.session,
            question="What was the continuity token?",
            enqueue=False,
        )

        history = build_run_history(current)

        self.assertIn(
            {
                "role": "user",
                "content": "Remember continuity token CTX-ROUTE-908",
            },
            history,
        )

    def test_build_run_history_excludes_old_attachment_turn_for_new_file(self):
        attachment = MessageAttachment.objects.create(
            session=self.session,
            uploaded_by=self.user,
            file="lens/attachments/historical.jpg",
            original_name="historical.jpg",
            mime_type="image/jpeg",
        )
        prior = create_execution_run(
            session=self.session,
            question="Describe this image",
            enqueue=False,
            attachment_uuids=[str(attachment.uuid)],
        )
        prior.output_message.content = "The old image contains a thesis meme."
        prior.output_message.save(update_fields=["content"])
        prior.status = Run.Status.DONE
        prior.outcome = Run.Outcome.COMPLETED
        prior.save(update_fields=["status", "outcome"])
        current_attachment = MessageAttachment.objects.create(
            session=self.session,
            uploaded_by=self.user,
            file="lens/attachments/current.jpg",
            original_name="current.jpg",
            mime_type="image/jpeg",
        )
        current = create_execution_run(
            session=self.session,
            question="Analyze this file",
            enqueue=False,
            attachment_uuids=[str(current_attachment.uuid)],
        )

        self.assertEqual(build_run_history(current), [])

    def test_build_run_history_keeps_referenced_old_attachment_turn(self):
        attachment = MessageAttachment.objects.create(
            session=self.session,
            uploaded_by=self.user,
            file="lens/attachments/historical.jpg",
            original_name="historical.jpg",
            mime_type="image/jpeg",
        )
        prior = create_execution_run(
            session=self.session,
            question="Describe this image",
            enqueue=False,
            attachment_uuids=[str(attachment.uuid)],
        )
        prior.output_message.content = "The old image contains a thesis meme."
        prior.output_message.save(update_fields=["content"])
        prior.status = Run.Status.DONE
        prior.outcome = Run.Outcome.COMPLETED
        prior.save(update_fields=["status", "outcome"])
        current_attachment = MessageAttachment.objects.create(
            session=self.session,
            uploaded_by=self.user,
            file="lens/attachments/current.jpg",
            original_name="current.jpg",
            mime_type="image/jpeg",
        )
        current = create_execution_run(
            session=self.session,
            question="Compare this file with the previous image",
            enqueue=False,
            attachment_uuids=[str(current_attachment.uuid)],
        )

        self.assertEqual(
            build_run_history(current),
            [
                {"role": "user", "content": "Describe this image"},
                {
                    "role": "assistant",
                    "content": "The old image contains a thesis meme.",
                },
            ],
        )

    def test_build_run_history_artifacts_returns_trusted_deliverable(self):
        from django.core.files.base import ContentFile

        content = b"# Original report\nFull source content"
        prior = create_execution_run(
            session=self.session,
            question="Create the report",
            enqueue=False,
        )
        prior.status = Run.Status.DONE
        prior.outcome = Run.Outcome.COMPLETED
        prior.save(update_fields=["status", "outcome"])
        output = RunOutputFile(
            run=prior,
            message=prior.output_message,
            session=self.session,
            assistant=self.assistant,
            filename="report.md",
            content_type="text/markdown",
            byte_size=len(content),
            content_hash=hashlib.sha256(content).hexdigest(),
        )
        output.file.save(
            "report.md",
            ContentFile(content),
            save=False,
        )
        output.save()
        current = create_execution_run(
            session=self.session,
            question="Translate the previous file",
            enqueue=False,
        )

        try:
            artifacts = build_run_history_artifacts(current)
        finally:
            output.file.delete(save=False)

        self.assertEqual(
            artifacts,
            [
                {
                    "uuid": str(output.uuid),
                    "filename": "report.md",
                    "content_type": "text/markdown",
                    "byte_size": len(content),
                    "content_hash": hashlib.sha256(content).hexdigest(),
                    "source_run_uuid": str(prior.uuid),
                }
            ],
        )

    def test_build_run_history_artifacts_excludes_blocked_run(self):
        prior = create_execution_run(
            session=self.session,
            question="Create the report",
            enqueue=False,
        )
        prior.status = Run.Status.DONE
        prior.outcome = Run.Outcome.BLOCKED
        prior.save(update_fields=["status", "outcome"])
        RunOutputFile.objects.create(
            run=prior,
            message=prior.output_message,
            session=self.session,
            assistant=self.assistant,
            filename="partial.md",
            content_type="text/markdown",
            byte_size=10,
            content_hash="a" * 64,
        )
        current = create_execution_run(
            session=self.session,
            question="Continue",
            enqueue=False,
        )

        self.assertEqual(build_run_history_artifacts(current), [])

    def test_build_run_history_skips_capability_unavailable_answer(self):
        blocked = create_execution_run(
            session=self.session,
            question="Create an order",
            enqueue=False,
        )
        blocked.output_message.content = "Capability unavailable"
        blocked.output_message.save(update_fields=["content"])
        finish_lensnode_run(
            blocked.uuid,
            Run.Status.DONE,
            outcome=Run.Outcome.BLOCKED,
            termination_detail={
                "reason": "capability_unavailable",
                "capability": "skill",
            },
        )
        current = create_execution_run(
            session=self.session,
            question="List orders",
            enqueue=False,
        )

        history = build_run_history(current)

        self.assertEqual(
            history,
            [{"role": "user", "content": "Create an order"}],
        )

    def test_build_run_history_ignores_blocked_run_without_output(self):
        answered = create_execution_run(
            session=self.session,
            question="Explain order states",
            enqueue=False,
        )
        answered.output_message.content = "Order states explained"
        answered.output_message.save(update_fields=["content"])
        answered.status = Run.Status.DONE
        answered.outcome = Run.Outcome.COMPLETED
        answered.save(update_fields=["status", "outcome"])
        blocked = create_execution_run(
            session=self.session,
            question="Create an order",
            enqueue=False,
        )
        blocked.status = Run.Status.DONE
        blocked.outcome = Run.Outcome.BLOCKED
        blocked.termination_detail = {"reason": "capability_unavailable"}
        blocked.save(update_fields=["status", "outcome", "termination_detail"])
        blocked.output_message.delete()
        current = create_execution_run(
            session=self.session,
            question="Continue",
            enqueue=False,
        )

        history = build_run_history(current)

        self.assertEqual(
            history,
            [
                {"role": "user", "content": "Explain order states"},
                {"role": "assistant", "content": "Order states explained"},
                {"role": "user", "content": "Create an order"},
            ],
        )

    def test_build_run_history_excludes_untrusted_assistant_outputs(self):
        cases = [
            (Run.Status.DONE, Run.Outcome.BLOCKED),
            (Run.Status.FAILED, Run.Outcome.BLOCKED),
            (Run.Status.CANCELLED, Run.Outcome.PARTIAL),
        ]
        expected = []
        for index, (status, outcome) in enumerate(cases, start=1):
            prior = create_execution_run(
                session=self.session,
                question=f"question {index}",
                enqueue=False,
            )
            prior.output_message.content = f"partial answer {index}"
            prior.output_message.save(update_fields=["content"])
            prior.status = status
            prior.outcome = outcome
            prior.save(update_fields=["status", "outcome"])
            expected.append({"role": "user", "content": f"question {index}"})
        current = create_execution_run(
            session=self.session,
            question="follow up",
            enqueue=False,
        )

        history = build_run_history(current)

        self.assertEqual(history, expected)

    def test_build_run_history_collapses_retry_chain_to_latest_attempt(self):
        first = create_execution_run(
            session=self.session,
            question="same question",
            enqueue=False,
        )
        first.status = Run.Status.DONE
        first.outcome = Run.Outcome.BLOCKED
        first.save(update_fields=["status", "outcome"])
        second = create_execution_run(
            session=self.session,
            question="same question",
            retry_of_run=first,
            enqueue=False,
        )
        second.status = Run.Status.FAILED
        second.outcome = Run.Outcome.BLOCKED
        second.save(update_fields=["status", "outcome"])
        third = create_execution_run(
            session=self.session,
            question="same question",
            retry_of_run=second,
            enqueue=False,
        )
        third.output_message.content = "fresh completed answer"
        third.output_message.save(update_fields=["content"])
        third.status = Run.Status.DONE
        third.outcome = Run.Outcome.COMPLETED
        third.save(update_fields=["status", "outcome"])
        current = create_execution_run(
            session=self.session,
            question="follow up",
            enqueue=False,
        )

        history = build_run_history(current)

        self.assertEqual(
            history,
            [
                {"role": "user", "content": "same question"},
                {"role": "assistant", "content": "fresh completed answer"},
            ],
        )

    def test_retry_history_stops_before_the_original_run(self):
        context = create_execution_run(
            session=self.session,
            question="context question",
            enqueue=False,
        )
        context.output_message.content = "context answer"
        context.output_message.save(update_fields=["content"])
        context.status = Run.Status.DONE
        context.outcome = Run.Outcome.COMPLETED
        context.save(update_fields=["status", "outcome"])
        original = create_execution_run(
            session=self.session,
            question="regenerate this",
            enqueue=False,
        )
        original.output_message.content = "original answer"
        original.output_message.save(update_fields=["content"])
        original.status = Run.Status.DONE
        original.outcome = Run.Outcome.COMPLETED
        original.save(update_fields=["status", "outcome"])
        later = create_execution_run(
            session=self.session,
            question="later question",
            enqueue=False,
        )
        later.output_message.content = "later answer"
        later.output_message.save(update_fields=["content"])
        later.status = Run.Status.DONE
        later.outcome = Run.Outcome.COMPLETED
        later.save(update_fields=["status", "outcome"])
        retry = create_execution_run(
            session=self.session,
            question="regenerate this",
            retry_of_run=original,
            enqueue=False,
        )

        history = build_run_history(retry)

        self.assertEqual(
            history,
            [
                {"role": "user", "content": "context question"},
                {"role": "assistant", "content": "context answer"},
            ],
        )

    def test_retry_history_resolves_a_long_chain_in_one_query(self):
        original = create_execution_run(
            session=self.session,
            question="original",
            enqueue=False,
        )
        previous = original
        for index in range(5):
            previous = create_execution_run(
                session=self.session,
                question=f"retry {index}",
                retry_of_run=previous,
                enqueue=False,
            )
        current = create_execution_run(
            session=self.session,
            question="latest retry",
            retry_of_run=previous,
            enqueue=False,
        )

        # One query walks the retry chain; the second reads the admin-tunable
        # history budget from GlobalSetting (fixed cost, not N+1).
        with self.assertNumQueries(2):
            history = build_run_history(current)

        self.assertEqual(history, [])

    def test_build_run_history_preserves_manual_identical_turns(self):
        for answer in ("first answer", "second answer"):
            prior = create_execution_run(
                session=self.session,
                question="same text",
                enqueue=False,
            )
            prior.output_message.content = answer
            prior.output_message.save(update_fields=["content"])
            prior.status = Run.Status.DONE
            prior.outcome = Run.Outcome.COMPLETED
            prior.save(update_fields=["status", "outcome"])
        current = create_execution_run(
            session=self.session,
            question="follow up",
            enqueue=False,
        )

        history = build_run_history(current)

        self.assertEqual(
            history,
            [
                {"role": "user", "content": "same text"},
                {"role": "assistant", "content": "first answer"},
                {"role": "user", "content": "same text"},
                {"role": "assistant", "content": "second answer"},
            ],
        )

    def test_history_limits_apply_after_untrusted_outputs_are_filtered(self):
        completed = create_execution_run(
            session=self.session,
            question="trusted question",
            enqueue=False,
        )
        completed.output_message.content = "trusted answer"
        completed.output_message.save(update_fields=["content"])
        completed.status = Run.Status.DONE
        completed.outcome = Run.Outcome.COMPLETED
        completed.save(update_fields=["status", "outcome"])
        for index in range(4):
            blocked = create_execution_run(
                session=self.session,
                question=f"blocked question {index}",
                enqueue=False,
            )
            blocked.output_message.content = "x" * 8000
            blocked.output_message.save(update_fields=["content"])
            blocked.status = Run.Status.DONE
            blocked.outcome = Run.Outcome.BLOCKED
            blocked.save(update_fields=["status", "outcome"])
        current = create_execution_run(
            session=self.session,
            question="follow up",
            enqueue=False,
        )

        history = build_run_history(current)

        self.assertEqual(
            history[0:2],
            [
                {"role": "user", "content": "trusted question"},
                {"role": "assistant", "content": "trusted answer"},
            ],
        )
        self.assertEqual(
            [item["content"] for item in history[2:]],
            [f"blocked question {index}" for index in range(4)],
        )

    def test_history_budget_override_from_globalsetting(self):
        GlobalSetting.objects.create(
            key="lens.history_budget",
            value={
                "pairs": 1,
                "message_chars": 300,
                "total_chars": 2000,
            },
            description="",
        )
        for index in range(3):
            prior = create_execution_run(
                session=self.session,
                question=f"prior question {index} " + "x" * 2000,
                enqueue=False,
            )
            prior.output_message.content = f"prior answer {index}"
            prior.output_message.save(update_fields=["content"])
            prior.status = Run.Status.DONE
            prior.outcome = Run.Outcome.COMPLETED
            prior.save(update_fields=["status", "outcome"])
        current = create_execution_run(
            session=self.session,
            question="follow up",
            enqueue=False,
        )

        history = build_run_history(current)

        # message_chars=300 caps the long question, pairs=1 keeps only
        # the newest turn.
        self.assertEqual(
            history,
            [
                {
                    "role": "user",
                    "content": "prior question 2 " + "x" * (300 - 17),
                },
                {"role": "assistant", "content": "prior answer 2"},
            ],
        )

    def test_history_budget_clamps_invalid_globalsetting(self):
        GlobalSetting.objects.create(
            key="lens.history_budget",
            value={"pairs": "nope", "message_chars": -5, "total_chars": []},
            description="",
        )
        prior = create_execution_run(
            session=self.session,
            question="x" * 4000,
            enqueue=False,
        )
        prior.output_message.content = "answer"
        prior.output_message.save(update_fields=["content"])
        prior.status = Run.Status.DONE
        prior.outcome = Run.Outcome.COMPLETED
        prior.save(update_fields=["status", "outcome"])
        current = create_execution_run(
            session=self.session,
            question="follow up",
            enqueue=False,
        )

        history = build_run_history(current)

        # message_chars clamps up to 200 (never a negative slice); pairs
        # falls back to the default continuity window.
        self.assertEqual(history[0]["role"], "user")
        self.assertEqual(len(history[0]["content"]), 200)

    def test_rewrite_query_passthrough_without_preprocess_model(self):
        run = create_execution_run(
            session=self.session, question="how to deploy?", enqueue=False
        )

        result = rewrite_query(run)

        self.assertFalse(result["rewritten"])
        self.assertEqual(result["question"], "how to deploy?")

    @patch("lens.services.run_completion")
    def test_rewrite_query_uses_preprocess_model(self, mock_completion):
        import uuid

        from lens.llm import LensLLMResult

        self.assistant.preprocess_model_ref = uuid.uuid4()
        self.assistant.save(update_fields=["preprocess_model_ref"])
        mock_completion.return_value = LensLLMResult(
            content="AGIOne 单机部署 步骤", usage={}, metered=True
        )
        run = create_execution_run(
            session=self.session, question="它怎么装", enqueue=False
        )

        result = rewrite_query(run)

        self.assertTrue(mock_completion.called)
        self.assertTrue(result["rewritten"])
        self.assertEqual(result["question"], "AGIOne 单机部署 步骤")

    def test_lens_smoke_test_command_passes(self):
        call_command("lens_smoke_test")

    def test_create_execution_run_reuses_idempotent_run(self):
        first = create_execution_run(
            session=self.session,
            question="How does SSE work?",
            idempotency_key="real-run",
            enqueue=False,
        )
        second = create_execution_run(
            session=self.session,
            question="How does SSE work?",
            idempotency_key="real-run",
            enqueue=False,
        )

        self.assertEqual(first.uuid, second.uuid)
        self.assertEqual(self.session.message_set.count(), 2)

    def test_create_execution_run_persists_retry_relationship(self):
        first = create_execution_run(
            session=self.session,
            question="How does SSE work?",
            idempotency_key="first-run",
            enqueue=False,
        )

        retry = create_execution_run(
            session=self.session,
            question="How does SSE work?",
            idempotency_key="retry-run",
            retry_of_run=first,
            enqueue=False,
        )

        self.assertEqual(retry.retry_of_run, first)
        self.assertEqual(self.session.message_set.count(), 4)

    def test_awaiting_resume_run_counts_toward_assistant_concurrency(self):
        self.assistant.max_concurrency = 1
        self.assistant.save(update_fields=["max_concurrency"])
        awaiting = create_execution_run(
            session=self.session,
            question="First",
            enqueue=False,
        )
        awaiting.status = Run.Status.RUNNING
        awaiting.resume_by = timezone.now() + timedelta(hours=1)
        awaiting.save(update_fields=["status", "resume_by"])
        queued = create_execution_run(
            session=self.session,
            question="Second",
            enqueue=False,
        )

        with patch("lens.tasks.enqueue_answer_run_task") as enqueue:
            execute_answer_run(queued, dispatch=False)

        queued.refresh_from_db()
        self.assertEqual(queued.status, Run.Status.QUEUED)
        enqueue.assert_called_once_with(queued.uuid, 0, countdown=3)

    def test_execute_answer_run_creates_execution_snapshot(self):
        self.assistant.agent_rounds = "max"
        self.assistant.token_budget_profile = "deep"
        self.assistant.save(update_fields=["agent_rounds", "token_budget_profile"])
        run = create_execution_run(
            session=self.session,
            question="How does SSE work?",
            idempotency_key="real-run",
            enqueue=False,
        )

        execute_answer_run(run, dispatch=False)
        run.refresh_from_db()

        self.assertEqual(run.status, "done")
        self.assertEqual(run.steps.count(), 3)
        self.assertTrue(run.output_message.content)
        self.assertEqual(run.execution.task, "knowledge_qa")
        self.assertEqual(run.execution.target_dirs, [])
        self.assertEqual(run.execution.agent_rounds, "max")
        self.assertEqual(run.execution.run_timeout_s, 3600)
        self.assertEqual(run.execution.token_budget_profile, "unlimited")
        self.assertEqual(run.execution.token_budget_max_tokens, 0)
        self.assertEqual(
            run.execution.token_budget_final_reserve_tokens,
            0,
        )

    def test_cancelled_queued_run_is_not_started_by_stale_task(self):
        run = create_execution_run(
            session=self.session,
            question="Cancelled before worker delivery",
            enqueue=False,
        )
        run.status = Run.Status.CANCELLED
        run.save(update_fields=["status"])
        with patch("lens.execution._build_execution_graph") as build_graph:
            execute_answer_run(run, dispatch=False)
        build_graph.assert_not_called()
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.CANCELLED)

    def test_smart_dispatch_allows_empty_coordinator_skills(self):
        self.session.routing_mode = Session.RoutingMode.SMART
        self.session.save(update_fields=["routing_mode"])
        self.assistant.capability = Assistant.Capability.GENERAL_CHAT
        self.assistant.visibility = Assistant.Visibility.PUBLIC
        self.assistant.save(update_fields=["capability", "visibility"])
        self.lensnode.tasks = [{"name": "general_chat", "description": "Delegate work"}]
        self.lensnode.labels = runtime_labels("fixture-r1", runtime_id="deep-agents")
        self.lensnode.save(update_fields=["tasks", "labels"])
        run = create_execution_run(
            session=self.session,
            question="Delegate this work",
            enqueue=False,
        )

        validate_run_dispatch(run)

    def test_skill_package_change_requires_a_new_run(self):
        skill = Skill.objects.create(
            name="Packaged Skill",
            package_name="packaged-skill",
            package_hash="sha256:old",
        )
        AssistantSkill.objects.create(
            assistant=self.assistant,
            skill=skill,
        )
        run = create_execution_run(
            session=self.session,
            question="Use the Skill",
            enqueue=False,
        )
        self.assertEqual(
            run.execution.loaded_skills[0]["package_hash"],
            "sha256:old",
        )
        skill.package_hash = "sha256:new"
        skill.save(update_fields=["package_hash"])

        with self.assertRaisesMessage(LensNodeDispatchError, "EXECUTION_RESOURCE_REVOKED"):
            execute_answer_run(run, dispatch=False)
        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.execution.loaded_skills[0]["package_hash"], "sha256:old")

        updated = create_execution_run(self.session, "Use the new Skill", enqueue=False)
        self.assertEqual(updated.execution.loaded_skills[0]["package_hash"], "sha256:new")

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    @patch("lens.services.build_run_history_artifacts")
    def test_dispatch_includes_general_chat_history_artifacts(
        self,
        build_artifacts,
        get_channel_layer,
        mock_async_to_sync,
    ):
        build_artifacts.return_value = [
            {
                "uuid": "artifact-1",
                "filename": "report.md",
                "content_type": "text/markdown",
                "byte_size": 42,
                "content_hash": "a" * 64,
                "source_run_uuid": "prior-run",
            }
        ]
        sender = mock_async_to_sync.return_value
        self.assistant.selected_task = "general_chat"
        self.assistant.save(update_fields=["selected_task"])
        self.lensnode.tasks = [{"name": "general_chat"}]
        self.lensnode.labels = runtime_labels("fixture-r1", runtime_id="deep-agents")
        self.lensnode.save(update_fields=["tasks", "labels"])
        run = create_execution_run(
            session=self.session,
            question="Translate the previous file",
            enqueue=False,
        )

        dispatch_run_to_lensnode(run, "Translate the previous file")

        payload = sender.call_args.args[1]["payload"]
        self.assertEqual(
            payload["history_artifacts"],
            build_artifacts.return_value,
        )
        build_artifacts.assert_called_once_with(run)

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_delegated_dispatch_includes_parent_run_uuid(
        self,
        get_channel_layer,
        mock_async_to_sync,
    ):
        sender = mock_async_to_sync.return_value
        parent = create_execution_run(
            session=self.session,
            question="Coordinate",
            enqueue=False,
        )
        child = create_execution_run(
            session=self.session,
            question="Delegated work",
            parent_run=parent,
            enqueue=False,
        )

        dispatch_run_to_lensnode(child, "Delegated work")

        payload = sender.call_args.args[1]["payload"]
        self.assertEqual(payload["parent_run_uuid"], str(parent.uuid))
        self.assertEqual(
            payload["parent_session_uuid"],
            str(self.session.uuid),
        )

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_dispatch_preserves_clarification_context(
        self,
        get_channel_layer,
        mock_async_to_sync,
    ):
        sender = mock_async_to_sync.return_value
        parent = create_execution_run(
            session=self.session,
            question="Why did the deployment fail?",
            enqueue=False,
        )
        parent.status = Run.Status.AWAITING_USER_INPUT
        parent.termination_detail = {
            "reason": "needs_user_input",
            "request": {
                "request_id": "clarification-1",
                "question": "Which environment should I inspect?",
                "reason": "ambiguous_scope",
                "answer_type": "text",
            },
        }
        parent.save(update_fields=["status", "termination_detail"])
        continuation = create_execution_run(
            session=self.session,
            question="Production",
            retry_of_run=parent,
            enqueue=False,
        )

        dispatch_run_to_lensnode(continuation, "Production")

        payload = sender.call_args.args[1]["payload"]
        self.assertEqual(
            payload["question"],
            "Original user request:\n"
            "Why did the deployment fail?\n\n"
            "Clarification question:\n"
            "Which environment should I inspect?\n"
            "User clarification:\n"
            "Production",
        )

    def test_dispatch_preserves_multiple_clarification_answers(self):
        first = create_execution_run(
            session=self.session,
            question="Why did the deployment fail?",
            enqueue=False,
        )
        first.status = Run.Status.AWAITING_USER_INPUT
        first.termination_detail = {
            "reason": "needs_user_input",
            "request": {
                "request_id": "clarification-1",
                "question": "Which environment should I inspect?",
                "reason": "ambiguous_scope",
                "answer_type": "text",
            },
        }
        first.save(update_fields=["status", "termination_detail"])
        second = create_execution_run(
            session=self.session,
            question="Production",
            retry_of_run=first,
            enqueue=False,
        )
        second.status = Run.Status.AWAITING_USER_INPUT
        second.termination_detail = {
            "reason": "needs_user_input",
            "request": {
                "request_id": "clarification-2",
                "question": "Which service should I inspect?",
                "reason": "ambiguous_target",
                "answer_type": "text",
            },
        }
        second.save(update_fields=["status", "termination_detail"])
        third = create_execution_run(
            session=self.session,
            question="API gateway",
            retry_of_run=second,
            enqueue=False,
        )

        question = build_clarification_continuation_question(
            third,
            "API gateway",
        )

        self.assertEqual(
            question,
            "Original user request:\n"
            "Why did the deployment fail?\n\n"
            "Clarification question:\n"
            "Which environment should I inspect?\n"
            "User clarification:\n"
            "Production\n\n"
            "Clarification question:\n"
            "Which service should I inspect?\n"
            "User clarification:\n"
            "API gateway",
        )

    def test_dispatch_preserves_original_after_many_clarifications(self):
        current = create_execution_run(
            session=self.session,
            question="Why did the deployment fail?",
            enqueue=False,
        )
        for index in range(6):
            current.status = Run.Status.AWAITING_USER_INPUT
            current.termination_detail = {
                "reason": "needs_user_input",
                "request": {
                    "request_id": f"clarification-{index}",
                    "question": f"Clarification question {index}",
                    "reason": "missing_input",
                    "answer_type": "text",
                },
            }
            current.save(update_fields=["status", "termination_detail"])
            current = create_execution_run(
                session=self.session,
                question=f"Answer {index}",
                retry_of_run=current,
                enqueue=False,
            )

        question = build_clarification_continuation_question(
            current,
            "Answer 5",
        )

        self.assertIn(
            "Original user request:\nWhy did the deployment fail?",
            question,
        )
        self.assertNotIn("Clarification question 0", question)
        self.assertIn("Clarification question 1", question)
        self.assertIn("User clarification:\nAnswer 5", question)

    def test_dispatch_preserves_long_clarification_answer(self):
        parent = create_execution_run(
            session=self.session,
            question="Which deployment should I inspect?",
            enqueue=False,
        )
        parent.status = Run.Status.AWAITING_USER_INPUT
        parent.termination_detail = {
            "reason": "needs_user_input",
            "request": {
                "request_id": "clarification-1",
                "question": "Provide the deployment identifier.",
                "reason": "missing_input",
                "answer_type": "text",
            },
        }
        parent.save(update_fields=["status", "termination_detail"])
        answer = "A" * 2501
        continuation = create_execution_run(
            session=self.session,
            question=answer,
            retry_of_run=parent,
            enqueue=False,
        )

        question = build_clarification_continuation_question(
            continuation,
            answer,
        )

        self.assertIn(answer, question)

    def test_dispatch_preserves_long_original_request(self):
        original = "Investigate this deployment in detail: " + ("A" * 2501)
        parent = create_execution_run(
            session=self.session,
            question=original,
            enqueue=False,
        )
        parent.status = Run.Status.AWAITING_USER_INPUT
        parent.termination_detail = {
            "reason": "needs_user_input",
            "request": {
                "request_id": "clarification-1",
                "question": "Which environment should I inspect?",
                "reason": "ambiguous_scope",
                "answer_type": "text",
            },
        }
        parent.save(update_fields=["status", "termination_detail"])
        continuation = create_execution_run(
            session=self.session,
            question="Production",
            retry_of_run=parent,
            enqueue=False,
        )

        question = build_clarification_continuation_question(
            continuation,
            "Production",
        )

        self.assertIn(original, question)

    def test_dispatch_preserves_clarification_for_attachment_only_request(
        self,
    ):
        attachment = MessageAttachment.objects.create(
            session=self.session,
            uploaded_by=self.user,
            kind=MessageAttachment.Kind.IMAGE,
            original_name="error.png",
            mime_type="image/png",
            byte_size=7,
        )
        parent = create_execution_run(
            session=self.session,
            question="",
            enqueue=False,
            attachment_uuids=[str(attachment.uuid)],
        )
        parent.status = Run.Status.AWAITING_USER_INPUT
        parent.termination_detail = {
            "reason": "needs_user_input",
            "request": {
                "request_id": "clarification-1",
                "question": "Which image issue should I inspect?",
                "reason": "ambiguous_scope",
                "answer_type": "text",
            },
        }
        parent.save(update_fields=["status", "termination_detail"])
        continuation = create_execution_run(
            session=self.session,
            question="The deployment error",
            retry_of_run=parent,
            enqueue=False,
        )

        question = build_clarification_continuation_question(
            continuation,
            "The deployment error",
        )

        self.assertIn("(attachment-only request)", question)
        self.assertIn(
            "Clarification question:\nWhich image issue should I inspect?",
            question,
        )
        self.assertIn("User clarification:\nThe deployment error", question)

    @patch("lens.services.attachment_data_url")
    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_dispatch_includes_images_for_final_agent(
        self,
        get_channel_layer,
        mock_async_to_sync,
        mock_attachment_data_url,
    ):
        sender = mock_async_to_sync.return_value
        mock_attachment_data_url.return_value = "data:image/png;base64,encoded"
        self.assistant.multimodal_model_ref = uuid4()
        self.assistant.save(update_fields=["multimodal_model_ref"])
        attachment = MessageAttachment.objects.create(
            session=self.session,
            uploaded_by=self.user,
            kind=MessageAttachment.Kind.IMAGE,
            original_name="error.png",
            mime_type="image/png",
            byte_size=7,
        )
        run = create_execution_run(
            session=self.session,
            question="What is wrong?",
            enqueue=False,
            attachment_uuids=[str(attachment.uuid)],
        )

        dispatch_run_to_lensnode(run, "What is wrong?")

        payload = sender.call_args.args[1]["payload"]
        self.assertEqual(
            payload["image_data_urls"],
            ["data:image/png;base64,encoded"],
        )
        self.assertEqual(
            payload["agent_model_ref"],
            str(self.assistant.multimodal_model_ref),
        )

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_dispatch_sends_agent_rounds_token_budget_snapshot(
        self,
        get_channel_layer,
        mock_async_to_sync,
    ):
        sender = mock_async_to_sync.return_value
        self.assistant.agent_rounds = "deep"
        self.assistant.token_budget_profile = "unlimited"
        self.assistant.save(update_fields=["agent_rounds", "token_budget_profile"])
        run = create_execution_run(
            session=self.session,
            question="Analyze everything",
            enqueue=False,
        )
        execution = run.execution

        self.assistant.agent_rounds = "balanced"
        self.assistant.token_budget_profile = "standard"
        self.assistant.save(update_fields=["agent_rounds", "token_budget_profile"])
        dispatch_run_to_lensnode(run, "Analyze everything")

        payload = sender.call_args.args[1]["payload"]
        self.assertEqual(
            payload["token_budget"],
            {
                "profile": "unlimited",
                "max_tokens": execution.token_budget_max_tokens,
                "final_reserve_tokens": (execution.token_budget_final_reserve_tokens),
            },
        )
        self.assertEqual(execution.token_budget_profile, "unlimited")
        self.assertEqual(payload["trace_context"]["trace_id"], run.uuid.hex)
        self.assertEqual(
            len(payload["trace_context"]["root_observation_id"]),
            32,
        )

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_dispatch_sends_frozen_tool_budget_override(
        self,
        get_channel_layer,
        mock_async_to_sync,
    ):
        sender = mock_async_to_sync.return_value
        self.assistant.settings = {"tool_budget": {"max_calls": 12}}
        self.assistant.save(update_fields=["settings"])
        run = create_execution_run(
            session=self.session,
            question="Analyze everything",
            enqueue=False,
        )

        self.assistant.settings = {"tool_budget": {"max_calls": 64}}
        self.assistant.save(update_fields=["settings"])
        dispatch_run_to_lensnode(run, "Analyze everything")

        payload = sender.call_args.args[1]["payload"]
        self.assertEqual(payload["tool_budget"], {"max_calls": 12})

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_dispatch_sends_unlimited_profile_budget(
        self,
        get_channel_layer,
        mock_async_to_sync,
    ):
        sender = mock_async_to_sync.return_value
        self.assistant.agent_rounds = "max"
        self.assistant.token_budget_profile = "standard"
        self.assistant.save(update_fields=["agent_rounds", "token_budget_profile"])
        run = create_execution_run(
            session=self.session,
            question="Analyze without a token cap",
            enqueue=False,
        )

        dispatch_run_to_lensnode(run, "Analyze without a token cap")

        payload = sender.call_args.args[1]["payload"]
        self.assertEqual(
            payload["token_budget"],
            {
                "profile": "unlimited",
                "max_tokens": 0,
                "final_reserve_tokens": 0,
            },
        )
        self.assertEqual(run.execution.token_budget_profile, "unlimited")

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_dispatch_uses_run_timeout_execution_snapshot(
        self,
        get_channel_layer,
        mock_async_to_sync,
    ):
        sender = mock_async_to_sync.return_value
        self.assistant.agent_rounds = "max"
        self.assistant.save(update_fields=["agent_rounds"])
        run = create_execution_run(
            session=self.session,
            question="Analyze everything",
            enqueue=False,
        )
        run.started_at = timezone.now() - timedelta(minutes=5)
        run.save(update_fields=["started_at"])
        execution = run.execution

        self.assistant.agent_rounds = "flash"
        self.assistant.save(update_fields=["agent_rounds"])
        with patch(
            "lens.services.timezone.now",
            return_value=run.started_at + timedelta(minutes=5),
        ):
            dispatch_run_to_lensnode(run, "Analyze everything")

        payload = sender.call_args.args[1]["payload"]
        self.assertEqual(payload["agent_rounds"], "max")
        self.assertEqual(payload["max_agent_turns"], 0)
        self.assertEqual(payload["run_timeout_s"], 3600)
        self.assertEqual(payload["remaining_run_timeout_s"], 3300)
        self.assertEqual(execution.agent_rounds, "max")
        self.assertEqual(execution.run_timeout_s, 3600)

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_dispatch_uses_model_and_settings_runtime_snapshot(
        self,
        get_channel_layer,
        mock_async_to_sync,
    ):
        sender = mock_async_to_sync.return_value
        self.assistant.agent_model_ref = "11111111-1111-1111-1111-111111111111"
        self.assistant.multimodal_model_ref = "22222222-2222-2222-2222-222222222222"
        self.assistant.settings = {"runtime_mode": "original"}
        self.user.profile.language = "zh-CN"
        self.user.profile.save(update_fields=["language"])
        self.assistant.save(
            update_fields=[
                "agent_model_ref",
                "multimodal_model_ref",
                "settings",
            ]
        )
        run = create_execution_run(
            session=self.session,
            question="Analyze with frozen configuration",
            enqueue=False,
        )

        self.assistant.agent_model_ref = "33333333-3333-3333-3333-333333333333"
        self.assistant.multimodal_model_ref = None
        self.assistant.settings = {"runtime_mode": "changed"}
        self.user.profile.language = "en-US"
        self.user.profile.save(update_fields=["language"])
        self.assistant.save(
            update_fields=[
                "agent_model_ref",
                "multimodal_model_ref",
                "settings",
            ]
        )
        dispatch_run_to_lensnode(run, "Analyze frozen configuration")

        payload = sender.call_args.args[1]["payload"]
        self.assertEqual(
            payload["agent_model_ref"],
            "11111111-1111-1111-1111-111111111111",
        )
        self.assertEqual(
            payload["vision_model_ref"],
            "22222222-2222-2222-2222-222222222222",
        )
        self.assertEqual(payload["answer_language"], "zh-CN")
        self.assertEqual(payload["settings"], {"runtime_mode": "original"})

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_dispatch_uses_workspace_guide_runtime_snapshot(
        self,
        get_channel_layer,
        mock_async_to_sync,
    ):
        sender = mock_async_to_sync.return_value
        self.assistant.workspace_guide = "Use the frozen workspace guide."
        self.assistant.save(update_fields=["workspace_guide"])
        run = create_execution_run(
            session=self.session,
            question="Use the guide",
            enqueue=False,
        )

        self.assistant.workspace_guide = "This must not affect the Run."
        self.assistant.save(update_fields=["workspace_guide"])
        dispatch_run_to_lensnode(run, "Use the guide")

        payload = sender.call_args.args[1]["payload"]
        self.assertEqual(
            run.execution.runtime_snapshot["workspace_guide"],
            "Use the frozen workspace guide.",
        )
        self.assertEqual(
            payload["workspace_guide"],
            "Use the frozen workspace guide.",
        )

    @patch("lens.services.async_to_sync")
    @patch("lens.services.get_channel_layer")
    def test_dispatch_uses_answer_language_runtime_snapshot(
        self,
        get_channel_layer,
        mock_async_to_sync,
    ):
        sender = mock_async_to_sync.return_value
        self.user.profile.language = "zh-CN"
        self.user.profile.save(update_fields=["language"])
        run = create_execution_run(
            session=self.session,
            question="Analyze frozen language",
            enqueue=False,
        )

        self.user.profile.language = "en-US"
        self.user.profile.save(update_fields=["language"])
        dispatch_run_to_lensnode(run, "Analyze frozen language")

        payload = sender.call_args.args[1]["payload"]
        self.assertEqual(
            run.execution.runtime_snapshot["answer_language"],
            "zh-CN",
        )
        self.assertEqual(payload["answer_language"], "zh-CN")

    def test_execute_answer_run_fails_when_lensnode_offline(self):
        run = create_execution_run(
            session=self.session,
            question="How does SSE work?",
            enqueue=False,
        )
        self.lensnode.status = LensNode.Status.OFFLINE
        self.lensnode.save(update_fields=["status"])
        run.refresh_from_db()

        with self.assertRaises(Exception):
            execute_answer_run(run, dispatch=False)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.FAILED)
        self.assertEqual(run.error, "LENSNODE_OFFLINE")

    def test_finish_lensnode_run_does_not_overwrite_cancelled_run(self):
        run = create_execution_run(
            session=self.session,
            question="What does this project do?",
            enqueue=False,
        )
        run.status = Run.Status.CANCELLED
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "finished_at"])

        finish_lensnode_run(run.uuid, Run.Status.DONE)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.CANCELLED)
        self.assertEqual(run.output_message.content, "")

    def test_finish_lensnode_run_persists_business_outcome(self):
        run = create_execution_run(
            session=self.session,
            question="Use the configured Skill",
            enqueue=False,
        )

        finish_lensnode_run(
            run.uuid,
            Run.Status.DONE,
            outcome=Run.Outcome.BLOCKED,
            termination_detail={
                "reason": "capability_unavailable",
                "capability": "skill",
            },
        )

        run.refresh_from_db()
        self.assertEqual(run.outcome, Run.Outcome.BLOCKED)
        self.assertEqual(
            run.termination_detail,
            {
                "reason": "capability_unavailable",
                "capability": "skill",
            },
        )

    def test_sync_event_exposes_safe_runtime_fields_only(self):
        run = create_execution_run(
            session=self.session,
            question="Plan this task",
            enqueue=False,
        )
        RunStep.objects.create(
            run=run,
            step_type=RunStep.StepType.GENERAL_CHAT,
            sequence=3,
            status=RunStep.Status.RUNNING,
            detail={
                "secret": "do-not-expose",
                "events": [
                    {
                        "agent_event": "tool.call_skill_api.invoke",
                        "activity": "running_tool",
                        "summary": "Authorization: secret-token",
                    },
                    {
                        "agent_event": "workflow.route.selected",
                        "activity": "running",
                        "event_type": "route.selected",
                        "visibility": "user",
                        "payload": {
                            "route": "plan_execute",
                            "complexity": "complex",
                            "evidence_requirement": "none",
                        },
                    },
                    {
                        "agent_event": "workflow.plan.updated",
                        "activity": "running",
                        "event_type": "plan.updated",
                        "visibility": "user",
                        "payload": {
                            "revision": 1,
                            "steps": [
                                {
                                    "id": "step-1",
                                    "title": "Inspect configuration",
                                    "status": "in_progress",
                                    "secret": "hidden",
                                }
                            ],
                            "secret": "hidden",
                        },
                    },
                    {
                        "agent_event": "workflow.stage.updated",
                        "activity": "running",
                        "event_type": "stage.updated",
                        "visibility": "user",
                        "payload": {
                            "id": "fetch-orders",
                            "title": "Fetch order data",
                            "status": "in_progress",
                            "summary": "Fetched 93 orders",
                            "order": 2,
                            "revision": 4,
                            "secret": "hidden",
                        },
                    },
                ],
            },
        )
        run.resume_by = timezone.now() + timedelta(hours=1)
        run.save(update_fields=["resume_by"])

        event = _build_sync_event(run)
        detail = event["steps"][0]["detail"]

        self.assertEqual(event["resume_by"], run.resume_by.isoformat())
        self.assertNotIn("secret", str(detail))
        self.assertNotIn("Authorization", str(detail))
        self.assertEqual(
            detail["events"][2]["payload"]["steps"][0]["title"],
            "Inspect configuration",
        )
        self.assertEqual(
            detail["events"][1]["payload"]["evidence_requirement"],
            "none",
        )
        self.assertEqual(
            detail["events"][3]["payload"],
            {
                "id": "fetch-orders",
                "title": "Fetch order data",
                "status": "in_progress",
                "summary": "Fetched 93 orders",
                "order": 2,
                "revision": 4,
            },
        )

    def test_route_event_rejects_unknown_contract_values(self):
        event = sanitize_runtime_event(
            {
                "agent_event": "workflow.route.selected",
                "activity": "running",
                "event_type": "route.selected",
                "visibility": "user",
                "payload": {
                    "intent": "secret-intent",
                    "complexity": "oversized",
                    "route": "arbitrary-route",
                    "evidence_requirement": "secret-token",
                    "required_capabilities": ["skill", "secret-token"],
                },
            }
        )

        self.assertEqual(
            event["payload"],
            {"required_capabilities": ["skill"]},
        )

    def test_runtime_event_preserves_safe_delegated_assistant_name(self):
        event = sanitize_runtime_event(
            {
                "agent_event": "tool.read_file.invoke",
                "activity": "reading_context",
                "assistant_name": "Repository Analyst",
                "secret": "must-not-leak",
            }
        )

        self.assertEqual(event["assistant_name"], "Repository Analyst")
        self.assertNotIn("must-not-leak", str(event))

    def test_capability_unavailable_route_is_public(self):
        event = sanitize_runtime_event(
            {
                "event_type": "route.selected",
                "visibility": "user",
                "payload": {
                    "intent": "action",
                    "complexity": "simple",
                    "route": "capability_unavailable",
                    "evidence_requirement": "tool_result",
                    "required_capabilities": ["skill"],
                },
            }
        )

        self.assertEqual(
            event["payload"]["route"],
            "capability_unavailable",
        )

    def test_execution_failure_event_is_distinct(self):
        event = sanitize_runtime_event(
            {
                "event_type": "execution.failed",
                "visibility": "user",
                "payload": {
                    "reason": "execution_failed",
                    "capability": "skill",
                    "error_type": "transient",
                },
            }
        )

        self.assertEqual(event["event_type"], "execution.failed")
        self.assertEqual(event["payload"]["reason"], "execution_failed")
        self.assertEqual(event["payload"]["error_type"], "transient")

    def test_verification_failure_event_is_distinct(self):
        event = sanitize_runtime_event(
            {
                "event_type": "verification.failed",
                "visibility": "user",
                "payload": {
                    "reason": "evidence_unavailable",
                    "capability": "skill",
                    "error_type": "verification",
                },
            }
        )

        self.assertEqual(event["event_type"], "verification.failed")
        self.assertEqual(
            event["payload"]["reason"],
            "evidence_unavailable",
        )
        self.assertEqual(event["payload"]["error_type"], "verification")

    def test_runtime_event_rejects_unknown_phase_and_status_values(self):
        phase_event = sanitize_runtime_event(
            {
                "agent_event": "secret-token",
                "activity": "Authorization: secret-token",
                "event_type": "phase.changed",
                "visibility": "user",
                "payload": {"phase": "secret-token"},
            }
        )
        plan_event = sanitize_runtime_event(
            {
                "event_type": "plan.updated",
                "visibility": "user",
                "payload": {
                    "steps": [
                        {
                            "id": "step-1",
                            "title": "Inspect configuration",
                            "status": "secret-token",
                        }
                    ]
                },
            }
        )

        self.assertNotIn("secret-token", str(phase_event))
        self.assertEqual(phase_event["payload"], {})
        self.assertEqual(
            plan_event["payload"]["steps"][0]["status"],
            "pending",
        )

    def test_stage_event_bounds_public_fields(self):
        event = sanitize_runtime_event(
            {
                "event_type": "stage.updated",
                "visibility": "user",
                "payload": {
                    "id": "stage-" + ("x" * 100),
                    "title": "T" * 300,
                    "status": "completed",
                    "summary": "S" * 300,
                    "order": 99,
                    "revision": "7",
                    "secret": "hidden",
                },
            }
        )

        self.assertEqual(len(event["payload"]["id"]), 64)
        self.assertEqual(len(event["payload"]["title"]), 240)
        self.assertEqual(len(event["payload"]["summary"]), 240)
        self.assertEqual(event["payload"]["status"], "completed")
        self.assertEqual(event["payload"]["order"], 12)
        self.assertEqual(event["payload"]["revision"], 7)
        self.assertNotIn("secret", str(event))

    def test_stage_event_rejects_invalid_status(self):
        event = sanitize_runtime_event(
            {
                "event_type": "stage.updated",
                "visibility": "user",
                "payload": {
                    "id": "fetch-orders",
                    "title": "Fetch order data",
                    "status": "secret-token",
                },
            }
        )

        self.assertEqual(event["payload"], {})
        self.assertNotIn("secret-token", str(event))

    def test_document_progress_event_exposes_only_bounded_counts(self):
        event = sanitize_runtime_event(
            {
                "event_type": "document.progress",
                "visibility": "user",
                "payload": {
                    "revision": "7",
                    "stage": "recognizing_images",
                    "document_index": 1,
                    "document_total": 2,
                    "image_completed": 3,
                    "image_total": 5,
                    "filename": "private-report.docx",
                    "secret": "hidden",
                },
            }
        )

        self.assertEqual(event["event_type"], "document.progress")
        self.assertEqual(
            event["payload"],
            {
                "revision": 7,
                "stage": "recognizing_images",
                "document_index": 1,
                "document_total": 2,
                "image_completed": 3,
                "image_total": 5,
            },
        )
        self.assertNotIn("private-report.docx", str(event))
        self.assertNotIn("hidden", str(event))

    def test_document_progress_event_rejects_unknown_stage(self):
        event = sanitize_runtime_event(
            {
                "event_type": "document.progress",
                "visibility": "user",
                "payload": {
                    "revision": 1,
                    "stage": "reading_private_content",
                },
            }
        )

        self.assertEqual(event["payload"], {})

    def test_order_query_activity_exposes_safe_real_parameters(self):
        event = sanitize_runtime_event(
            {
                "agent_event": "tool.run_skill_script.start",
                "activity": "running_tool",
                "runtime_scope": "general_chat",
                "invocation_id": "activity-123",
                "skill": "license-cli",
                "artifact": "income",
                "args_redacted": [
                    "--profile",
                    "default",
                    "order",
                    "list",
                    "--start",
                    "2026-07-20T00:00:00+08:00",
                    "--end",
                    "2026-07-26T23:59:59+08:00",
                    "--token",
                    "[REDACTED]",
                ],
            }
        )

        self.assertEqual(event["event_type"], "activity.recorded")
        self.assertEqual(event["visibility"], "user")
        self.assertEqual(
            event["payload"],
            {
                "id": "activity-123",
                "kind": "query_orders",
                "stage_kind": "order_query",
                "status": "in_progress",
                "start_date": "2026-07-20",
                "end_date": "2026-07-26",
            },
        )
        self.assertNotIn("token", str(event).lower())
        self.assertNotIn("profile", str(event).lower())
        self.assertNotIn("run_skill_script", str(event))

    def test_completed_tool_activity_preserves_only_pairing_fields(self):
        event = sanitize_runtime_event(
            {
                "agent_event": "tool.run_skill_script.done",
                "activity": "running_tool",
                "runtime_scope": "general_chat",
                "invocation_id": "activity-123",
                "stdout_ref": "/large_tool_results/private.txt",
                "summary": "license-cli/income · rc=0",
            }
        )

        self.assertEqual(
            event["payload"],
            {
                "id": "activity-123",
                "kind": "querying_data",
                "stage_kind": "data_query",
                "status": "completed",
            },
        )
        self.assertNotIn("stdout", str(event))

    def test_order_detail_and_command_help_have_real_activity_kinds(self):
        detail = sanitize_runtime_event(
            {
                "agent_event": "tool.run_skill_script.start",
                "activity": "running_tool",
                "runtime_scope": "general_chat",
                "invocation_id": "detail-123",
                "args_redacted": [
                    "--profile",
                    "default",
                    "order",
                    "get",
                    "ORDER-123",
                ],
            }
        )
        command_help = sanitize_runtime_event(
            {
                "agent_event": "tool.run_skill_script.start",
                "activity": "running_tool",
                "runtime_scope": "general_chat",
                "invocation_id": "help-123",
                "args_redacted": ["order", "get", "--help"],
            }
        )

        self.assertEqual(detail["payload"]["kind"], "get_order_detail")
        self.assertEqual(
            detail["payload"]["order_ref"],
            "ORDER-123",
        )
        self.assertEqual(
            command_help["payload"]["kind"],
            "reading_order_commands",
        )

    def test_order_list_by_code_exposes_only_safe_order_reference(self):
        event = sanitize_runtime_event(
            {
                "agent_event": "tool.run_skill_script.start",
                "activity": "running_tool",
                "runtime_scope": "general_chat",
                "invocation_id": "lookup-123",
                "args_redacted": [
                    "--profile",
                    "default",
                    "order",
                    "list",
                    "--code",
                    "HWINSTAD2025071509",
                    "--token",
                    "[REDACTED]",
                ],
            }
        )

        self.assertEqual(
            event["payload"]["order_ref"],
            "HWINSTAD2025071509",
        )
        self.assertNotIn("profile", str(event).lower())
        self.assertNotIn("token", str(event).lower())

    def test_order_reference_rejects_non_identifier_arguments(self):
        event = sanitize_runtime_event(
            {
                "agent_event": "tool.run_skill_script.start",
                "activity": "running_tool",
                "runtime_scope": "general_chat",
                "invocation_id": "lookup-unsafe",
                "args_redacted": [
                    "order",
                    "get",
                    "../../private-order",
                ],
            }
        )

        self.assertNotIn("order_ref", event["payload"])

    def test_structured_analysis_activity_exposes_allowlisted_operation(self):
        event = sanitize_runtime_event(
            {
                "agent_event": "tool.analyze_structured_output.start",
                "activity": "running_tool",
                "runtime_scope": "general_chat",
                "invocation_id": "analysis-123",
                "operation": "count",
                "input_ref": "/large_tool_results/private.txt",
            }
        )

        self.assertEqual(
            event["payload"],
            {
                "id": "analysis-123",
                "kind": "count_results",
                "stage_kind": "result_analysis",
                "status": "in_progress",
            },
        )
        self.assertNotIn("input_ref", str(event))

    def test_non_general_chat_tool_event_keeps_original_public_shape(self):
        event = sanitize_runtime_event(
            {
                "agent_event": "tool.run_skill_script.start",
                "activity": "running_tool",
                "invocation_id": "activity-123",
                "args_redacted": ["order", "list"],
            }
        )

        self.assertEqual(
            event,
            {
                "agent_event": "tool.run_skill_script.start",
                "activity": "running_tool",
            },
        )

    def test_general_chat_model_round_is_not_user_visible(self):
        event = sanitize_runtime_event(
            {
                "agent_event": "model.round.start",
                "runtime_scope": "general_chat",
                "invocation_id": "model-round-2",
                "round": 2,
                "summary": "private model reasoning",
            }
        )

        self.assertIsNone(event)

    def test_order_help_is_preparation_not_a_business_query(self):
        event = sanitize_runtime_event(
            {
                "agent_event": "tool.run_skill_script.start",
                "runtime_scope": "general_chat",
                "invocation_id": "order-list-help",
                "args_redacted": ["order", "list", "--help"],
            }
        )

        self.assertEqual(
            event["payload"],
            {
                "id": "order-list-help",
                "kind": "reading_order_commands",
                "stage_kind": "preparation",
                "status": "in_progress",
            },
        )

    def test_order_view_is_an_order_detail_operation(self):
        event = sanitize_runtime_event(
            {
                "agent_event": "tool.run_skill_script.start",
                "runtime_scope": "general_chat",
                "invocation_id": "order-view",
                "args_redacted": [
                    "order",
                    "view",
                    "HWINSTAD2025071509",
                ],
            }
        )

        self.assertEqual(event["payload"]["kind"], "get_order_detail")
        self.assertEqual(
            event["payload"]["order_ref"],
            "HWINSTAD2025071509",
        )

    def test_general_chat_does_not_guess_summary_before_later_tools(self):
        detail = public_step_detail(
            {
                "events": [
                    {
                        "agent_event": "tool.run_skill_script.start",
                        "runtime_scope": "general_chat",
                        "invocation_id": "order-query",
                        "args_redacted": [
                            "order",
                            "get",
                            "HWINSTAD2025071509",
                        ],
                    },
                    {
                        "agent_event": "tool.run_skill_script.done",
                        "runtime_scope": "general_chat",
                        "invocation_id": "order-query",
                    },
                    {
                        "agent_event": "model.round.start",
                        "runtime_scope": "general_chat",
                    },
                    {
                        "agent_event": "tool.run_skill_script.start",
                        "runtime_scope": "general_chat",
                        "invocation_id": "order-help",
                        "args_redacted": ["order", "--help"],
                    },
                ]
            }
        )

        kinds = [
            item["payload"]["kind"]
            for item in detail["events"]
            if item.get("event_type") == "activity.recorded"
        ]

        self.assertNotIn("summarizing_results", kinds)

    def test_general_chat_public_path_uses_real_operation_stages(self):
        detail = public_step_detail(
            {
                "events": [
                    {
                        "agent_event": "tool.run_skill_script.start",
                        "runtime_scope": "general_chat",
                        "invocation_id": "tool-version",
                        "args_redacted": ["version"],
                    },
                    {
                        "agent_event": "tool.run_skill_script.done",
                        "runtime_scope": "general_chat",
                        "invocation_id": "tool-version",
                    },
                    {
                        "agent_event": "tool.run_skill_script.start",
                        "runtime_scope": "general_chat",
                        "invocation_id": "auth-status",
                        "args_redacted": ["auth", "status"],
                    },
                    {
                        "agent_event": "tool.run_skill_script.done",
                        "runtime_scope": "general_chat",
                        "invocation_id": "auth-status",
                    },
                    {
                        "agent_event": "tool.run_skill_script.start",
                        "runtime_scope": "general_chat",
                        "invocation_id": "auth-login",
                        "args_redacted": ["auth", "login"],
                    },
                    {
                        "agent_event": "tool.run_skill_script.done",
                        "runtime_scope": "general_chat",
                        "invocation_id": "auth-login",
                    },
                    {
                        "agent_event": "tool.run_skill_script.start",
                        "runtime_scope": "general_chat",
                        "invocation_id": "order-query",
                        "args_redacted": [
                            "order",
                            "list",
                            "--code",
                            "HWINSTAD2025071509",
                        ],
                    },
                    {
                        "agent_event": "tool.run_skill_script.done",
                        "runtime_scope": "general_chat",
                        "invocation_id": "order-query",
                    },
                    {
                        "agent_event": "model.round.start",
                        "runtime_scope": "general_chat",
                        "invocation_id": "model-round-4",
                        "round": 4,
                    },
                    {
                        "agent_event": "deepagents.runtime.done",
                        "runtime_scope": "general_chat",
                        "answer_chars": 120,
                    },
                ]
            }
        )

        activities = [
            item["payload"]
            for item in detail["events"]
            if item.get("event_type") == "activity.recorded"
        ]

        self.assertEqual(
            [item["kind"] for item in activities],
            [
                "checking_tool",
                "checking_tool",
                "checking_authentication",
                "checking_authentication",
                "authenticating",
                "authenticating",
                "query_orders",
                "query_orders",
                "summarizing_results",
            ],
        )
        self.assertEqual(
            [item["stage_kind"] for item in activities],
            [
                "preparation",
                "preparation",
                "preparation",
                "preparation",
                "preparation",
                "preparation",
                "order_query",
                "order_query",
                "result_analysis",
            ],
        )
        self.assertEqual(activities[-1]["status"], "completed")
        self.assertEqual(
            activities[-1]["order_ref"],
            "HWINSTAD2025071509",
        )

    def test_general_chat_summary_completes_without_order_assumptions(self):
        detail = public_step_detail(
            {
                "events": [
                    {
                        "agent_event": "tool.run_skill_script.start",
                        "runtime_scope": "general_chat",
                        "invocation_id": "ticket-query",
                        "args_redacted": ["ticket", "search", "INC-123"],
                    },
                    {
                        "agent_event": "tool.run_skill_script.done",
                        "runtime_scope": "general_chat",
                        "invocation_id": "ticket-query",
                    },
                    {
                        "agent_event": "model.round.start",
                        "runtime_scope": "general_chat",
                        "invocation_id": "model-round-2",
                        "round": 2,
                    },
                    {
                        "agent_event": "deepagents.runtime.done",
                        "runtime_scope": "general_chat",
                        "answer_chars": 120,
                    },
                ]
            }
        )

        activities = [
            item["payload"]
            for item in detail["events"]
            if item.get("event_type") == "activity.recorded"
        ]

        self.assertEqual(activities[0]["kind"], "querying_data")
        self.assertNotIn("order_ref", activities[0])
        self.assertEqual(
            activities[-1],
            {
                "id": "summarize-results",
                "kind": "summarizing_results",
                "stage_kind": "result_analysis",
                "status": "completed",
            },
        )

    def test_message_history_replays_inferred_general_chat_summary(self):
        run = create_execution_run(
            session=self.session,
            question="Find ticket INC-123",
            enqueue=False,
        )
        RunStep.objects.create(
            run=run,
            step_type=RunStep.StepType.GENERAL_CHAT,
            sequence=3,
            status=RunStep.Status.DONE,
            detail={
                "events": [
                    {
                        "agent_event": ("tool.run_skill_script.start"),
                        "runtime_scope": "general_chat",
                        "invocation_id": "ticket-query",
                        "args_redacted": [
                            "ticket",
                            "search",
                            "INC-123",
                        ],
                    },
                    {
                        "agent_event": ("tool.run_skill_script.done"),
                        "runtime_scope": "general_chat",
                        "invocation_id": "ticket-query",
                    },
                    {
                        "agent_event": "model.round.start",
                        "runtime_scope": "general_chat",
                    },
                    {
                        "agent_event": "deepagents.runtime.done",
                        "runtime_scope": "general_chat",
                        "answer_chars": 120,
                    },
                ]
            },
        )

        thinking = MessageSerializer(run.output_message).data["thinking"]
        activities = [
            item["payload"]
            for item in thinking["steps"]
            if item.get("event_type") == "activity.recorded"
        ]

        self.assertEqual(
            activities[-1],
            {
                "id": "summarize-results",
                "kind": "summarizing_results",
                "stage_kind": "result_analysis",
                "status": "completed",
            },
        )

    def test_termination_detail_uses_fixed_public_contract(self):
        detail = sanitize_termination_detail(
            {
                "reason": "evidence_unavailable",
                "trigger": "soft_deadline",
                "capability": "mcp",
                "error_type": "secret-token",
                "tool": "Authorization: secret-token",
                "recovery": "Authorization: secret-token",
                "code": "secret-token",
            }
        )

        self.assertEqual(
            detail,
            {
                "reason": "evidence_unavailable",
                "trigger": "soft_deadline",
                "capability": "mcp",
            },
        )
        self.assertNotIn("secret-token", str(detail))

    def test_termination_detail_exposes_only_text_clarification_request(self):
        detail = sanitize_termination_detail(
            {
                "reason": "needs_user_input",
                "request": {
                    "request_id": "clarification-1",
                    "question": "Which environment should I inspect?",
                    "reason": "ambiguous_scope",
                    "answer_type": "text",
                    "internal": "do not expose",
                },
            }
        )

        self.assertEqual(
            detail,
            {
                "reason": "needs_user_input",
                "request": {
                    "request_id": "clarification-1",
                    "question": "Which environment should I inspect?",
                    "reason": "ambiguous_scope",
                    "answer_type": "text",
                },
            },
        )

    def test_termination_detail_rejects_non_text_clarification_request(self):
        detail = sanitize_termination_detail(
            {
                "reason": "needs_user_input",
                "request": {
                    "request_id": "clarification-1",
                    "question": "Choose an environment",
                    "reason": "ambiguous_scope",
                    "answer_type": "choice",
                },
            }
        )

        self.assertEqual(detail, {"reason": "needs_user_input"})

    def test_run_serializer_hides_runtime_credentials(self):
        run = create_execution_run(
            session=self.session,
            question="Use the connector",
            enqueue=False,
        )
        execution = create_run_execution_snapshot(run, agent_runtime=runtime_contract(run))
        execution.loaded_mcps = [
            {
                "mcp_uuid": "mcp-1",
                "mcp_name": "Orders",
                "transport": "streamable_http",
                "endpoint": "https://example.test/mcp",
                "config": {"headers": {"Authorization": "secret-token"}},
            }
        ]
        execution.save(update_fields=["loaded_mcps"])
        run.refresh_from_db()

        payload = RunSerializer(run).data

        self.assertNotIn("secret-token", str(payload))
        self.assertEqual(set(payload["execution"]), {"uuid", "status", "started_at", "finished_at"})
        payload = {"execution": RunExecutionSerializer(run.execution).data}
        self.assertNotIn("secret-token", str(payload))
        self.assertEqual(payload["execution"]["agent_rounds"], "balanced")
        self.assertEqual(payload["execution"]["run_timeout_s"], 3600)
        self.assertNotIn("endpoint", payload["execution"]["loaded_mcps"][0])
        self.assertEqual(
            payload["execution"]["loaded_mcps"][0]["mcp_name"],
            "Orders",
        )

    def test_append_lensnode_output_ignores_terminal_run(self):
        run = create_execution_run(
            session=self.session,
            question="What does this project do?",
            enqueue=False,
        )
        run.status = Run.Status.CANCELLED
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "finished_at"])

        append_lensnode_output(run.uuid, content_delta="late answer")

        run.refresh_from_db()
        self.assertEqual(run.output_message.content, "")

    def test_lensnode_websocket_hello_output_and_done(self):
        token = issue_lensnode_token(self.lensnode)

        async_to_sync(self._exercise_lensnode_websocket)(token)

        self.lensnode.refresh_from_db()
        self.assertEqual(self.lensnode.protocol_version, "v1")
        self.lensnode.status = LensNode.Status.ONLINE
        self.lensnode.save(update_fields=["status"])

        run = create_execution_run(
            session=self.session,
            question="How does SSE work?",
            enqueue=False,
        )
        execute_answer_run(run, dispatch=True)

        async_to_sync(self._exercise_lensnode_run_frames)(token, run)

        run.refresh_from_db()
        self.assertEqual(run.status, Run.Status.DONE)
        self.assertEqual(run.output_message.content, "answer")

    def test_lensnode_websocket_persists_runtime_report(self):
        token = issue_lensnode_token(self.lensnode)

        async_to_sync(self._exercise_lensnode_websocket)(token)

        self.lensnode.refresh_from_db()
        self.assertEqual(self.lensnode.last_metrics["memory_percent"], 34.0)
        self.assertEqual(
            self.lensnode.active_datasource_operations[0]["phase"],
            "scanning",
        )

    def test_lensnode_hello_does_not_auto_create_upload_datasource(self):
        token = issue_lensnode_token(self.lensnode)

        async_to_sync(self._exercise_lensnode_websocket)(token)

        self.assertFalse(
            DataSource.objects.filter(
                lensnode=self.lensnode,
                plugin_key="file_upload",
            ).exists()
        )

    def test_lensnode_reconnect_rebinds_active_conversion(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = register_datasource_conversion_task(
            datasource,
            "reconnect-conversion",
            {"document": True},
        )
        task.status = "STARTED"
        task.metadata["lensnode_connection_id"] = "old-connection"
        task.save(update_fields=["status", "metadata"])

        token = issue_lensnode_token(self.lensnode)
        async_to_sync(self._exercise_lensnode_conversion_reconnect)(
            token,
            task.task_id,
            datasource.uuid,
        )

        task.refresh_from_db()
        self.assertEqual(task.status, "STARTED")
        self.assertNotEqual(
            task.metadata["lensnode_connection_id"],
            "old-connection",
        )
        self.assertEqual(
            task.metadata["last_lensnode_operation"]["operation"],
            "conversion",
        )

    def test_lensnode_reconnect_rebinds_active_source_sync(self):
        task = register_datasource_sync_task(
            self.datasource,
            "reconnect-sync",
            "manual",
        )
        task.status = "STARTED"
        task.metadata.update(
            {
                "lensnode_connection_id": "old-connection",
                "lock_token": task.task_id,
                "admission_state": "DISPATCHED",
            }
        )
        task.save(update_fields=["status", "metadata"])

        count = reconcile_orphaned_datasource_conversions(
            self.lensnode.uuid,
            "new-connection",
            [
                {
                    "task_id": task.task_id,
                    "datasource_uuid": str(self.datasource.uuid),
                    "operation": "sync",
                    "phase": "running",
                }
            ],
        )

        task.refresh_from_db()
        self.assertEqual(count, 1)
        self.assertEqual(
            task.metadata["lensnode_connection_id"],
            "new-connection",
        )
        self.assertEqual(
            task.metadata["last_lensnode_operation"]["operation"],
            "sync",
        )

    def test_lensnode_reconnect_does_not_orphan_queued_source_sync(self):
        task = register_datasource_sync_task(
            self.datasource,
            "queued-sync",
            "manual",
        )
        task.metadata.update(
            {
                "lensnode_connection_id": "old-connection",
                "admission_state": "QUEUED",
            }
        )
        task.save(update_fields=["metadata"])

        with patch(
            "lens.tasks.confirm_orphaned_datasource_conversion.apply_async"
        ) as confirm:
            count = reconcile_orphaned_datasource_conversions(
                self.lensnode.uuid,
                "new-connection",
                [],
            )

        task.refresh_from_db()
        self.assertEqual(count, 0)
        self.assertEqual(task.status, "PENDING")
        self.assertEqual(
            task.metadata["lensnode_connection_id"],
            "new-connection",
        )
        confirm.assert_not_called()

    def test_unreported_source_sync_is_failed_after_reconnect_grace(self):
        task = register_datasource_sync_task(
            self.datasource,
            "orphaned-sync",
            "manual",
        )
        task.status = "STARTED"
        task.metadata.update(
            {
                "lensnode_connection_id": "old-connection",
                "lock_token": task.task_id,
                "admission_state": "DISPATCHED",
            }
        )
        task.save(update_fields=["status", "metadata"])
        acquire_datasource_lock(
            self.datasource.uuid,
            token=task.task_id,
            ttl_s=60,
        )

        with patch(
            "lens.tasks.confirm_orphaned_datasource_conversion.apply_async"
        ) as confirm:
            count = reconcile_orphaned_datasource_conversions(
                self.lensnode.uuid,
                "new-connection",
                [],
            )

        self.assertEqual(count, 0)
        confirm.assert_called_once()
        task.refresh_from_db()
        self.assertTrue(
            confirm_orphaned_datasource_conversion(
                task.task_id,
                "new-connection",
            )
        )
        task.refresh_from_db()
        self.assertEqual(task.status, "FAILURE")
        self.assertEqual(task.error, "DATASOURCE_SYNC_ORPHANED")
        self.assertIsNone(cache.get(f"lens:datasource-sync:{self.datasource.uuid}"))

    def test_reconcile_orphans_source_sync_without_connection_id(self):
        """A dispatch that never recorded a connection id is still healed."""

        task = register_datasource_sync_task(
            self.datasource,
            "orphaned-no-conn",
            "manual",
        )
        task.status = "STARTED"
        metadata = dict(task.metadata or {})
        metadata.pop("lensnode_connection_id", None)
        metadata.update(
            {
                "lock_token": task.task_id,
                "admission_state": "DISPATCHED",
            }
        )
        task.metadata = metadata
        task.save(update_fields=["status", "metadata"])
        acquire_datasource_lock(
            self.datasource.uuid,
            token=task.task_id,
            ttl_s=60,
        )

        with patch(
            "lens.tasks.confirm_orphaned_datasource_conversion.apply_async"
        ) as confirm:
            reconcile_orphaned_datasource_conversions(
                self.lensnode.uuid,
                "new-connection",
                [],
            )

        confirm.assert_called_once()
        task.refresh_from_db()
        self.assertEqual(
            task.metadata["datasource_orphan_confirmation_connection_id"],
            "new-connection",
        )

    def test_source_sync_dispatch_records_lensnode_connection_id(self):
        self.lensnode.connection_id = "conn-1"
        self.lensnode.save(update_fields=["connection_id"])

        with patch(
            "lens.tasks.dispatch_datasource_sync_async",
            return_value="req-1",
        ):
            source_sync_task(
                str(self.datasource.uuid),
                task_id="dispatch-conn",
            )

        task = TaskExecution.objects.get(task_id="dispatch-conn")
        self.assertEqual(task.metadata["lensnode_connection_id"], "conn-1")

    def test_lensnode_websocket_rejects_revoked_token(self):
        token = issue_lensnode_token(self.lensnode)
        self.lensnode.token_revoked = True
        self.lensnode.save(update_fields=["token_revoked"])
        communicator = WebsocketCommunicator(
            application,
            f"/ws/lens/lensnodes/?token={token}",
        )

        connected, _ = async_to_sync(communicator.connect)()

        self.assertFalse(connected)

    async def _exercise_lensnode_websocket(self, token):
        """Connect a LensNode and send a hello frame in one event loop."""

        communicator = WebsocketCommunicator(
            application,
            f"/ws/lens/lensnodes/?token={token}",
        )
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.receive_json_from()
        await communicator.send_json_to(
            {
                "type": "hello",
                "protocol_version": "v1",
                "agent_version": "1.0.0",
                "workspace_path": "/workspace",
                "available_dirs": [{"path": "/workspace/repo"}],
                "tasks": [{"name": "knowledge_qa"}],
                "labels": {
                    "region": "local",
                    **runtime_labels("fixture-r1", runtime_id="deep-agents", task="knowledge_qa"),
                },
                "metrics": {
                    "cpu_percent": 12.5,
                    "memory_percent": 34.0,
                    "disk_percent": 56.5,
                },
                "active_datasource_operations": [
                    {
                        "task_id": "sync-1",
                        "datasource_uuid": str(self.datasource.uuid),
                        "operation": "sync",
                        "phase": "scanning",
                        "last_progress": {"progress_percent": 25},
                    }
                ],
            }
        )
        self.assertEqual(
            (await communicator.receive_json_from())["type"],
            "hello_ack",
        )
        await communicator.disconnect()

    async def _exercise_lensnode_run_frames(self, token, run):
        """Connect a LensNode and send run result frames in one event loop."""

        communicator = WebsocketCommunicator(
            application,
            f"/ws/lens/lensnodes/?token={token}",
        )
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.receive_json_from()
        await communicator.send_json_to(
            {
                "type": "run_event",
                "run_uuid": str(run.uuid),
                "step_type": "retrieval",
                "status": "done",
                "detail": {"hits": 2},
            }
        )
        await communicator.send_json_to(
            {
                "type": "run_output",
                "run_uuid": str(run.uuid),
                "content_delta": "answer",
            }
        )
        await communicator.send_json_to(
            {
                "type": "run_done",
                "run_uuid": str(run.uuid),
                "status": "done",
            }
        )
        self.assertEqual(
            await communicator.receive_json_from(),
            {
                "type": "run_done_ack",
                "run_uuid": str(run.uuid),
            },
        )
        await communicator.disconnect()

    async def _exercise_lensnode_conversion_done(self, token, task_id):
        """Send a managed conversion completion frame over the node socket."""

        communicator = WebsocketCommunicator(
            application,
            f"/ws/lens/lensnodes/?token={token}",
        )
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.receive_json_from()
        await communicator.send_json_to(
            {
                "type": "datasource_convert_done",
                "task_id": task_id,
                "status": "success",
                "conversion_summary": {
                    "total": 1,
                    "success": 1,
                    "failed": 0,
                    "skipped": 0,
                    "unsupported": 0,
                },
            }
        )
        self.assertEqual(
            await communicator.receive_json_from(),
            {
                "type": "datasource_terminal_ack",
                "task_id": task_id,
            },
        )
        await communicator.disconnect()

    async def _exercise_lensnode_conversion_reconnect(
        self,
        token,
        task_id,
        datasource_uuid,
    ):
        """Report a still-running conversion through a new WebSocket."""

        communicator = WebsocketCommunicator(
            application,
            f"/ws/lens/lensnodes/?token={token}",
        )
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.receive_json_from()
        await communicator.send_json_to(
            {
                "type": "hello",
                "protocol_version": "v1",
                "agent_version": "1.0.0",
                "workspace_path": "/workspace",
                "available_dirs": [{"path": "/workspace/repo"}],
                "tasks": [{"name": "knowledge_qa"}],
                "active_datasource_operations": [
                    {
                        "task_id": task_id,
                        "datasource_uuid": str(datasource_uuid),
                        "operation": "conversion",
                        "phase": "conversion_progress",
                        "last_progress": {
                            "progress_current": 10,
                            "progress_total": 100,
                        },
                    }
                ],
            }
        )
        self.assertEqual(
            (await communicator.receive_json_from())["type"],
            "hello_ack",
        )
        await communicator.disconnect()

    def test_source_sync_task_dispatches_without_waiting_for_result(self):
        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            dispatch.return_value = "request-1"
            synced = source_sync_task(str(self.datasource.uuid))
            self.datasource.refresh_from_db()

            record = ScheduledTask.objects.get(
                task_type="source_sync",
                target_type="datasource",
                target_id=self.datasource.uuid,
            )
            self.assertEqual(synced, 0)
            self.assertEqual(self.datasource.status, "active")
            self.assertIsNone(self.datasource.last_synced_at)
            self.assertEqual(record.last_status, "running")
            self.assertEqual(record.last_metrics, {})
            task = TaskExecution.objects.get(module="lens_datasource")
            self.assertEqual(task.task_name, "datasource_sync:Repo Cache")
            self.assertEqual(task.status, "PENDING")
            self.assertEqual(task.metadata["type"], "datasource")
            self.assertEqual(
                task.metadata["completion_source"],
                "lensnode_callback",
            )
            self.assertEqual(
                task.metadata["datasource_sync_request_id"],
                "request-1",
            )
            self.assertEqual(task.metadata["source_type"], "git")
            self.assertEqual(
                task.metadata["repo_url"],
                "https://example.com/repo.git",
            )
            self.assertEqual(task.metadata["lensnode_name"], "Local LensNode")
            self.assertEqual(
                task.metadata["target_path"],
                "/workspace/repo-cache",
            )
            self.assertEqual(task.metadata["conversion"], {})
            self.assertFalse(task.metadata["conversion_enabled"])
            self.assertEqual(
                task.metadata["sync_policy"],
                {"interval_seconds": 3600},
            )
            self.assertEqual(task.metadata["sync_interval_seconds"], 3600)
            steps = task.metadata.get("steps") or []
            self.assertGreaterEqual(len(steps), 2)
            self.assertEqual(steps[0]["name"], "prepare")
            self.assertEqual(steps[-1]["name"], "dispatch")

    def test_source_sync_task_rolls_back_schedule_when_registration_fails(self):
        with patch(
            "lens.tasks.register_datasource_sync_task",
            side_effect=DataSource.DoesNotExist,
        ):
            with self.assertRaises(DataSource.DoesNotExist):
                source_sync_task(str(self.datasource.uuid))

        self.assertFalse(
            ScheduledTask.objects.filter(
                task_type=ScheduledTask.TaskType.SOURCE_SYNC,
                target_type="datasource",
                target_id=self.datasource.uuid,
            ).exists()
        )

    def test_source_sync_task_reissues_cancel_after_dispatch_race(self):
        def mark_cancelling(*args, **kwargs):
            del args, kwargs
            TaskExecution.objects.filter(module="lens_datasource").update(
                status="CANCELLING"
            )
            return "request-1"

        with (
            patch(
                "lens.tasks.dispatch_datasource_sync_async",
                side_effect=mark_cancelling,
            ),
            patch("lens.services.cancel_datasource_sync_on_lensnode") as cancel,
        ):
            source_sync_task(str(self.datasource.uuid))

        task = TaskExecution.objects.get(module="lens_datasource")
        self.assertEqual(task.status, "CANCELLING")
        self.assertEqual(
            task.metadata["datasource_sync_request_id"],
            "request-1",
        )
        cancel.assert_called_once_with(self.lensnode, task.task_id)

    def test_managed_workspace_sync_is_blocked_at_task_and_dispatch_layers(
        self,
    ):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )

        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            self.assertEqual(source_sync_task(str(datasource.uuid)), 0)

        dispatch.assert_not_called()
        self.assertFalse(
            ScheduledTask.objects.filter(target_id=datasource.uuid).exists()
        )
        self.assertFalse(
            TaskExecution.objects.filter(
                metadata__datasource_uuid=str(datasource.uuid)
            ).exists()
        )
        with self.assertRaises(DataSourceDispatchError):
            dispatch_datasource_sync_async(
                datasource,
                task_id="managed-sync",
            )

    def test_managed_workspace_conversion_dispatches_without_sync_adapter(
        self,
    ):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )

        with patch("lens.datasource.services._send_lensnode_command") as send:
            request_id = dispatch_datasource_conversion_async(
                datasource,
                task_id="managed-conversion",
                conversion={"document": True},
                force=True,
            )

        self.assertTrue(request_id)
        payload = send.call_args.args[1]
        self.assertEqual(payload["type"], "datasource_convert")
        self.assertEqual(payload["source_type"], "managed_workspace")
        self.assertEqual(payload["conversion"], {"document": True})
        self.assertTrue(payload["force"])
        self.assertNotIn("config", payload)
        self.assertNotIn("sync_policy", payload)

    def test_managed_workspace_conversion_merges_stored_policy(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
            sync_policy={
                "conversion": {
                    "document": True,
                    "image": False,
                    "pdf_render_dpi": 200,
                }
            },
        )

        with patch("lens.datasource.services._send_lensnode_command") as send:
            dispatch_datasource_conversion_async(
                datasource,
                task_id="managed-conversion",
                conversion={},
            )

        stored_payload = send.call_args.args[1]
        self.assertEqual(stored_payload["conversion"]["pdf_render_dpi"], 200)
        self.assertFalse(stored_payload["conversion"]["image"])
        self.assertTrue(stored_payload["conversion"]["document"])

        with patch("lens.datasource.services._send_lensnode_command") as send:
            dispatch_datasource_conversion_async(
                datasource,
                task_id="managed-conversion",
                conversion={"pdf_render_dpi": 144},
            )

        override_payload = send.call_args.args[1]
        self.assertEqual(override_payload["conversion"]["pdf_render_dpi"], 144)
        self.assertFalse(override_payload["conversion"]["image"])

    def test_upload_dispatches_file_and_conversion_policy(
        self,
    ):
        from agentcore_metering.adapters.django.models import LLMConfig
        from accounts.models import Tenant
        from lens.models import LLMConfigScope

        tenant = Tenant.objects.create(name="Upload tenant", slug="upload-tenant")
        model = LLMConfig.objects.create(
            provider="openai", config={"model": "gpt-4o", "api_key": "test-key", "supports_vision": True}
        )
        LLMConfigScope.objects.create(config=model, tenant=tenant)
        datasource = DataSource.objects.create(
            tenant=tenant,
            name="Manual Upload",
            plugin_key="file_upload",
            source_type=DataSource.SourceType.UPLOAD,
            lensnode=self.lensnode,
            sync_policy={
                "conversion": {
                    "vision_model_ref": str(model.uuid),
                }
            },
        )

        with (
            patch.dict(
                os.environ,
                {
                    "LENSNODE_AI_GATEWAY_URL": "http://gateway.test",
                    "LENSNODE_TOKEN": "lensnode-token",
                },
            ),
            patch("lens.datasource.services._send_lensnode_command") as send,
        ):
            request_id = dispatch_datasource_upload_begin(
                datasource,
                task_id="managed-upload",
                filename="package.zip",
                total_bytes=len(b"archive-content"),
                sha256=hashlib.sha256(b"archive-content").hexdigest(),
            )

        self.assertTrue(request_id)
        payload = send.call_args.args[1]
        self.assertEqual(payload["type"], "datasource_upload_begin")
        self.assertEqual(payload["source_type"], "upload")
        self.assertEqual(payload["filename"], "package.zip")
        self.assertEqual(payload["total_bytes"], len(b"archive-content"))
        self.assertEqual(
            payload["sha256"],
            hashlib.sha256(b"archive-content").hexdigest(),
        )
        self.assertNotIn("content_base64", payload)
        self.assertEqual(
            payload["conversion"],
            {
                "document": True,
                "image": True,
                "vision_model_ref": str(model.uuid),
            },
        )
        self.assertEqual(payload["ai_gateway_url"], "http://gateway.test")
        self.assertEqual(payload["lensnode_token"], "lensnode-token")
        self.assertEqual(
            payload["target_path"],
            f"/workspace/datasources/{datasource.uuid}",
        )

    def test_datasource_command_targets_lensnode_group(self):
        from lens.datasource.services import _send_lensnode_command
        from lens.services import lensnode_group_name

        with patch("lens.datasource.services.get_channel_layer") as get_layer:
            channel_layer = get_layer.return_value
            channel_layer.group_send = AsyncMock()
            _send_lensnode_command(
                self.lensnode,
                {"type": "datasource_upload"},
            )

        channel_layer.group_send.assert_called_once_with(
            lensnode_group_name(self.lensnode.uuid),
            {
                "type": "lensnode.command",
                "payload": {"type": "datasource_upload"},
            },
        )

    def test_managed_workspace_conversion_task_is_callback_completed(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        register_datasource_conversion_task(
            datasource,
            "managed-conversion",
            {"document": True},
            created_by=self.user,
        )

        with patch("lens.tasks.dispatch_datasource_conversion_async") as dispatch:
            dispatch.return_value = "conversion-request"
            result = datasource_conversion_task(
                str(datasource.uuid),
                {"document": True},
                False,
                "managed-conversion",
            )

        self.assertEqual(result, 0)
        task = TaskExecution.objects.get(task_id="managed-conversion")
        datasource.refresh_from_db()
        self.assertEqual(task.status, "PENDING")
        self.assertEqual(
            task.metadata["datasource_conversion_request_id"],
            "conversion-request",
        )
        self.assertEqual(datasource.last_conversion_status, "PENDING")

    def test_lensnode_queue_events_drive_managed_conversion_status(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = register_datasource_conversion_task(
            datasource,
            "managed-queue-events",
            {"document": True},
        )

        LensNodeConsumer._record_datasource_sync_event(
            task.task_id,
            {
                "step": "queue",
                "status": "queued",
                "message": "Waiting for exclusive LensNode capacity.",
            },
        )
        task.refresh_from_db()
        datasource.refresh_from_db()
        self.assertEqual(task.status, "PENDING")
        self.assertEqual(task.metadata["queue_state"], "QUEUED")
        self.assertEqual(datasource.last_conversion_status, "PENDING")

        LensNodeConsumer._record_datasource_sync_event(
            task.task_id,
            {
                "step": "queue",
                "status": "running",
                "message": "Acquired exclusive LensNode capacity.",
            },
        )
        task.refresh_from_db()
        datasource.refresh_from_db()
        self.assertEqual(task.status, "STARTED")
        self.assertEqual(task.metadata["queue_state"], "STARTED")
        self.assertEqual(datasource.last_conversion_status, "STARTED")

    def test_reconnect_rebinds_reported_conversion_to_new_connection(
        self,
    ):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
            last_conversion_status="STARTED",
        )
        task = register_datasource_conversion_task(
            datasource,
            "orphaned-conversion",
            {"document": True},
        )
        task.status = "STARTED"
        task.metadata.update(
            {
                "lensnode_connection_id": "old-connection",
                "lock_token": task.task_id,
            }
        )
        task.save(update_fields=["status", "metadata"])
        cache.set(
            f"lens:datasource-sync:{datasource.uuid}",
            task.task_id,
        )
        count = reconcile_orphaned_datasource_conversions(
            self.lensnode.uuid,
            "new-connection",
            [
                {
                    "task_id": task.task_id,
                    "datasource_uuid": str(datasource.uuid),
                    "operation": "conversion",
                    "phase": "running",
                    "last_progress": {
                        "progress_current": 10,
                        "progress_total": 100,
                    },
                }
            ],
        )

        task.refresh_from_db()
        datasource.refresh_from_db()
        self.assertEqual(count, 1)
        self.assertEqual(task.status, "STARTED")
        self.assertEqual(
            task.metadata["lensnode_connection_id"],
            "new-connection",
        )
        self.assertEqual(
            task.metadata["last_lensnode_operation"]["phase"],
            "running",
        )
        self.assertEqual(datasource.last_conversion_status, "STARTED")
        self.assertEqual(
            cache.get(f"lens:datasource-sync:{datasource.uuid}"),
            task.task_id,
        )
        LensNodeConsumer._record_datasource_sync_event(
            task.task_id,
            {
                "step": "conversion_progress",
                "status": "running",
                "progress_percent": 99,
            },
            "old-connection",
        )
        task.refresh_from_db()
        self.assertNotIn("progress_percent", task.metadata)

    def test_legacy_reconnect_rebinds_conversion_without_operation_report(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = register_datasource_conversion_task(
            datasource,
            "legacy-conversion",
            {"document": True},
        )
        task.status = "STARTED"
        task.metadata["lensnode_connection_id"] = "old-connection"
        task.save(update_fields=["status", "metadata"])

        with patch(
            "lens.tasks.confirm_orphaned_datasource_conversion.apply_async"
        ) as apply_async:
            count = reconcile_orphaned_datasource_conversions(
                self.lensnode.uuid,
                "new-connection",
                None,
            )

        task.refresh_from_db()
        self.assertEqual(count, 1)
        self.assertEqual(task.status, "STARTED")
        self.assertEqual(
            task.metadata["lensnode_connection_id"],
            "new-connection",
        )
        self.assertNotIn(
            "datasource_orphan_confirmation_connection_id",
            task.metadata,
        )
        apply_async.assert_not_called()

    def test_reconnect_defers_failure_for_unreported_conversion(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = register_datasource_conversion_task(
            datasource,
            "unreported-conversion",
            {"document": True},
        )
        task.status = "STARTED"
        task.metadata["lensnode_connection_id"] = "old-connection"
        task.save(update_fields=["status", "metadata"])
        cache.set(f"lens:datasource-sync:{datasource.uuid}", task.task_id)

        with patch(
            "lens.tasks.confirm_orphaned_datasource_conversion.apply_async"
        ) as apply_async:
            count = reconcile_orphaned_datasource_conversions(
                self.lensnode.uuid,
                "new-connection",
                [],
            )

        task.refresh_from_db()
        self.assertEqual(count, 0)
        self.assertEqual(task.status, "STARTED")
        self.assertEqual(
            task.metadata["datasource_orphan_confirmation_connection_id"],
            "new-connection",
        )
        self.assertEqual(
            cache.get(f"lens:datasource-sync:{datasource.uuid}"),
            task.task_id,
        )
        self.assertEqual(
            task.metadata["lensnode_connection_id"],
            "new-connection",
        )
        apply_async.assert_called_once()

        self.assertTrue(
            confirm_orphaned_datasource_conversion(
                task.task_id,
                "new-connection",
            )
        )
        task.refresh_from_db()
        self.assertEqual(task.status, "FAILURE")
        self.assertEqual(task.error, "DATASOURCE_CONVERSION_ORPHANED")
        self.assertEqual(
            task.metadata["stop_confirmation_source"],
            "lensnode_active_operations_absent",
        )

    def test_unreported_reconnect_accepts_buffered_completion(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = register_datasource_conversion_task(
            datasource,
            "buffered-conversion",
            {"document": True},
        )
        task.status = "STARTED"
        task.metadata["lensnode_connection_id"] = "old-connection"
        task.save(update_fields=["status", "metadata"])

        with patch("lens.tasks.confirm_orphaned_datasource_conversion.apply_async"):
            reconcile_orphaned_datasource_conversions(
                self.lensnode.uuid,
                "new-connection",
                [],
            )

        complete_datasource_conversion_task(
            task.task_id,
            {"status": "success"},
            connection_id="new-connection",
        )
        task.refresh_from_db()
        self.assertEqual(task.status, "SUCCESS")

    def test_orphan_confirmation_does_not_replace_terminal_callback(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
            last_conversion_status="SUCCESS",
        )
        task = register_datasource_conversion_task(
            datasource,
            "completed-conversion",
            {"document": True},
        )
        task.status = "SUCCESS"
        task.metadata["datasource_orphan_confirmation_connection_id"] = "new-connection"
        task.save(update_fields=["status", "metadata"])

        self.assertFalse(
            confirm_orphaned_datasource_conversion(
                task.task_id,
                "new-connection",
            )
        )
        task.refresh_from_db()
        datasource.refresh_from_db()
        self.assertEqual(task.status, "SUCCESS")
        self.assertEqual(datasource.last_conversion_status, "SUCCESS")

    def test_complete_managed_workspace_conversion_persists_summary(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        register_datasource_conversion_task(
            datasource,
            "managed-conversion",
            {"document": True},
        )

        complete_datasource_conversion_task(
            "managed-conversion",
            {
                "status": "success",
                "conversion_summary": {
                    "total": 3,
                    "candidates": 3,
                    "converted": 1,
                    "success": 1,
                    "failed": 1,
                    "skipped": 1,
                    "unsupported": 0,
                    "items": [
                        {
                            "path": "report.docx",
                            "status": "converted",
                            "reason": "",
                        }
                    ],
                },
            },
        )

        task = TaskExecution.objects.get(task_id="managed-conversion")
        datasource.refresh_from_db()
        self.assertEqual(task.status, "SUCCESS")
        self.assertEqual(task.result["overall_status"], "succeeded")
        self.assertEqual(task.result["conversion_summary"]["failed"], 1)
        self.assertEqual(datasource.last_conversion_status, "SUCCESS")
        self.assertIsNotNone(datasource.last_conversion_at)
        self.assertEqual(task.metadata["phase"], "COMPLETED")
        self.assertEqual(task.metadata["overall_progress_percent"], 100)
        self.assertEqual(task.metadata["phase_progress"]["unit"], "steps")
        self.assertEqual(task.metadata["progress_counts"]["candidates"], 3)

    def _orphaned_conversion_task(
        self,
        datasource,
        task_id="orphaned-conversion",
        with_progress=True,
        force=False,
    ):
        task = register_datasource_conversion_task(
            datasource,
            task_id,
            {"document": True},
            force=force,
        )
        metadata = dict(task.metadata or {})
        metadata["lensnode_connection_id"] = "old-connection"
        metadata["lock_token"] = task_id
        if with_progress:
            metadata["last_substantive_progress_at"] = timezone.now().isoformat()
            metadata["phase"] = "PARSING_DOCUMENTS"
            metadata["progress_counts"] = {
                "total": 10,
                "candidates": 10,
                "processed": 6,
                "converted": 5,
                "failed": 0,
                "skipped": 1,
            }
            metadata["conversion_summary"] = {
                "total": 10,
                "converted": 5,
                "skipped": 1,
                "failed": 0,
            }
        task.metadata = metadata
        task.status = "FAILURE"
        task.error = "DATASOURCE_CONVERSION_ORPHANED"
        task.finished_at = timezone.now()
        task.save(update_fields=["metadata", "status", "error", "finished_at"])
        return task

    def test_conversion_checkpoint_derived_from_progress_counts(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = self._orphaned_conversion_task(datasource)

        checkpoint = conversion_checkpoint_from_metadata(task.metadata)

        self.assertEqual(checkpoint["processed"], 6)
        self.assertEqual(checkpoint["total"], 10)
        self.assertEqual(checkpoint["converted"], 5)
        self.assertEqual(checkpoint["phase"], "PARSING_DOCUMENTS")

    def test_conversion_progress_persists_checkpoint(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = register_datasource_conversion_task(
            datasource,
            "checkpoint-progress",
            {"document": True},
        )
        task.status = "STARTED"
        task.metadata = {
            **(task.metadata or {}),
            "lensnode_connection_id": "conn-1",
        }
        task.save(update_fields=["status", "metadata"])

        LensNodeConsumer._record_datasource_sync_event(
            task.task_id,
            {
                "step": "conversion_progress",
                "category": "conversion",
                "status": "running",
                "phase": "PARSING_DOCUMENTS",
                "overall_progress_percent": 40,
                "substantive_progress": True,
                "progress_counts": {
                    "total": 10,
                    "processed": 4,
                    "converted": 4,
                },
            },
            "conn-1",
        )

        task.refresh_from_db()
        checkpoint = task.metadata[CONVERSION_CHECKPOINT_KEY]
        self.assertEqual(checkpoint["processed"], 4)
        self.assertEqual(checkpoint["total"], 10)
        self.assertEqual(checkpoint["phase"], "PARSING_DOCUMENTS")
        self.assertTrue(checkpoint["at"])

    def test_recovery_reports_checkpoint_when_executor_gone(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = self._orphaned_conversion_task(datasource)

        recovery = describe_datasource_conversion_recovery(task)

        self.assertTrue(recovery["orphaned"])
        self.assertTrue(recovery["resumable"])
        self.assertEqual(recovery["resume_source"], "checkpoint")
        self.assertFalse(recovery["restart_required"])
        self.assertEqual(recovery["checkpoint"]["processed"], 6)

    def test_recovery_requires_restart_without_executor_or_checkpoint(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = self._orphaned_conversion_task(datasource, with_progress=False)
        self.lensnode.status = LensNode.Status.OFFLINE
        self.lensnode.save(update_fields=["status"])

        recovery = describe_datasource_conversion_recovery(task)

        self.assertFalse(recovery["resumable"])
        self.assertTrue(recovery["restart_required"])
        self.assertEqual(
            recovery["reason"],
            "EXECUTOR_AND_CHECKPOINT_UNAVAILABLE",
        )

    def test_recovery_reports_active_executor_while_conversion_running(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = register_datasource_conversion_task(
            datasource,
            "active-conversion",
            {"document": True},
        )
        task.status = "STARTED"
        task.metadata = {
            **(task.metadata or {}),
            "lensnode_connection_id": "old-connection",
        }
        task.save(update_fields=["status", "metadata"])

        recovery = describe_datasource_conversion_recovery(task)

        self.assertTrue(recovery["resumable"])
        self.assertEqual(recovery["resume_source"], "lensnode_executor")
        self.assertFalse(recovery["restart_required"])

    def test_recovery_refuses_cancelled_conversion(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = self._orphaned_conversion_task(datasource)
        task.status = "REVOKED"
        task.save(update_fields=["status"])

        recovery = describe_datasource_conversion_recovery(task)

        self.assertFalse(recovery["resumable"])
        self.assertFalse(recovery["restart_required"])
        self.assertEqual(recovery["reason"], "CONVERSION_CANCELLED")
        with patch(
            "lens.tasks.datasource_conversion_task.apply_async"
        ) as apply_async:
            result = resume_datasource_conversion(datasource, task)
        self.assertFalse(result["resumed"])
        self.assertEqual(result["reason"], "CONVERSION_CANCELLED")
        apply_async.assert_not_called()

    def test_resume_from_checkpoint_dispatches_linked_task(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = self._orphaned_conversion_task(datasource)

        with patch(
            "lens.tasks.datasource_conversion_task.apply_async"
        ) as apply_async:
            result = resume_datasource_conversion(datasource, task)

        self.assertTrue(result["resumable"])
        self.assertTrue(result["resumed"])
        self.assertEqual(result["resume_source"], "checkpoint")
        self.assertEqual(result["original_task_id"], task.task_id)
        self.assertNotEqual(result["task_id"], task.task_id)
        resume_task = TaskExecution.objects.get(task_id=result["task_id"])
        self.assertEqual(resume_task.metadata["resume_of"], task.task_id)
        self.assertTrue(resume_task.metadata["resumed_from_checkpoint"])
        self.assertFalse(resume_task.metadata["force"])
        task.refresh_from_db()
        datasource.refresh_from_db()
        self.assertEqual(task.metadata["resumed_by"], result["task_id"])
        self.assertEqual(datasource.last_conversion_status, "PENDING")
        apply_async.assert_called_once()
        args = apply_async.call_args.kwargs["args"]
        self.assertEqual(args[0], str(datasource.uuid))
        self.assertFalse(args[2])
        self.assertEqual(args[3], result["task_id"])
        self.assertEqual(
            cache.get(f"lens:datasource-sync:{datasource.uuid}"),
            result["task_id"],
        )

    def test_repeated_resume_is_idempotent(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = self._orphaned_conversion_task(datasource)

        with patch(
            "lens.tasks.datasource_conversion_task.apply_async"
        ) as apply_async:
            first = resume_datasource_conversion(datasource, task)
            second = resume_datasource_conversion(datasource, task)

        self.assertEqual(first["task_id"], second["task_id"])
        self.assertTrue(second["resumed"])
        self.assertEqual(second["reason"], "ALREADY_RESUMED")
        apply_async.assert_called_once()
        self.assertEqual(
            TaskExecution.objects.filter(
                metadata__resume_of=task.task_id,
            ).count(),
            1,
        )

    def test_resume_rebinds_running_executor(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = register_datasource_conversion_task(
            datasource,
            "running-conversion",
            {"document": True},
        )
        task.status = "STARTED"
        task.metadata = {
            **(task.metadata or {}),
            "lensnode_connection_id": "old-connection",
        }
        task.save(update_fields=["status", "metadata"])
        self.lensnode.connection_id = "fresh-connection"
        self.lensnode.save(update_fields=["connection_id"])

        with patch(
            "lens.tasks.datasource_conversion_task.apply_async"
        ) as apply_async:
            result = resume_datasource_conversion(datasource, task)

        self.assertTrue(result["resumed"])
        self.assertEqual(result["resume_source"], "lensnode_executor")
        self.assertEqual(result["task_id"], task.task_id)
        task.refresh_from_db()
        datasource.refresh_from_db()
        self.assertEqual(task.status, "STARTED")
        self.assertEqual(
            task.metadata["lensnode_connection_id"],
            "fresh-connection",
        )
        self.assertEqual(datasource.last_conversion_status, "STARTED")
        apply_async.assert_not_called()

    def test_resume_revives_orphaned_task_with_live_executor(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = self._orphaned_conversion_task(datasource)
        self.lensnode.connection_id = "fresh-connection"
        self.lensnode.active_datasource_operations = [
            {
                "task_id": task.task_id,
                "datasource_uuid": str(datasource.uuid),
                "operation": "conversion",
                "phase": "running",
            }
        ]
        self.lensnode.save(
            update_fields=["connection_id", "active_datasource_operations"]
        )

        with patch(
            "lens.tasks.datasource_conversion_task.apply_async"
        ) as apply_async:
            result = resume_datasource_conversion(datasource, task)

        self.assertTrue(result["resumed"])
        self.assertEqual(result["resume_source"], "lensnode_executor")
        self.assertEqual(result["task_id"], task.task_id)
        task.refresh_from_db()
        self.assertEqual(task.status, "STARTED")
        self.assertEqual(task.error, "")
        self.assertEqual(
            task.metadata["resumed_from_error"],
            "DATASOURCE_CONVERSION_ORPHANED",
        )
        apply_async.assert_not_called()

    def test_resume_defers_to_other_running_conversion(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        orphaned = self._orphaned_conversion_task(datasource)
        running = register_datasource_conversion_task(
            datasource,
            "other-running-conversion",
            {"document": True},
        )
        running.status = "STARTED"
        running.save(update_fields=["status"])

        with patch(
            "lens.tasks.datasource_conversion_task.apply_async"
        ) as apply_async:
            result = resume_datasource_conversion(datasource, orphaned)

        self.assertEqual(result["reason"], "CONVERSION_ALREADY_RUNNING")
        self.assertEqual(result["task_id"], running.task_id)
        self.assertFalse(result["resumed"])
        apply_async.assert_not_called()

    def test_resume_requires_restart_without_checkpoint(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = self._orphaned_conversion_task(datasource, with_progress=False)

        with patch(
            "lens.tasks.datasource_conversion_task.apply_async"
        ) as apply_async:
            result = resume_datasource_conversion(datasource, task)

        self.assertFalse(result["resumable"])
        self.assertFalse(result["resumed"])
        self.assertTrue(result["restart_required"])
        self.assertEqual(
            result["reason"],
            "EXECUTOR_AND_CHECKPOINT_UNAVAILABLE",
        )
        apply_async.assert_not_called()

    def test_resumed_task_rejects_stale_connection_progress(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = self._orphaned_conversion_task(datasource)

        with patch("lens.tasks.datasource_conversion_task.apply_async"):
            result = resume_datasource_conversion(datasource, task)

        resume_task = TaskExecution.objects.get(task_id=result["task_id"])
        self.lensnode.connection_id = "fresh-connection"
        self.lensnode.save(update_fields=["connection_id"])
        resume_task.metadata = {
            **(resume_task.metadata or {}),
            "lensnode_connection_id": "fresh-connection",
        }
        resume_task.save(update_fields=["metadata"])

        LensNodeConsumer._record_datasource_sync_event(
            resume_task.task_id,
            {
                "step": "conversion_progress",
                "category": "conversion",
                "status": "running",
                "progress_percent": 99,
                "progress_counts": {"total": 10, "processed": 10},
            },
            "old-connection",
        )

        resume_task.refresh_from_db()
        self.assertNotIn("progress_percent", resume_task.metadata)
        self.assertNotEqual(
            resume_task.metadata.get("progress_counts", {}).get("processed"),
            10,
        )

    def test_lensnode_conversion_done_frame_completes_task(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = register_datasource_conversion_task(
            datasource,
            "conversion-frame",
            {"document": True},
        )
        token = issue_lensnode_token(self.lensnode)

        async_to_sync(self._exercise_lensnode_conversion_done)(
            token,
            task.task_id,
        )

        task.refresh_from_db()
        self.assertEqual(task.status, "SUCCESS")
        self.assertEqual(task.result["overall_status"], "succeeded")
        self.assertEqual(task.result["conversion_summary"]["success"], 1)

    def test_late_conversion_callback_does_not_override_cancellation(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
            last_conversion_status="REVOKED",
            last_conversion_at=timezone.now(),
        )
        task = register_datasource_conversion_task(
            datasource,
            "cancelled-conversion",
            {"document": True},
        )
        task.status = "REVOKED"
        task.finished_at = timezone.now()
        task.save(update_fields=["status", "finished_at"])

        complete_datasource_conversion_task(
            task.task_id,
            {
                "status": "success",
                "conversion_summary": {"success": 1},
            },
        )

        task.refresh_from_db()
        datasource.refresh_from_db()
        self.assertEqual(task.status, "REVOKED")
        self.assertEqual(datasource.last_conversion_status, "REVOKED")
        self.assertEqual(
            task.metadata["conversion_summary"]["success"],
            1,
        )

    def test_revoked_conversion_is_not_dispatched_when_celery_starts_late(
        self,
    ):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
            last_conversion_status="REVOKED",
            last_conversion_at=timezone.now(),
        )
        task = register_datasource_conversion_task(
            datasource,
            "revoked-conversion",
            {"document": True},
        )
        task.status = "REVOKED"
        task.finished_at = timezone.now()
        task.save(update_fields=["status", "finished_at"])

        with patch("lens.tasks.dispatch_datasource_conversion_async") as dispatch:
            result = datasource_conversion_task(
                str(datasource.uuid),
                {"document": True},
                False,
                task.task_id,
            )

        self.assertEqual(result, 0)
        dispatch.assert_not_called()
        task.refresh_from_db()
        self.assertEqual(task.status, "REVOKED")

    def test_conversion_cancelled_during_dispatch_stays_revoked(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = register_datasource_conversion_task(
            datasource,
            "cancelled-during-dispatch",
            {"document": True},
        )

        def dispatch(*args, **kwargs):
            del args, kwargs
            execution = TaskExecution.objects.get(task_id=task.task_id)
            execution.status = "REVOKED"
            execution.finished_at = timezone.now()
            execution.save(update_fields=["status", "finished_at"])
            return "late-conversion-request"

        with (
            patch(
                "lens.tasks.dispatch_datasource_conversion_async",
                side_effect=dispatch,
            ),
            patch(
                "lens.services." "cancel_datasource_conversion_on_lensnode"
            ) as cancel,
        ):
            datasource_conversion_task(
                str(datasource.uuid),
                {"document": True},
                False,
                task.task_id,
            )

        task.refresh_from_db()
        self.assertEqual(task.status, "REVOKED")
        cancel.assert_called_once_with(self.lensnode, task.task_id)

    def test_conversion_callback_maps_safe_cancellation_to_revoked(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        register_datasource_conversion_task(
            datasource,
            "cancelled-by-node",
            {"document": True},
        )

        complete_datasource_conversion_task(
            "cancelled-by-node",
            {
                "status": "cancelled",
                "error": "DATASOURCE_CONVERSION_CANCELLED",
            },
        )

        task = TaskExecution.objects.get(task_id="cancelled-by-node")
        datasource.refresh_from_db()
        self.assertEqual(task.status, "REVOKED")
        self.assertEqual(task.result["overall_status"], "cancelled")
        self.assertEqual(datasource.last_conversion_status, "REVOKED")

    def test_conversion_progress_persists_lifecycle_counts(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        register_datasource_conversion_task(
            datasource,
            "live-managed-conversion",
            {"document": True},
        )

        LensNodeConsumer._record_datasource_sync_event(
            "live-managed-conversion",
            {
                "step": "conversion_progress",
                "status": "running",
                "category": "conversion",
                "message": "Converted 1/3 datasource files.",
                "progress_total": 3,
                "progress_current": 1,
                "progress_percent": 33,
                "phase": "PARSING_DOCUMENTS",
                "overall_progress_percent": 33,
                "phase_progress": {
                    "current": 1,
                    "total": 3,
                    "unit": "files",
                },
                "progress_counts": {
                    "total": 3,
                    "candidates": 3,
                    "processed": 1,
                    "converted": 1,
                    "failed": 0,
                    "skipped": 0,
                    "unsupported": 0,
                },
                "summary": {
                    "total": 3,
                    "waiting": 1,
                    "active": 1,
                    "succeeded": 1,
                    "failed": 0,
                    "skipped": 0,
                    "unsupported": 0,
                },
                "current_file": "report.docx",
                "current_status": "converted",
            },
        )

        task = TaskExecution.objects.get(task_id="live-managed-conversion")
        summary = task.metadata["conversion_summary"]
        self.assertEqual(task.metadata["progress_percent"], 33)
        self.assertEqual(task.metadata["phase"], "PARSING_DOCUMENTS")
        self.assertEqual(task.metadata["overall_progress_percent"], 33)
        self.assertEqual(
            task.metadata["phase_progress"]["unit"],
            "files",
        )
        self.assertEqual(task.metadata["progress_counts"]["processed"], 1)
        self.assertIn("last_substantive_progress_at", task.metadata)
        self.assertEqual(summary["waiting"], 1)
        self.assertEqual(summary["active"], 1)
        self.assertEqual(summary["succeeded"], 1)
        current_sync = DataSourceSerializer(datasource).data["current_sync"]
        self.assertEqual(current_sync["phase"], "PARSING_DOCUMENTS")
        self.assertEqual(current_sync["progress_counts"]["processed"], 1)
        self.assertIsNotNone(current_sync["last_substantive_progress_at"])

    def test_source_sync_task_reuses_registered_task_id(self):
        task_id = "manual-sync"
        register_datasource_sync_task(
            self.datasource,
            task_id,
            "manual",
            created_by=self.user,
            metadata={"celery_task_id": "celery-sync"},
        )

        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            dispatch.return_value = "request-1"
            synced = source_sync_task(
                str(self.datasource.uuid),
                "manual",
                task_id,
            )

        self.assertEqual(synced, 0)
        self.assertEqual(
            TaskExecution.objects.filter(module="lens_datasource").count(),
            1,
        )
        task = TaskExecution.objects.get(task_id=task_id)
        self.assertEqual(task.status, "PENDING")
        self.assertEqual(task.created_by, self.user)
        self.assertEqual(task.metadata["celery_task_id"], "celery-sync")
        dispatch.assert_called_once_with(
            self.datasource,
            task_id=task_id,
            trigger="manual",
            lensnode=self.lensnode,
        )

    def test_source_sync_discards_message_that_waited_over_ten_minutes(self):
        task = register_datasource_sync_task(self.datasource, "expired-sync", "manual")
        TaskExecution.objects.filter(pk=task.pk).update(created_at=timezone.now() - timedelta(minutes=11))

        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            dispatch.return_value = "unexpected-request"
            source_sync_task(str(self.datasource.uuid), "manual", task.task_id)

        task.refresh_from_db()
        self.assertEqual(task.status, "FAILURE")
        self.assertEqual(task.error, "DATASOURCE_QUEUE_TIMEOUT")
        self.assertIsNotNone(task.finished_at)
        dispatch.assert_not_called()

    def test_source_sync_expires_if_deadline_passes_during_admission(self):
        task = register_datasource_sync_task(self.datasource, "admission-expiry", "manual")

        def expire_during_admission(*args):
            TaskExecution.objects.filter(pk=task.pk).update(created_at=timezone.now() - timedelta(minutes=11))
            return True

        with patch("lens.tasks._datasource_capacity_available", side_effect=expire_during_admission), patch(
            "lens.tasks.dispatch_datasource_sync_async"
        ) as dispatch:
            source_sync_task(str(self.datasource.uuid), "manual", task.task_id)
        task.refresh_from_db()
        self.assertEqual(task.status, "FAILURE")
        self.assertEqual(task.error, "DATASOURCE_QUEUE_TIMEOUT")
        dispatch.assert_not_called()

    def test_scheduled_sync_expires_from_published_timestamp(self):
        published = (timezone.now() - timedelta(minutes=11)).isoformat()
        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            source_sync_task.apply(
                args=[str(self.datasource.uuid)],
                headers={"sourcelens_queue_started_at": published},
                throw=True,
            )
        task = TaskExecution.objects.get(module="lens_datasource")
        self.assertEqual(task.status, "FAILURE")
        self.assertEqual(task.error, "DATASOURCE_QUEUE_TIMEOUT")
        dispatch.assert_not_called()

    def test_scheduled_sync_publication_records_queue_time(self):
        from celery.signals import before_task_publish
        from django.utils.dateparse import parse_datetime

        headers = {}
        before_task_publish.send(sender="lens.source_sync", headers=headers)
        self.assertIsNotNone(parse_datetime(headers["sourcelens_queue_started_at"]))

    def test_expired_upload_is_not_dispatched(self):
        task = register_datasource_upload_task(self.datasource, "expired-upload", "report.pdf")
        TaskExecution.objects.filter(pk=task.pk).update(created_at=timezone.now() - timedelta(minutes=11))
        with patch("lens.tasks.dispatch_datasource_upload_begin") as dispatch:
            datasource_upload_task(str(self.datasource.uuid), "storage", "report.pdf", task_id=task.task_id)
        task.refresh_from_db()
        self.assertEqual(task.status, "FAILURE")
        self.assertEqual(task.error, "DATASOURCE_QUEUE_TIMEOUT")
        dispatch.assert_not_called()

    def test_chunked_upload_deadline_begins_after_upload_completion(self):
        task = register_datasource_upload_task(
            self.datasource, "slow-upload", "report.pdf", metadata={
                "storage_name": "datasource-uploads/x/report.pdf",
                "chunked_session": True,
                "upload_dispatch_pending": True,
                "queue_started_at": timezone.now().isoformat(),
            },
        )
        TaskExecution.objects.filter(pk=task.pk).update(created_at=timezone.now() - timedelta(hours=1))
        with patch("lens.tasks.datasource_upload_task.apply_async") as publish:
            dispatch_pending_uploads()
        task.refresh_from_db()
        self.assertEqual(task.status, "PENDING")
        publish.assert_called_once()

    def test_published_chunked_upload_expires_before_worker_consumes_it(self):
        from lens.tasks import _stale_queued_datasource_task_ids

        task = register_datasource_upload_task(
            self.datasource, "published-upload", "report.pdf", metadata={
                "chunked_session": True,
                "upload_dispatch_pending": False,
                "upload_enqueued": True,
                "queue_started_at": (timezone.now() - timedelta(minutes=11)).isoformat(),
            },
        )
        TaskExecution.objects.filter(pk=task.pk).update(created_at=timezone.now() - timedelta(minutes=11))
        self.assertIn(task.pk, _stale_queued_datasource_task_ids(timezone.now()))

    def test_datasource_sync_task_metadata_includes_conversion_policy(self):
        self.datasource.sync_policy = {
            "interval_seconds": 3600,
            "conversion": {
                "document": True,
                "image": False,
            },
        }
        self.datasource.save(update_fields=["sync_policy"])

        task = register_datasource_sync_task(
            self.datasource,
            "conversion-sync",
            "manual",
        )

        self.assertTrue(task.metadata["conversion_enabled"])
        self.assertEqual(
            task.metadata["conversion"],
            {
                "document": True,
                "image": False,
            },
        )

    def test_datasource_sync_dispatch_includes_max_workers(self):
        GlobalSetting.objects.create(
            key="lens.datasource_sync.workers",
            value=8,
            description="",
        )

        with patch("lens.datasource.services._send_lensnode_command") as send:
            dispatch_datasource_sync_async(
                self.datasource,
                task_id="task-1",
                trigger="manual",
            )

        payload = send.call_args.args[1]
        self.assertEqual(payload["max_workers"], 8)

    def test_complete_datasource_sync_task_updates_records(self):
        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            dispatch.return_value = "request-1"
            source_sync_task(str(self.datasource.uuid))

        task = TaskExecution.objects.get(module="lens_datasource")
        complete_datasource_sync_task(
            task.task_id,
            {
                "status": "success",
                "synced": 1,
                "files": 3,
                "target_path": self.datasource.target_path,
            },
        )

        self.datasource.refresh_from_db()
        record = ScheduledTask.objects.get(
            task_type="source_sync",
            target_type="datasource",
            target_id=self.datasource.uuid,
        )
        task.refresh_from_db()
        self.assertIsNotNone(self.datasource.last_synced_at)
        self.assertEqual(record.last_status, "success")
        self.assertEqual(
            record.last_metrics,
            {
                "synced": 1,
                "files": 3,
                "folders": 0,
                "failed": 0,
                "scanned": 0,
                "changed": 1,
                "skipped": 0,
                "deleted": 0,
                "documents": 0,
                "by_extension": {},
                "by_type": {},
                "repository_summaries": [],
                "failed_repositories": [],
                "partial_success": False,
                "storage_usage": {},
                "target_path": self.datasource.target_path,
            },
        )
        self.assertEqual(task.status, "SUCCESS")
        self.assertEqual(task.metadata["progress_percent"], 100)

    def test_complete_datasource_sync_task_preserves_zero_changed(self):
        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            dispatch.return_value = "request-1"
            source_sync_task(str(self.datasource.uuid))

        task = TaskExecution.objects.get(module="lens_datasource")
        complete_datasource_sync_task(
            task.task_id,
            {
                "status": "success",
                "synced": 4,
                "changed": 0,
                "skipped": 4,
                "files": 4,
                "target_path": self.datasource.target_path,
            },
        )

        record = ScheduledTask.objects.get(
            task_type="source_sync",
            target_type="datasource",
            target_id=self.datasource.uuid,
        )
        task.refresh_from_db()
        self.assertEqual(record.last_metrics["changed"], 0)
        self.assertEqual(task.result["changed"], 0)
        self.assertEqual(task.metadata["sync_summary"]["changed"], 0)

    def test_complete_datasource_sync_task_keeps_summaries_separate(self):
        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            dispatch.return_value = "request-1"
            source_sync_task(str(self.datasource.uuid))

        task = TaskExecution.objects.get(module="lens_datasource")
        complete_datasource_sync_task(
            task.task_id,
            {
                "status": "success",
                "synced": 1,
                "changed": 1,
                "files": 1,
                "details": {
                    "changed": [
                        {
                            "path": "README.md",
                            "name": "README.md",
                            "status": "synced",
                        }
                    ]
                },
                "changed_items": [
                    {
                        "path": "README.md",
                        "name": "README.md",
                        "status": "synced",
                    }
                ],
                "conversion_summary": {
                    "candidates": 1,
                    "converted": 1,
                    "items": [
                        {
                            "path": "README.md",
                            "name": "README.md",
                            "status": "converted",
                        }
                    ],
                },
                "target_path": self.datasource.target_path,
            },
        )

        task.refresh_from_db()
        self.assertIn("conversion_summary", task.metadata)
        self.assertNotIn(
            "conversion_summary",
            task.metadata["sync_summary"],
        )
        self.assertNotIn("conversion_summary", task.result)
        self.assertNotIn("details", task.result)
        self.assertNotIn("changed_items", task.metadata["sync_summary"])
        self.assertNotIn("changed_items", task.result)
        self.assertEqual(
            task.metadata["sync_summary"]["details"]["changed"][0]["path"],
            "README.md",
        )

    @skipUnlessDBFeature("has_select_for_update")
    def test_late_datasource_progress_cannot_overwrite_a_concurrent_terminal_callback(self):
        for callback_status, expected_status in (
            ("success", "SUCCESS"),
            ("failed", "FAILURE"),
            ("cancelled", "REVOKED"),
        ):
            with self.subTest(terminal_status=callback_status):
                task = TaskExecution.objects.create(
                    task_id=f"concurrent-sync-{callback_status}",
                    task_name="datasource_sync:Repo Cache",
                    module="lens_datasource",
                    status="STARTED",
                    metadata={
                        "datasource_uuid": str(self.datasource.uuid),
                        "lensnode_connection_id": "old-connection",
                    },
                )
                progress_reached_task = Event()

                def observe_progress_write(execute, sql, params, many, context):
                    if TaskExecution._meta.db_table in sql and (
                        sql.startswith("UPDATE") or "FOR UPDATE" in sql
                    ):
                        progress_reached_task.set()
                    return execute(sql, params, many, context)

                def report_old_progress():
                    try:
                        with connection.execute_wrapper(observe_progress_write):
                            LensNodeConsumer._record_datasource_sync_event(
                                task.task_id,
                                {
                                    "step": "conversion_progress",
                                    "progress_current": 356,
                                    "progress_total": 637,
                                },
                                "old-connection",
                            )
                    finally:
                        connection.close()

                with ThreadPoolExecutor(max_workers=1) as executor:
                    with transaction.atomic():
                        terminal = complete_datasource_sync_task(
                            task.task_id,
                            {"status": callback_status, "synced": 1, "failed": 0},
                        )
                        progress = executor.submit(report_old_progress)
                        self.assertTrue(
                            progress_reached_task.wait(timeout=5),
                            "Progress did not reach the task before the terminal commit",
                        )
                    progress.result(timeout=5)

                task.refresh_from_db()
                self.assertEqual(task.status, expected_status)
                self.assertEqual(task.finished_at, terminal.finished_at)
                self.assertIsNotNone(task.finished_at)
                self.assertEqual(task.result, terminal.result)
                self.assertEqual(task.error, terminal.error)
                self.assertEqual(task.metadata, terminal.metadata)

    def test_datasource_sync_event_updates_realtime_sync_details(self):
        TaskExecution.objects.create(
            task_id="live-sync",
            task_name="datasource_sync:Repo Cache",
            module="lens_datasource",
            status="STARTED",
            metadata={
                "datasource_uuid": str(self.datasource.uuid),
                "sync_summary": {"changed": 1},
            },
        )

        LensNodeConsumer._record_datasource_sync_event(
            "live-sync",
            {
                "step": "item_done",
                "status": "done",
                "message": "Downloaded README.md.",
                "kind": "file",
                "item_name": "README.md",
                "file": "README.md",
                "file_extension": "md",
            },
        )

        task = TaskExecution.objects.get(task_id="live-sync")
        details = task.metadata["sync_summary"]["details"]
        self.assertEqual(details["changed"][0]["path"], "README.md")
        self.assertEqual(details["success"][0]["name"], "README.md")

    def test_datasource_sync_event_updates_realtime_conversion_details(self):
        TaskExecution.objects.create(
            task_id="live-conversion",
            task_name="datasource_sync:Repo Cache",
            module="lens_datasource",
            status="STARTED",
            metadata={
                "datasource_uuid": str(self.datasource.uuid),
                "conversion_summary": {"converted": 1},
            },
        )

        LensNodeConsumer._record_datasource_sync_event(
            "live-conversion",
            {
                "step": "conversion_progress",
                "status": "running",
                "category": "conversion",
                "message": "Converted 1/1 datasource files.",
                "summary": {"converted": 1, "success": 1},
                "current_file": "README.md",
                "current_status": "converted",
                "current_stats": {
                    "chars": 120,
                    "cost": {"model_calls": 1, "total_tokens": 30},
                },
            },
        )

        task = TaskExecution.objects.get(task_id="live-conversion")
        details = task.metadata["conversion_summary"]["details"]
        self.assertEqual(details["converted"][0]["path"], "README.md")
        self.assertEqual(details["model_calls"][0]["stats"]["chars"], 120)

    def test_source_sync_task_marks_invalid_source_failed(self):
        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            dispatch.side_effect = RuntimeError("LENS_SOURCE_CONFIG_INVALID")
            with self.assertRaises(RuntimeError):
                source_sync_task(str(self.datasource.uuid))

        self.datasource.refresh_from_db()
        record = ScheduledTask.objects.get(
            task_type="source_sync",
            target_type="datasource",
            target_id=self.datasource.uuid,
        )
        self.assertEqual(self.datasource.status, "active")
        self.assertEqual(
            self.datasource.last_error,
            "LENS_SOURCE_CONFIG_INVALID",
        )
        self.assertEqual(record.last_status, "failed")

    def test_complete_datasource_sync_task_marks_failure(self):
        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            dispatch.return_value = "request-1"
            source_sync_task(str(self.datasource.uuid))

        task = TaskExecution.objects.get(module="lens_datasource")
        complete_datasource_sync_task(
            task.task_id,
            {
                "status": "failed",
                "error": "LENS_SOURCE_CONFIG_INVALID",
            },
        )

        self.datasource.refresh_from_db()
        record = ScheduledTask.objects.get(
            task_type="source_sync",
            target_type="datasource",
            target_id=self.datasource.uuid,
        )
        task.refresh_from_db()
        self.assertEqual(
            self.datasource.last_error,
            "LENS_SOURCE_CONFIG_INVALID",
        )
        self.assertEqual(record.last_status, "failed")
        self.assertEqual(task.status, "FAILURE")

    def test_complete_datasource_sync_task_uses_repository_failure_reason(self):
        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            dispatch.return_value = "request-1"
            source_sync_task(str(self.datasource.uuid))

        task = TaskExecution.objects.get(module="lens_datasource")
        complete_datasource_sync_task(
            task.task_id,
            {
                "status": "failed",
                "failed_repositories": [
                    {
                        "name": "docs",
                        "error": "LENS_SOURCE_RESOURCE_LIMIT_EXCEEDED",
                    }
                ],
            },
        )

        self.datasource.refresh_from_db()
        self.assertEqual(
            self.datasource.last_error,
            "LENS_SOURCE_RESOURCE_LIMIT_EXCEEDED",
        )
        task.refresh_from_db()
        self.assertEqual(task.status, "FAILURE")

    def test_complete_datasource_sync_task_marks_cancellation(self):
        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            dispatch.return_value = "request-1"
            source_sync_task(str(self.datasource.uuid))

        task = TaskExecution.objects.get(module="lens_datasource")
        complete_datasource_sync_task(
            task.task_id,
            {
                "status": "cancelled",
                "error": "DATASOURCE_SYNC_CANCELLED",
                "completion_reason": "DATASOURCE_SYNC_CANCELLED",
            },
        )

        self.datasource.refresh_from_db()
        record = ScheduledTask.objects.get(
            task_type="source_sync",
            target_type="datasource",
            target_id=self.datasource.uuid,
        )
        task.refresh_from_db()
        self.assertEqual(self.datasource.last_error, "")
        self.assertEqual(record.last_status, "failed")
        self.assertEqual(task.status, "REVOKED")
        self.assertEqual(
            task.metadata["completion_reason"],
            "DATASOURCE_SYNC_CANCELLED",
        )

    def test_source_sync_task_rejects_concurrent_sync(self):
        """Deduplicate a sync without disturbing the active execution."""

        owner_token = "owner-sync"
        acquire_datasource_lock(self.datasource.uuid, token=owner_token)
        owner = TaskExecution.objects.create(
            task_id=owner_token,
            task_name="datasource_sync:Repo Cache",
            module="lens_datasource",
            status="STARTED",
            metadata={
                "datasource_uuid": str(self.datasource.uuid),
                "lock_token": owner_token,
            },
        )
        record, _ = ScheduledTask.objects.get_or_create(
            task_type="source_sync",
            target_type="datasource",
            target_id=self.datasource.uuid,
        )
        record.last_status = ScheduledTask.Status.RUNNING
        record.last_run_at = timezone.now()
        record.save(update_fields=["last_status", "last_run_at"])
        original_record = ScheduledTask.objects.filter(pk=record.pk).values().get()
        original_owner = TaskExecution.objects.filter(pk=owner.pk).values().get()
        try:
            with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
                synced = source_sync_task(
                    str(self.datasource.uuid), task_id="rejected-sync"
                )
            dispatch.assert_not_called()
            self.assertEqual(
                cache.get(f"lens:datasource-sync:{self.datasource.uuid}"),
                owner_token,
            )
        finally:
            release_datasource_lock(self.datasource.uuid, token=owner_token)

        self.datasource.refresh_from_db()
        self.assertEqual(synced, 0)
        self.assertEqual(self.datasource.status, "active")
        self.assertFalse(
            TaskExecution.objects.filter(task_id="rejected-sync").exists()
        )
        self.assertEqual(
            TaskExecution.objects.filter(module="lens_datasource").count(),
            1,
        )
        self.assertEqual(
            TaskExecution.objects.filter(pk=owner.pk).values().get(),
            original_owner,
        )
        self.assertEqual(
            ScheduledTask.objects.filter(pk=record.pk).values().get(),
            original_record,
        )

    def test_source_sync_waits_for_lensnode_capacity_without_dispatching(self):
        self.lensnode.labels = {"datasource_sync_capacity": 1}
        self.lensnode.save(update_fields=["labels"])
        other_datasource = DataSource.objects.create(
            name="Other Repo",
            source_type=DataSource.SourceType.GIT,
            status=DataSource.Status.ACTIVE,
            lensnode=self.lensnode,
            target_path="/workspace/other-repo",
            config={"repo_url": "https://example.com/other.git"},
            sync_policy={"interval_seconds": 3600},
        )
        TaskExecution.objects.create(
            task_id="running-sync",
            task_name="datasource_sync:Other Repo",
            module="lens_datasource",
            status="PENDING",
            metadata={
                "datasource_uuid": str(other_datasource.uuid),
                "lensnode_uuid": str(self.lensnode.uuid),
                "admission_state": "DISPATCHED",
            },
        )

        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            result = source_sync_task(
                str(self.datasource.uuid),
                task_id="queued-for-capacity",
            )

        self.assertEqual(result, 0)
        dispatch.assert_not_called()
        task = TaskExecution.objects.get(task_id="queued-for-capacity")
        self.assertEqual(task.status, "PENDING")
        self.assertEqual(task.metadata["admission_state"], "QUEUED")
        self.assertEqual(task.metadata["queue_state"], "QUEUED")
        self.assertEqual(
            task.metadata["queue_reason"],
            "Waiting for LensNode datasource sync capacity.",
        )
        self.assertIn("queue_heartbeat_at", task.metadata)

    def test_datasource_capacity_slots_are_atomic_and_idempotent(self):
        self.lensnode.labels = {"datasource_sync_capacity": 2}
        self.lensnode.save(update_fields=["labels"])
        for task_id in ["capacity-1", "capacity-2", "capacity-3"]:
            TaskExecution.objects.create(
                task_id=task_id,
                task_name="datasource_sync:capacity",
                module="lens_datasource",
                status="PENDING",
                metadata={
                    "datasource_uuid": str(self.datasource.uuid),
                    "lensnode_uuid": str(self.lensnode.uuid),
                },
            )

        self.assertTrue(_datasource_capacity_available(self.lensnode, "capacity-1"))
        self.assertTrue(_datasource_capacity_available(self.lensnode, "capacity-1"))
        self.assertTrue(_datasource_capacity_available(self.lensnode, "capacity-2"))
        self.assertFalse(_datasource_capacity_available(self.lensnode, "capacity-3"))
        self.assertEqual(
            cache.get(_datasource_capacity_slot_key(self.lensnode.uuid, 0)),
            "capacity-1",
        )
        self.assertEqual(
            cache.get(_datasource_capacity_slot_key(self.lensnode.uuid, 1)),
            "capacity-2",
        )

        release_datasource_lock(self.datasource.uuid, token="capacity-1")
        self.assertTrue(_datasource_capacity_available(self.lensnode, "capacity-3"))

    def test_datasource_capacity_is_capped_by_global_concurrency_limit(self):
        self.lensnode.labels = {"datasource_sync_capacity": 10}
        self.lensnode.save(update_fields=["labels"])
        GlobalSetting.objects.create(
            key="lens.datasource_sync.max_concurrent",
            value=2,
        )
        for index in range(3):
            task_id = f"capped-{index}"
            TaskExecution.objects.create(
                task_id=task_id,
                task_name="datasource_sync:capped",
                module="lens_datasource",
                status="PENDING",
                metadata={
                    "datasource_uuid": str(self.datasource.uuid),
                    "lensnode_uuid": str(self.lensnode.uuid),
                },
            )

        self.assertTrue(_datasource_capacity_available(self.lensnode, "capped-0"))
        self.assertTrue(_datasource_capacity_available(self.lensnode, "capped-1"))
        self.assertFalse(_datasource_capacity_available(self.lensnode, "capped-2"))

    def test_queue_never_drops_tasks_when_capacity_is_exhausted(self):
        self.lensnode.labels = {"datasource_sync_capacity": 1}
        self.lensnode.save(update_fields=["labels"])
        task_ids = [f"concurrent-queue-{index}" for index in range(8)]
        for task_id in task_ids:
            TaskExecution.objects.create(
                task_id=task_id,
                task_name="datasource_sync:concurrent",
                module="lens_datasource",
                status="PENDING",
                metadata={
                    "datasource_uuid": str(self.datasource.uuid),
                    "lensnode_uuid": str(self.lensnode.uuid),
                },
            )

        results = [
            _queue_datasource_task(task_id, "capacity wait")
            for task_id in task_ids
        ]

        queued = TaskExecution.objects.filter(
            task_id__in=task_ids,
            metadata__admission_state="QUEUED",
        ).count()
        failed = TaskExecution.objects.filter(
            task_id__in=task_ids,
            status="FAILURE",
        ).count()
        self.assertEqual(queued, len(task_ids))
        self.assertEqual(failed, 0)
        self.assertTrue(all(results))

    def test_format_byte_size_uses_adaptive_units(self):
        self.assertEqual(_format_byte_size(0), "0 B")
        self.assertEqual(_format_byte_size(512), "512 B")
        self.assertEqual(_format_byte_size(2048), "2.0 KB")
        self.assertEqual(_format_byte_size(12471006), "11.9 MB")
        self.assertEqual(_format_byte_size(3 * 1024**3), "3.0 GB")

    def test_format_duration_is_compact(self):
        self.assertEqual(_format_duration(0), "0s")
        self.assertEqual(_format_duration(45), "45s")
        self.assertEqual(_format_duration(90), "1m 30s")
        self.assertEqual(_format_duration(120), "2m")
        self.assertEqual(_format_duration(3600), "1h")
        self.assertEqual(_format_duration(5400), "1h 30m")

    def test_datasource_capacity_reclaims_revoked_task_slot(self):
        self.lensnode.labels = {"datasource_sync_capacity": 1}
        self.lensnode.save(update_fields=["labels"])
        stale_task = register_datasource_sync_task(
            self.datasource,
            "revoked-capacity-task",
            "manual",
        )
        stale_task.status = "REVOKED"
        stale_task.save(update_fields=["status"])
        cache.set(
            _datasource_capacity_slot_key(self.lensnode.uuid, 0),
            stale_task.task_id,
        )

        self.assertTrue(
            _datasource_capacity_available(self.lensnode, "replacement-task")
        )
        self.assertEqual(
            cache.get(_datasource_capacity_slot_key(self.lensnode.uuid, 0)),
            "replacement-task",
        )

    def test_complete_upload_releases_datasource_capacity_slot(self):
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
        )
        task = register_datasource_upload_task(
            datasource,
            "managed-upload-complete",
            "report.docx",
        )
        task.status = "STARTED"
        task.metadata.update(
            {
                "admission_state": "DISPATCHED",
                "admission_slot": 0,
                "admission_capacity": 1,
                "lensnode_connection_id": self.lensnode.connection_id,
            }
        )
        task.save(update_fields=["status", "metadata"])
        cache.set(
            _datasource_capacity_slot_key(self.lensnode.uuid, 0),
            task.task_id,
        )

        complete_datasource_upload_task(
            task.task_id,
            {"status": "success", "uploaded": 1},
            connection_id=self.lensnode.connection_id,
        )

        task.refresh_from_db()
        self.assertEqual(task.status, "SUCCESS")
        self.assertEqual(
            task.metadata.get("progress_message_code"),
            "datasource_upload_completed",
        )
        self.assertEqual(
            task.metadata.get("progress_message"),
            "Upload completed.",
        )
        self.assertIsNone(
            cache.get(_datasource_capacity_slot_key(self.lensnode.uuid, 0))
        )

    def test_complete_upload_persists_measured_storage_usage(self):
        """A finished upload records the measured storage usage."""

        datasource = DataSource.objects.create(
            name="Manual Upload",
            plugin_key="file_upload",
            source_type=DataSource.SourceType.UPLOAD,
            lensnode=self.lensnode,
        )
        item = datasource.items.create(
            name=datasource.name,
            source_type=datasource.source_type,
            storage_key=f"datasources/{datasource.uuid}/items/{uuid4()}",
        )
        task = register_datasource_upload_task(
            datasource,
            "upload-storage-usage",
            "report.pdf",
        )
        task.status = "STARTED"
        task.save(update_fields=["status"])

        complete_datasource_upload_task(
            task.task_id,
            {
                "status": "success",
                "uploaded": 1,
                "storage_usage": {
                    "raw_bytes": 2048,
                    "derived_bytes": 1024,
                    "total_bytes": 3072,
                    "status": "complete",
                    "measured_at": "2026-01-01T00:00:00+00:00",
                },
            },
            connection_id=self.lensnode.connection_id,
        )

        datasource.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(datasource.storage_usage["total_bytes"], 3072)
        self.assertEqual(item.storage_usage["derived_bytes"], 1024)

    def test_upload_task_streams_chunks_and_acks(self):
        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage

        datasource = DataSource.objects.create(
            name="Manual Upload",
            plugin_key="file_upload",
            source_type=DataSource.SourceType.UPLOAD,
            lensnode=self.lensnode,
        )
        content = b"x" * (DATASOURCE_UPLOAD_CHUNK_BYTES + 10)
        storage_name = default_storage.save(
            "datasource-uploads/chunked/report.pdf",
            ContentFile(content),
        )
        task = register_datasource_upload_task(
            datasource,
            "upload-chunked",
            "report.pdf",
            byte_size=len(content),
            metadata={
                "storage_name": storage_name,
                "upload_version": 1,
                "total_bytes": len(content),
            },
        )
        sent = []
        sent_sha256 = []

        def fake_begin(
            node, task_id, filename, total, sha256, upload_version=1
        ):
            sent_sha256.append(sha256)
            cache.set(
                datasource_upload_ready_key(task_id),
                {"offset": 0, "total_bytes": total, "duplicate": False},
            )
            return "request-1"

        def fake_send(node, task_id, offset, data):
            sent.append((offset, len(data)))
            cache.set(
                datasource_upload_ack_key(task_id),
                offset + len(data),
            )

        with (
            patch(
                "lens.tasks.dispatch_datasource_upload_begin",
                side_effect=fake_begin,
            ),
            patch(
                "lens.tasks.send_datasource_upload_chunk",
                side_effect=fake_send,
            ),
        ):
            datasource_upload_task(
                str(datasource.uuid),
                storage_name,
                "report.pdf",
                task_id=task.task_id,
            )

        self.assertTrue(sent)
        self.assertEqual(sent[0][0], 0)
        self.assertEqual(
            sum(length for _, length in sent),
            len(content),
        )
        self.assertEqual(sent_sha256, [hashlib.sha256(content).hexdigest()])
        task.refresh_from_db()
        self.assertEqual(task.status, "STARTED")
        default_storage.delete(storage_name)

    def test_upload_task_skips_duplicate_content(self):
        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage

        datasource = DataSource.objects.create(
            name="Manual Upload",
            plugin_key="file_upload",
            source_type=DataSource.SourceType.UPLOAD,
            lensnode=self.lensnode,
        )
        content = b"duplicate bytes"
        storage_name = default_storage.save(
            "datasource-uploads/duplicate/report.pdf",
            ContentFile(content),
        )
        task = register_datasource_upload_task(
            datasource,
            "upload-duplicate",
            "report.pdf",
            byte_size=len(content),
            metadata={
                "storage_name": storage_name,
                "upload_version": 1,
                "sha256": hashlib.sha256(content).hexdigest(),
                "total_bytes": len(content),
            },
        )

        def fake_begin(
            node, task_id, filename, total, sha256, upload_version=1
        ):
            cache.set(
                datasource_upload_ready_key(task_id),
                {
                    "offset": total,
                    "total_bytes": total,
                    "duplicate": True,
                    "duplicate_path": "report.pdf",
                },
            )
            return "request-1"

        with (
            patch(
                "lens.tasks.dispatch_datasource_upload_begin",
                side_effect=fake_begin,
            ),
            patch(
                "lens.tasks.send_datasource_upload_chunk"
            ) as send_chunk,
        ):
            datasource_upload_task(
                str(datasource.uuid),
                storage_name,
                "report.pdf",
                task_id=task.task_id,
            )

        send_chunk.assert_not_called()
        task.refresh_from_db()
        self.assertTrue(task.metadata.get("duplicate"))
        default_storage.delete(storage_name)

    def test_upload_task_requeues_when_node_unreachable(self):
        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage

        datasource = DataSource.objects.create(
            name="Manual Upload",
            plugin_key="file_upload",
            source_type=DataSource.SourceType.UPLOAD,
            lensnode=self.lensnode,
        )
        storage_name = default_storage.save(
            "datasource-uploads/unreachable/report.pdf",
            ContentFile(b"bytes"),
        )
        task = register_datasource_upload_task(
            datasource,
            "upload-unreachable",
            "report.pdf",
            byte_size=5,
            metadata={
                "storage_name": storage_name,
                "upload_version": 1,
                "sha256": hashlib.sha256(b"bytes").hexdigest(),
                "total_bytes": 5,
            },
        )

        with patch(
            "lens.tasks._begin_datasource_upload_transfer",
            return_value=None,
        ):
            datasource_upload_task(
                str(datasource.uuid),
                storage_name,
                "report.pdf",
                task_id=task.task_id,
            )

        task.refresh_from_db()
        self.assertEqual(task.status, "PENDING")
        self.assertEqual(task.metadata.get("admission_state"), "QUEUED")
        self.assertTrue(default_storage.exists(storage_name))
        default_storage.delete(storage_name)

    def test_upload_duplicate_does_not_downgrade_completed_task(self):
        """A late duplicate write must not revoke the terminal callback."""

        task = register_datasource_upload_task(
            self.datasource,
            "upload-duplicate-done",
            "report.pdf",
        )
        task.status = "STARTED"
        task.save(update_fields=["status"])
        complete_datasource_upload_task(
            task.task_id,
            {"status": "success", "duplicate": True},
        )
        task.refresh_from_db()
        self.assertEqual(task.status, "SUCCESS")
        self.assertEqual(
            task.metadata.get("progress_message_code"),
            "datasource_upload_duplicate",
        )

        updated = _update_upload_task_metadata(
            task.task_id,
            {
                "duplicate": True,
                "progress_message": "Duplicate file skipped.",
            },
        )

        self.assertFalse(updated)
        task.refresh_from_db()
        self.assertEqual(task.status, "SUCCESS")
        self.assertTrue(task.metadata["duplicate"])

    def test_update_upload_metadata_keeps_active_status(self):
        task = register_datasource_upload_task(
            self.datasource,
            "upload-active-meta",
            "report.pdf",
        )
        task.status = "STARTED"
        task.save(update_fields=["status"])

        updated = _update_upload_task_metadata(
            task.task_id,
            {"duplicate": True},
        )

        self.assertTrue(updated)
        task.refresh_from_db()
        self.assertEqual(task.status, "STARTED")
        self.assertTrue(task.metadata["duplicate"])

    def test_upload_ready_clears_orphan_marker(self):
        task = register_datasource_upload_task(
            self.datasource,
            "upload-ready",
            "report.pdf",
        )
        task.metadata.update(
            {
                "lensnode_connection_id": "old-connection",
                "datasource_orphan_confirmation_connection_id": "new-connection",
            }
        )
        task.save(update_fields=["metadata"])

        LensNodeConsumer._store_datasource_upload_ready(
            "upload-ready",
            {"offset": 5, "total_bytes": 10, "duplicate": False},
        )
        LensNodeConsumer._store_datasource_upload_ack(
            "upload-ready",
            {"offset": 7},
        )

        cached = cache.get(datasource_upload_ready_key("upload-ready"))
        self.assertEqual(cached["offset"], 5)
        self.assertEqual(
            cache.get(datasource_upload_ack_key("upload-ready")),
            7,
        )
        task.refresh_from_db()
        self.assertNotIn(
            "datasource_orphan_confirmation_connection_id",
            task.metadata,
        )

    def test_upload_ack_cache_failure_does_not_raise(self):
        """A cache hiccup while recording an ack must not crash the channel."""

        with patch(
            "lens.consumers.cache.set",
            side_effect=RuntimeError("redis down"),
        ):
            LensNodeConsumer._store_datasource_upload_ack(
                "upload-ack-fail",
                {"offset": 10},
            )
            LensNodeConsumer._store_datasource_upload_ready(
                "upload-ack-fail",
                {"offset": 10, "total_bytes": 20, "duplicate": False},
            )

    def test_upload_done_uses_upload_completion_handler(self):
        with (
            patch(
                "lens.tasks.resolve_datasource_upload_task_id",
                return_value="upload-task",
            ),
            patch("lens.tasks.complete_datasource_upload_task") as complete_upload,
            patch(
                "lens.tasks.complete_datasource_conversion_task"
            ) as complete_conversion,
        ):
            LensNodeConsumer._complete_datasource_upload_done(
                "upload-request",
                {"status": "success"},
                "connection",
            )

        complete_upload.assert_called_once_with(
            "upload-task",
            {"status": "success"},
            connection_id="connection",
        )
        complete_conversion.assert_not_called()

    def test_cleanup_stale_datasource_sync_releases_lock(self):
        GlobalSetting.objects.create(
            key="lens.datasource_sync.timeout_s",
            value="1",
        )
        task = TaskExecution.objects.create(
            task_id="stale-sync",
            task_name="datasource_sync:Repo Cache",
            module="lens_datasource",
            status="STARTED",
            started_at=timezone.now() - timedelta(seconds=2),
            metadata={
                "datasource_uuid": str(self.datasource.uuid),
                "lock_token": "stale-sync",
            },
        )
        acquire_datasource_lock(
            self.datasource.uuid,
            token="stale-sync",
            ttl_s=60,
        )

        with patch("lens.services.cancel_datasource_sync_on_lensnode") as cancel:
            result = cleanup_stale_datasource_sync_tasks()

        task.refresh_from_db()
        record = ScheduledTask.objects.get(
            task_type="source_sync",
            target_type="datasource",
            target_id=self.datasource.uuid,
        )
        self.assertEqual(result["failed"], 1)
        self.assertEqual(task.status, "FAILURE")
        self.assertEqual(task.error, "LENS_SOURCE_SYNC_TIMEOUT")
        self.assertEqual(record.last_status, "failed")
        self.assertEqual(record.last_error, "LENS_SOURCE_SYNC_TIMEOUT")
        cancel.assert_called_once_with(self.lensnode, "stale-sync")

        acquire_datasource_lock(
            self.datasource.uuid,
            token="new-sync",
            ttl_s=60,
        )
        release_datasource_lock(self.datasource.uuid, token="new-sync")

    def test_cleanup_legacy_running_datasource_task(self):
        GlobalSetting.objects.create(
            key="lens.datasource_sync.timeout_s", value="1"
        )
        task = TaskExecution.objects.create(
            task_id="legacy-running-sync",
            task_name="datasource_sync:legacy",
            module="lens_datasource",
            status="running",
            started_at=timezone.now() - timedelta(seconds=2),
            metadata={"datasource_uuid": str(self.datasource.uuid)},
        )
        with patch("lens.services.cancel_datasource_sync_on_lensnode"):
            result = cleanup_stale_datasource_sync_tasks()
        task.refresh_from_db()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(task.status, "FAILURE")
        self.assertEqual(task.error, "LENS_SOURCE_SYNC_TIMEOUT")

    def test_cleanup_stale_datasource_upload_marks_failure(self):
        GlobalSetting.objects.create(
            key="lens.datasource_upload.timeout_s",
            value="1",
        )
        task = TaskExecution.objects.create(
            task_id="stale-upload",
            task_name="datasource_upload:Managed Workspace",
            module="lens_datasource_upload",
            status="STARTED",
            started_at=timezone.now() - timedelta(seconds=2),
            metadata={
                "datasource_uuid": str(self.datasource.uuid),
                "lock_token": "stale-upload",
            },
        )
        acquire_datasource_lock(
            self.datasource.uuid,
            token="stale-upload",
            ttl_s=60,
        )

        with patch("lens.services.cancel_datasource_upload_on_lensnode") as cancel:
            result = cleanup_stale_datasource_sync_tasks()

        task.refresh_from_db()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(task.status, "FAILURE")
        self.assertEqual(task.error, "DATASOURCE_UPLOAD_TIMEOUT")
        cancel.assert_called_once_with(self.lensnode, "stale-upload")
        self.assertFalse(
            release_datasource_lock(
                self.datasource.uuid,
                token="stale-upload",
            )
        )

    def test_cleanup_stale_datasource_conversion_releases_lock(self):
        GlobalSetting.objects.create(
            key="lens.datasource_sync.timeout_s",
            value="1",
        )
        GlobalSetting.objects.create(
            key="lens.datasource_conversion.timeout_s",
            value="1",
        )
        datasource = DataSource.objects.create(
            name="Managed Snapshot",
            source_type=DataSource.SourceType.MANAGED_WORKSPACE,
            lensnode=self.lensnode,
            target_path="/workspace/restores/finance",
            last_conversion_status="STARTED",
        )
        task = TaskExecution.objects.create(
            task_id="stale-conversion",
            task_name="datasource_convert:Managed Snapshot",
            module="lens_datasource_conversion",
            status="STARTED",
            started_at=timezone.now() - timedelta(seconds=2),
            metadata={
                "datasource_uuid": str(datasource.uuid),
                "lock_token": "stale-conversion",
            },
        )
        acquire_datasource_lock(
            datasource.uuid,
            token="stale-conversion",
            ttl_s=60,
        )

        with patch("lens.services.cancel_datasource_conversion_on_lensnode") as cancel:
            result = cleanup_stale_datasource_sync_tasks()

        task.refresh_from_db()
        datasource.refresh_from_db()
        self.assertEqual(result["failed"], 0)
        self.assertEqual(task.status, "CANCELLING")
        self.assertEqual(task.error, "")
        self.assertEqual(datasource.last_conversion_status, "CANCELLING")
        self.assertIsNone(datasource.last_conversion_at)
        cancel.assert_called_once_with(self.lensnode, "stale-conversion")
        self.assertFalse(
            ScheduledTask.objects.filter(
                target_type="datasource",
                target_id=datasource.uuid,
            ).exists()
        )

        complete_datasource_conversion_task(
            task.task_id,
            {
                "status": "cancelled",
                "error": "DATASOURCE_CONVERSION_TIMEOUT",
                "completion_reason": "DATASOURCE_CONVERSION_TIMEOUT",
                "stop_confirmation_source": "lensnode_callback",
            },
        )

        task.refresh_from_db()
        datasource.refresh_from_db()
        self.assertEqual(task.status, "REVOKED")
        self.assertEqual(task.error, "DATASOURCE_CONVERSION_TIMEOUT")
        self.assertEqual(datasource.last_conversion_status, "REVOKED")
        self.assertIsNotNone(datasource.last_conversion_at)

        acquire_datasource_lock(
            datasource.uuid,
            token="new-conversion",
            ttl_s=60,
        )
        release_datasource_lock(
            datasource.uuid,
            token="new-conversion",
        )

    def test_startup_cleanup_keeps_fresh_datasource_sync_running(self):
        GlobalSetting.objects.create(
            key="lens.datasource_sync.timeout_s",
            value="60",
        )
        task = TaskExecution.objects.create(
            task_id="fresh-sync",
            task_name="datasource_sync:Repo Cache",
            module="lens_datasource",
            status="STARTED",
            started_at=timezone.now(),
            metadata={
                "datasource_uuid": str(self.datasource.uuid),
                "lock_token": "fresh-sync",
                "completion_source": "lensnode_callback",
            },
        )
        acquire_datasource_lock(
            self.datasource.uuid,
            token="fresh-sync",
            ttl_s=60,
        )

        with patch("lens.services.cancel_datasource_sync_on_lensnode") as cancel:
            result = cleanup_stale_datasource_sync_tasks(startup=True)

        task.refresh_from_db()
        self.assertEqual(result["failed"], 0)
        self.assertEqual(task.status, "STARTED")
        cancel.assert_not_called()
        self.assertFalse(
            release_datasource_lock(
                self.datasource.uuid,
                token="other-sync",
            )
        )
        release_datasource_lock(self.datasource.uuid, token="fresh-sync")

    def test_cleanup_releases_completed_datasource_sync_lock(self):
        GlobalSetting.objects.create(
            key="lens.datasource_sync.timeout_s",
            value="60",
        )
        TaskExecution.objects.create(
            task_id="timed-out-sync",
            task_name="datasource_sync:Repo Cache",
            module="lens_datasource",
            status="FAILURE",
            finished_at=timezone.now(),
            metadata={
                "datasource_uuid": str(self.datasource.uuid),
                "lock_token": "timed-out-sync",
            },
        )
        acquire_datasource_lock(
            self.datasource.uuid,
            token="timed-out-sync",
            ttl_s=60,
        )

        with patch("lens.services.cancel_datasource_sync_on_lensnode") as cancel:
            result = cleanup_stale_datasource_sync_tasks()

        self.assertEqual(result["failed"], 0)
        self.assertEqual(result["locks_released"], 1)
        cancel.assert_called_once_with(self.lensnode, "timed-out-sync")
        acquire_datasource_lock(
            self.datasource.uuid,
            token="new-sync",
            ttl_s=60,
        )
        release_datasource_lock(self.datasource.uuid, token="new-sync")

    def test_cleanup_requeues_stale_queued_upload(self):
        task = register_datasource_upload_task(
            self.datasource,
            "queued-upload",
            "report.zip",
            metadata={"storage_name": "datasource-uploads/x/report.zip"},
        )
        metadata = dict(task.metadata or {})
        metadata.update(
            {
                "admission_state": "QUEUED",
                "queue_state": "QUEUED",
                "queue_heartbeat_at": (
                    timezone.now() - timedelta(minutes=5)
                ).isoformat(),
            }
        )
        task.metadata = metadata
        task.save(update_fields=["metadata"])

        with patch("lens.tasks.datasource_upload_task.apply_async") as requeue:
            result = cleanup_stale_datasource_sync_tasks()

        requeue.assert_called_once_with(
            args=[
                str(self.datasource.uuid),
                "datasource-uploads/x/report.zip",
                "report.zip",
            ],
            kwargs={"task_id": "queued-upload"},
        )
        self.assertEqual(result["requeued"], 1)
        task.refresh_from_db()
        self.assertGreater(
            task.metadata["queue_heartbeat_at"],
            (timezone.now() - timedelta(minutes=1)).isoformat(),
        )

    def test_cleanup_expires_queued_task_even_with_live_heartbeat(self):
        task = register_datasource_upload_task(
            self.datasource,
            "long-queued-upload",
            "report.zip",
            metadata={"storage_name": "datasource-uploads/x/report.zip"},
        )
        metadata = dict(task.metadata or {})
        metadata.update(
            {
                "admission_state": "QUEUED",
                "queue_state": "QUEUED",
                "queue_heartbeat_at": (
                    timezone.now() - timedelta(seconds=1)
                ).isoformat(),
            }
        )
        task.metadata = metadata
        task.created_at = timezone.now() - timedelta(minutes=11)
        task.save(update_fields=["metadata", "created_at"])

        with patch("lens.tasks.datasource_upload_task.apply_async") as requeue:
            cleanup_stale_datasource_sync_tasks()

        task.refresh_from_db()
        self.assertEqual(task.status, "FAILURE")
        self.assertEqual(task.error, "DATASOURCE_QUEUE_TIMEOUT")
        self.assertIsNotNone(task.finished_at)
        requeue.assert_not_called()

    def test_requeue_does_not_overwrite_concurrent_dispatch_state(self):
        from lens.tasks import _mark_datasource_task_dispatched, _requeue_stale_queued_datasource_tasks

        task = register_datasource_upload_task(
            self.datasource, "concurrent-upload", "report.zip",
            metadata={"storage_name": "datasource-uploads/x/report.zip", "filename": "report.zip"},
        )
        _queue_datasource_task(task.task_id, "waiting")
        task.refresh_from_db()
        metadata = dict(task.metadata)
        metadata["queue_heartbeat_at"] = (timezone.now() - timedelta(minutes=1)).isoformat()
        task.metadata = metadata
        task.save(update_fields=["metadata"])
        publishing = threading.Event()
        release_publish = threading.Event()
        dispatch_started = threading.Event()

        def publish(*args, **kwargs):
            publishing.set()
            if not release_publish.wait(5):
                raise RuntimeError("dispatch did not reach the lock")

        def requeue():
            close_old_connections()
            try:
                return _requeue_stale_queued_datasource_tasks(timezone.now())
            finally:
                close_old_connections()

        def dispatch():
            close_old_connections()
            try:
                dispatch_started.set()
                _mark_datasource_task_dispatched(task.task_id)
            finally:
                close_old_connections()

        with patch("lens.tasks.datasource_upload_task.apply_async", side_effect=publish):
            with ThreadPoolExecutor(max_workers=2) as executor:
                retry = executor.submit(requeue)
                self.assertTrue(publishing.wait(5))
                admitted = executor.submit(dispatch)
                self.assertTrue(dispatch_started.wait(5))
                release_publish.set()
                self.assertEqual(retry.result(timeout=10), 1)
                admitted.result(timeout=10)
        task.refresh_from_db()
        self.assertEqual(task.metadata["queue_state"], "DISPATCHED")
        self.assertEqual(task.metadata["admission_state"], "DISPATCHED")

    def test_cleanup_revokes_abandoned_chunked_upload(self):
        task = register_datasource_upload_task(
            self.datasource,
            "abandoned-upload",
            "report.pdf",
            metadata={
                "storage_name": "datasource-uploads/x/report.pdf",
                "chunked_session": True,
            },
        )
        TaskExecution.objects.filter(task_id=task.task_id).update(
            created_at=timezone.now() - timedelta(days=2)
        )

        with patch("lens.tasks._delete_upload_storage") as delete:
            cleaned = cleanup_abandoned_upload_tasks()

        self.assertEqual(cleaned, 1)
        delete.assert_called_once()
        task.refresh_from_db()
        self.assertEqual(task.status, "REVOKED")
        self.assertEqual(task.error, "DATASOURCE_UPLOAD_ABANDONED")

    def test_cleanup_keeps_enqueued_and_single_shot_uploads(self):
        enqueued = register_datasource_upload_task(
            self.datasource,
            "enqueued-upload",
            "report.pdf",
            metadata={
                "storage_name": "datasource-uploads/x/enqueued.pdf",
                "chunked_session": True,
                "upload_enqueued": True,
            },
        )
        single_shot = register_datasource_upload_task(
            self.datasource,
            "single-shot-upload",
            "report.pdf",
            metadata={"storage_name": "datasource-uploads/x/shot.pdf"},
        )
        TaskExecution.objects.filter(
            task_id__in=[enqueued.task_id, single_shot.task_id]
        ).update(created_at=timezone.now() - timedelta(days=2))

        cleaned = cleanup_abandoned_upload_tasks()

        self.assertEqual(cleaned, 0)
        enqueued.refresh_from_db()
        single_shot.refresh_from_db()
        self.assertEqual(enqueued.status, "PENDING")
        self.assertEqual(single_shot.status, "PENDING")

    def test_dispatch_pending_upload_retries_broker_failure(self):
        task = register_datasource_upload_task(
            self.datasource,
            "pending-dispatch-upload",
            "report.pdf",
            metadata={
                "storage_name": "datasource-uploads/x/report.pdf",
                "chunked_session": True,
                "upload_dispatch_pending": True,
                "queue_started_at": timezone.now().isoformat(),
            },
        )

        with patch(
            "lens.tasks.datasource_upload_task.apply_async"
        ) as apply_async:
            dispatched = dispatch_pending_uploads()
            self.assertEqual(dispatch_pending_uploads(), 0)

        self.assertEqual(dispatched, 1)
        apply_async.assert_called_once_with(
            args=[
                str(self.datasource.uuid),
                "datasource-uploads/x/report.pdf",
                "report.pdf",
            ],
            task_id=task.task_id,
            retry=False,
        )
        task.refresh_from_db()
        self.assertFalse(task.metadata["upload_dispatch_pending"])
        self.assertTrue(task.metadata["upload_enqueued"])

    def test_dispatch_failure_keeps_completed_upload_for_retry(self):
        task = register_datasource_upload_task(
            self.datasource,
            "dispatch-failure-upload",
            "report.pdf",
            metadata={
                "storage_name": "datasource-uploads/x/report.pdf",
                "chunked_session": True,
                "upload_dispatch_pending": True,
                "queue_started_at": timezone.now().isoformat(),
            },
        )
        TaskExecution.objects.filter(pk=task.pk).update(
            created_at=timezone.now() - timedelta(days=2)
        )
        with patch(
            "lens.tasks.datasource_upload_task.apply_async",
            side_effect=RuntimeError("broker unavailable"),
        ), patch("lens.tasks._delete_upload_storage") as delete:
            self.assertEqual(dispatch_pending_uploads(), 0)
            self.assertEqual(cleanup_abandoned_upload_tasks(), 0)
            delete.assert_not_called()
        task.refresh_from_db()
        self.assertTrue(task.metadata["upload_dispatch_pending"])
        self.assertEqual(task.status, "PENDING")
        with patch("lens.tasks.datasource_upload_task.apply_async"):
            self.assertEqual(dispatch_pending_uploads(), 1)

    def test_cleanup_fails_queued_task_with_dead_heartbeat(self):
        task = register_datasource_upload_task(
            self.datasource,
            "dead-queued-upload",
            "report.zip",
            metadata={"storage_name": "datasource-uploads/x/report.zip"},
        )
        metadata = dict(task.metadata or {})
        metadata.update(
            {
                "admission_state": "QUEUED",
                "queue_state": "QUEUED",
                "queue_heartbeat_at": (
                    timezone.now() - timedelta(hours=2)
                ).isoformat(),
            }
        )
        task.metadata = metadata
        task.created_at = timezone.now() - timedelta(hours=3)
        task.save(update_fields=["metadata", "created_at"])

        with (
            patch("lens.tasks.datasource_upload_task.apply_async") as requeue,
            patch(
                "lens.services.cancel_datasource_upload_on_lensnode"
            ) as cancel,
        ):
            cleanup_stale_datasource_sync_tasks()

        task.refresh_from_db()
        self.assertEqual(task.status, "FAILURE")
        self.assertEqual(task.error, "DATASOURCE_QUEUE_TIMEOUT")
        requeue.assert_not_called()
        cancel.assert_not_called()

    def test_cleanup_fails_queued_task_for_missing_datasource(self):
        task = register_datasource_upload_task(
            self.datasource,
            "queued-missing-ds",
            "report.zip",
            metadata={"storage_name": "datasource-uploads/missing/report.zip"},
        )
        metadata = dict(task.metadata or {})
        metadata.update(
            {
                "datasource_uuid": str(uuid4()),
                "admission_state": "QUEUED",
                "queue_heartbeat_at": (
                    timezone.now() - timedelta(minutes=5)
                ).isoformat(),
            }
        )
        task.metadata = metadata
        task.save(update_fields=["metadata"])

        with patch("lens.tasks.datasource_upload_task.apply_async") as requeue:
            cleanup_stale_datasource_sync_tasks()

        requeue.assert_not_called()
        task.refresh_from_db()
        self.assertEqual(task.status, "FAILURE")
        self.assertEqual(task.error, "DATASOURCE_NOT_FOUND")

    def test_cleanup_finalizes_stuck_cancelling_task(self):
        task = register_datasource_sync_task(
            self.datasource,
            "stuck-cancel",
            "manual",
        )
        task.status = "CANCELLING"
        metadata = dict(task.metadata or {})
        metadata.update(
            {
                "lock_token": task.task_id,
                "admission_state": "DISPATCHED",
                "manual_revoked_at": (
                    timezone.now() - timedelta(minutes=5)
                ).isoformat(),
            }
        )
        task.metadata = metadata
        task.save(update_fields=["status", "metadata"])
        acquire_datasource_lock(
            self.datasource.uuid,
            token=task.task_id,
            ttl_s=60,
        )

        with patch(
            "lens.services.cancel_datasource_sync_on_lensnode"
        ) as cancel:
            result = cleanup_stale_datasource_sync_tasks()

        task.refresh_from_db()
        self.assertEqual(result["cancel_confirmed"], 1)
        self.assertEqual(task.status, "REVOKED")
        self.assertEqual(task.error, "DATASOURCE_SYNC_CANCELLED")
        self.assertEqual(
            task.metadata["stop_confirmation_source"],
            "cancel_grace_expired",
        )
        self.assertIsNone(
            cache.get(f"lens:datasource-sync:{self.datasource.uuid}")
        )
        cancel.assert_called_once_with(self.lensnode, "stuck-cancel")

    def test_acquire_datasource_lock_recovers_completed_owner_lock(self):
        TaskExecution.objects.create(
            task_id="completed-sync",
            task_name="datasource_sync:Repo Cache",
            module="lens_datasource",
            status="REVOKED",
            metadata={
                "datasource_uuid": str(self.datasource.uuid),
                "lock_token": "completed-sync",
            },
        )
        acquire_datasource_lock(
            self.datasource.uuid,
            token="completed-sync",
            ttl_s=60,
        )

        acquire_datasource_lock(
            self.datasource.uuid,
            token="new-sync",
            ttl_s=60,
        )
        release_datasource_lock(self.datasource.uuid, token="new-sync")

    def test_acquire_datasource_lock_recovers_ownerless_lock(self):
        acquire_datasource_lock(
            self.datasource.uuid,
            token="missing-owner",
            ttl_s=60,
        )

        acquire_datasource_lock(
            self.datasource.uuid,
            token="new-sync",
            ttl_s=60,
        )
        release_datasource_lock(self.datasource.uuid, token="new-sync")

    def test_source_sync_task_dispatches_feishu_datasource(self):
        self.datasource.source_type = DataSource.SourceType.FEISHU
        self.datasource.config = {
            "app_token": "app-token",
            "doc_ids": ["doc-1", "doc-2"],
        }
        self.datasource.save(update_fields=["source_type", "config"])

        with patch("lens.tasks.dispatch_datasource_sync_async") as dispatch:
            dispatch.return_value = "request-1"
            synced = source_sync_task(str(self.datasource.uuid))

        self.assertEqual(synced, 0)
        dispatch.assert_called_once()

    def test_lensnode_health_marks_stale_lensnodes_offline(self):
        self.lensnode.status = LensNode.Status.ONLINE
        self.lensnode.last_heartbeat_at = timezone.now() - timedelta(seconds=120)
        self.lensnode.save(update_fields=["status", "last_heartbeat_at"])

        with patch(
            "lens.services.schedule_lensnode_disconnect_grace_check"
        ) as schedule_check:
            marked = lensnode_health_task()

        self.lensnode.refresh_from_db()
        self.assertEqual(marked, 1)
        self.assertEqual(self.lensnode.status, LensNode.Status.OFFLINE)
        self.assertIsNotNone(self.lensnode.disconnected_at)
        schedule_check.assert_called_once()
        self.assertEqual(
            str(schedule_check.call_args.args[0]),
            str(self.lensnode.uuid),
        )

    def test_lensnode_health_marks_command_unresponsive_node(self):
        self.lensnode.status = LensNode.Status.ONLINE
        self.lensnode.last_heartbeat_at = timezone.now()
        self.lensnode.labels = {"health_probe_v1": True}
        self.lensnode.save(
            update_fields=["status", "last_heartbeat_at", "labels"]
        )

        with patch("lens.tasks._probe_lensnode", return_value=False):
            marked = lensnode_health_task()

        self.lensnode.refresh_from_db()
        self.assertEqual(marked, 1)
        self.assertEqual(self.lensnode.status, LensNode.Status.UNRESPONSIVE)

    def test_lensnode_health_recovers_command_responsive_node(self):
        self.lensnode.status = LensNode.Status.UNRESPONSIVE
        self.lensnode.last_heartbeat_at = timezone.now()
        self.lensnode.labels = {"health_probe_v1": True}
        self.lensnode.save(
            update_fields=["status", "last_heartbeat_at", "labels"]
        )

        with patch("lens.tasks._probe_lensnode", return_value=True):
            marked = lensnode_health_task()

        self.lensnode.refresh_from_db()
        self.assertEqual(marked, 1)
        self.assertEqual(self.lensnode.status, LensNode.Status.ONLINE)

    def test_lensnode_health_keeps_legacy_node_online(self):
        self.lensnode.status = LensNode.Status.ONLINE
        self.lensnode.last_heartbeat_at = timezone.now()
        self.lensnode.labels = {}
        self.lensnode.save(
            update_fields=["status", "last_heartbeat_at", "labels"]
        )

        with patch("lens.tasks._probe_lensnode") as probe:
            marked = lensnode_health_task()

        self.lensnode.refresh_from_db()
        self.assertEqual(marked, 0)
        self.assertEqual(self.lensnode.status, LensNode.Status.ONLINE)
        probe.assert_not_called()

    def test_register_periodic_tasks_adds_lens_entries(self):
        TASK_REGISTRY.clear()

        register_periodic_tasks()

        self.assertEqual(
            ScheduledTask.objects.filter(
                task_type="lensnode_cleanup",
                target_type=None,
            ).count(),
            1,
        )
        self.assertEqual(
            ScheduledTask.objects.filter(
                task_type="lensnode_health",
                target_type=None,
            ).count(),
            1,
        )
        self.assertGreaterEqual(len(TASK_REGISTRY), 4)

    def test_register_periodic_tasks_uses_global_interval_settings(self):
        GlobalSetting.objects.create(
            key="lensnode_cleanup.interval_seconds",
            value=1800,
        )
        GlobalSetting.objects.create(
            key="lensnode_health.interval_seconds",
            value=120,
        )
        GlobalSetting.objects.create(
            key="run_retention.interval_seconds",
            value=7200,
        )

        TASK_REGISTRY.clear()
        discover_and_register()

        cleanup = PeriodicTask.objects.get(name="lens-lensnode-cleanup")
        health = PeriodicTask.objects.get(name="lens-lensnode-health")
        retention = PeriodicTask.objects.get(name="lens-run-retention")

        self.assertEqual(cleanup.interval.every, 1800)
        self.assertEqual(health.interval.every, 120)
        self.assertEqual(retention.interval.every, 7200)

    def test_datasource_periodic_task_updates_existing_beat_row(self):
        record = ensure_datasource_periodic_task(self.datasource)
        task = PeriodicTask.objects.get(pk=record.periodic_task_ref)
        task.enabled = False
        task.save(update_fields=["enabled"])

        self.datasource.sync_policy = {"interval_seconds": 600}
        self.datasource.save(update_fields=["sync_policy", "updated_at"])

        ensure_datasource_periodic_task(self.datasource)

        task.refresh_from_db()
        self.assertTrue(task.enabled)
        self.assertEqual(task.interval.every, 600)
        self.assertEqual(task.interval.period, "seconds")
        self.assertEqual(task.task, "lens.source_sync")
        self.assertEqual(task.args, f'["{self.datasource.uuid}"]')
        self.assertEqual(task.queue, "lens")

    def test_datasource_periodic_task_supports_crontab_policy(self):
        self.datasource.sync_policy = {
            "mode": "crontab",
            "cron": "0 2 * * *",
            "timezone": "Asia/Shanghai",
        }
        self.datasource.save(update_fields=["sync_policy", "updated_at"])

        record = ensure_datasource_periodic_task(self.datasource)

        task = PeriodicTask.objects.get(pk=record.periodic_task_ref)
        self.assertIsNone(task.interval_id)
        self.assertIsNotNone(task.crontab_id)
        self.assertEqual(task.crontab.minute, "0")
        self.assertEqual(task.crontab.hour, "2")
        self.assertEqual(str(task.crontab.timezone), "Asia/Shanghai")

    def test_discover_and_register_reconciles_datasource_beat_row(self):
        record = ensure_datasource_periodic_task(self.datasource)
        task = PeriodicTask.objects.get(pk=record.periodic_task_ref)
        task.enabled = False
        task.save(update_fields=["enabled"])
        self.datasource.sync_policy = {"interval_seconds": 600}
        self.datasource.save(update_fields=["sync_policy", "updated_at"])

        discover_and_register()

        task.refresh_from_db()
        self.assertTrue(task.enabled)
        self.assertEqual(task.interval.every, 600)

    def test_discover_and_register_backfills_periodic_task_refs(self):
        discover_and_register()

        task_types = {
            "lensnode_cleanup",
            "lensnode_health",
            "run_retention",
            "source_sync",
        }
        tasks = ScheduledTask.objects.filter(task_type__in=task_types)
        self.assertTrue(tasks.exists())
        self.assertFalse(tasks.filter(periodic_task_ref__isnull=True).exists())

    def _local_git_repo(self):
        """Create a temporary git repo for source sync tests."""

        import shutil
        import subprocess
        import tempfile

        @contextmanager
        def repo_context():
            root = Path(tempfile.mkdtemp(prefix="lens-git-source-"))
            try:
                subprocess.run(
                    ["git", "init", "-b", "main"],
                    cwd=root,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                subprocess.run(
                    ["git", "config", "user.email", "lens@example.com"],
                    cwd=root,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                subprocess.run(
                    ["git", "config", "user.name", "Lens Test"],
                    cwd=root,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                (root / "README.md").write_text("hello lens\n")
                subprocess.run(
                    ["git", "add", "README.md"],
                    cwd=root,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                subprocess.run(
                    ["git", "commit", "-m", "Initial commit"],
                    cwd=root,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                yield str(root)
            finally:
                shutil.rmtree(root, ignore_errors=True)

        return repo_context()

    def _target_path(self):
        """Create an empty target path value for source sync tests."""

        import shutil
        import tempfile

        @contextmanager
        def target_context():
            root = Path(tempfile.mkdtemp(prefix="lens-target-"))
            target = root / "cache"
            try:
                yield str(target)
            finally:
                shutil.rmtree(root, ignore_errors=True)

        return target_context()
