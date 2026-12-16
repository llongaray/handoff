from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Any


@dataclass(slots=True)
class AudioChunk:
    channel: str
    samples: Any
    start_seconds: float
    end_seconds: float


@dataclass(slots=True)
class CaptureStatus:
    teams: str = "parado"
    microphone: str = "parado"
    last_error: str | None = None
    dropped_chunks: int = 0


def _require_capture_package() -> Any:
    try:
        import capture_system_or_process_audio as cspa
    except ImportError as exc:
        raise RuntimeError("Dependência de captura ausente; execute scripts/install.ps1") from exc
    return cspa


def enumerate_devices() -> dict[str, list[dict[str, Any]]]:
    """Enumera metadados de áudio sem abrir nenhum stream de captura."""
    cspa = _require_capture_package()
    catalog = cspa.discover(active_only=False, include_non_audio=False, include_inputs=True)
    result: dict[str, list[dict[str, Any]]] = {"applications": [], "outputs": [], "inputs": []}
    for target in catalog.applications:
        result["applications"].append({
            "name": target.name, "pid": target.pid, "active_audio": target.active_audio,
            "logical_id": target.logical_id,
        })
    for target in catalog.output_devices:
        result["outputs"].append({"name": target.name, "id": target.device_id, "active": target.active_audio})
    for target in catalog.input_devices:
        result["inputs"].append({"name": target.name, "id": target.device_id, "active": target.active_audio})
    return result


def _teams_root_pids(process_name: str) -> list[int]:
    """Resolve raízes de processos do Teams via metadados do Windows (sem ler áudio)."""
    if os.name != "nt":
        return []
    names = {process_name.casefold(), process_name.casefold() + ".exe"}
    if process_name.casefold() in {"teams", "ms-teams", "msteams"}:
        names.update({"teams.exe", "ms-teams.exe"})
    command = (
        "$items=Get-CimInstance Win32_Process | Where-Object { $_.Name -in @('ms-teams.exe','Teams.exe') }; "
        "$items | Select-Object ProcessId,ParentProcessId,Name | ConvertTo-Json -Compress"
    )
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, timeout=8, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        raw = json.loads(completed.stdout or "[]")
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return []
    rows = raw if isinstance(raw, list) else [raw] if raw else []
    matches = [r for r in rows if str(r.get("Name", "")).casefold() in names]
    pids = {int(r["ProcessId"]) for r in matches}
    parents = {int(r["ProcessId"]): int(r["ParentProcessId"]) for r in matches}
    roots = [pid for pid in pids if parents.get(pid) not in pids]
    return sorted(roots)


def build_capture_targets(config: dict[str, Any]) -> tuple[list[Any], Any, str]:
    """Retorna Teams (isolado por árvore), microfone e modo; nenhum stream é iniciado."""
    cspa = _require_capture_package()
    capture_cfg = config["capture"]
    roots = _teams_root_pids(str(capture_cfg.get("process_name", "ms-teams")))
    if not roots:
        catalog = cspa.discover(active_only=False, include_non_audio=False)
        names = {"teams.exe", "ms-teams.exe", "teams", "ms-teams"}
        roots = sorted({int(t.pid) for t in catalog.applications if str(t.name).casefold() in names and t.pid})
    if roots:
        teams_targets = [cspa.process(pid, scope="tree") for pid in roots]
        mode = "process-loopback:" + ",".join(str(pid) for pid in roots)
    elif capture_cfg.get("loopback_fallback", False):
        teams_targets = [cspa.default_output()]
        mode = "system-loopback (pode incluir outros sons do sistema)"
    else:
        raise RuntimeError(
            "Não foi possível localizar o processo do Teams. Confirme que o aplicativo está aberto; "
            "o fallback de loopback geral está desativado."
        )
    mic_id = str(capture_cfg.get("microphone_id", "default"))
    microphone = cspa.microphone() if mic_id == "default" else cspa.input_device(mic_id)
    return teams_targets, microphone, mode


