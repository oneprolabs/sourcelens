"""Declarative registry and connection policy for trusted LensNode runtimes."""

import re
from dataclasses import dataclass
from uuid import UUID

from django.apps import apps as django_apps

PLATFORM_MANAGED = "platform_managed"
INSTANCE_MANAGED = "instance_managed"
MODEL_MODES = (PLATFORM_MANAGED, INSTANCE_MANAGED)
DEEP_AGENTS = "deep-agents"
CODEX = "codex"
TESTPLANIT = "testplanit-automation"
RUNTIME_API_VERSION = 2
ACP_REPORT = "acp_report"
TESTPLANIT_REPORT = "testplanit_report"
RUNTIME_TASKS = ("code_analysis", "general_chat", "knowledge_qa")
RUNTIME_CAPABILITIES = ("general_chat", "code_analysis", "knowledge_qa")
RUNTIME_PROFILES = ("interactive", "evaluation", "automation", "external_read_only")
AUTOMATION_PROFILE = "automation"
REPORT_NODE_TASKS = RUNTIME_TASKS
_RUNTIME_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,31}")
_AUTOMATION_KIND = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


@dataclass(frozen=True)
class ExecutionProfilePolicy:
    """Describe how an execution profile uses a runtime connection."""

    profile: str
    runtime_profile: str = AUTOMATION_PROFILE
    requires_capability: str | None = None
    attachments: bool = True
    overrides_connection: bool = False

    def __post_init__(self):
        """Reject incomplete or contradictory profile declarations."""

        if not isinstance(self.profile, str) or not self.profile.strip():
            raise ValueError("Execution profile name must be a non-empty string.")
        if not isinstance(self.runtime_profile, str) or self.runtime_profile not in RUNTIME_PROFILES:
            raise ValueError(f"Unknown runtime profile: {self.runtime_profile!r}.")
        if self.requires_capability is not None and self.requires_capability not in RUNTIME_CAPABILITIES:
            raise ValueError(f"Unknown required capability: {self.requires_capability!r}.")
        if not isinstance(self.attachments, bool) or not isinstance(self.overrides_connection, bool):
            raise ValueError("Execution profile flags must be booleans.")


@dataclass(frozen=True)
class SubscriptionPolicy:
    """Declare the verified capability exposed by a tenant subscription runtime."""

    capability: str = "general_chat"
    profile: str = "interactive"
    model_mode: str = INSTANCE_MANAGED

    def __post_init__(self):
        """Reject a subscription declaration outside the product contract."""

        if self.capability not in RUNTIME_CAPABILITIES:
            raise ValueError(f"Unknown subscription capability: {self.capability!r}.")
        if self.profile not in RUNTIME_PROFILES:
            raise ValueError(f"Unknown subscription profile: {self.profile!r}.")
        if self.model_mode not in MODEL_MODES:
            raise ValueError(f"Unknown subscription model mode: {self.model_mode!r}.")


