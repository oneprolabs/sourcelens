"""Tenant invitations with expiring, versioned, single-use email credentials."""

import hashlib
import logging
from urllib.parse import quote

from allauth.account.models import EmailAddress
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.mail import EmailMultiAlternatives, get_connection
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import Profile, Tenant, TenantGroup, TenantMembership
from accounts.serializers import validate_password_policy
from accounts.services.email import get_email_delivery_options

logger = logging.getLogger(__name__)
INVITATION_SALT = "accounts.tenant-invitation.v1"


def invitation_timeout():
    """Return the bounded lifetime shared by issuance and acceptance."""

    return max(300, int(getattr(settings, "TENANT_INVITATION_TIMEOUT", 3 * 24 * 3600)))


def send_invitation_email(membership, token):
    """Send an escaped invitation using the configured frontend origin."""

    url = f"{settings.FRONTEND_URL.rstrip('/')}/accept-invitation#token={quote(token, safe='')}"
    hours = invitation_timeout() // 3600
    language = membership.tenant.default_language
    tenant_name = membership.tenant.name
    copy = {
        "zh-CN": (
            "邀请你加入",
            f"你受邀加入租户 {tenant_name}。",
            "请设置密码以加入。",
            f"邀请链接将在 {hours} 小时后失效。",
            "你收到了一份邀请",
            "接受邀请",
            "如果按钮无法打开，请复制以下链接到浏览器：",
            "如果你没有预期收到这份邀请，可以忽略此邮件。",
        ),
        "es": (
            "Invitación a",
            f"Se te ha invitado a unirte a la organización {tenant_name}.",
            "Establece una contraseña para unirte.",
            f"El enlace caduca en {hours} horas.",
            "Has recibido una invitación",
            "Aceptar invitación",
            "Si el botón no funciona, copia y pega este enlace en tu navegador:",
            "Si no esperabas esta invitación, puedes ignorar este correo.",
        ),
    }.get(
        language,
        (
            "Invitation to",
            f"You have been invited to join {tenant_name}.",
            "Set a password to join.",
            f"The link expires in {hours} hours.",
            "You’re invited",
            "Accept invitation",
            "If the button does not work, copy and paste this link into your browser:",
            "If you weren’t expecting this invitation, you can ignore this email.",
        ),
    )
    subject_prefix, introduction, instructions, expiry, heading, action, fallback, notice = copy
    subject = f"{subject_prefix} {tenant_name}".replace("\r", " ").replace("\n", " ")
    sender, connection = get_email_delivery_options()
    if connection is None:
        connection = get_connection(timeout=10)
    message = EmailMultiAlternatives(
        subject=subject,
        body=f"{introduction}\n\n{instructions}\n{url}\n\n{expiry}",
        from_email=sender,
        to=[membership.user.email],
        connection=connection,
    )
    message.attach_alternative(
        render_to_string(
            "emails/tenant_invitation.html",
            {
                "email_language": language if language in ("zh-CN", "es") else "en",
                "action_url": url,
                "heading": heading,
                "introduction": introduction,
                "instructions": instructions,
                "expiry": expiry,
                "action": action,
                "fallback": fallback,
                "notice": notice,
            },
        ),
        "text/html",
    )
    if message.send() != 1:
        raise OSError("Invitation delivery unavailable")


@transaction.atomic
def prepare_invitation(
    tenant, email, role, group_ids, *, request=None, allow_existing=True, target_id=None, version=None,
    allow_pending_tenant=False,
):
    """Create or retry a pending member without claiming an existing account."""

    tenant = Tenant.objects.select_for_update().get(pk=tenant.pk)
    if tenant.status != Tenant.Status.ACTIVE and not (
        allow_pending_tenant and tenant.status == Tenant.Status.PENDING and role == TenantMembership.Role.TENANT_ADMIN
    ):
        raise ValidationError({"detail": "TENANT_NOT_ACTIVE"})
    if request is not None:
        from accounts.services.member_management import require_member_authority

        require_member_authority(request, tenant)
    groups = list(TenantGroup.objects.filter(tenant=tenant, auth_group_id__in=group_ids))
    if len(groups) != len(set(group_ids)):
        raise ValidationError({"group_ids": "INVALID_TENANT_GROUPS"})
    user = get_user_model().objects.select_for_update().filter(email__iexact=email).first()
    if target_id is not None and (user is None or user.pk != target_id):
        from accounts.services.member_management import MemberSelectionChanged

        raise MemberSelectionChanged()
    if user is not None:
        membership = TenantMembership.objects.select_for_update().filter(user=user, tenant=tenant).first()
        if target_id is not None:
            from accounts.services.member_management import MemberSelectionChanged, member_version

            if membership is None or member_version(membership) != version:
                raise MemberSelectionChanged()
        can_reinvite = membership is not None and (
            membership.status == TenantMembership.Status.INVITED
            or (
                membership.status == TenantMembership.Status.DISABLED
                and membership.invited_at is not None
                and membership.joined_at is None
            )
        )
        if not allow_existing or not can_reinvite or user.is_active:
            raise ValidationError({"email": "INVITATION_EMAIL_UNAVAILABLE"})
    else:
        # The username's unique index serializes concurrent invitations for the same canonical email.
        username = email if len(email) <= 150 else "invited_" + hashlib.sha256(email.encode()).hexdigest()
        try:
            with transaction.atomic():
                user = get_user_model().objects.create_user(
                    username=username, email=email, password=None, is_active=False
                )
        except IntegrityError:
            raise ValidationError({"email": "INVITATION_EMAIL_UNAVAILABLE"}) from None
        Profile.objects.update_or_create(
            user=user,
            defaults={
                "registration_completed": False,
                "language": tenant.default_language,
                "timezone": tenant.timezone,
            },
        )
        membership = TenantMembership.objects.create(tenant=tenant, user=user, status="invited", role=role)
    membership.role = role
    membership.status = TenantMembership.Status.INVITED
    membership.invited_at = membership.invited_at or timezone.now()
    membership.auth_version += 1
    membership.save(update_fields=["role", "status", "invited_at", "auth_version", "updated_at"])
    user.groups.set([group.auth_group_id for group in groups])
    return membership, _credential(membership)


