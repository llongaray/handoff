from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from .transcription import FasterWhisperTranscriber


def _working_set_bytes() -> int | None:
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    process = kernel32.GetCurrentProcess()
    if psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb):
        return int(counters.WorkingSetSize)
    return None


def run_benchmark(config: dict[str, Any], project_root: Any, seconds: int = 20,
                  *, synthetic_ptbr_speech: bool = False) -> dict[str, Any]:
    """Benchmark local; opcionalmente usa fala sintética SAPI pt-BR gerada em pasta temporária."""
    if seconds < 5 or seconds > 30:
        raise ValueError("A duração do benchmark deve ficar entre 5 e 30 segundos")
    sampler_stop = threading.Event()
    peak_memory = [_working_set_bytes() or 0]
    def sample_memory() -> None:
        while not sampler_stop.wait(0.15):
            memory = _working_set_bytes()
            if memory is not None:
                peak_memory[0] = max(peak_memory[0], memory)
    sampler = threading.Thread(target=sample_memory, daemon=True)
    sampler.start()
    asr = FasterWhisperTranscriber(config, project_root)
    audio_temp = tempfile.TemporaryDirectory(prefix="aray-benchmark-") if synthetic_ptbr_speech else None
    try:
        if synthetic_ptbr_speech:
            assert audio_temp is not None
            wav_path = Path(audio_temp.name) / "fala-ptbr.wav"
            script = Path(project_root) / "scripts" / "generate-ptbr-fixture.ps1"
            completed = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(script),
                 "-OutputPath", str(wav_path)], capture_output=True, text=True, timeout=60, check=False,
            )
            if completed.returncode != 0 or not wav_path.is_file():
                raise RuntimeError("Não foi possível gerar a fala sintética pt-BR local")
            from faster_whisper.audio import decode_audio
            waveform = decode_audio(str(wav_path), sampling_rate=16000)
            waveform = waveform[:seconds * 16000]
            source_note = "Fala sintética Windows SAPI pt-BR, processada localmente e removida ao final."
        else:
            rng = np.random.default_rng(20261216)
            # Ruído tonal determinístico, sem fala; mede apenas o caminho de inferência sem VAD.
            t = np.arange(seconds * 16000, dtype=np.float32) / 16000
            waveform = (0.015 * np.sin(2 * np.pi * (170 + 35 * np.sin(2 * np.pi * 0.25 * t)) * t)
                        + 0.003 * rng.standard_normal(t.size)).astype(np.float32)
            source_note = "Sinal sintético sem fala; este benchmark não mede WER nem precisão linguística."
        audio_seconds = len(waveform) / 16000
        asr.load()
        inference_wall_start = time.perf_counter()
        inference_cpu_start = time.process_time()
        recognized, _, inference_seconds = asr.transcribe(waveform, vad_filter=not synthetic_ptbr_speech)
        inference_wall_seconds = time.perf_counter() - inference_wall_start
        cpu_seconds = time.process_time() - inference_cpu_start
        return {
            "model": config["transcription"]["model"],
            "compute_type": config["transcription"]["compute_type"],
            "cpu_threads": config["transcription"]["cpu_threads"],
            "synthetic_audio_seconds": round(audio_seconds, 2),
            "load_seconds": asr.load_seconds,
            "inference_seconds": inference_seconds,
            "real_time_factor": inference_seconds / max(audio_seconds, 0.001),
            "process_cpu_percent_of_total": cpu_seconds / max(inference_wall_seconds, 0.001) * 100 / max(1, os.cpu_count() or 1),
            "peak_working_set_mb": peak_memory[0] / (1024 * 1024) if peak_memory[0] else None,
            "system_logical_processors": max(1, os.cpu_count() or 1),
            "transcript_from_synthetic_voice": " ".join(item.text for item in recognized)[:2000] if synthetic_ptbr_speech else None,
            "accuracy_measured": False,
            "note": source_note,
        }
    finally:
        sampler_stop.set()
        sampler.join(timeout=1)
        final_memory = _working_set_bytes()
        peak_memory[0] = max(peak_memory[0], final_memory or 0)
        if audio_temp:
            audio_temp.cleanup()
