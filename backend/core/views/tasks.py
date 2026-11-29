"""Platform-only task management with lean collection reads."""

from datetime import date, datetime, time, timedelta
from datetime import timezone as utc_timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from agentcore_task.adapters.django.models import TaskExecution
from agentcore_task.adapters.django.serializers import TaskStatsSerializer
from agentcore_task.adapters.django.services import get_task_stats, list_task_executions
from agentcore_task.adapters.django.views import TaskExecutionViewSet
from django.contrib.auth import get_user_model
from django.db.models import Count, Exists, OuterRef, Q
from django.db.models.functions import ExtractHour, ExtractMonth, TruncDate, TruncMonth
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.audit import record_audit
from accounts.permissions import HasPlatformSuperAdmin


class TaskOwnerOptionSerializer(serializers.Serializer):
    """Identify a task owner without exposing the account directory."""

    id = serializers.IntegerField()
    username = serializers.CharField(allow_blank=True)


class TaskFilterOptionsSerializer(serializers.Serializer):
    """Historical task filter choices available to platform administrators."""

    modules = serializers.ListField(child=serializers.CharField())
    task_names = serializers.ListField(child=serializers.CharField())
    owners = TaskOwnerOptionSerializer(many=True)


def _validate_task_filter_text(params, *fields):
    """Reject NUL before passing text filters to the database."""

    fields = ("module", "task_name", "start_date", "end_date", "timezone", "my_tasks", *fields)
    errors = {key: "Null characters are not allowed." for key in fields if "\x00" in params.get(key, "")}
    if errors:
        raise serializers.ValidationError(errors)


def _task_owner_id(request):
    """Apply explicit owners without resolving stale IDs to an unfiltered query."""

    params = request.query_params
    if created_by := params.get("created_by"):
        try:
            return int(created_by)
        except ValueError:
            raise serializers.ValidationError({"created_by": "Use a valid user ID."}) from None
    return request.user.pk if params.get("my_tasks") is None else None


def _task_timezone(params):
    """Resolve the optional calendar time zone."""

    zone_name = params.get("timezone", "").strip()
    if zone_name:
        try:
            return ZoneInfo(zone_name)
        except (ZoneInfoNotFoundError, ValueError):
            raise serializers.ValidationError({"timezone": "Invalid time zone."}) from None
    return None


def _task_calendar_bound(queryset, day, zone, *, is_end):
    """Apply local calendar bounds even when a clock change crosses midnight."""

    if is_end and day == date.max:
        return queryset.alias(task_date=TruncDate("created_at", tzinfo=zone)).filter(task_date__lte=day)
    boundary = datetime.combine(day + timedelta(days=1) if is_end else day, time.min, tzinfo=zone)
    if boundary.utcoffset() != boundary.replace(fold=1).utcoffset():
        lookup = "task_date__lte" if is_end else "task_date__gte"
        return queryset.alias(task_date=TruncDate("created_at", tzinfo=zone)).filter(**{lookup: day})
    lookup = "created_at__lt" if is_end else "created_at__gte"
    return queryset.filter(**{lookup: boundary})


def _local_task_calendar_window(queryset, params, zone):
    """Validate and apply the explicit ISO calendar bounds shared by both endpoints."""

    dates = {}
    errors = {}
    for key in ("start_date", "end_date"):
        raw = params.get(key, "").strip()
        if not raw:
            continue
        try:
            day = date.fromisoformat(raw)
        except ValueError:
            day = None
        if day is None or day.isoformat() != raw:
            errors[key] = "Use a valid ISO date."
        else:
            dates[key] = day
    if errors:
        raise serializers.ValidationError(errors)

    for key, day in dates.items():
        queryset = _task_calendar_bound(queryset, day, zone, is_end=key == "end_date")
    return queryset, dates


def _task_list_queryset(params, owner_id, zone):
    """Build the shared collection before applying the selected status."""

    queryset = list_task_executions(
        module=params.get("module") or None,
        task_name=params.get("task_name") or None,
        created_by=owner_id,
        start_date=None if zone else params.get("start_date") or None,
        end_date=None if zone else params.get("end_date") or None,
        search=params.get("search") or None,
        config_platform=params.get("config_platform") or None,
        config_key=params.get("config_key") or None,
    )
    if zone:
        queryset, _ = _local_task_calendar_window(queryset, params, zone)
    if keyword := params.get("keyword", "").strip():
        queryset = queryset.filter(
            Q(task_id__icontains=keyword) | Q(task_name__icontains=keyword) | Q(module__icontains=keyword)
        )
    return queryset