@transaction.atomic
def prepare_resend(tenant, user_id, *, request=None, allow_pending_tenant=False):
    """Rotate one pending member's credential before attempting delivery."""

    from rest_framework.exceptions import NotFound

    tenant = Tenant.objects.select_for_update().get(pk=tenant.pk)
    if tenant.status != Tenant.Status.ACTIVE and not (
        allow_pending_tenant and tenant.status == Tenant.Status.PENDING
    ):
        raise ValidationError({"detail": "TENANT_NOT_ACTIVE"})
    if request is not None:
        from accounts.services.member_management import require_member_authority

        require_member_authority(request, tenant)
    membership = (
        TenantMembership.objects.select_for_update(of=("self",))
        .select_related("tenant", "user__profile")
        .filter(tenant=tenant, user_id=user_id)
        .first()
    )
    if membership is None:
        raise NotFound("MEMBER_NOT_FOUND")
    if membership.status != TenantMembership.Status.INVITED or membership.user.is_active:
        raise ValidationError({"detail": "MEMBER_NOT_INVITED"})
    if tenant.status == Tenant.Status.PENDING and membership.role != TenantMembership.Role.TENANT_ADMIN:
        raise ValidationError({"detail": "MEMBER_NOT_INVITED"})
    membership.auth_version += 1
    membership.save(update_fields=["auth_version", "updated_at"])
    return membership, _credential(membership)


def _credential(membership):
    """Sign membership identity and revocation state without storing a raw token."""

    return signing.dumps(
        {
            "membership": str(membership.pk),
            "version": membership.auth_version,
            "email": membership.user.email,
        },
        salt=INVITATION_SALT,
    )


def _get_valid_invitation(token, *, lock=False):
    """Resolve the credential against current state, locking only for acceptance."""

    try:
        data = signing.loads(token, salt=INVITATION_SALT, max_age=invitation_timeout())
        membership_id = data["membership"]
        memberships = TenantMembership.objects.select_related("user")
        if lock:
            # Serialize with tenant suspension and invitation issuance.
            tenant_id = TenantMembership.objects.values_list("tenant_id", flat=True).get(pk=membership_id)
            tenant = Tenant.objects.select_for_update().get(pk=tenant_id)
            membership = memberships.select_for_update().get(pk=membership_id)
        else:
            membership = memberships.select_related("tenant").get(pk=membership_id)
            tenant = membership.tenant
    except (signing.BadSignature, KeyError, TypeError, ValueError, TenantMembership.DoesNotExist, Tenant.DoesNotExist):
        raise ValidationError({"token": "INVITATION_INVALID_OR_EXPIRED"}) from None
    user = membership.user
    if (
        membership.status != TenantMembership.Status.INVITED
        or not (
            tenant.status == Tenant.Status.ACTIVE
            or tenant.status == Tenant.Status.PENDING and membership.role == TenantMembership.Role.TENANT_ADMIN
        )
        or user.is_active
        or membership.auth_version != data.get("version")
        or user.email != data.get("email")
    ):
        raise ValidationError({"token": "INVITATION_INVALID_OR_EXPIRED"})
    return tenant, membership


def get_invitation_tenant_name(token):
    """Return only the destination name for a currently valid invitation."""

    tenant, _ = _get_valid_invitation(token)
    return tenant.name


@transaction.atomic
def accept_invitation(token, password, confirmation):
    """Activate a still-pending member exactly once after mailbox proof."""

    tenant, membership = _get_valid_invitation(token, lock=True)
    user = membership.user
    if password != confirmation:
        raise ValidationError({"new_password2": "PASSWORDS_DO_NOT_MATCH"})
    validate_password_policy(password, user=user)
    if tenant.status == Tenant.Status.PENDING:
        tenant.status = Tenant.Status.ACTIVE
        tenant.save(update_fields=["status", "updated_at"])
    user.set_password(password)
    user.is_active = True
    user.save(update_fields=["password", "is_active"])
    membership.status = TenantMembership.Status.ACTIVE
    membership.joined_at = timezone.now()
    membership.auth_version += 1
    membership.save(update_fields=["status", "joined_at", "auth_version", "updated_at"])
    Profile.objects.update_or_create(
        user=user,
        defaults={
            "registration_completed": True,
            "registration_token": None,
            "registration_token_expires": None,
        },
    )
    EmailAddress.objects.update_or_create(user=user, email=user.email, defaults={"verified": True, "primary": True})
    return membership


def deliver_invitation(membership, token):
    """Report delivery failure without logging the invitation credential."""

    try:
        send_invitation_email(membership, token)
    except Exception:
        logger.warning("Tenant invitation delivery failed", extra={"member_id": membership.user_id})
        return False
    return True
