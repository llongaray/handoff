from __future__ import annotations

import argparse
import json
import os
import platform
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from .analysis import _codex_environment, codex_command_prefix
from .benchmark import run_benchmark
from .capture import _teams_root_pids, enumerate_devices
from .config import load_config
from .domain import AnalysisState, TranscriptSegment
from .reports import ReportWriter, safe_slug
from .runtime import MeetingRuntime, worker_is_running
from .service import MeetingService
from .vexa import VexaClient, VexaError
from .vexa_worker import spawn_worker


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="meeting", description="ARAY Meeting Assistant — captura local autorizada")
    sub = parser.add_subparsers(dest="command")
    start = sub.add_parser("start", help="Iniciar captura após confirmação explícita")
    start.add_argument("--name", help="Nome da reunião")
    join = sub.add_parser("vexa-start", help="Enviar bot Vexa visível a uma reunião Teams autorizada")
    join.add_argument("--url", required=True, help="URL HTTPS da reunião Teams")
    join.add_argument("--name", help="Nome visível do bot (padrão: Codex - Assistente IA)")
    join.add_argument("--title", help="Título local para os relatórios da reunião")
    join.add_argument("--confirmo-autorizacao", dest="authorized", action="store_true",
                      help="Declara que o usuário confirmou a autorização desta reunião e do bot")
    sub.add_parser("vexa-status", help="Mostrar estado do bot e da transcrição Vexa")
    sub.add_parser("vexa-stop", help="Solicitar que o bot Vexa saia e consolide os relatórios")
    panel = sub.add_parser("painel", help="Acompanhar ambiente, reunião e falas em tempo real")
    panel.add_argument("--uma-vez", action="store_true", help="Mostrar uma vez e sair")
    panel.add_argument("--intervalo", type=float, default=3.0, help="Segundos entre atualizações (mínimo 2)")
    panel.add_argument("--linhas", type=int, default=6, help="Quantas falas mostrar; 0 oculta o conteúdo")
    for name in ("pause", "resume", "stop", "status", "devices", "config", "report", "tasks", "doctor", "history", "simulate", "benchmark"):
        command = sub.add_parser(name, help=_help(name))
        if name == "benchmark":
            command.add_argument("--seconds", type=int, default=20)
            command.add_argument("--synthetic-ptbr", action="store_true", help="Usar voz SAPI sintética local em português")
    return parser


