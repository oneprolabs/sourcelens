"""Platform rules for admitting a new account."""

from uuid import UUID

from django.core.exceptions import ValidationError
from django.core.validators import DomainNameValidator
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import PermissionDenied

from accounts.models import Tenant

POLICY_KEY = "auth.registration_policy"
INVITE_ONLY = "invite_only"
CREATE_TENANT = "create_tenant"
JOIN_TENANT = "join_tenant"
MODES = (INVITE_ONLY, CREATE_TENANT, JOIN_TENANT)
validate_domain = DomainNameValidator(accept_idna=False)


class RegistrationUnavailable(PermissionDenied):
    """Reject enrollment without disclosing tenant settings."""

    def __init__(self):
        super().__init__(
            {
                "error_code": "REGISTRATION_UNAVAILABLE",
                "detail": _("Registration is not available for this email. Contact your administrator."),
            }
        )


def normalize_domain(value):
    """Return an exact, DNS-form domain, without wildcards or suffix matching."""
    if not isinstance(value, str):
        raise ValidationError(_("Enter a valid email domain."))
    try:
        domain = value.strip().lower().encode("idna").decode("ascii")
    except UnicodeError as error:
        raise ValidationError(_("Enter a valid email domain.")) from error
    validate_domain(domain)
    if domain.endswith("."):
        raise ValidationError(_("Enter a valid email domain."))
    return domain


def validate_policy(value):
    """Normalize a platform write and verify that its destination accepts members."""
    mode = value.get("mode") if isinstance(value, dict) else None
    if mode not in MODES:
        raise ValidationError(_("Choose a registration strategy."))
    if mode != JOIN_TENANT:
        return {"mode": mode}

    allow_all_domains = value.get("allow_all_domains", False)
    if not isinstance(allow_all_domains, bool):
        raise ValidationError(_("The allow-all-domains option must be a boolean."))
    domains = value.get("allowed_domains", [])
    if not isinstance(domains, list) or len(domains) > 100 or (not domains and not allow_all_domains):
        raise ValidationError(_("Enter between 1 and 100 allowed email domains."))
    domains = list(dict.fromkeys(normalize_domain(domain) for domain in domains))
    try:
        tenant_id = UUID(str(value.get("tenant_uuid")))
    except ValueError:
        raise ValidationError(_("Choose an active tenant.")) from None
    if not Tenant.objects.filter(pk=tenant_id, status=Tenant.Status.ACTIVE).exists():
        raise ValidationError(_("Choose an active tenant."))
    policy = {"mode": mode, "tenant_uuid": str(tenant_id), "allowed_domains": domains}
    if allow_all_domains:
        policy["allow_all_domains"] = True
    return policy


def get_registration_policy():
    """Read the current policy, defaulting to invitation only on fresh installs."""
    from lens.models import GlobalSetting

    value = GlobalSetting.objects.filter(pk=POLICY_KEY).values_list("value", flat=True).first()
    if isinstance(value, dict) and value.get("mode") in MODES:
        return value
    return {"mode": INVITE_ONLY}


def enrollment_tenant(email, *, lock=False):
    """Return the allowed destination, or None when a new tenant is required."""
    policy = get_registration_policy()
    if policy["mode"] == CREATE_TENANT:
        return None
    if policy["mode"] == JOIN_TENANT:
        try:
            domain = normalize_domain(email.rsplit("@", 1)[1])
            tenant_id = UUID(str(policy.get("tenant_uuid")))
        except (IndexError, ValidationError, ValueError):
            raise RegistrationUnavailable() from None
        domains = policy.get("allowed_domains")
        if policy.get("allow_all_domains") is True or (isinstance(domains, list) and domain in domains):
            tenants = Tenant.objects
            if lock:
                tenants = tenants.select_for_update()
            tenant = tenants.filter(pk=tenant_id, status=Tenant.Status.ACTIVE).first()
            if tenant is not None:
                return tenant
    raise RegistrationUnavailable()
