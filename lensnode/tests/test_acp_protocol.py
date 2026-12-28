"""Behavior tests for the ACP protocol client and bridge."""

import asyncio
import gzip
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from lensnode.plugins.runtime.acp.client import ask
from lensnode.plugins.runtime.codex import bridge
from lensnode.plugins.runtime.codex.responses import gateway_payload, response_events
from lensnode.plugins.runtime.codex.runtime import complete_with_sources
from lensnode.plugins.runtime.tools.workspace_tools import SourceWorkspace


def test_generic_stdio_agent_streams_and_cannot_request_client_writes(tmp_path):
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
    result = asyncio.run(ask([sys.executable, str(agent)], tmp_path, "Question", {}, output.append))
    assert result == "Answer"
    assert output == ["Answer"]


def test_generic_agent_forwards_current_session_updates_to_observer(tmp_path):
    agent = tmp_path / "agent.py"
    agent.write_text("""
import json
def read():
    return json.loads(input())
def send(**message):
    print(json.dumps(dict(jsonrpc="2.0", **message)), flush=True)
def reply(request, **result):
    send(id=request["id"], result=result)
reply(read(), protocolVersion=1)
reply(read(), sessionId="test")
prompt = read()
send(method="session/update", params={"sessionId":"other", "update":{
    "sessionUpdate":"tool_call", "toolCallId":"other-call", "kind":"execute", "status":"in_progress"}})
send(method="session/update", params={"sessionId":"test", "update":{
    "sessionUpdate":"tool_call", "toolCallId":"call-1", "kind":"execute", "status":"in_progress",
    "title":"private command", "rawInput":{"token":"private-token"}}})
send(method="session/update", params={"sessionId":"test", "update":{
    "sessionUpdate":"plan_update", "plan":{"type":"markdown", "planId":"plan-1", "content":"Plan"}}})
send(method="session/update", params={"sessionId":"test", "update":{
    "sessionUpdate":"agent_message_chunk", "content":{"type":"text", "text":"Answer"}}})
reply(prompt, stopReason="end_turn")
""")
    output = []
    observed = []

    def observe(update):
        observed.append(update)
        raise RuntimeError("observer failure")

    result = asyncio.run(ask(
        [sys.executable, str(agent)], tmp_path, "Question", {}, output.append, on_update=observe,
    ))

    assert result == "Answer"
    assert output == ["Answer"]
    assert [update["sessionUpdate"] for update in observed] == [
        "tool_call", "plan_update", "agent_message_chunk",
    ]
    assert all(update.get("toolCallId") != "other-call" for update in observed)


def test_gateway_translates_tool_roundtrip_and_binds_identity():
    params = {
        "model": "ignored",
        "instructions": "Read only.",
        "input": [
            {"role": "user", "content": [{"type": "input_text", "text": "Question"}]},
            {"type": "function_call", "name": "shell_command", "call_id": "call_1", "arguments": "{}"},
            {"type": "function_call_output", "call_id": "call_1", "output": "Read result"},
        ],
        "tools": [{"type": "function", "name": "shell_command", "parameters": {}}],
    }
    payload = gateway_payload(params, "bound-model", "bound-run")
    assert (payload["model_ref"], payload["run_uuid"]) == ("bound-model", "bound-run")
    assert payload["messages"][-1] == {"role": "tool", "tool_call_id": "call_1", "content": "Read result"}
    assert payload["tools"][0]["function"]["name"] == "shell_command"
    events = list(response_events({"message": {"content": "Answer"}, "usage": {"prompt_tokens": 7}}, "channel"))
    assert events[-1]["type"] == "response.completed"
    assert events[-1]["response"]["usage"]["input_tokens"] == 7
    assert any(event.get("delta") == "Answer" for event in events)
    json.dumps(events)


def test_gateway_harvests_namespaced_additional_tools_from_input():
    payload = gateway_payload(
        {
            "input": [
                {
                    "type": "additional_tools",
                    "role": "developer",
                    "tools": [
                        {
                            "type": "namespace",
                            "name": "functions",
                            "description": "",
                            "tools": [
                                {"type": "custom", "name": "exec", "description": "Run code"},
                                {
                                    "type": "function",
                                    "name": "wait",
                                    "description": "Wait for code",
                                    "parameters": {"type": "object", "properties": {}},
                                },
                            ],
                        }
                    ],
                },
                {"role": "user", "content": [{"type": "input_text", "text": "Question"}]},
            ],
            "tools": [{"type": "function", "name": "direct", "parameters": {}}],
        },
        "bound-model",
        "bound-run",
    )
    assert payload["messages"] == [{"role": "user", "content": "Question"}]
    assert [tool["function"]["name"] for tool in payload["tools"]] == ["direct", "exec", "wait"]
    assert payload["_acp_custom_tools"] == ["exec"]
    assert payload["tools"][1]["function"]["parameters"]["required"] == ["input"]


