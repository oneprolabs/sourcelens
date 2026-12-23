"""Verify template output from an unattended ACP Run before attachment publication."""

import asyncio
import json
import re
import shutil
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from lensnode import acp_runtime
from lensnode.runtime_resources import RuntimeResources

SKILL = Path(__file__).resolve().parents[2] / "skills" / "engineering-report"
FILENAME = "engineering-report.html"


@pytest.fixture
def resources(tmp_path):
    """Load the published Skill assets into a fresh Run directory."""

    skill = tmp_path / "skills" / SKILL.name
    shutil.copytree(SKILL, skill)
    return RuntimeResources(
        root=tmp_path, skill_paths=[str(skill)], context_skill_contents=[],
        skill_environments={}, mcp_config_path=tmp_path / "mcp.json",
    )


def script_arguments(payload):
    """Use the invocation documented in the Engineering Report Skill."""

    return {
        "skill": SKILL.name, "script": "scripts/render_report.py",
        "args": ["--output", "{{SOURCELENS_DELIVERABLE_DIR}}/" + FILENAME],
        "stdin": json.dumps(payload, ensure_ascii=False),
    }


@pytest.mark.parametrize(
    ("people", "profile_fields"),
    [([], {"automation_task_name": "研发日报"}), (["张三", "李四"], {"engineering_report_required": True})],
)
def test_acp_report_publishes_verified_template_only(monkeypatch, resources, people, profile_fields):
    """Different report data reaches staging with the CSS from the same template."""

    config = SimpleNamespace(
        acp_agent_path="/bin/true", workspace_path=str(resources.root), tool_budget_max_calls=6,
        ai_gateway_url="http://gateway", token="private", request_timeout_s=20, deliverable_max_bytes=20000,
    )
    monkeypatch.setattr(acp_runtime, "prepare_runtime_resources", lambda *_args, **_kwargs: resources)
    monkeypatch.setattr(acp_runtime, "acp_runtime_available", lambda *_args: True)
    monkeypatch.setattr(acp_runtime, "cleanup_runtime_resources", lambda *_args: None)
    monkeypatch.setattr(acp_runtime, "create_config_ssl_context", lambda *_args: True)
    bridge_state = {}
    staged = {}
    title = f"研发日报 <{len(people)}>"

    def make_stager(command, _resources, _config, _emit):
        def stage(path):
            staged[path] = (resources.root / path).read_text(encoding="utf-8")
            command["_deliverables"][path] = "published-report"
            return '{"ok":true}'
        return stage

    @contextmanager
    def bridge(*_args, complete, observe, **_kwargs):
        bridge_state.update(complete=complete, observe=observe)
        yield "http://localhost/v1", "temporary"

    async def fake_ask(*_args, **_kwargs):
        step = 0

        def model(request):
            nonlocal step
            step += 1
            latest = request["messages"][-1]["content"]
            if step == 1:
                names = {entry["function"]["name"] for entry in request["tools"]}
                assert {"run_skill_script", "save_automation_file"} <= names
                assert not names & {"run_skill_transform", "call_skill_api", "append_file"}
                return tool_reply("save_automation_file", {"filename": "alternative.html", "content": "<h1>Draft</h1>"})
            if step == 2:
                assert json.loads(latest)["ok"] is False
                return {"message": {"content": "No report attachment."}}
            if step == 3:
                assert FILENAME in latest
                assert not staged
                return tool_reply("run_skill_script", script_arguments({
                    "title": title, "coverage": "本次数据源覆盖",
                    "people": [
                        {"name": name, "completed": [], "in_progress": [], "risks": "无", "comment": "复核",
                         "observed_completion": True}
                        for name in people
                    ],
                }))
            assert json.loads(latest) == {"ok": True, "filename": FILENAME}
            return {"message": {"content": "Report complete."}}

        result = bridge_state["complete"]({"messages": []}, model)
        bridge_state["observe"](200)
        return result["message"]["content"]

    monkeypatch.setattr("lensnode.agent_tools._build_deliverable_stager", make_stager)
    monkeypatch.setattr(acp_runtime, "serve_gateway", bridge)
    monkeypatch.setattr(acp_runtime, "ask", fake_ask)
    command = {
        "task": "general_chat", "question": "Summarize the data.",
        "run_uuid": "report-run", "agent_model_ref": "model", "tenant_uuid": "tenant", "admission_id": "admission",
        **profile_fields, "automation_deliverables_v1": True, "chatgpt_read_only_v1": True,
    }
    result = asyncio.run(acp_runtime.LensACPRuntime(config).answer(
        command, lambda *_args: None, lambda *_args: None, lambda: None, threading.Event(),
    ))
    assert result["outcome"] == "completed"
    path = f"deliverables/{FILENAME}"
    assert command["_deliverables"] == {path: "published-report"}
    assert list(staged) == [path]
    markup = staged[path]
    css = re.compile(r"<style>.*?</style>", re.DOTALL)
    assert css.search(markup)[0] == css.search((SKILL / "templates/report.html").read_text(encoding="utf-8"))[0]
    assert f"研发日报 &lt;{len(people)}&gt;" in markup
    assert markup.count("<article") == len(people)
    assert all(name in markup for name in people)


def tool_reply(name, arguments):
    """Return one model tool call through the normal ACP bridge contract."""

    return {"message": {"tool_calls": [{"id": name, "function": {
        "name": name, "arguments": json.dumps(arguments, ensure_ascii=False),
    }}]}}


@pytest.mark.parametrize("asset", ["scripts/render_report.py", "templates/report.html", "templates/person.html"])
def test_unattended_report_will_not_execute_a_changed_bundle(resources, asset):
    """Reject changed files despite the trusted name, and reject unapproved script calls."""

    tools, _, _ = acp_runtime.prepare_acp_tools(
        {"automation_deliverables_v1": True}, resources,
        SimpleNamespace(workspace_path=str(resources.root), deliverable_max_bytes=20000),
        None, None, lambda *_args: None,
    )
    run_script = next(tool for tool in tools if tool.name == "run_skill_script")
    arguments = script_arguments({"title": "Title", "coverage": "Complete", "people": []})
    denied = run_script.invoke({**arguments, "script": "scripts/other.py"})
    assert denied["error"] == "AUTOMATION_SKILL_SCRIPT_NOT_APPROVED"
    assert run_script.invoke({**arguments, "args": ["--output", "somewhere.html"]})["ok"] is False
    assert run_script.invoke({**arguments, "stdin": "{}"})["error"] == "INVALID_REPORT_DATA"
    path = Path(resources.skill_paths[0]) / asset
    path.write_bytes(path.read_bytes() + b"\n")
    assert run_script.invoke(arguments)["error"] == "UNVERIFIED_REPORT_BUNDLE"
    assert not (resources.root / "deliverables").exists()
