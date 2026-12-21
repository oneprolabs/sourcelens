"""Verify the approved TestPlanIt job's isolation and artifact contract."""

import hashlib
import io
import json
import threading
import zipfile
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from lensnode.agent_runtime import testplanit_automation as runner

ENTRYPOINT = """
import argparse
import json
import os
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--timezone")
parser.add_argument("--output-dir", type=Path)
parser.add_argument("--facts-dir", type=Path)
args = parser.parse_args()
assert set(os.environ) - {"LC_CTYPE", "__CF_USER_TEXT_ENCODING"} == {"TESTPLANIT_URL", "TESTPLANIT_TOKEN"}
assert os.environ["TESTPLANIT_TOKEN"] == "fixture-testplanit-token"
args.output_dir.mkdir()
args.facts_dir.mkdir()
(args.facts_dir / "private.json").write_text(os.environ["TESTPLANIT_TOKEN"])
dashboard = args.output_dir / "00-testplanit-dashboard.html"
dashboard.write_text("<html><p>Approved dashboard</p></html>")
project = args.output_dir / "project.html"
project.write_text("<html><p>Project report</p></html>")
(args.output_dir / "daily-report-manifest.json").write_text(json.dumps({
    "dashboard": dashboard.name, "reportCount": 1, "factsDir": str(args.facts_dir),
    "reports": [{"file": str(project), "dataGaps": []}],
}))
"""


@pytest.fixture
def job(monkeypatch, tmp_path):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("SKILL.md", "# Fixture")
        bundle.writestr("scripts/generate_daily_reports.py", ENTRYPOINT)
    data = archive.getvalue()
    digest = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(runner, "PACKAGE_HASH", digest)
    monkeypatch.setattr(runner, "PACKAGE_TREE_HASH", runner._package_tree_hash(data))
    monkeypatch.setattr(runner, "_download_skill_package", lambda *_: data)
    monkeypatch.setenv("LENS_TESTPLANIT_AUTOMATION_ORIGIN", "https://testplanit.example")
    monkeypatch.delenv("LENS_TESTPLANIT_GITHUB_PROXY", raising=False)
    monkeypatch.setenv("UNRELATED_NODE_SECRET", "must-not-be-available")
    files = {}

    def stager(command, resources, config, emit_event):
        def stage(path):
            files[path.split("/")[-1]] = (resources.root / path).read_text()
            command["_deliverables"][path] = path
            return '{"ok": true}'
        return stage

    monkeypatch.setattr("lensnode.agent_tools._build_deliverable_stager", stager)
    config = SimpleNamespace(workspace_path=tmp_path, deliverable_max_bytes=10000)
    command = {
        "chatgpt_read_only_v1": True, "automation_deliverables_v1": True,
        "tenant_uuid": "fixture-tenant", "admission_id": "fixture-admission",
        "automation_reference_time": datetime.now(timezone.utc).isoformat(),
        "loaded_skills": [{
            "skill_package_name": runner.PACKAGE, "package_hash": digest,
            "environment": {
                "TESTPLANIT_URL": "https://testplanit.example",
                "TESTPLANIT_TOKEN": "fixture-testplanit-token",
                "UNAPPROVED": "must-not-be-available",
            },
        }],
    }
    return config, command, files


def run_job(job):
    config, command, _ = job
    return runner._collect_report(config, command, threading.Event(), lambda: None, lambda _: None)


def test_approved_job_runs_in_isolation_and_stages_only_public_reports(job):
    assert run_job(job)["status"] == "done"
    config, _, files = job
    assert list(files) == [runner.DASHBOARD, runner.MANIFEST, "project.html"]
    manifest = json.loads(files[runner.MANIFEST])
    assert manifest["reports"][0]["file"] == "project.html"
    assert "factsDir" not in manifest
    assert list(config.workspace_path.iterdir()) == []


@pytest.mark.parametrize("mode", ["different origin", "unprotected", "different package bytes"])
def test_unapproved_job_cannot_produce_deliverables(job, mode, monkeypatch):
    _, command, files = job
    if mode == "different origin":
        command["loaded_skills"][0]["environment"]["TESTPLANIT_URL"] = "https://elsewhere.example"
    elif mode == "unprotected":
        command.pop("admission_id")
    else:
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("SKILL.md", "# Fixture")
            bundle.writestr("scripts/generate_daily_reports.py", ENTRYPOINT + "\nraise SystemExit(1)")
        monkeypatch.setattr(runner, "_download_skill_package", lambda *_: archive.getvalue())
    with pytest.raises(runner.TestPlanItAutomationError, match="AUTOMATION_TOOL_GRANT_REQUIRED"):
        run_job(job)
    assert not files


def test_repacking_does_not_change_the_content_fingerprint():
    packed = []
    for compression in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", compression) as archive:
            archive.writestr("skill/script.py", ENTRYPOINT)
        packed.append(stream.getvalue())
    assert packed[0] != packed[1]
    assert runner._package_tree_hash(packed[0]) == runner._package_tree_hash(packed[1])
