"""Registered-client OAuth authorization for the SourceLens ChatGPT connector."""

import base64
import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlencode, urlsplit

from accounts.authentication import AgentRestrictedJWTAuthentication
from accounts.delegation import is_delegated_request
from accounts.models import TenantMembership
from accounts.services.turnstile import get_client_ip
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from lens.models import ChatGPTAuthorization, ChatGPTGrant
from rest_framework.exceptions import APIException

SCOPE = "assistants:use"
OAUTH_PATH = "/api/oauth"
MCP_PATH = "/api/mcp/assistants"
META_PATH = f"/.well-known/oauth-protected-resource{MCP_PATH}"
ISSUER_PATH = "/.well-known/oauth-authorization-server"
ACCESS_SECONDS = 900
AUTHORIZATIONS_PER_IP_PER_MINUTE = 60
PROOF = re.compile(r"[A-Za-z0-9_-]{43}")
VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")


@dataclass(frozen=True)
class Client:
    """Represent the single explicitly configured client and canonical issuer."""

    origin: str
    client_id: str
    secret: str
    callback: str

    @property
    def resource(self):
        return f"{self.origin}{MCP_PATH}"


def configured_client():
    """Return the configured HTTPS client, or treat the connector as disabled."""
    origin = settings.CHATGPT_ORIGIN
    client = Client(origin, settings.CHATGPT_CLIENT_ID, settings.CHATGPT_CLIENT_SECRET, settings.CHATGPT_REDIRECT_URI)
    url = urlsplit(origin)
    callback = urlsplit(client.callback)
    allowed_callback = callback.path == "/connector_platform_oauth_redirect" or re.fullmatch(
        r"/connector/oauth/[A-Za-z0-9_-]+", callback.path
    )
    if not (
        url.scheme == "https"
        and url.hostname
        and not (url.path or url.query or url.fragment or url.username or url.password)
        and callback.scheme == "https"
        and callback.netloc == "chatgpt.com"
        and allowed_callback
        and not (callback.query or callback.fragment)
        and client.client_id
        and client.secret
    ):
        raise Http404
    return client


def digest(value):
    """Hash a high-entropy credential before persistence."""
    return hashlib.sha256(value.encode()).hexdigest()


