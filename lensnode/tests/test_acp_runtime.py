"""Protect the ACP chat runtime's datasource and model tool boundary."""

import json
import threading

import pytest

from lensnode.plugins.runtime.codex.runtime import SOURCE_GUIDANCE, complete_with_sources, normalize_source_references
from lensnode.plugins.runtime.tools.workspace_tools import SourceWorkspace


@pytest.fixture(autouse=True)
def isolate_checkpoint_store(tmp_path, monkeypatch):
    from lensnode import checkpoint

    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path / "checkpoint-store"))
    checkpoint._saver = None
    yield
    checkpoint.close_checkpoint_saver()


def test_source_workspace_lists_and_reads_only_bound_regular_files(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "code.py").write_text("FIRST = 39\nSECOND = 12\n")
    (source / ".env").write_text("HIDDEN = 91")
    outside = tmp_path / "outside.txt"
    outside.write_text("OUTSIDE = 32")
    (source / "linked.txt").symlink_to(outside)
    workspace = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(source)}]})
    assert workspace.list_files("*")["paths"] == ["repo/code.py"]
    assert workspace.read_file("repo/code.py", 2)["lines"] == ["2: SECOND = 12"]
    for path in ("repo/.env", "repo/linked.txt", "repo/../outside.txt", str(outside), "other/code.py"):
        assert "error" in json.loads(workspace.call("read_source_file", json.dumps({"path": path})))


def test_source_workspace_assigns_unique_subject_document_aliases(tmp_path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    third = tmp_path / "third"
    for directory, name in ((first, "one.txt"), (second, "two.txt"), (third, "three.txt")):
        directory.mkdir()
        (directory / name).write_text(name)

    workspace = SourceWorkspace({
        "target_dirs": [
            {"path": str(first), "material_role": "subject"},
            {"path": str(second), "material_role": "subject"},
            {"name": "documents", "path": str(third), "material_role": "subject"},
        ],
    })

    assert workspace.list_files("*")["paths"] == [
        "documents/one.txt",
        "documents-2/two.txt",
        "documents-3/three.txt",
    ]


def test_recursive_source_globs_include_files_at_zero_directory_depth(tmp_path):
    """Recursive globs find root files without listing hidden or linked paths."""
    (tmp_path / "root.py").touch()
    (tmp_path / ".hidden.py").touch()
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "nested.py").touch()
    (tmp_path / "linked.py").symlink_to(tmp_path / "root.py")
    workspace = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(tmp_path)}]})

    assert workspace.list_files("**/*") == {
        "paths": ["repo/root.py", "repo/pkg/nested.py"],
        "truncated": False,
    }
    assert workspace.list_files("**/root.py")["paths"] == ["repo/root.py"]
    assert workspace.list_files("pkg/**/*.py")["paths"] == ["repo/pkg/nested.py"]


def test_acp_tools_apply_the_assistant_retrieval_policy(tmp_path):
    for filename in ("allowed.py", "excluded.py", ".hidden.py"):
        (tmp_path / filename).write_text("VALUE = 42\n")
    workspace = SourceWorkspace({
        "target_dirs": [{"name": "repo", "path": str(tmp_path)}],
        "settings": {"retrieval_policy": {"exclude_paths": ["excluded.py"], "include_hidden": True}},
    })

    listed = json.loads(workspace.call("list_source_files", '{"pattern":"**/*"}'))
    assert listed["paths"] == ["repo/allowed.py"]
    denied = json.loads(workspace.call("read_source_file", '{"path":"repo/excluded.py"}'))
    assert "error" in denied
    hidden = json.loads(workspace.call("read_source_file", '{"path":"repo/.hidden.py"}'))
    assert "error" in hidden
    allowed = json.loads(workspace.call("read_source_file", '{"path":"repo/allowed.py"}'))
    assert allowed["lines"] == ["1: VALUE = 42"]


@pytest.mark.parametrize(
    "policy",
    [{"exclude_paths": ["excluded.docx"]}, {"exclude_extensions": [".docx"]}],
)
def test_converted_documents_inherit_source_exclusions(tmp_path, policy):
    """Apply retrieval exclusions to converted results when listing and reading."""
    for name in ("excluded.docx", "allowed.pdf"):
        (tmp_path / name).touch()
        artifact = tmp_path / f"{name}.sourcelens" / "content.md"
        artifact.parent.mkdir()
        artifact.write_text("Example document\n")
    workspace = SourceWorkspace({
        "target_dirs": [{"name": "repo", "path": str(tmp_path)}],
        "settings": {"retrieval_policy": policy},
    })

    allowed = "repo/allowed.pdf"
    excluded = "repo/excluded.docx"
    assert workspace.list_files("**/*")["paths"] == [allowed]
    assert workspace.list_files("**/content.md")["paths"] == []
    assert "error" in json.loads(workspace.call("read_source_file", json.dumps({"path": excluded})))
    explicit_sidecar = "repo/allowed.pdf.sourcelens/content.md"
    assert "error" in json.loads(workspace.call("read_source_file", json.dumps({"path": explicit_sidecar})))
    assert workspace.read_file(allowed, 1)["lines"] == ["1: Example document"]


def test_model_reads_source_through_bridge_and_returns_native_tools(tmp_path):
    (tmp_path / "code.py").write_text("FIRST = 39")
    workspace = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(tmp_path)}]})
    seen = []
    native_call = {
        "id": "native-1",
        "type": "function",
        "function": {"name": "shell_command", "arguments": '{"command":"pwd"}'},
    }

    def model(payload):
        seen.append(payload)
        offered = [tool["function"]["name"] for tool in payload.get("tools", [])]
        assert offered == ["list_source_files", "read_source_file", "shell_command"]
        if len(seen) == 1:
            return {
                "message": {
                    "tool_calls": [
                        {
                            "id": "tool-1",
                            "type": "function",
                            "function": {"name": "read_source_file", "arguments": '{"path":"repo/code.py"}'},
                        }
                    ]
                },
                "usage": {"total_tokens": 9},
            }
        assert "FIRST = 39" in payload["messages"][-1]["content"]
        return {"message": {"content": "Checking.", "tool_calls": [native_call]}, "usage": {"total_tokens": 11}}

    events = []
    result = complete_with_sources(
        {
            "messages": [{"role": "user", "content": "How much?"}],
            "tools": [{"type": "function", "function": {"name": "shell_command", "parameters": {"type": "object"}}}],
        },
        model,
        workspace,
        threading.Event(),
        {},
        max_turns=3,
        max_tools=2,
        notify=lambda event, **detail: events.append((event, detail)),
    )
    assert result["message"] == {"content": "Checking.", "tool_calls": [native_call]}
    assert result["usage"] == {"total_tokens": 20}
    assert all("FIRST = 39" not in str(item) for item in seen[0]["messages"])

    assert [event for event, _ in events] == [
        "model.started", "model.completed", "tool.started", "tool.completed", "model.started", "model.completed"
    ]
    starts = [detail["call_id"] for event, detail in events if event.endswith(".started")]
    assert len(set(starts)) == 3
    assert [detail["call_id"] for event, detail in events if event.endswith(".completed")] == starts
    assert [detail["usage"] for event, detail in events if event == "model.completed"] == [
        {"total_tokens": 9}, {"total_tokens": 11}
    ]
    assert "FIRST = 39" not in repr(events)


def test_acp_read_pages_past_the_old_byte_limit_and_distinguishes_eof(tmp_path):
    (tmp_path / "large.py").write_bytes(("界" * 100 + "\r\n").encode() * 1000 + b"LATE = 42\nLAST = 99")
    source = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(tmp_path)}]})

    first = source.read_file("repo/large.py", 1)
    assert len(first["lines"]) == 120
    assert first["truncated"] is True
    assert first["scan_limit_reached"] is False
    late = source.read_file("repo/large.py", 1001)
    assert late["lines"] == ["1001: LATE = 42", "1002: LAST = 99"]
    assert late["truncated"] is False
    beyond = source.read_file("repo/large.py", 1003)
    assert beyond["lines"] == []
    assert beyond["truncated"] is False


