"""Publish and authorize scheduled assistant artifacts."""

import logging
import re
from datetime import date, datetime, time
from html.parser import HTMLParser
from pathlib import PurePath
from zoneinfo import ZoneInfo

import bleach
import markdown
from accounts.access import get_user_membership
from accounts.models import TenantGroup
from accounts.principals import ApiKeyPrincipal
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from django.utils.html import escape

from .automation import project_execution
from .models import Assistant, AutomationExecution, AutomationReport, AutomationTask, Run
from .runtime_capabilities import SNAPSHOT_KEY
from .runtime_catalog import runtime_automation_report_kind

logger = logging.getLogger(__name__)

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
PREVIEW_MAX_BYTES = 2 * 1024 * 1024
PREVIEW_EXTENSIONS = {".md", ".markdown", ".html", ".htm", ".txt", ".csv", ".json"}
SUMMARY_EXTENSIONS = PREVIEW_EXTENSIONS - {".csv", ".json"}
SUMMARY_MAX_BYTES = 64 * 1024
SUMMARY_MAX_CHARS = 600
SOURCE_COVERAGE_INCOMPLETE = "source_coverage_incomplete"


def is_testplanit_run(run):
    """Identify runs that used the protected TestPlanIt report generator."""

    snapshot = getattr(getattr(run, "execution", None), "runtime_snapshot", None) or {}
    runtime = snapshot.get(SNAPSHOT_KEY) or {}
    return (
        runtime_automation_report_kind(runtime.get("runtime_id")) == "testplanit"
        or snapshot.get("testplanit_automation_v1") is True
    )


class _ReportTextParser(HTMLParser):
    """Extract readable text while keeping visible block boundaries."""

    # A head end tag is optional. Skip its non-visible elements rather than the head itself.
    ignored = {"title", "style", "script", "template", "pre", "svg", "nav", "noscript"}
    blocks = {
        "article", "section", "div", "header", "footer", "p", "br", "hr", "blockquote", "li", "tr",
        "h1", "h2", "h3", "h4", "h5", "h6",
    }

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skipped = []

    def handle_starttag(self, tag, attrs):
        if tag in self.ignored:
            self.skipped.append(tag)
        elif not self.skipped:
            if tag in self.blocks:
                self.parts.append("\n")
            elif tag in {"td", "th"}:
                self.parts.append(" ")

    def handle_endtag(self, tag):
        if self.skipped:
            if self.skipped[-1] == tag:
                self.skipped.pop()
        elif tag in self.blocks:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skipped:
            self.parts.append(re.sub(r"\s+", " ", data))


def safe_markdown(content):
    """Disable embedded HTML, links and images in a downloadable Markdown file."""

    return re.sub(r"[<>\[\]]", lambda match: f"&#{ord(match[0])};", content)


def report_html(title, content, filename):
    """Render a static document with web links but no active content."""

    extension = PurePath(filename).suffix.lower()
    if extension in {".md", ".markdown"}:
        content = content.replace("<", "&lt;").replace(">", "&gt;")
        content = markdown.markdown(content, extensions=["tables", "fenced_code"])
    elif extension not in {".html", ".htm"}:
        content = f"<pre>{escape(content)}</pre>"
    body = bleach.clean(
        content,
        tags=[*REPORT_TAGS, "a"],
        attributes={"a": lambda tag, name, value: name == "href" and value.lower().startswith(("https://", "http://"))},
        protocols=["https", "http"],
        strip=True,
    )
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{REPORT_CSP}">'
        f"<title>{escape(title)}</title></head><body>{body}</body></html>"
    )


def can_preview(file):
    """Limit in-browser rendering to small files in supported text formats."""

    return file.byte_size <= PREVIEW_MAX_BYTES and PurePath(file.filename).suffix.lower() in PREVIEW_EXTENSIONS


