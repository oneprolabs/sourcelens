"""Trusted LensNode agent factories and compatibility with legacy Run frames."""

from dataclasses import dataclass
from typing import Callable, Mapping, Protocol

from .acp_runtime import LensACPRuntime
from .agent_runtime import LensDeepAgentRuntime

DEEP_AGENTS_RUNTIME = "deep-agents"
CODEX_RUNTIME = "codex"


class AgentRuntime(Protocol):
    """Consume one Run and its host lifecycle callbacks."""

    async def answer(
        self, command, *, emit_progress, emit_output, on_activity, cancel_event, wrapup_event,
        on_checkpoint_ready=None,
    ) -> dict:
        """Return the answer and evidence in the LensNode result format."""
        ...


@dataclass(frozen=True)
class RuntimeRegistration:
    """Describe the factory and lifecycle of a node-installed agent."""

    label: str
    factory: Callable[..., AgentRuntime]
    cancel_task_on_stop: bool = False


RUNTIME_REGISTRY = {
    DEEP_AGENTS_RUNTIME: RuntimeRegistration("Deep Agents", LensDeepAgentRuntime),
    CODEX_RUNTIME: RuntimeRegistration("ACP", LensACPRuntime, cancel_task_on_stop=True),
}


class RuntimeSelectionError(ValueError):
    """Reject an unsupported or contradictory runtime request."""


def select_runtime(command, registry: Mapping[str, RuntimeRegistration]) -> tuple[str, RuntimeRegistration]:
    """Resolve a registered runtime without falling back on invalid explicit selections."""

    legacy_id = CODEX_RUNTIME if command.get("use_acp") is True else DEEP_AGENTS_RUNTIME
    runtime_id = command.get("runtime_id", legacy_id)
    if not isinstance(runtime_id, str) or runtime_id not in registry:
        raise RuntimeSelectionError("The requested runtime is not installed on this LensNode.")
    if "use_acp" in command and "runtime_id" in command and runtime_id != legacy_id:
        raise RuntimeSelectionError("The legacy and explicit runtime selections disagree.")
    return runtime_id, registry[runtime_id]
