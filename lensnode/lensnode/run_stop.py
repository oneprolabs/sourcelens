"""Persist cancellation fences and stop confirmations for Runs."""

import hashlib
import json
import sqlite3
import uuid
from contextlib import contextmanager

from .tenant_storage import TenantPaths

try:
    import fcntl
except ImportError:
    fcntl = None


class RunExecutionLock:
    """Own one POSIX advisory lock for a Run execution lifetime."""

    def __init__(self, handle):
        self._handle = handle

    def release(self):
        """Release the lock and close its descriptor."""

        if self._handle is None:
            return
        try:
            fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        finally:
            self._handle.close()
            self._handle = None


class RunStopStore:
    """Keep a cancellation fence across reconnects and LensNode restarts."""

    def __init__(self, workspace_path):
        paths = TenantPaths.for_workspace(workspace_path)
        self.path = paths.run_stop_database
        self.lock_path = paths.run_execution_locks

    @property
    def workspace_id(self):
        """Return the identity shared by every process using this workspace."""

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT value FROM metadata WHERE key = 'workspace_id'"
            ).fetchone()
            if row is None:
                workspace_id = str(uuid.uuid4())
                connection.execute(
                    "INSERT INTO metadata (key, value) VALUES ('workspace_id', ?)",
                    (workspace_id,),
                )
                return workspace_id
            workspace_id = str(row[0])
            try:
                uuid.UUID(workspace_id)
            except (ValueError, AttributeError):
                raise ValueError("LensNode workspace identity is invalid") from None
            return workspace_id

    def acquire_run_lock(self, run_uuid, exclusive=False):
        """Try to lock one Run across LensNode processes without waiting."""

        if fcntl is None:
            raise OSError("Run execution locks require POSIX flock support")
        self.lock_path.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(str(run_uuid).encode("utf-8")).hexdigest()
        handle = (self.lock_path / f"{digest}.lock").open("a+")
        flags = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
        try:
            fcntl.flock(handle.fileno(), flags | fcntl.LOCK_NB)
        except BlockingIOError:
            handle.close()
            return None
        except Exception:
            handle.close()
            raise
        return RunExecutionLock(handle)

    @contextmanager
    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        try:
            with connection:
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS stops "
                    "(run_uuid TEXT PRIMARY KEY, frame TEXT)"
                )
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS start_attempts "
                    "(run_uuid TEXT NOT NULL, executor_instance_id TEXT NOT NULL, dispatch_id TEXT NOT NULL, "
                    "PRIMARY KEY (run_uuid, executor_instance_id, dispatch_id))"
                )
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS delivered_stops (run_uuid TEXT PRIMARY KEY)"
                )
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS metadata "
                    "(key TEXT PRIMARY KEY, value TEXT NOT NULL)"
                )
                connection.execute(
                    "CREATE TABLE IF NOT EXISTS dispatch_stops "
                    "(run_uuid TEXT NOT NULL, dispatch_id TEXT NOT NULL, executor_instance_id TEXT NOT NULL, "
                    "frame TEXT, delivered INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (run_uuid, dispatch_id))"
                )
                yield connection
        finally:
            connection.close()

    def get(self, run_uuid):
        """Return the fence and its original confirmation, if present."""

        if not self.path.exists():
            return None
        with self._connect() as connection:
            row = connection.execute(
                "SELECT frame FROM stops WHERE run_uuid = ?", (run_uuid,)
            ).fetchone()
        return None if row is None else {"frame": json.loads(row[0]) if row[0] else None}

    def confirmed_frames(self, after=0, limit=256):
        """Return persisted stop confirmations that still need delivery."""

        if not self.path.exists():
            return []
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT stops.rowid, stops.frame FROM stops LEFT JOIN delivered_stops "
                "ON stops.run_uuid = delivered_stops.run_uuid "
                "WHERE stops.frame IS NOT NULL AND delivered_stops.run_uuid IS NULL AND stops.rowid > ? "
                "ORDER BY stops.rowid LIMIT ?",
                (after, limit),
            ).fetchall()
        return [(row[0], json.loads(row[1])) for row in rows]

    def acknowledge(self, run_uuid, confirmed_at):
        """Mark only the matching immutable confirmation as delivered."""

        if not isinstance(confirmed_at, str) or not confirmed_at or not self.path.exists():
            return False
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT frame FROM stops WHERE run_uuid = ?", (run_uuid,)
            ).fetchone()
            if row is None or row[0] is None or json.loads(row[0]).get("stop_confirmed_at") != confirmed_at:
                return False
            connection.execute(
                "INSERT OR IGNORE INTO delivered_stops (run_uuid) VALUES (?)", (run_uuid,)
            )
        return True

    def fence(self, run_uuid, frame=None):
        """Persist a fence and retain its first stop confirmation."""

        with self._connect() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO stops (run_uuid) VALUES (?)", (run_uuid,)
            )
            if frame is not None:
                connection.execute(
                    "UPDATE stops SET frame = ? WHERE run_uuid = ? AND frame IS NULL",
                    (json.dumps(frame), run_uuid),
                )
        return self.get(run_uuid)

    def record_start(self, run_uuid, executor_instance_id, dispatch_id=None, *, protected_workspace=""):
        """Record execution before it starts, unless cancellation already fenced it."""

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute(
                "SELECT 1 FROM stops WHERE run_uuid = ?", (run_uuid,)
            ).fetchone():
                return False
            if protected_workspace and (
                connection.execute("SELECT value FROM metadata WHERE key = 'workspace_id'").fetchone()
                != (protected_workspace,)
                or connection.execute(
                    "SELECT 1 FROM start_attempts WHERE run_uuid = ? AND dispatch_id = ?", (run_uuid, dispatch_id)
                ).fetchone()
            ):
                return False
            connection.execute(
                "INSERT OR IGNORE INTO start_attempts (run_uuid, executor_instance_id, dispatch_id) VALUES (?, ?, ?)",
                (run_uuid, executor_instance_id, dispatch_id or ""),
            )
            return True

    def started(self, run_uuid):
        """Return all durable start observations for this workspace."""

        if not self.path.exists():
            return []
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT executor_instance_id, dispatch_id FROM start_attempts WHERE run_uuid = ? ORDER BY rowid",
                (run_uuid,),
            ).fetchall()
        return [{"executor_instance_id": row[0], "dispatch_id": row[1] or None} for row in rows]

    def request_dispatch_stops(self, run_uuid, targets):
        """Persist validated dispatch identities awaiting a fenced stop."""

        with self._connect() as connection:
            connection.executemany(
                "INSERT OR IGNORE INTO dispatch_stops (run_uuid, dispatch_id, executor_instance_id) VALUES (?, ?, ?)",
                [(run_uuid, item["dispatch_id"], item["executor_instance_id"]) for item in targets],
            )

    def confirm_dispatch_stops(self, run_uuid, workspace_id, confirmed_at):
        """Persist independent confirmations while the caller holds the exclusive Run lock."""

        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                "SELECT dispatch_id, executor_instance_id FROM dispatch_stops AS target "
                "WHERE run_uuid = ? AND frame IS NULL AND NOT EXISTS ("
                "SELECT 1 FROM start_attempts AS started WHERE started.run_uuid = target.run_uuid "
                "AND (started.dispatch_id = target.dispatch_id OR started.dispatch_id = '') "
                "AND started.executor_instance_id != target.executor_instance_id)",
                (run_uuid,),
            ).fetchall()
            for dispatch_id, executor_id in rows:
                frame = {
                    "type": "run_dispatch_stopped",
                    "run_uuid": run_uuid,
                    "dispatch_id": dispatch_id,
                    "executor_instance_id": executor_id,
                    "workspace_id": workspace_id,
                    "stop_confirmed_at": confirmed_at,
                }
                connection.execute(
                    "UPDATE dispatch_stops SET frame = ? WHERE run_uuid = ? AND dispatch_id = ? AND frame IS NULL",
                    (json.dumps(frame), run_uuid, dispatch_id),
                )

    def confirmed_dispatch_frames(self, after=0, limit=256):
        """Return independently acknowledged dispatch confirmations."""

        if not self.path.exists():
            return []
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT rowid, frame FROM dispatch_stops WHERE frame IS NOT NULL AND delivered = 0 AND rowid > ? "
                "ORDER BY rowid LIMIT ?",
                (after, limit),
            ).fetchall()
        return [(row[0], json.loads(row[1])) for row in rows]

    def acknowledge_dispatch(self, run_uuid, dispatch_id, confirmed_at):
        """Acknowledge only the exact persisted dispatch confirmation."""

        if not isinstance(confirmed_at, str) or not confirmed_at or not self.path.exists():
            return False
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT frame FROM dispatch_stops WHERE run_uuid = ? AND dispatch_id = ?",
                (run_uuid, dispatch_id),
            ).fetchone()
            if row is None or row[0] is None or json.loads(row[0]).get("stop_confirmed_at") != confirmed_at:
                return False
            connection.execute(
                "UPDATE dispatch_stops SET delivered = 1 WHERE run_uuid = ? AND dispatch_id = ?",
                (run_uuid, dispatch_id),
            )
        return True