@pytest.mark.parametrize("content", [b"first\rsecond\rthird\rfourth", b"first\r\nsecond\rthird\r\nfourth"])
def test_acp_reads_cr_lines_and_crlf_across_chunk_boundaries(tmp_path, monkeypatch, content):
    """Page through CR and mixed newline styles, including an unterminated last line."""
    monkeypatch.setattr("lensnode.plugins.runtime.tools.workspace_tools.READ_CHUNK_BYTES", 6)
    monkeypatch.setattr("lensnode.plugins.runtime.tools.workspace_tools.MAX_LINE_COUNT", 2)
    (tmp_path / "source.py").write_bytes(content)
    workspace = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(tmp_path)}]})

    assert workspace.read_file("repo/source.py", 2) == {
        "path": "repo/source.py",
        "lines": ["2: second", "3: third"],
        "truncated": True,
        "scan_limit_reached": False,
    }
    assert workspace.read_file("repo/source.py", 4) == {
        "path": "repo/source.py",
        "lines": ["4: fourth"],
        "truncated": False,
        "scan_limit_reached": False,
    }


def test_acp_read_reports_scan_limit_without_inventing_a_partial_line(tmp_path, monkeypatch):
    monkeypatch.setattr("lensnode.plugins.runtime.tools.workspace_tools.MAX_SCAN_BYTES", 8000)
    (tmp_path / "large.py").write_bytes(b"FIRST\n" + b"x" * 9000 + b"\nLAST")
    source = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(tmp_path)}]})

    result = source.read_file("repo/large.py", 1)
    assert result["lines"] == ["1: FIRST"]
    assert result["truncated"] is True
    assert result["scan_limit_reached"] is True

    (tmp_path / "large.py").write_bytes(b"x" * 8000)
    exact_eof = source.read_file("repo/large.py", 1)
    assert exact_eof["lines"] == ["1: " + "x" * 1000]
    assert exact_eof["truncated"] is False
    assert exact_eof["scan_limit_reached"] is False


def test_unexpected_model_tool_never_reaches_agent():
    with pytest.raises(ValueError, match="Unexpected ACP source tool"):
        complete_with_sources(
            {"messages": []},
            lambda _: {"message": {"tool_calls": [{"function": {"name": "shell_command"}}]}},
            None,
            threading.Event(),
            {},
            max_turns=2,
            max_tools=1,
            notify=lambda *_args, **_detail: None,
        )


def test_acp_bridge_executes_only_registered_tool_with_validated_arguments(tmp_path):
    from langchain_core.tools import tool

    @tool
    def lookup_record(record_id: int) -> str:
        """Read one record."""
        return json.dumps({"id": record_id})

    workspace = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(tmp_path)}]})
    requests = []

    def model(request):
        requests.append(request)
        if len(requests) == 1:
            assert "lookup_record" in [item["function"]["name"] for item in request["tools"]]
            return {"message": {"tool_calls": [{"id": "1", "function": {
                "name": "lookup_record", "arguments": '{"record_id": 12}',
            }}]}}
        assert json.loads(request["messages"][-1]["content"]) == {"id": 12}
        return {"message": {"content": "done"}}

    result = complete_with_sources(
        {"messages": []}, model, workspace, threading.Event(), {},
        max_turns=2, max_tools=1, notify=lambda *_args, **_kwargs: None,
        additional_tools=[lookup_record],
    )
    assert result["message"]["content"] == "done"


def test_acp_bridge_does_not_call_unregistered_tools():
    from langchain_core.tools import tool

    invoked = []

    @tool
    def permitted() -> str:
        """The only permitted operation."""
        invoked.append(True)
        return "ok"

    with pytest.raises(ValueError, match="Unexpected ACP source tool"):
        complete_with_sources(
            {"messages": []},
            lambda _: {"message": {"tool_calls": [{"function": {"name": "shell_command"}}]}},
            None, threading.Event(), {}, max_turns=2, max_tools=1,
            notify=lambda *_args, **_kwargs: None, additional_tools=[permitted],
        )
    assert not invoked


def test_acp_bridge_rejects_invalid_tool_arguments_without_leaking_errors(tmp_path):
    from langchain_core.tools import tool

    invoked = []

    @tool
    def lookup_record(record_id: int) -> str:
        """Read one record."""
        invoked.append(record_id)
        return "ok"

    workspace = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(tmp_path)}]})
    calls = 0

    def model(request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {"message": {"tool_calls": [{"id": "1", "function": {
                "name": "lookup_record", "arguments": '{"record_id":"private-value"}',
            }}]}}
        assert "private-value" not in request["messages"][-1]["content"]
        assert json.loads(request["messages"][-1]["content"])["error"] == "TOOL_CALL_FAILED"
        return {"message": {"content": "failed"}}

    complete_with_sources(
        {"messages": []}, model, workspace, threading.Event(), {},
        max_turns=2, max_tools=1, notify=lambda *_args, **_kwargs: None,
        additional_tools=[lookup_record],
    )
    assert not invoked


def test_acp_bridge_provides_a_host_owned_plugin_call_identity(tmp_path):
    from langchain.tools import ToolRuntime, tool

    seen = []

    def invoke(runtime: ToolRuntime, **arguments) -> str:
        seen.append((runtime.tool_call_id, arguments))
        return json.dumps({"ok": True})

    operation = tool(
        "authorized_lookup", description="Look up an item.",
        args_schema={"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]},
    )(invoke)
    workspace = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(tmp_path)}]})
    requests = []

    def model(request):
        requests.append(request)
        if len(requests) == 1:
            return {"message": {"tool_calls": [{"id": "model-id", "function": {
                "name": "authorized_lookup", "arguments": '{"name":"example"}',
            }}]}}
        return {"message": {"content": "done"}}

    complete_with_sources(
        {"messages": []}, model, workspace, threading.Event(), {},
        max_turns=2, max_tools=1, notify=lambda *_args, **_kwargs: None,
        additional_tools=[operation],
    )
    assert len(seen) == 1
    assert seen[0][0].startswith("acp-tool:")
    assert seen[0][1] == {"name": "example"}


def test_acp_bridge_executes_bound_skill_script(tmp_path):
    from lensnode.agent_tools import build_general_chat_tools
    from lensnode.runtime_resources import RuntimeResources

    skill_dir = tmp_path / "skills" / "report"
    script = skill_dir / "scripts" / "report.sh"
    script.parent.mkdir(parents=True)
    script.write_text('#!/bin/sh\nprintf "%s" "$REPORT_VALUE"\n')
    script.chmod(0o755)
    resources = RuntimeResources(
        root=tmp_path, skill_paths=[str(skill_dir)], context_skill_contents=[],
        skill_environments={"report": {"REPORT_VALUE": "skill-only-value"}},
        mcp_config_path=tmp_path / "mcp.json",
    )
    skill_tools = build_general_chat_tools({}, resources)
    source = SourceWorkspace({"target_dirs": []})
    requests = []

    def model(request):
        requests.append(request)
        if len(requests) == 1:
            return {"message": {"tool_calls": [{"id": "script", "function": {
                "name": "run_skill_script", "arguments": json.dumps({
                    "skill": "report", "script": "scripts/report.sh",
                }),
            }}]}}
        result = json.loads(request["messages"][-1]["content"])
        assert result["ok"] is True
        assert result["stdout"] == "skill-only-value"
        return {"message": {"content": "done"}}

    complete_with_sources(
        {"messages": []}, model, source, threading.Event(), {}, max_turns=2, max_tools=1,
        notify=lambda *_args, **_kwargs: None, additional_tools=skill_tools,
    )


@pytest.mark.parametrize("automation", [False, True])
def test_acp_resource_tools_enforce_plugin_execution_policy(tmp_path, automation):
    from langchain_core.tools import tool
    from lensnode.plugins.runtime.codex.runtime import prepare_acp_tools
    from lensnode.plugin_agent import AgentExecutionPolicy, AgentExtension, AgentExtensions
    from lensnode.runtime_resources import RuntimeResources
    from types import SimpleNamespace

    @tool
    def approved_lookup() -> str:
        """Return authorized data."""
        return "ok"

    @tool
    def extension_helper() -> str:
        """Return data from an extension helper."""
        return "ok"

    class Restricted(AgentExtension):
        tools = (extension_helper,)

        def execution_policy(self, route, tools):
            assert "extension_helper" in {item.name for item in tools}
            return AgentExecutionPolicy(route, allowed_tool_names=frozenset({"approved_lookup"}))

    resources = RuntimeResources(
        root=tmp_path, skill_paths=[], context_skill_contents=[], skill_environments={}, mcp_config_path=tmp_path / "mcp",
    )
    tools, _, _ = prepare_acp_tools(
        {"automation_deliverables_v1": automation}, resources, SimpleNamespace(), None, None, lambda *_args: None,
        extensions=AgentExtensions([Restricted()]), plugin_tools=[approved_lookup],
    )
    assert [item.name for item in tools] == ["approved_lookup"] + (["save_automation_file"] if automation else [])


