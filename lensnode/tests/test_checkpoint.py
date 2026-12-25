"""Tests for durable LensNode run checkpoints."""

import os
import sqlite3
import threading
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.base import empty_checkpoint

from lensnode import checkpoint


def test_checkpoint_saver_uses_rollback_journal(tmp_path, monkeypatch):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))

    try:
        saver.setup()
        journal_mode = saver.conn.execute(
            "PRAGMA journal_mode"
        ).fetchone()[0]
    finally:
        saver.conn.close()
        checkpoint._saver = None

    assert journal_mode == "delete"


def test_checkpoint_storage_is_private(tmp_path, monkeypatch):
    directory = tmp_path / "checkpoints"
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(directory))
    checkpoint._saver = None
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))

    try:
        database = directory / "lensnode.sqlite"
        assert os.stat(directory).st_mode & 0o777 == 0o700
        assert os.stat(database).st_mode & 0o777 == 0o600
    finally:
        saver.conn.close()
        checkpoint._saver = None


def test_checkpoint_saver_close_is_explicit_and_idempotent(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))

    assert checkpoint.close_checkpoint_saver() is True
    assert checkpoint._saver is None
    assert checkpoint.close_checkpoint_saver() is False
    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        saver.conn.execute("SELECT 1")


def test_tenant_checkpoint_stores_are_independent(tmp_path, monkeypatch):
    legacy_dir = tmp_path / "legacy"
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(legacy_dir))
    first = tmp_path / "tenants" / str(uuid4())
    second = tmp_path / "tenants" / str(uuid4())
    try:
        for root, value in ((first, "first"), (second, "second")):
            checkpoint.save_resume_metadata("same-run", root)
            checkpoint.save_initial_checkpoint("same-run", root, [AIMessage(content=value)])
            assert (root / "checkpoints" / "lensnode.sqlite").is_file()
        assert checkpoint.load_resume_state("same-run", first).messages[0].content == "first"
        assert checkpoint.load_resume_state("same-run", second).messages[0].content == "second"
        assert checkpoint.checkpoint_dir(tmp_path) == str(legacy_dir)
    finally:
        checkpoint.close_checkpoint_saver()


def test_tenant_checkpoint_rejects_database_symlink(tmp_path):
    directory = tmp_path / "tenants" / str(uuid4()) / "checkpoints"
    directory.mkdir(parents=True)
    (directory / "lensnode.sqlite").symlink_to(tmp_path / "other.sqlite")
    with pytest.raises(ValueError, match="Invalid Tenant checkpoint directory"):
        checkpoint.get_checkpoint_saver(directory.parent)


def test_checkpoint_metadata_schema_is_upgraded_additively(
    tmp_path,
    monkeypatch,
):
    database = tmp_path / "lensnode.sqlite"
    connection = sqlite3.connect(database)
    connection.execute(
        """
        CREATE TABLE lensnode_run_metadata (
            run_uuid TEXT PRIMARY KEY,
            route_decision TEXT NOT NULL,
            history_assistant_turns INTEGER NOT NULL,
            runtime_state TEXT NOT NULL DEFAULT '{}',
            updated_at REAL NOT NULL,
            orphaned_at REAL
        )
        """
    )
    connection.execute(
        """
        INSERT INTO lensnode_run_metadata (
            run_uuid,
            route_decision,
            history_assistant_turns,
            runtime_state,
            updated_at
        ) VALUES ('legacy-run', '{}', 0, '{}', 1)
        """
    )
    connection.commit()
    connection.close()
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None

    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    columns = {
        row[1]
        for row in saver.conn.execute(
            "PRAGMA table_info(lensnode_run_metadata)"
        ).fetchall()
    }
    legacy_row = saver.conn.execute(
        "SELECT run_uuid FROM lensnode_run_metadata"
    ).fetchone()
    checkpoint.close_checkpoint_saver()

    assert {"checkpoint_id", "schema_version"} <= columns
    assert legacy_row == ("legacy-run",)


