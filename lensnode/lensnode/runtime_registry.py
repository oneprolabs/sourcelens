"""Trusted LensNode runtime factories and Run contract verification."""

import logging
import re
from dataclasses import dataclass
from typing import Callable, Protocol

from .plugins.runtime.codex.runtime import LensACPRuntime, acp_runtime_available
from .plugins.runtime.codex.subscription import INSTANCE_MANAGED, dedicated_subscription_node, subscription_home
from .agent_runtime import LensDeepAgentRuntime
from .agent_runtime.testplanit_automation import answer_testplanit_automation, testplanit_automation_available
from .plugins.runtime.permissions import (
    PERMISSION_MODES,
    SUBSCRIPTION,
    resolve_permission_mode,
    runtime_profile_for,
)

LOGGER = logging.getLogger("lensnode")

DEEP_AGENTS_RUNTIME = "deep-agents"
CODEX_RUNTIME = "codex"
TESTPLANIT_RUNTIME = "testplanit-automation"
RUNTIME_API_VERSION = 2
_RUNTIME_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,31}")
_RELEASE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")
_RUNTIME_TASKS = ("code_analysis", "general_chat", "knowledge_qa")
_RUNTIME_PROFILES = ("interactive", "evaluation", "automation", "external_read_only")
_RUNTIME_FEATURES = ("subject_documents", "input_images")
_MODEL_MODES = ("platform_managed", "instance_managed")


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
    permission_modes: tuple[str, ...] = ()

    def __post_init__(self):
        """Validate a capability declaration before advertising it."""

        if not isinstance(self.task, str) or self.task not in _RUNTIME_TASKS:
            raise ValueError(f"Unsupported runtime task: {self.task!r}.")
        if not isinstance(self.profile, str) or self.profile not in _RUNTIME_PROFILES:
            raise ValueError(f"Unsupported runtime profile: {self.profile!r}.")
        if not isinstance(self.features, (list, tuple)):
            raise ValueError("Runtime capability features must be a sequence.")
        features = tuple(self.features)
        if any(not isinstance(feature, str) or feature not in _RUNTIME_FEATURES for feature in features):
            raise ValueError("Runtime capability features must be supported feature names.")
        object.__setattr__(self, "features", features)
        if not isinstance(self.model_modes, (list, tuple)):
            raise ValueError("Runtime capability model_modes must be a sequence.")
        modes = tuple(self.model_modes)
        if not modes or len(set(modes)) != len(modes) or any(mode not in _MODEL_MODES for mode in modes):
            raise ValueError("Runtime capability model_modes must be supported model modes.")
        object.__setattr__(self, "model_modes", modes)
        if not isinstance(self.permission_modes, (list, tuple)):
            raise ValueError("Runtime capability permission_modes must be a sequence.")
        permission_modes = tuple(self.permission_modes)
        if not permission_modes:
            derived = []
            if "platform_managed" in modes:
                derived.append(self.profile)
            if INSTANCE_MANAGED in modes:
                derived.append(SUBSCRIPTION)
            permission_modes = tuple(derived)
        if (
            not permission_modes
            or len(set(permission_modes)) != len(permission_modes)
            or any(mode not in PERMISSION_MODES for mode in permission_modes)
        ):
            raise ValueError("Runtime capability permission_modes must be supported permission modes.")
        object.__setattr__(self, "permission_modes", permission_modes)