def test_acp_bridge_applies_policy_to_source_tools(tmp_path):
    source = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(tmp_path)}]})
    with pytest.raises(ValueError, match="Unexpected ACP source tool"):
        complete_with_sources(
            {"messages": []},
            lambda request: {"message": {"tool_calls": [{"function": {"name": "read_source_file"}}]}},
            source, threading.Event(), {}, max_turns=2, max_tools=1, notify=lambda *_args, **_kwargs: None,
            allowed_source_tools=set(),
        )


def test_acp_automation_can_finish_after_an_unavailable_tool_call(tmp_path):
    source = SourceWorkspace({"target_dirs": []})
    requests = []
    events = []

    def model(request):
        requests.append(request)
        if len(requests) == 1:
            return {"message": {"tool_calls": [{"id": "rejected", "function": {
                "name": "run_skill_script", "arguments": "{}",
            }}]}}
        assert json.loads(request["messages"][-1]["content"])["error"] == "TOOL_NOT_AVAILABLE"
        return {"message": {"content": "Completed with the approved tools."}}

    result = complete_with_sources(
        {"messages": []}, model, source, threading.Event(), {}, max_turns=2, max_tools=1,
        notify=lambda event, **details: events.append((event, details)), recover_unavailable_tools=True,
    )
    assert result["message"]["content"] == "Completed with the approved tools."
    assert not any(event == "tool.started" for event, _ in events)


def test_acp_tool_budget_is_shared_between_model_requests(tmp_path):
    source = SourceWorkspace({"target_dirs": []})
    budget = {"remaining": 1, "lock": threading.Lock()}
    requests = []

    def model(request):
        requests.append(request)
        if len(requests) == 1:
            return {"message": {"tool_calls": [{"id": "1", "function": {
                "name": "list_source_files", "arguments": '{}',
            }}]}}
        return {"message": {"content": "done"}}

    for _ in range(2):
        complete_with_sources(
            {"messages": []}, model, source, threading.Event(), {}, max_turns=2, max_tools=1,
            notify=lambda *_args, **_kwargs: None, tool_budget=budget,
        )
    assert "tools" in requests[0]
    assert "tools" not in requests[1]
    assert "tools" not in requests[2]


def test_acp_unlimited_tool_budget_does_not_stop_after_default_limit(tmp_path):
    source = SourceWorkspace({"target_dirs": []})
    budget = {"remaining": None, "lock": threading.Lock()}
    calls = 0

    def model(request):
        nonlocal calls
        calls += 1
        if calls <= 65:
            return {"message": {"tool_calls": [{"id": str(calls), "function": {
                "name": "list_source_files", "arguments": "{}",
            }}]}}
        return {"message": {"content": "done"}}

    result = complete_with_sources(
        {"messages": []}, model, source, threading.Event(), {}, max_turns=66, max_tools=None,
        notify=lambda *_args, **_kwargs: None, tool_budget=budget,
    )
    assert result["message"]["content"] == "done"
    assert budget["remaining"] is None


def test_acp_skill_read_is_limited_to_bound_regular_files(tmp_path):
    from types import SimpleNamespace
    from lensnode.plugins.runtime.codex.runtime import prepare_acp_tools
    from lensnode.plugin_agent import AgentExtensions
    from lensnode.runtime_resources import RuntimeResources

    skill = tmp_path / "skills" / "report"
    skill.mkdir(parents=True)
    (skill / "guide.md").write_text("bound guide")
    secret = tmp_path / "secret"
    secret.write_text("secret value")
    (skill / "link.md").symlink_to(secret)
    resources = RuntimeResources(
        root=tmp_path, skill_paths=["skills/report"], context_skill_contents=[], skill_environments={},
        mcp_config_path=tmp_path / "mcp",
    )
    tools, _, _ = prepare_acp_tools(
        {}, resources, SimpleNamespace(), None, None, lambda *_args: None,
        extensions=AgentExtensions(), plugin_tools=[],
    )
    read = next(item for item in tools if item.name == "read_skill_file")
    assert "bound guide" in read.invoke({"path": "report/guide.md"})
    assert "bound guide" in read.invoke({"path": "/skills/report/guide.md"})
    assert "bound guide" in read.invoke({"path": "skills/report/guide.md"})
    for path in ("report/link.md", "report/../../secret", "other/guide.md"):
        assert "error" in json.loads(read.invoke({"path": path}))


def test_acp_candidate_rejects_unread_or_incomplete_required_sources():
    from types import SimpleNamespace
    from lensnode.plugins.runtime.codex.runtime import validate_acp_candidate
    from lensnode.plugin_agent import AgentExtension, AgentExtensions

    class Evidence(AgentExtension):
        def completion_checks(self, answer):
            return [{"code": "tool_evidence_unread", "recovery": "Read the saved evidence."}]

    class Collector:
        def collect(self):
            return []

        def invalidate(self):
            pass

    capabilities = SimpleNamespace(successful_evidence=[{
        "source": "plugin:github_activity_summary", "request_sha256": "a", "coverage_complete": False,
    }])
    issues = validate_acp_candidate(
        "Report ready", AgentExtensions([Evidence()]), Collector(), capabilities,
        ("plugin:github_activity_summary",), {}, None, "report",
    )
    assert {issue["code"] for issue in issues} == {"tool_evidence_unread"}


def test_acp_candidate_rejects_missing_artifact_and_unsupported_answer():
    from types import SimpleNamespace
    from lensnode.plugins.runtime.codex.runtime import validate_acp_candidate
    from lensnode.plugin_agent import AgentExtensions

    class Collector:
        invalidated = False

        def collect(self):
            return []

        def invalidate(self):
            self.invalidated = True

    class Policy:
        def has_evidence_gates(self):
            return True

        def post_run_checks(self, question, answer, evidence):
            return {"answer_supported": "unsupported"}

    collector = Collector()
    issues = validate_acp_candidate(
        "Ready", AgentExtensions(), collector, SimpleNamespace(successful_evidence=[]), (),
        {"artifact_required": True, "_deliverables": {}}, Policy(), "report",
    )
    assert {issue["code"] for issue in issues} == {"evidence_unavailable", "answer_unsupported"}
    assert collector.invalidated


def test_acp_candidate_marks_incomplete_plugin_evidence_partial():
    from types import SimpleNamespace
    from lensnode.plugins.runtime.codex.runtime import assess_acp_coverage, validate_acp_candidate
    from lensnode.plugin_agent import AgentExtension, AgentExtensions

    class PartialSource(AgentExtension):
        def evidence(self):
            return {"evidence_completeness": "incomplete"}

    class Collector:
        def collect(self):
            return []

        def invalidate(self):
            pass

    evidence = {}
    capabilities = SimpleNamespace(successful_evidence=[])
    issues = validate_acp_candidate(
        "Ready", AgentExtensions([PartialSource()]), Collector(), capabilities,
        (), evidence, None, "report",
    )
    assert issues == []
    outcome, detail = assess_acp_coverage(capabilities, (), evidence)
    assert outcome == "partial"
    assert detail["reason"] == "source_coverage_incomplete"


