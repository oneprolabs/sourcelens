"""Canonical Run permission policy shared by LensNode runtime adapters."""

from dataclasses import dataclass

INTERACTIVE = "interactive"
EVALUATION = "evaluation"
AUTOMATION = "automation"
EXTERNAL_READ_ONLY = "external_read_only"
SUBSCRIPTION = "subscription"

PERMISSION_MODES = (
    INTERACTIVE,
    EVALUATION,
    AUTOMATION,
    EXTERNAL_READ_ONLY,
    SUBSCRIPTION,
)
FULL_ACCESS_MODES = frozenset({INTERACTIVE, EVALUATION})
RESTRICTED_READ_CATEGORIES = frozenset({"source", "workspace_read", "planning"})
AUTOMATION_CATEGORIES = RESTRICTED_READ_CATEGORIES | frozenset({
    "skill_read",
    "deliverable",
    "plugin",
    "helper",
})

NATIVE_SOURCE_TOOL_NAMES = frozenset({
    "search_workspace",
    "find_files",
    "read_workspace_file",
})
ACP_SOURCE_TOOL_NAMES = frozenset({"list_source_files", "read_source_file"})
NATIVE_READ_ONLY_TOOL_NAMES = NATIVE_SOURCE_TOOL_NAMES | frozenset({
    "ls",
    "read_file",
    "glob",
    "grep",
    "write_todos",
})
RESTRICTED_NATIVE_TOOL_NAMES = frozenset({
    "ls",
    "read_file",
    "glob",
    "grep",
    "read",
    "list_dir",
    "view_file",
    "write_todos",
    "update_plan",
})

_HOST_TOOL_CATEGORIES = {
    "search_workspace": "source",
    "find_files": "source",
    "read_workspace_file": "source",
    "list_source_files": "source",
    "read_source_file": "source",
    "ls": "workspace_read",
    "read_file": "workspace_read",
    "glob": "workspace_read",
    "grep": "workspace_read",
    "write_todos": "planning",
    "read_skill_file": "skill_read",
    "read_workspace_guide": "skill_read",
    "save_automation_file": "deliverable",
    "run_skill_script": "deliverable",
    "read_tool_evidence": "helper",
    "git_log": "workspace_metadata",
    "git_diff": "workspace_metadata",
    "summarize_recent_changes": "workspace_metadata",
    "read_prior_run_result": "workspace_metadata",
    "append_file": "general",
    "call_skill_api": "general",
    "analyze_structured_output": "general",
    "validate_records": "general",
    "inspect_saved_output": "general",
    "run_skill_transform": "general",
    "tool_search": "mcp",
    "decision_score": "decision",
}

_MODE_CATEGORIES = {
    INTERACTIVE: None,
    EVALUATION: None,
    EXTERNAL_READ_ONLY: RESTRICTED_READ_CATEGORIES,
    AUTOMATION: AUTOMATION_CATEGORIES,
    SUBSCRIPTION: frozenset(),
}


