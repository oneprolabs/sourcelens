"""Connection policy for trusted LensNode runtime plugins."""

from uuid import UUID

from django.apps import apps as django_apps

PLATFORM_MANAGED = "platform_managed"
INSTANCE_MANAGED = "instance_managed"
MODEL_MODES = (PLATFORM_MANAGED, INSTANCE_MANAGED)
DEEP_AGENTS = "deep-agents"
CODEX = "codex"
TESTPLANIT = "testplanit-automation"

RUNTIME_CATALOG = {
    DEEP_AGENTS: {
        "connection_uuid": UUID("00000000-0000-4000-8000-000000000001"),
        "name": "Deep Agents",
        "label_key": "deepAgents",
        "icon": "brain-circuit",
        "description": "Managed Deep Agents runtime",
        "description_key": "deepAgentsDescription",
        "model_modes": [PLATFORM_MANAGED],
    },
    CODEX: {
        "connection_uuid": UUID("00000000-0000-4000-8000-000000000002"),
        "name": "Codex ACP",
        "label_key": "codexAcp",
        "icon": "terminal-square",
        "description": "Codex through the Agent Client Protocol",
        "description_key": "codexAcpDescription",
        "model_modes": [PLATFORM_MANAGED, INSTANCE_MANAGED],
        "missing_platform_model_error": "ACP_MODEL_REQUIRED",
    },
}

DEFAULT_CONNECTION = RUNTIME_CATALOG[DEEP_AGENTS]["connection_uuid"]
CODEX_CONNECTION = RUNTIME_CATALOG[CODEX]["connection_uuid"]


def runtime_descriptor(runtime_id):
    """Return normalized display metadata for a trusted runtime type."""

    descriptor = RUNTIME_CATALOG.get(runtime_id)
    if not descriptor:
        return None
    return {
        "runtime_id": runtime_id,
        "name": descriptor.get("name", runtime_id),
        "label": descriptor.get("label", descriptor.get("name", runtime_id)),
        "label_key": descriptor.get("label_key", runtime_id),
        "icon": descriptor.get("icon", "blocks"),
        "description": descriptor.get("description", ""),
        "description_key": descriptor.get("description_key", ""),
        "model_modes": list(descriptor.get("model_modes", ())),
    }


def runtime_catalog():
    """List product-approved runtime types independently of node availability."""

    return [runtime_descriptor(runtime_id) for runtime_id in RUNTIME_CATALOG]


def supports_model_source(runtime_id, model_source):
    """Return whether a trusted runtime accepts a connection model source."""

    return model_source in RUNTIME_CATALOG.get(runtime_id, {}).get("model_modes", ())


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
        [connection(
            uuid=descriptor["connection_uuid"],
            name=descriptor["name"],
            runtime_id=runtime_id,
            model_source=PLATFORM_MANAGED,
        ) for runtime_id, descriptor in RUNTIME_CATALOG.items() if descriptor.get("connection_uuid")],
        ignore_conflicts=True,
    )