def test_acp_rejected_candidate_withdraws_real_staged_attachment(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from lensnode.plugins.runtime.codex.runtime import validate_acp_candidate
    from lensnode.agent_runtime.deliverable import AutomaticDeliverables
    from lensnode.plugin_agent import AgentExtension, AgentExtensions

    command = {}
    resources = SimpleNamespace(root=tmp_path)
    config = SimpleNamespace(deliverable_max_bytes=10000)

    def make_stager(command, _resources, _config, _emit):
        def stage(path):
            command["_deliverables"][path] = "upload-id"
            return '{"ok":true}'
        return stage

    monkeypatch.setattr("lensnode.agent_tools._build_deliverable_stager", make_stager)
    collector = AutomaticDeliverables(command, resources, config)
    (tmp_path / "deliverables" / "report.html").write_text("<html>report</html>")

    class Unread(AgentExtension):
        def completion_checks(self, answer):
            return [{"code": "tool_evidence_unread"}]

    issues = validate_acp_candidate(
        "Ready", AgentExtensions([Unread()]), collector, SimpleNamespace(successful_evidence=[]),
        (), {}, None, "report",
    )
    assert issues[0]["code"] == "tool_evidence_unread"
    assert command["_deliverables"] == {}
    assert collector.collect()[0]["code"] == "artifact_delivery_failed"


def test_acp_model_can_correct_candidate_after_evidence_check(tmp_path):
    workspace = SourceWorkspace({"target_dirs": []})
    messages = []

    def model(request):
        messages.append(list(request["messages"]))
        return {"message": {"content": "first" if len(messages) == 1 else "corrected"}}

    result = complete_with_sources(
        {"messages": []}, model, workspace, threading.Event(), {}, max_turns=3, max_tools=1,
        notify=lambda *_args, **_kwargs: None,
        validate_candidate=lambda answer: ([{"recovery": "Read the saved evidence."}] if answer == "first" else []),
    )
    assert result["message"]["content"] == "corrected"
    assert "Read the saved evidence." in messages[-1][-1]["content"]


@pytest.mark.parametrize("reject_final", [False, True])
@pytest.mark.parametrize("automation", [False, True])
def test_acp_general_chat_run_delivers_with_scoped_tools(monkeypatch, tmp_path, caplog, reject_final, automation):
    import asyncio
    from contextlib import contextmanager
    from types import SimpleNamespace
    from lensnode.plugins.runtime.codex import runtime as acp_runtime
    from lensnode.runtime_resources import RuntimeResources

    script = tmp_path / "skills" / "report" / "scripts" / "run.sh"
    script.parent.mkdir(parents=True)
    script.write_text('#!/bin/sh\nprintf "%s" "$REPORT_VALUE"\n')
    script.chmod(0o755)
    (script.parent.parent / "OUTPUT_FORMAT.md").write_text("report format")
    resources = RuntimeResources(
        root=tmp_path, skill_paths=["skills/report"], context_skill_contents=["Use report skill."],
        skill_environments={"report": {"REPORT_VALUE": "report-data"}}, mcp_config_path=tmp_path / "mcp.json",
    )
    config = SimpleNamespace(
        acp_agent_path="/bin/true", workspace_path=str(tmp_path), tool_budget_max_calls=8,
        ai_gateway_url="http://gateway", token="private", request_timeout_s=20, deliverable_max_bytes=10000,
    )
    monkeypatch.setattr(acp_runtime, "prepare_runtime_resources", lambda *_args, **_kwargs: resources)
    monkeypatch.setattr(acp_runtime, "acp_runtime_available", lambda *_args: True)
    monkeypatch.setattr(acp_runtime, "cleanup_runtime_resources", lambda *_args: None)
    monkeypatch.setattr(acp_runtime, "create_config_ssl_context", lambda *_args: True)
    bridge_state = {}
    staged = {}

    def make_stager(command, _resources, _config, _emit):
        def stage(path):
            staged[path] = (tmp_path / path).read_bytes()
            command["_deliverables"][path] = "uploaded-report"
            return '{"ok":true}'
        return stage

    monkeypatch.setattr("lensnode.agent_tools._build_deliverable_stager", make_stager)

    @contextmanager
    def bridge(*_args, complete, observe, **_kwargs):
        bridge_state.update(complete=complete, observe=observe)
        yield "http://localhost/v1", "temporary"

    async def fake_ask(_command, _workspace, prompt, _env, _emit, **kwargs):
        assert kwargs["instruction"] == acp_runtime.ACP_INSTRUCTION
        assert str(_workspace) == str(tmp_path)
        assert str(tmp_path) in kwargs["additional_directories"]
        assert ("Generate a report" if automation else "Make a report") in prompt
        assert (tmp_path / "deliverables").is_dir()
        calls = []

        def model(request):
            calls.append(request)
            assert "private" not in repr(request)
            if len(calls) == 1:
                guidance = request["messages"][0]["content"]
                assert request["messages"][0]["role"] == "system"
                assert "Use report skill" in guidance
                names = {entry["function"]["name"] for entry in request["tools"]}
                assert "run_skill_script" in names
                if automation:
                    assert "save_automation_file" in names
                    assert "2026-12-16T08:30:00+08:00" in guidance
                    assert "append_file" not in names
                    assert "call_skill_api" not in names
                else:
                    assert "append_file" in names
                    assert "save_automation_file" not in names
                return {"message": {"tool_calls": [{"id": "read", "function": {
                    "name": "read_skill_file", "arguments": '{"path":"report/OUTPUT_FORMAT.md"}',
                }}]}}
            if len(calls) == 2:
                assert "report format" in request["messages"][-1]["content"]
                if automation:
                    return {"message": {"tool_calls": [{"id": "save", "function": {
                        "name": "save_automation_file",
                        "arguments": json.dumps({"filename": "report.html", "content": "<html>Report</html>"}),
                    }}]}}
                return {"message": {"tool_calls": [{"id": "script", "function": {
                    "name": "run_skill_script", "arguments": '{"skill":"report","script":"scripts/run.sh"}',
                }}]}}
            result = json.loads(request["messages"][-1]["content"])
            assert result["filename" if automation else "stdout"] == ("report.html" if automation else "report-data")
            return {"message": {"content": "Report done"}}

        result = bridge_state["complete"]({"messages": []}, model)
        bridge_state["observe"](200)
        return "Private altered answer" if reject_final else result["message"]["content"]

    if reject_final:
        def verification(answer, *_args):
            if answer == "Private altered answer":
                return [
                    {"code": "artifact_delivery_failed", "message": "Private attachment path"},
                    {"code": "private_extension_code", "recovery": "Private recovery text"},
                ]
            return []

        monkeypatch.setattr(acp_runtime, "validate_acp_candidate", verification)

    monkeypatch.setattr(acp_runtime, "serve_gateway", bridge)
    monkeypatch.setattr(acp_runtime, "ask", fake_ask)
    output = []
    command = {"task": "general_chat", "question": "Generate a report" if automation else "Make a report",
               "run_uuid": "run-1", "agent_model_ref": "model", "target_dirs": []}
    if automation:
        command.update(
            automation_deliverables_v1=True, chatgpt_read_only_v1=True, admission_id="admission",
            tenant_uuid="tenant", automation_reference_time="2026-12-16T08:30:00+08:00",
        )
    result = acp_runtime.LensACPRuntime(config).answer(
        command, lambda *_args: None, output.append, lambda: None, threading.Event(),
    )
    if reject_final:
        with pytest.raises(acp_runtime.ACPExecutionFailed, match="ACP code analysis did not complete"):
            asyncio.run(result)
        assert output == []
        assert json.loads(caplog.records[-1].getMessage()) == {
            "event": "acp.failure", "run_uuid": "run-1", "stage": "final_validation", "reason": "checks_failed",
            "last_bridge_status": 200, "validation_codes": ["artifact_delivery_failed", "other_check"],
        }
        assert all(secret not in caplog.text for secret in (
            "Private altered answer", "Private attachment path", "Private recovery text", "private_extension_code",
        ))
    else:
        assert asyncio.run(result)["answer"] == "Report done"
        assert output == ["Report done"]
        if automation:
            assert staged == {"deliverables/report.html": b"<html>Report</html>"}
            assert command["_deliverables"] == {"deliverables/report.html": "uploaded-report"}


def test_acp_runtime_logs_rpc_method_and_code_without_adapter_details(tmp_path, monkeypatch, caplog):
    import asyncio
    import sys
    from types import SimpleNamespace

    from lensnode.plugins.runtime.codex import runtime as acp_runtime
    from lensnode.plugins.runtime.acp.client import ask

    adapter = tmp_path / "agent.py"
    adapter.write_text("""
import json
import sys
for result in ({"protocolVersion": 1}, {"sessionId": "private-session"}):
    request = json.loads(input())
    print(json.dumps({"id": request["id"], "result": result}), flush=True)
request = json.loads(input())
print("private-stderr", file=sys.stderr, flush=True)
print(json.dumps({"id": request["id"], "error": {"code": -32603, "message": "private-error"}}), flush=True)
""")
    config = SimpleNamespace(
        acp_agent_path=sys.executable, ai_gateway_url="http://gateway.test", token="private-token", request_timeout_s=20,
        tool_budget_max_calls=8,
    )

    async def forward_ask(_command, *args, **kwargs):
        return await ask([sys.executable, str(adapter)], *args, **kwargs)

    resources = SimpleNamespace(root=tmp_path)
    monkeypatch.setattr(acp_runtime, "prepare_runtime_resources", lambda *_args, **_kwargs: resources)
    monkeypatch.setattr(acp_runtime, "cleanup_runtime_resources", lambda *_args: None)
    monkeypatch.setattr(acp_runtime, "create_config_ssl_context", lambda *_args: True)
    monkeypatch.setattr(acp_runtime, "ask", forward_ask)
    command = {
        "task": "code_analysis", "question": "Private question", "run_uuid": "run-adapter",
        "agent_model_ref": "model", "datasource_snapshots": [{}],
    }

    with pytest.raises(acp_runtime.ACPExecutionFailed, match="ACP code analysis did not complete"):
        asyncio.run(acp_runtime.LensACPRuntime(config).answer(
            command, lambda *_args: None, lambda *_args: None, lambda: None, threading.Event(),
        ))

    assert json.loads(caplog.records[-1].getMessage()) == {
        "event": "acp.failure", "run_uuid": "run-adapter", "stage": "adapter_rpc", "reason": "rpc_error",
        "last_bridge_status": None, "rpc_method": "session/prompt", "rpc_code": -32603,
    }
    assert all(private not in caplog.text for private in ("private-error", "private-stderr", "Private question"))


def test_source_references_render_relative_and_preserve_external_links(tmp_path):
    workspace = tmp_path / "empty-workspace"
    answer = f"[code.py]({workspace}/repo/code.py:12) and [helper](repo/helper.py:8), [docs](https://example.org)"
    assert normalize_source_references(answer, workspace, {"repo"}) == (
        "`repo/code.py:12` and `repo/helper.py:8`, [docs](https://example.org)"
    )


def test_acp_records_failed_reads_and_gateway_calls(tmp_path):
    workspace = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(tmp_path)}]})
    events = []
    responses = iter([{
        "message": {"tool_calls": [{
            "id": "read",
            "function": {"name": "read_source_file", "arguments": '{"path":"repo/missing.py"}'},
        }]},
    }])

    def model(payload):
        response = next(responses, None)
        if response is None:
            assert "error" in json.loads(payload["messages"][-1]["content"])
            raise ValueError("private gateway error")
        return response

    with pytest.raises(ValueError, match="private gateway error"):
        complete_with_sources(
            {"messages": []}, model, workspace, threading.Event(), {},
            max_turns=2, max_tools=1,
            notify=lambda event, **detail: events.append((event, detail)),
        )

    assert [event for event, _ in events] == [
        "model.started", "model.completed", "tool.started", "tool.failed", "model.started", "model.failed",
    ]
    assert events[2][1]["call_id"] == events[3][1]["call_id"]
    assert events[4][1]["call_id"] == events[5][1]["call_id"]
    assert "private gateway error" not in repr(events)
    assert "missing.py" not in repr(events)


