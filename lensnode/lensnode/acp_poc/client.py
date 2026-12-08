"""Minimal ACP v1 stdio client, independent of model transport."""

import asyncio
import contextlib
import json
import os
import signal


async def ask(command, workspace, question, env, emit, *, timeout=120):
    """Run one text prompt, returning only the selected session's assistant output."""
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
    chunks = []
    session_id = None

    async def send(**fields):
        process.stdin.write(
            (json.dumps({"jsonrpc": "2.0", **fields}) + "\n").encode()
        )
        await process.stdin.drain()

    async def request(request_id, method, **params):
        await send(id=request_id, method=method, params=params)
        while line := await process.stdout.readline():
            frame = json.loads(line)
            incoming = frame.get("method")
            if incoming and "id" in frame:
                if incoming == "session/request_permission":
                    await send(
                        id=frame["id"],
                        result={"outcome": {"outcome": "cancelled"}},
                    )
                else:
                    await send(
                        id=frame["id"],
                        error={
                            "code": -32601,
                            "message": "Unsupported client method",
                        },
                    )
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
                    raise RuntimeError(
                        f"ACP {method} failed (code {frame['error'].get('code')})"
                    )
                return frame["result"]
        raise RuntimeError(f"ACP agent exited during {method}")

    try:
        async with asyncio.timeout(timeout):
            result = await request(
                1, "initialize", protocolVersion=1, clientCapabilities={}
            )
            if result.get("protocolVersion") != 1:
                raise RuntimeError("ACP agent did not negotiate v1")
            session = await request(
                2, "session/new", cwd=str(workspace), mcpServers=[]
            )
            session_id = session["sessionId"]
            result = await request(
                3,
                "session/prompt",
                sessionId=session_id,
                prompt=[
                    {
                        "type": "text",
                        "text": (
                            "Answer using read-only repository inspection. "
                            "Cite relative file paths and line numbers.\n\n"
                            + question
                        ),
                    }
                ],
            )
            if (
                result.get("stopReason") != "end_turn"
                or not "".join(chunks).strip()
            ):
                raise RuntimeError(
                    f"ACP prompt did not produce a complete answer ({result.get('stopReason')})"
                )
            return "".join(chunks)
    finally:
        if session_id:
            with contextlib.suppress(OSError, TimeoutError):
                async with asyncio.timeout(0.25):
                    await send(
                        method="session/cancel",
                        params={"sessionId": session_id},
                    )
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
