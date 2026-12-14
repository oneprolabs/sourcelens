"""Exercise report aggregation through the authorized evidence reader."""

import json
from types import SimpleNamespace

import httpx
import pytest
from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

from lensnode import agent_runtime
from lensnode.agent_runtime.deliverable import AutomaticDeliverables
from lensnode.agent_runtime.outcomes import _execution_outcome
from lensnode.plugin_agent import prepare_agent_extensions

PROVIDERS = ("jira", "gitlab", "github")
URL = "https://example.test/work"


def report(tmp_path, *, count=850, distinct_people=False, incomplete=None):
    """Persist synthetic source facts shaped by the activity evidence contract."""
    command = {
        "run_uuid": "activity-report",
        "loaded_plugins": [
            {
                "plugin_key": provider, "plugin_version": "1.0.0", "connection_uuid": provider,
                "tools": [{"key": f"{provider}_activity_summary", "side_effect": "none"}],
            }
            for provider in PROVIDERS
        ],
    }
    extensions = prepare_agent_extensions(command, tmp_path)
    store = extensions.extensions[0].store
    for shard, provider in enumerate(PROVIDERS):
        records = [
            {
                "provider": provider, "id": str(index), "kind": "issues", "event": "updated",
                "event_actor": {
                    "identity": str(index) if distinct_people else "alice", "name": "Alice", "verified": True,
                },
                "roles": {"assignee": {"identity": "owner", "name": "Owner", "verified": True}},
                "resources": ["example"], "timestamp": "2026-12-14T01:00:00Z",
                "title": "Example activity " + "x" * 600, "url": f"{URL}/{index}",
            }
            for index in range(shard, count, len(PROVIDERS))
        ]
        if provider == "jira":
            records[0]["event_actor"] = None
        evidence = {
            "records": records, "complete": provider != incomplete,
            "scope": {"since": "2026-12-14T00:00:00Z", "until": "2026-12-14T02:00:00Z"},
            "resources": [{"resource": "example", "complete": provider != incomplete}],
        }
        binding = (provider, provider, "1.0.0", f"{provider}_activity_summary")
        store.record(*binding, {}, {"ok": True, "_evidence": evidence})
        if provider == "jira":
            overlap = {**evidence, "records": records[:1]}
            store.record(*binding, {"projects": ["example"]}, {"ok": True, "_evidence": overlap})
    return command, extensions


def test_large_activity_report_reads_exact_totals_and_traceable_examples_in_one_page(tmp_path):
    _, extensions = report(tmp_path)
    tool = extensions.tools[0]

    page = json.loads(tool.invoke({"view": "activity_summary"}))
    assert page["ok"] and page["read_progress"]["complete"] and page["next_page"] is None
    assert page["activity_count"] == sum(row["count"] for row in page["records"]) == 850
    assert len(page["records"]) == 4
    assert {row["provider"] for row in page["records"]} == set(PROVIDERS)
    assert any(row["attribution"] == "assignee_not_actor" and row["name"] == "Owner" for row in page["records"])
    assert all(row["events"] == {"updated": row["count"]} for row in page["records"])
    assert all(row["kinds"] == {"issues": row["count"]} for row in page["records"])
    assert len({row["group_id"] for row in page["records"]}) == 4
    assert extensions.completion_checks("Report ready") == []
    evidence = extensions.evidence()["plugin_evidence"]["tool-results"]
    assert evidence["view"] == "activity_summary" and evidence["activity_count"] == 850
    example = page["records"][0]["examples"][0]
    raw = json.loads(tool.invoke({"record_ids": [example["evidence_id"]]}))
    assert raw["records"][0]["url"] == example["url"]
    assert example["url"].startswith(URL)
    assert not raw["read_progress"]["complete"]


def test_summary_coverage_is_bound_to_the_snapshot_and_survives_resume(tmp_path):
    command, extensions = report(tmp_path, count=24, distinct_people=True)
    first = json.loads(extensions.tools[0].invoke({"view": "activity_summary", "limit": 12}))
    assert first["next_page"]["arguments"]["view"] == "activity_summary"
    assert not first["read_progress"]["complete"]
    assert extensions.completion_checks("Report ready")

    restored = prepare_agent_extensions(command, tmp_path)
    second = json.loads(restored.tools[0].invoke(first["next_page"]["arguments"]))
    assert second["read_progress"]["complete"]
    assert restored.completion_checks("Report ready") == []
    store = restored.extensions[0].store
    entry = next(iter(store.entries.values()))
    result = entry["result"]
    source = result["_evidence"]
    revised = {**source["records"][0], "title": "Corrected source title"}
    store.record(
        entry["provider"], entry["connection"], entry["version"], entry["tool"], entry["arguments"],
        {**result, "_evidence": {**source, "records": [revised, *source["records"][1:]]}},
    )
    assert restored.completion_checks("Report ready")


def test_reading_only_the_last_summary_page_cannot_finish_review(tmp_path):
    """Summary pagination requires every group to be consumed."""

    _, extensions = report(tmp_path, count=24, distinct_people=True)
    tool = extensions.tools[0]
    late = json.loads(tool.invoke({"view": "activity_summary", "offset": 12, "limit": 12}))
    assert late["next_page"]["arguments"]["offset"] == 0
    assert extensions.completion_checks("Report ready")
    first = json.loads(tool.invoke(late["next_page"]["arguments"]))
    assert first["read_progress"]["complete"]
    assert not extensions.completion_checks("Report ready")


