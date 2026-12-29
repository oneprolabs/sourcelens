"""Verify template output from an ACP report Run before attachment publication."""

import asyncio
import json
import re
import shutil
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from lensnode.plugins.runtime.codex import runtime as acp_runtime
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
                assert {"append_file", "call_skill_api"}.isdisjoint(names)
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
                        person("github", f"example-{index}", name="Daily nickname")
                        for index in range(len(people))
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
        "workspace_guide": "| 账号 | 真实姓名 |\n| --- | --- |\n" + "\n".join(
            f"| github:example-{index} | {name} |" for index, name in enumerate(people)
        ),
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
    assert filter_names(markup) == people


def tool_reply(name, arguments):
    """Return one model tool call through the normal ACP bridge contract."""

    return {"message": {"tool_calls": [{"id": name, "function": {
        "name": name, "arguments": json.dumps(arguments, ensure_ascii=False),
    }}]}}


def report_tool(resources, guide=""):
    """Build the scheduled report tool with the Run's frozen guide."""

    tools, _, _ = acp_runtime.prepare_acp_tools(
        {"automation_deliverables_v1": True, "workspace_guide": guide}, resources,
        SimpleNamespace(workspace_path=str(resources.root), deliverable_max_bytes=20000),
        None, None, lambda *_args: None,
    )
    return next(tool for tool in tools if tool.name == "run_skill_script")


def person(provider, account, **fields):
    """Build an authored card that may contain an unstable display name."""

    return {
        "identity": {"provider": provider, "account": account}, "name": "Nickname (project and role)",
        "completed": [], "in_progress": [], "risks": "Pending review", "comment": "Observed activity",
        "observed_completion": False, **fields,
    }


def render_people(tool, resources, people, **fields):
    """Read the final artifact produced by the normal scheduled tool."""

    result = tool.invoke(script_arguments({"title": "Title", "coverage": "Complete", "people": people, **fields}))
    assert result == {"ok": True, "filename": FILENAME}
    return (resources.root / "deliverables" / FILENAME).read_text(encoding="utf-8")


def filter_names(markup):
    """Extract the generated person labels, excluding All."""

    return re.findall(r'<label for="f-person-\d+">([^<]+)</label>', markup)


def test_report_uses_frozen_guide_names_and_keeps_unknown_accounts_distinct(resources):
    guide = (
        "| 账号 | 真实姓名 | 说明 |\n| --- | --- | --- |\n"
        "| `alice-dev` / `jira:alice` | 林晓 | Confirmed aliases |\n"
        "| `gitlab:other` | 林晓 | Different person |\n"
        "| inactive | 未活动成员 | |\n"
    )
    tool = report_tool(resources, guide)
    first = render_people(tool, resources, [person("github", "alice-dev", name="Ali")])
    assert filter_names(first) == ["林晓"]

    second = render_people(tool, resources, [
        person("jira", "alice", in_progress=["Verify SL-12"], comment="Validation in progress"),
        person("github", "alice-dev", completed=["Merged PR 10"], in_progress=["Verify SL-12"],
               observed_completion=True),
        person("gitlab", "other", completed=["Other person's evidence"]),
        person("gitlab", "alice", completed=["Unconfirmed GitLab identity"]),
        person("jira", "alice-dev1", completed=["Similar login is not a match"]),
    ], workspace_guide="| 账号 | 真实姓名 |\n| --- | --- |\n| alice-dev1 | Forged |")
    assert filter_names(second) == ["林晓", "林晓", "GitLab · alice", "Jira · alice-dev1"]
    assert "Nickname" not in second and "未活动成员" not in second and "Forged" not in second
    cards = re.findall(r"<article.*?</article>", second, re.DOTALL)
    assert all(value in cards[0] for value in ("Verify SL-12", "Merged PR 10", "Validation in progress", "status-ok"))
    assert cards[0].count("Verify SL-12") == 1
    assert "Other person&#x27;s evidence" not in cards[0]
    assert "Other person&#x27;s evidence" in cards[1]


def test_report_does_not_guess_conflicting_aliases(resources):
    tool = report_tool(resources, (
        "| 账号 | 真实姓名 |\n| --- | --- |\n"
        "| alice-dev / jira:shared | Alice |\n"
        "| bob-dev / jira:shared | Bob |\n"
    ))
    markup = render_people(tool, resources, [
        person("jira", "shared"), person("github", "alice-dev"), person("github", "bob-dev"),
    ])
    assert filter_names(markup) == ["Jira · shared", "Alice", "Bob"]


def test_report_leaves_unverified_names_and_distinct_connections_separate(resources):
    tool = report_tool(resources, "```markdown\n| Account | Display name |\n| --- | --- |\n| alice | Wrong |\n```")
    markup = render_people(tool, resources, [
        person("gitlab", "alice", identity={"provider": "gitlab", "account": "alice", "connection": "first"}),
        person("gitlab", "alice", identity={"provider": "gitlab", "account": "alice", "connection": "second"}),
        person("jira", "unused", identity=None, name="Source display name"),
        person("jira", "unused", identity=None, name="Source display name"),
    ])
    assert filter_names(markup) == ["GitLab · alice", "GitLab · alice", "Source display name", "Source display name"]


@pytest.mark.parametrize("identity", [None, {"provider": "jira", "account": ""}, {"provider": "other", "account": "a"}])
def test_report_rejects_malformed_or_missing_identity(resources, identity):
    tool = report_tool(resources)
    card = person("jira", "alice", identity=identity)
    if identity is None:
        del card["identity"]
    payload = {"title": "Title", "coverage": "Complete", "people": [card]}
    assert tool.invoke(script_arguments(payload))["error"] == "INVALID_REPORT_DATA"
    assert not (resources.root / "deliverables").exists()


@pytest.mark.parametrize("asset", ["scripts/render_report.py", "templates/report.html", "templates/person.html"])
def test_acp_report_rejects_a_changed_bundle(resources, asset):
    """Reject changed files despite the trusted name, and reject unapproved script calls."""

    run_script = report_tool(resources)
    arguments = script_arguments({"title": "Title", "coverage": "Complete", "people": []})
    denied = run_script.invoke({**arguments, "script": "scripts/other.py"})
    assert denied["error"] == "AUTOMATION_SKILL_SCRIPT_NOT_APPROVED"
    assert run_script.invoke({**arguments, "args": ["--output", "somewhere.html"]})["ok"] is False
    assert run_script.invoke({**arguments, "stdin": "{}"})["error"] == "INVALID_REPORT_DATA"
    path = Path(resources.skill_paths[0]) / asset
    path.write_bytes(path.read_bytes() + b"\n")
    assert run_script.invoke(arguments)["error"] == "UNVERIFIED_REPORT_BUNDLE"
    assert not (resources.root / "deliverables").exists()
