from __future__ import annotations

import uuid
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from .domain import AnalysisState, Meeting, TranscriptSegment, utc_now
from .reports import ReportWriter, safe_slug
from .storage import MeetingStore


class MeetingService:
    def __init__(self, root: Path, config: dict[str, Any]):
        self.root = root.resolve()
        self.config = config
        db = (self.root / config["app"]["database"]).resolve()
        if not db.is_relative_to(self.root):
            raise ValueError("O banco local deve permanecer dentro do projeto")
        self.store = MeetingStore(db)
        self.reports = ReportWriter(self.root)
        self._report_lock = threading.RLock()
        self.last_report_update: str | None = None

    def start_meeting(self, title: str, capture_mode: str, authorization: str) -> Meeting:
        if authorization not in {"confirmed", "synthetic"}:
            raise PermissionError("Confirme que a reunião está autorizada antes de iniciar a captura")
        if self.store.current_meeting():
            raise RuntimeError("Já existe uma reunião ativa ou pausada")
        now = datetime.now().astimezone()
        slug = f"{now:%Y-%m-%d_%H-%M}_{safe_slug(title)}"
        meeting_id = uuid.uuid4().hex
        output_dir = str(Path(self.config["app"]["reports_root"]) / slug)
        meeting = Meeting(meeting_id, title.strip(), slug, now.isoformat(timespec="seconds"), None,
                          "active", output_dir, capture_mode)
        metadata = {"authorization_confirmed_at": utc_now(), "authorization_method":
                    "synthetic_fixture" if authorization == "synthetic" else "interactive_cli"}
        self.store.create_meeting(meeting, self.config["app"]["local_user"], metadata)
        self.refresh(meeting_id)
        return meeting

    def add_segment(self, segment: TranscriptSegment) -> bool:
        if self.store.add_segment(segment) is None:
            return False
        self.refresh(segment.meeting_id)
        return True

    def refresh(self, meeting_id: str) -> Path:
        meeting = self.store.get_meeting(meeting_id)
        if meeting is None:
            raise KeyError("Reunião não encontrada")
        local_user, metadata = self.store.meeting_context(meeting_id)
        with self._report_lock:
            directory = self.reports.write(
                meeting, self.store.all_segments(meeting_id), self.store.load_analysis(meeting_id),
                local_user=local_user, metadata=metadata,
            )
            self.last_report_update = utc_now()
            return directory

    def set_analysis(self, meeting_id: str, state: AnalysisState) -> None:
        self.store.save_analysis(meeting_id, state)
        self.refresh(meeting_id)

    def stop_meeting(self, meeting_id: str) -> Meeting:
        self.store.set_status(meeting_id, "completed", ended=True)
        self.refresh(meeting_id)
        meeting = self.store.get_meeting(meeting_id)
        assert meeting is not None
        return meeting

    def close(self) -> None:
        self.store.close()
