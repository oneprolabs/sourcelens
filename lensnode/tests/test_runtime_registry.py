"""Exercise registered runtimes through the LensNode Run boundary."""

import asyncio
from types import SimpleNamespace

import pytest

from lensnode import executor as executor_module
from lensnode.executor import LensNodeExecutor
from lensnode.runtime_registry import CODEX_RUNTIME, DEEP_AGENTS_RUNTIME, RuntimeRegistration

RUN_UUID = "00000000-0000-0000-0000-000000000101"
TENANT_UUID = "00000000-0000-0000-0000-000000000102"
THIRD_RUNTIME = "test-agent"


def _command(**selection):
    """Return a minimal Run frame with the requested selection."""

    return {"run_uuid": RUN_UUID, "task": "general_chat", "tenant_uuid": TENANT_UUID, **selection}


@pytest.fixture
def node(tmp_path):
    """Initialize an executor with local temporary storage."""

    config = SimpleNamespace(workspace_path=str(tmp_path), request_timeout_s=30)
    return LensNodeExecutor(config, http_client=object(), plugin_http_pool=object())


@pytest.mark.parametrize(
    ("selection", "runtime_id"),
    [
        ({}, DEEP_AGENTS_RUNTIME),
        ({"use_acp": False}, DEEP_AGENTS_RUNTIME),
        ({"use_acp": True}, CODEX_RUNTIME),
        ({"runtime_id": CODEX_RUNTIME, "use_acp": True}, CODEX_RUNTIME),
        ({"runtime_id": THIRD_RUNTIME}, THIRD_RUNTIME),
    ],
)
def test_run_dispatches_to_a_registered_adapter(monkeypatch, node, selection, runtime_id):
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

    def factory_for(key):
        """Record which registration the executor instantiated."""

        def factory(*args, **kwargs):
            factory_calls.append(key)
            return TestRuntime(*args, **kwargs)

        return factory

    monkeypatch.setattr(executor_module, "RUNTIME_REGISTRY", {
        key: RuntimeRegistration(key, factory_for(key))
        for key in (DEEP_AGENTS_RUNTIME, CODEX_RUNTIME, THIRD_RUNTIME)
    })
    events = []
    asyncio.run(node.execute(_command(**selection), events.append))

    assert factory_calls == [runtime_id]
    assert any(frame.get("content_delta") == "streamed" for frame in events)
    assert events[-1]["type"] == "run_done"
    assert events[-1]["status"] == "done"
    assert events[-1]["final_content"] == runtime_id


@pytest.mark.parametrize("selection", [
    {"runtime_id": "not-installed"},
    {"runtime_id": None},
    {"runtime_id": CODEX_RUNTIME, "use_acp": False},
])
def test_invalid_runtime_selection_fails_without_falling_back(monkeypatch, node, selection):
    """Reject missing registrations and inconsistent compatibility fields before execution."""

    async def unexpected_answer(*args, **kwargs):
        pytest.fail("unknown selection must not invoke the default runtime")

    monkeypatch.setattr(node.agent, "answer", unexpected_answer)
    events = []
    asyncio.run(node.execute(_command(**selection), events.append))

    assert len(events) == 1
    assert events[0]["type"] == "run_done"
    assert events[0]["status"] == "failed"
    assert events[0]["error"] == "RUNTIME_UNAVAILABLE"


def test_fixed_testplanit_run_bypasses_the_agent_registry(monkeypatch, node):
    """The protected fixed executor retains priority over the legacy agent choice."""

    async def fixed_report(command, config, **options):
        assert config.storage_paths.tenant_uuid == TENANT_UUID
        command["_deliverables"] = {"report.html": "report-id"}
        return {"answer": "Fixed report"}

    monkeypatch.setattr(executor_module, "RUNTIME_REGISTRY", {})
    monkeypatch.setattr(executor_module, "answer_testplanit_automation", fixed_report)
    events = []
    asyncio.run(node.execute(_command(use_acp=True, testplanit_automation_v1=True), events.append))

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

        monkeypatch.setattr(executor_module, "RUNTIME_REGISTRY", {
            THIRD_RUNTIME: RuntimeRegistration(
                THIRD_RUNTIME, lambda *_args, **_kwargs: WaitingRuntime(), cancel_task_on_stop=True,
            ),
        })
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
    command = _command(
        runtime_id=DEEP_AGENTS_RUNTIME,
        chatgpt_read_only_v1=restricted,
        agent_runtime={
            "id": DEEP_AGENTS_RUNTIME, "task": "general_chat", "profile": profile,
            "revision": revision, "api_version": 1, "features": [], "model_mode": "platform_managed",
        },
    )
    del command["tenant_uuid"]
    events = []
    asyncio.run(node.execute(command, events.append))

    assert events[-1]["status"] == ("done" if succeeds else "failed")
    if not succeeds:
        assert events[-1]["error"] == "RUNTIME_UNAVAILABLE"