@dataclass(frozen=True)
class RuntimeDescriptor:
    """Describe one trusted runtime type, its display metadata, and dispatch policies."""

    runtime_id: str
    name: str
    label: str | None = None
    label_key: str | None = None
    icon: str = "blocks"
    description: str = ""
    description_key: str = ""
    model_modes: tuple[str, ...] = (PLATFORM_MANAGED,)
    api_version: int = RUNTIME_API_VERSION
    selectable: bool = True
    default: bool = False
    connection_uuid: UUID | None = None
    missing_platform_model_error: str | None = None
    execution_profiles: tuple[ExecutionProfilePolicy, ...] = ()
    subscription: SubscriptionPolicy | None = None
    automation_report_kind: str | None = None
    query_rewrite: bool = True

    def __post_init__(self):
        """Validate a runtime declaration before it can enter the registry."""

        if not isinstance(self.runtime_id, str) or not _RUNTIME_ID.fullmatch(self.runtime_id):
            raise ValueError(f"Invalid runtime_id: {self.runtime_id!r}.")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Runtime name must be a non-empty string.")
        if self.label is not None and (not isinstance(self.label, str) or not self.label.strip()):
            raise ValueError("Runtime label must be a non-empty string when set.")
        if self.label_key is not None and not isinstance(self.label_key, str):
            raise ValueError("Runtime label_key must be a string when set.")
        if not isinstance(self.icon, str) or not self.icon.strip():
            raise ValueError("Runtime icon must be a non-empty string.")
        if not isinstance(self.description, str) or not isinstance(self.description_key, str):
            raise ValueError("Runtime description fields must be strings.")
        if not isinstance(self.model_modes, (list, tuple)):
            raise ValueError("Runtime model_modes must be a sequence.")
        modes = tuple(self.model_modes)
        if not modes or len(set(modes)) != len(modes) or any(mode not in MODEL_MODES for mode in modes):
            raise ValueError("Runtime model_modes must contain unique supported model modes.")
        object.__setattr__(self, "model_modes", modes)
        if type(self.api_version) is not int or self.api_version != RUNTIME_API_VERSION:
            raise ValueError(f"Unsupported runtime API version: {self.api_version!r}.")
        if not isinstance(self.selectable, bool) or not isinstance(self.default, bool):
            raise ValueError("Runtime selection flags must be booleans.")
        if self.default and not self.selectable:
            raise ValueError("An internal runtime cannot be the default runtime.")
        if self.connection_uuid is not None:
            if not isinstance(self.connection_uuid, UUID):
                raise ValueError("Runtime connection_uuid must be a UUID.")
            if not self.selectable:
                raise ValueError("An internal runtime cannot own a built-in connection.")
        if self.missing_platform_model_error is not None and (
            not isinstance(self.missing_platform_model_error, str) or not self.missing_platform_model_error.strip()
        ):
            raise ValueError("missing_platform_model_error must be a non-empty string when set.")
        if not isinstance(self.execution_profiles, (list, tuple)):
            raise ValueError("Runtime execution_profiles must be a sequence.")
        profiles = tuple(self.execution_profiles)
        if any(not isinstance(policy, ExecutionProfilePolicy) for policy in profiles):
            raise ValueError("Runtime execution_profiles must contain ExecutionProfilePolicy values.")
        names = [policy.profile for policy in profiles]
        if len(set(names)) != len(names):
            raise ValueError("Runtime execution profile names must be unique.")
        if any(policy.overrides_connection and self.selectable for policy in profiles):
            raise ValueError("Only an internal runtime may override the selected connection.")
        object.__setattr__(self, "execution_profiles", profiles)
        if self.subscription is not None:
            if not isinstance(self.subscription, SubscriptionPolicy):
                raise ValueError("Runtime subscription must be a SubscriptionPolicy.")
            if not self.selectable:
                raise ValueError("An internal runtime cannot declare a subscription policy.")
            if self.subscription.model_mode not in modes:
                raise ValueError("Subscription model_mode must be declared in model_modes.")
        if self.automation_report_kind is not None:
            if not isinstance(self.automation_report_kind, str) or not _AUTOMATION_KIND.fullmatch(
                self.automation_report_kind
            ):
                raise ValueError(f"Invalid automation_report_kind: {self.automation_report_kind!r}.")
            if not any(policy.runtime_profile == AUTOMATION_PROFILE for policy in profiles):
                raise ValueError("An automation report kind requires an automation execution profile.")
        if not isinstance(self.query_rewrite, bool):
            raise ValueError("Runtime query_rewrite must be a boolean.")

    def as_dict(self):
        """Return the stable API shape consumed by connection and catalog clients."""

        return {
            "runtime_id": self.runtime_id,
            "name": self.name,
            "label": self.label or self.name,
            "label_key": self.label_key or self.runtime_id,
            "icon": self.icon,
            "description": self.description,
            "description_key": self.description_key,
            "model_modes": list(self.model_modes),
        }


_RUNTIME_REGISTRY: dict[str, RuntimeDescriptor] = {}


