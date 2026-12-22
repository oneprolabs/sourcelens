"""LensNode enrollment, token, and datasource-path viewset."""

from pathlib import PurePosixPath

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection, transaction
from django.db.models import (
    BigIntegerField,
    BooleanField,
    Case,
    Count,
    Exists,
    F,
    IntegerField,
    Max,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Coalesce, Greatest, Now
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from accounts.access import get_user_membership, get_user_tenant
from accounts.audit import record_audit
from accounts.delegation import get_active_delegation, is_delegated_request
from accounts.models import Tenant, TenantMembership
from accounts.permissions import HasPlatformSuperAdmin, HasTenantAdminAccess
from accounts.views.platform import _require_platform_authority
from core.paginations import APIPagination
from lens.datasource.services import (
    DataSourceDispatchError,
    DataSourcePathError,
    check_datasource_path,
    normalize_workspace_target_path,
    test_datasource_connection,
)
from lens.lensnode_auth import issue_lensnode_token
from lens.models import (
    Assistant,
    DataSource,
    DataSourceCredential,
    DataSourceItem,
    GlobalSetting,
    LensNode,
    LensNodePolicy,
    Run,
    RunTraceEvent,
    TenantNodePolicy,
    TenantNodeSelection,
)
from lens.node_access import nodes_available_to_tenant, nodes_granted_to_tenant
from lens.node_load_history import SAMPLE_INTERVAL_SECONDS, load_history
from lens.serializers import LensNodeSerializer
from .base import BaseAdminViewSet


class NodeSelectionSerializer(serializers.Serializer):
    """Validate the complete tenant choice and its optimistic-lock version."""

    node_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=True)
    version = serializers.IntegerField(min_value=0)

    def validate_node_ids(self, value):
        """Reject duplicates rather than silently changing the submitted choice."""
        if len(value) != len(set(value)):
            raise serializers.ValidationError("Duplicate node identifiers.")
        return value


