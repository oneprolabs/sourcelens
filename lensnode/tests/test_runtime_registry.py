"""Exercise registered runtimes through the LensNode Run boundary."""

import asyncio
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from lensnode import runtime_registry
from lensnode.executor import LensNodeExecutor
from lensnode.runtime_registry import (
    CODEX_RUNTIME,
    DEEP_AGENTS_RUNTIME,
    RuntimeCapability,
    RuntimeRegistration,
    register_runtime,
    registered_runtimes,
    unregister_runtime,
)

RUN_UUID = "00000000-0000-0000-0000-000000000101"
TENANT_UUID = "00000000-0000-0000-0000-000000000102"
THIRD_RUNTIME = "test-agent"
PERSONAL_RUNTIME = "test-subscription"


def _command(runtime_id=DEEP_AGENTS_RUNTIME, *, profile="interactive", revision="release-r1", **selection):
    """Return a minimal Run frame with the requested selection."""

    return {
        "run_uuid": RUN_UUID, "task": "general_chat", "tenant_uuid": TENANT_UUID,
        "agent_runtime": {
            "runtime_id": runtime_id, "task": "general_chat", "profile": profile,
            "api_version": 2, "revision": revision, "features": [], "model_mode": "platform_managed",
            "connection_ref": RUN_UUID, "connection_version": 1, "target_node_uuid": TENANT_UUID,
        },
        **selection,
    }


@contextmanager
def _registered_runtime(runtime_id, registration):
    """Temporarily register a runtime and restore any previous registration."""

    previous = registered_runtimes().get(runtime_id)
    if previous is not None:
        unregister_runtime(runtime_id)
    register_runtime(runtime_id, registration)
    try:
        yield
    finally:
        unregister_runtime(runtime_id)
        if previous is not None:
            register_runtime(runtime_id, previous)


@pytest.fixture
def node(tmp_path):
    """Initialize an executor with local temporary storage."""

    config = SimpleNamespace(workspace_path=str(tmp_path), request_timeout_s=30, agent_version="release-r1")
    return LensNodeExecutor(config, http_client=object(), plugin_http_pool=object())


@pytest.mark.parametrize("runtime_id", [DEEP_AGENTS_RUNTIME, CODEX_RUNTIME, THIRD_RUNTIME])
def test_run_dispatches_to_a_registered_adapter(monkeypatch, node, runtime_id):
    """A registered third adapter runs through the same tenant scope and output lifecycle."""

    class TestRuntime:
        """Capture the selected factory identity and emit a normal result."""

        def __init__(self, config, *, http_client, plugin_http_pool):
            assert config.storage_paths.tenant_uuid == TENANT_UUID
            assert http_client is node.agent.http_client
            assert plugin_http_pool is node.agent.plugin_http_pool

        async def answer(self, command, *, emit_output, **options):
            emit_output("streamed")
            return {"answer": runtime_id}

    factory_calls = []

    def factory(*args, **kwargs):
        factory_calls.append(runtime_id)
        return TestRuntime(*args, **kwargs)

    registration = RuntimeRegistration(
        runtime_id, factory, supports=(RuntimeCapability("general_chat", "interactive"),),
    )
    with _registered_runtime(runtime_id, registration):
        events = []
        asyncio.run(node.execute(_command(runtime_id), events.append))

    assert factory_calls == [runtime_id]
    assert any(frame.get("content_delta") == "streamed" for frame in events)
    assert events[-1]["type"] == "run_done"
    assert events[-1]["status"] == "done"
    assert events[-1]["final_content"] == runtime_id


@pytest.mark.parametrize("selection", [
    {"runtime_id": "not-installed"},
    {"runtime_id": None},
    {"agent_runtime": None, "use_acp": True},
])
def test_invalid_runtime_selection_fails_without_falling_back(monkeypatch, node, selection):
    """Reject missing contracts or registrations before execution."""

    async def unexpected_answer(*args, **kwargs):
        pytest.fail("unknown selection must not invoke the default runtime")

    monkeypatch.setattr(node.agent, "answer", unexpected_answer)
    events = []
    asyncio.run(node.execute(_command(**selection), events.append))

    assert len(events) == 1
    assert events[0]["type"] == "run_done"
    assert events[0]["status"] == "failed"
    assert events[0]["error"] == "RUNTIME_UNAVAILABLE"


