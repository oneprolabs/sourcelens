"""Execution policy selected by the Assistant configuration."""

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

    labels = node.labels or {}
    return (
        labels.get("tenant_storage_v1") is True
        and labels.get("chatgpt_read_only_v1") is True
        and labels.get("acp_automation_v1" if profile == ACP_REPORT else "testplanit_automation_v1") is True
        and requires_protected_run_start(node.auth_token_hash)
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
