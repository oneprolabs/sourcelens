"""Codex-specific ACP authentication and model-selection policy."""

import asyncio

from ..acp.adapter import ACPAgentAdapter
from ..acp.diagnostics import ACPFailure

CHATGPT_AUTH_TIMEOUT = 12


class ACPSubscriptionAuthRequired(ACPFailure):
    """A personal adapter failed to establish ChatGPT authentication."""

    code = "ACP_SUBSCRIPTION_LOGIN_REQUIRED"

    def __init__(self):
        super().__init__(
            "adapter_auth", "chatgpt_login_required", "Codex needs a ChatGPT login on the personal LensNode",
        )


def _chatgpt_authenticated(status):
    """Recognize Codex ACP 2.13's ChatGPT account without reporting account attributes."""

    if not isinstance(status, dict) or status.get("state") != "authenticated":
        return False
    accounts = status.get("accounts")
    return (
        isinstance(accounts, list) and len(accounts) == 1 and isinstance(accounts[0], dict)
        and accounts[0].get("active") is True and isinstance(accounts[0].get("label"), str)
        and (accounts[0]["label"] == "ChatGPT" or accounts[0]["label"].startswith("ChatGPT "))
    )


class CodexACPAdapter(ACPAgentAdapter):
    """Apply Codex authentication checks and error messages to ACP sessions."""

    model_unavailable_message = "The selected Codex model is unavailable"
    model_selection_failed_message = "Codex did not select the requested model"

    def __init__(self, require_auth=False, permission_policy=None):
        self.require_auth = require_auth
        self.permission_policy = permission_policy
        self._authenticated = None

    def permission_response(self, params):
        """Apply the canonical Run permission policy to one ACP approval request."""
        if self.require_auth:
            return {"outcome": {"outcome": "cancelled"}}
        if self.permission_policy is not None:
            return self.permission_policy.permission_response(params)
        return super().permission_response(params)

    def notification(self, method, params, session_id):
        """Track Codex's ChatGPT authentication status notifications."""
        if method != "_auth/status_update" or not self.require_auth:
            return
        status = params.get("authStatus") if isinstance(params, dict) else None
        if isinstance(status, dict) and status.get("state") != "unknown":
            self._authenticated = _chatgpt_authenticated(status)
            if session_id and not self._authenticated:
                raise ACPSubscriptionAuthRequired()

    def rpc_error(self, method, code):
        """Map Codex's authentication RPC error to a login-required failure."""
        if self.require_auth and code == -32000 and method != "session/set_config_option":
            return ACPSubscriptionAuthRequired()
        return None

    async def after_initialize(self, receive):
        """Require a ChatGPT account update before opening a personal session."""
        if not self.require_auth:
            return
        try:
            async with asyncio.timeout(CHATGPT_AUTH_TIMEOUT):
                while self._authenticated is None:
                    await receive()
        except TimeoutError as exc:
            raise ACPSubscriptionAuthRequired() from exc
        if not self._authenticated:
            raise ACPSubscriptionAuthRequired()

    def after_session_new(self, session, session_id):
        """Reject a personal session when authentication was lost during setup."""
        if self.require_auth and not self._authenticated:
            raise ACPSubscriptionAuthRequired()
