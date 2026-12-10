"""Cross-version contract tests for the deepagents runtime dependency.

deepagents is pinned exactly in ``pyproject.toml``, but upstream minor
releases have silently removed default middleware, prompt text, and
tool-usage prose (0.7 dropped the default ``TodoListMiddleware`` and the
authored base prompt). These tests build the same graph the runtime builds
and fail loudly when an upgrade drops a tool, a middleware, or required
prompt guidance, instead of degrading at runtime.
"""

import json
from importlib import metadata
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

import deepagents.graph
from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend

from lensnode.agent_runtime.assembly import _agent_middleware, _fast_subagent
from lensnode.agent_runtime.runtime import LensDeepAgentRuntime, _build_execution_backend
from lensnode.agent_runtime.system_prompts import _system_prompt
from lensnode.consulted_sources import ConsultedSources
from lensnode.runtime_modes import runtime_mode_for


MIN_DEEPAGENTS_VERSION = (0, 7, 15)


class _SilentModel(BaseChatModel):
    """Chat model that satisfies graph construction without calling out."""

    @property
    def _llm_type(self):
        return "runtime-contract-test"

    def bind_tools(self, _tools, **_kwargs):
        return self

    def _generate(self, messages, **_kwargs):
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content="ok"))]
        )


def _middleware_named(middleware, name):
    matches = [
        item for item in middleware if getattr(item, "name", None) == name
    ]
    assert matches, f"{name} missing from the assembled middleware stack"
    return matches[0]


def _tool_names(middleware):
    return {
        getattr(tool, "name", None)
        for tool in getattr(middleware, "tools", [])
    }


@pytest.fixture
def built_agent(monkeypatch, tmp_path):
    """Build the real graph and capture what reaches ``create_agent``."""

    captured = {}
    original = deepagents.graph.create_agent

    def capture(model, **kwargs):
        captured["middleware"] = list(kwargs.get("middleware") or [])
        captured["system_prompt"] = kwargs.get("system_prompt")
        return original(model, **kwargs)

    monkeypatch.setattr(deepagents.graph, "create_agent", capture)
    command = {"task": "code_analysis", "target_dirs": [{"path": "/w"}]}
    backend = _build_execution_backend(
        SimpleNamespace(execution_backend="trusted_container"),
        tmp_path,
    )
    create_deep_agent(
        model=_SilentModel(),
        tools=[],
        system_prompt=_system_prompt({"prompt": "Analyze."}, command),
        backend=backend,
        subagents=[_fast_subagent()],
        middleware=_agent_middleware(command, None),
        name="contract",
    )
    return captured


def test_installed_deepagents_meets_contract_floor():
    version = metadata.version("deepagents")
    parsed = tuple(int(part) for part in version.split(".")[:3])
    assert parsed >= MIN_DEEPAGENTS_VERSION, (
        f"deepagents {version} is below the contract floor "
        f"{MIN_DEEPAGENTS_VERSION}"
    )


def test_main_stack_keeps_planning_and_filesystem_contract(built_agent):
    middleware = built_agent["middleware"]
    todo = _middleware_named(middleware, "TodoListMiddleware")
    filesystem = _middleware_named(middleware, "FilesystemMiddleware")
    _middleware_named(middleware, "SubAgentMiddleware")

    assert "write_todos" in _tool_names(todo)
    assert {
        "ls",
        "read_file",
        "write_file",
        "edit_file",
        "glob",
        "grep",
        "execute",
    } <= _tool_names(filesystem)


