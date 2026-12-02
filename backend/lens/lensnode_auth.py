import hashlib
import hmac
import json
import secrets

from django.utils import timezone

PROTECTED_NODE_TOKEN_PREFIX = "slv2."


def requires_protected_run_start(token_hash):
    """Identify a node provisioned in the protected credential namespace."""

    return token_hash.startswith("v2$")


def issue_lensnode_token(lensnode):
    """Issue a plaintext token once and persist only its hash."""

    token = secrets.token_urlsafe(48)
    if requires_protected_run_start(lensnode.auth_token_hash):
        token = PROTECTED_NODE_TOKEN_PREFIX + token
    lensnode.auth_token_hash = hash_lensnode_token(token)
    lensnode.token_issued_at = timezone.now()
    lensnode.token_revoked = False
    lensnode.save(
        update_fields=[
            "auth_token_hash",
            "token_issued_at",
            "token_revoked",
            "updated_at",
        ]
    )
    return token


def hash_lensnode_token(token):
    """Return the stable hash used for LensNode token lookup."""

    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return "v2$" + digest if token.startswith(PROTECTED_NODE_TOKEN_PREFIX) else digest


def sign_protected_run_start(token, identity):
    """Bind a start to its Run, admission, dispatch, workspace, executor, and socket."""

    message = b"lensnode.run_start_v2:" + json.dumps(identity).encode("utf-8")
    return hmac.digest(token.encode("utf-8"), message, "sha256").hex()


def token_matches(lensnode, token):
    """Return whether a plaintext token matches a LensNode hash."""

    if not token or not lensnode.auth_token_hash:
        return False
    return hmac.compare_digest(
        lensnode.auth_token_hash,
        hash_lensnode_token(token),
    )
