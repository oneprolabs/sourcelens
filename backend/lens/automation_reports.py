"""Publish and authorize scheduled assistant artifacts."""

import re
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import bleach
import markdown
from accounts.access import get_user_membership
from accounts.models import TenantGroup
from accounts.principals import ApiKeyPrincipal
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.html import escape, strip_tags

from .automation import project_execution
from .models import Assistant, AutomationExecution, AutomationReport, AutomationTask, Run

REPORT_TAGS = [
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "p",
    "blockquote",
    "ul",
    "ol",
    "li",
    "pre",
    "code",
    "strong",
    "em",
    "hr",
    "br",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
]
REPORT_CSP = "default-src 'none'; sandbox; base-uri 'none'; form-action 'none'"


def safe_markdown(content):
    """Disable embedded HTML, links and images in a downloadable Markdown file."""

    return re.sub(r"[<>\[\]]", lambda match: f"&#{ord(match[0])};", content)


def report_html(title, content):
    """Render a standalone document with inert formatting only."""

    body = bleach.clean(
        markdown.markdown(content, extensions=["tables", "fenced_code"]),
        tags=REPORT_TAGS,
        attributes={},
        protocols=[],
        strip=True,
    )
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{REPORT_CSP}">'
        f"<title>{escape(title)}</title></head><body>{body}</body></html>"
    )


def visible_reports(user):
    """Require active tenant membership and both the frozen and live audience."""

    if isinstance(user, ApiKeyPrincipal) or not user.is_authenticated or not user.is_active:
        return AutomationReport.objects.none(), None
    membership = get_user_membership(user)
    if not membership or membership.status != "active" or membership.tenant.status != "active":
        return AutomationReport.objects.none(), None
    tenant = membership.tenant
    reports = AutomationReport.objects.filter(execution__task__tenant=tenant)
    if membership.role != "tenant_admin":
        groups = TenantGroup.objects.filter(tenant=tenant, auth_group__user=user)
        assistants = Assistant.objects.visible_to(user).filter(
            tenant=tenant,
            is_enabled=True,
            status=Assistant.Status.ACTIVE,
            is_system=False,
        )
        reports = reports.filter(
            Q(audience=AutomationTask.Audience.GROUP, groups__in=groups)
            | Q(audience=AutomationTask.Audience.ASSISTANT, assistant__in=assistants),
            Q(execution__task__audience=AutomationTask.Audience.GROUP, execution__task__groups__in=groups)
            | Q(execution__task__audience=AutomationTask.Audience.ASSISTANT, execution__task__assistant__in=assistants),
        ).distinct()
    return reports, tenant


def month_bounds(month, zone):
    """Convert a local calendar month into half-open database timestamp bounds."""

    start = date.fromisoformat(f"{month}-01")
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    tz = ZoneInfo(zone)
    return datetime.combine(start, time.min, tz), datetime.combine(end, time.min, tz)


@transaction.atomic
def finalize_execution(execution_id):
    """Finalize once and freeze published scope and delivery targets together."""

    from .automation_notifications import create_deliveries

    row = AutomationExecution.objects.filter(pk=execution_id).values("task_id").first()
    if row is None:
        return False
    task = AutomationTask.objects.select_for_update(of=("self",)).select_related("tenant").get(pk=row["task_id"])
    execution = (
        AutomationExecution.objects.select_for_update(of=("self",))
        .select_related("run__output_message", "run__session__assistant")
        .get(pk=execution_id, task=task)
    )
    if execution.finished_at:
        return False
    status, reason = project_execution(execution)
    if status in (AutomationExecution.Status.PENDING, AutomationExecution.Status.RUNNING):
        return False
    run = execution.run
    trusted = (
        task.tenant.status == "active"
        and run
        and run.source == Run.Source.AUTOMATION
        and run.tenant_id == task.tenant_id
        and run.session.tenant_id == task.tenant_id
        and task.assistant_id == run.session.assistant_id
        and run.session.assistant.tenant_id == task.tenant_id
    )
    if not trusted:
        status, reason = AutomationExecution.Status.FAILED, "AUTOMATION_SCOPE_CHANGED"
    content = run.output_message.content.strip() if run and run.output_message_id else ""
    if status == AutomationExecution.Status.COMPLETED and not content:
        status, reason = AutomationExecution.Status.FAILED, "AUTOMATION_NO_OUTPUT"
    execution.status = status
    execution.reason = reason
    execution.finished_at = (run and run.finished_at) or timezone.now()
    execution.save(update_fields=["status", "reason", "finished_at", "updated_at"])
    if execution.kind != AutomationExecution.Kind.SCHEDULED or not trusted:
        return True
    report = None
    if status == AutomationExecution.Status.COMPLETED:
        report = AutomationReport.objects.create(
            execution=execution,
            assistant=run.session.assistant,
            title=task.name,
            audience=task.audience,
            summary=strip_tags(content.split("\n\n", 1)[0])[:600],
            markdown=safe_markdown(content),
        )
        if task.audience == AutomationTask.Audience.GROUP:
            report.groups.set(task.groups.filter(tenant=task.tenant))
    create_deliveries(task, execution)
    return True


def reconcile_reports():
    """Read terminal Runs from the database, including after a worker restart."""

    ids = AutomationExecution.objects.filter(
        finished_at__isnull=True,
        run__status__in=[Run.Status.DONE, Run.Status.FAILED, Run.Status.CANCELLED, Run.Status.AWAITING_USER_INPUT],
    ).values_list("pk", flat=True)[:100]
    return sum(finalize_execution(pk) for pk in list(ids))