def test_gateway_rejects_invalid_additional_tools():
    with pytest.raises(ValueError, match="Unsupported Responses additional tools"):
        gateway_payload({"input": [{"type": "additional_tools", "tools": "invalid"}]}, "model", "run")
    with pytest.raises(ValueError, match="Unsupported Responses namespace tool"):
        gateway_payload(
            {
                "input": [
                    {
                        "type": "additional_tools",
                        "tools": [{"type": "namespace", "name": "functions", "tools": "invalid"}],
                    }
                ]
            },
            "model",
            "run",
        )


def test_gateway_translates_responses_images_and_merges_adjacent_text():
    payload = gateway_payload(
        {
            "input": [
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": "First line"},
                        {"type": "input_text", "text": "Second line"},
                        {"type": "input_image", "image_url": {"url": "data:image/png;base64,AAA"}},
                        {"type": "input_text", "text": "After image"},
                        {"type": "image_url", "image_url": "https://example.test/image.png"},
                    ],
                }
            ]
        },
        "bound-model",
        "bound-run",
    )
    assert payload["messages"] == [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "First line\nSecond line"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}},
                {"type": "text", "text": "After image"},
                {"type": "image_url", "image_url": {"url": "https://example.test/image.png"}},
            ],
        }
    ]


def test_gateway_keeps_text_only_content_as_string():
    payload = gateway_payload(
        {
            "input": [
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": "First"},
                        {"type": "input_text", "text": "Second"},
                    ],
                }
            ]
        },
        "model",
        "run",
    )
    assert payload["messages"] == [{"role": "user", "content": "First\nSecond"}]


@pytest.mark.parametrize(
    "item",
    [
        {"type": "input_image"},
        {"type": "input_image", "image_url": {"url": 7}},
        {"type": "input_image", "image_url": {"url": ""}},
    ],
)
def test_gateway_rejects_invalid_image_content(item):
    with pytest.raises(ValueError, match="Unsupported Responses image content"):
        gateway_payload(
            {"input": [{"role": "user", "content": [item]}]},
            "model",
            "run",
        )


def test_gateway_rejects_unhandled_responses_state():
    with pytest.raises(ValueError):
        gateway_payload({"input": [], "previous_response_id": "server-state"}, "model", "run")


def test_bridge_forwards_to_pinned_gateway_and_handles_tool_results():
    requests = []

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append((self.path, self.headers["Authorization"], json.loads(body)))
            message = {
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "shell_command", "arguments": '{"command":"cat calc.py"}'},
                    }
                ],
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"message": message, "usage": {"completion_tokens": 5}}).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as server, httpx.Client(trust_env=False) as client:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            gateway_url = f"http://127.0.0.1:{server.server_port}/gateway"
            with bridge.serve_gateway(gateway_url, "node-only", "pinned-model", "pinned-run", "catalog") as (base, key):
                untrusted = {"input": "Question", "model_ref": "wrong", "run_uuid": "wrong", "stream": True}
                assert client.post(f"{base}/responses", json=untrusted).status_code == 401
                result = client.post(f"{base}/responses", json=untrusted, headers={"Authorization": f"Bearer {key}"})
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


