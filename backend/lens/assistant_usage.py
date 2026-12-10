"""Tenant-owned assistant activity, using the same question scope as the directory."""

from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db.models import Avg, Count, F, Q
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework import serializers

from lens.models import Run, Session


class DailyAssistantQuestionsSerializer(serializers.Serializer):
    """Question count for one day in the administrator's time zone."""

    date = serializers.DateField()
    count = serializers.IntegerField()


class AssistantUsageSummarySerializer(serializers.Serializer):
    """Rolling 30-day metrics and oldest-first counts for the latest 14 calendar days."""

    questions_30d = serializers.IntegerField(help_text="Top-level user questions in the last 30 days.")
    average_duration_ms = serializers.IntegerField(
        allow_null=True, help_text="Mean elapsed milliseconds for completed or failed runs with valid timings."
    )
    failure_rate = serializers.FloatField(allow_null=True, help_text="Failed / (completed + failed), from 0 to 1.")
    questions_change = serializers.FloatField(
        allow_null=True, help_text="Relative change from the previous 30 days; null without a nonzero baseline."
    )
    failure_rate_change = serializers.FloatField(
        allow_null=True, help_text="Current minus previous failure rate, in ratio units."
    )
    daily_questions = DailyAssistantQuestionsSerializer(many=True)


def assistant_question_runs(tenant, assistant_ids):
    """Scope top-level user questions to one tenant on both sides of the relation."""
    return Run.objects.filter(
        tenant=tenant,
        session__tenant=tenant,
        session__source__in=(Session.Source.USER, Session.Source.CHATGPT),
        session__assistant_id__in=assistant_ids,
        source=Run.Source.USER,
        parent_run__isnull=True,
        retry_of_run__isnull=True,
    )


def assistant_usage_summary(tenant, assistant, user):
    """Aggregate actual outcomes and compare like-for-like rolling windows."""
    now = timezone.now()
    try:
        zone = ZoneInfo(getattr(getattr(user, "profile", None), "timezone", ""))
    except (ValueError, ZoneInfoNotFoundError):
        zone = timezone.get_default_timezone()
    start_date = timezone.localdate(now, zone) - timedelta(days=13)
    current = Q(created_at__gte=now - timedelta(days=30))
    failed = Q(status=Run.Status.FAILED)
    concluded = Q(status__in=(Run.Status.DONE, Run.Status.FAILED))
    timed = Q(finished_at__gte=F("started_at"), finished_at__lte=now)
    runs = assistant_question_runs(tenant, [assistant.pk]).filter(
        created_at__gte=now - timedelta(days=60), created_at__lte=now
    )
    metrics = runs.aggregate(
        questions=Count("pk", filter=current),
        previous_questions=Count("pk", filter=~current),
        concluded=Count("pk", filter=current & concluded),
        failed=Count("pk", filter=current & failed),
        previous_concluded=Count("pk", filter=~current & concluded),
        previous_failed=Count("pk", filter=~current & failed),
        duration=Avg(F("finished_at") - F("started_at"), filter=current & concluded & timed),
    )
    daily = dict(
        runs.filter(current)
        .annotate(day=TruncDate("created_at", tzinfo=zone))
        .filter(day__gte=start_date)
        .values("day")
        .annotate(count=Count("pk"))
        .values_list("day", "count")
    )
    rate = metrics["failed"] / metrics["concluded"] if metrics["concluded"] else None
    previous_rate = (
        metrics["previous_failed"] / metrics["previous_concluded"] if metrics["previous_concluded"] else None
    )
    duration = metrics["duration"]
    days = [start_date + timedelta(days=offset) for offset in range(14)]
    return {
        "questions_30d": metrics["questions"],
        "average_duration_ms": round(duration.total_seconds() * 1000) if duration is not None else None,
        "failure_rate": rate,
        "questions_change": (
            (metrics["questions"] - metrics["previous_questions"]) / metrics["previous_questions"]
            if metrics["previous_questions"]
            else None
        ),
        "failure_rate_change": rate - previous_rate if rate is not None and previous_rate is not None else None,
        "daily_questions": [{"date": day, "count": daily.get(day, 0)} for day in days],
    }
