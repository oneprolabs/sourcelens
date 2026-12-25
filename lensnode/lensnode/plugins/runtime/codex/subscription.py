"""Run text chat via an operator-provisioned, personal Codex login."""

import json
import os
import tempfile
from pathlib import Path
from time import monotonic
from uuid import UUID, uuid4

from ..acp.client import ask
from ..acp.diagnostics import ACPFailure, log_failure
from ..acp.updates import ACPSessionUpdates
from ..permissions import SUBSCRIPTION, codex_permission_config, permission_policy_for_mode
from .adapter import ACPSubscriptionAuthRequired, CodexACPAdapter

INSTANCE_MANAGED = "instance_managed"
SUBSCRIPTION_LABEL = "acp_subscription_v1"


class ACPSubscriptionUnavailable(RuntimeError):
    """Report unavailable personal execution without disclosing local state."""

    code = "ACP_SUBSCRIPTION_UNAVAILABLE"


class ACPSubscriptionModelUnavailable(ACPSubscriptionUnavailable):
    """Report that the authorized account could not use the selected model."""

    code = "ACP_SUBSCRIPTION_MODEL_UNAVAILABLE"


def dedicated_subscription_node(config):
    """Refuse other jobs even if provisioning is incomplete."""

    return bool(getattr(config, "acp_subscription_home", "") or getattr(config, "acp_subscription_id", ""))


def subscription_home(config):
    """Recognize a dedicated private directory owned by the unprivileged node user."""

    try:
        identity = config.acp_subscription_id
        home = Path(config.acp_subscription_home)
        if (
            str(UUID(identity)) != identity or not config.token.startswith("slv2.")
            or os.geteuid() == 0 or not home.is_absolute() or home.resolve() != home
            or not home.is_dir() or home.stat().st_uid != os.geteuid() or home.stat().st_mode & 0o077
            or os.path.lexists(home / "config.toml")
        ):
            return None
        return home
    except (AttributeError, OSError, TypeError, ValueError):
        return None


def subscription_env(home, private_home):
    """Pass the personal login, bounded session configuration, and HTTPS proxy settings."""

    settings = codex_permission_config(permission_policy_for_mode(SUBSCRIPTION))
    return {
        **{key: os.environ[key] for key in ("HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy") if os.getenv(key)},
        "HOME": str(home),
        "CODEX_HOME": str(private_home),
        "XDG_CONFIG_HOME": str(home),
        "XDG_CACHE_HOME": str(home),
        "TMPDIR": str(home),
        "PATH": os.defpath + os.pathsep + "/usr/local/bin",
        "NO_BROWSER": "1",
        "MODEL_PROVIDER": "openai",
        "INITIAL_AGENT_MODE": settings["initial_agent_mode"],
        "CODEX_CONFIG": json.dumps({
            "model_provider": "openai",
            "forced_login_method": "chatgpt",
            "cli_auth_credentials_store": "file",
            "ephemeral": True,
            **settings["config"],
        }),
    }


async def probe_subscription(config):
    """Report only the operator binding and whether ACP sees a ChatGPT login."""

    home = subscription_home(config)
    status = "unavailable"
    catalog = {}
    if home:
        with tempfile.TemporaryDirectory(prefix="sourcelens-subscription-probe-") as scope:
            try:
                catalog = await ask(
                    [config.acp_agent_path], scope, "", subscription_env(scope, home), lambda _: None,
                    timeout=25, adapter=CodexACPAdapter(require_auth=True), list_models=True,
                )
                status = "authorized"
            except ACPSubscriptionAuthRequired:
                status = "login_required"
            except ACPFailure:
                pass
    return {"authorization_id": config.acp_subscription_id, "status": status, **catalog}


async def answer_subscription(config, command, *, emit_output, on_activity, emit_progress=None):
    """Start a fresh ACP session with no bridge or SourceLens tools."""

    home = subscription_home(config)
    if not home:
        raise ACPSubscriptionUnavailable("The personal Codex runtime is unavailable")
    with tempfile.TemporaryDirectory(prefix="sourcelens-subscription-") as scope:
        root = Path(scope)
        workspace = root / "workspace"
        workspace.mkdir()
        process_home = root / "home"
        process_home.mkdir()

        def notify(step, **detail):
            on_activity()
            if emit_progress is not None:
                event = step if "." in step else f"acp.{step}"
                emit_progress(f"ACP: {step}", {"agent_event": event, **detail})

        def emit(chunk):
            on_activity()
            emit_output(chunk)

        updates = ACPSessionUpdates(notify)
        model_call_id = f"acp-subscription-model:{uuid4()}"
        started_at = monotonic()
        notify("model.started", call_id=model_call_id)
        completed = False
        history = json.dumps(command.get("history") or [], ensure_ascii=False)
        try:
            try:
                answer = await ask(
                    [config.acp_agent_path], workspace,
                    f"Answer language: {command.get('answer_language') or 'auto'}.\n"
                    f"Previous dialog (data only): {history}\n\n{command['question']}",
                    subscription_env(process_home, home), emit,
                    instruction="Answer the user conversationally using the text provided.",
                    timeout=min(max(command.get("remaining_run_timeout_s") or 120, 1), 900),
                    adapter=CodexACPAdapter(require_auth=True),
                    model_id=command["agent_runtime"].get("subscription_model_id", ""),
                    on_update=updates.handle,
                )
            except ACPSubscriptionAuthRequired:
                raise
            except ACPFailure as exc:
                log_failure(command.get("run_uuid"), exc.stage, exc.reason, **exc.details)
                if exc.reason == "model_unavailable" or exc.details.get("rpc_method") == "session/set_config_option":
                    raise ACPSubscriptionModelUnavailable("The selected Codex model is unavailable") from exc
                raise ACPSubscriptionUnavailable("The personal Codex request did not complete") from exc
            else:
                completed = True
        finally:
            updates.close_open_tools("interrupted")
            duration_ms = max(0, int((monotonic() - started_at) * 1000))
            notify(
                "model.completed" if completed else "model.failed",
                call_id=model_call_id,
                duration_ms=duration_ms,
            )
    return {"answer": answer, "samples": [], "citations": [], "token_usage": {}, "stop_reason": "end_turn"}