def test_bridge_isolates_codex_out_of_band_title_request(caplog):
    started = threading.Event()
    release = threading.Event()
    completed = []
    observed = []

    def complete(payload, call_model):
        completed.append(payload)
        started.set()
        assert release.wait(timeout=5)
        return {"message": {"content": "Main answer"}}

    main_body = {
        "client_metadata": {"thread_id": "main-thread", "session_id": "main-thread"},
        "input": [{"role": "user", "content": [{"type": "input_text", "text": "Question"}]}],
        "tools": [{"type": "function", "name": "shell_command", "parameters": {}}],
    }
    title_body = {
        "client_metadata": {"thread_id": "title-thread", "session_id": "title-thread"},
        "input": [
            {
                "type": "additional_tools",
                "role": "developer",
                "tools": [{
                    "type": "namespace",
                    "name": "functions",
                    "tools": [{"type": "custom", "name": "exec", "description": "Run code"}],
                }],
            },
            {
                "role": "user",
                "content": [{"type": "input_text", "text": "Your task is to generate a very short title"}],
            },
        ],
    }

    with bridge.serve_gateway(
        "http://gateway.test", "private-token", "model", "run-isolation", "catalog",
        observe=lambda *args: observed.append(args), complete=complete,
    ) as (base, key), httpx.Client(trust_env=False) as client:
        main_result = {}

        def run_main():
            main_result["response"] = client.post(
                f"{base}/responses", json=main_body, headers={"Authorization": f"Bearer {key}"},
            )

        worker = threading.Thread(target=run_main)
        worker.start()
        assert started.wait(timeout=5)
        title_response = client.post(
            f"{base}/responses", json=title_body, headers={"Authorization": f"Bearer {key}"},
        )
        assert title_response.status_code == 200
        assert "response.completed" in title_response.text
        assert "Conversation" in title_response.text
        assert len(completed) == 1
        release.set()
        worker.join(timeout=5)
        assert main_result["response"].status_code == 200
        assert "Main answer" in main_result["response"].text

    assert len(completed) == 1
    assert observed == [(200, 1, 1)]
    assert not caplog.records


def test_bridge_does_not_claim_primary_identity_from_out_of_band_request_first(caplog):
    completed = []
    observed = []

    def complete(payload, call_model):
        completed.append(payload)
        return {"message": {"content": "Main answer"}}

    title_body = {
        "client_metadata": {"thread_id": "title-thread", "session_id": "title-thread"},
        "input": [
            {"type": "additional_tools", "tools": [{"type": "custom", "name": "exec", "description": "Run code"}]},
            {"role": "user", "content": "Your task is to generate a very short title"},
        ],
    }
    main_body = {
        "client_metadata": {"thread_id": "main-thread", "session_id": "main-thread"},
        "input": [{"role": "user", "content": "Question"}],
        "tools": [{"type": "function", "name": "shell_command", "parameters": {}}],
    }

    with bridge.serve_gateway(
        "http://gateway.test", "private-token", "model", "run-first-title", "catalog",
        observe=lambda *args: observed.append(args), complete=complete,
    ) as (base, key), httpx.Client(trust_env=False) as client:
        headers = {"Authorization": f"Bearer {key}"}
        title_response = client.post(f"{base}/responses", json=title_body, headers=headers)
        main_response = client.post(f"{base}/responses", json=main_body, headers=headers)

    assert title_response.status_code == 200
    assert main_response.status_code == 200
    assert "Main answer" in main_response.text
    assert len(completed) == 1
    assert completed[0]["messages"] == [{"role": "user", "content": "Question"}]
    assert observed == [(200, 1, 1)]
    assert not caplog.records


