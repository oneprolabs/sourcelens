"""Trusted LensNode agent factories and compatibility with legacy Run frames."""

import re
from dataclasses import dataclass
from typing import Callable, Mapping, Protocol

from .acp_runtime import LensACPRuntime, acp_runtime_available
from .acp_subscription import INSTANCE_MANAGED, SUBSCRIPTION_LABEL, dedicated_subscription_node, subscription_home
from .agent_runtime import LensDeepAgentRuntime

DEEP_AGENTS_RUNTIME = "deep-agents"
CODEX_RUNTIME = "codex"
RUNTIME_API_VERSION = 1
_RELEASE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")
_V1_TASKS = ("code_analysis", "general_chat", "knowledge_qa")
_V1_PROFILES = ("interactive", "evaluation")
_V1_FEATURES = ("subject_documents", "input_images")


class AgentRuntime(Protocol):
    """Consume one Run and its host lifecycle callbacks."""

    async def answer(
        self, command, *, emit_progress, emit_output, on_activity, cancel_event, wrapup_event,
        on_checkpoint_ready=None,
    ) -> dict:
        """Return the answer and evidence in the LensNode result format."""
        ...


@dataclass(frozen=True)
class RuntimeCapability:
    """Declare a verified task and policy combination for a registered runtime."""

    task: str
    profile: str
    features: tuple[str, ...] = ()
    model_modes: tuple[str, ...] = ("platform_managed",)


_BUILTIN_CAPABILITIES = tuple(
    RuntimeCapability(task, profile, _V1_FEATURES)
    for task in _V1_TASKS for profile in _V1_PROFILES
)
_PERSONAL_CAPABILITIES = (RuntimeCapability("general_chat", "interactive", model_modes=(INSTANCE_MANAGED,)),)


@dataclass(frozen=True)
class RuntimeRegistration:
    """Describe the factory and lifecycle of a node-installed agent."""

    label: str
    factory: Callable[..., AgentRuntime]
    cancel_task_on_stop: bool = False
    probe: Callable[..., bool] | None = None
    supports: tuple[RuntimeCapability, ...] = ()


RUNTIME_REGISTRY = {
    DEEP_AGENTS_RUNTIME: RuntimeRegistration("Deep Agents", LensDeepAgentRuntime, supports=_BUILTIN_CAPABILITIES),
    CODEX_RUNTIME: RuntimeRegistration(
        "ACP", LensACPRuntime, cancel_task_on_stop=True, probe=acp_runtime_available, supports=_BUILTIN_CAPABILITIES,
    ),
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


def describe_runtimes(config):
    """Advertise versioned capabilities only for identifiable, installed release builds."""

    revision = getattr(config, "agent_version", "")
    if not isinstance(revision, str) or not _RELEASE.fullmatch(revision) or revision in {"dev", "unknown"}:
        return []
    personal = dedicated_subscription_node(config)
    if personal and not subscription_home(config):
        return []
    return [
        {
            "id": runtime_id,
            "api_version": RUNTIME_API_VERSION,
            "revision": revision,
            "supports": [
                {
                    "task": row.task, "profile": row.profile,
                    "features": list(row.features), "model_modes": list(row.model_modes),
                }
                for row in (_PERSONAL_CAPABILITIES if personal else runtime.supports)
            ],
        }
        for runtime_id, runtime in RUNTIME_REGISTRY.items()
        if runtime.supports and (not personal or runtime_id == CODEX_RUNTIME)
        and (runtime.probe is None or runtime.probe(config))
    ]


def verify_runtime_contract(command, config, runtime_id):
    """Recheck the frozen contract against the current node and actual frame."""

    personal = dedicated_subscription_node(config)
    if "agent_runtime" not in command and not personal and SUBSCRIPTION_LABEL not in command:
        return
    contract = command.get("agent_runtime")
    profile = command.get("runtime_profile", "interactive")
    if command.get("automation_deliverables_v1") is True:
        profile = "automation"
    elif command.get("chatgpt_read_only_v1") is True:
        profile = "external_read_only"
    if (
        not isinstance(contract, dict)
        or contract.get("id") != runtime_id
        or contract.get("task") != command.get("task")
        or contract.get("profile") != profile
        or type(contract.get("api_version")) is not int
        or contract["api_version"] != RUNTIME_API_VERSION
    ):
        raise RuntimeSelectionError("The dispatched runtime contract is invalid.")
    if personal or contract.get("model_mode") == INSTANCE_MANAGED or SUBSCRIPTION_LABEL in command:
        binding = command.get(SUBSCRIPTION_LABEL)
        if (
            not personal or contract.get("model_mode") != INSTANCE_MANAGED or not subscription_home(config)
            or not isinstance(binding, dict) or binding.get("authorization_id") != config.acp_subscription_id
            or command.get("type") != "run_start_v2" or not command.get("tenant_uuid")
            or any(command.get(key) for key in (
                "resume", "agent_model_ref", "vision_model_ref", "decision_model", "target_dirs",
                "subagents", "loaded_plugins", "loaded_mcps", "loaded_skills", "datasource_snapshots",
                "parent_run_uuid", "history_artifacts", "testplanit_automation_v1",
            ))
        ):
            raise RuntimeSelectionError("The personal Codex runtime does not accept this Run.")
    features = contract.get("features")
    if not isinstance(features, list) or not all(isinstance(feature, str) for feature in features):
        raise RuntimeSelectionError("The dispatched runtime requirements are invalid.")
    required = set(features)
    if command.get("subject_documents"):
        required.add("subject_documents")
    if command.get("image_data_urls"):
        required.add("input_images")
    for entry in describe_runtimes(config):
        if entry["id"] == runtime_id and entry["revision"] == contract.get("revision"):
            for supported in entry["supports"]:
                if (
                    supported["task"] == command.get("task")
                    and supported["profile"] == profile
                    and required.issubset(supported["features"])
                    and contract.get("model_mode") in supported["model_modes"]
                ):
                    return
    raise RuntimeSelectionError("The frozen runtime version or capabilities are unavailable on this LensNode.")
