"""Durable local state for a single installation and at most one open attempt."""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
import tempfile
import sqlite3
from pathlib import Path
from uuid import UUID
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_state (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    installation_id TEXT NOT NULL,
    computer_id TEXT,
    schema_version INTEGER NOT NULL,
    last_receipt_id TEXT
);
CREATE TABLE IF NOT EXISTS local_attempt (
    attempt_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    prepared_manifest_id TEXT NOT NULL,
    digest TEXT NOT NULL,
    local_work_root TEXT NOT NULL,
    assignment TEXT NOT NULL,
    execution_descriptor TEXT,
    authorization_id TEXT,
    result_manifest TEXT,
    boot_id TEXT,
    unit_name TEXT,
    state TEXT NOT NULL,
    launch_intent_at TEXT,
    launch_marker TEXT,
    terminal_marker TEXT,
    exit_code INTEGER,
    signal INTEGER,
    stop_command_id TEXT,
    next_event_seq INTEGER NOT NULL DEFAULT 1,
    receipt_id TEXT,
    receipt_digest TEXT,
    receipt_payload TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_attempt ON local_attempt ((1)) WHERE state != 'closed';
CREATE TABLE IF NOT EXISTS pending_event (
    attempt_id TEXT NOT NULL REFERENCES local_attempt(attempt_id),
    seq INTEGER NOT NULL,
    payload TEXT NOT NULL,
    payload_digest TEXT NOT NULL,
    acked_at TEXT,
    PRIMARY KEY (attempt_id, seq)
);
CREATE TABLE IF NOT EXISTS local_transfer (
    attempt_id TEXT NOT NULL REFERENCES local_attempt(attempt_id),
    client_transfer_id TEXT NOT NULL,
    file_kind TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    size INTEGER NOT NULL CHECK (size >= 0),
    sha256 TEXT NOT NULL,
    committed_offset INTEGER NOT NULL CHECK (committed_offset BETWEEN 0 AND size),
    state TEXT NOT NULL,
    server_transfer_id TEXT,
    PRIMARY KEY (attempt_id, client_transfer_id)
);
CREATE TABLE IF NOT EXISTS local_log_cursor (
    attempt_id TEXT NOT NULL REFERENCES local_attempt(attempt_id),
    channel TEXT NOT NULL CHECK (channel IN ('stdout','stderr')),
    server_committed_offset INTEGER NOT NULL CHECK (server_committed_offset >= 0),
    PRIMARY KEY (attempt_id, channel)
);
"""


SCHEMA_VERSION = 2
RECONCILIATION_SCHEMA = """
CREATE TABLE IF NOT EXISTS local_reconciliation (
    id INTEGER PRIMARY KEY,
    happened_at TEXT NOT NULL,
    old_receipt_id TEXT,
    new_receipt_id TEXT,
    reason TEXT NOT NULL
)
"""


def canonical_json(data) -> str:
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(data) -> str:
    return sha256(canonical_json(data).encode("utf-8")).hexdigest()


class State:
    def __init__(self, path: Path, installation_id: UUID):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.row_factory = sqlite3.Row
        try:
            path.chmod(0o600)
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            self.db.execute("PRAGMA foreign_keys=ON")
            self.path = path
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='agent_state'").fetchone() is None:
                self.db.executescript("BEGIN IMMEDIATE;" + SCHEMA + "COMMIT;")
            with self.transaction():
                self.db.execute("INSERT OR IGNORE INTO agent_state VALUES (1, ?, NULL, ?, NULL)", (str(installation_id), SCHEMA_VERSION))
                row = self.identity()
                if row["installation_id"] != str(installation_id) or row["schema_version"] not in (1, SCHEMA_VERSION):
                    raise ValueError("Local state installation or schema version mismatch")
                if row["schema_version"] == 1:
                    self.backup("before-v1")
                    self.db.execute(RECONCILIATION_SCHEMA)
                    self.db.execute("UPDATE agent_state SET schema_version=? WHERE singleton=1", (SCHEMA_VERSION,))
                else:
                    self.db.execute(RECONCILIATION_SCHEMA)
                self.db.execute("CREATE TABLE IF NOT EXISTS local_health (singleton INTEGER PRIMARY KEY CHECK(singleton=1), code TEXT)")
                self.db.execute("INSERT OR IGNORE INTO local_health VALUES (1, NULL)")
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def backup(self, purpose: str) -> Path:
        # Caller holds the journal write transaction; a separate reader copies the committed WAL snapshot.
        fd, name = tempfile.mkstemp(prefix=f"{self.path.name}.{purpose}-", dir=self.path.parent)
        os.close(fd)
        target = Path(name)
        try:
            source = sqlite3.connect(self.path)
            copy = sqlite3.connect(target)
            try:
                source.backup(copy)
                if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Local journal copy failed integrity check")
            finally:
                copy.close()
                source.close()
            with target.open("rb") as file:
                os.fsync(file.fileno())
            directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            return target
        except BaseException:
            target.unlink(missing_ok=True)
            raise

    def reconcile_cursor(self, receipt_id: str | None, reason: str):
        if not reason.strip():
            raise ValueError("Operator reason required")
        if receipt_id is not None:
            receipt_id = str(UUID(receipt_id))
        with self.transaction():
            if self.active() is not None:
                raise ValueError("Cannot change receipt cursor with open attempt")
            self.backup("before-reconcile")
            old = self.identity()["last_receipt_id"]
            self.db.execute("INSERT INTO local_reconciliation(happened_at, old_receipt_id, new_receipt_id, reason) VALUES (?, ?, ?, ?)",
                            (datetime.now(timezone.utc).isoformat(), old, receipt_id, reason))
            self.db.execute("UPDATE agent_state SET last_receipt_id=? WHERE singleton=1", (receipt_id,))

    def health(self) -> str | None:
        return self.db.execute("SELECT code FROM local_health WHERE singleton=1").fetchone()[0]

    def set_health(self, code: str | None):
        with self.transaction():
            self.db.execute("UPDATE local_health SET code=? WHERE singleton=1", (code,))

    def identity(self):
        return self.db.execute("SELECT * FROM agent_state WHERE singleton = 1").fetchone()

    @property
    def installation_id(self) -> UUID:
        return UUID(self.identity()["installation_id"])

    def register(self, computer_id: str) -> None:
        with self.transaction():
            old_id = self.identity()["computer_id"]
            if old_id is not None and old_id != computer_id:
                raise ValueError("Server computer identity changed")
            self.db.execute("UPDATE agent_state SET computer_id = ? WHERE singleton = 1", (computer_id,))

    def active(self):
        return self.db.execute("SELECT * FROM local_attempt WHERE state != 'closed'").fetchone()

    def attempt(self, attempt_id: str):
        return self.db.execute("SELECT * FROM local_attempt WHERE attempt_id=?", (attempt_id,)).fetchone()

    def accept_assignment(self, assignment: dict, root: Path):
        attempt_id = str(UUID(assignment["attempt_id"]))
        with self.transaction():
            row = self.active()
            if row is not None:
                if row["attempt_id"] != attempt_id or row["digest"] != assignment["manifest_digest"]:
                    raise ValueError("Conflicting active assignment")
                return row
            self.db.execute(
                """INSERT INTO local_attempt
                (attempt_id, job_id, prepared_manifest_id, digest, local_work_root, assignment, state)
                VALUES (?, ?, ?, ?, ?, ?, 'reserved')""",
                (attempt_id, assignment["job_id"], assignment["prepared_manifest_id"], assignment["manifest_digest"],
                 str(root), canonical_json(assignment)),
            )
        return self.active()

    def set_fields(self, attempt_id: str, **fields):
        allowed = {"state", "boot_id", "unit_name", "launch_intent_at", "launch_marker", "terminal_marker",
                   "exit_code", "signal", "stop_command_id"}
        if not fields.keys() <= allowed:
            raise ValueError("Unknown mutable local field")
        with self.transaction():
            self.db.execute("UPDATE local_attempt SET " + ", ".join(f"{key}=?" for key in fields) + " WHERE attempt_id=?",
                            (*fields.values(), attempt_id))

    def set_once(self, attempt_id: str, field: str, value):
        if field not in {"execution_descriptor", "authorization_id", "result_manifest"}:
            raise ValueError("Invalid immutable field")
        encoded = canonical_json(value) if isinstance(value, dict) else value
        with self.transaction():
            row = self.attempt(attempt_id)
            if row[field] is not None and row[field] != encoded:
                raise ValueError(f"Persisted {field} differs")
            if row[field] is None:
                self.db.execute(f"UPDATE local_attempt SET {field}=? WHERE attempt_id=?", (encoded, attempt_id))

    def add_event(self, attempt_id: str, kind: str, observed_at: str, payload: dict, *, state: str | None = None) -> int:
        with self.transaction():
            row = self.attempt(attempt_id)
            seq = row["next_event_seq"]
            document = {"seq": seq, "kind": kind, "observed_at": observed_at, "payload": payload}
            self.db.execute("INSERT INTO pending_event VALUES (?, ?, ?, ?, NULL)",
                            (attempt_id, seq, canonical_json(document), digest(document)))
            self.db.execute("UPDATE local_attempt SET next_event_seq=?, state=? WHERE attempt_id=?",
                            (seq + 1, state or row["state"], attempt_id))
            return seq

    def latest_event(self, attempt_id: str, kinds: set[str]):
        rows = self.db.execute("SELECT * FROM pending_event WHERE attempt_id=? ORDER BY seq DESC", (attempt_id,))
        for row in rows:
            value = json.loads(row["payload"])
            if value["kind"] in kinds:
                return value
        return None

    def pending_events(self, attempt_id: str):
        return self.db.execute("SELECT * FROM pending_event WHERE attempt_id=? AND acked_at IS NULL ORDER BY seq", (attempt_id,)).fetchall()

    def acknowledge(self, attempt_id: str, seq: int, observed_at: str):
        with self.transaction():
            self.db.execute("UPDATE pending_event SET acked_at=? WHERE attempt_id=? AND seq<=? AND acked_at IS NULL",
                            (observed_at, attempt_id, seq))

    def transfer_cursor(self, attempt_id: str, entry: dict, transfer_id: str, offset: int):
        with self.transaction():
            self.db.execute(
                """INSERT INTO local_transfer VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(attempt_id, client_transfer_id) DO UPDATE SET
                committed_offset=excluded.committed_offset, state=excluded.state,
                server_transfer_id=excluded.server_transfer_id""",
                (attempt_id, entry["client_transfer_id"], entry["kind"], entry["relative_path"], entry["size_bytes"],
                 entry["sha256"], offset, "complete" if offset == entry["size_bytes"] else "receiving", transfer_id),
            )

    def log_cursor(self, attempt_id: str, channel: str, offset: int):
        with self.transaction():
            self.db.execute(
                """INSERT INTO local_log_cursor VALUES (?, ?, ?)
                ON CONFLICT(attempt_id, channel) DO UPDATE SET server_committed_offset=excluded.server_committed_offset""",
                (attempt_id, channel, offset),
            )

    def store_receipt(self, attempt_id: str, receipt: dict):
        with self.transaction():
            row = self.attempt(attempt_id)
            document = canonical_json(receipt)
            if row["receipt_payload"] and row["receipt_payload"] != document:
                raise ValueError("Receipt differs from persisted confirmation")
            self.db.execute("UPDATE local_attempt SET receipt_id=?, receipt_digest=?, receipt_payload=?, state='cleanup' WHERE attempt_id=?",
                            (receipt["receipt_id"], receipt["receipt_digest"], document, attempt_id))

    def close_attempt(self, attempt_id: str):
        with self.transaction():
            row = self.attempt(attempt_id)
            if not row["receipt_payload"]:
                raise ValueError("Attempt has no durable receipt")
            self.db.execute("UPDATE local_attempt SET state='closed' WHERE attempt_id=?", (attempt_id,))
            self.db.execute("UPDATE agent_state SET last_receipt_id=? WHERE singleton=1", (row["receipt_id"],))
