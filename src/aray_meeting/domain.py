from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True, slots=True)
class TranscriptSegment:
    meeting_id: str
    channel: str
    start_seconds: float
    end_seconds: float
    text: str
    participant_id: str = "PARTICIPANTE NÃO IDENTIFICADO"
    confidence: float | None = None
    language: str | None = None
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.channel not in {"teams", "microphone", "simulation"}:
            raise ValueError("Canal de áudio inválido")
        if self.start_seconds < 0 or self.end_seconds < self.start_seconds:
            raise ValueError("Intervalo de transcrição inválido")
        if not self.text.strip():
            raise ValueError("O segmento precisa conter texto")


@dataclass(frozen=True, slots=True)
class Meeting:
    id: str
    title: str
    slug: str
    started_at: str
    ended_at: str | None
    status: str
    output_dir: str
    capture_mode: str


@dataclass(slots=True)
class AnalysisState:
    summary: str = ""
    decisions: list[dict[str, Any]] = field(default_factory=list)
    tasks: list[dict[str, Any]] = field(default_factory=list)
    risks: list[dict[str, Any]] = field(default_factory=list)
    incidents: list[dict[str, Any]] = field(default_factory=list)
    topics: list[str] = field(default_factory=list)
    next_segment_id: int = 0
    updated_at: str = field(default_factory=utc_now)
