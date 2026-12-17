from __future__ import annotations

import difflib
import hashlib
import json
import sqlite3
from dataclasses import asdict
import threading
from functools import wraps
from pathlib import Path
from typing import Any

from .domain import AnalysisState, Meeting, TranscriptSegment, utc_now


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS meetings (
  id TEXT PRIMARY KEY, title TEXT NOT NULL, slug TEXT NOT NULL,
  started_at TEXT NOT NULL, ended_at TEXT, status TEXT NOT NULL,
  output_dir TEXT NOT NULL, capture_mode TEXT NOT NULL,
  local_user TEXT NOT NULL, metadata_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS segments (
  id INTEGER PRIMARY KEY AUTOINCREMENT, meeting_id TEXT NOT NULL REFERENCES meetings(id),
  channel TEXT NOT NULL, start_seconds REAL NOT NULL, end_seconds REAL NOT NULL,
  text TEXT NOT NULL, participant_id TEXT NOT NULL, confidence REAL, language TEXT,
  content_hash TEXT NOT NULL, created_at TEXT NOT NULL,
  UNIQUE(meeting_id, channel, content_hash)
);
CREATE INDEX IF NOT EXISTS ix_segments_meeting_start ON segments(meeting_id, start_seconds);
CREATE TABLE IF NOT EXISTS analysis_state (
  meeting_id TEXT PRIMARY KEY REFERENCES meetings(id), state_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS analysis_jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, meeting_id TEXT NOT NULL REFERENCES meetings(id),
  from_segment_id INTEGER NOT NULL, to_segment_id INTEGER NOT NULL,
  mode TEXT NOT NULL DEFAULT 'incremental',
  status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
  available_at TEXT NOT NULL, last_error TEXT, created_at TEXT NOT NULL,
  UNIQUE(meeting_id, from_segment_id, to_segment_id, mode)
);
CREATE TABLE IF NOT EXISTS control_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT, meeting_id TEXT NOT NULL REFERENCES meetings(id),
  action TEXT NOT NULL, created_at TEXT NOT NULL, consumed_at TEXT
);
CREATE TABLE IF NOT EXISTS meeting_integrations (
  meeting_id TEXT PRIMARY KEY REFERENCES meetings(id), provider TEXT NOT NULL,
  external_id TEXT NOT NULL, platform TEXT NOT NULL, native_id TEXT,
  status TEXT NOT NULL DEFAULT 'requested', last_error TEXT, updated_at TEXT NOT NULL,
  codex_authorized INTEGER NOT NULL DEFAULT 0
);
"""


def _synchronized(method: Any) -> Any:
    @wraps(method)
    def wrapped(self: "MeetingStore", *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            return method(self, *args, **kwargs)
    return wrapped


class MeetingStore:
    """Persistência SQLite local, com escritas curtas e idempotentes."""

    def __init__(self, database_path: Path):
        self.path = Path(database_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.connection = sqlite3.connect(self.path, timeout=15, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA synchronous=FULL")
        self.connection.executescript(SCHEMA)
        self.connection.commit()

    @_synchronized
    def close(self) -> None:
        self.connection.close()

    @_synchronized
    def create_meeting(self, meeting: Meeting, local_user: str, metadata: dict[str, Any]) -> None:
        with self.connection:
            self.connection.execute(
                "INSERT INTO meetings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (meeting.id, meeting.title, meeting.slug, meeting.started_at, meeting.ended_at,
                 meeting.status, meeting.output_dir, meeting.capture_mode, local_user,
                 json.dumps(metadata, ensure_ascii=False)),
            )
            self.connection.execute(
                "INSERT INTO analysis_state VALUES (?, ?, ?)",
                (meeting.id, json.dumps(asdict(AnalysisState()), ensure_ascii=False), utc_now()),
            )

    @_synchronized
    def _merge_repeat(self, segment: TranscriptSegment, canonical: str, digest: str) -> bool:
        """O Teams reenvia a mesma frase enquanto a ajusta: 80% ou mais de semelhança vira uma linha só."""
        rows = self.connection.execute(
            """SELECT id, text, start_seconds FROM segments WHERE meeting_id=? AND participant_id=?
               ORDER BY id DESC LIMIT 8""", (segment.meeting_id, segment.participant_id)).fetchall()
        for row_id, text, start in rows:
            previous = " ".join(text.casefold().split())
            gap = abs(segment.start_seconds - start)
            # Frase idêntica bem depois é uma nova fala ("chat, fala comigo" repetido).
            if gap > (8 if previous == canonical else 45):
                continue
            plain, old = canonical.rstrip(" .!?…"), previous.rstrip(" .!?…")
            similar = difflib.SequenceMatcher(None, old, plain).ratio() >= 0.8
            if not similar and not (len(old) >= 12 and plain.startswith(old)):
                continue
            if len(canonical) > len(previous):
                with self.connection:
                    self.connection.execute("UPDATE OR IGNORE segments SET text=?, content_hash=? WHERE id=?",
                                            (segment.text.strip(), digest, row_id))
            return True
        return False

    def add_segment(self, segment: TranscriptSegment) -> int | None:
        canonical = " ".join(segment.text.casefold().split())
        digest = hashlib.sha256(
            f"{segment.channel}\0{round(segment.start_seconds, 1)}\0{canonical}".encode("utf-8")
        ).hexdigest()
        if self._merge_repeat(segment, canonical, digest):
            return None
        with self.connection:
            cursor = self.connection.execute(
                """INSERT OR IGNORE INTO segments
                   (meeting_id, channel, start_seconds, end_seconds, text, participant_id,
                    confidence, language, content_hash, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (segment.meeting_id, segment.channel, segment.start_seconds, segment.end_seconds,
                 segment.text.strip(), segment.participant_id, segment.confidence,
                 segment.language, digest, segment.created_at),
            )
        return cursor.lastrowid if cursor.rowcount else None

    @_synchronized
    def get_meeting(self, meeting_id: str) -> Meeting | None:
        row = self.connection.execute("SELECT * FROM meetings WHERE id=?", (meeting_id,)).fetchone()
        return self._meeting(row) if row else None

    @_synchronized
    def meeting_context(self, meeting_id: str) -> tuple[str, dict[str, Any]]:
        row = self.connection.execute(
            "SELECT local_user, metadata_json FROM meetings WHERE id=?", (meeting_id,)
        ).fetchone()
        if row is None:
            raise KeyError("Reunião não encontrada")
        return row["local_user"], json.loads(row["metadata_json"])

    @_synchronized
    def current_meeting(self) -> Meeting | None:
        row = self.connection.execute(
            "SELECT * FROM meetings WHERE status IN ('starting','active','paused') ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        return self._meeting(row) if row else None

    @_synchronized
    def list_meetings(self, limit: int = 50) -> list[Meeting]:
        rows = self.connection.execute(
            "SELECT * FROM meetings ORDER BY started_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [self._meeting(row) for row in rows]

    @staticmethod
    def _meeting(row: sqlite3.Row) -> Meeting:
        return Meeting(row["id"], row["title"], row["slug"], row["started_at"],
                       row["ended_at"], row["status"], row["output_dir"], row["capture_mode"])

    @_synchronized
    def set_status(self, meeting_id: str, status: str, *, ended: bool = False) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE meetings SET status=?, ended_at=? WHERE id=?",
                (status, utc_now() if ended else None, meeting_id),
            )

    @_synchronized
    def segments(self, meeting_id: str, after_id: int = 0) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM segments WHERE meeting_id=? AND id>? ORDER BY start_seconds, id",
            (meeting_id, after_id),
        ).fetchall()
        return [dict(row) for row in rows]

    def all_segments(self, meeting_id: str) -> list[dict[str, Any]]:
        return self.segments(meeting_id)

    @_synchronized
    def latest_segment_id(self, meeting_id: str) -> int:
        row = self.connection.execute(
            "SELECT COALESCE(MAX(id), 0) AS last_id FROM segments WHERE meeting_id=?", (meeting_id,)
        ).fetchone()
        return int(row["last_id"])

    @_synchronized
    def load_analysis(self, meeting_id: str) -> AnalysisState:
        row = self.connection.execute(
            "SELECT state_json FROM analysis_state WHERE meeting_id=?", (meeting_id,)
        ).fetchone()
        if not row:
            return AnalysisState()
        return AnalysisState(**json.loads(row["state_json"]))

    @_synchronized
    def save_analysis(self, meeting_id: str, state: AnalysisState) -> None:
        state.updated_at = utc_now()
        with self.connection:
            self.connection.execute(
                "INSERT INTO analysis_state VALUES (?, ?, ?) ON CONFLICT(meeting_id) DO UPDATE SET state_json=excluded.state_json, updated_at=excluded.updated_at",
                (meeting_id, json.dumps(asdict(state), ensure_ascii=False), state.updated_at),
            )

    @_synchronized
    def enqueue_analysis(self, meeting_id: str, first_id: int, last_id: int,
                         mode: str = "incremental") -> int | None:
        if last_id < first_id:
            return None
        with self.connection:
            cursor = self.connection.execute(
                "INSERT OR IGNORE INTO analysis_jobs (meeting_id,from_segment_id,to_segment_id,mode,available_at,created_at) VALUES (?,?,?,?,?,?)",
                (meeting_id, first_id, last_id, mode, utc_now(), utc_now()),
            )
        return cursor.lastrowid if cursor.rowcount else None

    @_synchronized
    def claim_analysis_job(self, meeting_id: str) -> dict[str, Any] | None:
        now = utc_now()
        with self.connection:
            row = self.connection.execute(
                "SELECT * FROM analysis_jobs WHERE meeting_id=? AND status IN ('pending','retry') "
                "AND available_at<=? ORDER BY id LIMIT 1", (meeting_id, now)
            ).fetchone()
            if row is None:
                return None
            self.connection.execute(
                "UPDATE analysis_jobs SET status='processing', attempts=attempts+1 WHERE id=?", (row["id"],)
            )
            result = dict(row)
            result["attempts"] += 1
            result["status"] = "processing"
            return result

    @_synchronized
    def finish_analysis_job(self, job_id: int, status: str, error: str | None = None,
                            available_at: str | None = None) -> None:
        if status not in {"done", "retry", "failed"}:
            raise ValueError("Estado de análise inválido")
        with self.connection:
            self.connection.execute(
                "UPDATE analysis_jobs SET status=?, last_error=?, available_at=COALESCE(?,available_at) WHERE id=?",
                (status, error, available_at, job_id),
            )

    @_synchronized
    def recover_processing_jobs(self, meeting_id: str) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE analysis_jobs SET status='retry', available_at=?, last_error='worker_interrupted' "
                "WHERE meeting_id=? AND status='processing'",
                (utc_now(), meeting_id),
            )

    @_synchronized
    def save_integration(self, meeting_id: str, provider: str, external_id: str,
                         platform: str, native_id: str | None, status: str,
                         last_error: str | None = None, codex_authorized: bool = False) -> None:
        with self.connection:
            self.connection.execute(
                """INSERT INTO meeting_integrations
                   (meeting_id,provider,external_id,platform,native_id,status,last_error,updated_at,codex_authorized)
                   VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(meeting_id) DO UPDATE SET
                   external_id=excluded.external_id, platform=excluded.platform,
                   native_id=excluded.native_id, status=excluded.status,
                   last_error=excluded.last_error, updated_at=excluded.updated_at,
                   codex_authorized=excluded.codex_authorized""",
                (meeting_id, provider, external_id, platform, native_id, status, last_error, utc_now(),
                 int(codex_authorized)),
            )

    @_synchronized
    def integration(self, meeting_id: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM meeting_integrations WHERE meeting_id=?", (meeting_id,)
        ).fetchone()
        return dict(row) if row else None

    @_synchronized
    def request_control(self, meeting_id: str, action: str) -> None:
        if action not in {"pause", "resume", "stop"}:
            raise ValueError("Ação de controle inválida")
        with self.connection:
            self.connection.execute(
                "INSERT INTO control_requests (meeting_id,action,created_at) VALUES (?,?,?)",
                (meeting_id, action, utc_now()),
            )

    @_synchronized
    def pending_controls(self, meeting_id: str) -> list[sqlite3.Row]:
        return self.connection.execute(
            "SELECT * FROM control_requests WHERE meeting_id=? AND consumed_at IS NULL ORDER BY id",
            (meeting_id,),
        ).fetchall()

    @_synchronized
    def consume_control(self, request_id: int) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE control_requests SET consumed_at=? WHERE id=?", (utc_now(), request_id)
            )

    @_synchronized
    def totals(self, meeting_id: str) -> dict[str, int]:
        row = self.connection.execute(
            "SELECT COUNT(*) AS segments FROM segments WHERE meeting_id=?", (meeting_id,)
        ).fetchone()
        jobs = self.connection.execute(
            "SELECT COUNT(*) AS pending FROM analysis_jobs WHERE meeting_id=? AND status IN ('pending','retry')",
            (meeting_id,),
        ).fetchone()
        return {"segments": int(row["segments"]), "pending_jobs": int(jobs["pending"])}
