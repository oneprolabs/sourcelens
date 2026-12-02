"""Platform overview and audit log endpoints."""

import csv
from uuid import UUID

from django.db.models import Q
from django.http import StreamingHttpResponse
from rest_framework.exceptions import ValidationError
from rest_framework.renderers import BaseRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import AuditLog
from accounts.permissions import HasPlatformSuperAdmin
from accounts.services.platform_overview import platform_overview
from core.settings.renders import CustomJSONRenderer


def _int_param(request, key, default):
    """Parse one integer query parameter."""
    try:
        return int(request.query_params.get(key, default))
    except (TypeError, ValueError):
        return default


def _audit_payload(record):
    """Serialize one audit record without secret-bearing metadata."""
    return {
        "uuid": str(record.uuid),
        "created_at": record.created_at.isoformat(),
        "action": record.action,
        "result": record.result,
        "actor": (record.actor_user.username if record.actor_user_id else record.actor_type),
        "actor_type": record.actor_type,
        "tenant": (
            {
                "uuid": str(record.tenant.uuid),
                "name": record.tenant.name,
                "slug": record.tenant.slug,
            }
            if record.tenant_id
            else None
        ),
        "resource_type": record.resource_type,
        "resource_id": record.resource_id,
        "delegation_id": (str(record.delegation_id) if record.delegation_id else None),
        "ip_address": record.ip_address,
        "request_id": record.request_id,
        "metadata": record.metadata,
    }


class PlatformOverviewView(APIView):
    """Return platform-wide aggregate counters."""

    permission_classes = [HasPlatformSuperAdmin]

    def get(self, request):
        """Return tenant, member, resource, run, and node counters."""
        data = platform_overview()
        data["recent_audit"] = [
            _audit_payload(record)
            for record in AuditLog.objects.select_related("tenant", "actor_user", "delegation").order_by("-created_at")[
                :5
            ]
        ]
        return Response(data)


def _audit_queryset(request):
    """Apply the same filters and ordering to the list and export."""
    queryset = AuditLog.objects.select_related("tenant", "actor_user", "delegation").order_by("-created_at", "-uuid")
    tenant_uuid = str(request.query_params.get("tenant") or "").strip()
    if tenant_uuid:
        try:
            tenant_id = UUID(tenant_uuid)
        except ValueError as exc:
            raise ValidationError({"detail": "Invalid tenant UUID."}) from exc
        queryset = queryset.filter(tenant__uuid=tenant_id)
    result = str(request.query_params.get("result") or "").strip()
    if result in AuditLog.Result.values:
        queryset = queryset.filter(result=result)
    action = str(request.query_params.get("action") or "").strip()
    if action:
        queryset = queryset.filter(action__startswith=action)
    search = str(request.query_params.get("search") or "").strip()
    if search:
        queryset = queryset.filter(
            Q(action__icontains=search)
            | Q(actor_user__username__icontains=search)
            | Q(actor_user__isnull=True, actor_type__icontains=search)
            | Q(resource_type__icontains=search)
            | Q(resource_id__icontains=search)
        )
    return queryset


class PlatformAuditListView(APIView):
    """List platform and tenant audit records."""

    permission_classes = [HasPlatformSuperAdmin]

    def get(self, request):
        """Return a filtered page of audit records."""
        queryset = _audit_queryset(request)
        page = max(_int_param(request, "page", 1), 1)
        page_size = min(max(_int_param(request, "page_size", 20), 1), 100)
        total = queryset.count()
        start = (page - 1) * page_size
        end = start + page_size
        return Response(
            {
                "count": total,
                "page": page,
                "page_size": page_size,
                "results": [_audit_payload(record) for record in queryset[start:end]],
            }
        )


class _CsvBuffer:
    """Return CSV rows directly to the streaming response."""

    def write(self, value):
        """Return the rendered row."""
        return value


def _csv_text(value):
    """Prevent spreadsheet applications from interpreting cells as formulas."""
    text = str(value or "")
    leading_whitespace = text[: len(text) - len(text.lstrip())]
    if text.lstrip().startswith(("=", "+", "-", "@")) or any(char in leading_whitespace for char in "\t\r\n"):
        return "'" + text
    return text


class _AuditCsvRenderer(BaseRenderer):
    """Declare the media type served by the streamed download."""

    media_type = "text/csv"
    format = "csv"


class PlatformAuditExportView(APIView):
    """Export all filtered audit rows under the same platform permission."""

    permission_classes = [HasPlatformSuperAdmin]
    renderer_classes = [*APIView.renderer_classes, _AuditCsvRenderer]

    def perform_content_negotiation(self, request, force=False):
        """Keep DRF responses in JSON when the client requests a CSV download."""
        renderer, media_type = super().perform_content_negotiation(request, force)
        if isinstance(renderer, _AuditCsvRenderer):
            return CustomJSONRenderer(), CustomJSONRenderer.media_type
        return renderer, media_type

    def get(self, request):
        """Stream the fields already shown in the audit list."""
        queryset = _audit_queryset(request)
        writer = csv.writer(_CsvBuffer())

        def rows():
            """Stream the ordered collection without exporting metadata."""
            yield "\ufeff" + writer.writerow(["time", "action", "tenant", "actor", "result", "resource", "ip"])
            for record in queryset.iterator(chunk_size=2000):
                yield writer.writerow(
                    [
                        record.created_at.isoformat(),
                        _csv_text(record.action),
                        _csv_text(record.tenant.name if record.tenant_id else ""),
                        _csv_text(record.actor_user.username if record.actor_user_id else record.actor_type),
                        _csv_text(record.result),
                        _csv_text(f"{record.resource_type} {record.resource_id}".strip()),
                        _csv_text(record.ip_address),
                    ]
                )

        response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="platform-audit.csv"'
        return response
