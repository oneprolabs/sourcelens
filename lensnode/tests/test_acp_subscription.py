"""Verify the tenant subscription ACP handshake and keep it separate from the gateway."""

import asyncio
import sys
import threading
from types import SimpleNamespace
from uuid import uuid4

import pytest

from lensnode import runtime_registry
from lensnode.plugins.runtime.acp.client import ask
from lensnode.plugins.runtime.acp.diagnostics import ACPFailure
from lensnode.plugins.runtime.codex import subscription as acp_subscription
from lensnode.plugins.runtime.codex.adapter import ACPSubscriptionAuthRequired, CodexACPAdapter


def test_subscription_keeps_https_proxy_without_platform_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:7890")
    monkeypatch.setenv("NO_PROXY", "localhost")
    monkeypatch.setenv("OPENAI_API_KEY", "platform-test-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://gateway.example")

    env = acp_subscription.subscription_env(tmp_path, tmp_path)

    assert env["HTTPS_PROXY"] == "http://proxy.example:7890"
    assert env["NO_PROXY"] == "localhost"
    assert "OPENAI_API_KEY" not in env
    assert "OPENAI_BASE_URL" not in env


@pytest.mark.parametrize("account", ["ChatGPT Plus", "OpenAI API key", "Custom model gateway", "none"])
def test_subscription_preflights_account_before_opening_session(tmp_path, account):
    adapter = tmp_path / "adapter.py"
    received = tmp_path / "session.opened"
    adapter.write_text("""
import json
import sys
from pathlib import Path

def send(**fields):
    print(json.dumps(dict(jsonrpc="2.0", **fields)), flush=True)

init = json.loads(input())
send(id=init["id"], result={"protocolVersion": 1})
label = sys.argv[1]
status = {"state": "unauthenticated"} if label == "none" else {
    "state": "authenticated", "accounts": [{"label": label, "active": True}]
}
send(method="_auth/status_update", params={"authStatus": status})
session = json.loads(input())
Path(sys.argv[2]).touch()
assert session["method"] == "session/new"
assert session["params"]["mcpServers"] == []
send(id=session["id"], result={"sessionId": "fresh"})
prompt = json.loads(input())
send(id="approval", method="session/request_permission", params={
    "options": [{"kind": "allow_once", "optionId": "allow"}],
})
assert json.loads(input())["result"] == {"outcome": {"outcome": "cancelled"}}
send(method="session/update", params={"sessionId": "fresh", "update": {
    "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Answer"},
}})
send(id=prompt["id"], result={"stopReason": "end_turn"})
""")
    output = []
    run = ask(
        [sys.executable, str(adapter), account, str(received)], tmp_path, "Question",
        acp_subscription.subscription_env(tmp_path, tmp_path), output.append,
        adapter=CodexACPAdapter(require_auth=True),
    )
    if account == "ChatGPT Plus":
        assert asyncio.run(run) == "Answer"
        assert received.exists()
        assert output == ["Answer"]
    else:
        with pytest.raises(ACPSubscriptionAuthRequired):
            asyncio.run(run)
        assert not received.exists()


def test_subscription_node_refuses_platform_legacy_resume_and_old_authorization(tmp_path, monkeypatch):
    authorization = str(uuid4())
    config = SimpleNamespace(
        acp_subscription_id=authorization, acp_agent_path=sys.executable, agent_version="release-1",
    )
    monkeypatch.setattr(runtime_registry, "subscription_home", lambda _: tmp_path)
    node_uuid = str(uuid4())
    command = {
        "type": "run_start_v2", "task": "general_chat", "tenant_uuid": str(uuid4()),
        "agent_runtime": {
            "runtime_id": "codex", "task": "general_chat", "profile": "interactive", "api_version": 2,
            "revision": "release-1", "model_mode": "instance_managed", "features": [],
            "connection_ref": str(uuid4()), "connection_version": 1, "target_node_uuid": node_uuid,
            "subscription_authorization": {"authorization_id": authorization, "node_uuid": node_uuid},
        },
    }
    runtime_registry.verify_runtime_contract(command, config, "codex")
    for invalid in (
        {},
        {**command, "agent_model_ref": str(uuid4())},
        {**command, "resume": True},
        {**command, "agent_runtime": {
            **command["agent_runtime"], "subscription_authorization": {"authorization_id": str(uuid4())},
        }},
        {**command, "agent_runtime": {**command["agent_runtime"], "model_mode": "platform_managed"}},
    ):
        with pytest.raises(runtime_registry.RuntimeSelectionError):
            runtime_registry.verify_runtime_contract(invalid, config, "codex")