@pytest.mark.parametrize("task", ["knowledge_qa", "code_analysis"])
def test_chatgpt_modes_without_routing_gates_hide_write_tools(task, tmp_path, monkeypatch):
    """The model must see read tools but no writes in either implicit route."""
    command = {"task": task, "chatgpt_read_only_v1": True}
    state = SimpleNamespace(
        command=command,
        runtime_mode=runtime_mode_for(command),
        capability_middleware=None,
        required_capabilities=[],
        emit_agent_event=Mock(),
        persist_execution_state=Mock(),
        runtime_evidence={},
        resume_state=None,
        tool_call_budget=20,
    )
    assert LensDeepAgentRuntime(SimpleNamespace())._route_runtime(state) is None

    advertised = set()

    def bind_tools(model, tools, **kwargs):
        advertised.update(tool.name for tool in tools)
        return model

    monkeypatch.setattr(_SilentModel, "bind_tools", bind_tools)
    agent = create_deep_agent(
        model=_SilentModel(),
        backend=FilesystemBackend(root_dir=tmp_path, virtual_mode=True),
        subagents=[],
        middleware=_agent_middleware(command, None, capability_middleware=state.capability_middleware),
    )
    agent.invoke({"messages": [{"role": "user", "content": "Inspect the source."}]})

    assert "read_file" in advertised
    assert advertised.isdisjoint({"write_file", "edit_file", "execute", "task"})


def test_general_purpose_subagent_keeps_planning_tool():
    subagent = _fast_subagent()
    todo = _middleware_named(subagent["middleware"], "TodoListMiddleware")

    assert "write_todos" in _tool_names(todo)


def test_general_chat_reads_and_cites_only_bound_sources(tmp_path):
    """A converted document must be read through the scoped tool to be cited."""

    source = tmp_path / "source"
    sidecar = source / "Register.pdf.sourcelens"
    sidecar.mkdir(parents=True)
    (source / "Register.pdf").write_bytes(b"%PDF-1.7\x00")
    (sidecar / "content.md").write_text("Electricity land-use tax | QA-872-40937\n")
    outside = tmp_path / "Private.txt"
    outside.write_text("Outside the assistant's sources")
    command = {
        "task": "general_chat",
        "datasource_snapshots": [{"mount_name": "Regulations"}],
        "target_dirs": [{"name": "Regulations", "path": str(source)}],
    }
    state = SimpleNamespace(
        command=command,
        resources=SimpleNamespace(root=tmp_path, skill_api_policies={}, skill_environments={}, skill_transforms={}),
        runtime_mode=runtime_mode_for(command),
        emit_agent_event=Mock(),
        runtime_evidence={},
        decision_ranker=None,
        consulted_sources=ConsultedSources(command),
    )
    runtime = LensDeepAgentRuntime(SimpleNamespace())
    tools = {tool.name: tool for tool in runtime._build_runtime_tools(state)}
    assert {"find_files", "search_workspace", "read_workspace_file"} <= tools.keys()
    assert "git_diff" not in tools

    denied = json.loads(tools["read_workspace_file"].invoke({"path": str(outside)}))
    assert denied["error"] == "PATH_NOT_ALLOWED"
    assert state.consulted_sources.citations() == []

    search = json.loads(tools["search_workspace"].invoke({"query": "Electricity"}))
    [match] = search["matches"]
    assert state.consulted_sources.citations() == []
    read = json.loads(tools["read_workspace_file"].invoke({"path": match["path"]}))
    assert read["ok"] is True
    assert "QA-872-40937" in read["content"]
    [citation] = state.consulted_sources.citations()
    assert citation["path"] == "Regulations/Register.pdf"
    assert "QA-872-40937" in citation["source"]

    command["settings"] = {"retrieval_policy": {"exclude_extensions": [".pdf"]}}
    source_tools = {tool.name: tool for tool in runtime._build_runtime_tools(state)}
    excluded = json.loads(source_tools["read_workspace_file"].invoke({"path": str(sidecar / "content.md")}))
    assert excluded["error"] == "PATH_NOT_ALLOWED"

    command.pop("datasource_snapshots")
    assert "read_workspace_file" not in {tool.name for tool in runtime._build_runtime_tools(state)}


def test_final_prompt_keeps_runtime_owned_guidance(built_agent):
    prompt = built_agent["system_prompt"]

    assert "Operating contract:" in prompt
