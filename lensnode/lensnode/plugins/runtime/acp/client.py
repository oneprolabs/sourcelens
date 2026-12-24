"""Minimal ACP v1 stdio client, independent of model transport."""

import asyncio
import contextlib
import json
import os
import re
import signal

from .adapter import ACPAgentAdapter
from .diagnostics import ACPFailure

STOP_REASONS = frozenset({"end_turn", "max_tokens", "max_turn_requests", "refusal", "cancelled"})
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/+-]{0,119}")


def _model_config(session):
    """Read the ACP model configuration without retaining account metadata."""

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
    list_models=False, model_id="", on_update=None, adapter=None,
):
    """Run one text prompt, returning only the selected session's assistant output."""
    adapter = adapter or ACPAgentAdapter()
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

    async def send(**fields):
        process.stdin.write((json.dumps({"jsonrpc": "2.0", **fields}) + "\n").encode())
        await process.stdin.drain()

    async def receive():
        line = await process.stdout.readline()
        if line:
            frame = json.loads(line)
            incoming = frame.get("method")
            if incoming and "id" in frame:
                if incoming == "session/request_permission":
                    await send(id=frame["id"], result=adapter.permission_response(frame.get("params")))
                else:
                    await send(id=frame["id"], error={"code": -32601, "message": "Unsupported client method"})
            elif incoming:
                adapter.notification(incoming, frame.get("params", {}), session_id)
                if incoming == "session/update":
                    update_params = frame.get("params", {})
                    update = update_params.get("update", {})
                    if (
                        on_update is not None
                        and session_id
                        and update_params.get("sessionId") == session_id
                    ):
                        with contextlib.suppress(Exception):
                            on_update(update)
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
                    raw_code = error.get("code") if isinstance(error, dict) else None
                    adapter_error = adapter.rpc_error(method, raw_code)
                    if adapter_error is not None:
                        raise adapter_error
                    code = raw_code if type(raw_code) is int and -(2**31) <= raw_code < 2**31 else None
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
            await adapter.after_initialize(receive)
            session_params = {"cwd": str(workspace), "mcpServers": list(mcp_servers or ())}
            additional = [str(path) for path in (additional_directories or ()) if str(path)]
            if additional:
                session_params["additionalDirectories"] = additional
            session = await request(2, "session/new", **session_params)
            adapter.after_session_new(session, session["sessionId"])
            session_id = session["sessionId"]
            prompt_id = 3
            if list_models or model_id:
                option, choices = _model_config(session)
                if list_models:
                    current = option.get("currentValue")
                    return {
                        "models": [{"id": key, "name": name} for key, name in choices.items()],
                        "default_model_id": current if isinstance(current, str) and current in choices else "",
                    }
                if model_id not in choices or not isinstance(option.get("id"), str):
                    raise ACPFailure("adapter_rpc", "model_unavailable", adapter.model_unavailable_message)
                if option.get("currentValue") != model_id:
                    selected = await request(
                        3, "session/set_config_option", sessionId=session_id, configId=option["id"], value=model_id,
                    )
                    if _model_config(selected)[0].get("currentValue") != model_id:
                        raise ACPFailure(
                            "adapter_rpc", "model_unavailable", adapter.model_selection_failed_message,
                        )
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
