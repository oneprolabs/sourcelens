"""Permission-checked calendar, report details and artifact responses."""

from pathlib import PurePath
from zoneinfo import ZoneInfo

from django.http import FileResponse, HttpResponse
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.http import content_disposition_header
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from ..automation_reports import (
    REPORT_CSP,
    can_preview,
    is_testplanit_run,
    month_bounds,
    report_html,
    safe_markdown,
    visible_reports,
)
from ..models import AutomationReport, AutomationTask


def _report_files(report):
    """Exclude internal artifacts from reports created by older TestPlanIt nodes."""

    files = report.files.all()
    if is_testplanit_run(report.execution.run):
        return [file for file in files if file.filename.endswith(".html")]
    return list(files)


class AutomationReportSerializer(serializers.ModelSerializer):
    """Expose report metadata and the files available for preview or download."""

    task_uuid = serializers.UUIDField(source="execution.task.uuid", read_only=True)
    scheduled_at = serializers.DateTimeField(source="execution.reference_slot", read_only=True)
    files = serializers.SerializerMethodField()

    def get_files(self, report):
        """List original files without exposing their storage paths."""

        return [
            {"uuid": file.uuid, "filename": file.filename, "can_preview": can_preview(file)}
            for file in _report_files(report)
        ]

    class Meta:
        model = AutomationReport
        fields = ["uuid", "title", "task_uuid", "scheduled_at", "files"]


class AutomationReportViewSet(mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """All read paths derive from the same authorized queryset."""

    serializer_class = AutomationReportSerializer
    lookup_field = "uuid"
    lookup_value_regex = "[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"

    def get_queryset(self):
        """Return only reports visible at request time."""

        reports, _ = visible_reports(self.request.user)
        queryset = reports.select_related("execution__task").defer("markdown", "summary")
        if self.action in {"retrieve", "artifact"}:
            queryset = queryset.select_related("execution__run__execution").prefetch_related("files")
        return queryset

    def list(self, request):
        """Return one calendar month plus the set of visible task filters."""

        reports, tenant = visible_reports(request.user)
        zone = tenant.timezone if tenant else "UTC"
        month = request.query_params.get("month")
        if month is None:
            month = timezone.now().astimezone(ZoneInfo(zone)).strftime("%Y-%m")
        try:
            lower, upper = month_bounds(month, zone)
        except (ValueError, OverflowError):
            raise serializers.ValidationError({"month": "Use YYYY-MM."}) from None
        tasks = (
            AutomationTask.objects.filter(
                pk__in=reports.order_by().values("execution__task_id"),
            )
            .order_by("name", "uuid")
            .values("uuid", "name")
        )
        rows = (
            reports.annotate(reference_slot=Coalesce("execution__backfill_for", "execution__scheduled_at"))
            .filter(reference_slot__gte=lower, reference_slot__lt=upper)
            .select_related("execution__task")
            .defer("markdown", "summary")
            .order_by("reference_slot", "uuid")
            .values("uuid", "title", "execution__task__uuid", "reference_slot")
        )
        return Response(
            {
                "month": month,
                "time_zone": zone,
                "tasks": list(tasks),
                "reports": [
                    {
                        "uuid": row["uuid"],
                        "title": row["title"],
                        "task_uuid": row["execution__task__uuid"],
                        "scheduled_at": row["reference_slot"],
                    }
                    for row in rows
                ],
            },
            headers={"Cache-Control": "private, no-store"},
        )

    def retrieve(self, request, *args, **kwargs):
        """Prevent private report details from persisting in caches."""

        response = super().retrieve(request, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    @action(detail=True, methods=["get"])
    def artifact(self, request, uuid=None):
        """Serve the saved file as an attachment or render an inert preview."""

        report = self.get_object()
        file_format = request.query_params.get("file_format", "html")
        if file_format not in {"html", "md", "original"}:
            raise serializers.ValidationError({"file_format": "Use html, md or original."})
        files = _report_files(report)
        file_uuid = request.query_params.get("file_uuid")
        if file_uuid is not None:
            file_uuid = serializers.UUIDField().run_validation(file_uuid)
            files = [file for file in files if file.uuid == file_uuid]
        file = next((file for file in files if file_format == "original" or can_preview(file)), None)
        if file is None:
            raise NotFound()
        try:
            stream = file.file.open("rb")
        except FileNotFoundError as exc:
            raise NotFound() from exc
        if file_format == "original":
            response = FileResponse(
                stream, as_attachment=True, filename=file.filename, content_type="application/octet-stream"
            )
        else:
            with stream:
                content = stream.read().decode("utf-8", errors="replace")
            if file_format == "md" and PurePath(file.filename).suffix.lower() not in {".md", ".markdown"}:
                raise NotFound()
            body = report_html(file.filename, content, file.filename) if file_format == "html" else safe_markdown(content)
            response = HttpResponse(
                body,
                content_type="text/html; charset=utf-8" if file_format == "html" else "text/plain; charset=utf-8",
            )
            response["Content-Disposition"] = content_disposition_header(
                request.query_params.get("download") == "1", f"report-{report.uuid}.{file_format}"
            )
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = REPORT_CSP
        return response
