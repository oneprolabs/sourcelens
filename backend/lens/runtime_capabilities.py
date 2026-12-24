"""Match versioned LensNode runtime reports against frozen Run requirements."""

import re

from .runtime_catalog import MODEL_MODES, PLATFORM_MANAGED, RUNTIME_API_VERSION

CAPABILITY_LABEL = "agent_runtimes_v2"
SNAPSHOT_KEY = "agent_runtime"
API_VERSION = RUNTIME_API_VERSION
_REVISION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")


def runtime_requirement(task, *, runtime_id, profile, features=(), model_mode=PLATFORM_MANAGED):
    """Describe a runtime independently of the protocol it uses."""

    return {
        "runtime_id": runtime_id,
        "api_version": API_VERSION,
        "task": task,
        "profile": profile,
        "features": sorted(set(features)),
        "model_mode": model_mode,
    }


def _strings(value):
    """Accept only arrays of strings in a capability declaration."""

    return value if isinstance(value, list) and all(isinstance(item, str) for item in value) else None


def match_runtime(node, requirement):
    """Return the exact runtime revision, with no fallback to legacy labels."""

    if not isinstance(requirement, dict) or type(requirement.get("api_version")) is not int:
        return None
    if (
        requirement["api_version"] != API_VERSION
        or not isinstance(requirement.get("runtime_id"), str)
        or _strings(requirement.get("features")) is None
    ):
        return None
    labels = node.labels if node else None
    entries = labels.get(CAPABILITY_LABEL) if isinstance(labels, dict) else None
    if not isinstance(entries, list):
        return None
    for entry in entries:
        if (
            not isinstance(entry, dict)
            or entry.get("runtime_id") != requirement.get("runtime_id")
            or type(entry.get("api_version")) is not int
            or entry["api_version"] != API_VERSION
        ):
            continue
        revision = entry.get("revision")
        if not isinstance(revision, str) or not _REVISION.fullmatch(revision) or revision in {"dev", "unknown"}:
            continue
        if "revision" in requirement and revision != requirement["revision"]:
            continue
        supported = entry.get("supports")
        if not isinstance(supported, list):
            continue
        for capabilities in supported:
            if not isinstance(capabilities, dict):
                continue
            features = _strings(capabilities.get("features"))
            modes = _strings(capabilities.get("model_modes"))
            if (
                capabilities.get("task") == requirement.get("task")
                and capabilities.get("profile") == requirement.get("profile")
                and features is not None
                and modes is not None
                and set(requirement["features"]).issubset(features)
                and requirement.get("model_mode") in modes
            ):
                return {**requirement, "revision": revision}
    return None


def frozen_runtime(contract):
    """Recognize a complete v2 Run contract before consuming it."""

    return (
        isinstance(contract, dict)
        and type(contract.get("api_version")) is int
        and contract["api_version"] == API_VERSION
        and all(isinstance(contract.get(key), str) and contract[key] for key in (
            "runtime_id", "revision", "task", "profile", "model_mode", "connection_ref", "target_node_uuid",
        ))
        and contract["model_mode"] in MODEL_MODES
        and _strings(contract.get("features")) is not None
        and type(contract.get("connection_version")) is int
        and contract["connection_version"] >= 1
    )