def test_summary_reports_a_source_gap_even_after_all_groups_are_read(tmp_path):
    _, extensions = report(tmp_path, incomplete="github")
    page = json.loads(extensions.tools[0].invoke({"view": "activity_summary"}))
    assert page["read_progress"]["complete"]
    assert page["_evidence"]["complete"] is False
    assert {source["provider"] for source in page["sources"] if not source["coverage"]["complete"]} == {"github"}
    outcome, detail = _execution_outcome(
        capability_middleware=SimpleNamespace(failed_sources=set(), recovered_sources=set()),
        evidence_requirement="tool_result", truncated=False, stop_reason=None, runtime_evidence=extensions.evidence(),
    )
    assert outcome == "partial"
    assert detail["reason"] == "source_coverage_incomplete"


@pytest.mark.parametrize("scope", ["warning", "unresolved"])
def test_successful_summaries_do_not_hide_a_failed_provider_request(tmp_path, scope):
    """A complete saved rollup does not prove a failed request recovered."""

    _, extensions = report(tmp_path)
    extensions.tools[0].invoke({"view": "activity_summary"})
    evidence = extensions.evidence()
    source = "plugin:gitlab_activity_summary"
    failure = {"source": source, "scope": scope}
    capability = SimpleNamespace(failure_records={"request": failure})
    outcome, detail = _execution_outcome(
        capability_middleware=capability, evidence_requirement="tool_result", truncated=False,
        stop_reason=None, runtime_evidence=evidence, execution_gate_enabled=False,
    )
    assert outcome == "partial" and detail["sources"] == [source]
    failure["scope"] = "recovered"
    assert _execution_outcome(
        capability_middleware=capability, evidence_requirement="tool_result", truncated=False,
        stop_reason=None, runtime_evidence=evidence, execution_gate_enabled=False,
    ) == ("completed", {})


def test_activity_overview_delivers_a_reviewed_report_without_reading_raw_pages(monkeypatch, tmp_path):
    """Use the real graph, evidence gate and staging flow with scripted model responses."""

    command, extensions = report(tmp_path)
    evidence = {"artifact_required": True}
    uploads = []
    reviews = []
    calls = []
    client = httpx.Client

    def stage(request):
        uploads.append(request.read())
        return httpx.Response(201, json={"uuid": "activity-output"})

    def fake_client(*args, **kwargs):
        return client(*args, transport=httpx.MockTransport(stage), **kwargs)

    monkeypatch.setattr("lensnode.agent_tools.httpx.Client", fake_client)
    config = SimpleNamespace(
        deliverable_upload_url="http://preview.test/upload", deliverable_max_bytes=10_000,
        token="test-node", tls_skip_verify=False, tls_ca_file=None, request_timeout_s=5,
    )
    collector = AutomaticDeliverables(command, SimpleNamespace(root=tmp_path), config, evidence=evidence)

    @tool
    def write_report(count: int, reference: str) -> str:
        """Write the report to the final output directory."""

        (collector.directory / "report.md").write_text(
            f"# Activity report\n\n{count} activities. [Source]({reference})\n", encoding="utf-8",
        )
        return "Report written."

    class Model(FakeMessagesListChatModel):
        def bind_tools(self, *args, **kwargs):
            return self

        def _generate(self, messages, *args, **kwargs):
            calls.append(1)
            if len(calls) == 2:
                response = next(message for message in messages if isinstance(message, ToolMessage))
                summary = json.loads(response.content)
                assert summary["read_progress"]["complete"]
                self.responses[1].tool_calls[0]["args"].update(
                    count=summary["activity_count"], reference=summary["records"][0]["examples"][0]["url"],
                )
            return super()._generate(messages, *args, **kwargs)

    def review(question, answer, data, **kwargs):
        reviews.append(data)
        assert data["plugin_evidence"]["tool-results"]["activity_count"] == 850
        assert data["review_completeness"] == "complete"
        assert not data.get("retrieved_evidence")
        assert "850 activities" in data["answer_artifacts"][0]["content"]
        return {"answer_supported": "supported"}

    state = SimpleNamespace(
        command=command, question="Create an activity overview", runtime_evidence=evidence,
        decision_policy=SimpleNamespace(has_evidence_gates=lambda: True, post_run_checks=review),
        agent_extensions=extensions, deliverable_collector=collector,
    )
    graph = create_agent(Model(responses=[
        AIMessage(content="", tool_calls=[
            {"id": "summary", "name": "read_tool_evidence", "args": {"view": "activity_summary"}},
        ]),
        AIMessage(content="", tool_calls=[{"id": "write", "name": "write_report", "args": {}}]),
        AIMessage(content="The report is attached."),
    ]), tools=[*extensions.tools, write_report], middleware=[agent_runtime._build_evidence_middleware(state)])
    result = graph.invoke({"messages": [{"role": "user", "content": state.question}]})

    assert result["messages"][-1].content == "The report is attached."
    assert [message.name for message in result["messages"] if isinstance(message, ToolMessage)] == [
        "read_tool_evidence", "write_report",
    ]
    assert len(calls) == 3 and len(reviews) == len(uploads) == 1
    assert URL.encode() in uploads[0]
    assert command["_deliverables"] == {"deliverables/report.md": "activity-output"}
    assert _execution_outcome(
        capability_middleware=None, evidence_requirement="artifact", truncated=False,
        stop_reason=None, runtime_evidence=evidence,
    ) == ("completed", {})
