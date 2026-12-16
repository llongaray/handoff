from __future__ import annotations

import logging
import json
import os
import queue
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import msvcrt

from .analysis import CodexAnalyzer, retry_delay
from .capture import AudioChunk, WasapiCapture, build_capture_targets
from .domain import AnalysisState, Meeting, TranscriptSegment
from .service import MeetingService
from .transcription import FasterWhisperTranscriber
from .reports import atomic_write


logger = logging.getLogger("aray_meeting.runtime")


class ProcessLock:
    """Lock de arquivo liberado automaticamente pelo Windows quando o worker termina."""

    def __init__(self, path: Path):
        self.path = path
        self.stream: Any | None = None

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.stream = self.path.open("a+b")
        if self.path.stat().st_size == 0:
            self.stream.write(b"\0")
            self.stream.flush()
        self.stream.seek(0)
        try:
            msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError:
            self.stream.close()
            self.stream = None
            return False

    def release(self) -> None:
        if self.stream is None:
            return
        try:
            self.stream.seek(0)
            msvcrt.locking(self.stream.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            self.stream.close()
            self.stream = None


def worker_is_running(project_root: Path) -> bool:
    lock = ProcessLock(project_root / "data" / "meeting.lock")
    if not lock.acquire():
        return True
    lock.release()
    return False


class CodexQueueWorker:
    def __init__(self, service: MeetingService, meeting: Meeting, config: dict[str, Any]):
        self.service = service
        self.meeting = meeting
        self.config = config
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, name="aray-codex-queue", daemon=True)
        self.last_status = "desabilitado"

    def start(self) -> None:
        if (self.config["analysis"].get("codex_enabled")
                and self.config["analysis"].get("external_processing_authorized")):
            self.last_status = "aguardando"
            self.thread.start()

    def _run(self) -> None:
        analyzer = CodexAnalyzer(self.config)
        max_retries = max(1, int(self.config["analysis"].get("max_retries", 3)))
        while not self.stop_event.is_set():
            job = self.service.store.claim_analysis_job(self.meeting.id)
            if job is None:
                self.stop_event.wait(0.5)
                continue
            try:
                rows = [s for s in self.service.store.segments(
                    self.meeting.id, after_id=int(job["from_segment_id"]) - 1
                ) if int(s["id"]) <= int(job["to_segment_id"])]
                prior = self.service.store.load_analysis(self.meeting.id)
                if not rows:
                    self.service.store.finish_analysis_job(int(job["id"]), "done")
                    continue
                self.last_status = "processando"
                updated = analyzer.analyze(
                    rows, prior, self.config["app"]["local_user"],
                )
                self.service.set_analysis(self.meeting.id, updated)
                self.service.store.finish_analysis_job(int(job["id"]), "done")
                self.last_status = "concluído"
            except Exception as exc:
                attempt = int(job["attempts"])
                error_kind = type(exc).__name__
                if attempt < max_retries:
                    retry_at = (datetime.now(timezone.utc) + timedelta(seconds=retry_delay(attempt))).isoformat(timespec="seconds")
                    self.service.store.finish_analysis_job(int(job["id"]), "retry", error_kind, retry_at)
                    self.last_status = f"retentativa {attempt}/{max_retries} ({error_kind})"
                else:
                    self.service.store.finish_analysis_job(int(job["id"]), "failed", error_kind)
                    self.last_status = f"indisponível ({error_kind})"
                logger.warning("Falha na análise Codex: %s", error_kind)

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread.is_alive():
            self.thread.join(timeout=2)


