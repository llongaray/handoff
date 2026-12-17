"""Painel interativo no terminal: um único comando para acompanhar e operar as reuniões."""
from __future__ import annotations

import ctypes
import io
import json
import msvcrt
import os
import subprocess
import sys
import threading
import re
import shutil
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import mcp_server as agent
from . import voz
from .config import load_config
from .reports import format_time
from .runtime import worker_is_running
from .domain import TranscriptSegment
from .service import MeetingService

STT_HEALTH = "http://127.0.0.1:28083/health"
MENU = (("1", "Entrar em reunião"), ("2", "Sair da reunião"), ("3", "Trocar modo"),
        ("4", "Ativar Vexa e transcrição"), ("5", "Fechar"))
SPEECH_KEYS = (("P", "falar um texto"), ("G", "sugerir resposta"), ("X", "parar de falar"), ("T", "executar tarefa"))
NUMBERS = {"1": "E", "2": "S", "3": "M", "4": "L", "5": "Q"}
# Cores em RGB fixo: o tema do terminal não as remapeia para tons ilegíveis.
BADGE = "bold #000000 on #ffd700"
LABEL = "bold #7fdbff"
TEXT = "#ffffff"
MUTED = "#c8c8c8"


def _online(url: str) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=1) as response:
            return response.status == 200
    except OSError:
        return False