@pytest.mark.parametrize("question,expected", [
    ("请生成 2026-12-09 的研发人员工作日报，使用 GitHub、GitLab 和 Jira 数据，生成可预览和下载的 HTML 报告", True),
    ("Generate an HTML report from these sources", True),
    ("Read the report file and summarize it", False),
    ("读取报告文件并总结内容", False),
])
def test_acp_explicit_artifact_request(question, expected):
    from lensnode.plugins.runtime.codex.runtime import requires_artifact

    assert requires_artifact(question, {}) is expected


def test_acp_routed_artifact_request():
    from lensnode.plugins.runtime.codex.runtime import requires_artifact

    assert requires_artifact("revise this", {"evidence_requirement": "artifact"})


def test_acp_images_reach_only_last_user_message_without_mutating_payload(tmp_path):
    workspace = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(tmp_path)}]})
    payload = {
        "messages": [
            {"role": "user", "content": "Earlier"},
            {"role": "assistant", "content": "Answer"},
            {"role": "user", "content": "What is wrong?"},
        ]
    }
    requests = []

    def model(request):
        requests.append(request)
        if len(requests) == 1:
            return {"message": {"tool_calls": [{"id": "1", "function": {
                "name": "list_source_files", "arguments": "{}",
            }}]}}
        return {"message": {"content": "done"}}

    result = complete_with_sources(
        payload, model, workspace, threading.Event(), {}, max_turns=3, max_tools=1,
        notify=lambda *_args, **_kwargs: None,
        image_data_urls=["data:image/png;base64,AAA"],
    )

    assert result["message"]["content"] == "done"
    assert payload["messages"][-1]["content"] == "What is wrong?"
    expected = [
        {"type": "text", "text": "What is wrong?"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}},
    ]
    assert requests[0]["messages"][0] == {"role": "system", "content": SOURCE_GUIDANCE}
    assert requests[0]["messages"][3]["content"] == expected
    assert requests[1]["messages"][3]["content"] == expected


def test_acp_image_injection_appends_blocks_and_skips_existing_images(tmp_path):
    workspace = SourceWorkspace({"target_dirs": []})
    requests = []

    def model(request):
        requests.append(request)
        return {"message": {"content": "done"}}

    complete_with_sources(
        {"messages": [{"role": "user", "content": [{"type": "text", "text": "Question"}]}]},
        model, workspace, threading.Event(), {}, max_turns=1, max_tools=1,
        notify=lambda *_args, **_kwargs: None,
        image_data_urls=["data:image/png;base64,AAA"],
    )
    assert requests[0]["messages"][1]["content"] == [
        {"type": "text", "text": "Question"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}},
    ]

    requests.clear()
    existing = [
        {"type": "text", "text": "Question"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,EXISTING"}},
    ]
    complete_with_sources(
        {"messages": [{"role": "user", "content": existing}]},
        model, workspace, threading.Event(), {}, max_turns=1, max_tools=1,
        notify=lambda *_args, **_kwargs: None,
        image_data_urls=["data:image/png;base64,OTHER"],
    )
    assert requests[0]["messages"][1]["content"] == existing


def test_acp_resume_skips_completed_tool_calls_and_restores_budget(tmp_path):
    (tmp_path / "a.py").write_text("VALUE = 1\n")
    workspace = SourceWorkspace({"target_dirs": [{"name": "repo", "path": str(tmp_path)}]})
    acp_state = {
        "messages": [
            {"role": "user", "content": "Read it"},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "done", "function": {
                        "name": "read_source_file",
                        "arguments": json.dumps({"path": "repo/a.py"}),
                    }},
                    {"id": "pending", "function": {
                        "name": "list_source_files",
                        "arguments": "{}",
                    }},
                ],
            },
            {"role": "tool", "tool_call_id": "done", "content": "kept result"},
        ],
        "turns_used": 1,
        "remaining": 2,
        "usage": {"total_tokens": 10},
        "message_result": None,
    }
    requests = []
    checkpoints = []
    usage = {"total_tokens": 10}

    def model(request):
        requests.append(request)
        return {"message": {"content": "finished"}}

    result = complete_with_sources(
        {"messages": [{"role": "user", "content": "ignored payload"}]},
        model, workspace, threading.Event(), usage, max_turns=3, max_tools=1,
        notify=lambda *_args, **_kwargs: None,
        guidance="ACP guidance",
        acp_state=acp_state,
        resume=True,
        on_checkpoint=lambda: checkpoints.append(True),
    )

    assert result["message"]["content"] == "finished"
    messages = requests[0]["messages"]
    assert all("ignored payload" not in str(item) for item in messages)
    assert messages[0] == {"role": "system", "content": "ACP guidance"}
    assert messages[1] == {"role": "user", "content": "Read it"}
    tool_messages = [item for item in messages if item.get("role") == "tool"]
    assert [item["tool_call_id"] for item in tool_messages] == ["done", "pending"]
    assert tool_messages[0]["content"] == "kept result"
    assert json.loads(tool_messages[1]["content"])["paths"] == ["repo/a.py"]
    assert acp_state["turns_used"] == 2
    assert acp_state["remaining"] == 2
    assert acp_state["usage"] == {"total_tokens": 10}
    assert checkpoints


