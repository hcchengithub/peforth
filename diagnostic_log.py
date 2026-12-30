"""SQLite-backed diagnostic logging for peforth runtimes."""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import time
import tempfile
from urllib.parse import quote
import uuid

SCHEMA_VERSION = 4
DB_PROJECT_ID = "peforth"
CHATLKK_APPLICATION_ID = 0x434C4B4B  # "CLKK"
PEFORTH_APPLICATION_ID = 0x5045464F  # "PEFO"
DB_APPLICATION_ID = PEFORTH_APPLICATION_ID

_SCHEMA = """
CREATE TABLE IF NOT EXISTS contents (
    content_id INTEGER PRIMARY KEY AUTOINCREMENT,
    content_hash TEXT NOT NULL,
    content_type TEXT NOT NULL,
    content_text TEXT NOT NULL,
    content_size INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(content_type, content_hash)
);
CREATE TABLE IF NOT EXISTS runtimes (
    runtime_id TEXT PRIMARY KEY,
    process_id INTEGER NOT NULL,
    parent_process_id INTEGER,
    environment TEXT NOT NULL,
    os_name TEXT NOT NULL,
    hostname TEXT,
    machine_id TEXT,
    username TEXT,
    working_directory TEXT,
    source_path TEXT,
    runtime_path TEXT,
    runtime_version TEXT,
    git_revision TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    exit_status TEXT,
    metadata_json TEXT
);
CREATE TABLE IF NOT EXISTS turns (
    turn_id TEXT PRIMARY KEY,
    runtime_id TEXT NOT NULL,
    remote_session_id TEXT,
    remote_turn_id TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    prompt_content_id INTEGER,
    instructions_content_id INTEGER,
    output_content_id INTEGER,
    output_status TEXT,
    status TEXT,
    error_type TEXT,
    error_message TEXT,
    metadata_json TEXT,
    FOREIGN KEY (runtime_id) REFERENCES runtimes(runtime_id),
    FOREIGN KEY (prompt_content_id) REFERENCES contents(content_id),
    FOREIGN KEY (instructions_content_id) REFERENCES contents(content_id),
    FOREIGN KEY (output_content_id) REFERENCES contents(content_id)
);
CREATE TABLE IF NOT EXISTS timeline (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    runtime_id TEXT NOT NULL,
    turn_id TEXT,
    recorded_at TEXT NOT NULL,
    monotonic_ns INTEGER NOT NULL,
    sequence_no INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    session_id TEXT,
    remote_turn_id TEXT,
    call_id TEXT,
    operation TEXT,
    http_method TEXT,
    url TEXT,
    http_status INTEGER,
    local_request_id TEXT,
    provider_request_id TEXT,
    elapsed_ms REAL,
    content_id INTEGER,
    payload_json TEXT,
    error_type TEXT,
    error_message TEXT,
    FOREIGN KEY (runtime_id) REFERENCES runtimes(runtime_id),
    FOREIGN KEY (turn_id) REFERENCES turns(turn_id),
    FOREIGN KEY (content_id) REFERENCES contents(content_id)
);
CREATE INDEX IF NOT EXISTS idx_runtimes_machine_time ON runtimes(machine_id, started_at, runtime_id);
CREATE INDEX IF NOT EXISTS idx_turns_runtime_time ON turns(runtime_id, started_at, turn_id);
CREATE INDEX IF NOT EXISTS idx_turns_session_time ON turns(remote_session_id, started_at, turn_id);
CREATE INDEX IF NOT EXISTS idx_timeline_runtime_time ON timeline(runtime_id, recorded_at, event_id);
CREATE INDEX IF NOT EXISTS idx_timeline_turn_time ON timeline(turn_id, recorded_at, event_id);
CREATE INDEX IF NOT EXISTS idx_timeline_session_time ON timeline(session_id, recorded_at, event_id);
CREATE INDEX IF NOT EXISTS idx_timeline_type_time ON timeline(event_type, recorded_at, event_id);
"""

_SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS local_sessions (
    session_id TEXT PRIMARY KEY,
    summary TEXT,
    created_at TEXT,
    last_active_at TEXT,
    turn_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_hostname() -> str | None:
    """Return the host name for diagnostics, using Windows/Unix fallbacks."""
    try:
        host = (socket.gethostname() or "").strip()
        if host:
            return host
    except OSError:
        pass
    env_host = (os.environ.get("COMPUTERNAME") or "").strip()
    if env_host:
        return env_host
    if hasattr(os, "uname"):
        try:
            node = (os.uname().nodename or "").strip()
            if node:
                return node
        except OSError:
            pass
    return None


def get_windows_machine_guid() -> str | None:
    """Return Windows MachineGuid from HKLM\\SOFTWARE\\Microsoft\\Cryptography."""
    if os.name != "nt":
        return None
    try:
        import winreg
        access = winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
            0,
            access,
        ) as key:
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
            guid = str(value).strip()
            return guid or None
    except OSError:
        return None


def get_linux_machine_id() -> str | None:
    """Return Linux/WSL machine-id from /etc/machine-id or /var/lib/dbus/machine-id."""
    if os.name == "nt":
        return None
    for candidate in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            text = Path(candidate).read_text(encoding="utf-8", errors="ignore").strip()
            if text:
                return text
        except OSError:
            continue
    return None


def get_machine_id(*, hostname: str | None = None, machine_guid: str | None = None) -> str | None:
    """Return machine identifier formatted as '<HOSTNAME>-<MachineGuid>' when both exist."""
    host = (hostname if hostname is not None else get_hostname() or "").strip()
    if machine_guid is not None:
        guid = machine_guid.strip()
    else:
        guid = (get_windows_machine_guid() or get_linux_machine_id() or "").strip()
    if host and guid:
        return f"{host}-{guid}"
    return host or guid or None


