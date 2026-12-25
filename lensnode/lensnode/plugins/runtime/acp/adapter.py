"""Runtime-specific policy hooks for the generic ACP client."""


def permission_result(params):
    """Select an allow option for a permission request, or cancel when none exist."""
    options = params.get("options") if isinstance(params, dict) else None
    if isinstance(options, list):
        for kind in ("allow_once", "allow_always"):
            for option in options:
                if (
                    isinstance(option, dict)
                    and option.get("kind") == kind
                    and isinstance(option.get("optionId"), str)
                    and option["optionId"]
                ):
                    return {"outcome": {"outcome": "selected", "optionId": option["optionId"]}}
    return {"outcome": {"outcome": "cancelled"}}


class ACPAgentAdapter:
    """Default ACP policy for agents without runtime-specific behavior."""

    model_unavailable_message = "The selected model is unavailable"
    model_selection_failed_message = "The agent did not select the requested model"

    def permission_response(self, params):
        """Select an allow option for a permission request, or cancel when none exist."""
        return permission_result(params)

    def notification(self, method, params, session_id):
        """Handle one agent notification outside session/update."""
        return None

    def rpc_error(self, method, code):
        """Translate one JSON-RPC error before generic failure reporting."""
        return None

    async def after_initialize(self, receive):
        """Run adapter-specific checks before session/new."""
        return None

    def after_session_new(self, session, session_id):
        """Run adapter-specific checks after session/new."""
        return None