def test_fixed_testplanit_run_uses_the_same_registry(monkeypatch, node):
    """The protected fixed executor runs through the same runtime contract."""

    async def fixed_report(command, config, **options):
        assert config.storage_paths.tenant_uuid == TENANT_UUID
        command["_deliverables"] = {"report.html": "report-id"}
        return {"answer": "Fixed report"}

    monkeypatch.setattr(runtime_registry, "testplanit_automation_available", lambda: True)
    monkeypatch.setattr(runtime_registry, "answer_testplanit_automation", fixed_report)
    events = []
    asyncio.run(node.execute(_command("testplanit-automation", profile="automation", automation_deliverables_v1=True, chatgpt_read_only_v1=True), events.append))

    assert events[-1]["status"] == "done"
    assert events[-1]["deliverable_uuids"] == ["report-id"]


def test_cancel_stops_registered_async_adapter(monkeypatch, node):
    """An async adapter opts into task cancellation so it can release its resources."""

    async def scenario():
        started = asyncio.Event()
        stopped = asyncio.Event()

        class WaitingRuntime:
            """Simulate the lifetime of an async runtime session."""

            async def answer(self, command, *, cancel_event, **options):
                started.set()
                try:
                    await asyncio.Future()
                finally:
                    assert cancel_event.is_set()
                    stopped.set()

        registration = RuntimeRegistration(
            THIRD_RUNTIME, lambda *_args, **_kwargs: WaitingRuntime(), cancel_task_on_stop=True,
            supports=(RuntimeCapability("general_chat", "interactive"),),
        )
        with _registered_runtime(THIRD_RUNTIME, registration):
            task = asyncio.create_task(node.execute(_command(runtime_id=THIRD_RUNTIME), lambda _: None))
            await asyncio.wait_for(started.wait(), timeout=2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            await asyncio.wait_for(stopped.wait(), timeout=2)
            await node.drain_pending_workers()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("revision", "profile", "restricted", "succeeds"),
    [
        ("release-r1", "interactive", False, True),
        ("release-r2", "interactive", False, False),
        ("release-r1", "interactive", True, False),
        ("release-r1", "automation", False, False),
    ],
)
def test_node_rechecks_the_versioned_runtime_before_starting(
    monkeypatch, node, revision, profile, restricted, succeeds,
):
    """A versioned frame cannot survive a replaced build or run under an unsupported policy."""

    node.agent.config.agent_version = "release-r1"

    async def answer(command, **kwargs):
        return {"answer": "Approved runtime"}

    monkeypatch.setattr(node.agent, "answer", answer)
    command = _command(revision=revision, profile=profile, chatgpt_read_only_v1=restricted)
    del command["tenant_uuid"]
    events = []
    asyncio.run(node.execute(command, events.append))

    assert events[-1]["status"] == ("done" if succeeds else "failed")
    if not succeeds:
        assert events[-1]["error"] == "RUNTIME_UNAVAILABLE"


def test_registry_rejects_duplicate_runtime_ids_and_unsupported_api_versions():
    """Registration enforces stable identifiers and the supported runtime API."""

    registration = RuntimeRegistration(
        THIRD_RUNTIME, lambda *_args, **_kwargs: object(),
        supports=(RuntimeCapability("general_chat", "interactive"),),
    )
    with _registered_runtime(THIRD_RUNTIME, registration):
        with pytest.raises(ValueError, match="already registered"):
            register_runtime(THIRD_RUNTIME, registration)
    with pytest.raises(ValueError, match="API version"):
        register_runtime(THIRD_RUNTIME, RuntimeRegistration(
            THIRD_RUNTIME, lambda *_args, **_kwargs: object(), api_version=1,
            supports=(RuntimeCapability("general_chat", "interactive"),),
        ))
    with pytest.raises(ValueError, match="Invalid runtime_id"):
        register_runtime("Invalid RUNTIME", registration)
    with pytest.raises(ValueError, match="default"):
        register_runtime(THIRD_RUNTIME, RuntimeRegistration(
            THIRD_RUNTIME, lambda *_args, **_kwargs: object(), default=True,
        ))