def _validate_registration(descriptor: RuntimeDescriptor):
    """Validate cross-descriptor constraints for a new registration."""

    if not isinstance(descriptor, RuntimeDescriptor):
        raise ValueError("register_runtime expects a RuntimeDescriptor.")
    if descriptor.runtime_id in _RUNTIME_REGISTRY:
        raise ValueError(f"Runtime is already registered: {descriptor.runtime_id}.")
    registered = _RUNTIME_REGISTRY.values()
    if descriptor.default and any(item.default for item in registered):
        raise ValueError("Only one runtime can be the default.")
    if descriptor.connection_uuid is not None and any(
        item.connection_uuid == descriptor.connection_uuid for item in registered
    ):
        raise ValueError("Runtime connection UUIDs must be unique.")
    if descriptor.subscription is not None and any(item.subscription is not None for item in registered):
        raise ValueError("Only one runtime can declare a subscription policy.")
    if descriptor.automation_report_kind is not None and any(
        item.automation_report_kind == descriptor.automation_report_kind for item in registered
    ):
        raise ValueError("Automation report kinds must be unique.")


def register_runtime(descriptor):
    """Register one validated trusted runtime descriptor."""

    _validate_registration(descriptor)
    _RUNTIME_REGISTRY[descriptor.runtime_id] = descriptor
    return descriptor


def unregister_runtime(runtime_id):
    """Remove one registered runtime descriptor."""

    if runtime_id not in _RUNTIME_REGISTRY:
        raise KeyError(runtime_id)
    return _RUNTIME_REGISTRY.pop(runtime_id)


def registered_runtimes():
    """Return a snapshot of every registered runtime descriptor."""

    return dict(_RUNTIME_REGISTRY)


def get_runtime_descriptor(runtime_id):
    """Return the registered descriptor including the internal field policies."""

    return _RUNTIME_REGISTRY.get(runtime_id)


def runtime_descriptor(runtime_id):
    """Return normalized display metadata for a trusted runtime type."""

    descriptor = get_runtime_descriptor(runtime_id)
    return descriptor.as_dict() if descriptor else None


def runtime_catalog():
    """List product-approved runtime types independently of node availability."""

    return [descriptor.as_dict() for descriptor in _RUNTIME_REGISTRY.values() if descriptor.selectable]


def default_runtime_descriptor():
    """Return the declared default runtime descriptor."""

    for descriptor in _RUNTIME_REGISTRY.values():
        if descriptor.default:
            return descriptor
    return None


def supports_model_source(runtime_id, model_source):
    """Return whether a trusted runtime accepts a connection model source."""

    descriptor = get_runtime_descriptor(runtime_id)
    return bool(descriptor and model_source in descriptor.model_modes)


def missing_platform_model_error(runtime_id):
    """Return the runtime-specific error raised when a platform model is absent."""

    descriptor = get_runtime_descriptor(runtime_id)
    return descriptor.missing_platform_model_error if descriptor else None


def subscription_descriptor():
    """Return the unique runtime declaring tenant subscription support."""

    matches = [descriptor for descriptor in _RUNTIME_REGISTRY.values() if descriptor.subscription is not None]
    return matches[0] if len(matches) == 1 else None


def profile_policies(profile):
    """Return every declared descriptor policy matching an execution profile."""

    return [
        (descriptor, policy)
        for descriptor in _RUNTIME_REGISTRY.values()
        for policy in descriptor.execution_profiles
        if policy.profile == profile
    ]


def resolve_execution_profile(connection_runtime_id, profile):
    """Resolve an execution profile from the connection runtime or a compatible internal override."""

    declarations = profile_policies(profile)
    if not declarations:
        return None
    connection = get_runtime_descriptor(connection_runtime_id)
    if connection is not None:
        for policy in connection.execution_profiles:
            if policy.profile == profile:
                return connection, policy
    if connection is not None and connection.execution_profiles:
        return None
    for descriptor, policy in declarations:
        if policy.overrides_connection:
            return descriptor, policy
    return None


def automation_profiles():
    """Return execution profile names that use the protected automation contract."""

    return {
        policy.profile
        for descriptor in _RUNTIME_REGISTRY.values()
        for policy in descriptor.execution_profiles
        if policy.runtime_profile == AUTOMATION_PROFILE
    }


