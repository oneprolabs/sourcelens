"""ACP runtime selection is private and frozen at Run submission."""

from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory, TestCase, override_settings
from rest_framework.exceptions import ValidationError

from lens.assistant_runtime import AssistantRuntimeUpdateSerializer
from lens.models import Assistant, LensNode, Message, Run, RunExecution, Session
from lens.services import LensNodeDispatchError, select_execution_lensnode


class AssistantACPTests(TestCase):
    def test_public_assistant_cannot_enable_acp(self):
        assistant = Assistant(
            visibility=Assistant.Visibility.PUBLIC,
            capability=Assistant.Capability.CODE_ANALYSIS,
        )
        serializer = AssistantRuntimeUpdateSerializer(
            assistant, data={"updated_at": "2026-12-06T00:00:00Z", "use_acp": True}
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn("use_acp", serializer.errors)

    def test_default_runtime_does_not_require_acp_node_capability(self):
        assistant = Assistant(capability=Assistant.Capability.CODE_ANALYSIS)
        self.assertFalse(assistant.use_acp)

    def test_private_general_chat_uses_acp_node_capability(self):
        node = LensNode.objects.create(
            name="ACP node", labels={"acp_code_qa_v1": True},
        )
        assistant = Assistant(
            visibility=Assistant.Visibility.PRIVATE,
            capability=Assistant.Capability.GENERAL_CHAT, use_acp=True, lensnode=node,
        )
        self.assertTrue(assistant.can_use_acp)
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_RUNTIME_UNAVAILABLE"):
            select_execution_lensnode(assistant)

        node.labels["acp_general_chat_v1"] = True
        node.save(update_fields=["labels"])
        self.assertEqual(select_execution_lensnode(assistant), node)

    def test_bound_acp_assistant_cannot_fall_back_to_legacy_node(self):
        node = LensNode.objects.create(name="Legacy ACP test node")
        assistant = Assistant(capability=Assistant.Capability.CODE_ANALYSIS, use_acp=True, lensnode=node)
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_RUNTIME_UNAVAILABLE"):
            select_execution_lensnode(assistant)

    def test_rollback_refuses_enabled_assistants(self):
        Assistant.objects.create(slug="acp-enabled", capability=Assistant.Capability.CODE_ANALYSIS, use_acp=True)

        with self.assertRaisesMessage(CommandError, "Turn off ACP"):
            call_command("configure_acp", "prepare-rollback")

    def test_rollback_refuses_live_acp_runs_even_after_switch_is_off(self):
        assistant = Assistant.objects.create(slug="acp-off", capability=Assistant.Capability.CODE_ANALYSIS)
        user = get_user_model().objects.create_user(username="acp-drain", email="acp-drain@example.com")
        session = Session.objects.create(assistant=assistant, user=user)
        message = Message.objects.create(session=session, role=Message.Role.USER, sequence=1)
        node = LensNode.objects.create(name="ACP drain test node")
        run = Run.objects.create(session=session, input_message=message, status=Run.Status.RUNNING)
        RunExecution.objects.create(run=run, lensnode=node, task="code_analysis", runtime_snapshot={"use_acp": True})

        with self.assertRaisesMessage(CommandError, "Wait for ACP runs"):
            call_command("configure_acp", "prepare-rollback")
        run.status = Run.Status.DONE
        run.save(update_fields=["status"])
        call_command("configure_acp", "prepare-rollback")

    def test_prepared_rollback_blocks_new_opt_ins(self):
        assistant = Assistant.objects.create(
            slug="acp-disabled",
            capability=Assistant.Capability.CODE_ANALYSIS,
            agent_model_ref=uuid4(),
        )
        call_command("configure_acp", "prepare-rollback")
        serializer = AssistantRuntimeUpdateSerializer(
            assistant, data={"updated_at": assistant.updated_at.isoformat(), "use_acp": True}
        )
        serializer.is_valid(raise_exception=True)
        with self.assertRaisesMessage(ValidationError, "ACP opt-in is disabled"):
            serializer.save()
        assistant.refresh_from_db()
        self.assertFalse(assistant.use_acp)

    @override_settings(LENS_ACP_OPT_IN_DEFAULT=False)
    def test_blue_green_requires_explicit_opt_in_enablement(self):
        assistant = Assistant.objects.create(
            slug="acp-blue-green",
            capability=Assistant.Capability.CODE_ANALYSIS,
            agent_model_ref=uuid4(),
        )
        request = RequestFactory().patch("/")
        request.user = get_user_model().objects.create_user(username="acp-admin", email="acp-admin@example.com")
        data = {"updated_at": assistant.updated_at.isoformat(), "use_acp": True}
        serializer = AssistantRuntimeUpdateSerializer(assistant, data=data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        with self.assertRaisesMessage(ValidationError, "ACP opt-in is disabled"):
            serializer.save()

        call_command("configure_acp", "enable")
        serializer.save()
        assistant.refresh_from_db()
        self.assertTrue(assistant.use_acp)