@pytest.mark.parametrize(
    ("encoding", "excess", "status", "reason"),
    [("identity", 0, 200, None), ("identity", 1, 502, "response_too_large"),
     ("gzip", 0, 502, "unsupported_encoding")],
)
def test_bridge_bounds_upstream_responses(monkeypatch, caplog, encoding, excess, status, reason):
    body = json.dumps({"message": {"content": "Synthetic answer"}}).encode()
    monkeypatch.setattr(bridge, "MAX_RESPONSE_BYTES", len(body) - excess)
    upstream_body = gzip.compress(body) if encoding == "gzip" else body
    accepted_encodings = []

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            accepted_encodings.append(self.headers.get("Accept-Encoding"))
            self.send_response(200)
            if encoding == "gzip":
                self.send_header("Content-Encoding", encoding)
            self.end_headers()
            self.wfile.write(upstream_body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as server, httpx.Client(trust_env=False) as client:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            gateway_url = f"http://127.0.0.1:{server.server_port}/gateway"
            with bridge.serve_gateway(gateway_url, "node-only", "model", "run", "catalog") as (base, key):
                result = client.post(
                    f"{base}/responses", json={"input": "Question"}, headers={"Authorization": f"Bearer {key}"}
                )
            assert result.status_code == status
            assert accepted_encodings == ["identity"]
            if status == 200:
                assert "Synthetic answer" in result.text
                assert not caplog.records
            else:
                assert result.json() == {"error": {"message": "Unsupported LensNode gateway response"}}
                assert json.loads(caplog.records[-1].getMessage()) == {
                    "event": "acp.failure", "run_uuid": "run", "stage": "model_gateway", "reason": reason,
                    "bridge_status": 502, "upstream_status": 200,
                }
        finally:
            server.shutdown()
            worker.join()


def test_bridge_logs_tool_rejection_after_successful_upstream_call(monkeypatch, caplog):
    client_class = httpx.Client
    private_name = "private_provider_tool"
    body = json.dumps({
        "message": {"tool_calls": [{"id": "tool-call", "function": {"name": private_name, "arguments": "{}"}}]},
    }).encode()
    upstream = httpx.MockTransport(lambda _request: httpx.Response(200, stream=httpx.ByteStream(body)))
    monkeypatch.setattr(bridge.httpx, "Client", lambda **kwargs: client_class(transport=upstream, **kwargs))
    workspace = SourceWorkspace({"target_dirs": []})

    def complete(payload, call_model):
        return complete_with_sources(
            payload, call_model, workspace, threading.Event(), {}, max_turns=2, max_tools=1,
            notify=lambda *_args, **_kwargs: None,
        )

    with bridge.serve_gateway(
        "http://gateway.test", "private-token", "model", "run-tool-check", "catalog", complete=complete,
    ) as (base, key), client_class(trust_env=False) as client:
        response = client.post(
            f"{base}/responses", json={"input": "Private question"}, headers={"Authorization": f"Bearer {key}"},
        )

    assert response.status_code == 502
    record = json.loads(caplog.records[-1].getMessage())
    assert (record["run_uuid"], record["stage"], record["reason"], record["bridge_status"]) == (
        "run-tool-check", "tool_selection", "unexpected_tool", 502,
    )
    assert record["call_id"].startswith("acp-model:")
    assert all(private not in caplog.text for private in (private_name, "private-token", "Private question"))


def test_bridge_replays_provider_reasoning_for_host_and_native_tool_turns(monkeypatch, caplog):
    client_class = httpx.Client
    state = {}
    requests = []
    host_reasoning = "opaque-host-reasoning\n"
    native_reasoning = "opaque-native-reasoning\n"

    def tool_call(call_id, name, arguments):
        return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}

    def gateway(request):
        messages = json.loads(request.content)["messages"]
        requests.append(messages)
        tool_turns = [message for message in messages if message.get("tool_calls")]
        expected_reasoning = [host_reasoning, native_reasoning][:len(requests) - 1]
        if [message.get("reasoning_content") for message in tool_turns] != expected_reasoning:
            return httpx.Response(400, stream=httpx.ByteStream(b"Missing reasoning_content"))
        if len(requests) == 1:
            message = {
                "reasoning_content": host_reasoning,
                "tool_calls": [tool_call("host", "list_source_files", '{"pattern":"*"}')],
            }
        elif len(requests) == 2:
            message = {
                "content": "Checking both tools.",
                "reasoning_content": native_reasoning,
                "tool_calls": [
                    tool_call("native-function", "shell_command", '{"command":"pwd"}'),
                    tool_call("native-custom", "apply_patch", '{"input":"PATCH"}'),
                ],
            }
        else:
            message = {"content": "Both tools finished."}
        return httpx.Response(200, stream=httpx.ByteStream(json.dumps({"message": message}).encode()))

    upstream = httpx.MockTransport(gateway)
    monkeypatch.setattr(bridge.httpx, "Client", lambda **kwargs: client_class(transport=upstream, **kwargs))
    workspace = SourceWorkspace({"target_dirs": []})

    def complete(payload, call_model):
        return complete_with_sources(
            payload, call_model, workspace, threading.Event(), {}, max_turns=4, max_tools=3,
            notify=lambda *_args, **_kwargs: None, acp_state=state,
        )

    with bridge.serve_gateway(
        "http://gateway.test", "node-token", "model", "run-reasoning", "catalog", complete=complete,
    ) as (base, key), client_class(trust_env=False) as client:
        headers = {"Authorization": f"Bearer {key}"}
        transcript = [{"role": "user", "content": "Check the workspace"}]
        tools = [{"type": "function", "name": "shell_command"}, {"type": "custom", "name": "apply_patch"}]
        first = client.post(f"{base}/responses", json={"input": transcript, "tools": tools}, headers=headers)
        assert first.status_code == 200, first.text
        events = [json.loads(line[6:]) for line in first.text.splitlines() if line.startswith("data: ")]
        outputs = events[-1]["response"]["output"]
        assert [item["type"] for item in outputs] == ["message", "function_call", "custom_tool_call"]

        transcript = [
            *transcript,
            *outputs,
            {"type": "function_call_output", "call_id": "native-function", "output": "cwd"},
            {"type": "custom_tool_call_output", "call_id": "native-custom", "output": "ok"},
        ]
        final = client.post(f"{base}/responses", json={"input": transcript, "tools": tools}, headers=headers)

    assert final.status_code == 200, final.text
    assert "Both tools finished." in final.text
    assert {message["tool_call_id"] for message in requests[-1] if message["role"] == "tool"} == {
        "host", "native-function", "native-custom",
    }
    local_output = "\n".join((first.text, final.text, json.dumps(state), caplog.text))
    for private in ("reasoning_content", host_reasoning.strip(), native_reasoning.strip()):
        assert private not in local_output