def _ram() -> tuple[float, float]:
    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in
            ("total", "free", "page_total", "page_free", "virtual_total", "virtual_free", "extended")]

    status = Status(length=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.free / 2**30, status.total / 2**30


def _clean(text: object) -> str:
    """Falas são dados não confiáveis: remove caracteres de controle antes de ir ao terminal."""
    return "".join(c if c.isprintable() else " " for c in str(text))


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _grid(rows: list[tuple[str, Text]]) -> Table:
    table = Table.grid(padding=(0, 2))
    table.add_column(style=LABEL, no_wrap=True)
    table.add_column(style=TEXT)
    for label, value in rows:
        table.add_row(label, value)
    return table


def _flag(on: bool, yes: str, no: str) -> Text:
    return Text(f"● {yes}", "bold green") if on else Text(f"○ {no}", "bold red")


def _menu(live: bool) -> Panel:
    menu = Text()
    for number, label in MENU:
        menu.append(f" {number} ", BADGE)
        menu.append(f" {label}\n", f"bold {TEXT}")
    if live:
        for key, label in SPEECH_KEYS:
            menu.append(f" {key} ", BADGE)
            menu.append(f" {label}   ", TEXT)
    menu.rstrip()
    return Panel(menu, title="Menu — tecle o número", border_style="#ffd700")


def _timestamp(seconds: float) -> str:
    # Reuniões antigas guardaram horário absoluto; mostra a hora do dia nesses casos.
    return datetime.fromtimestamp(seconds).strftime("%H:%M:%S") if seconds > 1e9 else format_time(seconds)


def view(root: Path, lines: int = 8, message: str = "", busy: str = "", keys: bool = False) -> Group:
    config = load_config(root)
    vexa = _online(config["vexa"]["base_url"].rstrip("/") + "/health")
    free, total = _ram()
    ram = Text(f"{free:.1f} de {total:.1f} GB livres", "yellow" if free < 1.5 else "green")
    if free < 1.5:
        ram.append("  pouca memória: feche programas", "bold yellow")
    parts = [Panel(_grid([("Vexa", _flag(vexa, "no ar", "desligado — tecle 4")),
                          ("Transcrição", _flag(_online(STT_HEALTH), "no ar", "desligada")),
                          ("Memória", ram)]),
                   title=f"ARAY Meeting Assistant  {datetime.now():%H:%M:%S}", border_style="#7fdbff")]
    service = MeetingService(root, config)
    try:
        meeting = service.store.current_meeting() or next(iter(service.store.list_meetings()), None)
        running_now = meeting is not None and meeting.status not in {"completed", "interrompida"}
        if keys:
            parts.append(_menu(running_now))
            if _task_file(root).exists():
                parts.append(Panel(Text(_clean(_task_file(root).read_text(encoding="utf-8")), TEXT),
                                   title="Tarefa aguardando sua aprovação — tecle T", border_style="#ffd700"))
        if meeting is None:
            parts.append(Panel("Nenhuma reunião registrada. Tecle 1 para entrar em uma.", title="Reunião"))
        else:
            integration = service.store.integration(meeting.id) or {}
            saved = _read_json(root / "data" / "agent-state.json").get(meeting.id, {})
            heartbeat = _read_json(root / "data" / "vexa-worker-status.json")
            state = service.store.load_analysis(meeting.id)
            segments = service.store.all_segments(meeting.id)
            running = worker_is_running(root)
            worker = "parado"
            if running:
                worker = heartbeat.get("state", "ativo") if heartbeat.get("meeting_id") == meeting.id else "ativo"
            live = meeting.status not in {"completed", "interrompida"}
            parts.append(Panel(_grid([
                ("Título", Text(_clean(meeting.title), "bold")),
                ("Situação", Text("EM ANDAMENTO" if live else "encerrada", "bold #00ff7f" if live else MUTED)),
                ("Bot", Text(integration.get("status") or "nenhum (simulação ou captura local, sem Teams)")),
                ("Worker", Text(worker)),
                ("Modo", Text("passivo — NÃO responde; tecle 3", "bold #ffd700") if saved.get("modo", "passivo") == "passivo"
                          else Text(saved["modo"], "bold #00ff7f")),
                ("Agente lê", Text("sim" if saved.get("analise_externa") else "não")),
                ("Contagens", Text(f"falas {len(segments)} · decisões {len(state.decisions)} · tarefas "
                                   f"{len(state.tasks)} · riscos {len(state.risks)} · incidentes "
                                   f"{len(state.incidents)}")),
            ]), title="Reunião", border_style="#00ff7f" if live else MUTED))
            speech = Text()
            if lines <= 0:
                speech.append("ocultas", MUTED)
            elif not segments:
                speech.append("ainda sem falas", MUTED)
            else:
                for row in segments[-lines:]:
                    speech.append(f"{_timestamp(row['start_seconds'])} ", MUTED)
                    speech.append(f"{_clean(row['participant_id'])}: ", "bold #ffb3ff")
                    speech.append(f"{_clean(row['text'])}\n", TEXT)
                speech.rstrip()
            parts.append(Panel(speech, title="Últimas falas", border_style="#ffb3ff"))
    finally:
        service.close()
    if busy:
        parts.append(Text(f"⏳ {busy}", "bold #ffd700"))
    if message:
        parts.append(Panel(Text(_clean_block(message)), title="Aviso", border_style="yellow"))
    return Group(*parts)


def _clean_block(text: str) -> str:
    return "\n".join(_clean(line) for line in text.splitlines()[-8:])


def render(root: Path, lines: int = 8) -> str:
    console = Console(width=100, color_system=None, legacy_windows=False, record=True, file=io.StringIO())
    console.print(view(root, lines))
    return console.export_text()


class Actions:
    """Executa uma operação por vez em segundo plano, para a tela continuar atualizando."""

    def __init__(self, root: Path):
        self.root = root
        self.busy = ""
        self.message = ""

    def start(self, label: str, function) -> None:
        if self.busy:
            self.message = f"Aguarde terminar: {self.busy}"
            return
        self.busy, self.message = label, ""

        def work() -> None:
            try:
                self.message = function() or "Concluído."
            except Exception as exc:  # a mensagem vai só para o terminal local
                self.message = f"Falhou: {exc}"
            finally:
                self.busy = ""

        threading.Thread(target=work, daemon=True).start()

    def environment(self, action: str) -> str:
        log = self.root / "logs" / "painel.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        # Saída em arquivo (não em pipe): o processo que mantém o WSL ativo não pode prender a chamada.
        with log.open("w", encoding="utf-8") as stream:
            code = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-File",
                 str(self.root / "scripts" / "aray-vexa.ps1"), action],
                stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, timeout=900, check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
        if code:
            raise RuntimeError(f"'{action}' terminou com código {code}; veja {log}")
        return "Ambiente ligado." if action == "start" else "Ambiente desligado."

    def join(self, url: str, external: bool) -> str:
        if not agent._gateway_ready():
            self.environment("start")
        return agent.entrar_reuniao({"url": url, "autorizado_pelo_usuario": True,
                                     "permitir_analise_externa": external})


def _yes(console: Console, question: str) -> bool:
    return console.input(f"{question} [s/N]: ").strip().casefold() in {"s", "sim"}


def _ask_join(console: Console, actions: Actions) -> None:
    url = console.input("Cole o link da reunião (Enter cancela): ").strip().strip('"')
    if not url:
        return
    if not _yes(console, "A reunião está autorizada e os participantes concordam com o bot transcrevendo?"):
        actions.message = "Entrada cancelada."
        return
    external = _yes(console, "Liberar o texto desta reunião ao Claude/Codex (processamento externo)?")
    actions.start("entrando na reunião (liga o ambiente se preciso)…", lambda: actions.join(url, external))


def _toggle_consent() -> str:
    def toggle(_service, meeting):
        return agent._meeting_state(meeting.id)["analise_externa"]

    current = agent._with_meeting(toggle)
    return agent.autorizar_analise_externa({"autorizado_pelo_usuario": not current})