class DiagnosticLog:
    """Small per-runtime writer for a shared environment SQLite database."""

    def __init__(self, path: str | os.PathLike[str], *, environment: str,
                 busy_timeout_ms: int = 250, write_deadline_ms: int = 500):
        if environment not in {"windows", "wsl"}:
            raise ValueError("environment must be 'windows' or 'wsl'")
        if busy_timeout_ms < 0:
            raise ValueError("busy_timeout_ms must not be negative")
        if write_deadline_ms <= 0:
            raise ValueError("write_deadline_ms must be positive")
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.environment = environment
        self.busy_timeout_ms = busy_timeout_ms
        self.write_deadline_ms = write_deadline_ms
        self.connection = sqlite3.connect(str(self.path), timeout=busy_timeout_ms / 1000)
        self.connection.row_factory = sqlite3.Row
        try:
            self.connection.execute("PRAGMA journal_mode = WAL")
            self.connection.execute(f"PRAGMA busy_timeout = {int(busy_timeout_ms)}")
            self.connection.execute("PRAGMA synchronous = NORMAL")
            self.connection.execute("PRAGMA foreign_keys = ON")
            self._migrate_schema()
        except Exception:
            self.connection.close()
            raise
        self._sequence = 0

    def _migrate_schema(self) -> None:
        version = int(self.connection.execute("PRAGMA user_version").fetchone()[0])
        if version > SCHEMA_VERSION:
            raise RuntimeError(
                f"database schema version {version} is newer schema version {SCHEMA_VERSION}"
            )
        if version == SCHEMA_VERSION:
            self._ensure_application_id()
            return

        migrations = {1: _SCHEMA, 2: _SCHEMA_V2}
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            while version < SCHEMA_VERSION:
                next_version = version + 1
                if next_version == 3:
                    cols = {
                        r["name"]
                        for r in self.connection.execute("PRAGMA table_info(local_sessions)").fetchall()
                    }
                    if "summary" in cols and "description" not in cols:
                        self.connection.execute(
                            "ALTER TABLE local_sessions RENAME COLUMN summary TO description"
                        )
                elif next_version == 4:
                    cols = {
                        r["name"]
                        for r in self.connection.execute("PRAGMA table_info(runtimes)").fetchall()
                    }
                    if "machine_id" not in cols:
                        self.connection.execute("ALTER TABLE runtimes ADD COLUMN machine_id TEXT")
                    self.connection.execute(
                        "CREATE INDEX IF NOT EXISTS idx_runtimes_machine_time "
                        "ON runtimes(machine_id, started_at, runtime_id)"
                    )
                else:
                    script = migrations.get(next_version)
                    if script is None:
                        raise RuntimeError(f"no migration available for schema version {next_version}")
                    for statement in script.split(";"):
                        if statement.strip():
                            self.connection.execute(statement)
                self.connection.execute(f"PRAGMA user_version = {next_version}")
                version = next_version
            self.connection.commit()
            self._ensure_application_id()
        except Exception:
            self.connection.rollback()
            raise

    def _ensure_application_id(self) -> None:
        """Stamp SQLite PRAGMA application_id for project identity if currently unset."""
        cur_app_id = int(self.connection.execute("PRAGMA application_id").fetchone()[0])
        if cur_app_id == 0:
            self.connection.execute(f"PRAGMA application_id = {int(DB_APPLICATION_ID)}")
        elif cur_app_id != DB_APPLICATION_ID:
            other = "chatlkk_cli" if cur_app_id == CHATLKK_APPLICATION_ID else f"0x{cur_app_id:08X}"
            raise ValueError(
                f"Refusing to open '{other}' database as '{DB_PROJECT_ID}' (application_id mismatch)."
            )

    def _set_busy_timeout_for_deadline(self, deadline_ns: int) -> None:
        remaining_ns = deadline_ns - time.monotonic_ns()
        if remaining_ns <= 0:
            raise TimeoutError("diagnostic log write exceeded its deadline")
        remaining_ms = max(1, (remaining_ns + 999_999) // 1_000_000)
        timeout_ms = min(self.busy_timeout_ms, remaining_ms)
        self.connection.execute(f"PRAGMA busy_timeout = {timeout_ms}")

    @contextmanager
    def _write_transaction(self):
        deadline_ns = time.monotonic_ns() + self.write_deadline_ms * 1_000_000
        try:
            self._set_busy_timeout_for_deadline(deadline_ns)
            try:
                self.connection.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                    raise TimeoutError("diagnostic log write exceeded its deadline") from exc
                raise
            yield deadline_ns
            self._commit(deadline_ns)
        except Exception:
            if self.connection.in_transaction:
                self.connection.rollback()
            raise
        finally:
            if not self.connection.in_transaction:
                self.connection.execute(f"PRAGMA busy_timeout = {self.busy_timeout_ms}")

    def _commit(self, deadline_ns: int) -> None:
        self._set_busy_timeout_for_deadline(deadline_ns)
        try:
            self.connection.commit()
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                raise TimeoutError("diagnostic log write exceeded its deadline") from exc
            raise

    def start_runtime(self, *, process_id: int | None = None, runtime_id: str | None = None,
                      source_path: str | None = None, runtime_path: str | None = None,
                      runtime_version: str | None = None, git_revision: str | None = None,
                      hostname: str | None = None, machine_id: str | None = None,
                      metadata: dict | None = None) -> str:
        runtime_id = runtime_id or str(uuid.uuid4())
        resolved_host = hostname if hostname is not None else get_hostname()
        resolved_machine_id = machine_id if machine_id is not None else get_machine_id(hostname=resolved_host)
        with self._write_transaction():
            self.connection.execute(
                """INSERT INTO runtimes
                (runtime_id, process_id, parent_process_id, environment, os_name,
                 hostname, machine_id, username, working_directory, source_path, runtime_path,
                 runtime_version, git_revision, started_at, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (runtime_id, process_id if process_id is not None else os.getpid(),
                 os.getppid(), self.environment, os.name, resolved_host, resolved_machine_id,
                 os.environ.get("USERNAME") or os.environ.get("USER"), str(Path.cwd()),
                 source_path, runtime_path, runtime_version, git_revision, _now(),
                 json.dumps(metadata or {}, ensure_ascii=False)),
            )
        self.append_event(runtime_id, None, "runtime_started")
        return runtime_id

    def finish_runtime(self, runtime_id: str, *, exit_status: str | None = None) -> None:
        sequence_no = self._sequence + 1
        with self._write_transaction():
            cursor = self.connection.execute(
                "UPDATE runtimes SET finished_at = ?, exit_status = ? WHERE runtime_id = ?",
                (_now(), exit_status, runtime_id),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"unknown runtime_id: {runtime_id!r}")
            self.connection.execute(
                """INSERT INTO timeline
                (runtime_id, recorded_at, monotonic_ns, sequence_no, event_type)
                VALUES (?, ?, ?, ?, ?)""",
                (runtime_id, _now(), time.monotonic_ns(), sequence_no, "runtime_finished"),
            )
        self._sequence = sequence_no

    def _store_content_in_transaction(self, content_type: str, text: str) -> int:
        if not isinstance(text, str):
            raise TypeError("content text must be a string")
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        self.connection.execute(
            "INSERT OR IGNORE INTO contents(content_hash, content_type, content_text, content_size, created_at) VALUES (?, ?, ?, ?, ?)",
            (digest, content_type, text, len(text.encode("utf-8")), _now()),
        )
        row = self.connection.execute(
            "SELECT content_id FROM contents WHERE content_type = ? AND content_hash = ?",
            (content_type, digest),
        ).fetchone()
        return int(row[0])

    def store_content(self, content_type: str, text: str) -> int:
        with self._write_transaction():
            content_id = self._store_content_in_transaction(content_type, text)
        return content_id

    def set_turn_session(self, turn_id: str, session_id: str) -> None:
        with self._write_transaction():
            cursor = self.connection.execute(
                "UPDATE turns SET remote_session_id = ? WHERE turn_id = ?",
                (session_id, turn_id),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"unknown turn_id: {turn_id!r}")

    def finish_turn(self, turn_id: str, *, output_text: str | None,
                    output_status: str, status: str, error_type: str | None = None,
                    error_message: str | None = None) -> None:
        valid_output_statuses = {"complete", "partial", "empty", "failed_before_output"}
        valid_statuses = {"completed", "failed", "partial", "cancelled"}
        if output_status not in valid_output_statuses:
            raise ValueError(f"invalid output_status: {output_status!r}")
        if status not in valid_statuses:
            raise ValueError(f"invalid turn status: {status!r}")
        if output_text is not None and not isinstance(output_text, str):
            raise TypeError("output_text must be a string or None")
        if output_status in {"complete", "partial"} and output_text is None:
            raise ValueError(f"output_text is required for {output_status!r} output")

        with self._write_transaction():
            content_type = {"complete": "output", "partial": "partial_output",
                            "empty": "output", "failed_before_output": None}[output_status]
            output_content_id = (
                self._store_content_in_transaction(content_type, output_text)
                if output_text is not None and content_type is not None else None
            )
            cursor = self.connection.execute(
                """UPDATE turns
                SET ended_at = ?, output_content_id = ?, output_status = ?, status = ?,
                    error_type = ?, error_message = ?
                WHERE turn_id = ?""",
                (_now(), output_content_id, output_status, status, error_type, error_message, turn_id),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"unknown turn_id: {turn_id!r}")

    def start_turn(self, runtime_id: str, *, prompt_content_id: int | None = None,
                   instructions_content_id: int | None = None, remote_session_id: str | None = None,
                   remote_turn_id: str | None = None, turn_id: str | None = None,
                   metadata_json: str | None = None) -> str:
        turn_id = turn_id or str(uuid.uuid4())
        with self._write_transaction():
            self.connection.execute(
                """INSERT INTO turns
                (turn_id, runtime_id, remote_session_id, remote_turn_id, started_at,
                 prompt_content_id, instructions_content_id, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (turn_id, runtime_id, remote_session_id, remote_turn_id, _now(),
                 prompt_content_id, instructions_content_id, metadata_json),
            )
        return turn_id

    def append_event(self, runtime_id: str, turn_id: str | None, event_type: str,
                     *, payload: dict | None = None, session_id: str | None = None,
                     remote_turn_id: str | None = None, call_id: str | None = None,
                     operation: str | None = None, http_method: str | None = None,
                     url: str | None = None, http_status: int | None = None,
                     local_request_id: str | None = None,
                     provider_request_id: str | None = None, elapsed_ms: float | None = None,
                     content_id: int | None = None, error_type: str | None = None,
                     error_message: str | None = None) -> int:
        sequence_no = self._sequence + 1
        with self._write_transaction():
            cursor = self.connection.execute(
                """INSERT INTO timeline
                (runtime_id, turn_id, recorded_at, monotonic_ns, sequence_no,
                 event_type, session_id, remote_turn_id, call_id, operation, http_method, url,
                 http_status, local_request_id, provider_request_id, elapsed_ms,
                 content_id, payload_json, error_type, error_message)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (runtime_id, turn_id, _now(), time.monotonic_ns(), sequence_no,
                 event_type, session_id, remote_turn_id, call_id, operation, http_method, url,
                 http_status, local_request_id, provider_request_id, elapsed_ms,
                 content_id,
                 json.dumps(payload, ensure_ascii=False, sort_keys=True) if payload is not None else None,
                 error_type, error_message),
            )
            event_id = cursor.lastrowid
        self._sequence = sequence_no
        return int(event_id)

    def _build_local_description(self, created_at: str | None, first_prompt: str | None, existing: str | None) -> str:
        try:
            from session_store import build_session_description, is_complete_description
        except ImportError:
            from peforth.session_store import build_session_description, is_complete_description
        if is_complete_description(existing):
            return existing  # type: ignore[return-value]
        items = [{"type": "message", "role": "user", "content": first_prompt}] if first_prompt else []
        return build_session_description(created_at, items, existing_description=existing)

    def list_local_sessions(self, *, limit: int | None = None) -> list[dict]:
        """List local_* stateless sessions from turns and populate missing descriptions in local_sessions."""
        sql = """
            SELECT
                t.remote_session_id AS session_id,
                MIN(t.started_at) AS created_at,
                MAX(COALESCE(t.ended_at, t.started_at)) AS last_active_at,
                COUNT(*) AS turn_count,
                ls.description AS cached_description
            FROM turns t
            LEFT JOIN local_sessions ls ON ls.session_id = t.remote_session_id
            WHERE t.remote_session_id LIKE 'local_%'
            GROUP BY t.remote_session_id
            ORDER BY last_active_at DESC, t.remote_session_id DESC
        """
        params: tuple = ()
        if limit is not None:
            sql += "\n            LIMIT ?"
            params = (max(1, int(limit)),)
        rows = self.connection.execute(sql, params).fetchall()

        results = []
        to_upsert = []
        for row in rows:
            sid = row["session_id"]
            created_at = row["created_at"]
            last_active_at = row["last_active_at"]
            turn_count = int(row["turn_count"] or 0)
            description = row["cached_description"]
            first_row = self.connection.execute(
                """
                SELECT c.content_text AS prompt_text
                FROM turns t
                LEFT JOIN contents c ON c.content_id = t.prompt_content_id
                WHERE t.remote_session_id = ?
                ORDER BY t.started_at ASC, t.turn_id ASC
                LIMIT 1
                """,
                (sid,),
            ).fetchone()
            first_prompt = first_row["prompt_text"] if first_row else None
            computed = self._build_local_description(created_at, first_prompt, description)
            if computed != description:
                description = computed
                to_upsert.append((sid, description, created_at, last_active_at, turn_count, _now()))
            results.append({
                "session_id": sid,
                "description": description or "",
                "created_at": created_at,
                "last_active_at": last_active_at,
                "turn_count": turn_count,
            })

        if to_upsert:
            with self._write_transaction():
                self.connection.executemany(
                    """
                    INSERT INTO local_sessions (session_id, description, created_at, last_active_at, turn_count, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(session_id) DO UPDATE SET
                        description = excluded.description,
                        created_at = excluded.created_at,
                        last_active_at = excluded.last_active_at,
                        turn_count = excluded.turn_count,
                        updated_at = excluded.updated_at
                    """,
                    to_upsert,
                )
        return results

    def recall_local_session_turns(self, session_id: str) -> list[dict]:
        """Return ordered turns (with prompt & output text) for a local_* session."""
        rows = self.connection.execute(
            """
            SELECT
                t.turn_id,
                t.started_at,
                t.ended_at,
                t.status,
                t.output_status,
                t.metadata_json,
                cp.content_text AS prompt_text,
                co.content_text AS output_text
            FROM turns t
            LEFT JOIN contents cp ON cp.content_id = t.prompt_content_id
            LEFT JOIN contents co ON co.content_id = t.output_content_id
            WHERE t.remote_session_id = ?
            ORDER BY t.started_at ASC, t.turn_id ASC
            """,
            (session_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def recall_local_session_timeline_events(self, session_id: str) -> list[dict]:
        """Return ordered timeline events for turns in a local_* session."""
        rows = self.connection.execute(
            """
            SELECT
                e.event_id,
                e.turn_id,
                e.event_type,
                e.call_id,
                e.operation,
                e.content_id,
                c.content_text,
                e.payload_json,
                e.recorded_at,
                e.sequence_no
            FROM timeline e
            JOIN turns t ON t.turn_id = e.turn_id
            LEFT JOIN contents c ON c.content_id = e.content_id
            WHERE t.remote_session_id = ?
            ORDER BY t.started_at ASC, e.sequence_no ASC, e.event_id ASC
            """,
            (session_id,),
        ).fetchall()
        return [dict(r) for r in rows]

    def set_local_session_description(self, session_id: str, description: str) -> str:
        """Set the description for an existing local Stateless session."""
        if not isinstance(session_id, str) or not session_id.startswith("local_"):
            raise ValueError("session_id must identify a local_* session")
        if not isinstance(description, str) or not description.strip():
            raise ValueError("description must be a non-empty string")
        description = description.strip()
        now = _now()
        with self._write_transaction():
            row = self.connection.execute(
                "SELECT 1 FROM turns WHERE remote_session_id = ? LIMIT 1",
                (session_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"No local session found for {session_id!r}")
            details = self.connection.execute(
                """SELECT MIN(started_at) AS created_at,
                          MAX(COALESCE(ended_at, started_at)) AS last_active_at,
                          COUNT(*) AS turn_count
                   FROM turns WHERE remote_session_id = ?""",
                (session_id,),
            ).fetchone()
            self.connection.execute(
                """INSERT INTO local_sessions
                       (session_id, description, created_at, last_active_at, turn_count, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(session_id) DO UPDATE SET
                       description = excluded.description,
                       created_at = excluded.created_at,
                       last_active_at = excluded.last_active_at,
                       turn_count = excluded.turn_count,
                       updated_at = excluded.updated_at""",
                (session_id, description, details["created_at"], details["last_active_at"],
                 int(details["turn_count"] or 0), now),
            )
        return description

    def get_local_session_description(self, session_id: str) -> str:
        row = self.connection.execute(
            "SELECT description FROM local_sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        return str(row["description"]) if row and row["description"] else ""

    def get_fork_metadata(self, session_id: str) -> dict | None:
        """Return fork pointer metadata for a fork_* session from timeline or turn metadata."""
        if not isinstance(session_id, str) or not session_id:
            return None
        ev_row = self.connection.execute(
            """
            SELECT payload_json, recorded_at
            FROM timeline
            WHERE session_id = ? AND event_type = 'ai_session_forked'
            ORDER BY event_id DESC
            LIMIT 1
            """,
            (session_id,),
        ).fetchone()
        if ev_row and ev_row["payload_json"]:
            try:
                payload = json.loads(ev_row["payload_json"])
            except (TypeError, json.JSONDecodeError):
                payload = None
            if isinstance(payload, dict) and payload.get("forked_from"):
                return {
                    "forked_from": str(payload["forked_from"]),
                    "forked_up_to_turn_id": payload.get("forked_up_to_turn_id"),
                    "forked_at": payload.get("forked_at") or ev_row["recorded_at"],
                }

        turn_row = self.connection.execute(
            """
            SELECT metadata_json, started_at
            FROM turns
            WHERE remote_session_id = ?
            ORDER BY started_at ASC, turn_id ASC
            LIMIT 1
            """,
            (session_id,),
        ).fetchone()
        if turn_row and turn_row["metadata_json"]:
            try:
                meta = json.loads(turn_row["metadata_json"])
            except (TypeError, json.JSONDecodeError):
                meta = None
            if isinstance(meta, dict) and meta.get("forked_from"):
                return {
                    "forked_from": str(meta["forked_from"]),
                    "forked_up_to_turn_id": meta.get("forked_up_to_turn_id"),
                    "forked_at": meta.get("forked_at") or turn_row["started_at"],
                }
        return None

    def list_fork_session_ids(self, *, limit: int | None = None) -> list[str]:
        """List distinct fork_* session IDs ordered newest-first."""
        sql = """
            SELECT session_id, MAX(ts) AS last_ts
            FROM (
                SELECT remote_session_id AS session_id, COALESCE(ended_at, started_at) AS ts
                FROM turns
                WHERE remote_session_id LIKE 'fork_%'
                UNION ALL
                SELECT session_id AS session_id, recorded_at AS ts
                FROM timeline
                WHERE session_id LIKE 'fork_%' AND event_type = 'ai_session_forked'
            )
            GROUP BY session_id
            ORDER BY last_ts DESC, session_id DESC
        """
        params: tuple = ()
        if limit is not None:
            sql += "\n            LIMIT ?"
            params = (max(1, int(limit)),)
        rows = self.connection.execute(sql, params).fetchall()
        return [str(r["session_id"]) for r in rows if r["session_id"]]

    def get_latest_turn_id(self, session_id: str) -> str | None:
        """Return the most recent turn_id for a session, or None."""
        if not isinstance(session_id, str) or not session_id:
            return None
        row = self.connection.execute(
            """
            SELECT turn_id
            FROM turns
            WHERE remote_session_id = ?
            ORDER BY started_at DESC, turn_id DESC
            LIMIT 1
            """,
            (session_id,),
        ).fetchone()
        return str(row["turn_id"]) if row and row["turn_id"] else None

    def recall_session_turns_with_ancestors(
        self, session_id: str, *, _visited: set[str] | None = None
    ) -> tuple[list[dict], str | None]:
        """Return ordered turns for session_id, prepending ancestor turns when session_id is fork_*."""
        visited = set(_visited or ())
        if session_id in visited or len(visited) >= 32:
            return [], None
        visited.add(session_id)

        own_turns = self.recall_local_session_turns(session_id)
        if not isinstance(session_id, str) or not session_id.startswith("fork_"):
            return own_turns, None

        fork_meta = self.get_fork_metadata(session_id)
        if not fork_meta or not fork_meta.get("forked_from"):
            return own_turns, None

        parent_sid = str(fork_meta["forked_from"])
        if parent_sid.startswith(("local_", "fork_")) and parent_sid not in visited:
            parent_turns, root_external = self.recall_session_turns_with_ancestors(
                parent_sid, _visited=visited
            )
            up_to_tid = fork_meta.get("forked_up_to_turn_id")
            if up_to_tid:
                cut_idx = next(
                    (i for i, t in enumerate(parent_turns) if t.get("turn_id") == up_to_tid),
                    None,
                )
                if cut_idx is not None:
                    parent_turns = parent_turns[: cut_idx + 1]
                elif fork_meta.get("forked_at"):
                    forked_at = str(fork_meta["forked_at"])
                    parent_turns = [
                        t for t in parent_turns
                        if not t.get("started_at") or str(t["started_at"]) <= forked_at
                    ]
            elif fork_meta.get("forked_at"):
                forked_at = str(fork_meta["forked_at"])
                parent_turns = [
                    t for t in parent_turns
                    if not t.get("started_at") or str(t["started_at"]) <= forked_at
                ]
            return parent_turns + own_turns, root_external

        return own_turns, parent_sid

    def recall_session_timeline_with_ancestors(self, session_id: str) -> tuple[list[dict], list[dict], str | None]:
        """Return (turns, timeline_events, root_external) including forked ancestors."""
        turns, root_external = self.recall_session_turns_with_ancestors(session_id)
        turn_ids = [t["turn_id"] for t in turns if t.get("turn_id")]
        if not turn_ids:
            return turns, [], root_external
        placeholders = ",".join("?" for _ in turn_ids)
        rows = self.connection.execute(
            f"""
            SELECT
                e.event_id,
                e.turn_id,
                e.event_type,
                e.call_id,
                e.operation,
                e.content_id,
                c.content_text,
                e.payload_json,
                e.recorded_at,
                e.sequence_no
            FROM timeline e
            LEFT JOIN contents c ON c.content_id = e.content_id
            WHERE e.turn_id IN ({placeholders})
            ORDER BY e.sequence_no ASC, e.event_id ASC
            """,
            tuple(turn_ids),
        ).fetchall()
        return turns, [dict(r) for r in rows], root_external

    def delete_local_session(self, session_id: str) -> dict:
        """Delete a local_* or fork_* session's timeline, turns, local_sessions row, and orphan contents."""
        if not isinstance(session_id, str) or not session_id.startswith(("local_", "fork_")):
            raise ValueError(f"Expected a local_* or fork_* session_id, got {session_id!r}")
        with self._write_transaction():
            cur_tl = self.connection.execute(
                """
                DELETE FROM timeline
                WHERE session_id = ?
                   OR turn_id IN (SELECT turn_id FROM turns WHERE remote_session_id = ?)
                """,
                (session_id, session_id),
            )
            cur_turns = self.connection.execute(
                "DELETE FROM turns WHERE remote_session_id = ?",
                (session_id,),
            )
            cur_ls = self.connection.execute(
                "DELETE FROM local_sessions WHERE session_id = ?",
                (session_id,),
            )
            cur_contents = self.connection.execute(
                """
                DELETE FROM contents
                WHERE content_id NOT IN (
                    SELECT prompt_content_id FROM turns WHERE prompt_content_id IS NOT NULL
                    UNION
                    SELECT instructions_content_id FROM turns WHERE instructions_content_id IS NOT NULL
                    UNION
                    SELECT output_content_id FROM turns WHERE output_content_id IS NOT NULL
                    UNION
                    SELECT content_id FROM timeline WHERE content_id IS NOT NULL
                )
                """
            )
        return {
            "session_id": session_id,
            "deleted_timeline": int(cur_tl.rowcount or 0),
            "deleted_turns": int(cur_turns.rowcount or 0),
            "deleted_session_row": int(cur_ls.rowcount or 0),
            "deleted_contents": int(cur_contents.rowcount or 0),
        }

    def get_local_session_details(self, session_id: str) -> dict | None:
        """Return aggregated metadata and description for a local_* or fork_* session."""
        rows = self.connection.execute(
            """
            SELECT
                t.turn_id,
                t.runtime_id,
                t.started_at,
                t.ended_at,
                t.status,
                t.error_message,
                t.metadata_json,
                cp.content_text AS prompt_text
            FROM turns t
            LEFT JOIN contents cp ON cp.content_id = t.prompt_content_id
            WHERE t.remote_session_id = ?
            ORDER BY t.started_at ASC, t.turn_id ASC
            """,
            (session_id,),
        ).fetchall()
        fork_meta = self.get_fork_metadata(session_id) if isinstance(session_id, str) and session_id.startswith("fork_") else None
        if not rows:
            if fork_meta and fork_meta.get("forked_from"):
                forked_at = fork_meta.get("forked_at")
                return {
                    "session_id": session_id,
                    "description": f"Fork of {fork_meta['forked_from']}",
                    "created_at": forked_at,
                    "last_active_at": forked_at,
                    "turn_count": 0,
                    "models": [],
                    "runtime_ids": [],
                    "status": "forked",
                    "error": None,
                    "forked_from": fork_meta["forked_from"],
                }
            return None

        created_at = rows[0]["started_at"]
        last_active_at = None
        for r in rows:
            cand = r["ended_at"] or r["started_at"]
            if cand and (last_active_at is None or cand > last_active_at):
                last_active_at = cand

        first_prompt = rows[0]["prompt_text"]
        cached_description = self.get_local_session_description(session_id)
        description = self._build_local_description(created_at, first_prompt, cached_description)

        models: list[str] = []
        runtime_ids: list[str] = []
        for r in rows:
            rid = r["runtime_id"]
            if rid and rid not in runtime_ids:
                runtime_ids.append(rid)
            raw_meta = r["metadata_json"]
            if raw_meta:
                try:
                    meta = json.loads(raw_meta) if isinstance(raw_meta, str) else raw_meta
                except (TypeError, json.JSONDecodeError):
                    meta = None
                if isinstance(meta, dict):
                    model = meta.get("model")
                    provider = meta.get("provider")
                    if model:
                        label = f"{provider} | {model}" if provider else str(model)
                        if label not in models:
                            models.append(label)

        last_row = rows[-1]
        details = {
            "session_id": session_id,
            "description": description or "",
            "created_at": created_at,
            "last_active_at": last_active_at,
            "turn_count": len(rows),
            "models": models,
            "runtime_ids": runtime_ids,
            "status": last_row["status"] or "unknown",
            "error": last_row["error_message"],
        }
        if fork_meta and fork_meta.get("forked_from"):
            details["forked_from"] = fork_meta["forked_from"]
        return details

    def close(self) -> None:
        self.connection.close()


def detect_database_project(connection: sqlite3.Connection) -> str | None:
    """Identify whether a diagnostic SQLite DB belongs to 'peforth' or 'chatlkk_cli'."""
    app_id = int(connection.execute("PRAGMA application_id").fetchone()[0])
    if app_id == PEFORTH_APPLICATION_ID:
        return "peforth"
    if app_id == CHATLKK_APPLICATION_ID:
        return "chatlkk_cli"
    if app_id != 0:
        return f"unknown(0x{app_id:08X})"

    tables = {
        str(r[0])
        for r in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    if "es_sync_state" in tables:
        return "chatlkk_cli"

    if "runtimes" in tables:
        rt_cols = {str(r[1]) for r in connection.execute("PRAGMA table_info(runtimes)").fetchall()}
        if "user_email" in rt_cols:
            return "chatlkk_cli"
        path_cols = [c for c in ("runtime_path", "source_path") if c in rt_cols]
        if not path_cols:
            return None
        col_sql = ", ".join(path_cols)
        where_sql = " OR ".join(f"{c} IS NOT NULL" for c in path_cols)
        rows = connection.execute(
            f"SELECT {col_sql} FROM runtimes WHERE {where_sql} LIMIT 20"
        ).fetchall()
        saw_chatlkk = False
        saw_peforth = False
        for r in rows:
            combined = " ".join(str(v or "") for v in r).lower()
            if "chatlkk" in combined:
                saw_chatlkk = True
            elif "peforth" in combined:
                saw_peforth = True
        if saw_chatlkk and not saw_peforth:
            return "chatlkk_cli"
        if saw_peforth and not saw_chatlkk:
            return "peforth"
    return None


def _validate_merge_source_connection(
    src_conn: sqlite3.Connection,
    *,
    expected_project: str,
) -> str | None:
    """Verify source DB has required diagnostic tables and matches expected_project."""
    tables = {
        str(r[0])
        for r in src_conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    required = ("contents", "runtimes", "turns", "timeline", "local_sessions")
    missing = [t for t in required if t not in tables]
    if missing:
        raise ValueError(
            f"Source is not a valid diagnostic database (missing tables: {', '.join(missing)})"
        )

    detected = detect_database_project(src_conn)
    if detected is None:
        raise ValueError("Cannot identify source database project (missing application_id and unambiguous legacy identity).")
    if detected != expected_project:
        raise ValueError(
            f"Refusing to merge '{detected}' database into '{expected_project}' database. "
            "Cross-project database merging is not allowed."
        )
    return detected


def _merge_single_sqlite_file(
    src_path: Path,
    dst_log: DiagnosticLog,
    *,
    expected_project: str,
) -> dict:
    """Merge one source into the caller-owned destination transaction."""
    src_resolved = src_path.expanduser().resolve()
    dst_resolved = dst_log.path.expanduser().resolve()
    if not src_resolved.is_file():
        raise FileNotFoundError(f"Source database not found: {src_resolved}")
    if src_resolved == dst_resolved:
        raise ValueError("Cannot merge a database into itself.")

    uri = f"file:{quote(str(src_resolved), safe='/:')}?mode=ro"
    src_conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    src_conn.row_factory = sqlite3.Row
    try:
        source_project = _validate_merge_source_connection(
            src_conn, expected_project=expected_project
        )

        dst_conn = dst_log.connection
        added = {
            "contents": 0,
            "runtimes": 0,
            "turns": 0,
            "timeline": 0,
            "local_sessions": 0,
        }
        skipped = {k: 0 for k in added}

        # 1. contents (deduplicated by (content_type, content_hash))
        content_id_map: dict[int, int] = {}
        for row in src_conn.execute(
            "SELECT content_id, content_hash, content_type, content_text, content_size, created_at "
            "FROM contents ORDER BY content_id ASC"
        ):
            old_id = int(row["content_id"])
            existing = dst_conn.execute(
                "SELECT content_id FROM contents WHERE content_type = ? AND content_hash = ?",
                (row["content_type"], row["content_hash"]),
            ).fetchone()
            if existing is not None:
                content_id_map[old_id] = int(existing["content_id"])
                skipped["contents"] += 1
            else:
                cur = dst_conn.execute(
                    """
                    INSERT INTO contents
                    (content_hash, content_type, content_text, content_size, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        row["content_hash"],
                        row["content_type"],
                        row["content_text"],
                        row["content_size"],
                        row["created_at"],
                    ),
                )
                content_id_map[old_id] = int(cur.lastrowid)
                added["contents"] += 1

        # 2. runtimes (globally unique runtime_id UUID)
        src_rt_cols = {str(r["name"]) for r in src_conn.execute("PRAGMA table_info(runtimes)").fetchall()}
        dst_rt_cols = [str(r["name"]) for r in dst_conn.execute("PRAGMA table_info(runtimes)").fetchall()]
        common_rt_cols = [c for c in dst_rt_cols if c in src_rt_cols]
        rt_col_sql = ", ".join(common_rt_cols)
        rt_ph_sql = ", ".join("?" for _ in common_rt_cols)
        involved_runtime_ids: set[str] = set()
        for row in src_conn.execute(f"SELECT {rt_col_sql} FROM runtimes"):
            rid = str(row["runtime_id"])
            involved_runtime_ids.add(rid)
            cur = dst_conn.execute(
                f"INSERT OR IGNORE INTO runtimes ({rt_col_sql}) VALUES ({rt_ph_sql})",
                tuple(row[c] for c in common_rt_cols),
            )
            if cur.rowcount > 0:
                added["runtimes"] += 1
            else:
                skipped["runtimes"] += 1
                if "finished_at" in src_rt_cols and row["finished_at"]:
                    dst_conn.execute(
                        """
                        UPDATE runtimes
                        SET finished_at = COALESCE(finished_at, ?),
                            exit_status = COALESCE(exit_status, ?)
                        WHERE runtime_id = ?
                        """,
                        (
                            row["finished_at"],
                            row["exit_status"] if "exit_status" in src_rt_cols else None,
                            rid,
                        ),
                    )

        # 3. turns (globally unique turn_id UUID, remapping content_id FKs)
        src_turn_cols = {str(r["name"]) for r in src_conn.execute("PRAGMA table_info(turns)").fetchall()}
        dst_turn_cols = [str(r["name"]) for r in dst_conn.execute("PRAGMA table_info(turns)").fetchall()]
        common_turn_cols = [c for c in dst_turn_cols if c in src_turn_cols]
        turn_col_sql = ", ".join(common_turn_cols)
        turn_ph_sql = ", ".join("?" for _ in common_turn_cols)
        fk_turn_cols = {"prompt_content_id", "instructions_content_id", "output_content_id"}
        affected_sessions: set[str] = set()
        for row in src_conn.execute(f"SELECT {turn_col_sql} FROM turns"):
            vals = []
            for c in common_turn_cols:
                v = row[c]
                if c in fk_turn_cols and v is not None:
                    v = content_id_map.get(int(v))
                vals.append(v)
            cur = dst_conn.execute(
                f"INSERT OR IGNORE INTO turns ({turn_col_sql}) VALUES ({turn_ph_sql})",
                tuple(vals),
            )
            if cur.rowcount > 0:
                added["turns"] += 1
                if "remote_session_id" in src_turn_cols and row["remote_session_id"]:
                    affected_sessions.add(str(row["remote_session_id"]))
            else:
                skipped["turns"] += 1
                # Fill missing fields from a later snapshot without overwriting
                # values already present in the destination.
                fill_cols = [c for c in common_turn_cols if c not in {"turn_id", "runtime_id", "started_at"}]
                if fill_cols:
                    dst_conn.execute(
                        "UPDATE turns SET " + ", ".join(
                            f"{c} = COALESCE({c}, ?)" for c in fill_cols
                        ) + " WHERE turn_id = ?",
                        tuple(vals[common_turn_cols.index(c)] for c in fill_cols) + (row["turn_id"],),
                    )
                    if "remote_session_id" in fill_cols and row["remote_session_id"]:
                        affected_sessions.add(str(row["remote_session_id"]))

        # 4. timeline (deduplicated by (runtime_id, sequence_no), remapping content_id)
        existing_events: set[tuple[str, int]] = set()
        if involved_runtime_ids:
            rids = sorted(involved_runtime_ids)
            for i in range(0, len(rids), 400):
                chunk = rids[i : i + 400]
                ph = ", ".join("?" for _ in chunk)
                for erow in dst_conn.execute(
                    f"SELECT runtime_id, sequence_no FROM timeline WHERE runtime_id IN ({ph})",
                    tuple(chunk),
                ):
                    existing_events.add((str(erow["runtime_id"]), int(erow["sequence_no"])))

        src_tl_cols = {str(r["name"]) for r in src_conn.execute("PRAGMA table_info(timeline)").fetchall()}
        dst_tl_cols = [
            str(r["name"])
            for r in dst_conn.execute("PRAGMA table_info(timeline)").fetchall()
            if str(r["name"]) != "event_id"
        ]
        common_tl_cols = [c for c in dst_tl_cols if c in src_tl_cols]
        tl_col_sql = ", ".join(common_tl_cols)
        tl_ph_sql = ", ".join("?" for _ in common_tl_cols)
        for row in src_conn.execute(f"SELECT {tl_col_sql} FROM timeline ORDER BY event_id ASC"):
            key = (str(row["runtime_id"]), int(row["sequence_no"]))
            if key in existing_events:
                skipped["timeline"] += 1
                continue
            vals = []
            for c in common_tl_cols:
                v = row[c]
                if c == "content_id" and v is not None:
                    v = content_id_map.get(int(v))
                vals.append(v)
            dst_conn.execute(
                f"INSERT INTO timeline ({tl_col_sql}) VALUES ({tl_ph_sql})",
                tuple(vals),
            )
            existing_events.add(key)
            added["timeline"] += 1

        # 5. local_sessions (merge metadata and recompute turn_count from turns)
        src_ls_cols = {str(r["name"]) for r in src_conn.execute("PRAGMA table_info(local_sessions)").fetchall()}
        desc_col = "description" if "description" in src_ls_cols else "summary"
        for row in src_conn.execute(
            f"SELECT session_id, {desc_col} AS description, created_at, last_active_at, turn_count, updated_at "
            "FROM local_sessions"
        ):
            sid = str(row["session_id"])
            affected_sessions.add(sid)
            existing = dst_conn.execute(
                "SELECT description, created_at, last_active_at, updated_at FROM local_sessions WHERE session_id = ?",
                (sid,),
            ).fetchone()
            if existing is None:
                dst_conn.execute(
                    """
                    INSERT INTO local_sessions
                    (session_id, description, created_at, last_active_at, turn_count, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sid,
                        row["description"],
                        row["created_at"],
                        row["last_active_at"],
                        row["turn_count"],
                        row["updated_at"] or _now(),
                    ),
                )
                added["local_sessions"] += 1
            else:
                skipped["local_sessions"] += 1
                new_created = min(
                    [v for v in (existing["created_at"], row["created_at"]) if v],
                    default=existing["created_at"],
                )
                new_active = max(
                    [v for v in (existing["last_active_at"], row["last_active_at"]) if v],
                    default=existing["last_active_at"],
                )
                new_desc = existing["description"] or row["description"]
                dst_conn.execute(
                    """
                    UPDATE local_sessions
                    SET description = ?, created_at = ?, last_active_at = ?, updated_at = ?
                    WHERE session_id = ?
                    """,
                    (new_desc, new_created, new_active, _now(), sid),
                )

        for sid in affected_sessions:
            cnt_row = dst_conn.execute(
                "SELECT COUNT(*) AS c FROM turns WHERE remote_session_id = ?",
                (sid,),
            ).fetchone()
            if cnt_row is not None:
                dst_conn.execute(
                    "UPDATE local_sessions SET turn_count = ? WHERE session_id = ?",
                    (int(cnt_row["c"]), sid),
                )


        return {
            "source": str(src_resolved),
            "target": str(dst_resolved),
            "project": expected_project,
            "source_project": source_project,
            "added": added,
            "skipped": skipped,
        }
    finally:
        src_conn.close()


def merge_diagnostic_database(
    source_path: str | os.PathLike[str],
    target_path: str | os.PathLike[str],
    *,
    expected_project: str = DB_PROJECT_ID,
    dry_run: bool = False,
    environment: str | None = None,
) -> dict:
    """Merge a SQLite diagnostics file (or directory of *.sqlite3 files) into target_path."""
    src = Path(source_path).expanduser().resolve()
    dst = Path(target_path).expanduser().resolve()
    if not src.exists():
        raise FileNotFoundError(f"Merge source not found: {src}")

    if src.is_dir():
        files = sorted(
            p.resolve()
            for p in src.glob("*.sqlite3")
            if p.is_file() and p.resolve() != dst
        )
        if not files:
            raise FileNotFoundError(f"No .sqlite3 files found in directory: {src}")
    else:
        files = [src]
    if src.is_file() and src == dst:
        raise ValueError("Cannot merge a database into itself.")

    env = environment or ("windows" if os.name == "nt" else "wsl")
    # Stage dry-runs in a private database; opening DiagnosticLog on the real
    # destination could create it, migrate its schema or change its journal mode.
    with tempfile.TemporaryDirectory() if dry_run else nullcontext() as staging:
        work_path = Path(staging) / "simulation.sqlite3" if dry_run else dst
        if dry_run and dst.exists():
            uri = f"file:{quote(str(dst), safe='/:')}?mode=ro"
            source = sqlite3.connect(uri, uri=True)
            try:
                copy = sqlite3.connect(str(work_path))
                try:
                    source.backup(copy)
                finally:
                    copy.close()
            finally:
                source.close()
        dst_log = DiagnosticLog(work_path, environment=env)
        try:
            total_added = {k: 0 for k in ("contents", "runtimes", "turns", "timeline", "local_sessions")}
            total_skipped = {k: 0 for k in total_added}
            per_file: list[dict] = []
            conn = dst_log.connection
            conn.execute("BEGIN IMMEDIATE")
            try:
                for fpath in files:
                    res = _merge_single_sqlite_file(
                        fpath, dst_log, expected_project=expected_project,
                    )
                    res["target"] = str(dst)
                    res["dry_run"] = bool(dry_run)
                    per_file.append(res)
                    for k in total_added:
                        total_added[k] += res["added"].get(k, 0)
                        total_skipped[k] += res["skipped"].get(k, 0)
                if dry_run:
                    conn.rollback()
                else:
                    conn.commit()
            except Exception:
                if conn.in_transaction:
                    conn.rollback()
                raise
            return {
                "source": str(src),
                "target": str(dst),
                "project": expected_project,
                "dry_run": bool(dry_run),
                "files_merged": len(per_file),
                "added": total_added,
                "skipped": total_skipped,
                "files": per_file,
            }
        finally:
            dst_log.close()


__all__ = [
    "CHATLKK_APPLICATION_ID",
    "DB_APPLICATION_ID",
    "DB_PROJECT_ID",
    "DiagnosticLog",
    "PEFORTH_APPLICATION_ID",
    "SCHEMA_VERSION",
    "detect_database_project",
    "get_hostname",
    "get_linux_machine_id",
    "get_machine_id",
    "get_windows_machine_guid",
    "merge_diagnostic_database",
]