def test_acp_resume_returns_cached_message_result(tmp_path):
    workspace = SourceWorkspace({"target_dirs": []})
    acp_state = {
        "messages": [{"role": "user", "content": "Question"}],
        "message_result": {"message": {"content": "cached"}, "usage": {"total_tokens": 5}},
        "usage": {"total_tokens": 5},
    }
    called = []

    result = complete_with_sources(
        {"messages": []},
        lambda request: called.append(request),
        workspace,
        threading.Event(),
        {},
        max_turns=2,
        max_tools=1,
        notify=lambda *_args, **_kwargs: None,
        acp_state=acp_state,
        resume=True,
    )

    assert called == []
    assert result["message"] == {"content": "cached"}
    assert result["usage"] == {"total_tokens": 5}


def test_acp_runtime_seeds_checkpoint_and_injects_subject_guidance_and_images(
    monkeypatch, tmp_path
):
    import asyncio
    from contextlib import contextmanager
    from types import SimpleNamespace

    from lensnode import checkpoint
    from lensnode.plugins.runtime.codex import runtime as acp_runtime
    from lensnode.runtime_resources import RuntimeResources

    doc_root = tmp_path / "subject"
    doc_root.mkdir()
    (doc_root / "tender.pdf").write_text("tender")
    resources = RuntimeResources(
        root=tmp_path,
        skill_paths=[],
        context_skill_contents=[],
        skill_environments={},
        mcp_config_path=tmp_path / "mcp.json",
    )
    config = SimpleNamespace(
        acp_agent_path="/bin/true",
        workspace_path=str(tmp_path),
        tool_budget_max_calls=8,
        ai_gateway_url="http://gateway",
        token="private",
        request_timeout_s=20,
        deliverable_max_bytes=10000,
    )

    def fake_prepare(_config, command, **_kwargs):
        command.setdefault("target_dirs", []).append({
            "name": "documents",
            "path": str(doc_root),
            "material_role": "subject",
        })
        return resources

    monkeypatch.setattr(acp_runtime, "prepare_runtime_resources", fake_prepare)
    monkeypatch.setattr(acp_runtime, "cleanup_runtime_resources", lambda *_args: None)
    monkeypatch.setattr(acp_runtime, "acp_runtime_available", lambda *_args: True)
    monkeypatch.setattr(acp_runtime, "create_config_ssl_context", lambda *_args: True)
    ready = []
    seen = {}
    bridge_state = {}

    @contextmanager
    def bridge(*_args, complete, observe, **_kwargs):
        seen["ready_before_bridge"] = len(ready)
        bridge_state.update(complete=complete, observe=observe)
        yield "http://localhost/v1", "temporary"

    async def fake_ask(_command, _workspace, prompt, _env, _emit, **_kwargs):
        def model(request):
            seen["messages"] = request["messages"]
            return {"message": {"content": "Subject answered"}}

        result = bridge_state["complete"](
            {"messages": [{"role": "user", "content": "Summarize the document"}]},
            model,
        )
        bridge_state["observe"](200)
        return result["message"]["content"]

    monkeypatch.setattr(acp_runtime, "serve_gateway", bridge)
    monkeypatch.setattr(acp_runtime, "ask", fake_ask)
    command = {
        "task": "code_analysis",
        "question": "Summarize the document",
        "run_uuid": "acp-seed-run",
        "agent_model_ref": "model",
        "subject_documents": [{"original_name": "tender.pdf"}],
        "image_data_urls": ["data:image/png;base64,AAA"],
    }
    output = []
    result = asyncio.run(acp_runtime.LensACPRuntime(config).answer(
        command,
        lambda *_args: None,
        output.append,
        lambda: None,
        threading.Event(),
        on_checkpoint_ready=lambda: ready.append(True),
    ))

    assert result["answer"] == "Subject answered"
    assert output == ["Subject answered"]
    assert ready == [True]
    assert seen["ready_before_bridge"] == 1
    system_prompt = seen["messages"][0]
    assert system_prompt["role"] == "system"
    assert "User-uploaded subject documents" in system_prompt["content"]
    assert "- Document 1" in system_prompt["content"]
    assert "Current subject document policy:" in system_prompt["content"]
    assert str(doc_root) not in system_prompt["content"]
    assert seen["messages"][1]["content"] == [
        {"type": "text", "text": "Summarize the document"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}},
    ]
    state = checkpoint.load_resume_state("acp-seed-run", str(tmp_path))
    assert state.acp_state["final_answer"] == "Subject answered"
    assert state.acp_state["messages"]


def test_acp_runtime_resume_restores_final_general_chat_state_without_bridge(
    monkeypatch, tmp_path
):
    import asyncio
    from types import SimpleNamespace

    from lensnode import checkpoint
    from lensnode.plugins.runtime.codex import runtime as acp_runtime
    from lensnode.runtime_resources import RuntimeResources

    resources = RuntimeResources(
        root=tmp_path,
        skill_paths=[],
        context_skill_contents=[],
        skill_environments={},
        mcp_config_path=tmp_path / "mcp.json",
    )
    config = SimpleNamespace(
        acp_agent_path="/bin/true",
        workspace_path=str(tmp_path),
        tool_budget_max_calls=8,
        ai_gateway_url="http://gateway",
        token="private",
        request_timeout_s=20,
        deliverable_max_bytes=10000,
    )
    monkeypatch.setattr(acp_runtime, "prepare_runtime_resources", lambda *_args, **_kwargs: resources)
    monkeypatch.setattr(acp_runtime, "cleanup_runtime_resources", lambda *_args: None)
    monkeypatch.setattr(acp_runtime, "acp_runtime_available", lambda *_args: True)
    monkeypatch.setattr(acp_runtime, "create_config_ssl_context", lambda *_args: True)
    bridge_called = []

    def fail_bridge(*_args, **_kwargs):
        bridge_called.append(True)
        raise AssertionError("bridge must not start on a saved final answer")

    async def fail_ask(*_args, **_kwargs):
        raise AssertionError("adapter must not start on a saved final answer")

    monkeypatch.setattr(acp_runtime, "serve_gateway", fail_bridge)
    monkeypatch.setattr(acp_runtime, "ask", fail_ask)
    run_uuid = "acp-final-run"
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    checkpoint.save_initial_checkpoint(run_uuid, str(tmp_path), [])
    checkpoint.save_runtime_state(
        run_uuid,
        str(tmp_path),
        acp_state={
            "final_answer": "Saved report",
            "messages": [{"role": "user", "content": "Generate"}],
            "usage": {"total_tokens": 12},
            "outcome": "completed",
            "termination_detail": {"reason": "done"},
            "evidence": {
                "_deliverables": {"deliverables/report.html": "upload-id"},
                "_deliverable_fingerprints": {"deliverables/report.html": "fp"},
                "_rejected_deliverable_fingerprints": {},
                "artifact_required": True,
            },
            "deliverables": {"deliverables/report.html": "upload-id"},
            "capability_state": {"success_count": 2},
        },
    )
    command = {
        "task": "general_chat",
        "question": "Generate",
        "run_uuid": run_uuid,
        "agent_model_ref": "model",
        "resume": True,
        "target_dirs": [],
    }
    ready = []
    output = []
    result = asyncio.run(acp_runtime.LensACPRuntime(config).answer(
        command,
        lambda *_args: None,
        output.append,
        lambda: None,
        threading.Event(),
        on_checkpoint_ready=lambda: ready.append(True),
    ))

    assert result["answer"] == "Saved report"
    assert result["outcome"] == "completed"
    assert result["termination_detail"] == {"reason": "done"}
    assert result["token_usage"] == {"total_tokens": 12}
    assert command["_deliverables"] == {"deliverables/report.html": "upload-id"}
    assert output == ["Saved report"]
    assert ready == [True]
    assert bridge_called == []


