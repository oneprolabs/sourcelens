"""Usage queries operate on immutable SourceLens ownership, never global series."""

import csv
from calendar import monthrange
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from agentcore_metering.adapters.django.models import LLMUsage
from agentcore_metering.adapters.django.services.usage_aggregation import (
    _bucket_key_for_fill,
    _build_expected_buckets,
    _parse_date,
    _parse_end_date,
)
from django.db.models import BooleanField, Case, Count, F, FloatField, Q, Sum, Value, When, Window
from django.db.models.functions import (
    Cast,
    Coalesce,
    Extract,
    ExtractHour,
    RowNumber,
    TruncDate,
    TruncHour,
    TruncMonth,
)
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.delegation import is_delegated_request
from accounts.permissions import HasPlatformSuperAdmin
from lens.llm_resilience import MAX_FALLBACKS
from lens.model_scope import HasModelAccess, model_tenant

TOKEN_FIELDS = ("prompt_tokens", "completion_tokens", "total_tokens", "cached_tokens", "reasoning_tokens")
MODEL_REF = "^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$"
ATTEMPT_LIMIT = 40


def usage_window(params):
    """Read calendar dates in an optional IANA zone and keep exact instants unchanged."""

    zone_name = params.get("timezone", "").strip()
    try:
        zone = ZoneInfo(zone_name) if zone_name else None
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise serializers.ValidationError({"timezone": "Invalid time zone."}) from error

    def read(key, parser):
        raw = params.get(key)
        if not raw:
            return None
        value = parser(raw)
        if value is None:
            raise serializers.ValidationError({key: "Use a valid ISO date."})
        if zone is None:
            return value
        return value.replace(tzinfo=zone) if is_calendar_date(raw) else value.astimezone(zone)

    return zone, read("start_date", _parse_date), read("end_date", _parse_end_date)


def is_calendar_date(raw):
    """Identify the date-only values accepted by the existing date parser."""

    raw = raw.strip()
    return len(raw) <= 10 and "T" not in raw and " " not in raw


def scoped_usage(request):
    """Select only records with explicit ownership in the active billing scope."""

    return LLMUsage.objects.filter(ownership__isnull=False, ownership__tenant=model_tenant(request))


def backup_attempt():
    """Require runtime correlation fields and a selected model distinct from the primary."""

    return Q(
        metadata__model_call_id__regex="^[0-9a-f]{32}$",
        metadata__primary_model_ref__regex=MODEL_REF,
        metadata__selected_model_ref__regex=MODEL_REF,
        metadata__fallback_attempt__in=list(range(1, MAX_FALLBACKS + 1)),
    ) & ~Q(metadata__primary_model_ref=F("metadata__selected_model_ref"))


def with_backup_attempt(query):
    """Share the same classification between serialization and collection filters."""

    return query.annotate(is_backup=Case(When(backup_attempt(), then=True), default=False, output_field=BooleanField()))


def usage_result(usage):
    """Describe the recorded metering result without changing its accounting."""

    return "failed" if not usage.success else "transferred" if usage.is_backup else "succeeded"


def filter_usage_date(query, value, zone, *, is_end):
    """Use an indexed timestamp bound unless a time change crosses midnight."""

    day = value.date()
    if is_end and day == date.max:
        return query.alias(usage_date=TruncDate("created_at", tzinfo=zone)).filter(usage_date__lte=day)
    boundary_day = day + timedelta(days=1) if is_end else day
    midnight = datetime.combine(boundary_day, time.min, zone)
    if midnight.utcoffset() != midnight.replace(fold=1).utcoffset():
        # A skipped or repeated midnight may not divide the two local dates.
        lookup = "usage_date__lte" if is_end else "usage_date__gte"
        return query.alias(usage_date=TruncDate("created_at", tzinfo=zone)).filter(**{lookup: day})
    lookup = "created_at__lt" if is_end else "created_at__gte"
    return query.filter(**{lookup: midnight})