def test_codex_catalog_is_reported_and_model_is_selected_before_prompt(tmp_path):
    adapter = tmp_path / "adapter.py"
    adapter.write_text("""
import json

def read():
    return json.loads(input())

def send(**fields):
    print(json.dumps(dict(jsonrpc="2.0", **fields)), flush=True)

def config(current):
    return [{"id": "model", "type": "select", "category": "model", "currentValue": current,
             "options": [{"value": "default-model", "name": "Default"},
                         {"value": "other-model", "name": "Other"}]}]

send(id=read()["id"], result={"protocolVersion": 1})
send(method="_auth/status_update", params={"authStatus": {
    "state": "authenticated", "accounts": [{"label": "ChatGPT Plus", "active": True}],
}})
send(id=read()["id"], result={"sessionId": "fresh", "configOptions": config("default-model")})
change = read()
assert change["method"] == "session/set_config_option" and change["params"]["value"] == "other-model"
send(id=change["id"], result={"configOptions": config("other-model")})
prompt = read()
assert prompt["method"] == "session/prompt"
send(method="session/update", params={"sessionId": "fresh", "update": {
    "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Selected"},
}})
send(id=prompt["id"], result={"stopReason": "end_turn"})
""")
    def request(**kwargs):
        return asyncio.run(ask(
            [sys.executable, str(adapter)], tmp_path, "Question",
            acp_subscription.subscription_env(tmp_path, tmp_path), lambda _: None,
            adapter=CodexACPAdapter(require_auth=True), **kwargs,
        ))

    assert request(list_models=True) == {
        "models": [{"id": "default-model", "name": "Default"}, {"id": "other-model", "name": "Other"}],
        "default_model_id": "default-model",
    }
    assert request(model_id="other-model") == "Selected"
    with pytest.raises(ACPFailure, match="selected Codex model is unavailable"):
        request(model_id="not-reported")


def test_subscription_runtime_emits_model_and_tool_trajectory_events(tmp_path, monkeypatch):
    import threading

    from lensnode.plugins.runtime.codex import runtime as acp_runtime
    from lensnode.plugins.runtime.codex.subscription import ACPSubscriptionModelUnavailable, ACPSubscriptionUnavailable

    config = SimpleNamespace(
        acp_agent_path=sys.executable,
        acp_subscription_home=str(tmp_path),
        acp_subscription_id=str(uuid4()),
        token="slv2.private",
    )
    monkeypatch.setattr(acp_subscription, "subscription_home", lambda _config: tmp_path)
    command = {
        "run_uuid": "subscription-run",
        "question": "Question",
        "history": [],
        "agent_runtime": {"subscription_model_id": "gpt-test"},
    }
    seen = {}

    async def fake_ask(_command, _workspace, _prompt, _env, emit, **kwargs):
        seen.update(kwargs)
        on_update = kwargs["on_update"]
        on_update({
            "sessionUpdate": "tool_call", "toolCallId": "tool-1", "kind": "execute",
            "title": "cat /private/PRIVATE_FILE", "status": "in_progress",
            "rawInput": {"command": "PRIVATE_COMMAND"},
        })
        on_update({"sessionUpdate": "tool_call_update", "toolCallId": "tool-1", "status": "completed"})
        emit("Answer")
        return "Answer"

    monkeypatch.setattr(acp_subscription, "ask", fake_ask)
    output = []
    progress = []
    result = asyncio.run(acp_subscription.answer_subscription(
        config,
        command,
        emit_output=output.append,
        on_activity=lambda: None,
        emit_progress=lambda message, detail: progress.append((message, detail)),
    ))
    assert result["answer"] == "Answer"
    assert output == ["Answer"]
    assert isinstance(seen["adapter"], CodexACPAdapter)
    assert seen["adapter"].require_auth is True
    assert seen["model_id"] == "gpt-test"
    events = [detail["agent_event"] for _, detail in progress]
    assert events == [
        "model.started", "tool.started", "tool.completed", "model.completed",
    ]
    starts = [detail for event, detail in (
        (item["agent_event"], item) for _, item in progress
    ) if event.endswith(".started")]
    assert len({detail["call_id"] for detail in starts}) == 2
    completed = [
        (item["agent_event"], item["call_id"]) for _, item in progress
        if item["agent_event"].endswith(".completed")
    ]
    assert completed == [
        ("tool.completed", "tool-1"),
        ("model.completed", [detail["call_id"] for detail in starts if detail["agent_event"] == "model.started"][0]),
    ]
    assert "PRIVATE" not in repr(progress)
    assert "cat " not in repr(progress)

    async def fail_ask(_command, _workspace, _prompt, _env, emit, **kwargs):
        kwargs["on_update"]({
            "sessionUpdate": "tool_call", "toolCallId": "open", "kind": "execute", "status": "in_progress",
        })
        raise ACPFailure("adapter_rpc", "model_unavailable", "The selected Codex model is unavailable")

    monkeypatch.setattr(acp_subscription, "ask", fail_ask)
    failed = []
    with pytest.raises(ACPSubscriptionModelUnavailable, match="The selected Codex model is unavailable"):
        asyncio.run(acp_subscription.answer_subscription(
            config, command, emit_output=lambda _chunk: None, on_activity=lambda: None,
            emit_progress=lambda message, detail: failed.append(detail["agent_event"]),
        ))
    assert failed == ["model.started", "tool.started", "tool.failed", "model.failed"]

    async def cancel_ask(_command, _workspace, _prompt, _env, emit, **kwargs):
        kwargs["on_update"]({
            "sessionUpdate": "tool_call", "toolCallId": "open-cancel", "kind": "execute", "status": "in_progress",
        })
        raise asyncio.CancelledError()

    monkeypatch.setattr(acp_subscription, "ask", cancel_ask)
    cancelled = []
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(acp_subscription.answer_subscription(
            config, command, emit_output=lambda _chunk: None, on_activity=lambda: None,
            emit_progress=lambda message, detail: cancelled.append(detail["agent_event"]),
        ))
    assert cancelled == ["model.started", "tool.started", "tool.failed", "model.failed"]

    async def unavailable_ask(*_args, **_kwargs):
        raise ACPFailure("adapter_rpc", "timeout", "ACP request timed out")

    monkeypatch.setattr(acp_subscription, "ask", unavailable_ask)
    with pytest.raises(ACPSubscriptionUnavailable, match="The personal Codex request did not complete"):
        asyncio.run(acp_subscription.answer_subscription(
            config, command, emit_output=lambda _chunk: None, on_activity=lambda: None,
        ))

    async def fake_subscription(_config, _command, *, emit_output, on_activity, emit_progress=None):
        assert emit_output is not None and on_activity is not None
        emit_progress("ACP: model.started", {"agent_event": "model.started", "call_id": "model-1"})
        return {"answer": "delegated", "samples": [], "citations": [], "token_usage": {}, "stop_reason": "end_turn"}

    monkeypatch.setattr(acp_runtime, "acp_runtime_available", lambda _config: True)
    monkeypatch.setattr(acp_runtime, "answer_subscription", fake_subscription)
    dequeued = []
    result = asyncio.run(acp_runtime.LensACPRuntime(config).answer(
        {**command, "agent_runtime": {"model_mode": "instance_managed"}},
        lambda message, detail: dequeued.append((message, detail)),
        lambda *_args: None,
        lambda: None,
        threading.Event(),
    ))
    assert result["answer"] == "delegated"
    assert dequeued == [("ACP: model.started", {"agent_event": "model.started", "call_id": "model-1"})]