def test_resume_fails_closed_without_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None

    with pytest.raises(
        checkpoint.CheckpointResumeError,
        match="checkpoint is missing",
    ):
        checkpoint.load_resume_state("missing-run", str(tmp_path))

    checkpoint._saver.conn.close()
    checkpoint._saver = None


def test_resume_fails_closed_when_checkpointing_is_disabled(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_ENABLED", "0")

    with pytest.raises(
        checkpoint.CheckpointResumeError,
        match="checkpointing is disabled",
    ):
        checkpoint.load_resume_state("run", str(tmp_path))


def test_resume_loads_checkpoint_and_frozen_runtime_metadata(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-000000000013"
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    saved = empty_checkpoint()
    saved["channel_values"] = {
        "messages": [AIMessage(content="checkpoint answer")]
    }
    checkpoint.save_resume_metadata(
        run_uuid,
        str(tmp_path),
        route_decision={"route": "plan_execute"},
        history_assistant_turns=2,
    )
    saver.put(
        checkpoint.thread_config(run_uuid),
        saved,
        {"source": "loop", "step": 1, "parents": {}},
        {},
    )
    checkpoint.save_runtime_state(
        run_uuid,
        str(tmp_path),
        capability_state={"successful_capabilities": ["skill"]},
        runtime_evidence={"record_validation": {"valid": True}},
        guardrail_state={
            "run_token_usage": {"total_tokens": 42},
            "tool_call_history": ["search:one"],
        },
        trace_state={
            "trace_schema_version": 1,
            "last_trace_seq": 12,
            "current_attempt": 2,
            "open_call_ids": ["model-1"],
            "open_span_ids": ["tool-1"],
            "parent_call_map": {"tool-1": "model-1"},
        },
        consulted_sources={
            "reads": [["/sources/demo.md", 1, 1, "answer"]],
            "searches": [],
        },
    )

    try:
        state = checkpoint.load_resume_state(run_uuid, str(tmp_path))
    finally:
        saver.conn.close()
        checkpoint._saver = None

    assert state.messages[0].content == "checkpoint answer"
    assert state.route_decision == {"route": "plan_execute"}
    assert state.history_assistant_turns == 2
    assert state.checkpoint_step == 1
    assert state.capability_state == {
        "successful_capabilities": ["skill"]
    }
    assert state.runtime_evidence == {
        "record_validation": {"valid": True}
    }
    assert state.guardrail_state == {
        "run_token_usage": {"total_tokens": 42},
        "tool_call_history": ["search:one"],
    }
    assert state.last_trace_seq == 12
    assert state.current_attempt == 2
    assert state.open_call_ids == ("model-1",)
    assert state.open_span_ids == ("tool-1",)
    assert state.parent_call_map == {"tool-1": "model-1"}
    assert state.consulted_sources == {
        "reads": [["/sources/demo.md", 1, 1, "answer"]],
        "searches": [],
    }


def test_route_update_preserves_runtime_state(tmp_path, monkeypatch):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-000000000019"
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    checkpoint.save_initial_checkpoint(run_uuid, str(tmp_path), [])
    checkpoint.save_runtime_state(
        run_uuid,
        str(tmp_path),
        guardrail_state={"run_token_usage": {"total_tokens": 17}},
    )
    checkpoint.save_resume_metadata(
        run_uuid,
        str(tmp_path),
        route_decision={"route": "direct_answer"},
    )

    try:
        state = checkpoint.load_resume_state(run_uuid, str(tmp_path))
    finally:
        saver.conn.close()
        checkpoint._saver = None

    assert state.route_decision == {"route": "direct_answer"}
    assert state.guardrail_state == {
        "run_token_usage": {"total_tokens": 17}
    }


def test_resume_rejects_runtime_state_for_a_stale_checkpoint_head(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-000000000020"
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    checkpoint.save_initial_checkpoint(run_uuid, str(tmp_path), [])
    checkpoint.save_runtime_state(
        run_uuid,
        str(tmp_path),
        guardrail_state={"run_token_usage": {"total_tokens": 17}},
    )
    saver.put(
        checkpoint.thread_config(run_uuid),
        empty_checkpoint(),
        {"source": "loop", "step": 1, "parents": {}},
        {},
    )

    try:
        with pytest.raises(
            checkpoint.CheckpointResumeError,
            match="checkpoint version does not match",
        ):
            checkpoint.load_resume_state(run_uuid, str(tmp_path))
    finally:
        saver.conn.close()
        checkpoint._saver = None


def test_resume_accepts_metadata_bound_to_checkpoint_ancestor(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-000000000023"
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    initial_config = checkpoint.save_initial_checkpoint(
        run_uuid,
        str(tmp_path),
        [],
    )
    checkpoint.save_runtime_state(
        run_uuid,
        str(tmp_path),
        guardrail_state={"run_token_usage": {"total_tokens": 17}},
    )
    advanced = empty_checkpoint()
    advanced["channel_values"] = {
        "messages": [AIMessage(content="advanced checkpoint")]
    }
    saver.put(
        initial_config,
        advanced,
        {"source": "loop", "step": 0, "parents": {}},
        {},
    )

    try:
        state = checkpoint.load_resume_state(run_uuid, str(tmp_path))
    finally:
        saver.conn.close()
        checkpoint._saver = None

    assert state.messages[0].content == "advanced checkpoint"
    assert state.checkpoint_step == 0
    assert state.guardrail_state == {
        "run_token_usage": {"total_tokens": 17}
    }


def test_resume_loads_persisted_pending_tool_results(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-000000000021"
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    saved_config = checkpoint.save_initial_checkpoint(
        run_uuid,
        str(tmp_path),
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "mcp__billing__create_invoice",
                        "args": {"amount": 100},
                        "id": "write-1",
                        "type": "tool_call",
                    }
                ],
            )
        ],
    )
    checkpoint.save_runtime_state(run_uuid, str(tmp_path))
    saver.put_writes(
        saved_config,
        [
            (
                "messages",
                ToolMessage(content="created", tool_call_id="write-1"),
            )
        ],
        task_id="tool-task-1",
    )

    try:
        state = checkpoint.load_resume_state(run_uuid, str(tmp_path))
    finally:
        saver.conn.close()
        checkpoint._saver = None

    assert state.pending_write_tool_call_ids == frozenset({"write-1"})


def test_checkpoint_and_metadata_writes_share_one_connection_lock(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    run_uuids = [f"concurrent-run-{index}" for index in range(4)]
    for run_uuid in run_uuids:
        checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
        checkpoint.save_initial_checkpoint(run_uuid, str(tmp_path), [])
    errors = []

    def write_graph(run_uuid):
        try:
            for _index in range(50):
                saver.put(
                    checkpoint.thread_config(run_uuid),
                    empty_checkpoint(),
                    {"source": "loop", "step": 1, "parents": {}},
                    {},
                )
        except Exception as exc:
            errors.append(exc)

    def write_metadata(run_uuid):
        try:
            for index in range(50):
                checkpoint.save_runtime_state(
                    run_uuid,
                    str(tmp_path),
                    capability_state={"index": index},
                )
        except Exception as exc:
            errors.append(exc)

    threads = [
        thread
        for run_uuid in run_uuids
        for thread in (
            threading.Thread(target=write_graph, args=(run_uuid,)),
            threading.Thread(target=write_metadata, args=(run_uuid,)),
        )
    ]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        saver.conn.close()
        checkpoint._saver = None

    assert errors == []


def test_expired_local_checkpoint_is_garbage_collected(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    monkeypatch.setenv("LENSNODE_CHECKPOINT_TTL_HOURS", "1")
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-000000000015"
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    saved = empty_checkpoint()
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    saver.put(
        checkpoint.thread_config(run_uuid),
        saved,
        {"source": "loop", "step": 1, "parents": {}},
        {},
    )
    saver.conn.execute(
        "UPDATE lensnode_run_metadata SET orphaned_at = 0"
    )
    saver.conn.commit()

    checkpoint.cleanup_expired_checkpoints(str(tmp_path))

    try:
        assert saver.get_tuple(checkpoint.thread_config(run_uuid)) is None
    finally:
        saver.conn.close()
        checkpoint._saver = None


def test_periodic_cleanup_preserves_active_run(tmp_path, monkeypatch):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    monkeypatch.setenv("LENSNODE_CHECKPOINT_TTL_HOURS", "1")
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-000000000016"
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    saved = empty_checkpoint()
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    saver.put(
        checkpoint.thread_config(run_uuid),
        saved,
        {"source": "loop", "step": 1, "parents": {}},
        {},
    )
    saver.conn.execute(
        "UPDATE lensnode_run_metadata SET orphaned_at = 0"
    )
    saver.conn.commit()

    checkpoint.cleanup_expired_checkpoints(
        str(tmp_path),
        active_run_uuids=[run_uuid],
    )

    try:
        assert saver.get_tuple(checkpoint.thread_config(run_uuid)) is not None
        orphaned_at = saver.conn.execute(
            """
            SELECT orphaned_at
            FROM lensnode_run_metadata
            WHERE run_uuid = ?
            """,
            (run_uuid,),
        ).fetchone()[0]
        assert orphaned_at is None
    finally:
        saver.conn.close()
        checkpoint._saver = None


def test_cleanup_starts_ttl_when_checkpoint_becomes_orphaned(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    monkeypatch.setenv("LENSNODE_CHECKPOINT_TTL_HOURS", "1")
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-000000000017"
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    saved = empty_checkpoint()
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    saver.put(
        checkpoint.thread_config(run_uuid),
        saved,
        {"source": "loop", "step": 1, "parents": {}},
        {},
    )
    saver.conn.execute(
        "UPDATE lensnode_run_metadata SET updated_at = 0"
    )
    saver.conn.commit()

    checkpoint.cleanup_expired_checkpoints(str(tmp_path))
    saver.conn.close()
    checkpoint._saver = None
    restarted_saver = checkpoint.get_checkpoint_saver(str(tmp_path))

    try:
        assert (
            restarted_saver.get_tuple(checkpoint.thread_config(run_uuid))
            is not None
        )
        orphaned_at = restarted_saver.conn.execute(
            """
            SELECT orphaned_at
            FROM lensnode_run_metadata
            WHERE run_uuid = ?
            """,
            (run_uuid,),
        ).fetchone()[0]
        assert orphaned_at is not None
    finally:
        restarted_saver.conn.close()
        checkpoint._saver = None


def test_restart_preserves_existing_orphan_timestamp(tmp_path, monkeypatch):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    run_uuid = "00000000-0000-0000-0000-000000000018"
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    saver.conn.execute(
        "UPDATE lensnode_run_metadata SET orphaned_at = ? WHERE run_uuid = ?",
        (1234.0, run_uuid),
    )
    saver.conn.commit()
    saver.conn.close()
    checkpoint._saver = None

    restarted_saver = checkpoint.get_checkpoint_saver(str(tmp_path))

    try:
        orphaned_at = restarted_saver.conn.execute(
            """
            SELECT orphaned_at
            FROM lensnode_run_metadata
            WHERE run_uuid = ?
            """,
            (run_uuid,),
        ).fetchone()[0]
        assert orphaned_at == 1234.0
    finally:
        restarted_saver.conn.close()
        checkpoint._saver = None


def test_checkpoint_ttl_hours_uses_effective_environment(monkeypatch):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_TTL_HOURS", "6.5")

    assert checkpoint.checkpoint_ttl_hours() == 6.5


def test_resume_replays_persisted_decision_gate_verdicts(tmp_path, monkeypatch):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-0000000000f1"
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    saved = empty_checkpoint()
    saved["channel_values"] = {"messages": [AIMessage(content="answer")]}
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    saver.put(
        checkpoint.thread_config(run_uuid),
        saved,
        {"source": "loop", "step": 1, "parents": {}},
        {},
    )
    checkpoint.save_runtime_state(run_uuid, str(tmp_path))
    verdicts = {
        "answer_supported": "unsupported",
        "evidence_sufficient": False,
    }

    try:
        assert checkpoint.save_decision_gates(run_uuid, str(tmp_path), verdicts)
        state = checkpoint.load_resume_state(run_uuid, str(tmp_path))
    finally:
        saver.conn.close()
        checkpoint._saver = None

    assert state.decision_gates == verdicts


def test_resume_defaults_to_no_decision_gate_verdicts(tmp_path, monkeypatch):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-0000000000f2"
    saver = checkpoint.get_checkpoint_saver(str(tmp_path))
    saved = empty_checkpoint()
    saved["channel_values"] = {"messages": [AIMessage(content="answer")]}
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    saver.put(
        checkpoint.thread_config(run_uuid),
        saved,
        {"source": "loop", "step": 1, "parents": {}},
        {},
    )
    checkpoint.save_runtime_state(run_uuid, str(tmp_path))

    try:
        state = checkpoint.load_resume_state(run_uuid, str(tmp_path))
    finally:
        saver.conn.close()
        checkpoint._saver = None

    assert state.decision_gates == {}


def test_resume_roundtrips_acp_state(tmp_path, monkeypatch):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-000000000024"
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    checkpoint.save_initial_checkpoint(run_uuid, str(tmp_path), [])
    saved = {
        "messages": [{"role": "user", "content": "Question"}],
        "turns_used": 2,
        "remaining": 3,
        "usage": {"total_tokens": 11},
        "message_result": None,
        "final_answer": "Answer",
        "evidence": {"artifact_required": True},
        "capability_state": {"success_count": 1},
        "approved": ["Answer"],
        "outcome": "completed",
        "termination_detail": {"reason": "done"},
        "deliverables": {"deliverables/report.html": "upload-id"},
    }
    checkpoint.save_runtime_state(run_uuid, str(tmp_path), acp_state=saved)

    try:
        state = checkpoint.load_resume_state(run_uuid, str(tmp_path))
    finally:
        checkpoint.close_checkpoint_saver()

    assert state.acp_state == saved


def test_resume_rejects_invalid_acp_state(tmp_path, monkeypatch):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-000000000025"
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    checkpoint.save_initial_checkpoint(run_uuid, str(tmp_path), [])
    checkpoint.save_runtime_state(run_uuid, str(tmp_path), acp_state=["invalid"])

    try:
        with pytest.raises(checkpoint.CheckpointResumeError, match="ACP state is invalid"):
            checkpoint.load_resume_state(run_uuid, str(tmp_path))
    finally:
        checkpoint.close_checkpoint_saver()


def test_resume_defaults_missing_acp_state(tmp_path, monkeypatch):
    monkeypatch.setenv("LENSNODE_CHECKPOINT_DIR", str(tmp_path))
    checkpoint._saver = None
    run_uuid = "00000000-0000-0000-0000-000000000026"
    checkpoint.save_resume_metadata(run_uuid, str(tmp_path))
    checkpoint.save_initial_checkpoint(run_uuid, str(tmp_path), [])
    checkpoint.save_runtime_state(run_uuid, str(tmp_path))

    try:
        state = checkpoint.load_resume_state(run_uuid, str(tmp_path))
    finally:
        checkpoint.close_checkpoint_saver()

    assert state.acp_state == {}