def filter_usage_bucket(query, key, granularity, zone):
    """Match the chart's local bucket, including both occurrences of a repeated hour."""

    try:
        if granularity == "month":
            day = date.fromisoformat(key)
            if key != day.isoformat():
                raise ValueError
        elif granularity in {"day", "year"}:
            value = datetime.fromisoformat(key)
            if value.replace(minute=0, second=0, microsecond=0, tzinfo=None).isoformat() != key:
                raise ValueError
            day = value.date()
            if granularity == "year" and (day.day != 1 or value.hour != 0):
                raise ValueError
        else:
            raise ValueError
    except ValueError:
        raise serializers.ValidationError({"bucket": "Use an aligned local hour, day or month."}) from None

    zone = zone or UTC
    last_day = day.replace(day=monthrange(day.year, day.month)[1]) if granularity == "year" else day
    query = filter_usage_date(query, datetime.combine(day, time.min), zone, is_end=False)
    query = filter_usage_date(query, datetime.combine(last_day, time.min), zone, is_end=True)
    if granularity == "day":
        query = query.alias(usage_hour=ExtractHour("created_at", tzinfo=zone)).filter(usage_hour=value.hour)
    return query


def usage_queryset(request, zone, start, end):
    """Filter records in the active billing scope."""

    return filter_usage(scoped_usage(request), request.query_params, zone, start, end)


def filter_usage(query, params, zone, start, end):
    """Validate filters before applying them to the authorized collection."""

    for key, value, is_end in (("start_date", start, False), ("end_date", end, True)):
        if value is None:
            continue
        if zone and is_calendar_date(params[key]):
            query = filter_usage_date(query, value, zone, is_end=is_end)
        else:
            lookup = "created_at__lte" if is_end else "created_at__gte"
            query = query.filter(**{lookup: value})
    if params.get("user_id"):
        try:
            user_id = int(params["user_id"])
        except (ValueError, TypeError):
            raise serializers.ValidationError({"user_id": "Use a valid user ID."}) from None
        query = query.filter(user_id=user_id)
    if params.get("model"):
        query = query.filter(model__icontains=params["model"])
    if params.get("model_exact"):
        query = query.filter(model=params["model_exact"])
    if params.get("search"):
        query = query.filter(Q(model__icontains=params["search"]) | Q(user__username__icontains=params["search"]))
    if params.get("success") in {"true", "false"}:
        query = query.filter(success=params["success"] == "true")
    result = params.get("result")
    if result:
        if result not in {"succeeded", "failed", "transferred"}:
            raise serializers.ValidationError({"result": "Use succeeded, failed or transferred."})
        if result == "failed":
            query = query.filter(success=False)
        else:
            query = with_backup_attempt(query).filter(success=True, is_backup=result == "transferred")
    if "bucket" in params or "bucket_granularity" in params:
        query = filter_usage_bucket(query, params.get("bucket", ""), params.get("bucket_granularity"), zone)
    return query


def aggregate_values():
    """Share accounting definitions across totals, models and chart buckets."""

    return {
        **{f"total_{field}" if field != "total_tokens" else field: Sum(field) for field in TOKEN_FIELDS},
        "total_calls": Count("id"),
        "successful_calls": Count("id", filter=Q(success=True)),
        "failed_calls": Count("id", filter=Q(success=False)),
        "total_cost": Sum("cost"),
        "priced_calls": Count("id", filter=Q(cost__isnull=False)),
        "unpriced_calls": Count("id", filter=Q(cost__isnull=True)),
    }


def cost_totals(query):
    """Currencies cannot be added together into a fictitious USD amount."""

    return {
        row["cost_currency"] or "USD": float(row["amount"])
        for row in query.filter(cost__isnull=False).values("cost_currency").annotate(amount=Sum("cost"))
    }


def normalize(row, costs):
    """Keep unknown pricing distinct from a known zero charge."""

    priced, unpriced = row.get("priced_calls", 0), row.get("unpriced_calls", 0)
    row["cost_status"] = (
        "partial" if priced and unpriced else "priced" if priced else "unavailable" if unpriced else "empty"
    )
    row["cost_totals"] = costs
    row["total_cost_currency"] = next(iter(costs), "USD") if len(costs) <= 1 else "MIXED"
    row["total_cost"] = next(iter(costs.values()), 0) if len(costs) <= 1 else None
    for key in aggregate_values():
        if key != "total_cost":
            row[key] = row.get(key) or 0
    return row


