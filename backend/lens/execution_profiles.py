"""Execution policy selected by the Assistant configuration."""

import json
import re

from .lensnode_auth import requires_protected_run_start
from .models import Run

STANDARD = "standard"
ACP_REPORT = "acp_report"
TESTPLANIT_REPORT = "testplanit_report"
EXECUTION_PROFILES = (STANDARD, ACP_REPORT, TESTPLANIT_REPORT)
TESTPLANIT_PACKAGE = "testplanit-quality-dashboard"
TESTPLANIT_PACKAGE_HASH = "989e5918aa49c373972fdd67b6bbd5fcab8a6b84aff06c626e308be94ae72f32"
TESTPLANIT_ENV_NAMES = (
    "TESTPLANIT_URL", "TESTPLANIT_TOKEN", "GITHUB_PROJECT", "GITHUB_TOKEN",
    "JIRA_URL", "JIRA_NAME", "JIRA_PWD", "QUALITY_PROJECT_MAP",
)
GITHUB_ENDPOINT = "https://github.com"
GITHUB_NAME = re.compile(r"^[\w.-]+$")
GITHUB_REPOSITORY = re.compile(r"^[\w.-]+/[\w.-]+$")


def execution_profile(assistant):
    """Return the configured execution profile."""

    settings = assistant.settings if isinstance(assistant.settings, dict) else {}
    return settings.get("execution_profile", STANDARD)


def run_uses_report_delivery(run, snapshot):
    """Read the frozen profile, including snapshots from before profile selection."""

    if "execution_profile" in snapshot:
        return snapshot["execution_profile"] in {ACP_REPORT, TESTPLANIT_REPORT}
    return run.source == Run.Source.AUTOMATION and snapshot.get("chatgpt_read_only_v1") is True


def report_node_supported(node, profile):
    """Require the node to implement the isolation and renderer for this profile."""

    from .runtime_capabilities import match_runtime, runtime_requirement
    from .runtime_catalog import CODEX, TESTPLANIT

    labels = node.labels or {}
    if (
        labels.get("tenant_storage_v1") is not True
        or labels.get("chatgpt_read_only_v1") is not True
        or not requires_protected_run_start(node.auth_token_hash)
    ):
        return False
    runtime_id = CODEX if profile == ACP_REPORT else TESTPLANIT
    return any(
        match_runtime(
            node,
            runtime_requirement(task, runtime_id=runtime_id, profile="automation"),
        )
        for task in ("code_analysis", "general_chat", "knowledge_qa")
    )


def testplanit_report_skill(assistant):
    """Return the verified package with its same-tenant credential binding."""

    from .services import LensNodeDispatchError, build_loaded_skills

    skills = [
        skill for skill in build_loaded_skills(assistant)
        if skill["skill_package_name"] == TESTPLANIT_PACKAGE and skill["package_hash"] == TESTPLANIT_PACKAGE_HASH
    ]
    if len(skills) != 1:
        raise LensNodeDispatchError("TESTPLANIT_REPORT_PACKAGE_UNAUTHORIZED")
    skill = skills[0]
    if not assistant.skill_bindings.filter(
        enabled=True,
        skill__uuid=skill["skill_uuid"],
        environment_variable_set__uuid=skill["environment_variable_set_uuid"],
        environment_variable_set__tenant_id=assistant.tenant_id,
        environment_variable_set__enabled=True,
    ).exists():
        raise LensNodeDispatchError("TESTPLANIT_REPORT_PACKAGE_UNAUTHORIZED")
    return {
        "skill_uuid": skill["skill_uuid"],
        "skill_package_name": TESTPLANIT_PACKAGE,
        "package_hash": TESTPLANIT_PACKAGE_HASH,
        "content_hash": TESTPLANIT_PACKAGE_HASH,
        "environment_variable_set_uuid": skill["environment_variable_set_uuid"],
        "definition": {"environment": [{"name": name} for name in TESTPLANIT_ENV_NAMES]},
    }


def _testplanit_github_error(code):
    from .services import LensNodeDispatchError

    return LensNodeDispatchError(code)


