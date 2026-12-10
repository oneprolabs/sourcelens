"""Account closure without deleting tenant data."""

from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied

from accounts.access import is_platform_super_admin
from accounts.audit import record_audit
from accounts.delegation import is_delegated_request
from accounts.models import AgentToken, Tenant, TenantMembership
from accounts.services import otp
from accounts.services.api_key_lifecycle import disable_member_api_keys


class LastTenantAdministrator(APIException):
    """Closing an account cannot leave its tenant without an active administrator."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "LAST_TENANT_ADMIN_REQUIRED"


def check_account_closure(request, *, lock=False):
    """Check the caller's own membership, serializing changes with tenant member actions."""
    user = request.user
    if is_delegated_request() or user.is_staff or user.is_superuser or is_platform_super_admin(user):
        raise PermissionDenied("ACCOUNT_CLOSURE_UNAVAILABLE")
    members = TenantMembership.objects.filter(user=user, user__is_active=True, status=TenantMembership.Status.ACTIVE)
    if lock:
        tenant_id = members.values_list("tenant_id", flat=True).first()
        if tenant_id is None:
            raise PermissionDenied("ACCOUNT_CLOSURE_UNAVAILABLE")
        Tenant.objects.select_for_update(no_key=True).get(pk=tenant_id)
        members = members.filter(tenant_id=tenant_id).select_for_update()
    membership = members.first()
    if membership is None or not user.email:
        raise PermissionDenied("ACCOUNT_CLOSURE_UNAVAILABLE")
    if membership.role == TenantMembership.Role.TENANT_ADMIN and not TenantMembership.objects.filter(
        tenant_id=membership.tenant_id,
        role=TenantMembership.Role.TENANT_ADMIN,
        status=TenantMembership.Status.ACTIVE,
        user__is_active=True,
    ).exclude(pk=membership.pk).exists():
        raise LastTenantAdministrator()
    return membership


@transaction.atomic
def close_account(request, code):
    """Close the live account only after consuming its purpose-specific mailbox code."""
    membership = check_account_closure(request, lock=True)
    user = User.objects.select_for_update(no_key=True).get(pk=request.user.pk)
    verified, reason = otp.verify_code(user.email, code, purpose=otp.ACCOUNT_CLOSURE_PURPOSE)
    if not verified:
        return reason.upper()

    tenant = membership.tenant
    disabled_keys = disable_member_api_keys(request=request, tenant=tenant, user=user)
    AgentToken.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=timezone.now())
    user.is_active = False
    user.set_unusable_password()
    user.save(update_fields=["is_active", "password"])
    membership.delete()
    record_audit(
        action="account.close",
        request=request,
        actor=user,
        tenant=tenant,
        resource_type="member",
        resource_id=str(user.pk),
        metadata={"disabled_api_key_ids": disabled_keys},
    )
    return ""
