"""Tenant dashboard summaries and configuration progress."""

from datetime import timedelta
from datetime import timezone as datetime_timezone

from django.db.models import Case, CharField, Count, Exists, F, Min, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import TruncDate
from django.utils import timezone

from accounts.models import TenantMembership
from lens.model_scope import model_queryset
from lens.models import Assistant, AssistantDataSourceBinding, Connection, DataSource, Run, ScheduledTask, SharedQA
from lens.plugins.public_connections import ANONYMOUS_CONNECTION_FILTER
from lens.plugins.registry import RETIRED_PLUGIN_KEYS
from lens.public_share import scope_shares_for_moderation


def tenant_overview(tenant):
    """Aggregate only explicitly owned resources without credentials or conversation text."""

    now = timezone.now()
    cutoff = now - timedelta(days=7)
    midnight = now.astimezone(datetime_timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    first_start = midnight - timedelta(days=6)
    questions = Run.objects.filter(tenant=tenant, source=Run.Source.USER, created_at__lte=now)
    current = questions.filter(created_at__gte=cutoff).count()
    previous = questions.filter(created_at__gte=cutoff - timedelta(days=7), created_at__lt=cutoff).count()
    daily = {
        row["day"]: row["count"]
        for row in questions.filter(created_at__gte=first_start)
        .annotate(day=TruncDate("created_at", tzinfo=datetime_timezone.utc))
        .values("day")
        .annotate(count=Count("pk"))
    }
    assistants = Assistant.objects.filter(tenant=tenant, is_system=False)
    active_assistants = assistants.filter(status=Assistant.Status.ACTIVE, is_enabled=True)
    sources = DataSource.objects.filter(tenant=tenant)
    connections = (
        Connection.objects.filter(tenant=tenant)
        .exclude(ANONYMOUS_CONNECTION_FILTER)
        .exclude(plugin_key__in=RETIRED_PLUGIN_KEYS)
    )
    sync_status = ScheduledTask.objects.filter(
        task_type="source_sync", target_type="datasource", target_id=OuterRef("uuid")
    ).order_by("-updated_at", "-uuid")
    source_states = sources.annotate(sync_status=Subquery(sync_status.values("last_status")[:1]))
    health = {"synced": 0, "running": 0, "failed": 0, "waiting": 0, "disabled": 0}
    source_states = source_states.annotate(
        health_state=Case(
            When(status="disabled", then=Value("disabled")),
            When(sync_status="running", then=Value("running")),
            When(Q(sync_status="failed") | ~Q(last_error=""), then=Value("failed")),
            When(last_synced_at__isnull=False, then=Value("synced")),
            default=Value("waiting"),
            output_field=CharField(),
        )
    )
    credential_error = Q(last_error="LENS_SOURCE_CREDENTIAL_INVALID") | Q(
        last_error__startswith="LENS_SOURCE_CREDENTIAL_INVALID:"
    )
    credential_failure_count = 0
    sync_failure_name = ""
    for row in source_states.order_by().values("health_state").annotate(
        count=Count("pk"),
        credential_count=Count("pk", filter=credential_error),
        other_name=Min("name", filter=~credential_error),
    ):
        health[row["health_state"]] = row["count"]
        if row["health_state"] == "failed":
            credential_failure_count = row["credential_count"]
            if row["count"] - credential_failure_count == 1:
                sync_failure_name = row["other_name"] or ""
    models = model_queryset(tenant).filter(is_active=True, model_type="llm")
    members = TenantMembership.objects.filter(tenant=tenant)
    knowledge_required = active_assistants.filter(capability__in=["knowledge_qa", "code_analysis"]).exists()
    model_configured = models.exists()
    source_configured = sources.filter(status="active").exists()
    model_bound_assistants = active_assistants.filter(agent_model_ref__in=models.values("uuid"))
    bound_sources = AssistantDataSourceBinding.objects.filter(
        assistant_id=OuterRef("pk"), datasource__tenant=tenant, datasource__status="active"
    )
    missing_knowledge = (
        active_assistants.filter(capability__in=["knowledge_qa", "code_analysis"])
        .exclude(Exists(bound_sources))
        .exists()
    )
    assistants_needing_attention = active_assistants.filter(
        ~Q(agent_model_ref__in=models.values("uuid"))
        | Q(agent_model_ref__isnull=True)
        | Q(lensnode__status__in=["offline", "unresponsive"])
        | Q(lensnode__token_revoked=True)
    )
    assistant_attention = assistants_needing_attention.count()
    assistant_configured = model_bound_assistants.exists() and not missing_knowledge and not assistant_attention
    summary_assistants = assistants.exclude(status=Assistant.Status.ARCHIVED).order_by("name", "uuid")
    assistant_ids = list(summary_assistants.values_list("pk", flat=True)[:5])
    assistant_rows = list(
        summary_assistants.filter(pk__in=assistant_ids)
        .annotate(
            needs_attention=Exists(assistants_needing_attention.filter(pk=OuterRef("pk"))),
            datasource_count=Count(
                "datasource_bindings__datasource",
                filter=Q(datasource_bindings__datasource__tenant=tenant),
                distinct=True,
            ),
            skill_count=Count(
                "skill_bindings",
                filter=Q(skill_bindings__enabled=True)
                & (Q(skill_bindings__skill__tenant=tenant) | Q(skill_bindings__skill__tenant__isnull=True)),
                distinct=True,
            ),
            mcp_count=Count(
                "mcp_bindings",
                filter=Q(mcp_bindings__enabled=True)
                & (Q(mcp_bindings__mcp__tenant=tenant) | Q(mcp_bindings__mcp__tenant__isnull=True)),
                distinct=True,
            ),
        )
        .values(
            "uuid",
            "name",
            "is_enabled",
            "needs_attention",
            "agent_model_ref",
            "datasource_count",
            "skill_count",
            "mcp_count",
        )
    )
    model_names = dict(
        model_queryset(tenant)
        .filter(uuid__in=[row["agent_model_ref"] for row in assistant_rows if row["agent_model_ref"]])
        .values_list("uuid", "config__model")
    )
    for row in assistant_rows:
        row["model_name"] = model_names.get(row.pop("agent_model_ref")) or ""
    events = []
    for queryset, kind in ((assistants, "assistant_created"), (sources, "datasource_created")):
        events.extend(
            {"kind": kind, "name": row["name"], "at": row["created_at"]}
            for row in queryset.filter(created_at__lte=now).order_by("-created_at").values("name", "created_at")[:8]
        )
    events.extend(
        {"kind": "datasource_synced", "name": row["name"], "at": row["last_synced_at"]}
        for row in sources.filter(last_synced_at__lte=now)
        .order_by("-last_synced_at")
        .values("name", "last_synced_at")[:8]
    )
    events.extend(
        {"kind": "member_joined", "name": "", "at": joined_at}
        for joined_at in members.filter(joined_at__lte=now)
        .order_by("-joined_at")
        .values_list("joined_at", flat=True)[:8]
    )
    return {
        "tenant": {"uuid": str(tenant.uuid), "name": tenant.name, "status": tenant.status},
        "generated_at": now.isoformat(),
        "timezone": "UTC",
        "member_count": members.count(),
        "assistant_count": assistants.exclude(status=Assistant.Status.ARCHIVED).count(),
        "datasource_count": sources.count(),
        "run_count_7d": current,
        "run_count_previous_7d": previous,
        "run_change_percent": round((current - previous) * 100 / previous, 1) if previous else None,
        "question_series_7d": [
            {
                "date": (first_start.date() + timedelta(days=offset)).isoformat(),
                "count": daily.get(first_start.date() + timedelta(days=offset), 0),
            }
            for offset in range(7)
        ],
        "datasource_health": health,
        "attention": {
            "failed_datasource_count": health["failed"],
            "datasource_credential_failure_count": credential_failure_count,
            "datasource_sync_failure_name": sync_failure_name,
            "assistant_attention_count": assistant_attention,
            "pending_share_count": scope_shares_for_moderation(SharedQA.objects.all(), tenant)
            .filter(status=SharedQA.Status.PUBLISHED, is_listed=False)
            .count(),
        },
        "recent_activity": [
            {**row, "at": row["at"].isoformat()} for row in sorted(events, key=lambda row: row["at"], reverse=True)[:8]
        ],
        "setup": {
            "group_count": tenant.groups.count(),
            "model_configured": model_configured,
            "model_count": models.count(),
            "knowledge_required": knowledge_required,
            "datasource_configured": source_configured,
            "assistant_configured": assistant_configured,
            "complete": model_configured and assistant_configured and not missing_knowledge and not assistant_attention,
            "models": list(
                models.order_by("-is_default", "created_at", "uuid")
                .values("uuid", "provider", "is_default", name=F("config__model"))[:5]
            ),
            "datasources": list(source_states.order_by("name", "uuid").values("uuid", "name", "health_state")[:5]),
            "connection_count": connections.count(),
            "connections": list(
                connections.order_by("name", "uuid").values("uuid", "name", "plugin_key", "status")[:5]
            ),
            "assistants": assistant_rows,
        },
    }