def _mapped_github_repositories(values):
    raw = values.get("QUALITY_PROJECT_MAP")
    if not raw:
        return set()
    try:
        mapping = json.loads(raw)
    except (TypeError, ValueError):
        raise _testplanit_github_error("TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID") from None
    if not isinstance(mapping, dict):
        raise _testplanit_github_error("TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID")
    repositories = set()
    for entry in mapping.values():
        if not isinstance(entry, dict):
            raise _testplanit_github_error("TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID")
        repository = entry.get("repo")
        if repository is None or (isinstance(repository, str) and not repository.strip()):
            continue
        if not isinstance(repository, str) or not GITHUB_REPOSITORY.fullmatch(repository.strip()):
            raise _testplanit_github_error("TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID")
        repositories.add(repository.strip().casefold())
    return repositories


def testplanit_github_environment(assistant, values):
    """Override GITHUB_TOKEN with the bound GitHub Connection secret inside its scope."""

    bindings = list(
        assistant.plugin_bindings.select_related(
            "connection__secret_version__material"
        ).filter(
            enabled=True,
            connection__plugin_key="github",
        ).order_by("connection__uuid")
    )
    if not bindings:
        return dict(values)
    if len(bindings) > 1:
        raise _testplanit_github_error("TESTPLANIT_REPORT_GITHUB_CONNECTION_AMBIGUOUS")
    connection = bindings[0].connection
    secret_version = connection.secret_version
    if (
        connection.status != "active"
        or connection.tenant_id != assistant.tenant_id
        or not isinstance(connection.endpoint, str)
        or connection.endpoint.rstrip("/") != GITHUB_ENDPOINT
        or secret_version is None
        or secret_version.status != "active"
        or secret_version.material.status != "active"
    ):
        raise _testplanit_github_error("TESTPLANIT_REPORT_GITHUB_CONNECTION_UNAVAILABLE")
    token = secret_version.get_value()
    if not token:
        raise _testplanit_github_error("TESTPLANIT_REPORT_GITHUB_CONNECTION_UNAVAILABLE")
    scope = connection.allowed_scope if isinstance(connection.allowed_scope, dict) else {}
    repositories = scope.get("repositories")
    if (
        not isinstance(repositories, list)
        or not repositories
        or not all(isinstance(repository, str) and repository.strip() for repository in repositories)
    ):
        raise _testplanit_github_error("TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID")
    normalized_repositories = [repository.strip() for repository in repositories]
    if any(
        repository != "*" and not GITHUB_REPOSITORY.fullmatch(repository)
        for repository in normalized_repositories
    ):
        raise _testplanit_github_error("TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID")
    allowed_all = any(repository == "*" for repository in normalized_repositories)
    allowed = {
        repository.casefold() for repository in normalized_repositories if repository != "*"
    }
    configured = _mapped_github_repositories(values)
    selector = str(values.get("GITHUB_PROJECT") or "").strip().rstrip("/")
    if selector.startswith(GITHUB_ENDPOINT + "/"):
        selector = selector[len(GITHUB_ENDPOINT) + 1:]
    if selector:
        parts = selector.split("/")
        if len(parts) == 1 and GITHUB_NAME.fullmatch(parts[0]):
            if not allowed_all:
                raise _testplanit_github_error("TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID")
        elif len(parts) == 2 and all(GITHUB_NAME.fullmatch(part) for part in parts):
            configured.add("/".join(parts).casefold())
        else:
            raise _testplanit_github_error("TESTPLANIT_REPORT_GITHUB_SCOPE_INVALID")
    if any(repository not in allowed for repository in configured) and not allowed_all:
        raise _testplanit_github_error("TESTPLANIT_REPORT_GITHUB_REPOSITORY_OUTSIDE_SCOPE")
    return {**values, "GITHUB_TOKEN": token}


def build_report_acp_resources(assistant):
    """Freeze only tenant-bound read tools and Skill instructions, without Skill secrets."""

    from .plugins.registry import READ_ONLY_TOOL_CAPABILITIES
    from .services import build_loaded_plugin_skills, build_loaded_plugins, build_loaded_skills

    plugins = build_loaded_plugins(assistant, freeze_scope=True)
    for plugin in plugins:
        plugin["tools"] = [
            tool for tool in plugin["tools"]
            if tool["side_effect"] == "none" and tool["capability"] in READ_ONLY_TOOL_CAPABILITIES
        ]
    skills = build_loaded_skills(assistant)
    for skill in skills:
        skill.pop("environment_variable_set_uuid", None)
        skill["definition"] = {
            key: value for key, value in skill["definition"].items()
            if key not in {"environment", "api", "transforms"}
        }
    skills.extend(build_loaded_plugin_skills(assistant, loaded_plugins=plugins))
    return plugins, skills
