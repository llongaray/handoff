from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import legendas
from .config import load_config
from .domain import TranscriptSegment
from .reports import atomic_write
from .runtime import CodexQueueWorker, ProcessLock
from .service import MeetingService
from .vexa import VexaClient, VexaError, poll_delay


logger = logging.getLogger("aray_meeting.vexa_worker")
STOP_GRACE_SECONDS = 90


def spawn_worker(project_root: Path, meeting_id: str) -> int:
    root = project_root.resolve()
    log_path = root / "logs" / "vexa-worker.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    stream = log_path.open("a", encoding="utf-8")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    try:
        process = subprocess.Popen(
            [sys.executable, "-m", "aray_meeting.vexa_worker", "--root", str(root), "--meeting-id", meeting_id],
            cwd=root, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
            close_fds=True, creationflags=flags,
        )
    finally:
        stream.close()
    return process.pid


def worker_main(project_root: Path, meeting_id: str) -> int:
    root = project_root.resolve()
    lock = ProcessLock(root / "data" / "meeting.lock")
    if not lock.acquire():
        return 2
    service: MeetingService | None = None
    codex_worker: CodexQueueWorker | None = None
    follower: legendas.Follower | None = None
    try:
        config = load_config(root)
        service = MeetingService(root, config)
        meeting = service.store.get_meeting(meeting_id)
        integration = service.store.integration(meeting_id)
        if not meeting or not integration or integration["provider"] != "vexa":
            return 2
        if not integration.get("codex_authorized"):
            config["analysis"]["codex_enabled"] = False
            config["analysis"]["external_processing_authorized"] = False
        client = VexaClient(config["vexa"]["base_url"], timeout=float(config["vexa"]["timeout_seconds"]))
        codex_worker = CodexQueueWorker(service, meeting, config)
        codex_worker.start()
        start = time.monotonic()
        next_report = int(config["analysis"]["report_interval_seconds"])
        next_decisions = int(config["analysis"]["decisions_interval_seconds"])
        failures = 0
        meeting_epoch = datetime.fromisoformat(meeting.started_at).timestamp()
        stopping_since: float | None = None
        follower, using_captions = legendas.Follower(integration["external_id"]), False
        _write_worker_status(root, meeting_id, "conectando ao Vexa", 0)

        while True:
            current = service.store.get_meeting(meeting_id)
            integration = service.store.integration(meeting_id)
            if current is None or current.status in {"completed", "interrompida"}:
                break
            try:
                record, segments = client.transcript(integration["external_id"])
                details = client.meeting(integration["external_id"])
                failures = 0
                remote_status = str(details.get("status") or record.get("status") or "active")
                native_id = details.get("native_meeting_id") or record.get("native_meeting_id") or integration.get("native_id")
                platform = details.get("platform") or record.get("platform") or "teams"
                terminal = remote_status in {"completed", "failed", "evicted", "stopped", "cancelled", "canceled"}
                # Relê: vexa-stop pode ter gravado "stopping" durante as chamadas HTTP.
                stopping = service.store.integration(meeting_id)["status"] == "stopping"
                if stopping and stopping_since is None:
                    stopping_since = time.monotonic()
                service.store.save_integration(meeting_id, "vexa", integration["external_id"],
                                               str(platform), str(native_id) if native_id else None,
                                               "stopping" if stopping and not terminal else remote_status,
                                               codex_authorized=bool(integration.get("codex_authorized")))
                # Legendas do Teams, quando existem, substituem o Whisper local: mais rápidas e precisas.
                for moment, name, text in follower.read():
                    using_captions = True
                    start = max(0.0, moment - meeting_epoch)
                    service.add_segment(TranscriptSegment(
                        meeting_id=meeting_id, channel="teams", start_seconds=start, end_seconds=start,
                        text=text, participant_id=config["vexa"].get("speaker_names", {}).get(name, name)
                        or "PARTICIPANTE NÃO IDENTIFICADO", language="pt",
                    ))
                # O Whisper só entra se as legendas não aparecerem no primeiro minuto.
                reserve = time.monotonic() - start > 60 or terminal
                for item in (segments if reserve and not using_captions else []):
                    speaker = item.speaker.strip() if item.speaker and item.speaker.strip() else "PARTICIPANTE NÃO IDENTIFICADO"
                    speaker = config["vexa"].get("speaker_names", {}).get(speaker, speaker)
                    # O Vexa ao vivo envia horário absoluto (epoch); os relatórios usam tempo desde o início.
                    offset = meeting_epoch if item.start > 1e9 else 0.0
                    start = max(0.0, item.start - offset)
                    service.add_segment(TranscriptSegment(
                        meeting_id=meeting_id, channel="teams", start_seconds=start,
                        end_seconds=max(start, item.end - offset), text=item.text, participant_id=speaker,
                        confidence=item.confidence, language=item.language,
                    ))
                elapsed = time.monotonic() - start
                if codex_worker and codex_worker.thread.is_alive():
                    latest = service.store.latest_segment_id(meeting_id)
                    state = service.store.load_analysis(meeting_id)
                    if elapsed >= next_report:
                        if latest > state.next_segment_id:
                            service.store.enqueue_analysis(meeting_id, state.next_segment_id + 1,
                                                           latest, "incremental")
                        next_report = elapsed + int(config["analysis"]["report_interval_seconds"])
                    if elapsed >= next_decisions:
                        if latest:
                            service.store.enqueue_analysis(meeting_id, latest, latest, "consolidation")
                        next_decisions = elapsed + int(config["analysis"]["decisions_interval_seconds"])
                source = "legendas do Teams" if using_captions else "Whisper local"
                _write_worker_status(root, meeting_id, f"{remote_status} · {source}",
                                     service.store.totals(meeting_id)["segments"])
                if terminal:
                    break
                # Após pedir a saída, aguarda o Vexa confirmar os segmentos finais (teto de 90 s).
                if stopping_since is not None and time.monotonic() - stopping_since > STOP_GRACE_SECONDS:
                    break
                time.sleep(max(1.0, float(config["vexa"]["poll_interval_seconds"])))
            except VexaError as exc:
                failures += 1
                _write_worker_status(root, meeting_id, "Vexa indisponível", service.store.totals(meeting_id)["segments"])
                logger.warning("Falha temporária no worker Vexa (%s)", str(exc))
                if failures >= 3 and service.store.integration(meeting_id)["status"] == "stopping":
                    break
                time.sleep(poll_delay(failures))

        _write_worker_status(root, meeting_id, "consolidando", service.store.totals(meeting_id)["segments"])
        _schedule_final_analysis(service, meeting_id, codex_worker)
        if codex_worker and codex_worker.thread.is_alive():
            codex_worker.thread.join(timeout=float(config["analysis"]["request_timeout_seconds"]) + 5)
        if codex_worker:
            codex_worker.stop()
        service.store.set_status(meeting_id, "completed", ended=True)
        service.refresh(meeting_id)
        service.store.save_integration(meeting_id, "vexa", integration["external_id"],
                                       str(integration.get("platform") or "teams"),
                                       integration.get("native_id"), "completed",
                                       codex_authorized=bool(integration.get("codex_authorized")))
        _write_worker_status(root, meeting_id, "concluída", service.store.totals(meeting_id)["segments"])
        return 0
    except Exception as exc:
        logger.error("Worker Vexa encerrado por falha (%s)", type(exc).__name__)
        if service is not None:
            _write_worker_status(root, meeting_id, f"erro: {type(exc).__name__}", 0)
        return 1
    finally:
        if follower:
            follower.close()
        if codex_worker:
            codex_worker.stop()
        if service:
            service.close()
        lock.release()


def _schedule_final_analysis(service: MeetingService, meeting_id: str,
                             codex_worker: CodexQueueWorker | None) -> None:
    if not codex_worker or not codex_worker.thread.is_alive():
        return
    latest = service.store.latest_segment_id(meeting_id)
    state = service.store.load_analysis(meeting_id)
    if latest > state.next_segment_id:
        service.store.enqueue_analysis(meeting_id, state.next_segment_id + 1, latest, "final")


def _write_worker_status(root: Path, meeting_id: str, state: str, segments: int) -> None:
    atomic_write(root / "data" / "vexa-worker-status.json", json.dumps({
        "meeting_id": meeting_id, "state": state, "segments": segments,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }, ensure_ascii=False, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True)
    parser.add_argument("--meeting-id", required=True)
    args = parser.parse_args()
    logging.basicConfig(filename=Path(args.root) / "logs" / "vexa-worker.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    return worker_main(Path(args.root), args.meeting_id)


if __name__ == "__main__":
    raise SystemExit(main())