def series_bucket_key(bucket, granularity, zone):
    """Keep local bucket labels at wall time, which can repeat or skip an hour."""

    if zone is None:
        return _bucket_key_for_fill(bucket, granularity)
    return (bucket.replace(tzinfo=None) if isinstance(bucket, datetime) else bucket).isoformat()


def token_peak(query, items, model_series, granularity, zone, *, include_user):
    """Flag the strongest bucket at least 3× the mean of at least three other active buckets."""

    active = [row for row in items if row["total_tokens"] > 0]
    if len(active) < 4:
        return None
    peak = max(active, key=lambda row: row["total_tokens"])
    total = peak["total_tokens"]
    baseline_total = sum(row["total_tokens"] for row in active) - total
    scaled_total = total * (len(active) - 1)
    if scaled_total < 3 * baseline_total:
        return None

    key = peak["bucket"].removesuffix("+00:00")
    actor = None
    if include_user:
        actor = (
            filter_usage_bucket(query, key, granularity, zone)
            .exclude(user_id=None)
            .values("user_id", "user__username")
            .annotate(tokens=Sum("total_tokens"))
            .filter(tokens__gt=0)
            .order_by("-tokens", "user_id")
            .first()
        )
    model = min(
        (row for row in model_series if row["bucket"] == peak["bucket"]),
        key=lambda row: (-row["total_tokens"], row["model"]),
    )
    return {
        "bucket": key,
        "ratio": scaled_total / baseline_total,
        "top_user": ({"username": actor["user__username"], "share": actor["tokens"] / total} if actor else None),
        "top_model": model["model"] or None,
    }


def performance_series(query, bucket_expression, granularity, zone):
    """Average measured timings per bucket and model using only authorized rows."""

    groups = defaultdict(lambda: defaultdict(lambda: [0.0, 0]))
    rows = query.annotate(bucket=bucket_expression).values(
        "bucket", "model", "created_at", "started_at", "first_chunk_at", "is_streaming", "completion_tokens"
    )
    for row in rows.iterator(chunk_size=2000):
        if not row["started_at"]:
            continue
        key = (series_bucket_key(row["bucket"], granularity, zone), row["model"])
        duration = max(0.0, (row["created_at"] - row["started_at"]).total_seconds())
        metrics = {"avg_e2e_latency_sec": duration}
        if row["is_streaming"] and row["first_chunk_at"]:
            metrics["avg_ttft_sec"] = max(0.0, (row["first_chunk_at"] - row["started_at"]).total_seconds())
        if duration > 0:
            metrics["avg_output_tps"] = (row["completion_tokens"] or 0) / duration
        for metric, value in metrics.items():
            groups[key][metric][0] += value
            groups[key][metric][1] += 1
    return {
        key: {metric: round(total / count, 4) for metric, (total, count) in metrics.items()}
        for key, metrics in groups.items()
    }


class DurationSeconds(Extract):
    """Read a Django timestamp difference in seconds on PostgreSQL and SQLite."""

    lookup_name = "epoch"
    output_field = FloatField()

    def as_sqlite(self, compiler, connection):
        """Convert SQLite's integer microseconds instead of extracting an interval field."""

        return compiler.compile(Cast(self.lhs, FloatField()) / Value(1_000_000.0))


def model_performance_p50(query, models):
    """Compute exact medians of valid measurements from the filtered usage rows."""

    measured = query.filter(started_at__isnull=False, created_at__gte=F("started_at"))
    elapsed = DurationSeconds(F("created_at") - F("started_at"))
    first_token = measured.filter(
        is_streaming=True, first_chunk_at__gte=F("started_at"), first_chunk_at__lte=F("created_at")
    )
    output_rate = measured.filter(created_at__gt=F("started_at"))
    output_tokens = Coalesce(Cast("completion_tokens", FloatField()), Value(0.0))
    summaries = defaultdict(dict)

    for key, rows, metric in (
        ("p50_e2e_latency_sec", measured, elapsed),
        ("p50_ttft_sec", first_token, DurationSeconds(F("first_chunk_at") - F("started_at"))),
        ("p50_output_tps", output_rate, output_tokens / elapsed),
    ):
        # Return only the one or two middle ranks per model, regardless of request volume.
        middle = (
            rows.annotate(measurement=metric)
            .alias(
                rank=Window(RowNumber(), partition_by=F("model"), order_by=F("measurement").asc()),
                model_count=Window(Count("pk"), partition_by=F("model")),
            )
            .filter(rank__gte=(F("model_count") + 1) / 2, rank__lte=(F("model_count") + 2) / 2)
            .order_by()
            .values_list("model", "measurement")
        )
        samples = defaultdict(list)
        for model, value in middle:
            samples[model].append(value)
        for model, values in samples.items():
            summaries[model][key] = round(sum(values) / len(values), 4)

    return [{"model": model, **summaries[model]} for model in models if model in summaries]