class LensNodePolicySerializer(serializers.Serializer):
    """Validate one node's explicit tenant visibility policy."""

    mode = serializers.ChoiceField(choices=LensNodePolicy.Mode.choices)
    tenant_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=True, max_length=10000)
    tenant_snapshot = serializers.ListField(child=serializers.UUIDField(), allow_empty=True, max_length=10000)
    version = serializers.IntegerField(min_value=0)

    def validate_tenant_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError("Duplicate tenant identifiers.")
        return value

    def validate_tenant_snapshot(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError("Duplicate tenant identifiers.")
        return value


class PrivateNodeInput(serializers.Serializer):
    """Validate a tenant-owned node registration."""

    name = serializers.CharField(max_length=160, trim_whitespace=True, allow_blank=False)
    protected_run_start = serializers.BooleanField(default=False)


class NodeVisibilityPagination(APIPagination):
    """Bound tenant enumeration on node visibility requests."""

    page_size = 20
    max_page_size = 100


class LensNodeViewSet(BaseAdminViewSet):
    """CRUD and enrollment actions for LensNode workers."""

    queryset = LensNode.objects.annotate(
        active_run_count=Count(
            "runs",
            filter=Q(
                runs__status__in=[
                    Run.Status.RUNNING,
                    Run.Status.STREAMING,
                ]
            ),
            distinct=True,
        ),
        queued_run_count=Count(
            "runs",
            filter=Q(runs__status=Run.Status.QUEUED),
            distinct=True,
        ),
        awaiting_resume_count=Count(
            "runs",
            filter=Q(
                runs__status__in=[
                    Run.Status.RUNNING,
                    Run.Status.STREAMING,
                ],
                runs__resume_by__gt=Now(),
            ),
            distinct=True,
        ),
        total_run_count=Count("runs", distinct=True),
        succeeded_run_count=Count(
            "runs",
            filter=Q(runs__status=Run.Status.DONE),
            distinct=True,
        ),
        failed_run_count=Count(
            "runs",
            filter=Q(runs__status=Run.Status.FAILED),
            distinct=True,
        ),
        last_run_at=Max("runs__created_at"),
    ).order_by("name")
    serializer_class = LensNodeSerializer
    permission_classes = [HasPlatformSuperAdmin]

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[HasTenantAdminAccess | HasPlatformSuperAdmin],
    )
    def available(self, request):
        """Expose shared-node choices without platform workload or credentials."""
        nodes = LensNode.objects.filter(enrollment_status__in=LensNode.approved_statuses()).order_by("name")
        platform_scope = not is_delegated_request() and HasPlatformSuperAdmin().has_permission(request, self)
        if platform_scope:
            nodes = nodes.filter(owner_tenant__isnull=True)
        tenant_uuid = request.query_params.get("tenant_uuid")
        if tenant_uuid:
            if not platform_scope:
                raise PermissionDenied("Platform authority is required.")
            try:
                tenant = Tenant.objects.filter(uuid=tenant_uuid).first()
            except (DjangoValidationError, ValueError, TypeError):
                tenant = None
            if tenant is None:
                raise NotFound()
            nodes = nodes_granted_to_tenant(tenant.pk, nodes)
        elif not platform_scope:
            if not HasTenantAdminAccess().has_permission(request, self):
                raise PermissionDenied("An active tenant administrator is required.")
            membership = get_user_membership(request.user)
            nodes = nodes_available_to_tenant(membership.tenant.pk, nodes)
        rows = list(
            nodes.values("uuid", "name", "status", "workspace_path", "pool", "token_revoked", "owner_tenant_id")
        )
        for row in rows:
            row["is_private"] = row.pop("owner_tenant_id") is not None
        return Response(rows)

    @action(detail=False, methods=["get", "post"], permission_classes=[HasTenantAdminAccess], url_path="private")
    def private_nodes(self, request):
        """List owned nodes or create a pending node with a one-time credential."""
        tenant_id = get_user_membership(request.user).tenant.pk
        if request.method == "GET":
            nodes = LensNode.objects.filter(owner_tenant_id=tenant_id).order_by("name", "uuid")
            rows = list(nodes.values("uuid", "name", "status", "enrollment_status", "token_revoked"))
            for row in rows:
                if row["enrollment_status"] == LensNode.EnrollmentStatus.PRIVATE_APPROVED:
                    row["enrollment_status"] = LensNode.EnrollmentStatus.APPROVED
            return Response(rows)
        serializer = PrivateNodeInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            tenant = Tenant.objects.select_for_update().get(pk=tenant_id)
            delegation = get_active_delegation(request.user) if is_delegated_request() else None
            if is_delegated_request():
                allowed = bool(delegation and delegation.tenant_id == tenant_id and delegation.mode == "operational")
            else:
                allowed = tenant.status == "active" and TenantMembership.objects.filter(
                    tenant=tenant, user=request.user, role="tenant_admin", status="active"
                ).exists()
            if not allowed:
                raise PermissionDenied("An active tenant administrator is required.")
            node = LensNode.objects.create(
                owner_tenant=tenant,
                name=serializer.validated_data["name"],
                enrollment_status=LensNode.EnrollmentStatus.PENDING,
                auth_token_hash="v2$" if serializer.validated_data["protected_run_start"] else "",
            )
            token = issue_lensnode_token(node)
            record_audit(
                action="tenant.node_register",
                request=request,
                tenant=tenant,
                actor=request.user,
                delegation=delegation,
                resource_type="lensnode",
                resource_id=str(node.uuid),
            )
        image = GlobalSetting.objects.filter(key="lensnode.image").values_list("value", flat=True).first()
        response = Response(
            {"uuid": node.uuid, "name": node.name, "token": token, "image": image if isinstance(image, str) else ""},
            status=status.HTTP_201_CREATED,
        )
        response["Cache-Control"] = "no-store"
        return response

    @action(detail=False, methods=["get", "put"], permission_classes=[HasTenantAdminAccess])
    def selection(self, request):
        """Read or replace the tenant choice without changing the platform grant."""
        membership = get_user_membership(request.user)
        tenant_id = membership.tenant.pk
        if request.method == "PUT":
            serializer = NodeSelectionSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            with transaction.atomic():
                tenant = Tenant.objects.select_for_update().get(pk=tenant_id)
                if is_delegated_request():
                    delegation = get_active_delegation(request.user)
                    allowed = bool(
                        delegation and delegation.tenant_id == tenant_id and delegation.mode == "operational"
                    )
                else:
                    allowed = (
                        tenant.status == "active"
                        and TenantMembership.objects.filter(
                            tenant=tenant,
                            user=request.user,
                            role="tenant_admin",
                            status="active",
                        ).exists()
                    )
                    delegation = None
                if not allowed:
                    raise PermissionDenied("An active tenant administrator is required.")
                selection = TenantNodeSelection.objects.filter(tenant=tenant).first()
                version = selection.version if selection else 0
                if serializer.validated_data["version"] != version:
                    return Response(
                        {"detail": "SELECTION_CONFLICT"},
                        status=status.HTTP_409_CONFLICT,
                    )
                node_ids = serializer.validated_data["node_ids"]
                nodes = list(
                    nodes_granted_to_tenant(
                        tenant_id,
                        LensNode.objects.filter(
                            uuid__in=node_ids,
                            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
                        ),
                    )
                )
                if len(nodes) != len(node_ids):
                    return Response(
                        {"node_ids": "NODES_UNAVAILABLE"},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if selection is None:
                    selection = TenantNodeSelection.objects.create(tenant=tenant)
                else:
                    selection.version += 1
                    selection.save(update_fields=["version"])
                selection.nodes.set(nodes)
                record_audit(
                    action="tenant.node_selection",
                    request=request,
                    tenant=tenant,
                    actor=request.user,
                    delegation=delegation,
                    resource_type="tenant",
                    resource_id=str(tenant.uuid),
                )
        selection = TenantNodeSelection.objects.filter(tenant_id=tenant_id).first()
        selected = set(selection.nodes.values_list("pk", flat=True)) if selection else None
        nodes = nodes_granted_to_tenant(
            tenant_id,
            LensNode.objects.filter(enrollment_status=LensNode.EnrollmentStatus.APPROVED),
        ).order_by("name")
        rows = [
            {**node, "selected": selected is None or node["id"] in selected}
            for node in nodes.values("id", "uuid", "name", "status", "token_revoked")
        ]
        for row in rows:
            row.pop("id")
        return Response({"version": selection.version if selection else 0, "nodes": rows})

    @action(detail=True, methods=["get"], permission_classes=[HasPlatformSuperAdmin])
    def visibility(self, request, uuid=None):
        """Return the platform grant for each tenant without exposing selections."""
        if is_delegated_request():
            raise PermissionDenied("Platform authority is required.")
        node = self.get_object()
        if not node.is_approved:
            return Response({"kind": "pending", "count": 0, "results": []})
        if node.owner_tenant_id:
            return Response(
                {
                    "kind": "private",
                    "count": 1,
                    "results": [
                        {
                            "uuid": str(node.owner_tenant.uuid),
                            "name": node.owner_tenant.name,
                            "status": node.owner_tenant.status,
                            "granted": True,
                        }
                    ],
                }
            )

        node_policy = LensNodePolicy.objects.filter(node=node).first()
        if node_policy is not None:
            listed = LensNodePolicy.tenants.through.objects.filter(
                lensnodepolicy_id=node_policy.pk,
                tenant_id=OuterRef("pk"),
            )
            tenants = Tenant.objects.annotate(
                granted=Exists(listed) if node_policy.mode == LensNodePolicy.Mode.WHITELIST else ~Exists(listed)
            ).order_by("name", "uuid")
        else:
            policy = TenantNodePolicy.objects.filter(tenant_id=OuterRef("pk"))
            grant = TenantNodePolicy.nodes.through.objects.filter(
                tenantnodepolicy__tenant_id=OuterRef("pk"),
                lensnode_id=node.pk,
            )
            tenants = Tenant.objects.annotate(granted=~Exists(policy) | Exists(grant)).order_by("name", "uuid")
        paginator = NodeVisibilityPagination()
        page = paginator.paginate_queryset(tenants, request, view=self)
        serializer = [
            {
                "uuid": str(tenant.uuid),
                "name": tenant.name,
                "status": tenant.status,
                "granted": bool(tenant.granted),
            }
            for tenant in page
        ]
        response = paginator.get_paginated_response(serializer)
        response.data["kind"] = "shared"
        response.data["policy_mode"] = node_policy.mode if node_policy else "legacy"
        return response

    @action(detail=True, methods=["get", "put"], permission_classes=[HasPlatformSuperAdmin])
    def policy(self, request, uuid=None):
        """Read or replace an explicit shared-node tenant visibility policy."""
        _require_platform_authority(request)
        node = self.get_object()
        if node.owner_tenant_id or node.enrollment_status != LensNode.EnrollmentStatus.APPROVED:
            return Response({"detail": "NODE_POLICY_UNAVAILABLE"}, status=status.HTTP_400_BAD_REQUEST)
        current = LensNodePolicy.objects.filter(node=node).first()
        if request.method == "GET":
            if current is None:
                return Response({"mode": "legacy", "version": 0, "tenant_ids": []})
            return Response(
                {
                    "mode": current.mode,
                    "version": current.version,
                    "tenant_ids": [str(item) for item in current.tenants.values_list("uuid", flat=True)],
                }
            )
        serializer = LensNodePolicySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tenant_ids = serializer.validated_data["tenant_ids"]
        tenants = list(Tenant.objects.filter(uuid__in=tenant_ids))
        if len(tenants) != len(tenant_ids):
            return Response({"tenant_ids": "TENANTS_NOT_FOUND"}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            from django.contrib.auth import get_user_model
            from accounts.models import Profile

            locked_node = LensNode.objects.select_for_update().get(pk=node.pk)
            request.user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
            Profile.objects.select_for_update().filter(user=request.user).first()
            _require_platform_authority(request)
            if locked_node.owner_tenant_id or locked_node.enrollment_status != LensNode.EnrollmentStatus.APPROVED:
                return Response({"detail": "NODE_POLICY_UNAVAILABLE"}, status=status.HTTP_400_BAD_REQUEST)
            current = LensNodePolicy.objects.select_for_update().filter(node=locked_node).first()
            current_version = current.version if current is not None else 0
            if serializer.validated_data["version"] != current_version:
                return Response({"detail": "POLICY_CONFLICT"}, status=status.HTTP_409_CONFLICT)
            if set(Tenant.objects.values_list("uuid", flat=True)) != set(serializer.validated_data["tenant_snapshot"]):
                return Response({"detail": "POLICY_CONFLICT"}, status=status.HTTP_409_CONFLICT)
            if current is None:
                current = LensNodePolicy.objects.create(node=locked_node, mode=serializer.validated_data["mode"])
            else:
                current.mode = serializer.validated_data["mode"]
                current.version += 1
                current.save(update_fields=["mode", "version"])
            current.tenants.set(tenants)
            record_audit(
                action="node.policy",
                request=request,
                actor=request.user,
                resource_type="lensnode",
                resource_id=str(locked_node.uuid),
            )
        return Response(
            {
                "mode": current.mode,
                "version": current.version,
                "tenant_ids": [str(item) for item in current.tenants.values_list("uuid", flat=True)],
            }
        )

    @action(detail=True, methods=["get"], permission_classes=[HasPlatformSuperAdmin])
    def usage(self, request, uuid=None):
        """Return tenant-level assistant and run counts for an approved node."""
        if is_delegated_request():
            raise PermissionDenied("Platform authority is required.")
        node = self.get_object()
        if not node.is_approved:
            return Response({"kind": "pending", "count": 0, "results": []})

        assistants = (
            Assistant.objects.filter(
                tenant_id=OuterRef("pk"), lensnode=node, status=Assistant.Status.ACTIVE
            )
            .order_by()
            .values("tenant_id")
            .annotate(total=Count("pk"))
            .values("total")
        )
        runs = (
            Run.objects.filter(
                tenant_id=OuterRef("pk"),
                session__tenant_id=F("tenant_id"),
                lensnode=node,
                status__in=[Run.Status.RUNNING, Run.Status.STREAMING, Run.Status.QUEUED],
            )
            .order_by()
            .values("tenant_id")
            .annotate(
                active=Count("pk", filter=Q(status__in=[Run.Status.RUNNING, Run.Status.STREAMING])),
                queued=Count("pk", filter=Q(status=Run.Status.QUEUED)),
            )
        )
        tenants = Tenant.objects.annotate(
            assistant_count=Coalesce(Subquery(assistants[:1]), 0, output_field=IntegerField()),
            active_run_count=Coalesce(Subquery(runs.values("active")[:1]), 0, output_field=IntegerField()),
            queued_run_count=Coalesce(Subquery(runs.values("queued")[:1]), 0, output_field=IntegerField()),
        ).filter(
            Q(assistant_count__gt=0) | Q(active_run_count__gt=0) | Q(queued_run_count__gt=0)
        )
        if node.owner_tenant_id:
            tenants = tenants.filter(pk=node.owner_tenant_id)
        paginator = NodeVisibilityPagination()
        page = paginator.paginate_queryset(tenants.order_by("name", "uuid"), request, view=self)
        response = paginator.get_paginated_response(
            [
                {
                    "uuid": str(tenant.uuid),
                    "name": tenant.name,
                    "assistant_count": tenant.assistant_count,
                    "active_run_count": tenant.active_run_count,
                    "queued_run_count": tenant.queued_run_count,
                }
                for tenant in page
            ]
        )
        response.data["kind"] = "private" if node.owner_tenant_id else "shared"
        return response

    @action(detail=True, methods=["get"], url_path="load-history", permission_classes=[HasPlatformSuperAdmin])
    def load_history(self, request, uuid=None):
        """Return observed active Run samples for the last hour."""

        if is_delegated_request():
            raise PermissionDenied("Platform authority is required.")
        node = self.get_object()
        try:
            samples = load_history(node.uuid)
        except Exception:
            return Response({"detail": "LOAD_HISTORY_UNAVAILABLE"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"interval_seconds": SAMPLE_INTERVAL_SECONDS, "samples": samples})

    def finalize_response(self, request, response, *args, **kwargs):
        """Audit successful node mutations without recording request secrets."""
        response = super().finalize_response(request, response, *args, **kwargs)
        if (
            self.action not in {"selection", "private_nodes", "policy"}
            and request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and 200 <= response.status_code < 300
        ):
            node_uuid = kwargs.get("uuid") or (response.data or {}).get("uuid", "")
            record_audit(
                action=f"node.{self.action}",
                request=request,
                actor=request.user,
                resource_type="lensnode",
                resource_id=str(node_uuid),
            )
        return response

    def get_queryset(self):
        """Fetch active storage summaries in two bounded related queries."""

        items = DataSourceItem.objects.filter(status="active").only("datasource_id", "storage_usage")
        datasources = DataSource.objects.filter(status="active").only(
            "lensnode_id", "uuid", "name", "source_type", "status", "storage_usage"
        ).prefetch_related(Prefetch("items", queryset=items, to_attr="active_storage_items"))
        queryset = super().get_queryset().select_related("owner_tenant")
        if self.action == "list":
            search = str(self.request.query_params.get("search") or "").strip()
            status_value = str(self.request.query_params.get("status") or "").strip()
            visibility = str(self.request.query_params.get("visibility") or "").strip()
            if search:
                queryset = queryset.filter(name__icontains=search)
            if status_value:
                if status_value == "shared_unhealthy":
                    queryset = queryset.filter(
                        status__in=[LensNode.Status.OFFLINE, LensNode.Status.UNRESPONSIVE],
                        owner_tenant__isnull=True,
                        enrollment_status=LensNode.EnrollmentStatus.APPROVED,
                    )
                else:
                    queryset = queryset.filter(status=status_value)
            if visibility in {"all", "partial", "none"}:
                tenant_count = Tenant.objects.count()
                legacy_tenant_count = Tenant.objects.filter(node_policy__isnull=True).count()
                grants = (
                    TenantNodePolicy.nodes.through.objects.filter(lensnode_id=OuterRef("pk"))
                    .values("lensnode_id")
                    .annotate(count=Count("tenantnodepolicy_id", distinct=True))
                    .values("count")
                )
                policy = LensNodePolicy.objects.filter(node_id=OuterRef("pk"))
                policy_tenants = LensNodePolicy.tenants.through.objects.filter(
                    lensnodepolicy__node_id=OuterRef("pk"),
                ).values("lensnodepolicy__node_id").annotate(count=Count("tenant_id")).values("count")
                queryset = queryset.annotate(
                    visibility_grants=Case(
                        When(
                            Exists(policy.filter(mode=LensNodePolicy.Mode.WHITELIST)),
                            then=Coalesce(Subquery(policy_tenants, output_field=IntegerField()), Value(0)),
                        ),
                        When(
                            Exists(policy.filter(mode=LensNodePolicy.Mode.BLACKLIST)),
                            then=Value(tenant_count)
                            - Coalesce(Subquery(policy_tenants, output_field=IntegerField()), Value(0)),
                        ),
                        default=Value(legacy_tenant_count, output_field=IntegerField())
                        + Coalesce(Subquery(grants, output_field=IntegerField()), Value(0)),
                        output_field=IntegerField(),
                    )
                )
                shared = Q(
                    owner_tenant__isnull=True,
                    enrollment_status=LensNode.EnrollmentStatus.APPROVED,
                )
                if visibility == "all":
                    queryset = queryset.filter(shared, visibility_grants=tenant_count)
                elif visibility == "partial":
                    queryset = queryset.filter(
                        shared,
                        visibility_grants__gt=0,
                        visibility_grants__lt=tenant_count,
                    )
                elif visibility == "none":
                    queryset = queryset.filter(shared, visibility_grants=0) if tenant_count else queryset.none()
            elif visibility in {"whitelist", "blacklist"}:
                policy = LensNodePolicy.objects.filter(node_id=OuterRef("pk"), mode=visibility)
                if visibility == "blacklist":
                    policy = policy.filter(tenants__isnull=False)
                queryset = queryset.filter(
                    Exists(policy),
                    owner_tenant__isnull=True,
                    enrollment_status=LensNode.EnrollmentStatus.APPROVED,
                )
            elif visibility == "private":
                queryset = queryset.filter(
                    owner_tenant__isnull=False,
                    enrollment_status=LensNode.EnrollmentStatus.PRIVATE_APPROVED,
                )
            elif visibility == "unapproved":
                queryset = queryset.exclude(enrollment_status__in=LensNode.approved_statuses())
            elif visibility:
                queryset = queryset.none()
        return queryset.prefetch_related(
            Prefetch("datasources", queryset=datasources, to_attr="active_storage_datasources")
        )

    def list(self, request, *args, **kwargs):
        """Return paginated nodes with fleet-wide health and workload."""

        response = super().list(request, *args, **kwargs)
        node_ids = [
            row.get("uuid") for row in response.data.get("results", [])
        ]
        assistant_totals = {}
        if node_ids:
            assistant_totals = {
                str(item["lensnode__uuid"]): item["total"]
                for item in Assistant.objects.filter(
                    lensnode__uuid__in=node_ids,
                    tenant__isnull=False,
                    status=Assistant.Status.ACTIVE,
                )
                .filter(
                    Q(lensnode__owner_tenant__isnull=True)
                    | Q(tenant_id=F("lensnode__owner_tenant_id"))
                )
                .values("lensnode__uuid")
                .annotate(total=Count("pk"))
            }
        token_totals = {}
        events = RunTraceEvent.objects.filter(
            run__lensnode__uuid__in=node_ids,
            event_type="model.completed",
        ).order_by().annotate(
            token_text=KeyTextTransform.from_lookup("payload__usage__total_tokens"),
        ).annotate(
            regular_token=Case(
                When(token_text__regex=r"^-?[0-9]{1,18}$", then=Value(True)),
                default=Value(False),
                output_field=BooleanField(),
            ),
        )
        unusual_events = events
        if connection.vendor == "postgresql":
            # PostgreSQL SUM(bigint) preserves totals beyond the signed 64-bit range.
            regular_totals = events.values("run__lensnode__uuid").annotate(
                tokens=Sum(
                    Greatest(
                        Case(
                            When(regular_token=True, then=Cast("token_text", BigIntegerField())),
                            default=Value(0),
                            output_field=BigIntegerField(),
                        ),
                        Value(0),
                        output_field=BigIntegerField(),
                    )
                ),
                unusual=Count("pk", filter=Q(regular_token=False)),
            )
            has_unusual = False
            for row in regular_totals:
                token_totals[str(row["run__lensnode__uuid"])] = int(row["tokens"] or 0)
                has_unusual = has_unusual or bool(row["unusual"])
            # Skip the second trace scan when every value was a regular integer.
            unusual_events = (
                events.filter(regular_token=False) if has_unusual else None
            )
        if unusual_events is not None:
            unusual_tokens = unusual_events.values_list(
                "run__lensnode__uuid", "payload__usage__total_tokens"
            )
            for node_uuid, value in unusual_tokens.iterator(chunk_size=1000):
                try:
                    tokens = max(int(value or 0), 0)
                except (TypeError, ValueError):
                    tokens = 0
                node_id = str(node_uuid)
                token_totals[node_id] = token_totals.get(node_id, 0) + tokens
        for row in response.data.get("results", []):
            row["total_tokens"] = token_totals.get(str(row["uuid"]), 0)
            row["active_assistant_count"] = (
                assistant_totals.get(str(row["uuid"]), 0)
                if row.get("enrollment_status") in LensNode.approved_statuses()
                else 0
            )
        self._add_visibility_summary(response.data)
        node_summary = LensNode.objects.aggregate(
            total=Count("pk"),
            online=Count("pk", filter=Q(status=LensNode.Status.ONLINE)),
            unresponsive=Count(
                "pk", filter=Q(status=LensNode.Status.UNRESPONSIVE)
            ),
            offline=Count("pk", filter=Q(status=LensNode.Status.OFFLINE)),
            draining=Count("pk", filter=Q(status=LensNode.Status.DRAINING)),
            shared_unhealthy=Count(
                "pk",
                filter=Q(
                    status__in=[LensNode.Status.OFFLINE, LensNode.Status.UNRESPONSIVE],
                    owner_tenant__isnull=True,
                    enrollment_status=LensNode.EnrollmentStatus.APPROVED,
                ),
            ),
        )
        shared_unhealthy_assistants = Assistant.objects.filter(
            lensnode__status__in=[LensNode.Status.OFFLINE, LensNode.Status.UNRESPONSIVE],
            lensnode__owner_tenant__isnull=True,
            lensnode__enrollment_status=LensNode.EnrollmentStatus.APPROVED,
            tenant__isnull=False,
            status=Assistant.Status.ACTIVE,
        ).aggregate(tenants=Count("tenant", distinct=True), assistants=Count("pk"))
        run_summary = Run.objects.filter(lensnode__isnull=False).aggregate(
            active_runs=Count(
                "pk",
                filter=Q(
                    status__in=[
                        Run.Status.RUNNING,
                        Run.Status.STREAMING,
                    ]
                ),
            ),
            queued_runs=Count(
                "pk",
                filter=Q(status=Run.Status.QUEUED),
            ),
            awaiting_resume=Count(
                "pk",
                filter=Q(
                    status__in=[Run.Status.RUNNING, Run.Status.STREAMING],
                    resume_by__gt=Now(),
                ),
            ),
        )
        if isinstance(response.data, dict):
            response.data["fleet_summary"] = {
                **node_summary,
                **run_summary,
                "shared_unhealthy_tenants": shared_unhealthy_assistants["tenants"],
                "shared_unhealthy_assistants": shared_unhealthy_assistants["assistants"],
            }
        return response

    def _add_visibility_summary(self, data):
        """Add real tenant-grant counts used by the platform node table."""
        rows = data.get("results", []) if isinstance(data, dict) else []
        shared_ids = [
            row["uuid"]
            for row in rows
            if not row.get("owner_tenant_id") and row.get("enrollment_status") == LensNode.EnrollmentStatus.APPROVED
        ]
        explicit = {}
        overrides = {}
        if shared_ids:
            explicit = {
                str(item["lensnode__uuid"]): item["count"]
                for item in TenantNodePolicy.nodes.through.objects.filter(
                    lensnode__uuid__in=shared_ids,
                )
                .values("lensnode__uuid")
                .annotate(count=Count("tenantnodepolicy__tenant", distinct=True))
            }
            overrides = {
                str(item.node.uuid): item
                for item in LensNodePolicy.objects.filter(node__uuid__in=shared_ids)
                .select_related("node")
                .annotate(listed_count=Count("tenants"))
            }
            restricted_tenants = Tenant.objects.filter(node_policy__isnull=False).count()
            tenant_count = Tenant.objects.count()
        else:
            restricted_tenants = 0
            tenant_count = 0
        for row in rows:
            if row.get("enrollment_status") not in LensNode.approved_statuses():
                row["visibility"] = {"kind": "pending", "tenant_count": 0}
            elif row.get("owner_tenant_id"):
                row["visibility"] = {
                    "kind": "private",
                    "tenant_name": row["owner_tenant_name"],
                    "tenant_count": 1,
                }
            else:
                override = overrides.get(str(row["uuid"]))
                if override is not None:
                    listed = override.listed_count
                    grants = listed if override.mode == LensNodePolicy.Mode.WHITELIST else tenant_count - listed
                else:
                    grants = tenant_count - restricted_tenants + explicit.get(str(row["uuid"]), 0)
                row["visibility"] = {
                    "kind": "shared",
                    "tenant_count": grants,
                }
                if override is not None:
                    row["visibility"].update(
                        {
                            "policy_mode": override.mode,
                            "listed_tenant_count": override.listed_count,
                        }
                    )

    def create(self, request, *args, **kwargs):
        """Onboard a node: create record, auto-approve, issue token once.

        Nodes are deployed remotely and connect back over WebSocket with
        the issued token, so the only meaningful input here is the name.
        The plaintext token is returned a single time for the compose file.
        """

        name = (request.data.get("name") or "").strip()
        if not name:
            return Response(
                {"detail": "Name is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        lensnode = LensNode.objects.create(
            name=name,
            enrollment_status=LensNode.EnrollmentStatus.APPROVED,
        )
        token = issue_lensnode_token(lensnode)
        data = LensNodeSerializer(lensnode).data
        data["token"] = token
        return Response(data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def approve(self, request, uuid=None):
        """Approve a pending LensNode for token-based access."""

        lensnode = self.get_object()
        lensnode.enrollment_status = (
            LensNode.EnrollmentStatus.PRIVATE_APPROVED if lensnode.owner_tenant_id else LensNode.EnrollmentStatus.APPROVED
        )
        lensnode.save(update_fields=["enrollment_status", "updated_at"])
        return Response(LensNodeSerializer(lensnode).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, uuid=None):
        """Reject a LensNode enrollment request."""

        lensnode = self.get_object()
        lensnode.enrollment_status = LensNode.EnrollmentStatus.REJECTED
        lensnode.token_revoked = True
        lensnode.save(
            update_fields=[
                "enrollment_status",
                "token_revoked",
                "updated_at",
            ]
        )
        return Response(LensNodeSerializer(lensnode).data)

    @action(detail=True, methods=["post"], url_path="issue-token")
    def issue_token(self, request, uuid=None):
        """Issue a plaintext LensNode token once."""

        lensnode = self.get_object()
        if not lensnode.is_approved:
            return Response(
                {
                    "detail": (
                        "LensNode must be approved before issuing a token."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        token = issue_lensnode_token(lensnode)
        return Response(
            {
                "lensnode_uuid": str(lensnode.uuid),
                "token": token,
                "token_issued_at": lensnode.token_issued_at,
            }
        )

    @action(detail=True, methods=["post"], url_path="revoke-token")
    def revoke_token(self, request, uuid=None):
        """Revoke the current LensNode token."""

        lensnode = self.get_object()
        lensnode.token_revoked = True
        lensnode.status = LensNode.Status.OFFLINE
        lensnode.connection_id = ""
        lensnode.save(
            update_fields=[
                "token_revoked",
                "status",
                "connection_id",
                "updated_at",
            ]
        )
        return Response(LensNodeSerializer(lensnode).data)

    @action(detail=True, methods=["post"], url_path="list-dirs")
    def list_dirs(self, request, uuid=None):
        """Ask a connected LensNode to list immediate subdirectories."""

        import time
        import uuid as uuid_mod
        from asgiref.sync import async_to_sync
        from channels.layers import get_channel_layer
        from django.core.cache import cache
        from lens.services import lensnode_group_name

        lensnode = self.get_object()
        if lensnode.status != LensNode.Status.ONLINE:
            return Response(
                {"error": "LensNode is offline"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        paths = request.data.get("paths") or []
        if not paths:
            return Response({"dirs": {}})

        request_id = uuid_mod.uuid4().hex
        channel_layer = get_channel_layer()
        if channel_layer is None:
            return Response(
                {"error": "Channel layer not configured"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        async_to_sync(channel_layer.group_send)(
            lensnode_group_name(lensnode.uuid),
            {
                "type": "lensnode_command",
                "payload": {
                    "type": "list_dirs",
                    "request_id": request_id,
                    "paths": paths,
                },
            },
        )

        cache_key = f"lens:list_dirs:{request_id}"
        for _ in range(30):
            result = cache.get(cache_key)
            if result is not None:
                cache.delete(cache_key)
                return Response({"dirs": result})
            time.sleep(0.2)

        return Response(
            {"error": "timeout"},
            status=status.HTTP_408_REQUEST_TIMEOUT,
        )

    @action(detail=True, methods=["post"], url_path="check-datasource-path")
    def check_datasource_path(self, request, uuid=None):
        """Ask a connected LensNode to inspect a datasource target path."""

        lensnode = self.get_object()
        try:
            target_path = normalize_workspace_target_path(
                request.data.get("target_path") or "",
                lensnode.workspace_path,
            )
            conflict = _datasource_target_path_conflict(
                lensnode,
                target_path,
                request.data.get("datasource_uuid") or None,
                request.data.get("source_type") or DataSource.SourceType.GIT,
            )
            if conflict is not None:
                return Response(
                    {
                        "status": "blocked",
                        "message_code": "datasource_path_in_use",
                        "message": (
                            "Another datasource already uses this target path"
                        ),
                        "datasource_uuid": str(conflict.uuid),
                        "datasource_name": conflict.name,
                    }
                )
            result = check_datasource_path(
                lensnode,
                target_path,
                request.data.get("source_type") or DataSource.SourceType.GIT,
                config=request.data.get("config") or {},
            )
        except DataSourcePathError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except DataSourceDispatchError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(result)

    @action(
        detail=True,
        methods=["post"],
        url_path="test-datasource-connection",
        permission_classes=[HasTenantAdminAccess | HasPlatformSuperAdmin],
    )
    def test_datasource_connection(self, request, uuid=None):
        """Ask a connected LensNode to test datasource connection settings."""

        if is_delegated_request() and not HasTenantAdminAccess().has_permission(request, self):
            raise PermissionDenied("An operational tenant delegation is required.")
        lensnode = self.get_object()
        tenant = get_user_tenant(request.user)
        platform_admin = HasPlatformSuperAdmin().has_permission(request, self)
        if tenant is None and not platform_admin:
            raise PermissionDenied("A tenant membership is required.")
        if tenant is not None and (
            not lensnode.is_approved
            or not nodes_available_to_tenant(tenant.pk).filter(pk=lensnode.pk).exists()
        ):
            raise NotFound()
        for field, model in [("datasource_uuid", DataSource), ("credential_uuid", DataSourceCredential)]:
            resource_uuid = request.data.get(field)
            if not resource_uuid:
                continue
            if platform_admin and get_active_delegation(request.user) is None:
                raise NotFound()
            resources = model.objects.filter(tenant=tenant)
            try:
                exists = resources.filter(uuid=resource_uuid).exists()
            except (DjangoValidationError, TypeError, ValueError):
                exists = False
            if not exists:
                raise NotFound()
        try:
            result = test_datasource_connection(
                lensnode,
                request.data.get("source_type") or DataSource.SourceType.GIT,
                config=request.data.get("config") or {},
                datasource_uuid=request.data.get("datasource_uuid") or None,
                credential_uuid=request.data.get("credential_uuid") or None,
            )
        except DataSourceDispatchError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(result)


def _datasource_target_path_conflict(
    lensnode,
    target_path,
    datasource_uuid,
    source_type,
):
    """Return another datasource using the same target path on this
    LensNode."""

    query = DataSource.objects.filter(lensnode=lensnode)
    if datasource_uuid:
        query = query.exclude(uuid=datasource_uuid)
    normalized_target = normalize_workspace_target_path(
        target_path,
        lensnode.workspace_path,
    )
    target = PurePosixPath(normalized_target)
    for datasource in query.only(
        "uuid",
        "name",
        "source_type",
        "target_path",
    ):
        if not datasource.target_path:
            continue
        try:
            existing = PurePosixPath(
                normalize_workspace_target_path(
                    datasource.target_path,
                    lensnode.workspace_path,
                )
            )
        except DataSourcePathError:
            continue
        managed_overlap = (
            source_type == DataSource.SourceType.MANAGED_WORKSPACE
            or datasource.source_type
            == DataSource.SourceType.MANAGED_WORKSPACE
        )
        if existing == target or (
            managed_overlap and _datasource_paths_overlap(existing, target)
        ):
            return datasource
    return None


def _datasource_paths_overlap(first, second):
    """Return whether either datasource path contains the other."""

    try:
        first.relative_to(second)
        return True
    except ValueError:
        pass
    try:
        second.relative_to(first)
        return True
    except ValueError:
        return False
