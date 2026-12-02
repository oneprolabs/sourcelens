"""Platform-level tenant overview and delegation endpoints."""

from collections.abc import Mapping
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, OuterRef, Prefetch, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.audit import record_audit
from accounts.models import Tenant, TenantDelegation, TenantMembership
from accounts.permissions import HasPlatformSuperAdmin
from accounts.views.tenant_invitations import InvitationSendThrottle


class PlatformTenantCreateInput(serializers.Serializer):
    """Validate the initial tenant and its first administrator."""

    name = serializers.CharField(max_length=200)
    slug = serializers.SlugField(max_length=100)
    admin_email = serializers.EmailField(max_length=254)
    node_ids = serializers.ListField(child=serializers.UUIDField(), required=False)

    def to_internal_value(self, data):
        """Reject fields that cannot yet be applied to tenant onboarding."""
        if not isinstance(data, Mapping):
            raise ValidationError({"detail": "INVALID_INPUT"})
        if set(data) - set(self.fields):
            raise ValidationError({"detail": "UNSUPPORTED_FIELDS"})
        return super().to_internal_value(data)

    def validate_admin_email(self, value):
        """Canonicalize the initial administrator identity."""
        return value.strip().lower()

    def validate_node_ids(self, value):
        """Require a unique selection of node identifiers."""
        if len(value) != len(set(value)):
            raise ValidationError("DUPLICATE_NODES")
        return value


class TenantBulkItemInput(serializers.Serializer):
    """Capture the status reviewed by the platform operator."""

    uuid = serializers.UUIDField()
    status = serializers.ChoiceField(choices=Tenant.Status.choices)
    updated_at = serializers.DateTimeField()


class TenantBulkStatusInput(serializers.Serializer):
    """Validate a bounded, unambiguous tenant status operation."""

    action = serializers.ChoiceField(choices=("activate", "suspend"))
    tenants = TenantBulkItemInput(many=True, allow_empty=False, max_length=1000)

    def validate_tenants(self, value):
        """Reject duplicate identifiers."""
        ids = [item["uuid"] for item in value]
        if len(ids) != len(set(ids)):
            raise ValidationError("DUPLICATE_TENANTS")
        return value


class TenantAuditUnavailable(APIException):
    """Abort a status change when its audit record cannot be written."""

    status_code = 503
    default_detail = "TENANT_AUDIT_UNAVAILABLE"


def _require_platform_authority(request):
    """Recheck the active platform actor and reject delegated credentials."""
    from accounts.delegation import is_delegated_request
    from accounts.principals import ApiKeyPrincipal

    if (
        not request.user.is_active
        or isinstance(request.user, ApiKeyPrincipal)
        or is_delegated_request()
        or not HasPlatformSuperAdmin().has_permission(request, None)
    ):
        raise PermissionDenied("PLATFORM_AUTHORITY_REQUIRED")


def _tenant_payload(tenant):
    """Serialize one tenant for the platform overview."""
    payload = {
        "uuid": str(tenant.uuid),
        "name": tenant.name,
        "slug": tenant.slug,
        "status": tenant.status,
        "created_at": tenant.created_at.isoformat(),
        "updated_at": tenant.updated_at.isoformat(),
        "member_count": getattr(tenant, "member_count", 0),
        "assistant_count": getattr(tenant, "assistant_count", 0),
        "datasource_count": getattr(tenant, "datasource_count", 0),
        "run_count_7d": getattr(tenant, "run_count_7d", 0),
        "last_active_at": (tenant.last_active_at.isoformat() if getattr(tenant, "last_active_at", None) else None),
    }
    if hasattr(tenant, "active_admins"):
        payload["admin_emails"] = sorted(
            membership.user.email for membership in tenant.active_admins if membership.user.email
        )
    if hasattr(tenant, "shared_node_count"):
        payload["shared_node_count"] = tenant.shared_node_count
    return payload


def _tenant_count(queryset):
    """Count one related collection without joining it to other inventories."""
    counts = queryset.filter(tenant_id=OuterRef("pk")).order_by().values("tenant_id").annotate(total=Count("pk"))
    return Coalesce(Subquery(counts.values("total")), 0)