class ModelUsageView(APIView):
    """Paginate safe usage fields inside a single billing scope."""

    permission_classes = [HasModelAccess]

    def get(self, request):
        """Do not expose raw provider errors, prompts or arbitrary tracker metadata."""

        query = usage_queryset(request, *usage_window(request.query_params)).select_related("user")
        query = with_backup_attempt(query).order_by("-created_at", "pk")
        try:
            page = max(1, int(request.query_params.get("page", 1)))
            size = min(100, max(1, int(request.query_params.get("page_size", 20))))
        except (ValueError, TypeError):
            raise serializers.ValidationError("Use valid pagination numbers.") from None
        items = []
        offset = (page - 1) * size
        for usage in query[offset : offset + size]:
            latency = max(0, (usage.created_at - usage.started_at).total_seconds()) if usage.started_at else None
            metadata = usage.metadata if isinstance(usage.metadata, dict) else {}
            safe_keys = {
                "run_uuid",
                "datasource_uuid",
                "task_id",
                "model_call_id",
                "primary_model_ref",
                "selected_model_ref",
                "fallback_attempt",
                "node_name",
            }
            item = {
                "id": str(usage.pk),
                "user_id": usage.user_id,
                "username": usage.user.username if usage.user else None,
                "model": usage.model,
                **{key: getattr(usage, key) for key in TOKEN_FIELDS},
                "cost": float(usage.cost) if usage.cost is not None else None,
                "cost_currency": usage.cost_currency or "USD",
                "success": usage.success,
                "result": usage_result(usage),
                "has_fallback": usage.is_backup,
                "error": "" if usage.success else "Model call failed.",
                "created_at": usage.created_at.isoformat(),
                "started_at": usage.started_at.isoformat() if usage.started_at else None,
                "latency_sec": latency,
                "e2e_latency_sec": latency,
                "output_tps": round(usage.completion_tokens / latency, 2) if latency else None,
                "metadata": {key: value for key, value in metadata.items() if key in safe_keys},
            }
            if usage.is_streaming and usage.first_chunk_at and usage.started_at:
                item["ttft_sec"] = max(0, (usage.first_chunk_at - usage.started_at).total_seconds())
            items.append(item)
        return Response({"results": items, "total": query.count(), "page": page, "page_size": size})


class ModelUsageAttemptsView(APIView):
    """Read recorded attempts for a backup row within its current billing scope."""

    permission_classes = [HasModelAccess]

    def get(self, request, usage_id):
        """Do not resolve current model configuration or expose raw tracker errors."""

        scope = scoped_usage(request)
        selected = get_object_or_404(scope.filter(backup_attempt()), pk=usage_id)
        metadata = selected.metadata
        chain = scope.filter(
            user_id=selected.user_id,
            metadata__model_call_id=metadata["model_call_id"],
            metadata__primary_model_ref=metadata["primary_model_ref"],
        ).filter(
            backup_attempt()
            | Q(metadata__fallback_attempt=0, metadata__selected_model_ref=metadata["primary_model_ref"])
        )
        other_rows = list(
            chain.exclude(pk=selected.pk).order_by("metadata__fallback_attempt", "created_at", "pk")[:ATTEMPT_LIMIT]
        )
        incomplete = len(other_rows) >= ATTEMPT_LIMIT
        rows = sorted(
            [*other_rows[: ATTEMPT_LIMIT - 1], selected],
            key=lambda row: (row.metadata["fallback_attempt"], row.created_at, row.pk),
        )
        terminal_rows = {
            row.metadata["fallback_attempt"]: row.pk for row in rows if row.metadata.get("retry_attempt") is not True
        }
        empty_rows = {
            terminal_rows.get(int(row.metadata["fallback_attempt"]) - 1)
            for row in rows
            if row.metadata.get("fallback_reason") == "empty_response" and row.metadata["fallback_attempt"] > 0
        }
        primary_skipped = any(
            row.metadata["fallback_attempt"] == 1 and row.metadata.get("fallback_reason") == "circuit_open"
            for row in rows
        )
        attempts = []
        for row in rows:
            index = int(row.metadata["fallback_attempt"])
            reason = row.metadata.get("fallback_reason")
            attempts.append(
                {
                    "id": str(row.pk),
                    "model": row.model,
                    "index": index,
                    "success": row.success,
                    "empty_response": row.pk in empty_rows,
                    "retry": row.metadata.get("retry_attempt") is True,
                    "reason": (
                        reason if index and reason in ("empty_response", "provider_error", "circuit_open") else None
                    ),
                    "latency_sec": (
                        max(0, (row.created_at - row.started_at).total_seconds()) if row.started_at else None
                    ),
                }
            )
        return Response(
            {
                "attempts": attempts,
                "primary_skipped": primary_skipped,
                "incomplete": incomplete
                or not set(range(int(primary_skipped), int(metadata["fallback_attempt"]) + 1)) <= terminal_rows.keys(),
            }
        )