def execution_profile_for_runtime(runtime_id):
    """Return the automation execution profile declared by a runtime descriptor."""

    descriptor = get_runtime_descriptor(runtime_id)
    if descriptor is None:
        return None
    for policy in descriptor.execution_profiles:
        if policy.runtime_profile == AUTOMATION_PROFILE:
            return policy.profile
    return None


def execution_profile_for_snapshot(snapshot):
    """Infer a legacy report snapshot profile from runtime declarations and markers."""

    if not isinstance(snapshot, dict):
        return None
    contract = snapshot.get("agent_runtime")
    runtime_id = contract.get("runtime_id") if isinstance(contract, dict) else None
    profile = execution_profile_for_runtime(runtime_id)
    if profile:
        return profile
    for descriptor in _RUNTIME_REGISTRY.values():
        kind = descriptor.automation_report_kind
        if kind and snapshot.get(f"{kind}_automation_v1") is True:
            return execution_profile_for_runtime(descriptor.runtime_id)
    return None


def runtime_automation_report_kind(runtime_id):
    """Return the automation report kind declared by a runtime descriptor."""

    descriptor = get_runtime_descriptor(runtime_id)
    return descriptor.automation_report_kind if descriptor else None


def allows_query_rewrite(runtime_id, snapshot=None):
    """Return whether pre-dispatch query rewriting is allowed for this runtime snapshot."""

    descriptor = get_runtime_descriptor(runtime_id)
    if descriptor is not None and not descriptor.query_rewrite:
        return False
    if isinstance(snapshot, dict):
        for item in _RUNTIME_REGISTRY.values():
            kind = item.automation_report_kind
            if kind and not item.query_rewrite and snapshot.get(f"{kind}_automation_v1") is True:
                return False
    return True


for _builtin in (
    RuntimeDescriptor(
        runtime_id=DEEP_AGENTS,
        name="Deep Agents",
        label_key="deepAgents",
        icon="brain-circuit",
        description="Managed Deep Agents runtime",
        description_key="deepAgentsDescription",
        model_modes=(PLATFORM_MANAGED,),
        default=True,
        connection_uuid=UUID("00000000-0000-4000-8000-000000000001"),
    ),
    RuntimeDescriptor(
        runtime_id=CODEX,
        name="Codex ACP",
        label_key="codexAcp",
        icon="terminal-square",
        description="Codex through the Agent Client Protocol",
        description_key="codexAcpDescription",
        model_modes=(PLATFORM_MANAGED, INSTANCE_MANAGED),
        connection_uuid=UUID("00000000-0000-4000-8000-000000000002"),
        missing_platform_model_error="ACP_MODEL_REQUIRED",
        execution_profiles=(ExecutionProfilePolicy(ACP_REPORT),),
        subscription=SubscriptionPolicy(),
    ),
    RuntimeDescriptor(
        runtime_id=TESTPLANIT,
        name="TestPlanIt",
        model_modes=(PLATFORM_MANAGED,),
        selectable=False,
        execution_profiles=(
            ExecutionProfilePolicy(
                TESTPLANIT_REPORT,
                requires_capability="general_chat",
                attachments=False,
                overrides_connection=True,
            ),
        ),
        automation_report_kind="testplanit",
        query_rewrite=False,
    ),
):
    register_runtime(_builtin)

DEFAULT_CONNECTION = get_runtime_descriptor(DEEP_AGENTS).connection_uuid
CODEX_CONNECTION = get_runtime_descriptor(CODEX).connection_uuid


def ensure_builtin_connections(sender, using, apps=django_apps, **kwargs):
    """Restore the built-in directory on a database reset."""

    try:
        assistant = apps.get_model("lens", "Assistant")
    except LookupError:
        return
    if not any(field.name == "runtime_connection" and not field.null for field in assistant._meta.fields):
        return
    connection = apps.get_model("lens", "RuntimeConnection")
    connection.objects.using(using).bulk_create(
        [
            connection(
                uuid=descriptor.connection_uuid,
                name=descriptor.name,
                runtime_id=descriptor.runtime_id,
                model_source=PLATFORM_MANAGED,
            )
            for descriptor in _RUNTIME_REGISTRY.values()
            if descriptor.selectable and descriptor.connection_uuid is not None
        ],
        ignore_conflicts=True,
    )
