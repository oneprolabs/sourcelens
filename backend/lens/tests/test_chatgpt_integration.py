"""Exercise the connector's read-only runtime dispatch and budgets."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from lens.execution import _lensnode_dispatch
from lens.models import Assistant, LensNode, Message, Run, RunExecution, Session
from lens.services import (
    LensNodeDispatchError,
    create_execution_run,
    create_run_execution_snapshot,
    dispatch_run_to_lensnode,
)


class ChatGPTProtocolTests(TestCase):
    """Test the connector's internal execution policy before exposing its routes."""

    def test_worker_preserves_the_read_only_execution_snapshot(self):
        """A read-only run must never reload grants for plugins or skills."""
        user = get_user_model().objects.create_user(username="dispatch-member")
        node = LensNode.objects.create(
            name="Dispatch node",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            labels={"chatgpt_read_only_v1": True},
            tasks=[{"name": "general_chat"}],
        )
        assistant = Assistant.objects.create(name="Dispatch", slug="dispatch", lensnode=node)
        session = Session.objects.create(assistant=assistant, user=user, source=Session.Source.CHATGPT)
        message = Message.objects.create(session=session, sequence=1, role=Message.Role.USER, content="Question")
        run = Run.objects.create(session=session, lensnode=node, input_message=message, status=Run.Status.RUNNING)
        execution = RunExecution.objects.create(
            run=run, lensnode=node, task="general_chat", runtime_snapshot={"chatgpt_read_only_v1": True}
        )

        with (
            patch("lens.execution.build_loaded_plugins", return_value=[{"name": "private-plugin"}]),
            patch("lens.execution.build_loaded_skills", return_value=[{"name": "private-skill"}]),
            patch("lens.execution.dispatch_run_to_lensnode") as dispatch,
        ):
            _lensnode_dispatch({"run": run})

        dispatch.assert_called_once()
        execution.refresh_from_db()
        self.assertEqual(execution.loaded_plugins, [])
        self.assertEqual(execution.loaded_skills, [])
        self.assertEqual(execution.loaded_mcps, [])

    def test_chatgpt_uses_its_read_only_runtime_for_an_acp_assistant(self):
        """An ACP opt-in for web chat must not change the connector's runtime."""
        user = get_user_model().objects.create_user(username="acp-connector-member")
        node = LensNode.objects.create(
            name="Read-only connector node",
            status=LensNode.Status.ONLINE,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            labels={"chatgpt_read_only_v1": True},
        )
        assistant = Assistant.objects.create(
            slug="acp-connector",
            lensnode=node,
            capability=Assistant.Capability.CODE_ANALYSIS,
            use_acp=True,
        )
        session = Session.objects.create(assistant=assistant, user=user, source=Session.Source.CHATGPT)

        run = create_execution_run(session, "Question", enqueue=False)

        execution = run.execution
        self.assertIs(execution.runtime_snapshot["chatgpt_read_only_v1"], True)
        self.assertNotIn("use_acp", execution.runtime_snapshot)
        execution.runtime_snapshot["use_acp"] = True
        execution.save(update_fields=["runtime_snapshot"])
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_RUNTIME_UNAVAILABLE"):
            dispatch_run_to_lensnode(run, "Question")

    def test_chatgpt_execution_budget_respects_lower_assistant_limits(self):
        """Connector ceilings cap higher budgets without replacing lower ones."""
        user = get_user_model().objects.create_user(username="budget-member")
        node = LensNode.objects.create(name="Budget node")
        for configured, expected in (
            ((5000, 5, 3), (5000, 5, 3)),
            ((50000, 50, 30), (20000, 15, 20)),
            ((0, 0, 0), (20000, 15, 20)),
        ):
            with self.subTest(configured=configured):
                tokens, turns, calls = configured
                assistant = Assistant.objects.create(
                    name="Budget",
                    slug=f"budget-{tokens}",
                    lensnode=node,
                    settings={
                        "execution_budget": {"max_tokens": tokens, "max_agent_turns": turns},
                        "tool_budget": {"max_calls": calls},
                    },
                )
                session = Session.objects.create(assistant=assistant, user=user, source=Session.Source.CHATGPT)
                message = Message.objects.create(session=session, sequence=1, role=Message.Role.USER, content="Question")
                run = Run.objects.create(session=session, lensnode=node, input_message=message)
                execution = create_run_execution_snapshot(run, chatgpt_read_only=True)

                self.assertEqual(
                    (
                        execution.token_budget_max_tokens,
                        execution.runtime_snapshot["max_agent_turns"],
                        execution.runtime_snapshot["tool_budget"]["max_calls"],
                    ),
                    expected,
                )
                self.assertEqual(execution.token_budget_final_reserve_tokens, expected[0] // 5)
                self.assertEqual(execution.token_budget_profile, "standard")