def test_acp_runtime_resume_missing_checkpoint_fails_closed(monkeypatch, tmp_path, caplog):
    import asyncio
    from types import SimpleNamespace

    from lensnode.plugins.runtime.codex import runtime as acp_runtime
    from lensnode.runtime_resources import RuntimeResources

    doc_root = tmp_path / "subject"
    doc_root.mkdir()
    resources = RuntimeResources(
        root=tmp_path,
        skill_paths=[],
        context_skill_contents=[],
        skill_environments={},
        mcp_config_path=tmp_path / "mcp.json",
    )
    config = SimpleNamespace(
        acp_agent_path="/bin/true",
        workspace_path=str(tmp_path),
        tool_budget_max_calls=8,
        ai_gateway_url="http://gateway",
        token="private",
        request_timeout_s=20,
        deliverable_max_bytes=10000,
    )
    cleanup = []
    monkeypatch.setattr(acp_runtime, "prepare_runtime_resources", lambda *_args, **_kwargs: resources)
    monkeypatch.setattr(acp_runtime, "cleanup_runtime_resources", lambda *_args: cleanup.append(True))
    monkeypatch.setattr(acp_runtime, "acp_runtime_available", lambda *_args: True)
    monkeypatch.setattr(acp_runtime, "create_config_ssl_context", lambda *_args: True)
    ready = []
    command = {
        "task": "code_analysis",
        "question": "Resume me",
        "run_uuid": "missing-acp-run",
        "agent_model_ref": "model",
        "resume": True,
        "subject_documents": [{"original_name": "doc.pdf"}],
        "target_dirs": [{
            "name": "documents",
            "path": str(doc_root),
            "material_role": "subject",
        }],
    }

    with pytest.raises(acp_runtime.ACPExecutionFailed):
        asyncio.run(acp_runtime.LensACPRuntime(config).answer(
            command,
            lambda *_args: None,
            lambda *_args: None,
            lambda: None,
            threading.Event(),
            on_checkpoint_ready=lambda: ready.append(True),
        ))

    assert ready == []
    assert cleanup == [True]
    assert any("checkpoint_unavailable" in record.getMessage() for record in caplog.records)


def test_acp_runtime_resume_continues_unfinished_tool_calls(monkeypatch, tmp_path):
    import asyncio
    from contextlib import contextmanager
    from types import SimpleNamespace

    from lensnode import checkpoint
    from lensnode.plugins.runtime.codex import runtime as acp_runtime
    from lensnode.runtime_resources import RuntimeResources

    doc_root = tmp_path / "subject"
    doc_root.mkdir()
    (doc_root / "a.txt").write_text("A\n")
    resources = RuntimeResources(
        root=tmp_path,
        skill_paths=[],
        context_skill_contents=[],
        skill_environments={},
        mcp_config_path=tmp_path / "mcp.json",
    )
    config = SimpleNamespace(
        acp_agent_path="/bin/true",
        workspace_path=str(tmp_path),
        tool_budget_max_calls=8,
        ai_gateway_url="http://gateway",
        token="private",
        request_timeout_s=20,
        deliverable_max_bytes=10000,
    )
    monkeypatch.setattr(acp_runtime, "prepare_runtime_resources", lambda *_args, **_kwargs: resources)
    monkeypatch.setattr(acp_runtime, "cleanup_runtime_resources", lambda *_args: None)
    monkeypatch.setattr(acp_runtime, "acp_runtime_available", lambda *_args: True)
    monkeypatch.setattr(acp_runtime, "create_config_ssl_context", lambda *_args: True)
    run_uuid = "acp-tool-resume"
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    checkpoint.save_initial_checkpoint(run_uuid, str(tmp_path), [])
    checkpoint.save_runtime_state(
        run_uuid,
        str(tmp_path),
        acp_state={
            "messages": [
                {"role": "user", "content": "Read the document"},
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{
                        "id": "pending",
                        "function": {"name": "list_source_files", "arguments": "{}"},
                    }],
                },
            ],
            "turns_used": 1,
            "remaining": 1,
            "usage": {"total_tokens": 3},
        },
    )
    seen = {}
    bridge_state = {}

    @contextmanager
    def bridge(*_args, complete, observe, **_kwargs):
        bridge_state.update(complete=complete, observe=observe)
        yield "http://localhost/v1", "temporary"

    async def fake_ask(_command, _workspace, prompt, _env, _emit, **_kwargs):
        def model(request):
            seen["messages"] = request["messages"]
            return {"message": {"content": "Resumed answer"}}

        result = bridge_state["complete"](
            {"messages": [{"role": "user", "content": "NEW PAYLOAD"}]},
            model,
        )
        bridge_state["observe"](200)
        return result["message"]["content"]

    monkeypatch.setattr(acp_runtime, "serve_gateway", bridge)
    monkeypatch.setattr(acp_runtime, "ask", fake_ask)
    ready = []
    command = {
        "task": "code_analysis",
        "question": "Read the document",
        "run_uuid": run_uuid,
        "agent_model_ref": "model",
        "resume": True,
        "target_dirs": [{
            "name": "documents",
            "path": str(doc_root),
            "material_role": "subject",
        }],
    }
    result = asyncio.run(acp_runtime.LensACPRuntime(config).answer(
        command,
        lambda *_args: None,
        lambda *_args: None,
        lambda: None,
        threading.Event(),
        on_checkpoint_ready=lambda: ready.append(True),
    ))

    assert result["answer"] == "Resumed answer"
    assert ready == [True]
    messages = seen["messages"]
    assert all("NEW PAYLOAD" not in str(item) for item in messages)
    tool_messages = [item for item in messages if item.get("role") == "tool"]
    assert [item["tool_call_id"] for item in tool_messages] == ["pending"]
    assert json.loads(tool_messages[0]["content"])["paths"] == ["documents/a.txt"]
    state = checkpoint.load_resume_state(run_uuid, str(tmp_path))
    assert "_resume_consumed" not in state.acp_state
    assert state.acp_state["final_answer"] == "Resumed answer"
    assert state.acp_state["turns_used"] == 2
    assert state.acp_state["remaining"] == 1
    assert state.acp_state["usage"] == {"total_tokens": 3}


def test_acp_custom_native_tool_roundtrip_returns_custom_tool_names(tmp_path):
    workspace = SourceWorkspace({"target_dirs": []})
    payload = {
        "messages": [{"role": "user", "content": "Patch"}],
        "tools": [{"type": "function", "function": {
            "name": "apply_patch", "description": "Patch", "parameters": {"type": "object"},
        }}],
        "_acp_custom_tools": ["apply_patch"],
    }
    seen = []

    def model(request):
        seen.append(request)
        assert "_acp_custom_tools" not in request
        return {"message": {"tool_calls": [{
            "id": "call_patch",
            "function": {"name": "apply_patch", "arguments": '{"input":"PATCH"}'},
        }]}}

    result = complete_with_sources(
        payload, model, workspace, threading.Event(), {}, max_turns=2, max_tools=1,
        notify=lambda *_args, **_kwargs: None,
    )
    assert result["custom_tool_names"] == ["apply_patch"]
    assert result["message"]["tool_calls"][0]["function"]["name"] == "apply_patch"
    assert "tools" in seen[0]


def test_acp_source_recorder_records_public_citations(tmp_path):
    from lensnode.consulted_sources import ConsultedSources

    (tmp_path / "code.py").write_text("FIRST = 39\nSECOND = 12\n")
    command = {"target_dirs": [{"name": "repo", "path": str(tmp_path)}]}
    workspace = SourceWorkspace(command)
    recorder = ConsultedSources(command)
    requests = []

    def model(request):
        requests.append(request)
        if len(requests) == 1:
            return {"message": {"tool_calls": [{
                "id": "read",
                "function": {"name": "read_source_file", "arguments": '{"path":"repo/code.py","start_line":2}'},
            }]}}
        return {"message": {"content": "Second line is 12."}}

    result = complete_with_sources(
        {"messages": [{"role": "user", "content": "Read"}], "tools": []},
        model, workspace, threading.Event(), {}, max_turns=3, max_tools=2,
        notify=lambda *_args, **_kwargs: None, source_recorder=recorder,
    )
    assert result["message"]["content"] == "Second line is 12."
    citations = recorder.citations("English")
    assert [(item["path"], item["start_line"], item["end_line"]) for item in citations] == [
        ("repo/code.py", 2, 2),
    ]
    assert "SECOND = 12" in citations[0]["source"]
    assert str(tmp_path) not in repr(citations)


