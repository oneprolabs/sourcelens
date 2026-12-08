"""Behavior tests for the isolated ACP PoC."""

import asyncio
import gzip
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from lensnode.acp_poc import bridge
from lensnode.acp_poc.client import ask
from lensnode.acp_poc.responses import gateway_payload, response_events


def test_generic_stdio_agent_streams_and_cannot_request_client_writes(
    tmp_path,
):
    agent = tmp_path / "agent.py"
    agent.write_text("""
import asyncio
import json
import sys
def read():
    return json.loads(input())
def send(**message):
    print(json.dumps(dict(jsonrpc="2.0", **message)), flush=True)
def reply(request, **result):
    send(id=request["id"], result=result)
reply(read(), protocolVersion=1, agentCapabilities={})
reply(read(), sessionId="test")
prompt = read()
assert prompt["params"]["prompt"][0]["text"].endswith("Question")
send(id="write", method="fs/write_text_file", params={"path": "test"})
assert read()["error"]["code"] == -32601
send(id="permission", method="session/request_permission", params={})
assert read()["result"]["outcome"]["outcome"] == "cancelled"
send(method="session/update", params={"sessionId":"other", "update":{
    "sessionUpdate":"agent_message_chunk", "content":{"type":"text", "text":"wrong"}}})
send(method="session/update", params={"sessionId":"test", "update":{
    "sessionUpdate":"agent_message_chunk", "content":{"type":"text", "text":"Answer"}}})
reply(prompt, stopReason="end_turn")
""")
    output = []
    result = asyncio.run(
        ask(
            [sys.executable, str(agent)],
            tmp_path,
            "Question",
            {},
            output.append,
        )
    )
    assert result == "Answer"
    assert output == ["Answer"]


def test_gateway_translates_tool_roundtrip_and_binds_identity():
    params = {
        "model": "ignored",
        "instructions": "Read only.",
        "input": [
            {
                "role": "user",
                "content": [{"type": "input_text", "text": "Question"}],
            },
            {
                "type": "function_call",
                "name": "shell_command",
                "call_id": "call_1",
                "arguments": "{}",
            },
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": "Read result",
            },
        ],
        "tools": [
            {"type": "function", "name": "shell_command", "parameters": {}}
        ],
    }
    payload = gateway_payload(params, "bound-model", "bound-run")
    assert (payload["model_ref"], payload["run_uuid"]) == (
        "bound-model",
        "bound-run",
    )
    assert payload["messages"][-1] == {
        "role": "tool",
        "tool_call_id": "call_1",
        "content": "Read result",
    }
    assert payload["tools"][0]["function"]["name"] == "shell_command"
    events = list(
        response_events(
            {"message": {"content": "Answer"}, "usage": {"prompt_tokens": 7}},
            "poc",
        )
    )
    assert events[-1]["type"] == "response.completed"
    assert events[-1]["response"]["usage"]["input_tokens"] == 7
    assert any(event.get("delta") == "Answer" for event in events)
    json.dumps(events)


def test_gateway_rejects_unhandled_responses_state():
    with pytest.raises(ValueError):
        gateway_payload(
            {"input": [], "previous_response_id": "server-state"},
            "model",
            "run",
        )


def test_bridge_forwards_to_pinned_gateway_and_handles_tool_results():
    requests = []

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append(
                (self.path, self.headers["Authorization"], json.loads(body))
            )
            message = {
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "shell_command",
                            "arguments": '{"command":"cat calc.py"}',
                        },
                    }
                ],
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {"message": message, "usage": {"completion_tokens": 5}}
                ).encode()
            )

    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as server,
        httpx.Client(trust_env=False) as client,
    ):
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            gateway_url = f"http://127.0.0.1:{server.server_port}/gateway"
            with bridge.serve_gateway(
                gateway_url,
                "node-only",
                "pinned-model",
                "pinned-run",
                "catalog",
            ) as (base, key):
                untrusted = {
                    "input": "Question",
                    "model_ref": "wrong",
                    "run_uuid": "wrong",
                    "stream": True,
                }
                assert (
                    client.post(
                        f"{base}/responses", json=untrusted
                    ).status_code
                    == 401
                )
                result = client.post(
                    f"{base}/responses",
                    json=untrusted,
                    headers={"Authorization": f"Bearer {key}"},
                )
            assert result.status_code == 200
            assert "response.function_call_arguments.delta" in result.text
            assert "call_1" in result.text
            assert "node-only" not in result.text
            assert requests == [
                (
                    "/gateway",
                    "Bearer node-only",
                    {
                        "model_ref": "pinned-model",
                        "run_uuid": "pinned-run",
                        "return_message": True,
                        "messages": [{"role": "user", "content": "Question"}],
                    },
                )
            ]
        finally:
            server.shutdown()
            worker.join()


@pytest.mark.parametrize("encoding", ["identity", "gzip"])
def test_bridge_rejects_oversized_or_encoded_upstream_replies(
    monkeypatch, encoding
):
    monkeypatch.setattr(
        bridge, "MAX_RESPONSE_BYTES", 100 if encoding == "identity" else 1024
    )
    body = json.dumps({"message": {"content": "x" * 150}}).encode()
    if encoding == "gzip":
        body = gzip.compress(body)

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            self.send_response(200)
            self.send_header("Content-Encoding", encoding)
            self.end_headers()
            self.wfile.write(body)

    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as server,
        httpx.Client(trust_env=False) as client,
    ):
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            gateway_url = f"http://127.0.0.1:{server.server_port}/gateway"
            with bridge.serve_gateway(
                gateway_url, "node-only", "model", "run", "catalog"
            ) as (base, key):
                result = client.post(
                    f"{base}/responses",
                    json={"input": "Question"},
                    headers={"Authorization": f"Bearer {key}"},
                )
            assert result.status_code == 502
            assert result.json() == {
                "error": {"message": "Unsupported LensNode gateway response"}
            }
        finally:
            server.shutdown()
            worker.join()
