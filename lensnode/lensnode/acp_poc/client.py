"""Minimal ACP v1 stdio client, independent of model transport."""

import asyncio
import contextlib
import json
import os
import re
import signal

from .diagnostics import ACPFailure

STOP_REASONS = frozenset({"end_turn", "max_tokens", "max_turn_requests", "refusal", "cancelled"})
CHATGPT_AUTH_TIMEOUT = 12
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/+-]{0,119}")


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


def _permission_result(params):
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


def _model_config(session):
    """Read Codex's ACP model configuration without retaining account metadata."""

    option = next((
        item for item in session.get("configOptions") or []
        if isinstance(item, dict) and item.get("category") == "model" and item.get("type") == "select"
    ), {})
    choices = {}
    for item in (option.get("options") or [])[:100]:
        if not isinstance(item, dict):
            continue
        value = item.get("value")
        if isinstance(value, str) and MODEL_ID.fullmatch(value):
            name = item.get("name")
            choices[value] = name[:120] if isinstance(name, str) and name and name.isprintable() else value
    return option, choices


async def ask(
    command, workspace, question, env, emit, *, timeout=120, instruction=None,
    additional_directories=(), mcp_servers=(),
    require_chatgpt=False, list_models=False, model_id="",
):
    """Run one text prompt, returning only the selected session's assistant output."""
    try:
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=workspace,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=1024 * 1024,
            start_new_session=True,
        )
    except OSError as exc:
        raise ACPFailure("adapter_start", "spawn_failed", "Could not start the ACP agent", errno=exc.errno) from exc
    chunks = []
    session_id = None
    rpc_method = "initialize"
    auth_status = None

    async def send(**fields):
        process.stdin.write((json.dumps({"jsonrpc": "2.0", **fields}) + "\n").encode())
        await process.stdin.drain()

    async def receive():
        nonlocal auth_status
        line = await process.stdout.readline()
        if line:
            frame = json.loads(line)
            incoming = frame.get("method")
            if incoming and "id" in frame:
                if incoming == "session/request_permission":
                    params = None if require_chatgpt else frame.get("params")
                    await send(id=frame["id"], result=_permission_result(params))
                else:
                    await send(id=frame["id"], error={"code": -32601, "message": "Unsupported client method"})
            elif incoming == "_auth/status_update" and require_chatgpt:
                status = frame.get("params", {}).get("authStatus")
                if isinstance(status, dict) and status.get("state") != "unknown":
                    auth_status = _chatgpt_authenticated(status)
                    if session_id and not auth_status:
                        raise ACPSubscriptionAuthRequired()
            elif incoming == "session/update":
                update_params = frame.get("params", {})
                update = update_params.get("update", {})
                content = update.get("content", {})
                if (
                    session_id
                    and update_params.get("sessionId") == session_id
                    and update.get("sessionUpdate") == "agent_message_chunk"
                    and content.get("type") == "text"
                    and isinstance(content.get("text"), str)
                ):
                    chunks.append(content["text"])
                    emit(content["text"])
            return frame
        raise ACPFailure(
            "adapter_rpc", "stdout_closed", f"ACP agent exited during {rpc_method}",
            rpc_method=rpc_method, exit_status=process.returncode,
        )

    async def request(request_id, method, **params):
        nonlocal rpc_method
        rpc_method = method
        await send(id=request_id, method=method, params=params)
        while True:
            frame = await receive()
            if "method" not in frame and frame.get("id") == request_id:
                if "error" in frame:
                    error = frame["error"]
                    code = error.get("code") if isinstance(error, dict) else None
                    if require_chatgpt and code == -32000 and method != "session/set_config_option":
                        raise ACPSubscriptionAuthRequired()
                    code = code if type(code) is int and -(2**31) <= code < 2**31 else None
                    raise ACPFailure(
                        "adapter_rpc", "rpc_error", f"ACP {method} failed (code {code})",
                        rpc_method=method, rpc_code=code,
                    )
                return frame["result"]

    try:
        async with asyncio.timeout(timeout):
            result = await request(1, "initialize", protocolVersion=1, clientCapabilities={})
            if result.get("protocolVersion") != 1:
                raise ACPFailure(
                    "adapter_rpc", "protocol_version_mismatch", "ACP agent did not negotiate v1", rpc_method=rpc_method,
                )
            if require_chatgpt:
                try:
                    async with asyncio.timeout(CHATGPT_AUTH_TIMEOUT):
                        while auth_status is None:
                            await receive()
                except TimeoutError as exc:
                    raise ACPSubscriptionAuthRequired() from exc
                if not auth_status:
                    raise ACPSubscriptionAuthRequired()
            session_params = {"cwd": str(workspace), "mcpServers": list(mcp_servers or ())}
            additional = [str(path) for path in (additional_directories or ()) if str(path)]
            if additional:
                session_params["additionalDirectories"] = additional
            session = await request(2, "session/new", **session_params)
            if require_chatgpt and not auth_status:
                raise ACPSubscriptionAuthRequired()
            session_id = session["sessionId"]
            prompt_id = 3
            if require_chatgpt and (list_models or model_id):
                option, choices = _model_config(session)
                if list_models:
                    current = option.get("currentValue")
                    return {
                        "models": [{"id": key, "name": name} for key, name in choices.items()],
                        "default_model_id": current if isinstance(current, str) and current in choices else "",
                    }
                if model_id not in choices or not isinstance(option.get("id"), str):
                    raise ACPFailure("adapter_rpc", "model_unavailable", "The selected Codex model is unavailable")
                if option.get("currentValue") != model_id:
                    selected = await request(
                        3, "session/set_config_option", sessionId=session_id, configId=option["id"], value=model_id,
                    )
                    if _model_config(selected)[0].get("currentValue") != model_id:
                        raise ACPFailure("adapter_rpc", "model_unavailable", "Codex did not select the requested model")
                    prompt_id = 4
            result = await request(
                prompt_id,
                "session/prompt",
                sessionId=session_id,
                prompt=[
                    {
                        "type": "text",
                        "text": (
                            (instruction if instruction is not None else
                             "Answer using the Run workspace and authorized tools. Cite relative file paths and line numbers.")
                            + "\n\n" + question
                        ),
                    }
                ],
            )
            raw_reason = result.get("stopReason")
            stop_reason = raw_reason if isinstance(raw_reason, str) and raw_reason in STOP_REASONS else "unknown"
            answer = "".join(chunks)
            if stop_reason != "end_turn" or not answer.strip():
                reason = "incomplete_turn" if stop_reason != "end_turn" else "empty_answer"
                raise ACPFailure(
                    "adapter_rpc", reason, "ACP prompt did not produce a complete answer",
                    rpc_method=rpc_method, stop_reason=stop_reason,
                )
            return answer
    except ACPFailure:
        raise
    except TimeoutError as exc:
        raise ACPFailure("adapter_rpc", "timeout", "ACP request timed out", rpc_method=rpc_method) from exc
    except OSError as exc:
        raise ACPFailure("adapter_rpc", "io_error", "ACP stdio failed", rpc_method=rpc_method, errno=exc.errno) from exc
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ACPFailure(
            "adapter_rpc", "invalid_frame", "ACP returned an invalid frame", rpc_method=rpc_method,
        ) from exc
    finally:
        if session_id:
            with contextlib.suppress(OSError, TimeoutError):
                async with asyncio.timeout(0.25):
                    await send(method="session/cancel", params={"sessionId": session_id})
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGTERM)
        try:
            await asyncio.wait_for(process.wait(), timeout=1)
        except TimeoutError:
            pass
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