class WasapiCapture:
    """Captura process loopback e microfone em fluxos independentes e voláteis."""

    def __init__(self, config: dict[str, Any], *, pending: queue.Queue[AudioChunk] | None = None,
                 max_pending_chunks: int = 20):
        self.config = config
        self.cspa = _require_capture_package()
        self.rate = int(config["capture"]["sample_rate"])
        self.chunk_seconds = int(config["capture"]["chunk_seconds"])
        self.rms_threshold = float(config["capture"]["silence_rms_threshold"])
        self.pending: queue.Queue[AudioChunk] = pending or queue.Queue(maxsize=max_pending_chunks)
        self.stop_event = threading.Event()
        self.threads: list[threading.Thread] = []
        self.started_at = 0.0
        self.status = CaptureStatus()
        self._status_lock = threading.Lock()

    def start(self) -> None:
        if os.name != "nt":
            raise RuntimeError("A captura WASAPI está disponível apenas no Windows")
        import numpy  # dependency is part of the local ASR environment

        del numpy
        teams_targets, microphone, self.mode = build_capture_targets(self.config)
        self.started_at = time.monotonic()
        self._spawn("teams", teams_targets, "PARTICIPANTE 01")
        self._spawn("microphone", [microphone], "USUÁRIO LOCAL")

    def _spawn(self, channel: str, targets: list[Any], participant: str) -> None:
        thread = threading.Thread(
            target=self._read_source, args=(channel, targets, participant),
            name=f"aray-capture-{channel}", daemon=True,
        )
        self.threads.append(thread)
        thread.start()

    def _read_source(self, channel: str, targets: list[Any], participant: str) -> None:
        import numpy as np

        converter = self.cspa.OutputConverter(
            rate=self.rate, channels=1, sample_format=self.cspa.SampleType.F32,
        )
        frames_per_read = max(800, self.rate // 5)
        reconnect_delay = 1.0
        while not self.stop_event.is_set():
            start_time = time.monotonic()
            try:
                with self.cspa.capture(
                    targets, output_converter=converter, silence_on_idle=True,
                    request_permissions=False,
                ) as stream:
                    with self._status_lock:
                        setattr(self.status, channel, "ativo")
                        self.status.last_error = None
                    samples: list[Any] = []
                    count = 0
                    chunk_start = time.monotonic() - self.started_at
                    target_samples = self.rate * self.chunk_seconds
                    while not self.stop_event.is_set():
                        try:
                            outcome = stream.read(
                                frames=frames_per_read,
                                timeout_ms=int(self.config["capture"]["read_timeout_ms"]),
                            )
                        except TimeoutError:
                            continue
                        blocks = getattr(outcome, "blocks", ())
                        for block in blocks:
                            view = np.asarray(block.to_numpy(copy=True), dtype=np.float32).reshape(-1)
                            if not view.size:
                                continue
                            # Clipping seguro e buffer em memória; o app nunca grava áudio por padrão.
                            view = np.nan_to_num(view, copy=False, nan=0.0, posinf=1.0, neginf=-1.0)
                            np.clip(view, -1.0, 1.0, out=view)
                            samples.append(view)
                            count += int(view.size)
                            while count >= target_samples:
                                joined = np.concatenate(samples)
                                chunk = joined[:target_samples]
                                remainder = joined[target_samples:]
                                samples = [remainder] if remainder.size else []
                                count = int(remainder.size)
                                end = chunk_start + self.chunk_seconds
                                self._queue_if_speech(channel, chunk, chunk_start, end, participant, np)
                                chunk_start = end
                        if self.stop_event.is_set() and count >= self.rate * 3:
                            remaining = np.concatenate(samples)
                            end = chunk_start + len(remaining) / self.rate
                            self._queue_if_speech(channel, remaining, chunk_start, end, participant, np)
            except Exception as exc:  # reabre em desconexões; detalhes brutos não vão para logs
                with self._status_lock:
                    setattr(self.status, channel, "reconectando")
                    self.status.last_error = type(exc).__name__
                if self.stop_event.wait(reconnect_delay):
                    break
                reconnect_delay = min(reconnect_delay * 2, 8.0)
            else:
                reconnect_delay = 1.0
            finally:
                with self._status_lock:
                    if self.stop_event.is_set():
                        setattr(self.status, channel, "encerrado")
            if self.stop_event.is_set():
                break

    def _queue_if_speech(self, channel: str, samples: Any, start: float, end: float,
                         participant: str, np: Any) -> None:
        if not samples.size:
            return
        rms = float(np.sqrt(np.mean(np.square(samples), dtype=np.float64)))
        if rms < self.rms_threshold:
            return
        chunk = AudioChunk(channel, samples, start, end)
        try:
            self.pending.put_nowait(chunk)
        except queue.Full:
            try:
                self.pending.get_nowait()
                self.pending.task_done()
            except queue.Empty:
                pass
            self.status.dropped_chunks += 1
            self.pending.put_nowait(chunk)

    def stop(self, timeout: float = 5.0) -> None:
        self.stop_event.set()
        for thread in self.threads:
            thread.join(timeout=timeout)
        with self._status_lock:
            self.status.teams = "encerrado"
            self.status.microphone = "encerrado"
