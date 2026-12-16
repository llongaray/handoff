from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class RecognizedText:
    text: str
    start_seconds: float
    end_seconds: float
    confidence: float | None
    language: str | None


class FasterWhisperTranscriber:
    """ASR local, carregado sob demanda para manter o doctor leve."""

    def __init__(self, config: dict[str, Any], project_root: Path):
        self.config = config["transcription"]
        self.model_path = project_root / "models" / "faster-whisper"
        self.model_path.mkdir(parents=True, exist_ok=True)
        self._model: Any | None = None
        self.load_seconds: float | None = None

    def load(self) -> None:
        if self._model is not None:
            return
        from faster_whisper import WhisperModel

        start = time.perf_counter()
        self._model = WhisperModel(
            self.config["model"], device=self.config["device"],
            compute_type=self.config["compute_type"],
            cpu_threads=int(self.config["cpu_threads"]), num_workers=1,
            download_root=str(self.model_path),
            local_files_only=bool(self.config.get("local_files_only", False)),
        )
        self.load_seconds = time.perf_counter() - start

    def transcribe(self, samples: Any, *, vad_filter: bool = True) -> tuple[list[RecognizedText], str | None, float]:
        self.load()
        start = time.perf_counter()
        segments, info = self._model.transcribe(
            samples,
            language=self.config.get("language", "pt"),
            task="transcribe",
            beam_size=int(self.config.get("beam_size", 1)),
            best_of=1,
            initial_prompt=self.config.get("initial_prompt", ""),
            condition_on_previous_text=False,
            vad_filter=vad_filter,
            vad_parameters={"min_silence_duration_ms": 450, "speech_pad_ms": 180},
            without_timestamps=False,
            word_timestamps=False,
            temperature=0.0,
        )
        recognized = [
            RecognizedText(
                text=segment.text.strip(), start_seconds=float(segment.start),
                end_seconds=float(segment.end),
                confidence=(float(segment.avg_logprob) if segment.avg_logprob is not None else None),
                language=getattr(info, "language", None),
            )
            for segment in segments
            if segment.text and segment.text.strip()
        ]
        return recognized, getattr(info, "language", None), time.perf_counter() - start