@dataclass(frozen=True)
class RuntimePermissionPolicy:
    """Describe every capability a Run's profile authorizes or denies."""

    mode: str
    allow_shell: bool
    allow_write: bool
    allow_subagents: bool
    allow_network: bool
    allow_permission_requests: bool
    allow_host_tools: bool = True

    def __post_init__(self):
        if self.mode not in PERMISSION_MODES:
            raise ValueError(f"Unsupported runtime permission mode: {self.mode!r}.")

    @property
    def full_access(self):
        """Return whether the profile grants the configured execution policy."""

        return self.mode in FULL_ACCESS_MODES and self.allow_host_tools

    @property
    def allowed_categories(self):
        """Return allowed host-tool categories, or None for full access."""

        if not self.allow_host_tools:
            return frozenset()
        return _MODE_CATEGORIES[self.mode]

    def allows_category(self, category):
        """Return whether this policy admits one host-tool category."""

        categories = self.allowed_categories
        return categories is None or category in categories

    def allows_host_tool(self, name, *, plugin=False, helper=False):
        """Return whether one host-executed tool may be exposed or called."""

        if not isinstance(name, str) or not name or not self.allow_host_tools:
            return False
        if plugin:
            category = "plugin"
        elif helper:
            category = "helper"
        else:
            category = _HOST_TOOL_CATEGORIES.get(name)
        categories = self.allowed_categories
        if category is None:
            return categories is None
        return categories is None or category in categories

    def filter_tool_names(self, names, *, plugin_tool_names=(), helper_tool_names=()):
        """Return candidate tool names admitted by this policy."""

        plugins = frozenset(plugin_tool_names)
        helpers = frozenset(helper_tool_names)
        return frozenset(
            name
            for name in names
            if self.allows_host_tool(
                name,
                plugin=name in plugins,
                helper=name in helpers,
            )
        )

    def allows_source_tool(self, name):
        """Return whether one gateway source reader may be exposed."""

        if not isinstance(name, str) or not name or not self.allow_host_tools:
            return False
        categories = self.allowed_categories
        if categories is None:
            return True
        return name in ACP_SOURCE_TOOL_NAMES or name in NATIVE_SOURCE_TOOL_NAMES

    def allows_native_tool(self, name):
        """Return whether one agent-native tool may be offered or forwarded."""

        if not isinstance(name, str) or not name or not self.allow_host_tools:
            return False
        if self.allowed_categories is None:
            return True
        return name in RESTRICTED_NATIVE_TOOL_NAMES

    def permission_response(self, params):
        """Answer one ACP permission request according to this policy."""

        if not self.allow_permission_requests:
            return {"outcome": {"outcome": "cancelled"}}
        options = params.get("options") if isinstance(params, dict) else None
        if isinstance(options, list):
            for kind in ("allow_once", "allow_always"):
                for option in options:
                    if (
                        isinstance(option, dict)
                        and option.get("kind") == kind
                        and isinstance(option.get("optionId"), str)
                        and option["optionId"]
                    ):
                        return {"outcome": {"outcome": "selected", "optionId": option["optionId"]}}
        return {"outcome": {"outcome": "cancelled"}}


def _build_policy(mode):
    if mode in FULL_ACCESS_MODES:
        return RuntimePermissionPolicy(mode, True, True, True, True, True)
    if mode == SUBSCRIPTION:
        return RuntimePermissionPolicy(mode, False, False, False, False, False, False)
    return RuntimePermissionPolicy(mode, False, False, False, False, False)


_PERMISSION_POLICIES = {mode: _build_policy(mode) for mode in PERMISSION_MODES}


def permission_policy_for_mode(mode):
    """Return the immutable canonical policy for one permission mode."""

    if mode not in _PERMISSION_POLICIES:
        raise ValueError(f"Unsupported runtime permission mode: {mode!r}.")
    return _PERMISSION_POLICIES[mode]


def _runtime_contract(command, contract=None):
    if isinstance(contract, dict):
        return contract
    runtime = (command or {}).get("agent_runtime")
    return runtime if isinstance(runtime, dict) else {}


def runtime_profile_for(command, contract=None):
    """Resolve the backend runtime profile from the frozen contract and flags."""

    runtime = _runtime_contract(command, contract)
    profile = EVALUATION if runtime.get("profile") == EVALUATION else INTERACTIVE
    if (command or {}).get("automation_deliverables_v1") is True:
        profile = AUTOMATION
    elif (command or {}).get("chatgpt_read_only_v1") is True:
        profile = EXTERNAL_READ_ONLY
    return profile


def resolve_permission_mode(command, contract=None):
    """Resolve the canonical permission mode for one Run."""

    runtime = _runtime_contract(command, contract)
    if runtime.get("model_mode") == "instance_managed":
        return SUBSCRIPTION
    return runtime_profile_for(command, contract)


def runtime_permission_policy(command, contract=None):
    """Return the canonical permission policy consumed by every runtime adapter."""

    return permission_policy_for_mode(resolve_permission_mode(command, contract))


def codex_permission_config(policy):
    """Translate one canonical policy into Codex adapter environment settings."""

    if not isinstance(policy, RuntimePermissionPolicy):
        raise TypeError("Codex permission settings require a RuntimePermissionPolicy.")
    config = {"web_search": "live" if policy.allow_network else "disabled"}
    if not policy.allow_write:
        config["sandbox_mode"] = "read-only"
    if not policy.allow_permission_requests:
        config["approval_policy"] = "never"
    features = {}
    if not policy.allow_shell:
        features["shell_tool"] = False
        features["unified_exec"] = False
    if not policy.allow_subagents:
        features["multi_agent"] = False
    if not policy.allow_network:
        features["apps"] = False
    if not policy.allow_shell or not policy.allow_write:
        features["skill_mcp_dependency_install"] = False
    if features:
        config["features"] = features
    initial_mode = "agent-full-access" if policy.allow_shell and policy.allow_write else "read-only"
    return {"initial_agent_mode": initial_mode, "config": config}