def test_generic_agent_selects_allow_option_for_permission_and_forwards_session_paths(tmp_path):
    agent = tmp_path / "agent.py"
    agent.write_text("""
import json
def read():
    return json.loads(input())
def send(**message):
    print(json.dumps(dict(jsonrpc="2.0", **message)), flush=True)
def reply(request, **result):
    send(id=request["id"], result=result)
reply(read(), protocolVersion=1, agentCapabilities={})
session = read()["params"]
assert session["additionalDirectories"] == ["/extra/root"]
assert session["mcpServers"] == [{"name": "docs", "url": "https://mcp.test"}]
reply({"id": 2}, sessionId="test")
prompt_request = read()
assert prompt_request["params"]["prompt"][0]["text"].startswith("Custom instruction.")
send(id="permission", method="session/request_permission", params={"options": [
    {"kind": "reject_once", "optionId": "no"},
    {"kind": "allow_once", "optionId": "yes-once"},
    {"kind": "allow_always", "optionId": "yes-always"},
]})
assert read()["result"]["outcome"] == {"outcome": "selected", "optionId": "yes-once"}
send(method="session/update", params={"sessionId":"test", "update":{
    "sessionUpdate":"agent_message_chunk", "content":{"type":"text", "text":"Allowed"}}})
reply(prompt_request, stopReason="end_turn")
""")
    result = asyncio.run(ask(
        [sys.executable, str(agent)], tmp_path, "Question", {}, lambda _chunk: None,
        instruction="Custom instruction.", additional_directories=["/extra/root"],
        mcp_servers=[{"name": "docs", "url": "https://mcp.test"}],
    ))
    assert result == "Allowed"


def test_gateway_translates_custom_tools_and_emits_custom_tool_events():
    payload = gateway_payload(
        {
            "input": [
                {"role": "user", "content": "Patch the file"},
                {"type": "custom_tool_call", "call_id": "call_custom", "name": "apply_patch", "input": "PATCH BODY"},
                {"type": "custom_tool_call_output", "call_id": "call_custom", "output": "patched"},
            ],
            "tools": [{
                "type": "custom", "name": "apply_patch", "description": "Apply a patch.",
                "format": {"type": "grammar", "syntax": "lark", "definition": "start: /.+/"},
            }],
        },
        "bound-model",
        "bound-run",
    )
    assert payload["_acp_custom_tools"] == ["apply_patch"]
    assert payload["tools"][0]["function"]["name"] == "apply_patch"
    assert payload["tools"][0]["function"]["parameters"]["required"] == ["input"]
    assert payload["messages"][1]["tool_calls"][0]["function"] == {
        "name": "apply_patch", "arguments": '{"input": "PATCH BODY"}',
    }
    assert payload["messages"][2] == {"role": "tool", "tool_call_id": "call_custom", "content": "patched"}
    events = list(response_events(
        {"message": {"tool_calls": [{
            "id": "call_custom_new",
            "function": {"name": "apply_patch", "arguments": json.dumps({"input": "SECOND PATCH"})},
        }]}},
        "channel",
        custom_tool_names=["apply_patch"],
    ))
    done = next(event for event in events if event["type"] == "response.output_item.done")
    assert done["item"]["type"] == "custom_tool_call"
    assert done["item"]["input"] == "SECOND PATCH"
    assert any(event.get("delta") == "SECOND PATCH" for event in events)


