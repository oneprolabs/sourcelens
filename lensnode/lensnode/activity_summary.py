"""Compact rollups of authorized activity evidence for report synthesis."""

import hashlib
import json
from collections import Counter
from urllib.parse import urlsplit

ACTIVITY_SOURCE_TOOLS = {
    provider: f"{provider}_activity_summary" for provider in ("jira", "gitlab", "github")
}


def _actor(record):
    """Keep verified actors separate from owners and unattributed activity."""
    actor = record.get("event_actor")
    if actor and actor.get("verified") is True and actor.get("identity"):
        return actor["identity"], actor.get("name") or "Unnamed account", "event_actor"
    owner = record.get("roles", {}).get("assignee")
    if record["provider"] == "jira" and owner and owner.get("verified") is True and owner.get("identity"):
        return owner["identity"], owner.get("name") or "Unnamed account", "assignee_not_actor"
    return "", "Unattributed", "unknown_actor"


def _example(record):
    """Return a short source reference with the original evidence ID."""
    url = record.get("url") or ""
    try:
        parsed = urlsplit(url)
        if (
            len(url) > 800
            or any(char.isspace() or ord(char) < 32 or char == "\\" for char in url)
            or parsed.scheme not in {"https", "http"}
            or not parsed.hostname
            or parsed.username is not None
        ):
            url = ""
    except ValueError:
        url = ""
    return {
        "evidence_id": record["evidence_id"], "id": record["id"], "event": record["event"],
        "timestamp": record["timestamp"], "title": record.get("title", "")[:180], "url": url,
        "kind": record["kind"], "resource": next(iter(record.get("resources", [])), "")[:160],
    }


def _source_scope(source):
    """Preserve the time window and coverage without copying raw provider errors."""
    coverage = source["coverage"]
    resources = coverage.get("resources", [])
    missing = [entry for entry in resources if entry.get("complete") is not True]
    if source["provider"] == "github":
        issue_gaps = [
            {
                "resource": entry["resource"][:160],
                "queries": {field: status for field, status in entry["issue_coverage"].items()
                            if status not in {"complete", "empty", "disabled"}},
            }
            for entry in missing if entry.get("issue_coverage")
        ]
        details = {"issue_gaps": [gap for gap in issue_gaps if gap["queries"]][:3]}
    else:
        details = {}
    return {
        "snapshot_id": source["snapshot_id"], "provider": source["provider"], "tool": source["tool"],
        "coverage": {
            "complete": coverage["complete"],
            **details,
            "scope": coverage.get("scope", {}),
            "resource_count": len(resources),
            "incomplete_resource_count": len(missing),
            "incomplete_resources": [str(entry.get("resource", ""))[:160] for entry in missing[:3]],
        },
    }


def build_activity_summary(material, raw_snapshot_sha256):
    """Group saved activity facts by source account and attribution, never by display name."""
    sources = material["sources"]
    if not sources or any(ACTIVITY_SOURCE_TOOLS.get(source["provider"]) != source["tool"] for source in sources):
        return None
    by_prefix = {source["snapshot_id"][:24]: source for source in sources}
    counts = Counter()
    groups = {}
    seen = set()
    for record in material["records"]:
        source = by_prefix[record["evidence_id"].split(":", 1)[0]]
        if record.get("provider") != source["provider"] or not all(
            record.get(field) for field in ("id", "kind", "event", "timestamp")
        ):
            return None
        provider, connection = source["provider"], source["connection"]
        resource = next(iter(record.get("resources", [])), "") if record["kind"] != "commits" else ""
        key = (provider, connection, resource, record["kind"], record["id"], record["event"], record["timestamp"])
        if key in seen:
            continue
        seen.add(key)
        counts[provider] += 1
        identity, name, attribution = _actor(record)
        group_key = (provider, connection, identity, attribution)
        if group_key not in groups:
            group_id = hashlib.sha256(json.dumps(group_key).encode()).hexdigest()[:24]
            groups[group_key] = {
                "group_id": group_id, "provider": provider, "name": name[:120], "attribution": attribution,
                "count": 0, "events": Counter(), "kinds": Counter(), "examples": {},
            }
        group = groups[group_key]
        event = record["event"]
        group["count"] += 1
        group["events"][event] += 1
        group["kinds"][record["kind"]] += 1
        previous = group["examples"].get(event)
        if previous is None or record["timestamp"] > previous["timestamp"]:
            group["examples"][event] = _example(record)
    rows = list(groups.values())
    for row in rows:
        row["examples"] = sorted(row["examples"].values(), key=lambda sample: sample["timestamp"], reverse=True)[:2]
    rows.sort(key=lambda row: (row["provider"], -row["count"], row["name"], row["group_id"]))
    return {
        "view": "activity_summary", "raw_snapshot_sha256": raw_snapshot_sha256,
        "records": rows, "sources": [_source_scope(source) for source in sources],
        "activity_count": len(seen),
        "provider_counts": {source["provider"]: counts[source["provider"]] for source in sources},
        "complete": material["complete"],
    }