class PlatformTenantListView(APIView):
    """List tenants with aggregate usage counts."""

    permission_classes = [HasPlatformSuperAdmin]

    def get_throttles(self):
        """Rate-limit tenant creation without throttling the overview list."""
        throttles = super().get_throttles()
        return [*throttles, InvitationSendThrottle()] if self.request.method == "POST" else throttles

    def post(self, request):
        """Create a pending tenant and send its administrator an activation invitation."""
        from accounts.services.tenant_invitations import deliver_invitation, prepare_invitation

        _require_platform_authority(request)
        serializer = PlatformTenantCreateInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            _require_platform_authority(request)
            nodes = None
            if "node_ids" in data:
                from lens.models import LensNode

                all_nodes = list(
                    LensNode.objects.select_for_update().filter(
                        enrollment_status=LensNode.EnrollmentStatus.APPROVED,
                        owner_tenant__isnull=True,
                    ).order_by("pk")
                )
                selected = set(data["node_ids"])
                nodes = [node for node in all_nodes if node.uuid in selected]
                if len(nodes) != len(data["node_ids"]):
                    raise ValidationError({"node_ids": "NODES_UNAVAILABLE"})
            try:
                with transaction.atomic():
                    tenant = Tenant.objects.create(name=data["name"], slug=data["slug"], status=Tenant.Status.PENDING)
            except IntegrityError:
                raise ValidationError({"slug": "TENANT_SLUG_UNAVAILABLE"}) from None
            member, token = prepare_invitation(
                tenant, data["admin_email"], TenantMembership.Role.TENANT_ADMIN, [],
                allow_existing=False, allow_pending_tenant=True,
            )
            if nodes is not None:
                from lens.models import LensNodePolicy, TenantNodePolicy

                TenantNodePolicy.objects.create(tenant=tenant).nodes.set(nodes)
                selected_ids = {node.pk for node in nodes}
                overrides = LensNodePolicy.objects.select_for_update().filter(
                    node__enrollment_status=LensNode.EnrollmentStatus.APPROVED,
                    node__owner_tenant__isnull=True,
                )
                for override in overrides:
                    should_list = (
                        override.mode == LensNodePolicy.Mode.WHITELIST
                        and override.node_id in selected_ids
                    ) or (
                        override.mode == LensNodePolicy.Mode.BLACKLIST
                        and override.node_id not in selected_ids
                    )
                    if should_list:
                        override.tenants.add(tenant)
                        override.version += 1
                        override.save(update_fields=["version"])
            record_audit(
                action="tenant.create", request=request, tenant=tenant, actor=request.user,
                resource_type="tenant", resource_id=str(tenant.uuid),
            )
        delivered = deliver_invitation(member, token)
        return Response({"tenant": _tenant_payload(tenant), "invitation_delivered": delivered}, status=201)

    def get(self, request):
        """Return tenant summaries without member or conversation content."""
        from lens.models import Assistant, DataSource, LensNode, LensNodePolicy, Run, TenantNodePolicy

        now = timezone.now()
        cutoff = now - timedelta(days=7)
        user_runs = Run.objects.filter(source="user", created_at__lte=now)
        active_admins = TenantMembership.objects.filter(role=TenantMembership.Role.TENANT_ADMIN).filter(
            Q(status=TenantMembership.Status.ACTIVE, user__is_active=True)
            | Q(status=TenantMembership.Status.INVITED, user__is_active=False, tenant__status=Tenant.Status.PENDING)
        )
        queryset = (
            Tenant.objects.all()
            .prefetch_related(
                Prefetch(
                    "memberships",
                    queryset=active_admins.select_related("user"),
                    to_attr="active_admins",
                )
            )
            .annotate(
                member_count=_tenant_count(TenantMembership.objects.all()),
                assistant_count=_tenant_count(Assistant.objects.all()),
                datasource_count=_tenant_count(DataSource.objects.all()),
                run_count_7d=_tenant_count(user_runs.filter(created_at__gte=cutoff)),
                last_active_at=Subquery(
                    user_runs.filter(tenant_id=OuterRef("pk")).order_by("-created_at").values("created_at")[:1]
                ),
            )
            .order_by("name", "uuid")
        )
        status_value = str(request.query_params.get("status") or "").strip()
        if status_value in Tenant.Status.values:
            queryset = queryset.filter(status=status_value)
        search = str(request.query_params.get("search") or "").strip()
        if search:
            matching_admin = active_admins.filter(tenant_id=OuterRef("pk"), user__email__icontains=search)
            queryset = queryset.filter(Q(name__icontains=search) | Q(slug__icontains=search) | Exists(matching_admin))
        tenants = list(queryset)
        approved_nodes = list(LensNode.objects.filter(
            enrollment_status=LensNode.EnrollmentStatus.APPROVED, owner_tenant__isnull=True
        ).values_list("pk", flat=True))
        node_policies = list(LensNodePolicy.objects.filter(node_id__in=approved_nodes).prefetch_related("tenants"))
        overridden = {policy.node_id for policy in node_policies}
        legacy_nodes = set(approved_nodes) - overridden
        tenant_policies = {
            policy.tenant_id: {node.pk for node in policy.nodes.all()} & legacy_nodes
            for policy in TenantNodePolicy.objects.filter(tenant_id__in=[tenant.pk for tenant in tenants]).prefetch_related("nodes")
        }
        node_policy_tenants = {
            policy.node_id: {tenant.pk for tenant in policy.tenants.all()} for policy in node_policies
        }
        for tenant in tenants:
            count = len(legacy_nodes) if tenant.pk not in tenant_policies else len(tenant_policies[tenant.pk])
            for policy in node_policies:
                listed = tenant.pk in node_policy_tenants[policy.node_id]
                count += listed if policy.mode == LensNodePolicy.Mode.WHITELIST else not listed
            tenant.shared_node_count = count
        return Response({"results": [_tenant_payload(tenant) for tenant in tenants]})