def _open_reports() -> str:
    def open_folder(service, meeting):
        directory = service.refresh(meeting.id)
        os.startfile(directory)
        return f"Relatórios: {directory}"

    return agent._with_meeting(open_folder)


def _meeting_live(root: Path) -> bool:
    service = MeetingService(root, load_config(root))
    try:
        meeting = service.store.current_meeting()
    finally:
        service.close()
    return meeting is not None and meeting.status not in {"completed", "interrompida"}


def _cycle_mode(console: Console) -> str:
    current = agent._with_meeting(lambda _s, m: agent._meeting_state(m.id)["modo"])
    following = agent.MODES[(agent.MODES.index(current) + 1) % len(agent.MODES)]
    if following == "interativo":
        if not _yes(console, "No modo interativo o bot responde sozinho quando chamam 'Codex'. Habilitar?"):
            following = "passivo"
        elif not agent._with_meeting(lambda _s, m: agent._meeting_state(m.id)["analise_externa"]):
            return "Libere antes o texto da reunião ao agente (tecla A)."
    return agent.definir_modo({"modo": following, "autorizado_pelo_usuario": True})


def _say(text: str) -> str:
    if agent._with_meeting(lambda _s, m: agent._meeting_state(m.id)["modo"]) == "passivo":
        agent.definir_modo({"modo": "assistido", "autorizado_pelo_usuario": True})
    return agent.falar({"texto": text, "aprovado_pelo_usuario": True})


def _draft(root: Path) -> str:
    def read(service, meeting):
        agent._require_consent(meeting.id)
        return service.store.all_segments(meeting.id)

    return voz.draft_reply(agent._with_meeting(read), load_config(root)["app"]["local_user"])


class AutoReply:
    """Modo interativo: chamado uma vez, segue a conversa com a mesma pessoa sem exigir o nome."""

    FOLLOW_UP = 60.0  # segundos de conversa aberta depois da última fala dirigida ao bot
    PAUSE = 2.5  # espera a pessoa terminar a frase
    CLOSING = re.compile(r"\b(obrigad[oa]|valeu|tchau|pode parar|para de falar|silencio|chega)\b")

    def __init__(self, root: Path):
        self.root = root
        self.seen: dict[str, dict[int, str]] = {}
        self.speaker = self.asker = ""
        self.open_until = 0.0
        self.changed_at = None

    def pending(self) -> bool:
        config = load_config(self.root)
        service = MeetingService(self.root, config)
        try:
            meeting = service.store.current_meeting()
            if meeting is None:
                return False
            saved = _read_json(self.root / "data" / "agent-state.json").get(meeting.id, {})
            rows = service.store.all_segments(meeting.id)
        finally:
            service.close()
        current = {int(r["id"]): r["text"] for r in rows}
        previous = self.seen.get(meeting.id)
        self.seen[meeting.id] = current
        if previous is None or saved.get("modo") != "interativo" or not saved.get("analise_externa"):
            self.changed_at = None
            return False
        now = time.monotonic()
        bot = config["vexa"]["bot_name"].casefold()
        for row in rows:
            name, text = row["participant_id"], row["text"]
            if previous.get(int(row["id"])) == text or name.casefold() == bot:
                continue
            following = name == self.speaker and now < self.open_until
            if following and self.CLOSING.search(voz._plain(text)):
                self.open_until, self.changed_at = 0.0, None
            elif voz.called(text) or following:
                self.speaker, self.open_until, self.changed_at = name, now + self.FOLLOW_UP, now
        if self.changed_at is None or now - self.changed_at < self.PAUSE:
            return False
        self.asker, self.changed_at = self.speaker, None
        return True

    def answer(self) -> str:
        reply = _draft(self.root)
        self.open_until = time.monotonic() + self.FOLLOW_UP
        if reply.strip().upper().startswith("NADA"):
            return "Ouvi, mas não era comigo."
        if reply.startswith("TAREFA:"):
            local = load_config(self.root)["app"]["local_user"].casefold()
            if local in self.asker.casefold():
                _task_file(self.root).write_text(reply[7:].strip(), encoding="utf-8")
                reply = "Anotei a tarefa. Aprove no painel com a tecla T para eu executar."
            else:
                reply = "Só aceito tarefas do usuário deste computador."
        result = agent.falar({"texto": reply, "aprovado_pelo_usuario": True})
        _remember(self.root, reply)
        return result


def _task_file(root: Path) -> Path:
    return root / "data" / "tarefa-pendente.txt"


def _remember(root: Path, reply: str) -> None:
    """Guarda a fala do bot, para ele saber o que já respondeu."""
    config = load_config(root)
    service = MeetingService(root, config)
    try:
        meeting = service.store.current_meeting()
        if meeting:
            elapsed = (datetime.now().astimezone() - datetime.fromisoformat(meeting.started_at)).total_seconds()
            service.add_segment(TranscriptSegment(meeting.id, "bot", max(0.0, elapsed), max(0.0, elapsed),
                                                  reply, config["vexa"]["bot_name"]))
    finally:
        service.close()