def local_task_stats(queryset, params, zone):
    """Aggregate all task statistics over the same local calendar window."""

    queryset, dates = _local_task_calendar_window(queryset, params, zone)

    counts = {
        "total": Count("pk"),
        **{
            key: Count("pk", filter=Q(status=key.upper()))
            for key in ("pending", "started", "success", "failure", "retry", "revoked")
        },
    }
    result = queryset.aggregate(**counts)
    for field in ("module", "task_name"):
        result[f"by_{field}"] = {
            row[field]: {key: row[key] for key in counts} for row in queryset.values(field).annotate(**counts)
        }

    granularity = (params.get("granularity") or "").strip().lower()
    if granularity not in {"day", "month", "year"}:
        return result
    end = dates.get("end_date") or dates.get("start_date") or timezone.now().astimezone(zone).date()
    start = dates.get("start_date") or dates.get("end_date") or end
    if granularity == "day":
        queryset = _task_calendar_bound(queryset, start, zone, is_end=False)
        queryset = _task_calendar_bound(queryset, start, zone, is_end=True)
        expression = ExtractHour("created_at", tzinfo=zone)
        buckets = [(hour, f"{hour:02d}:00") for hour in range(24)]
    elif granularity == "month":
        if "start_date" not in dates:
            start = end - timedelta(days=29)
        expression = TruncDate("created_at", tzinfo=zone)
        buckets = [
            (start + timedelta(days=i), (start + timedelta(days=i)).isoformat()) for i in range((end - start).days + 1)
        ]
    else:
        expression = TruncMonth("created_at", tzinfo=zone)
        first = start.year * 12 + start.month - 1 if "start_date" in dates else end.year * 12
        last = end.year * 12 + end.month - 1 if "end_date" in dates else end.year * 12 + 11
        buckets = [
            (f"{month // 12}-{month % 12 + 1:02d}", f"{month // 12}-{month % 12 + 1:02d}")
            for month in range(first, last + 1)
        ]
    rows = (
        queryset.annotate(bucket_key=expression)
        .values("bucket_key")
        .annotate(
            count=Count("pk"),
            success=Count("pk", filter=Q(status="SUCCESS")),
            failure=Count("pk", filter=Q(status="FAILURE")),
        )
    )
    bucket_counts = {
        row["bucket_key"].strftime("%Y-%m") if granularity == "year" else row["bucket_key"]: row for row in rows
    }
    result["series"] = [
        {
            "bucket": label,
            **{field: bucket_counts.get(key, {}).get(field, 0) for field in ("count", "success", "failure")},
        }
        for key, label in buckets
    ]
    return result