class PlatformTenantBulkStatusView(APIView):
    """Suspend or restore activated tenants without bypassing onboarding."""

    permission_classes = [HasPlatformSuperAdmin]

    @transaction.atomic
    def post(self, request):
        """Apply reviewed status transitions atomically and revoke active delegations."""
        from django.contrib.auth import get_user_model

        from accounts.models import Profile

        _require_platform_authority(request)
        serializer = TenantBulkStatusInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        expected = {item["uuid"]: item for item in data["tenants"]}
        tenants = list(Tenant.objects.select_for_update().filter(uuid__in=expected).order_by("uuid"))
        user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
        Profile.objects.select_for_update().filter(user=user).first()
        request.user = user
        _require_platform_authority(request)
        if len(tenants) != len(expected) or any(
            tenant.status != expected[tenant.uuid]["status"]
            or tenant.updated_at != expected[tenant.uuid]["updated_at"]
            for tenant in tenants
        ):
            return Response({"detail": "TENANT_SELECTION_CHANGED"}, status=status.HTTP_409_CONFLICT)

        target = Tenant.Status.ACTIVE if data["action"] == "activate" else Tenant.Status.SUSPENDED
        source = Tenant.Status.SUSPENDED if target == Tenant.Status.ACTIVE else Tenant.Status.ACTIVE
        changed = 0
        for tenant in tenants:
            if tenant.status != source:
                continue
            tenant.status = target
            tenant.save(update_fields=["status", "updated_at"])
            if target == Tenant.Status.SUSPENDED:
                TenantDelegation.objects.filter(tenant=tenant, status=TenantDelegation.Status.ACTIVE).update(
                    status=TenantDelegation.Status.REVOKED, ended_at=timezone.now(), ended_by=user
                )
            if record_audit(
                action=f"tenant.{data['action']}", request=request, tenant=tenant, actor=user,
                resource_type="tenant", resource_id=str(tenant.uuid),
            ) is None:
                raise TenantAuditUnavailable()
            changed += 1
        return Response({"changed": changed, "skipped": len(tenants) - changed})