def test_subscription_run_emits_matched_model_and_codex_tool_events(tmp_path, monkeypatch):
    import threading

    from lensnode.plugins.runtime.codex import runtime as acp_runtime

    adapter = tmp_path / "adapter.py"
    adapter.write_text(f"""#!{sys.executable}
import json
import sys

def read():
    return json.loads(input())
def send(**fields):
    print(json.dumps(dict(jsonrpc="2.0", **fields)), flush=True)
def reply(request, **result):
    send(id=request["id"], result=result)

request = read()
reply(request, protocolVersion=1)
send(method="_auth/status_update", params={{"authStatus": {{
    "state": "authenticated", "accounts": [{{"label": "ChatGPT Plus", "active": True}}],
}}}})
request = read()
assert request["method"] == "session/new"
reply(request, sessionId="fresh")
prompt = read()
assert prompt["method"] == "session/prompt"
send(method="session/update", params={{"sessionId": "fresh", "update": {{
    "sessionUpdate": "tool_call", "toolCallId": "codex-1",
    "title": "cat /private/PRIVATE_FILE", "kind": "execute", "status": "in_progress",
    "rawInput": {{"command": "cat /private/PRIVATE_FILE"}}, "rawOutput": {{"stdout": "PRIVATE_OUTPUT"}},
}}}})
send(method="session/update", params={{"sessionId": "fresh", "update": {{
    "sessionUpdate": "tool_call_update", "toolCallId": "codex-1", "status": "completed",
    "rawOutput": {{"stdout": "PRIVATE_OUTPUT"}},
}}}})
send(method="session/update", params={{"sessionId": "fresh", "update": {{
    "sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": "Answer"}},
}}}})
reply(prompt, stopReason="end_turn")
""")
    adapter.chmod(0o755)
    monkeypatch.setattr(acp_subscription, "subscription_home", lambda _config: tmp_path)
    monkeypatch.setattr(acp_runtime, "acp_runtime_available", lambda _config: True)
    config = SimpleNamespace(acp_agent_path=str(adapter))
    command = {
        "task": "general_chat", "question": "Question", "run_uuid": "subscription-run",
        "agent_runtime": {"model_mode": "instance_managed", "subscription_model_id": ""},
        "remaining_run_timeout_s": 30,
    }
    progress = []
    output = []
    result = asyncio.run(acp_runtime.LensACPRuntime(config).answer(
        command,
        lambda message, detail: progress.append((message, detail)),
        output.append,
        lambda: None,
        threading.Event(),
    ))

    assert result["answer"] == "Answer"
    assert output == ["Answer"]
    events = [(detail["agent_event"], detail) for _message, detail in progress]
    assert [event for event, _detail in events] == [
        "model.started", "tool.started", "tool.completed", "model.completed",
    ]
    model_start = events[0][1]["call_id"]
    tool_start = events[1][1]["call_id"]
    assert model_start.startswith("acp-subscription-model:")
    assert tool_start == "codex-1"
    assert events[1][1] == {"agent_event": "tool.started", "call_id": "codex-1", "name": "execute", "kind": "execute"}
    assert events[2][1]["call_id"] == tool_start
    assert events[2][1]["status"] == "completed"
    assert events[3][1]["call_id"] == model_start
    assert events[3][1]["duration_ms"] >= 0
    assert all(secret not in repr(progress) for secret in ("PRIVATE", "/private"))