class MeetingRuntime:
    def __init__(self, project_root: Path, service: MeetingService, config: dict[str, Any]):
        self.root = project_root
        self.service = service
        self.config = config
        self.lock = ProcessLock(project_root / "data" / "meeting.lock")
        self.audio_queue: queue.Queue[AudioChunk] = queue.Queue(maxsize=20)
        self.capture: WasapiCapture | None = None
        self.transcriber = FasterWhisperTranscriber(config, project_root)
        self.transcription_stop = threading.Event()
        self.transcription_failed = threading.Event()
        self.transcription_state = "aguardando áudio"
        self.transcription_thread: threading.Thread | None = None
        self.codex_worker: CodexQueueWorker | None = None

    def run(self, title: str) -> int:
        if not self.lock.acquire():
            raise RuntimeError("Já existe uma captura ativa neste projeto")
        meeting: Meeting | None = None
        try:
            stale = self.service.store.current_meeting()
            if stale:
                self.service.store.recover_processing_jobs(stale.id)
                self.service.store.set_status(stale.id, "interrompida", ended=True)
                self.service.refresh(stale.id)
                logger.warning("Reunião anterior recuperada como interrompida: %s", stale.id)

            # Pré-valida targets por metadados; nenhum stream é aberto até aqui.
            _, _, capture_mode = build_capture_targets(self.config)
            print("Carregando modelo Faster-Whisper local; nenhum dispositivo de áudio foi aberto.")
            self.transcriber.load()
            meeting = self.service.start_meeting(title, capture_mode, authorization="confirmed")
            self._start_capture(meeting)
            self.codex_worker = CodexQueueWorker(self.service, meeting, self.config)
            self.codex_worker.start()
            self.transcription_thread = threading.Thread(
                target=self._transcribe_loop, args=(meeting,), name="aray-transcription", daemon=True,
            )
            self.transcription_thread.start()
            print("\n╔══════════════════════════════════════════════════════════════╗")
            print("║ CAPTURA ATIVA — somente a reunião autorizada pelo usuário  ║")
            print("║ Áudio mantido apenas em buffers de memória.                 ║")
            print("╚══════════════════════════════════════════════════════════════╝")
            print(f"Reunião: {meeting.title}\nModo: {meeting.capture_mode}\nRelatórios: {self.root / meeting.output_dir}")
            self._monitor(meeting)
            return 0
        finally:
            self._stop_capture()
            self.transcription_stop.set()
            if self.transcription_thread and self.transcription_thread.is_alive():
                self.transcription_thread.join(timeout=12)
            if meeting:
                if self.codex_worker:
                    self._schedule_pending_analysis(meeting, "final")
                    if self.codex_worker.thread.is_alive():
                        self.codex_worker.thread.join(timeout=3)
                    self.codex_worker.stop()
                self.service.stop_meeting(meeting.id)
            self.lock.release()

    def _start_capture(self, meeting: Meeting) -> None:
        capture = WasapiCapture(self.config, pending=self.audio_queue)
        capture.start()
        self.capture = capture
        self.service.store.set_status(meeting.id, "active")

    def _stop_capture(self) -> None:
        if self.capture:
            self.capture.stop(timeout=4)
            self.capture = None

    def _transcribe_loop(self, meeting: Meeting) -> None:
        while not self.transcription_stop.is_set() or not self.audio_queue.empty():
            try:
                chunk = self.audio_queue.get(timeout=0.4)
            except queue.Empty:
                continue
            try:
                self.transcription_state = "transcrevendo localmente"
                recognized, detected_language, inference_seconds = self.transcriber.transcribe(chunk.samples)
                channel = chunk.channel
                participant = "USUÁRIO LOCAL" if channel == "microphone" else "PARTICIPANTE 01"
                for item in recognized:
                    start = max(0.0, chunk.start_seconds + item.start_seconds)
                    end = max(start, chunk.start_seconds + item.end_seconds)
                    segment = TranscriptSegment(
                        meeting_id=meeting.id, channel=channel, start_seconds=start,
                        end_seconds=end, text=item.text, participant_id=participant,
                        confidence=item.confidence, language=item.language or detected_language,
                    )
                    self.service.add_segment(segment)
                self.transcription_state = f"ativa (ASR {inference_seconds:.1f}s)"
            except Exception as exc:
                self.transcription_state = f"erro: {type(exc).__name__}"
                self.transcription_failed.set()
                logger.error("Falha na transcrição local: %s", type(exc).__name__)
            finally:
                self.audio_queue.task_done()

    def _schedule_pending_analysis(self, meeting: Meeting, mode: str) -> None:
        if not self.codex_worker or not self.codex_worker.thread.is_alive():
            return
        latest = self.service.store.latest_segment_id(meeting.id)
        state = self.service.store.load_analysis(meeting.id)
        first = state.next_segment_id + 1
        if mode == "final" and latest >= first:
            self.service.store.enqueue_analysis(meeting.id, first, latest, mode)
        elif latest >= first:
            self.service.store.enqueue_analysis(meeting.id, first, latest, mode)

    def _schedule_cadence(self, meeting: Meeting, elapsed: float,
                          next_summary: float, next_decisions: float) -> tuple[float, float]:
        if self.codex_worker and self.codex_worker.thread.is_alive():
            if elapsed >= next_summary:
                self._schedule_pending_analysis(meeting, "incremental")
                next_summary = elapsed + int(self.config["analysis"]["report_interval_seconds"])
            if elapsed >= next_decisions:
                latest = self.service.store.latest_segment_id(meeting.id)
                if latest:
                    self.service.store.enqueue_analysis(meeting.id, latest, latest, "consolidation")
                next_decisions = elapsed + int(self.config["analysis"]["decisions_interval_seconds"])
        return next_summary, next_decisions

    def _monitor(self, meeting: Meeting) -> None:
        started = time.monotonic()
        next_summary = int(self.config["analysis"]["report_interval_seconds"])
        next_decisions = int(self.config["analysis"]["decisions_interval_seconds"])
        last_print = 0.0
        last_cpu_wall = time.monotonic()
        last_cpu_process = time.process_time()
        stopping = False
        while not stopping:
            elapsed = time.monotonic() - started
            next_summary, next_decisions = self._schedule_cadence(
                meeting, elapsed, next_summary, next_decisions,
            )
            for request in self.service.store.pending_controls(meeting.id):
                action = request["action"]
                if action == "pause":
                    self._stop_capture()
                    self.service.store.set_status(meeting.id, "paused")
                elif action == "resume":
                    try:
                        self._start_capture(meeting)
                    except Exception as exc:
                        self.transcription_state = f"captura indisponível ({type(exc).__name__})"
                    else:
                        self.service.store.set_status(meeting.id, "active")
                elif action == "stop":
                    stopping = True
                self.service.store.consume_control(int(request["id"]))
                self.service.refresh(meeting.id)
            if self.transcription_failed.is_set():
                stopping = True
            if time.monotonic() - last_print >= 3.0:
                now_mono = time.monotonic()
                cpu_now = time.process_time()
                cpu_percent = max(0.0, cpu_now - last_cpu_process) / max(0.01, now_mono - last_cpu_wall)
                cpu_percent = cpu_percent * 100 / max(1, os.cpu_count() or 1)
                last_cpu_wall, last_cpu_process = now_mono, cpu_now
                last_print = now_mono
                current = self.service.store.get_meeting(meeting.id)
                totals = self.service.store.totals(meeting.id)
                cap_status = self.capture.status if self.capture else None
                memory_mb = self._working_set_mb()
                snapshot = {
                    "meeting_id": meeting.id, "title": meeting.title,
                    "status": current.status if current else "unknown",
                    "elapsed_seconds": int(elapsed), "capture_mode": meeting.capture_mode,
                    "teams_capture": cap_status.teams if cap_status else "pausado",
                    "microphone_capture": cap_status.microphone if cap_status else "pausado",
                    "transcription": self.transcription_state, "segments": totals["segments"],
                    "pending_audio_chunks": self.audio_queue.qsize(),
                    "pending_analysis_jobs": totals["pending_jobs"],
                    "codex": self.codex_worker.last_status if self.codex_worker else "desabilitado",
                    "cpu_percent_total": round(cpu_percent, 2), "working_set_mb": memory_mb,
                    "last_report_update": self.service.last_report_update,
                }
                atomic_write(self.root / "data" / "runtime-status.json", json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n")
                print(
                    f"\r[{current.status if current else 'encerrada'}] {int(elapsed)//60:02}:{int(elapsed)%60:02} "
                    f"| Teams: {cap_status.teams if cap_status else 'pausado'} "
                    f"| Mic: {cap_status.microphone if cap_status else 'pausado'} "
                    f"| ASR: {self.transcription_state} | segmentos: {totals['segments']} "
                    f"| fila áudio: {self.audio_queue.qsize()} "
                    f"| CPU: {cpu_percent:.1f}% RAM: {memory_mb if memory_mb is not None else 'n/d'} MB "
                    f"| Codex: {self.codex_worker.last_status if self.codex_worker else 'desabilitado'}",
                    end="", flush=True,
                )
            time.sleep(0.2)
        print("\nEncerrando captura e finalizando relatórios...")

    @staticmethod
    def _working_set_mb() -> float | None:
        try:
            from .benchmark import _working_set_bytes
            amount = _working_set_bytes()
            return round(amount / (1024 * 1024), 1) if amount else None
        except Exception:
            return None
