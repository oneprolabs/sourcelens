"""Managed alert rules/history and permission-scoped personal subscriptions."""

from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone
from djangorestframework_camel_case.parser import CamelCaseJSONParser
from rest_framework import permissions, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from core.paginations import APIPagination
from lens.alert_serializers import (
    AdminAlertInboxReadSerializer,
    AlertEventSerializer,
    AlertRuleSerializer,
    PersonalAlertSubscriptionSerializer,
)
from lens.alerts import SUBJECT_EVENTS, personal_subscription_allowed
from lens.models import AlertDelivery, AlertEvent, AlertEventRead, AlertRule, AlertSubscription
from lens.node_access import nodes_available_to_tenant
from lens.notification_scope import HasNotificationAccess, channel_queryset, notification_audit, notification_tenant

from .base import BaseAuthenticatedViewSet


class AlertPagination(APIPagination):
    """Bound collection sizes for rules, occurrences and personal subscriptions."""

    max_page_size = 100


class AlertRuleViewSet(BaseAuthenticatedViewSet):
    """Manage shared rules and their independently configured destinations."""

    permission_classes = [HasNotificationAccess]
    required_feature = "admin_console"
    queryset = (
        AlertRule.objects.select_related("created_by")
        .prefetch_related("assistants", "datasources", "lensnodes", "subscriptions__users", "subscriptions__groups")
        .order_by("-created_at")
    )
    serializer_class = AlertRuleSerializer
    pagination_class = AlertPagination

    def get_queryset(self):
        """Rules belong to exactly one platform or tenant notification scope."""

        queryset = super().get_queryset().filter(tenant=notification_tenant(self.request))
        if self.action == "list":
            search = self.request.query_params.get("search", "").strip()
            if search:
                queryset = queryset.filter(name__icontains=search)
        return queryset

    def list(self, request, *args, **kwargs):
        """Count enabled rules with unavailable managed destinations across the scope."""

        response = super().list(request, *args, **kwargs)
        tenant = notification_tenant(request)
        scoped_rules = AlertRule.objects.filter(tenant=tenant)
        available = channel_queryset(tenant).filter(
            uuid=OuterRef("channel_uuid"),
            is_active=True,
            channel_type__in=["email", "webhook", "feishu", "wecom", "dingtalk"],
        )
        unavailable = (
            AlertSubscription.objects.filter(rule_id=OuterRef("pk"), enabled=True, personal=False)
            .annotate(channel_available=Exists(available))
            .filter(channel_available=False)
        )
        response.data["rule_count"] = scoped_rules.count()
        response.data["unavailable_rule_count"] = scoped_rules.filter(enabled=True).filter(Exists(unavailable)).count()
        return response

    def finalize_response(self, request, response, *args, **kwargs):
        """Audit rule mutations without retaining recipient lists or conditions."""

        response = super().finalize_response(request, response, *args, **kwargs)
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and 200 <= response.status_code < 300:
            notification_audit(
                request,
                f"notification_rule.{self.action}",
                "notification_rule",
                kwargs.get("uuid", ""),
                notification_tenant(request),
            )
        return response

    def perform_create(self, serializer):
        """Record the managing operator."""

        serializer.save(created_by=self.request.user, tenant=notification_tenant(self.request))

    @action(detail=False, methods=["get"])
    def catalog(self, request):
        """Publish supported event combinations without a separate client registry."""

        return Response({key: sorted(values) for key, values in SUBJECT_EVENTS.items()})

    @action(detail=False, methods=["get"])
    def scopes(self, request):
        """Return tenant-owned resources and recipients for the subscription editor."""

        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group

        from accounts.access import get_group_display_name
        from lens.models import Assistant, DataSource, LensNode

        tenant = notification_tenant(request)
        users = (
            get_user_model().objects.filter(membership__tenant=tenant, membership__status="active", is_active=True)
            if tenant
            else get_user_model().objects.none()
        )
        groups = Group.objects.filter(tenant_group__tenant=tenant) if tenant else Group.objects.none()
        return Response(
            {
                "assistants": list(Assistant.objects.filter(tenant=tenant).values("uuid", "name")),
                "datasources": list(DataSource.objects.filter(tenant=tenant).values("uuid", "name")),
                "lensnodes": list(
                    nodes_available_to_tenant(
                        tenant.pk if tenant else None,
                        LensNode.objects.filter(
                            enrollment_status__in=LensNode.approved_statuses(), token_revoked=False
                        ),
                    ).values("uuid", "name")
                ),
                "users": list(users.values("id", "username", "email")),
                "groups": [{"id": group.pk, "name": get_group_display_name(group)} for group in groups],
            }
        )

    @action(detail=False, methods=["get"])
    def channels(self, request):
        """Expose paginated channel choices without staff-only configuration secrets."""

        channels = (
            channel_queryset(notification_tenant(request))
            .filter(is_active=True, channel_type__in=["email", "webhook", "feishu", "wecom", "dingtalk"])
            .order_by("created_at", "uuid")
        )
        page = self.paginate_queryset(channels)
        return self.get_paginated_response(
            [
                {
                    "uuid": str(channel.uuid),
                    "name": channel.name,
                    "channel_type": channel.channel_type,
                    "is_active": True,
                }
                for channel in page
            ]
        )