def test_acp_token_budget_switches_to_tool_free_wrapup(tmp_path):
    workspace = SourceWorkspace({"target_dirs": []})
    budget = {"max_tokens": 100, "final_reserve_tokens": 20}
    requests = []

    def model(request):
        requests.append(request)
        if len(requests) == 1:
            return {
                "message": {"tool_calls": [{"id": "list", "function": {
                    "name": "list_source_files", "arguments": "{}",
                }}]},
                "usage": {"total_tokens": 85},
            }
        return {"message": {"content": "Wrapped up."}, "usage": {"total_tokens": 5}}

    result = complete_with_sources(
        {"messages": [{"role": "user", "content": "List"}], "tools": []},
        model, workspace, threading.Event(), {}, max_turns=3, max_tools=2,
        notify=lambda *_args, **_kwargs: None, token_budget=budget,
    )
    assert result["message"]["content"] == "Wrapped up."
    assert result["usage"] == {"total_tokens": 90}
    assert "tools" in requests[0]
    assert "tools" not in requests[1]


def test_acp_runtime_streams_chunks_and_resets_final_answer(monkeypatch, tmp_path):
    import asyncio
    from contextlib import contextmanager
    from types import SimpleNamespace
    from lensnode.plugins.runtime.codex import runtime as acp_runtime
    from lensnode.runtime_resources import RuntimeResources

    resources = RuntimeResources(
        root=tmp_path, skill_paths=[], context_skill_contents=[], skill_environments={},
        mcp_config_path=tmp_path / "mcp.json",
    )
    config = SimpleNamespace(
        acp_agent_path="/bin/true", workspace_path=str(tmp_path), tool_budget_max_calls=8,
        ai_gateway_url="http://gateway", token="private", request_timeout_s=20, deliverable_max_bytes=10000,
    )
    monkeypatch.setattr(acp_runtime, "prepare_runtime_resources", lambda *_args, **_kwargs: resources)
    monkeypatch.setattr(acp_runtime, "acp_runtime_available", lambda *_args: True)
    monkeypatch.setattr(acp_runtime, "cleanup_runtime_resources", lambda *_args: None)
    monkeypatch.setattr(acp_runtime, "create_config_ssl_context", lambda *_args: True)
    bridge_state = {}
    seen = {}

    @contextmanager
    def bridge(*_args, complete, observe, **_kwargs):
        bridge_state.update(complete=complete, observe=observe)
        yield "http://localhost/v1", "temporary"

    async def fake_ask(command, workspace, prompt, env, emit, **kwargs):
        seen["workspace"] = workspace
        seen["kwargs"] = kwargs
        emit("partial ")
        result = bridge_state["complete"]({"messages": [{"role": "user", "content": prompt}]},
                                          lambda _request: {"message": {"content": "Final answer"}})
        bridge_state["observe"](200)
        return result["message"]["content"]

    monkeypatch.setattr(acp_runtime, "serve_gateway", bridge)
    monkeypatch.setattr(acp_runtime, "ask", fake_ask)
    outputs = []

    def emit_output(content, reset=False):
        outputs.append((content, reset))

    run_workspace = tmp_path / "run-workspace"
    command = {
        "task": "general_chat", "question": "Question", "run_uuid": "stream-run",
        "agent_model_ref": "model", "workspace_path": str(run_workspace),
        "target_dirs": [{"name": "repo", "path": str(tmp_path)}],
    }
    result = asyncio.run(acp_runtime.LensACPRuntime(config).answer(
        command, lambda *_args: None, emit_output, lambda: None, threading.Event(),
    ))
    assert result["answer"] == "Final answer"
    assert seen["workspace"] == run_workspace
    assert run_workspace.is_dir()
    assert str(run_workspace) in seen["kwargs"]["additional_directories"]
    assert str(tmp_path) in seen["kwargs"]["additional_directories"]
    assert seen["kwargs"]["instruction"] == acp_runtime.ACP_INSTRUCTION
    assert outputs == [("partial ", False), ("Final answer", True)]


def test_acp_runtime_records_codex_session_tool_updates(monkeypatch, tmp_path):
    import asyncio
    from contextlib import contextmanager
    from types import SimpleNamespace
    from lensnode.plugins.runtime.codex import runtime as acp_runtime
    from lensnode.runtime_resources import RuntimeResources

    resources = RuntimeResources(
        root=tmp_path, skill_paths=[], context_skill_contents=[], skill_environments={},
        mcp_config_path=tmp_path / "mcp.json",
    )
    config = SimpleNamespace(
        acp_agent_path="/bin/true", workspace_path=str(tmp_path), tool_budget_max_calls=8,
        ai_gateway_url="http://gateway", token="private", request_timeout_s=20,
        deliverable_max_bytes=10000,
    )
    monkeypatch.setattr(acp_runtime, "prepare_runtime_resources", lambda *_args, **_kwargs: resources)
    monkeypatch.setattr(acp_runtime, "acp_runtime_available", lambda *_args: True)
    monkeypatch.setattr(acp_runtime, "cleanup_runtime_resources", lambda *_args: None)
    monkeypatch.setattr(acp_runtime, "create_config_ssl_context", lambda *_args: True)
    bridge_state = {}

    @contextmanager
    def bridge(*_args, complete, observe, **_kwargs):
        bridge_state.update(complete=complete, observe=observe)
        yield "http://localhost/v1", "temporary"

    async def fake_ask(_command, _workspace, prompt, _env, emit, **kwargs):
        on_update = kwargs["on_update"]
        on_update({
            "sessionUpdate": "tool_call", "toolCallId": "codex-1",
            "title": "cat /private/secret.txt", "kind": "execute", "status": "in_progress",
            "rawInput": {"command": "cat /private/secret.txt", "token": "sk-private-token"},
        })
        on_update({
            "sessionUpdate": "tool_call_update", "toolCallId": "codex-1",
            "status": "completed", "rawOutput": {"stdout": "PRIVATE OUTPUT"},
        })
        on_update({
            "sessionUpdate": "tool_call", "toolCallId": "codex-2",
            "title": "Editing files", "kind": "edit", "status": "in_progress",
            "rawInput": {"input": "PRIVATE DIFF"},
        })

        def model(_request):
            return {"message": {"content": "Final answer"}}

        result = bridge_state["complete"]({"messages": [{"role": "user", "content": prompt}]}, model)
        bridge_state["observe"](200)
        await asyncio.sleep(0)
        return result["message"]["content"]

    monkeypatch.setattr(acp_runtime, "serve_gateway", bridge)
    monkeypatch.setattr(acp_runtime, "ask", fake_ask)
    progress = []
    outputs = []
    command = {
        "task": "general_chat", "question": "Question", "run_uuid": "acp-updates-run",
        "agent_model_ref": "model", "target_dirs": [{"name": "repo", "path": str(tmp_path)}],
    }
    result = asyncio.run(acp_runtime.LensACPRuntime(config).answer(
        command,
        lambda message, detail: progress.append((message, detail)),
        outputs.append,
        lambda: None,
        threading.Event(),
    ))

    assert result["answer"] == "Final answer"
    assert outputs == ["Final answer"]
    events = [(detail["agent_event"], detail) for _message, detail in progress]
    model_events = [(event, detail) for event, detail in events if event.startswith("model.")]
    assert [event for event, _detail in model_events] == ["model.started", "model.completed"]
    assert model_events[0][1]["call_id"] == model_events[1][1]["call_id"]
    tool_events = [(event, detail) for event, detail in events if event.startswith("tool.")]
    started = {detail["call_id"]: detail for event, detail in tool_events if event == "tool.started"}
    assert set(started) == {"codex-1", "codex-2"}
    assert started["codex-1"]["name"] == "execute"
    assert started["codex-2"]["name"] == "edit"
    assert [
        (detail["call_id"], detail["status"])
        for event, detail in tool_events if event == "tool.completed"
    ] == [("codex-1", "completed")]
    assert [
        (detail["call_id"], detail["status"])
        for event, detail in tool_events if event == "tool.failed"
    ] == [("codex-2", "interrupted")]
    rendered = repr(progress)
    assert all(
        private not in rendered
        for private in ("PRIVATE", "/private/secret.txt", "sk-private-token", "cat ")
    )