class TaskExecutionListViewSet(TaskExecutionViewSet):
    """Protect every inherited action and keep task list reads compact."""

    permission_classes = [HasPlatformSuperAdmin]

    @extend_schema(
        tags=["task-management"], summary="Get task filter options", responses={200: TaskFilterOptionsSerializer}
    )
    @action(detail=False, methods=["get"], url_path="filter-options")
    def filter_options(self, request):
        """List the filters and existing owners across readable task history."""

        choices = {}
        for field, key in (("module", "modules"), ("task_name", "task_names")):
            choices[key] = list(
                TaskExecution.objects.exclude(**{field: ""})
                .exclude(**{f"{field}__isnull": True})
                .order_by(field)
                .values_list(field, flat=True)
                .distinct()
            )
        executions = TaskExecution.objects.filter(created_by_id=OuterRef("pk"))
        choices["owners"] = list(
            get_user_model().objects.filter(Exists(executions)).order_by("username", "pk").values("id", "username")
        )
        return Response(choices)

    @extend_schema(tags=["task-management"], summary="Get task statistics", responses={200: TaskStatsSerializer})
    @action(detail=False, methods=["get"])
    def stats(self, request):
        """Keep vendor totals and add current success and failure counts per bucket."""

        params = request.query_params
        _validate_task_filter_text(params, "granularity")
        zone = _task_timezone(params)
        owner_id = _task_owner_id(request)
        queryset = TaskExecution.objects.all()
        for key in ("module", "task_name"):
            if params.get(key):
                queryset = queryset.filter(**{key: params[key]})
        if owner_id is not None:
            queryset = queryset.filter(created_by_id=owner_id)
        if zone:
            return Response(local_task_stats(queryset, params, zone))

        result = get_task_stats(
            module=params.get("module") or None,
            task_name=params.get("task_name") or None,
            created_by=owner_id,
            start_date=params.get("start_date") or None,
            end_date=params.get("end_date") or None,
            granularity=params.get("granularity") or None,
        )
        response = Response(TaskStatsSerializer(result).data)
        series = response.data.get("series")
        if series is None:
            return response

        dates = {}
        for key, lookup in (("start_date", "gte"), ("end_date", "lte")):
            try:
                value = datetime.strptime(params.get(key, "").strip()[:10], "%Y-%m-%d").date()
            except (TypeError, ValueError):
                continue
            dates[key] = value
            queryset = queryset.filter(**{f"created_at__date__{lookup}": value})

        granularity = (params.get("granularity") or "").strip().lower()
        if granularity == "day":
            day = dates.get("start_date") or dates.get("end_date") or timezone.now().date()
            day_start = datetime.combine(day, datetime.min.time(), tzinfo=utc_timezone.utc)
            queryset = queryset.filter(created_at__gte=day_start, created_at__lt=day_start + timedelta(days=1))
            bucket = ExtractHour("created_at")
        elif granularity == "month":
            bucket = TruncDate("created_at")
        else:
            bucket = ExtractMonth("created_at")
        rows = (
            queryset.annotate(bucket_key=bucket)
            .values("bucket_key")
            .annotate(
                success=Count("pk", filter=Q(status="SUCCESS")),
                failure=Count("pk", filter=Q(status="FAILURE")),
            )
        )
        counts = {row["bucket_key"]: row for row in rows}
        for item in series:
            label = item["bucket"]
            if granularity == "day":
                key = int(label[:2])
            elif granularity == "month":
                key = datetime.strptime(label, "%Y-%m-%d").date()
            else:
                key = int(label[-2:])
            row = counts.get(key, {})
            item.update(success=row.get("success", 0), failure=row.get("failure", 0))
        return response

    def _filtered_list_queryset(self):
        """Apply the filters shared by the list and its status counts."""
        params = self.request.query_params
        _validate_task_filter_text(params, "status", "keyword", "search", "config_platform", "config_key")
        return _task_list_queryset(params, _task_owner_id(self.request), _task_timezone(params))

    def get_queryset(self):
        """Load metadata only when the list serializer will include it."""
        if self.action != "list":
            return super().get_queryset()
        queryset = self._filtered_list_queryset()
        if status := self.request.query_params.get("status"):
            queryset = queryset.filter(status=status)
        deferred = ["task_args", "task_kwargs", "result", "error", "traceback"]
        include_metadata = self.request.query_params.get("include_metadata", "true")
        if include_metadata.lower() in {"0", "false", "no", "off"}:
            deferred.append("metadata")
        return queryset.defer(*deferred)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "include_status_counts",
                bool,
                description="Add status_counts (all, success, failure, started, pending) before status and pagination.",
                default=False,
            )
        ]
    )
    def list(self, request, *args, **kwargs):
        """Optionally return counts for all statuses in the current list scope."""
        response = super().list(request, *args, **kwargs)
        if request.query_params.get("include_status_counts") == "true":
            response.data["status_counts"] = self.filter_queryset(self._filtered_list_queryset()).aggregate(
                all=Count("pk"),
                success=Count("pk", filter=Q(status="SUCCESS")),
                failure=Count("pk", filter=Q(status="FAILURE")),
                started=Count("pk", filter=Q(status="STARTED")),
                pending=Count("pk", filter=Q(status="PENDING")),
            )
        return response

    def finalize_response(self, request, response, *args, **kwargs):
        """Audit successful manual syncs, including legacy sync-on-read routes."""
        action = getattr(self, "action", "")
        sync_requested = action == "sync" or (
            action in {"status", "by_task_id"} and request.query_params.get("sync", "true").lower() == "true"
        )
        if sync_requested and response.status_code == 200:
            record_audit(
                action="task.sync",
                actor=request.user,
                request=request,
                resource_type="task",
                resource_id=response.data.get("id", ""),
            )
        return super().finalize_response(request, response, *args, **kwargs)