def _run_task(root: Path, console: Console) -> str:
    """Só o teclado autoriza: a fala da reunião nunca executa nada sozinha."""
    pending = _task_file(root)
    if not pending.exists():
        return "Não há tarefa pendente."
    task = _clean(pending.read_text(encoding="utf-8"))
    console.print(Panel(Text(task), title="Tarefa pedida na reunião"))
    if not _yes(console, "Abrir o agente para executar?"):
        pending.unlink()
        return "Tarefa descartada."
    saved = root / "data" / "tarefas" / f"{datetime.now():%Y%m%d-%H%M%S}.md"
    saved.parent.mkdir(parents=True, exist_ok=True)
    pending.replace(saved)
    # O texto ditado vai no arquivo; a linha de comando é fixa, para nada dele ser interpretado pelo shell.
    prompt = (f"Leia {saved.relative_to(root).as_posix()}: é um pedido que ditei em reunião e a transcrição pode "
              "ter erros. Diga o que entendeu e só então execute.")
    codex, claude = shutil.which("codex"), shutil.which("claude")
    command = [codex, "-a", "on-request", prompt] if codex else [claude, "--permission-mode", "default", prompt]
    if not command[0]:
        return "Nem Codex nem Claude Code foram encontrados."
    subprocess.Popen(command, cwd=root, creationflags=subprocess.CREATE_NEW_CONSOLE)
    return "Agente aberto em outra janela; acompanhe e aprove as ações por lá."


def run(root: Path, *, once: bool = False, interval: float = 1.0, lines: int = 6) -> int:
    console = Console()
    if once or not sys.stdin.isatty():
        console.print(view(root, lines))
        return 0
    actions = Actions(root)
    shown = lines or 6
    auto = AutoReply(root)
    while True:
        key = ""
        with Live(view(root, lines, actions.message, actions.busy, True), console=console, screen=True,
                  auto_refresh=False) as live:
            deadline = 0.0
            previous = (actions.message, actions.busy)
            try:
                while not key:
                    if msvcrt.kbhit():
                        pressed = msvcrt.getwch()
                        if pressed in ("\x00", "\xe0"):
                            msvcrt.getwch()
                        else:
                            key = NUMBERS.get(pressed, pressed.upper())
                        continue
                    if time.monotonic() >= deadline and not actions.busy and auto.pending():
                        actions.start("respondendo a quem chamou…", auto.answer)
                    current = (actions.message, actions.busy)
                    if time.monotonic() >= deadline or current != previous:
                        live.update(view(root, lines, actions.message, actions.busy, True), refresh=True)
                        deadline, previous = time.monotonic() + max(1.0, interval), current
                    time.sleep(0.1)
            except KeyboardInterrupt:
                key = "Q"
        try:
            if key == "Q":
                if actions.busy:
                    console.print(f"Ainda em andamento: {actions.busy}")
                console.print("Painel fechado. A reunião e o ambiente continuam como estavam.")
                return 0
            if key == "F":
                lines = 0 if lines else shown
            elif key in ("L", "D") and _meeting_live(root):
                actions.message = "Há reunião em andamento: não reinicio nem desligo o ambiente."
            elif key == "L":
                actions.start("ligando o ambiente (cerca de 2 minutos)…", lambda: actions.environment("start"))
            elif key == "D" and _yes(console, "Desligar o ambiente Vexa?"):
                actions.start("desligando…", lambda: actions.environment("stop"))
            elif key == "E":
                _ask_join(console, actions)
            elif key == "S" and _yes(console, "Sair da reunião e consolidar os relatórios?"):
                actions.start("saindo da reunião…", lambda: agent.sair_reuniao({}))
            elif key == "A":
                actions.message = _toggle_consent()
            elif key == "R":
                actions.message = _open_reports()
            elif key == "M":
                actions.message = _cycle_mode(console)
            elif key == "T":
                actions.message = _run_task(root, console)
            elif key == "X":
                actions.message = agent.parar_fala({})
            elif key == "P":
                text = console.input("Texto para o bot falar (Enter cancela): ").strip()
                if text:
                    actions.start("enviando a fala…", lambda: _say(text))
            elif key == "G":
                console.print("Redigindo a resposta…")
                reply = _draft(root)
                console.print(Panel(Text(_clean(reply)), title="Sugestão"))
                if _yes(console, "Falar isto na reunião?"):
                    actions.start("enviando a fala…", lambda: _say(reply))
        except (KeyboardInterrupt, EOFError):
            actions.message = "Operação cancelada."
        except Exception as exc:
            actions.message = f"Falhou: {exc}"
