"""ACP runtime selection is private and frozen at Run submission."""

from django.test import TestCase

from lens.assistant_runtime import AssistantRuntimeUpdateSerializer
from lens.models import Assistant, LensNode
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

    def test_bound_acp_assistant_cannot_fall_back_to_legacy_node(self):
        node = LensNode.objects.create(name="Legacy ACP test node")
        assistant = Assistant(capability=Assistant.Capability.CODE_ANALYSIS, use_acp=True, lensnode=node)
        with self.assertRaisesMessage(LensNodeDispatchError, "ACP_RUNTIME_UNAVAILABLE"):
            select_execution_lensnode(assistant)
