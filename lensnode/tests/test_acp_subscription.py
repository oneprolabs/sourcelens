"""Verify the personal ACP handshake and keep it separate from the gateway."""

import asyncio
import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest

from lensnode import acp_subscription, runtime_registry
from lensnode.acp_poc.client import ACPSubscriptionAuthRequired, ask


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
        acp_subscription.subscription_env(tmp_path, tmp_path), output.append, require_chatgpt=True,
    )
    if account == "ChatGPT Plus":
        assert asyncio.run(run) == "Answer"
        assert received.exists()
        assert output == ["Answer"]
    else:
        with pytest.raises(ACPSubscriptionAuthRequired):
            asyncio.run(run)
        assert not received.exists()


def test_personal_node_refuses_platform_legacy_resume_and_old_authorization(tmp_path, monkeypatch):
    authorization = str(uuid4())
    config = SimpleNamespace(
        acp_subscription_id=authorization, acp_agent_path=sys.executable, agent_version="release-1",
    )
    monkeypatch.setattr(runtime_registry, "subscription_home", lambda _: tmp_path)
    command = {
        "type": "run_start_v2", "task": "general_chat", "tenant_uuid": str(uuid4()),
        "agent_runtime": {
            "id": "codex", "task": "general_chat", "profile": "interactive", "api_version": 1,
            "revision": "release-1", "model_mode": "instance_managed", "features": [],
        },
        "acp_subscription_v1": {"authorization_id": authorization},
    }
    runtime_registry.verify_runtime_contract(command, config, "codex")
    for invalid in (
        {},
        {**command, "agent_model_ref": str(uuid4())},
        {**command, "resume": True},
        {**command, "acp_subscription_v1": {"authorization_id": str(uuid4())}},
        {**command, "agent_runtime": {**command["agent_runtime"], "model_mode": "platform_managed"}},
    ):
        with pytest.raises(runtime_registry.RuntimeSelectionError):
            runtime_registry.verify_runtime_contract(invalid, config, "codex")
