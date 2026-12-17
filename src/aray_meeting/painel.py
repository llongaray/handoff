"""Painel de acompanhamento no terminal. Somente leitura; não aciona o WSL nem o Vexa."""
from __future__ import annotations

import ctypes
import json
import os
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from .config import load_config
from .reports import format_time
from .runtime import worker_is_running
from .service import MeetingService

STT_HEALTH = "http://127.0.0.1:28083/health"


def _online(url: str) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=2) as response:
            return response.status == 200
    except OSError:
        return False


def _free_ram() -> str:
    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in
            ("total", "free", "page_total", "page_free", "virtual_total", "virtual_free", "extended")]

    status = Status(length=ctypes.sizeof(Status))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return "n/d"
    free = status.free / 2**30
    return f"{free:.1f} de {status.total / 2**30:.1f} GB" + ("  << POUCA MEMÓRIA" if free < 1.5 else "")


def _clean(text: str) -> str:
    """Falas são dados não confiáveis: remove caracteres de controle antes de ir ao terminal."""
    return "".join(c if c.isprintable() else " " for c in str(text))


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def render(root: Path, lines: int = 8) -> str:
    config = load_config(root)
    gateway = config["vexa"]["base_url"].rstrip("/") + "/health"
    vexa_online = _online(gateway)
    out = [f"ARAY Meeting Assistant — painel  {datetime.now():%H:%M:%S}", "",
           f"Vexa:          {'no ar' if vexa_online else 'DESLIGADO (ligue com: .\\scripts\\aray-vexa.ps1 start)'}",
           f"Transcrição:   {'no ar' if _online(STT_HEALTH) else 'DESLIGADA'}",
           f"RAM livre:     {_free_ram()}", ""]
    service = MeetingService(root, config)
    try:
        meeting = service.store.current_meeting() or next(iter(service.store.list_meetings()), None)
        if meeting is None:
            return "\n".join(out + ["Nenhuma reunião registrada."])
        integration = service.store.integration(meeting.id) or {}
        agent = _read_json(root / "data" / "agent-state.json").get(meeting.id, {})
        heartbeat = _read_json(root / "data" / "vexa-worker-status.json")
        state = service.store.load_analysis(meeting.id)
        segments = service.store.all_segments(meeting.id)
        worker = "parado"
        if worker_is_running(root):
            worker = heartbeat.get("state", "ativo") if heartbeat.get("meeting_id") == meeting.id else "ativo"
        out += [f"Reunião:       {_clean(meeting.title)}  [{meeting.status}]",
                f"Bot:           {integration.get('status') or 'nenhum: esta é uma simulação ou captura local, sem Teams'}",
                f"Worker:        {worker}",
                f"Modo:          {agent.get('modo', 'passivo')}",
                f"Agente lê:     {'sim' if agent.get('analise_externa') else 'não'}",
                f"Falas:         {len(segments)}",
                f"Decisões: {len(state.decisions)} | Tarefas: {len(state.tasks)} | "
                f"Riscos: {len(state.risks)} | Incidentes: {len(state.incidents)}",
                f"Relatórios:    {root / meeting.output_dir}", "", "Últimas falas:"]
        out += [f"  {format_time(row['start_seconds'])} {_clean(row['participant_id'])}: {_clean(row['text'])}"
                for row in segments[-lines:]] if lines > 0 and segments else ["  (nada a mostrar)"]
    finally:
        service.close()
    return "\n".join(out)


def run(root: Path, *, once: bool = False, interval: float = 5.0, lines: int = 8) -> int:
    if once:
        print(render(root, lines))
        return 0
    os.system("")  # habilita sequências ANSI no console do Windows
    try:
        while True:
            screen = render(root, lines)
            print(f"\033[2J\033[3J\033[H{screen}\n\nCtrl+C fecha só o painel.", flush=True)
            time.sleep(max(2.0, interval))
    except KeyboardInterrupt:
        return 0