class AlertEventViewSet(viewsets.ReadOnlyModelViewSet):
    """Inspect occurrences and per-destination provider outcomes."""

    permission_classes = [HasNotificationAccess]
    required_feature = "admin_console"
    queryset = AlertEvent.objects.select_related("rule", "run").prefetch_related("deliveries__diagnosis")
    serializer_class = AlertEventSerializer
    pagination_class = AlertPagination
    lookup_field = "uuid"

    def _filtered_queryset(self, *, include_status=True):
        """Apply scope and filters shared by the list and its status totals."""
        queryset = super().get_queryset().filter(tenant=notification_tenant(self.request))
        for name, field in (
            ("event_type", "event_type"),
            ("rule_uuid", "rule__uuid"),
            ("run_uuid", "run__uuid"),
            ("subject", "subject"),
            ("source_uuid", "source_uuid"),
            ("assistant_uuid", "detail__assistant_uuid"),
        ):
            if self.request.query_params.get(name):
                queryset = queryset.filter(**{field: self.request.query_params[name]})
        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(detail__question__icontains=search)
                | Q(detail__user_display_name__icontains=search)
                | Q(detail__username__icontains=search)
                | Q(detail__publisher_name__icontains=search)
                | Q(detail__assistant_name__icontains=search)
                | Q(detail__title__icontains=search)
            )
        queryset = queryset.annotate(
            has_diagnosing=Exists(AlertDelivery.objects.filter(event_id=OuterRef("pk"), status="diagnosing"))
        )
        status = self.request.query_params.get("status", "") if include_status else ""
        if status == "diagnosing":
            queryset = queryset.filter(has_diagnosing=True, status__in=["pending", "dispatched"])
        elif status:
            queryset = queryset.filter(status=status)
        return queryset

    def get_queryset(self):
        """Filter occurrences within the selected notification scope."""

        return self._filtered_queryset()

    def list(self, request, *args, **kwargs):
        """Return status totals across all matching pages."""

        response = super().list(request, *args, **kwargs)
        counts = self._filtered_queryset(include_status=False).aggregate(
            total=Count("pk"),
            sent=Count("pk", filter=Q(status="sent")),
            failed=Count("pk", filter=Q(status="failed")),
            partial=Count("pk", filter=Q(status="partial")),
            diagnosing=Count("pk", filter=Q(has_diagnosing=True, status__in=["pending", "dispatched"])),
        )
        response.data["status_counts"] = counts
        return response

    @action(detail=False, methods=["get", "post"])
    def inbox(self, request):
        """Preview the five most recent events and acknowledge a displayed snapshot."""

        scope = AlertEvent.objects.filter(tenant=notification_tenant(request))
        if request.method == "POST":
            serializer = AdminAlertInboxReadSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            requested = set(serializer.validated_data["items"])
            event_ids = list(scope.filter(uuid__in=requested).values_list("pk", flat=True))
            if len(event_ids) != len(requested):
                raise serializers.ValidationError({"items": "One or more notifications are unavailable."})
            AlertEventRead.objects.bulk_create(
                [AlertEventRead(event_id=event_id, user=request.user) for event_id in event_ids],
                ignore_conflicts=True,
            )

        receipts = AlertEventRead.objects.filter(event_id=OuterRef("pk"), user=request.user)
        recent = scope.annotate(is_read=Exists(receipts)).order_by("-created_at", "-pk")[:5]
        items = []
        for event in recent:
            detail = event.detail if isinstance(event.detail, dict) else {}
            source = detail.get("datasource_name") or detail.get("assistant_name") or detail.get("topic")
            title = detail.get("title") if event.subject == "message" else None
            body = detail.get("body") if event.subject == "message" else None
            items.append(
                {
                    "uuid": str(event.uuid),
                    "event_type": event.event_type,
                    "title": title[:200] if isinstance(title, str) else "",
                    "source": source[:200] if isinstance(source, str) else "",
                    "summary": body[:240] if isinstance(body, str) else "",
                    "created_at": event.created_at,
                    "unread": not event.is_read,
                }
            )
        return Response(
            {"items": items, "unread_count": sum(item["unread"] for item in items)},
            headers={"Cache-Control": "no-store"},
        )

    @action(detail=True, methods=["post"], url_path="retry")
    @transaction.atomic
    def retry(self, request, uuid=None):
        """Retry failed destinations only; successful sends cannot be replayed."""

        event = self.get_object()
        event = AlertEvent.objects.select_for_update().get(pk=event.pk)
        count = event.deliveries.filter(status="failed").update(
            status="pending", attempts=0, next_attempt_at=timezone.now(), error_message=""
        )
        if count:
            from lens.alerts import _wake_dispatcher

            AlertEvent.objects.filter(pk=event.pk).update(status="pending")
            transaction.on_commit(_wake_dispatcher)
        notification_audit(request, "notification_event.retry", "notification_event", event.uuid, event.tenant)
        return Response({"retried": count})