def report_summary(files):
    """Excerpt the first readable artifact without exposing source or data files."""

    for file in files:
        extension = PurePath(file.filename).suffix.lower()
        if extension not in SUMMARY_EXTENSIONS:
            continue
        try:
            with file.file.open("rb") as stream:
                content = stream.read(SUMMARY_MAX_BYTES).decode("utf-8-sig", errors="replace")
        except FileNotFoundError:
            continue
        if extension not in {".html", ".htm"}:
            content = markdown.markdown(content, extensions=["fenced_code", "tables"])
        parser = _ReportTextParser()
        parser.feed(content)
        parser.close()
        lines = (" ".join(line.split()) for line in "".join(parser.parts).splitlines())
        summary = "\n".join(line for line in lines if line)
        if summary:
            if len(summary) > SUMMARY_MAX_CHARS:
                return summary[: SUMMARY_MAX_CHARS - 1].rstrip() + "…"
            return summary
    return ""


def visible_reports(user):
    """Require active tenant membership and both the frozen and live audience."""

    if isinstance(user, ApiKeyPrincipal) or not user.is_authenticated or not user.is_active:
        return AutomationReport.objects.none(), None
    membership = get_user_membership(user)
    if not membership or membership.status != "active" or membership.tenant.status != "active":
        return AutomationReport.objects.none(), None
    tenant = membership.tenant
    reports = AutomationReport.objects.filter(
        Exists(AutomationReport.files.through.objects.filter(automationreport_id=OuterRef("pk"))),
        execution__task__tenant=tenant,
    )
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


def _can_publish_partial(run, assessment):
    """Allow an otherwise usable result with source gaps as its only blocker."""

    detail = run.termination_detail
    return (
        run.status == Run.Status.DONE
        and run.outcome == Run.Outcome.PARTIAL
        and not run.error
        and detail.get("reason") == SOURCE_COVERAGE_INCOMPLETE
        and assessment.get("coverage") == "incomplete"
        and assessment.get("execution") in {"completed", "partial"}
        and assessment.get("review") in {"supported", "not_requested"}
        and not detail.get("trigger")
        and not detail.get("completion_issues")
        and all(reason == SOURCE_COVERAGE_INCOMPLETE for reason in detail.get("blocking_reasons", []))
    )


def _report_title(task, assessment):
    """Keep the coverage label visible in calendar entries and report details."""

    if assessment.get("coverage") != "incomplete":
        return task.name
    suffix = " · 部分覆盖" if task.tenant.default_language == "zh-CN" else " · Partial coverage"
    max_length = AutomationReport._meta.get_field("title").max_length
    return task.name[:max_length - len(suffix)].rstrip() + suffix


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
        .filter(pk=execution_id, task=task)
        .first()
    )
    if execution is None or execution.finished_at:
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
    scheduled = execution.kind == AutomationExecution.Kind.SCHEDULED
    assessment = run.termination_detail.get("assessment", {}) if trusted else {}
    files = []
    if (
        status == AutomationExecution.Status.COMPLETED
        or (trusted and scheduled and _can_publish_partial(run, assessment))
    ) and run.output_message_id:
        files = [
            file for file in run.output_files.filter(
                message_id=run.output_message_id,
                tenant_id=run.tenant_id,
                session_id=run.session_id,
                assistant_id=task.assistant_id,
                byte_size__gt=0,
            ).exclude(file="")
            if file.file.storage.exists(file.file.name)
        ]
    if trusted and is_testplanit_run(run):
        files = [file for file in files if file.filename.endswith(".html")]
        names = {file.filename for file in files}
        if status == AutomationExecution.Status.COMPLETED and (
            "00-testplanit-dashboard.html" not in names or len(names) < 2
        ):
            files = []
            status, reason = AutomationExecution.Status.FAILED, "AUTOMATION_NO_OUTPUT"
    if status == AutomationExecution.Status.COMPLETED and not files and not (
        run.output_message_id and run.output_message.content.strip()
    ):
        status, reason = AutomationExecution.Status.FAILED, "AUTOMATION_NO_OUTPUT"
    execution.status = status
    execution.reason = reason
    execution.finished_at = (run and run.finished_at) or timezone.now()
    execution.save(update_fields=["status", "reason", "finished_at", "updated_at"])
    if not scheduled or not trusted:
        return True
    if files:
        try:
            summary = report_summary(files)
        except Exception as exc:
            logger.warning("Could not summarize automation execution %s (%s)", execution.uuid, type(exc).__name__)
            summary = ""
        report = AutomationReport.objects.create(
            execution=execution,
            assistant=run.session.assistant,
            title=_report_title(task, assessment),
            audience=task.audience,
            summary=summary,
            markdown="",
        )
        report.files.set(files)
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