class PlatformTenantInvitationView(APIView):
    """Retry the initial administrator's invitation for a pending tenant."""

    permission_classes = [HasPlatformSuperAdmin]
    throttle_classes = [InvitationSendThrottle]

    def post(self, request, tenant_uuid):
        """Rotate the invitation without changing tenant identity or membership."""
        from accounts.services.tenant_invitations import deliver_invitation, prepare_resend

        _require_platform_authority(request)
        with transaction.atomic():
            _require_platform_authority(request)
            tenant = Tenant.objects.select_for_update().filter(uuid=tenant_uuid, status=Tenant.Status.PENDING).first()
            if tenant is None:
                return Response({"detail": "TENANT_NOT_FOUND"}, status=404)
            members = list(TenantMembership.objects.filter(
                tenant=tenant, role=TenantMembership.Role.TENANT_ADMIN, status=TenantMembership.Status.INVITED,
            ).values_list("user_id", flat=True)[:2])
            if len(members) != 1:
                raise ValidationError({"detail": "INITIAL_ADMIN_UNAVAILABLE"})
            member, token = prepare_resend(tenant, members[0], allow_pending_tenant=True)
            record_audit(
                action="tenant.invitation_resend", request=request, tenant=tenant, actor=request.user,
                resource_type="tenant", resource_id=str(tenant.uuid),
            )
        return Response({"invitation_delivered": deliver_invitation(member, token)})


class PlatformTenantDelegationView(APIView):
    """Start a time-bounded delegation into one tenant."""

    permission_classes = [HasPlatformSuperAdmin]

    @transaction.atomic
    def post(self, request, tenant_uuid):
        """Create a delegation session and return its id."""
        _require_platform_authority(request)
        tenant = Tenant.objects.select_for_update().filter(uuid=tenant_uuid).first()
        if tenant is None:
            return Response(
                {"detail": "TENANT_NOT_FOUND"},
                status=status.HTTP_404_NOT_FOUND,
            )
        if tenant.status not in (Tenant.Status.ACTIVE, Tenant.Status.PENDING):
            return Response({"detail": "TENANT_NOT_ACTIVE"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            minutes = int(request.data.get("expires_in_minutes") or 60)
        except (TypeError, ValueError):
            minutes = 60
        minutes = min(max(minutes, 5), 480)
        reason = str(request.data.get("reason") or "").strip()[:2000]
        delegation = TenantDelegation.objects.create(
            platform_user=request.user,
            tenant=tenant,
            reason=reason,
            mode=TenantDelegation.Mode.OPERATIONAL,
            expires_at=timezone.now() + timedelta(minutes=minutes),
        )
        record_audit(
            action="delegation.start",
            request=request,
            tenant=tenant,
            actor=request.user,
            delegation=delegation,
            resource_type="tenant",
            resource_id=str(tenant.uuid),
            metadata={
                "reason": reason,
                "mode": delegation.mode,
                "expires_at": delegation.expires_at.isoformat(),
            },
        )
        return Response(
            {
                "delegation_id": str(delegation.uuid),
                "tenant": _tenant_payload(tenant),
                "reason": delegation.reason,
                "expires_at": delegation.expires_at.isoformat(),
            },
            status=status.HTTP_201_CREATED,
        )


class PlatformDelegationEndView(APIView):
    """End an active delegation session."""

    permission_classes = [HasPlatformSuperAdmin]

    def post(self, request, delegation_uuid):
        """Mark the delegation ended by the current platform user."""
        delegation = TenantDelegation.objects.filter(
            uuid=delegation_uuid,
            platform_user=request.user,
            status=TenantDelegation.Status.ACTIVE,
        ).first()
        if delegation is None:
            return Response(
                {"detail": "DELEGATION_NOT_FOUND"},
                status=status.HTTP_404_NOT_FOUND,
            )
        delegation.status = TenantDelegation.Status.ENDED
        delegation.ended_at = timezone.now()
        delegation.ended_by = request.user
        delegation.save(update_fields=["status", "ended_at", "ended_by"])
        record_audit(
            action="delegation.end",
            request=request,
            tenant=delegation.tenant,
            actor=request.user,
            delegation=delegation,
            resource_type="tenant",
            resource_id=str(delegation.tenant_id),
        )
        return Response({"detail": "DELEGATION_ENDED"})