class PersonalAlertSubscriptionViewSet(BaseAuthenticatedViewSet):
    """Manage only the current user's published Q&A subscriptions."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = PersonalAlertSubscriptionSerializer
    pagination_class = AlertPagination
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        """Never expose another subscriber's identity, channel or destination."""

        from accounts.access import get_user_membership

        membership = get_user_membership(self.request.user)
        if not membership or membership.status != "active" or membership.tenant.status != "active":
            return AlertSubscription.objects.none()
        return (
            AlertSubscription.objects.filter(user=self.request.user, personal=True, rule__tenant=membership.tenant)
            .select_related("rule")
            .order_by("-created_at")
        )

    @action(detail=False, methods=["get"])
    def rules(self, request):
        """List published rules visible to this user without private resource scopes."""

        candidates = AlertRule.objects.filter(
            enabled=True, subject__in=["run", "message"], personal_subscription_enabled=True
        ).prefetch_related("assistants")
        candidates = [
            rule
            for rule in candidates
            if personal_subscription_allowed(AlertSubscription(rule=rule, user=request.user, personal=True))
        ]
        page = self.paginate_queryset(candidates)
        rows = [
            {
                "uuid": str(rule.uuid),
                "name": rule.name,
                "events": rule.events,
                "evaluation_mode": rule.evaluation_mode,
                "subject": rule.subject,
                "topic": rule.topic,
            }
            for rule in page
        ]
        return self.get_paginated_response(rows)


class MessagePublicationParser(CamelCaseJSONParser):
    """Preserve BCP 47 locale keys while accepting camelCase publication fields."""

    json_underscoreize = {
        **CamelCaseJSONParser.json_underscoreize,
        "ignore_fields": tuple(CamelCaseJSONParser.json_underscoreize.get("ignore_fields") or ()) + ("translations",),
    }


class MessagePublicationViewSet(viewsets.GenericViewSet):
    """Publish immutable topic messages and inspect every publication, even unmatched ones."""

    permission_classes = [HasNotificationAccess]
    parser_classes = [MessagePublicationParser]
    required_feature = "admin_console"
    pagination_class = AlertPagination
    lookup_field = "uuid"
    http_method_names = ["get", "post", "head", "options"]

    def get_serializer_class(self):
        """Describe publication input and record output for API schema generation."""

        from lens.alert_serializers import MessagePublicationSerializer, MessageRecordSerializer

        return MessagePublicationSerializer if self.action == "create" else MessageRecordSerializer

    def get_queryset(self):
        """Return exact topic matches without exposing business alert snapshots."""

        from lens.models import AlertOutbox

        queryset = AlertOutbox.objects.filter(subject="message", tenant=notification_tenant(self.request)).order_by(
            "-created_at"
        )
        topic = self.request.query_params.get("topic")
        if topic:
            queryset = queryset.filter(payload__topic=topic)
        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(payload__title__icontains=search)
                | Q(payload__topic__icontains=search)
                | Q(payload__publisher_name__icontains=search)
            )
        return queryset

    def list(self, request):
        """Paginate immutable publication records."""

        from lens.alert_serializers import MessageRecordSerializer
        from lens.models import AlertOutbox

        page = self.paginate_queryset(self.get_queryset())
        response = self.get_paginated_response(MessageRecordSerializer(page, many=True).data)
        response.data["message_count"] = AlertOutbox.objects.filter(
            subject="message", tenant=notification_tenant(request)
        ).count()
        return response

    def retrieve(self, request, uuid=None):
        """Inspect one recorded message by its public UUID."""

        from lens.alert_serializers import MessageRecordSerializer

        return Response(MessageRecordSerializer(self.get_object()).data)

    def create(self, request):
        """Return the original record for retries and reject conflicting key reuse."""

        from lens.alert_serializers import MessagePublicationSerializer, MessageRecordSerializer
        from lens.messages import PublicationConflict, publish_message

        serializer = MessagePublicationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            publication, created = publish_message(
                **serializer.validated_data, publisher=request.user, tenant=notification_tenant(request)
            )
        except PublicationConflict as error:
            return Response({"detail": str(error)}, status=409)
        notification_audit(
            request,
            "notification_message.publish",
            "notification_message",
            publication.uuid,
            notification_tenant(request),
        )
        return Response(
            {**MessageRecordSerializer(publication).data, "deduplicated": not created}, status=201 if created else 200
        )
