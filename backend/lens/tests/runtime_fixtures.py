"""Explicit runtime reports and frozen contracts for independent test fixtures."""

from lens.models import LensNode
from lens.runtime_capabilities import CAPABILITY_LABEL, SNAPSHOT_KEY, match_runtime, runtime_requirement

TASKS = ("general_chat", "knowledge_qa", "code_analysis")
PROFILES = ("interactive", "evaluation", "automation", "external_read_only")


def runtime_node(*, tasks=None, labels=None, **fields):
    """Create an online Deep Agents node that proves the supplied tasks and policies."""

    tasks = [{"name": task} for task in TASKS] if tasks is None else tasks
    labels = {
        CAPABILITY_LABEL: [{
            "runtime_id": "deep-agents",
            "api_version": 2,
            "revision": "fixture-r1",
            "supports": [
                {
                    "task": task["name"], "profile": profile,
                    "features": ["input_images", "subject_documents"], "model_modes": ["platform_managed"],
                }
                for task in tasks if isinstance(task, dict) and task.get("name")
                for profile in PROFILES
            ],
        }],
        **(labels or {}),
    }
    fields.setdefault("status", LensNode.Status.ONLINE)
    fields.setdefault("enrollment_status", LensNode.EnrollmentStatus.APPROVED)
    return LensNode.objects.create(tasks=tasks, labels=labels, **fields)


def runtime_contract(run, *, profile="interactive", features=()):
    """Describe an existing Run fixture in places that isolate dispatch behavior."""

    assistant = run.session.assistant
    connection = assistant.runtime_connection
    return {
        **runtime_requirement(assistant.capability, runtime_id=connection.runtime_id, profile=profile,
                              features=features, model_mode=assistant.runtime_model_mode),
        "revision": "fixture-r1",
        "connection_ref": str(connection.uuid),
        "connection_version": connection.version,
        "target_node_uuid": str(run.lensnode.uuid),
    }


def runtime_snapshot(assistant, *, profile="interactive", node=None, features=(), model_mode=None):
    """Freeze a valid runtime contract and model snapshot for an Assistant fixture."""

    from lens.services import freeze_runtime_models

    connection = assistant.runtime_connection
    requirement = runtime_requirement(
        assistant.capability,
        runtime_id=connection.runtime_id,
        profile=profile,
        features=features,
        model_mode=model_mode or assistant.runtime_model_mode,
    )
    if node is not None:
        matched = match_runtime(node, requirement)
        requirement["revision"] = matched["revision"] if matched else "fixture-r1"
        requirement["target_node_uuid"] = str(node.uuid)
    else:
        requirement["revision"] = "fixture-r1"
        requirement["target_node_uuid"] = str(connection.lensnode.uuid) if connection.lensnode_id else None
    requirement["connection_ref"] = str(connection.uuid)
    requirement["connection_version"] = connection.version
    tenant = assistant.tenant if assistant.tenant_id else None
    return {SNAPSHOT_KEY: requirement, **freeze_runtime_models(assistant, tenant, requirement)}