def test_default_runtime_comes_from_the_registration_declaration():
    """The executor and contract use a declared default instead of a runtime-name branch."""

    runtime_id, registration = runtime_registry.default_runtime()

    assert runtime_id == DEEP_AGENTS_RUNTIME
    assert registration.default is True
    assert registered_runtimes()[DEEP_AGENTS_RUNTIME] is registration


def test_describe_runtimes_isolates_a_failing_probe():
    """One broken runtime probe must not hide healthy runtimes from node hello."""

    def broken_probe(config):
        raise RuntimeError("probe exploded")

    registration = RuntimeRegistration(
        THIRD_RUNTIME, lambda *_args, **_kwargs: object(), probe=broken_probe,
        supports=(RuntimeCapability("general_chat", "interactive"),),
    )
    config = SimpleNamespace(agent_version="release-r1")
    with _registered_runtime(THIRD_RUNTIME, registration):
        entries = runtime_registry.describe_runtimes(config)

    runtime_ids = [entry["runtime_id"] for entry in entries]
    assert DEEP_AGENTS_RUNTIME in runtime_ids
    assert THIRD_RUNTIME not in runtime_ids
    assert all(entry["api_version"] == 2 for entry in entries)


def test_personal_node_uses_subscription_supports_not_runtime_id(tmp_path, monkeypatch):
    """Personal subscription advertising is driven by declared capabilities."""

    registration = RuntimeRegistration(
        PERSONAL_RUNTIME, lambda *_args, **_kwargs: object(),
        supports=(RuntimeCapability("general_chat", "interactive"),),
        subscription_supports=(
            RuntimeCapability("general_chat", "interactive", model_modes=("instance_managed",)),
        ),
    )
    config = SimpleNamespace(
        agent_version="release-r1", acp_subscription_id="authorization-1",
        acp_subscription_home=str(tmp_path), acp_agent_path="",
    )
    monkeypatch.setattr(runtime_registry, "subscription_home", lambda _: tmp_path)
    with _registered_runtime(PERSONAL_RUNTIME, registration):
        entries = {entry["runtime_id"]: entry for entry in runtime_registry.describe_runtimes(config)}

    assert PERSONAL_RUNTIME in entries
    assert DEEP_AGENTS_RUNTIME not in entries
    assert entries[PERSONAL_RUNTIME]["supports"] == [{
        "task": "general_chat", "profile": "interactive", "features": [],
        "model_modes": ["instance_managed"],
    }]


def test_verify_runtime_contract_uses_the_selected_registration_api_version(tmp_path, monkeypatch):
    """A personal subscription runtime contract is checked against its own declaration."""

    registration = RuntimeRegistration(
        PERSONAL_RUNTIME, lambda *_args, **_kwargs: object(),
        subscription_supports=(
            RuntimeCapability("general_chat", "interactive", model_modes=("instance_managed",)),
        ),
    )
    node_uuid = "00000000-0000-0000-0000-000000000201"
    authorization = "authorization-2"
    config = SimpleNamespace(
        agent_version="release-r1", acp_subscription_id=authorization,
        acp_subscription_home=str(tmp_path),
    )
    command = {
        "type": "run_start_v2", "task": "general_chat", "tenant_uuid": TENANT_UUID,
        "agent_runtime": {
            "runtime_id": PERSONAL_RUNTIME, "task": "general_chat", "profile": "interactive",
            "api_version": 2, "revision": "release-r1", "model_mode": "instance_managed", "features": [],
            "connection_ref": RUN_UUID, "connection_version": 1, "target_node_uuid": node_uuid,
            "subscription_authorization": {"authorization_id": authorization, "node_uuid": node_uuid},
        },
    }
    monkeypatch.setattr(runtime_registry, "subscription_home", lambda _: tmp_path)
    with _registered_runtime(PERSONAL_RUNTIME, registration):
        runtime_registry.verify_runtime_contract(command, config, PERSONAL_RUNTIME)
        invalid = {**command, "agent_runtime": {**command["agent_runtime"], "api_version": 1}}
        with pytest.raises(runtime_registry.RuntimeSelectionError):
            runtime_registry.verify_runtime_contract(invalid, config, PERSONAL_RUNTIME)