def json_response(data, status=200):
    """Prevent caching of consent transactions, codes and bearer credentials."""
    return JsonResponse(data, status=status, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


def oauth_error(code="invalid_request", status=400):
    """Return an OAuth error without exposing credential or lookup state."""
    return json_response({"error": code}, status)


def exact_params(data, *names):
    """Read fields that occur at most once, without trusting duplicate values."""
    values = {}
    for name in names:
        items = data.getlist(name)
        if len(items) > 1 or any(len(item) > 1024 for item in items):
            raise ValueError
        values[name] = items[0] if items else ""
    return values


@require_GET
def resource_metadata(request):
    """Advertise the resource that the connector token can access."""
    client = configured_client()
    return json_response(
        {
            "resource": client.resource,
            "authorization_servers": [client.origin],
            "scopes_supported": [SCOPE],
            "bearer_methods_supported": ["header"],
        }
    )


@require_GET
def issuer_metadata(request):
    """Advertise the subset of OAuth supported by the registered client."""
    client = configured_client()
    return json_response(
        {
            "issuer": client.origin,
            "authorization_endpoint": f"{client.origin}{OAUTH_PATH}/authorize",
            "token_endpoint": f"{client.origin}{OAUTH_PATH}/token",
            "revocation_endpoint": f"{client.origin}{OAUTH_PATH}/revoke",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": ["client_secret_post"],
            "code_challenge_methods_supported": ["S256"],
            "scopes_supported": [SCOPE],
            "authorization_response_iss_parameter_supported": True,
        }
    )


@require_GET
def authorize(request):
    """Record a PKCE transaction before sending the user to SourceLens sign-in."""
    client = configured_client()
    try:
        payload = exact_params(
            request.GET,
            "client_id",
            "redirect_uri",
            "resource",
            "scope",
            "response_type",
            "state",
            "code_challenge",
            "code_challenge_method",
        )
    except ValueError:
        return oauth_error()
    if (
        payload["client_id"] != client.client_id
        or payload["redirect_uri"] != client.callback
        or payload["resource"] != client.resource
        or payload["scope"] != SCOPE
        or payload["response_type"] != "code"
        or payload["code_challenge_method"] != "S256"
        or not PROOF.fullmatch(payload["code_challenge"])
        or not 1 <= len(payload["state"]) <= 512
    ):
        return oauth_error()
    requester = digest(get_client_ip(request.META) or "unknown")
    bucket = f"chatgpt:authorize:{requester}:{timezone.now().timestamp() // 60:.0f}"
    cache.add(bucket, 0, timeout=120)
    if cache.incr(bucket) > AUTHORIZATIONS_PER_IP_PER_MINUTE:
        return oauth_error("temporarily_unavailable", 429)
    pending = ChatGPTAuthorization.objects.create(
        client_id=client.client_id,
        redirect_uri=client.callback,
        resource=client.resource,
        state=payload["state"],
        challenge=payload["code_challenge"],
        expires_at=timezone.now() + timedelta(minutes=10),
    )
    return HttpResponseRedirect(
        f"/chatgpt/connect?{urlencode({'request': pending.uuid})}",
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


def live_member(membership, version):
    """Recheck the site account and tenant before accepting a grant."""
    return (
        membership.user.is_active
        and membership.status == TenantMembership.Status.ACTIVE
        and membership.tenant.status == "active"
        and membership.auth_version == version
    )


@csrf_exempt
@require_POST
@transaction.atomic
def consent(request, request_id):
    """Issue a code only after consent from the normal SourceLens web identity."""
    from .tools import eligible_assistants

    client = configured_client()
    authenticator = AgentRestrictedJWTAuthentication()
    if not authenticator.get_header(request):
        return oauth_error("invalid_token", 401)
    try:
        principal = authenticator.authenticate(request)
    except APIException:
        return oauth_error("invalid_token", 401)
    if principal is None or is_delegated_request():
        return oauth_error("access_denied", 403)
    user, claims = principal
    if claims.get("scope"):
        return oauth_error("access_denied", 403)
    member = TenantMembership.objects.select_related("tenant", "user").filter(user=user).first()
    if not member or not live_member(member, member.auth_version):
        return oauth_error("access_denied", 403)
    pending = (
        ChatGPTAuthorization.objects.select_for_update()
        .filter(
            uuid=request_id,
            client_id=client.client_id,
            resource=client.resource,
            redirect_uri=client.callback,
            expires_at__gt=timezone.now(),
            membership__isnull=True,
        )
        .first()
    )
    if pending is None:
        return oauth_error("invalid_grant")
    assistants = list(eligible_assistants(member).values_list("uuid", flat=True)[:100])
    if not assistants:
        return oauth_error("access_denied", 403)
    code = secrets.token_urlsafe(32)
    pending.membership = member
    pending.membership_version = member.auth_version
    pending.assistants = [str(value) for value in assistants]
    pending.code_digest = digest(code)
    pending.expires_at = timezone.now() + timedelta(minutes=2)
    pending.save(update_fields=["membership", "membership_version", "assistants", "code_digest", "expires_at"])
    query = urlencode({"code": code, "state": pending.state, "iss": client.origin})
    return json_response({"return_url": f"{client.callback}?{query}"})


def token_fields(request, client):
    """Authenticate a registered client without falling back to a web session."""
    fields = exact_params(
        request.POST,
        "grant_type",
        "client_id",
        "client_secret",
        "code",
        "redirect_uri",
        "code_verifier",
        "resource",
        "refresh_token",
        "token",
    )
    if request.content_type != "application/x-www-form-urlencoded":
        raise ValueError
    if fields["client_id"] != client.client_id or not secrets.compare_digest(
        fields["client_secret"].encode(), client.secret.encode()
    ):
        raise PermissionError
    return fields


@csrf_exempt
@require_POST
@transaction.atomic
def token(request):
    """Exchange a single-use code or rotate a refresh token bound to this client."""
    client = configured_client()
    try:
        fields = token_fields(request, client)
    except PermissionError:
        return oauth_error("invalid_client", 401)
    except ValueError:
        return oauth_error()
    if fields["resource"] not in {"", client.resource}:
        return oauth_error("invalid_target")
    now = timezone.now()
    common = {"client_id": client.client_id, "resource": client.resource, "expires_at__gt": now}
    if fields["grant_type"] == "authorization_code":
        if (
            not fields["code"]
            or fields["redirect_uri"] != client.callback
            or not VERIFIER.fullmatch(fields["code_verifier"])
        ):
            return oauth_error("invalid_grant")
        pending = (
            ChatGPTAuthorization.objects.select_for_update()
            .filter(
                **common,
                code_digest=digest(fields["code"]),
                redirect_uri=client.callback,
            )
            .first()
        )
        verifier = (
            base64.urlsafe_b64encode(hashlib.sha256(fields["code_verifier"].encode()).digest()).decode().rstrip("=")
        )
        if pending is None or not secrets.compare_digest(verifier, pending.challenge):
            return oauth_error("invalid_grant")
        if not live_member(pending.membership, pending.membership_version):
            return oauth_error("invalid_grant")
        grant = ChatGPTGrant(
            membership=pending.membership,
            membership_version=pending.membership_version,
            assistants=pending.assistants,
            client_id=client.client_id,
            resource=client.resource,
            expires_at=now + timedelta(days=30),
        )
        pending.delete()
    elif fields["grant_type"] == "refresh_token" and fields["refresh_token"]:
        grant = (
            ChatGPTGrant.objects.select_for_update()
            .filter(
                **common,
                refresh_digest=digest(fields["refresh_token"]),
                revoked_at__isnull=True,
            )
            .first()
        )
        if not grant or not live_member(grant.membership, grant.membership_version):
            return oauth_error("invalid_grant")
    else:
        return oauth_error("unsupported_grant_type")
    access, refresh = (secrets.token_urlsafe(32) for _ in range(2))
    grant.access_digest = digest(access)
    grant.refresh_digest = digest(refresh)
    grant.access_expires_at = min(grant.expires_at, now + timedelta(seconds=ACCESS_SECONDS))
    grant.save()
    return json_response(
        {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "Bearer",
            "scope": SCOPE,
            "expires_in": int((grant.access_expires_at - now).total_seconds()),
        }
    )


@csrf_exempt
@require_POST
def revoke(request):
    """Revoke the entire grant when its registered client revokes either token."""
    from django.db.models import Q

    client = configured_client()
    try:
        fields = token_fields(request, client)
    except PermissionError:
        return oauth_error("invalid_client", 401)
    except ValueError:
        return oauth_error()
    value = digest(fields["token"])
    ChatGPTGrant.objects.filter(
        Q(access_digest=value) | Q(refresh_digest=value),
        client_id=client.client_id,
        resource=client.resource,
        revoked_at__isnull=True,
    ).update(revoked_at=timezone.now())
    return json_response({})


def authenticate_mcp(request, client):
    """Resolve a current bearer token and lock its grant for this call."""
    prefix, _, value = request.headers.get("Authorization", "").partition(" ")
    if prefix.lower() != "bearer" or not PROOF.fullmatch(value):
        return None
    now = timezone.now()
    grant = (
        ChatGPTGrant.objects.select_for_update()
        .filter(
            access_digest=digest(value),
            client_id=client.client_id,
            resource=client.resource,
            expires_at__gt=now,
            access_expires_at__gt=now,
            revoked_at__isnull=True,
        )
        .first()
    )
    if grant and live_member(grant.membership, grant.membership_version):
        return grant
    return None