class _CsvBuffer:
    """Provide csv.writer with a streaming response buffer."""

    def write(self, value):
        """Return each CSV row to the response iterator."""

        return value


def _safe_csv_text(value):
    """Prevent spreadsheet applications from evaluating untrusted text."""

    text = str(value or "")
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r")):
        return "'" + text
    return text


class ModelUsageExportView(APIView):
    """Export the filtered usage collection under the same scope as the list."""

    permission_classes = [HasModelAccess]

    def get(self, request):
        """Stream safe usage fields without provider errors or metadata."""

        zone, start, end = usage_window(request.query_params)
        query = with_backup_attempt(usage_queryset(request, zone, start, end))
        query = query.select_related("user").order_by("-created_at", "pk")
        writer = csv.writer(_CsvBuffer())

        def rows():
            """Generate a UTF-8 CSV without loading the collection into memory."""

            yield "\ufeff" + writer.writerow(
                [
                    "time",
                    "user",
                    "model",
                    "input_tokens",
                    "output_tokens",
                    "total_tokens",
                    "latency_seconds",
                    "cost",
                    "currency",
                    "success",
                    "result",
                ]
            )
            for usage in query.iterator(chunk_size=2000):
                latency = max(0, (usage.created_at - usage.started_at).total_seconds()) if usage.started_at else None
                created = usage.created_at.astimezone(zone) if zone else usage.created_at
                yield writer.writerow(
                    [
                        created.isoformat(),
                        _safe_csv_text(usage.user.username if usage.user else ""),
                        _safe_csv_text(usage.model),
                        usage.prompt_tokens,
                        usage.completion_tokens,
                        usage.total_tokens,
                        latency,
                        usage.cost,
                        _safe_csv_text(usage.cost_currency or "USD"),
                        str(usage.success).lower(),
                        usage_result(usage),
                    ]
                )

        response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="llm-usage.csv"'
        return response


