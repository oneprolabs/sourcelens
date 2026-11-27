"""Best-effort short-term samples of the workload observed on a LensNode."""

import logging
from datetime import timedelta
from datetime import timezone as dt_timezone

from django.core.cache import cache
from django.utils import timezone

from .models import Run

LOGGER = logging.getLogger(__name__)
SAMPLE_INTERVAL_SECONDS = 60
HISTORY_MINUTES = 60
SAMPLE_TTL_SECONDS = 70 * 60
SAMPLE_LOCK_TTL_SECONDS = 30


def _bucket_start(value):
    """Return the UTC minute bucket for an aware datetime."""

    utc_value = value.astimezone(dt_timezone.utc)
    return utc_value.replace(second=0, microsecond=0)


def _sample_key(node_uuid, bucket):
    """Build a cache key scoped to one node and one UTC minute."""

    return f"lens:node-load:{node_uuid}:{int(bucket.timestamp())}"


def record_node_load_sample(node_id, node_uuid, observed_at=None):
    """Record one minute's active Run count without affecting heartbeats.

    Cache is intentionally used as a bounded, short-lived history store. A
    cache outage or a failed count must never make a connected node unhealthy.
    """

    observed_at = observed_at or timezone.now()
    bucket = _bucket_start(observed_at)
    key = _sample_key(node_uuid, bucket)
    lock_key = f"{key}:lock"
    try:
        if cache.get(key) is not None:
            return
        if not cache.add(lock_key, True, SAMPLE_LOCK_TTL_SECONDS):
            return
        if cache.get(key) is not None:
            return
        active_count = Run.objects.filter(
            lensnode_id=node_id,
            status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
        ).count()
        cache.set(
            key,
            {
                "sampled_at": observed_at.astimezone(dt_timezone.utc).isoformat(),
                "active_run_count": active_count,
            },
            SAMPLE_TTL_SECONDS,
        )
    except Exception:  # pragma: no cover - cache backends vary by deployment
        LOGGER.warning("Unable to record LensNode load sample", exc_info=True)


def load_history(node_uuid, now=None):
    """Return the last hour as 60 minute buckets, preserving missing samples."""

    now = now or timezone.now()
    current = _bucket_start(now)
    first = current - timedelta(minutes=HISTORY_MINUTES - 1)
    buckets = [first + timedelta(minutes=index) for index in range(HISTORY_MINUTES)]
    values = cache.get_many([_sample_key(node_uuid, bucket) for bucket in buckets])
    samples = []
    for bucket in buckets:
        value = values.get(_sample_key(node_uuid, bucket))
        count = value.get("active_run_count") if isinstance(value, dict) else None
        sampled_at = value.get("sampled_at") if isinstance(value, dict) else None
        if not isinstance(count, int) or count < 0:
            count = None
        if not isinstance(sampled_at, str):
            sampled_at = None
        samples.append(
            {
                "timestamp": bucket.isoformat(),
                "sampled_at": sampled_at,
                "active_run_count": count,
            }
        )
    return samples