def _help(name: str) -> str:
    return {
        "pause": "Pausar a captura", "resume": "Retomar a captura", "stop": "Encerrar e consolidar a reunião",
        "status": "Mostrar estado da captura e transcrição", "devices": "Listar dispositivos e processos de áudio",
        "config": "Mostrar configurações locais relevantes", "report": "Mostrar o diretório de relatórios",
        "tasks": "Mostrar tarefas atribuídas ao usuário local", "doctor": "Verificar ambiente e dependências",
        "history": "Listar reuniões locais", "simulate": "Gerar reunião técnica sintética, sem captura",
        "benchmark": "Medir Faster-Whisper local com áudio sintético sem fala",
    }[name]


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    if not arguments:
        return _interactive(parser)
    args = parser.parse_args(arguments)
    if not args.command:
        parser.print_help()
        return 0
    try:
        return _dispatch(args)
    except (RuntimeError, ValueError, PermissionError, OSError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2


def _interactive(parser: argparse.ArgumentParser) -> int:
    print("ARAY Meeting Assistant — CLI local. Digite 'sair' para encerrar.")
    while True:
        try:
            line = input("meeting> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if line.casefold() in {"sair", "exit", "quit"}:
            return 0
        if line.startswith("meeting "):
            line = line[len("meeting "):]
        if not line:
            continue
        try:
            args = parser.parse_args(shlex.split(line, posix=(os.name != "nt")))
            if args.command:
                code = _dispatch(args)
                if code:
                    print(f"Comando terminou com código {code}.")
        except SystemExit:
            continue
        except (RuntimeError, ValueError, PermissionError, OSError) as exc:
            print(f"Erro: {exc}")


def _ask(prompt: str) -> str:
    """Pergunta interativa; sem terminal (agente ou pipe) a resposta é sempre negativa."""
    try:
        return input(prompt).strip().casefold()
    except EOFError:
        print()
        return ""


def _new_service() -> tuple[MeetingService, dict[str, Any]]:
    config = load_config(PROJECT_ROOT)
    return MeetingService(PROJECT_ROOT, config), config


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "painel":
        from . import painel

        return painel.run(PROJECT_ROOT, once=args.uma_vez, interval=args.intervalo, lines=args.linhas)
    if args.command == "devices":
        return _devices()
    if args.command == "doctor":
        return _doctor()
    if args.command == "simulate":
        return _simulate()
    if args.command == "benchmark":
        return _benchmark(args.seconds, args.synthetic_ptbr)
    service, config = _new_service()
    try:
        command = args.command
        if command == "config":
            return _config(config)
        if command == "history":
            for item in service.store.list_meetings():
                print(f"{item.started_at} | {item.status:<12} | {item.title} | {item.output_dir}")
            return 0
        if command == "status":
            return _status(service, config)
        if command in {"pause", "resume", "stop"}:
            meeting = service.store.current_meeting()
            if not meeting:
                print("Não há reunião ativa ou pausada.")
                return 1
            if not worker_is_running(PROJECT_ROOT):
                print("O worker não está ativo; a reunião persistida será marcada como interrompida no próximo start.")
                return 1
            service.store.request_control(meeting.id, command)
            print(f"Solicitação de {command} enviada para {meeting.title}.")
            return 0
        if command == "report":
            meeting = service.store.current_meeting() or next(iter(service.store.list_meetings()), None)
            if meeting is None:
                print("Ainda não há relatórios.")
                return 1
            directory = service.refresh(meeting.id)
            print(directory)
            for item in sorted(directory.glob("*.md")):
                print(f"- {item.name}")
            return 0
        if command == "tasks":
            meeting = service.store.current_meeting() or next(iter(service.store.list_meetings()), None)
            if meeting is None:
                print("Ainda não há reuniões.")
                return 1
            local_user = config["app"]["local_user"]
            tasks = [t for t in service.store.load_analysis(meeting.id).tasks if ReportWriter._is_local_task(t, local_user)]
            print(json.dumps(tasks, ensure_ascii=False, indent=2) if tasks else "Nenhuma tarefa local confirmada.")
            return 0
        if command == "start":
            title = (args.name or input("Nome da reunião: ")).strip()
            if not title:
                print("O nome da reunião é obrigatório.")
                return 2
            print("A captura só pode começar em reunião autorizada. O modo process-loopback captura o áudio do Teams; o microfone é um canal separado.")
            answer = input("Você confirma que esta reunião está autorizada para captura? [s/N]: ").strip().casefold()
            if answer not in {"s", "sim", "y", "yes"}:
                print("Captura não iniciada.")
                return 1
            runtime = MeetingRuntime(PROJECT_ROOT, service, config)
            return runtime.run(title)
        if command == "vexa-start":
            current = service.store.current_meeting()
            if current:
                existing = service.store.integration(current.id)
                if existing and existing.get("provider") == "vexa" and not worker_is_running(PROJECT_ROOT):
                    pid = spawn_worker(PROJECT_ROOT, current.id)
                    print(f"Worker Vexa recuperado (PID {pid}); nenhum novo bot foi solicitado.")
                    return 0
                raise RuntimeError("Já existe uma reunião ativa ou pausada neste projeto")
            print("O bot aparecerá no Teams com nome visível e aguardará a admissão no lobby. O áudio não será gravado; a transcrição será processada no Vexa self-hosted local.")
            answer = "s" if args.authorized else _ask(
                "Você confirma que a reunião está autorizada e que o organizador permite o bot? [s/N]: ")
            if answer not in {"s", "sim", "y", "yes"}:
                print("Bot não enviado.")
                return 1
            bot_name = args.name or config["vexa"]["bot_name"]
            if not bot_name.strip():
                raise ValueError("O nome visível do bot não pode ficar vazio")
            client = VexaClient(config["vexa"]["base_url"], timeout=float(config["vexa"]["timeout_seconds"]))
            codex_authorized = False
            if config["analysis"]["codex_enabled"] and config["analysis"]["external_processing_authorized"]:
                answer = _ask("Autoriza enviar o texto desta reunião ao Codex, com possível processamento externo? [s/N]: ")
                codex_authorized = answer in {"s", "sim", "y", "yes"}
            response = client.start_bot(args.url, bot_name.strip(), str(config["vexa"].get("language", "pt")))
            external_id = str(response["meeting_id"])
            title = (args.title or response.get("title") or "Reunião Microsoft Teams").strip()
            meeting = service.start_meeting(title, "vexa", authorization="confirmed")
            native_id = response.get("native_meeting_id")
            service.store.save_integration(meeting.id, "vexa", external_id, "teams",
                                           str(native_id) if native_id else None, "requested",
                                           codex_authorized=codex_authorized)
            try:
                pid = spawn_worker(PROJECT_ROOT, meeting.id)
            except OSError as exc:
                service.store.set_status(meeting.id, "interrompida", ended=True)
                try:
                    details = client.meeting(external_id)
                    if details.get("native_meeting_id"):
                        client.stop_bot(str(details.get("platform") or "teams"), str(details["native_meeting_id"]))
                except VexaError:
                    print("Não foi possível confirmar a saída do bot Vexa; verifique meeting vexa-status e remova-o pelo Vexa.")
                raise RuntimeError("Não foi possível iniciar o worker de transcrição Vexa") from None
            print(f"Solicitação enviada. Nome do participante: {bot_name.strip()}")
            print("O bot respeitará o lobby; o organizador precisa admiti-lo. Status: meeting vexa-status")
            print(f"Worker independente: PID {pid}\nRelatórios: {PROJECT_ROOT / meeting.output_dir}")
            print("O envio do texto ao Codex permanece desabilitado até ambas as opções de autorização estarem habilitadas.")
            return 0
        if command == "vexa-status":
            meeting = service.store.current_meeting() or next(
                (item for item in service.store.list_meetings() if service.store.integration(item.id)), None
            )
            if not meeting:
                print("Nenhuma reunião Vexa registrada.")
                return 0
            integration = service.store.integration(meeting.id)
            if not integration:
                print(f"Reunião ativa por {meeting.capture_mode}, sem Vexa.")
                return 1
            worker_path = PROJECT_ROOT / "data" / "vexa-worker-status.json"
            try:
                snapshot = json.loads(worker_path.read_text(encoding="utf-8"))
                worker_state = snapshot["state"] if snapshot.get("meeting_id") == meeting.id else "sem heartbeat"
            except (OSError, ValueError, KeyError):
                worker_state = "sem heartbeat"
            print(f"Reunião: {meeting.title}\nBot: {integration['status']}\nWorker: {worker_state}")
            print(f"Segmentos: {service.store.totals(meeting.id)['segments']}\nRelatórios: {PROJECT_ROOT / meeting.output_dir}")
            if meeting.status not in {"completed", "interrompida"}:
                status = VexaClient(config["vexa"]["base_url"], timeout=float(config["vexa"]["timeout_seconds"])).status()
                print(f"Bots ativos reportados pelo Vexa: {status.get('count', status.get('running', 'n/d'))}")
            return 0
        if command == "vexa-stop":
            meeting = service.store.current_meeting()
            if not meeting:
                print("Não há reunião Vexa ativa.")
                return 1
            integration = service.store.integration(meeting.id)
            if not integration or integration["provider"] != "vexa":
                raise RuntimeError("A reunião ativa não usa Vexa")
            if integration.get("native_id"):
                VexaClient(config["vexa"]["base_url"], timeout=float(config["vexa"]["timeout_seconds"])).stop_bot(
                    integration["platform"], integration["native_id"]
                )
            else:
                client = VexaClient(config["vexa"]["base_url"], timeout=float(config["vexa"]["timeout_seconds"]))
                details = client.meeting(integration["external_id"])
                native_id = details.get("native_meeting_id")
                platform = details.get("platform", "teams")
                if not native_id:
                    raise VexaError("O Vexa ainda não informou o identificador do bot")
                client.stop_bot(str(platform), str(native_id))
            service.store.save_integration(meeting.id, "vexa", integration["external_id"],
                                           integration["platform"], integration.get("native_id"), "stopping",
                                           codex_authorized=bool(integration.get("codex_authorized")))
            if not worker_is_running(PROJECT_ROOT):
                spawn_worker(PROJECT_ROOT, meeting.id)
            print("Saída solicitada; o worker buscará os segmentos finais e consolidará os relatórios.")
            return 0
        print("Comando não reconhecido. Consulte meeting --help.")
        return 2
    finally:
        service.close()


def _devices() -> int:
    try:
        devices = enumerate_devices()
    except Exception as exc:
        print(f"Não foi possível enumerar os dispositivos: {type(exc).__name__}")
        return 1
    print("Aplicativos/processos detectáveis para captura isolada:")
    for item in devices["applications"]:
        print(f"- {item['name']} (PID {item['pid']}, áudio ativo={item['active_audio']})")
    roots = _teams_root_pids("ms-teams")
    print(f"Raízes de processo do Teams encontradas: {', '.join(map(str, roots)) or 'nenhuma'}")
    print("Saídas WASAPI:")
    for item in devices["outputs"]:
        print(f"- {item['name']} [{item['id']}] (padrão={item['active']})")
    print("Entradas/microfones disponíveis:")
    if not devices["inputs"]:
        print("- Nenhum endpoint de entrada foi enumerado pelo backend WASAPI.")
    for item in devices["inputs"]:
        print(f"- {item['name']} [{item['id']}]")
    print("Nenhum stream de áudio foi aberto.")
    return 0


def _doctor() -> int:
    config = load_config(PROJECT_ROOT)
    print(f"SO: {platform.platform()}")
    print(f"Python: {platform.python_version()} ({sys.executable})")
    print(f"CPU lógica: {os.cpu_count() or 'indisponível'}")
    print(f"Codex externo: {'habilitado' if config['analysis']['codex_enabled'] and config['analysis']['external_processing_authorized'] else 'desabilitado'}")
    try:
        import capture_system_or_process_audio as cspa
        report = cspa.check_permissions()
        print(f"Captura nativa: capture-system-or-process-audio {cspa.__version__}; permissões consultadas sem abrir áudio")
        catalog = cspa.discover(active_only=False, include_non_audio=False, include_inputs=True)
        print(f"Alvos WASAPI: {len(catalog.applications)} apps, {len(catalog.processes)} processos, {len(catalog.output_devices)} saídas, {len(catalog.input_devices)} entradas")
        print(f"Permissões: mic={report.microphone.state.value}; áudio_sistema={report.system_audio.state.value}")
    except Exception as exc:
        print(f"Captura: indisponível ({type(exc).__name__})")
    try:
        import ctranslate2
        import faster_whisper
        print(f"ASR: Faster-Whisper {faster_whisper.__version__}; CTranslate2 {ctranslate2.__version__}; sem modelo carregado")
    except Exception as exc:
        print(f"ASR: indisponível ({type(exc).__name__})")
    prefix = codex_command_prefix()
    if prefix:
        try:
            login = subprocess.run(prefix + ["login", "status"], capture_output=True, text=True,
                                   timeout=15, env=_codex_environment(), check=False)
            print(f"Codex CLI: {'disponível; sessão autenticada' if login.returncode == 0 else 'disponível; autenticação não confirmada'}")
        except Exception as exc:
            print(f"Codex CLI: verificação indisponível ({type(exc).__name__})")
    else:
        print("Codex CLI: não encontrado")
    print(f"FFmpeg: não requerido pelo fluxo de áudio em memória; PyAV é usado pelo Faster-Whisper.")
    print(f"Banco local: {PROJECT_ROOT / config['app']['database']}")
    print(f"Captura ativa: {'sim' if worker_is_running(PROJECT_ROOT) else 'não'}")
    return 0


def _config(config: dict[str, Any]) -> int:
    print(f"Arquivo de configuração: {PROJECT_ROOT / 'config' / 'meeting.toml'}")
    print(f"Usuário local: {config['app']['local_user']}")
    print(f"Captura: {config['capture']['backend']} | processo={config['capture']['process_name']} | fallback sistema={config['capture']['loopback_fallback']}")
    print(f"ASR: {config['transcription']['model']} | {config['transcription']['device']} / {config['transcription']['compute_type']} | threads={config['transcription']['cpu_threads']}")
    print(f"Codex CLI: enabled={config['analysis']['codex_enabled']} | autorização externa={config['analysis']['external_processing_authorized']}")
    print("A integração externa só funciona quando ambas as opções Codex estiverem true.")
    return 0


def _status(service: MeetingService, config: dict[str, Any]) -> int:
    meeting = service.store.current_meeting()
    if not meeting:
        print("Nenhuma reunião ativa.")
        return 0
    totals = service.store.totals(meeting.id)
    state = service.store.load_analysis(meeting.id)
    local_user = config["app"]["local_user"]
    tasks = sum(ReportWriter._is_local_task(t, local_user) for t in state.tasks)
    print(f"Reunião: {meeting.title}\nEstado: {meeting.status}\nCaptura: {meeting.capture_mode}")
    print(f"Segmentos: {totals['segments']} | decisões: {len(state.decisions)} | tarefas do usuário: {tasks}")
    print(f"Codex pendente: {totals['pending_jobs']} | worker: {'ativo' if worker_is_running(PROJECT_ROOT) else 'inativo'}")
    print(f"Relatórios: {PROJECT_ROOT / meeting.output_dir}")
    snapshot_path = PROJECT_ROOT / "data" / "runtime-status.json"
    try:
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        if snapshot.get("meeting_id") == meeting.id:
            print(f"Teams: {snapshot['teams_capture']} | microfone: {snapshot['microphone_capture']} | ASR: {snapshot['transcription']}")
            print(f"Fila: {snapshot['pending_audio_chunks']} chunks | CPU: {snapshot['cpu_percent_total']}% | RAM: {snapshot['working_set_mb']} MB")
            print(f"Última atualização: {snapshot['last_report_update']}")
    except (OSError, ValueError, KeyError):
        print("Métricas detalhadas disponíveis no terminal visível do worker.")
    return 0


def _simulate() -> int:
    service, config = _new_service()
    try:
        meeting = service.start_meeting("Simulação técnica SIGA", "simulation", "synthetic")
        samples = [
            (0, 18, "teams", "PARTICIPANTE 01", "O SIGA apresentou timeout no PostgreSQL após o pico de conexões da manhã."),
            (20, 38, "teams", "PARTICIPANTE 02", "A métrica do Grafana sugere pool saturado; ainda é hipótese até conferir os logs."),
            (42, 58, "teams", "PARTICIPANTE 01", "Os logs confirmaram que o pool de conexões atingiu o limite às 09:42."),
            (64, 83, "teams", "PARTICIPANTE 02", "Fica decidido aumentar max_pool_size para 30 na janela aprovada de 19 de dezembro de 2026 às 22h."),
            (90, 112, "teams", "PARTICIPANTE 01", "Leonardo, solicitada pela Mariana, revisar o limite de conexões até 18 de dezembro de 2026; prioridade alta e dependência da janela de manutenção."),
            (118, 133, "teams", "PARTICIPANTE 02", "Caio vai acompanhar o Grafana durante trinta minutos após a mudança."),
            (137, 149, "microphone", "USUÁRIO LOCAL", "Vou registrar o checklist de validação depois que a janela for confirmada."),
        ]
        ids: list[int] = []
        for start, end, channel, speaker, text in samples:
            segment = TranscriptSegment(meeting.id, channel, start, end, text, speaker, language="pt")
            service.add_segment(segment)
            ids.append(service.store.latest_segment_id(meeting.id))
        state = AnalysisState(
            summary="Simulação: incidente de timeout no SIGA associado a pool do PostgreSQL saturado; análise confirmou o limite pelos logs.",
            topics=["Timeout no SIGA", "Pool de conexões PostgreSQL", "Painel Grafana"],
            decisions=[{
                "description": "Aumentar max_pool_size para 30 na janela aprovada.",
                "evidence": samples[3][4], "segment_ids": [ids[3]], "certainty": "confirmado",
            }],
            tasks=[
                {"description": "Revisar o limite de conexões", "responsible": "Leonardo",
                 "requested_by": "Mariana", "requested_at": "00:01:30", "due": "18 de dezembro de 2026",
                 "priority": "alta", "dependencies": ["janela de manutenção"], "status": "pendente",
                 "evidence": samples[4][4], "segment_ids": [ids[4]], "certainty": "confirmado"},
                {"description": "Acompanhar o Grafana por 30 minutos após a mudança", "responsible": "Caio",
                 "requested_by": None, "requested_at": "00:01:58", "due": None, "priority": None,
                 "dependencies": [], "status": "pendente", "evidence": samples[5][4],
                 "segment_ids": [ids[5]], "certainty": "confirmado"},
            ],
            risks=[{"description": "Janela de manutenção é dependência da alteração", "evidence": samples[4][4],
                    "segment_ids": [ids[4]], "certainty": "confirmado"}],
            incidents=[{"description": "Timeout do SIGA associado ao pool de conexões no limite", "evidence": samples[2][4],
                        "segment_ids": [ids[2]], "certainty": "confirmado"}],
        )
        service.set_analysis(meeting.id, state)
        completed = service.stop_meeting(meeting.id)
        directory = ReportWriter(PROJECT_ROOT).meeting_dir(completed)
        print(f"Simulação sintética concluída; nenhum áudio foi capturado.\nRelatórios: {directory}")
        print(f"Segmentos: {len(samples)} | decisões: {len(state.decisions)} | tarefas do Leonardo: 1")
        return 0
    finally:
        service.close()


def _benchmark(seconds: int, synthetic_ptbr: bool = False) -> int:
    config = load_config(PROJECT_ROOT)
    try:
        result = run_benchmark(config, PROJECT_ROOT, seconds, synthetic_ptbr_speech=synthetic_ptbr)
    except Exception as exc:
        print(f"Benchmark não concluído ({type(exc).__name__}).", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    from .reports import atomic_write
    atomic_write(PROJECT_ROOT / "docs" / "benchmark-current.md", "# Benchmark local Faster-Whisper\n\n"
                 "Executado com áudio sintético; não representa homologação de captura real.\n\n"
                 "```json\n" + json.dumps(result, ensure_ascii=False, indent=2) + "\n```\n")
    return 0