class ModelStatsView(APIView):
    """Aggregate authorized raw rows; the vendor's global series has no tenant key."""

    permission_classes = [HasModelAccess]
    include_peak_user = True

    def get_usage_queryset(self, request, zone, start, end):
        """Limit statistics to the active billing scope."""

        return usage_queryset(request, zone, start, end)

    def get(self, request):
        """Return scope-local summary, per-model totals and chart buckets."""

        zone, start, end = usage_window(request.query_params)
        query = self.get_usage_queryset(request, zone, start, end)
        values = aggregate_values()
        summary = normalize(query.aggregate(**values), cost_totals(query))
        models = list(query.values("model").annotate(**values).order_by("-total_tokens"))
        model_costs = defaultdict(dict)
        for row in query.filter(cost__isnull=False).values("model", "cost_currency").annotate(amount=Sum("cost")):
            model_costs[row["model"]][row["cost_currency"] or "USD"] = float(row["amount"])
        for row in models:
            normalize(row, model_costs[row["model"]])
        data = {
            "summary": summary,
            "by_model": models,
            "series": None,
            "expected_buckets": [],
            "series_by_model": [],
            "token_peak": None,
        }
        granularity = request.query_params.get("granularity")
        if granularity:
            trunc = {"day": TruncHour, "month": TruncDate, "year": TruncMonth}.get(granularity)
            if trunc is None:
                raise serializers.ValidationError({"granularity": "Use day, month or year."})
            if start and end:
                if end.astimezone(UTC) < start.astimezone(UTC) or (end - start).days > 366:
                    raise serializers.ValidationError("Choose an ordered date range of at most 366 days.")
                bucket_start, bucket_end = start, end
                if zone:
                    bucket_start, bucket_end = (value.replace(tzinfo=None) for value in (start, end))
                expected = [
                    series_bucket_key(bucket, granularity, zone)
                    for bucket in _build_expected_buckets(granularity, bucket_start, bucket_end)
                ]
                bucket_expression = trunc("created_at", tzinfo=zone or UTC)
                rows = list(
                    query.annotate(bucket=bucket_expression)
                    .values("bucket", "model", "cost_currency")
                    .annotate(**values)
                    .order_by("bucket")
                )
                buckets = defaultdict(list)
                by_model = defaultdict(list)
                for row in rows:
                    row["bucket"] = series_bucket_key(row["bucket"], granularity, zone)
                    buckets[row["bucket"]].append(row)
                    by_model[(row["bucket"], row["model"])].append(row)
                if zone:
                    expected = sorted(set(expected).union(buckets))
                data["expected_buckets"] = expected

                def merge(rows):
                    """Merge currency partitions without losing currency identity."""

                    totals = {key: sum(row[key] or 0 for row in rows) for key in values if key != "total_cost"}
                    costs = defaultdict(float)
                    for row in rows:
                        if row["total_cost"] is not None:
                            costs[row["cost_currency"] or "USD"] += float(row["total_cost"])
                    return normalize(totals, dict(costs))

                data["series"] = {
                    "granularity": granularity,
                    "items": [{"bucket": bucket, **merge(buckets[bucket])} for bucket in expected],
                }
                if zone:
                    data["series"]["timezone"] = zone.key
                timings = performance_series(query, bucket_expression, granularity, zone)
                data["series_by_model"] = [
                    {"bucket": bucket, "model": model, **merge(rows), **timings.get((bucket, model), {})}
                    for (bucket, model), rows in by_model.items()
                ]
                data["token_peak"] = token_peak(
                    query,
                    data["series"]["items"],
                    data["series_by_model"],
                    granularity,
                    zone,
                    include_user=self.include_peak_user,
                )
                if request.query_params.get("include_performance_summary") == "1":
                    data["performance_by_model"] = model_performance_p50(query, [row["model"] for row in models])
        return Response(data)


class PlatformModelStatsView(ModelStatsView):
    """Aggregate platform and tenant usage without identifying individual users."""

    permission_classes = [HasPlatformSuperAdmin]
    include_peak_user = False

    def get_usage_queryset(self, request, zone, start, end):
        """Include only attributed usage and reject filters that can identify users."""

        if is_delegated_request():
            raise PermissionDenied("Platform model statistics are unavailable during tenant delegation.")
        params = request.query_params
        if "user_id" in params or "search" in params:
            raise serializers.ValidationError("Platform model statistics do not support user filters.")
        query = LLMUsage.objects.filter(ownership__isnull=False)
        return filter_usage(query, params, zone, start, end)


class UsageModelsView(APIView):
    """List recorded model names, including models no longer configured."""

    permission_classes = [HasModelAccess]

    def get(self, request):
        """Keep filter choices independent of pagination and other filters."""

        names = scoped_usage(request).exclude(model="").values_list("model", flat=True).order_by("model").distinct()
        return Response(list(names))


class ModelUsersView(APIView):
    """List only actors with usage in the selected billing scope."""

    permission_classes = [HasModelAccess]

    def get(self, request):
        """Keep user-filter discovery from revealing other tenants."""

        query = usage_queryset(request, *usage_window(request.query_params))
        rows = (
            query.exclude(user_id=None)
            .values("user_id", "user__username")
            .order_by("user__username", "user_id")
            .distinct()
        )
        return Response([{"id": row["user_id"], "username": row["user__username"]} for row in rows])