def test_runtime_capability_validates_and_defaults_permission_modes():
    """Capability declarations derive permission modes from their profile and model modes."""

    assert RuntimeCapability("general_chat", "interactive").permission_modes == ("interactive",)
    assert RuntimeCapability("general_chat", "automation").permission_modes == ("automation",)
    assert RuntimeCapability(
        "general_chat", "interactive", model_modes=("instance_managed",),
    ).permission_modes == ("subscription",)
    assert RuntimeCapability(
        "general_chat", "interactive", model_modes=("platform_managed", "instance_managed"),
    ).permission_modes == ("interactive", "subscription")
    with pytest.raises(ValueError, match="permission_modes"):
        RuntimeCapability("general_chat", "interactive", permission_modes=("unknown",))
    with pytest.raises(ValueError, match="permission_modes"):
        RuntimeCapability("general_chat", "interactive", permission_modes=("interactive", "interactive"))


def test_runtime_contract_rejects_undeclared_permission_mode():
    """A runtime version that does not declare a permission mode cannot run it."""

    config = SimpleNamespace(agent_version="release-r1")
    command = _command(
        runtime_id=THIRD_RUNTIME, profile="automation", automation_deliverables_v1=True,
    )
    restricted = RuntimeRegistration(
        THIRD_RUNTIME, lambda *_args, **_kwargs: object(),
        supports=(RuntimeCapability("general_chat", "automation", permission_modes=("interactive",)),),
    )
    with _registered_runtime(THIRD_RUNTIME, restricted):
        with pytest.raises(runtime_registry.RuntimeSelectionError):
            runtime_registry.verify_runtime_contract(command, config, THIRD_RUNTIME)
    accepted = RuntimeRegistration(
        THIRD_RUNTIME, lambda *_args, **_kwargs: object(),
        supports=(RuntimeCapability("general_chat", "automation"),),
    )
    with _registered_runtime(THIRD_RUNTIME, accepted):
        runtime_registry.verify_runtime_contract(command, config, THIRD_RUNTIME)


def test_executor_caches_runtime_agents_by_registration_and_config(tmp_path):
    """Repeated runs for the same tenant config reuse the selected runtime instance."""

    factory_calls = []

    class CachedRuntime:
        def __init__(self, config, *, http_client, plugin_http_pool):
            self.config = config
            self.http_client = http_client
            self.plugin_http_pool = plugin_http_pool

        async def answer(self, command, **kwargs):
            return {"answer": "cached"}

    def factory(*args, **kwargs):
        factory_calls.append((args, kwargs))
        return CachedRuntime(*args, **kwargs)

    config = SimpleNamespace(
        workspace_path=str(tmp_path), request_timeout_s=30, agent_version="release-r1",
    )
    node = LensNodeExecutor(config, http_client=object(), plugin_http_pool=object())
    registration = RuntimeRegistration(
        THIRD_RUNTIME, factory, supports=(RuntimeCapability("general_chat", "interactive"),),
    )
    with _registered_runtime(THIRD_RUNTIME, registration):
        for _ in range(2):
            events = []
            asyncio.run(node.execute(_command(THIRD_RUNTIME), events.append))
            assert events[-1]["status"] == "done"

    assert len(factory_calls) == 1
