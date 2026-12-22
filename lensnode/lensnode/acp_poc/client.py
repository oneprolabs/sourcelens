"""Minimal ACP v1 stdio client, independent of model transport."""

import asyncio
import contextlib
import json
import os
import signal

from .diagnostics import ACPFailure

STOP_REASONS = frozenset({"end_turn", "max_tokens", "max_turn_requests", "refusal", "cancelled"})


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


async def ask(
    command, workspace, question, env, emit, *, timeout=120, instruction=None,
    additional_directories=(), mcp_servers=(),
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

    async def send(**fields):
        process.stdin.write((json.dumps({"jsonrpc": "2.0", **fields}) + "\n").encode())
        await process.stdin.drain()

    async def request(request_id, method, **params):
        nonlocal rpc_method
        rpc_method = method
        await send(id=request_id, method=method, params=params)
        while line := await process.stdout.readline():
            frame = json.loads(line)
            incoming = frame.get("method")
            if incoming and "id" in frame:
                if incoming == "session/request_permission":
                    await send(id=frame["id"], result=_permission_result(frame.get("params")))
                else:
                    await send(id=frame["id"], error={"code": -32601, "message": "Unsupported client method"})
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
            elif not incoming and frame.get("id") == request_id:
                if "error" in frame:
                    error = frame["error"]
                    code = error.get("code") if isinstance(error, dict) else None
                    code = code if type(code) is int and -(2**31) <= code < 2**31 else None
                    raise ACPFailure(
                        "adapter_rpc", "rpc_error", f"ACP {method} failed (code {code})",
                        rpc_method=method, rpc_code=code,
                    )
                return frame["result"]
        raise ACPFailure(
            "adapter_rpc", "stdout_closed", f"ACP agent exited during {method}",
            rpc_method=method, exit_status=process.returncode,
        )

    try:
        async with asyncio.timeout(timeout):
            result = await request(1, "initialize", protocolVersion=1, clientCapabilities={})
            if result.get("protocolVersion") != 1:
                raise ACPFailure(
                    "adapter_rpc", "protocol_version_mismatch", "ACP agent did not negotiate v1", rpc_method=rpc_method,
                )
            session_params = {"cwd": str(workspace), "mcpServers": list(mcp_servers or ())}
            additional = [str(path) for path in (additional_directories or ()) if str(path)]
            if additional:
                session_params["additionalDirectories"] = additional
            session = await request(2, "session/new", **session_params)
            session_id = session["sessionId"]
            result = await request(
                3,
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