def test_subscription_failure_and_cancellation_close_open_tool_spans(tmp_path, monkeypatch):
    import threading

    from lensnode.plugins.runtime.codex import runtime as acp_runtime

    adapter = tmp_path / "adapter.py"
    adapter.write_text(f"""#!{sys.executable}
import json

def read():
    return json.loads(input())
def send(**fields):
    print(json.dumps(dict(jsonrpc="2.0", **fields)), flush=True)
def reply(request, **result):
    send(id=request["id"], result=result)

request = read()
reply(request, protocolVersion=1)
send(method="_auth/status_update", params={{"authStatus": {{
    "state": "authenticated", "accounts": [{{"label": "ChatGPT Plus", "active": True}}],
}}}})
request = read()
reply(request, sessionId="fresh")
prompt = read()
send(method="session/update", params={{"sessionId": "fresh", "update": {{
    "sessionUpdate": "tool_call", "toolCallId": "open-tool", "kind": "execute", "status": "in_progress",
}}}})
send(id=prompt["id"], error={{"code": -32603, "message": "PRIVATE_ERROR"}})
""")
    adapter.chmod(0o755)
    monkeypatch.setattr(acp_subscription, "subscription_home", lambda _config: tmp_path)
    monkeypatch.setattr(acp_runtime, "acp_runtime_available", lambda _config: True)
    config = SimpleNamespace(acp_agent_path=str(adapter))
    command = {
        "task": "general_chat", "question": "Question", "run_uuid": "subscription-fail",
        "agent_runtime": {"model_mode": "instance_managed", "subscription_model_id": ""},
        "remaining_run_timeout_s": 30,
    }
    progress = []
    with pytest.raises(acp_subscription.ACPSubscriptionUnavailable, match="The personal Codex request did not complete"):
        asyncio.run(acp_runtime.LensACPRuntime(config).answer(
            command,
            lambda message, detail: progress.append((message, detail)),
            lambda *_args: None,
            lambda: None,
            threading.Event(),
        ))
    details = [detail for _message, detail in progress]
    assert [detail["agent_event"] for detail in details] == [
        "model.started", "tool.started", "tool.failed", "model.failed",
    ]
    assert details[1]["call_id"] == details[2]["call_id"] == "open-tool"
    assert details[2]["status"] == "interrupted"
    assert details[0]["call_id"] == details[3]["call_id"]
    assert "PRIVATE_ERROR" not in repr(progress)

    async def cancel_ask(*_args, **kwargs):
        kwargs["on_update"]({
            "sessionUpdate": "tool_call", "toolCallId": "cancel-tool", "kind": "execute", "status": "in_progress",
        })
        raise asyncio.CancelledError()

    monkeypatch.setattr(acp_subscription, "ask", cancel_ask)
    cancelled = []
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(acp_subscription.answer_subscription(
            config, command,
            emit_output=lambda *_args: None,
            on_activity=lambda: None,
            emit_progress=lambda message, detail: cancelled.append(detail),
        ))
    assert [detail["agent_event"] for detail in cancelled] == [
        "model.started", "tool.started", "tool.failed", "model.failed",
    ]
    assert cancelled[1]["call_id"] == cancelled[2]["call_id"] == "cancel-tool"