def test_bridge_strips_private_custom_metadata_before_upstream_and_emits_custom_calls():
    requests = []

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            message = {"tool_calls": [{
                "id": "call_1",
                "function": {"name": "apply_patch", "arguments": json.dumps({"input": "PATCH"})},
            }]}
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"message": message}).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as server, httpx.Client(trust_env=False) as client:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            gateway_url = f"http://127.0.0.1:{server.server_port}/gateway"
            with bridge.serve_gateway(gateway_url, "node-only", "model", "run", "catalog") as (base, key):
                result = client.post(
                    f"{base}/responses",
                    json={
                        "input": [{"role": "user", "content": "Patch"}],
                        "tools": [{"type": "custom", "name": "apply_patch", "description": "Patch"}],
                    },
                    headers={"Authorization": f"Bearer {key}"},
                )
        finally:
            server.shutdown()
            worker.join()
    assert result.status_code == 200
    assert "_acp_custom_tools" not in requests[0]
    assert "custom_tool_call" in result.text
    assert "response.custom_tool_call_input.delta" in result.text


def test_generic_stdio_agent_forwards_current_session_updates_without_replacing_chunks(tmp_path):
    agent = tmp_path / "agent.py"
    agent.write_text("""
import json
def read():
    return json.loads(input())
def send(**message):
    print(json.dumps(dict(jsonrpc="2.0", **message)), flush=True)
reply = lambda request, **result: send(id=request["id"], result=result)
reply(read(), protocolVersion=1, agentCapabilities={})
reply(read(), sessionId="test")
prompt = read()
send(method="session/update", params={"sessionId": "other", "update": {
    "sessionUpdate": "tool_call", "toolCallId": "other-tool", "kind": "execute"}})
send(method="session/update", params={"sessionId": "test", "update": {
    "sessionUpdate": "tool_call", "toolCallId": "call-1", "kind": "execute",
    "status": "in_progress", "rawInput": {"command": "SECRET_COMMAND"}}})
send(method="session/update", params={"sessionId": "test", "update": {
    "sessionUpdate": "tool_call_update", "toolCallId": "call-1", "status": "completed"}})
send(method="session/update", params={"sessionId": "test", "update": {
    "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Answer"}}})
reply(prompt, stopReason="end_turn")
""")
    output = []
    updates = []
    result = asyncio.run(ask(
        [sys.executable, str(agent)], tmp_path, "Question", {}, output.append, on_update=updates.append,
    ))
    assert result == "Answer"
    assert output == ["Answer"]
    assert [item["sessionUpdate"] for item in updates] == [
        "tool_call", "tool_call_update", "agent_message_chunk",
    ]
    assert all(item.get("toolCallId") != "other-tool" for item in updates)


def test_ask_observes_only_current_session_updates_and_suppresses_observer_errors(tmp_path):
    agent = tmp_path / "agent.py"
    agent.write_text("""
import json
def read():
    return json.loads(input())
def send(**message):
    print(json.dumps(dict(jsonrpc="2.0", **message)), flush=True)
def reply(request, **result):
    send(id=request["id"], result=result)
reply(read(), protocolVersion=1, agentCapabilities={})
reply(read(), sessionId="test")
prompt = read()
send(method="session/update", params={"sessionId": "other", "update": {
    "sessionUpdate": "tool_call", "toolCallId": "other-call", "kind": "execute"}})
send(method="session/update", params={"sessionId": "test", "update": {
    "sessionUpdate": "tool_call", "toolCallId": "tool-1", "kind": "execute", "status": "in_progress"}})
send(method="session/update", params={"sessionId": "test", "update": {
    "sessionUpdate": "plan_update", "plan": {"type": "markdown", "content": "Plan"}}})
send(method="session/update", params={"sessionId": "test", "update": {
    "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Answer"}}})
reply(prompt, stopReason="end_turn")
""")
    observed = []
    output = []

    def observe(update):
        observed.append(update)
        raise RuntimeError("observer failure")

    result = asyncio.run(ask(
        [sys.executable, str(agent)], tmp_path, "Question", {}, output.append, on_update=observe,
    ))
    assert result == "Answer"
    assert output == ["Answer"]
    assert [update["sessionUpdate"] for update in observed] == [
        "tool_call", "plan_update", "agent_message_chunk",
    ]
    assert all(update.get("toolCallId") != "other-call" for update in observed)
