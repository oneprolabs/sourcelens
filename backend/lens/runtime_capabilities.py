"""Match versioned LensNode runtime reports against frozen Run requirements."""

import re

from .models import GlobalSetting

ROLLOUT_KEY = "deployment.agent_runtime_matching"
CAPABILITY_LABEL = "agent_runtimes_v1"
SNAPSHOT_KEY = "agent_runtime"
API_VERSION = 1
_REVISION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}")


def lock_runtime_rollout():
    """Serialize a rollout change with creation of versioned Runs and batches."""

    setting, _ = GlobalSetting.objects.select_for_update().get_or_create(
        key=ROLLOUT_KEY, defaults={"value": False},
    )
    return setting


def runtime_matching_enabled(*, lock=True):
    """Check rollout state, locking new admission against a concurrent pause."""

    queryset = GlobalSetting.objects.filter(key=ROLLOUT_KEY, value=True)
    return (queryset.select_for_update() if lock else queryset).exists()


def runtime_requirement(task, *, use_acp, profile, features=(), model_mode="platform_managed"):
    """Describe the runtime and capabilities requested by a new Run."""

    return {
        "id": "codex" if use_acp else "deep-agents",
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
    if requirement["api_version"] != API_VERSION or _strings(requirement.get("features")) is None:
        return None
    labels = node.labels if node else None
    entries = labels.get(CAPABILITY_LABEL) if isinstance(labels, dict) else None
    if not isinstance(entries, list):
        return None
    for entry in entries:
        if (
            not isinstance(entry, dict)
            or entry.get("id") != requirement.get("id")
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