_BUILTIN_CAPABILITIES = tuple(
    RuntimeCapability(task, profile, _RUNTIME_FEATURES)
    for task in _RUNTIME_TASKS for profile in _RUNTIME_PROFILES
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
    api_version: int = RUNTIME_API_VERSION
    subscription_supports: tuple[RuntimeCapability, ...] = ()
    default: bool = False

    def __post_init__(self):
        """Normalize capability declarations while preserving positional construction."""

        if not isinstance(self.supports, (list, tuple)) or any(
            not isinstance(item, RuntimeCapability) for item in self.supports
        ):
            raise ValueError("Runtime supports must contain RuntimeCapability values.")
        object.__setattr__(self, "supports", tuple(self.supports))
        if not isinstance(self.subscription_supports, (list, tuple)) or any(
            not isinstance(item, RuntimeCapability) for item in self.subscription_supports
        ):
            raise ValueError("Runtime subscription_supports must contain RuntimeCapability values.")
        object.__setattr__(self, "subscription_supports", tuple(self.subscription_supports))


class TestPlanItRuntime:
    """Adapt the fixed TestPlanIt collector to the runtime plugin contract."""

    def __init__(self, config, **_):
        self.config = config

    async def answer(self, command, **kwargs):
        return await answer_testplanit_automation(command, self.config, **kwargs)


RUNTIME_REGISTRY: dict[str, RuntimeRegistration] = {}


class RuntimeSelectionError(ValueError):
    """Reject an unsupported or contradictory runtime request."""


def _validate_registration(runtime_id, registration):
    """Validate a new runtime registration and cross-registration constraints."""

    if not isinstance(runtime_id, str) or not _RUNTIME_ID.fullmatch(runtime_id):
        raise ValueError(f"Invalid runtime_id: {runtime_id!r}.")
    if not isinstance(registration, RuntimeRegistration):
        raise ValueError("register_runtime expects a RuntimeRegistration.")
    if not isinstance(registration.label, str) or not registration.label.strip():
        raise ValueError("Runtime label must be a non-empty string.")
    if not callable(registration.factory):
        raise ValueError("Runtime factory must be callable.")
    if not isinstance(registration.cancel_task_on_stop, bool) or not isinstance(registration.default, bool):
        raise ValueError("Runtime registration flags must be booleans.")
    if registration.probe is not None and not callable(registration.probe):
        raise ValueError("Runtime probe must be callable when set.")
    if type(registration.api_version) is not int or registration.api_version != RUNTIME_API_VERSION:
        raise ValueError(f"Unsupported runtime API version: {registration.api_version!r}.")
    if runtime_id in RUNTIME_REGISTRY:
        raise ValueError(f"Runtime is already registered: {runtime_id}.")
    if registration.default and any(item.default for item in RUNTIME_REGISTRY.values()):
        raise ValueError("Only one runtime can be the default.")


def register_runtime(runtime_id, registration):
    """Register one validated runtime factory under a stable runtime identifier."""

    _validate_registration(runtime_id, registration)
    RUNTIME_REGISTRY[runtime_id] = registration
    return registration


def unregister_runtime(runtime_id):
    """Remove one registered runtime factory."""

    if runtime_id not in RUNTIME_REGISTRY:
        raise KeyError(runtime_id)
    return RUNTIME_REGISTRY.pop(runtime_id)


def registered_runtimes():
    """Return a snapshot of the installed runtime registrations."""

    return dict(RUNTIME_REGISTRY)


def default_runtime():
    """Resolve the default runtime from its registration declaration."""

    for runtime_id, registration in RUNTIME_REGISTRY.items():
        if registration.default:
            return runtime_id, registration
    raise RuntimeSelectionError("The default runtime is not installed on this LensNode.")


def select_runtime(command) -> tuple[str, RuntimeRegistration]:
    """Resolve a registered runtime without falling back on invalid explicit selections."""

    contract = command.get("agent_runtime")
    runtime_id = contract.get("runtime_id") if isinstance(contract, dict) else None
    if not isinstance(runtime_id, str) or runtime_id not in RUNTIME_REGISTRY:
        raise RuntimeSelectionError("The requested runtime is not installed on this LensNode.")
    return runtime_id, RUNTIME_REGISTRY[runtime_id]


def describe_runtimes(config):
    """Advertise versioned capabilities only for identifiable, installed release builds."""

    revision = getattr(config, "agent_version", "")
    if not isinstance(revision, str) or not _RELEASE.fullmatch(revision) or revision in {"dev", "unknown"}:
        return []
    personal = dedicated_subscription_node(config)
    if personal and not subscription_home(config):
        return []
    entries = []
    for runtime_id, runtime in registered_runtimes().items():
        capabilities = runtime.subscription_supports if personal else runtime.supports
        if not capabilities:
            continue
        if runtime.probe is not None:
            try:
                available = runtime.probe(config)
            except Exception as exc:
                LOGGER.warning("Runtime %s probe failed: %s", runtime_id, exc)
                continue
            if not available:
                continue
        entries.append({
            "runtime_id": runtime_id,
            "api_version": runtime.api_version,
            "revision": revision,
            "supports": [
                {
                    "task": row.task, "profile": row.profile,
                    "features": list(row.features), "model_modes": list(row.model_modes),
                }
                for row in capabilities
            ],
        })
    return entries


def verify_runtime_contract(command, config, runtime_id):
    """Recheck the frozen contract against the current node and actual frame."""

    personal = dedicated_subscription_node(config)
    contract = command.get("agent_runtime")
    registration = RUNTIME_REGISTRY.get(runtime_id)
    if registration is None:
        raise RuntimeSelectionError("The requested runtime is not installed on this LensNode.")
    profile = runtime_profile_for(command, contract)
    if (
        not isinstance(contract, dict)
        or contract.get("runtime_id") != runtime_id
        or contract.get("task") != command.get("task")
        or not contract.get("target_node_uuid")
        or not contract.get("connection_ref")
        or type(contract.get("connection_version")) is not int
        or contract.get("profile") != profile
        or type(contract.get("api_version")) is not int
        or contract["api_version"] != registration.api_version
    ):
        raise RuntimeSelectionError("The dispatched runtime contract is invalid.")
    binding = contract.get("subscription_authorization")
    if personal or contract.get("model_mode") == INSTANCE_MANAGED or binding is not None:
        if (
            not personal or contract.get("model_mode") != INSTANCE_MANAGED or not subscription_home(config)
            or not registration.subscription_supports
            or not isinstance(binding, dict) or binding.get("authorization_id") != config.acp_subscription_id
            or binding.get("node_uuid") != contract["target_node_uuid"]
            or command.get("type") != "run_start_v2" or not command.get("tenant_uuid")
            or any(command.get(key) for key in (
                "resume", "agent_model_ref", "vision_model_ref", "decision_model", "target_dirs",
                "subagents", "loaded_plugins", "loaded_mcps", "loaded_skills", "datasource_snapshots",
                "parent_run_uuid", "history_artifacts",
            ))
        ):
            raise RuntimeSelectionError("The personal Codex runtime does not accept this Run.")
    features = contract.get("features")
    if not isinstance(features, list) or not all(isinstance(feature, str) for feature in features):
        raise RuntimeSelectionError("The dispatched runtime requirements are invalid.")
    required = set(features)
    if (command.get("subject_documents") and "subject_documents" not in required) or (
        command.get("image_data_urls") and "input_images" not in required
    ):
        raise RuntimeSelectionError("Run inputs were not declared in the frozen runtime contract.")
    permission_mode = resolve_permission_mode(command, contract)
    capabilities = registration.subscription_supports if personal else registration.supports
    for entry in describe_runtimes(config):
        if entry["runtime_id"] == runtime_id and entry["revision"] == contract.get("revision"):
            for supported, capability in zip(entry["supports"], capabilities):
                if (
                    supported["task"] == command.get("task")
                    and supported["profile"] == profile
                    and required.issubset(supported["features"])
                    and contract.get("model_mode") in supported["model_modes"]
                    and permission_mode in capability.permission_modes
                ):
                    return
    raise RuntimeSelectionError("The frozen runtime version or capabilities are unavailable on this LensNode.")


for _runtime_id, _registration in (
    (
        DEEP_AGENTS_RUNTIME,
        RuntimeRegistration(
            "Deep Agents",
            LensDeepAgentRuntime,
            supports=_BUILTIN_CAPABILITIES,
            default=True,
        ),
    ),
    (
        CODEX_RUNTIME,
        RuntimeRegistration(
            "ACP",
            LensACPRuntime,
            cancel_task_on_stop=True,
            probe=acp_runtime_available,
            supports=_BUILTIN_CAPABILITIES,
            subscription_supports=_PERSONAL_CAPABILITIES,
        ),
    ),
    (
        TESTPLANIT_RUNTIME,
        RuntimeRegistration(
            "TestPlanIt",
            TestPlanItRuntime,
            probe=lambda config: testplanit_automation_available(),
            supports=(RuntimeCapability("general_chat", "automation", _RUNTIME_FEATURES),),
        ),
    ),
):
    register_runtime(_runtime_id, _registration)
