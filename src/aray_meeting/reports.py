from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from .domain import AnalysisState, Meeting


def atomic_write(path: Path, contents: str) -> None:
    """Grava no mesmo volume e substitui o destino de forma atômica."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def safe_slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip()).strip("_-")
    return (slug[:64] or "reuniao").upper()


def format_time(seconds: float) -> str:
    total = max(0, int(seconds))
    return f"{total // 3600:02}:{total // 60 % 60:02}:{total % 60:02}"


def _bullets(items: list[Any], empty: str = "Nenhum item registrado.") -> str:
    if not items:
        return f"- {empty}"
    lines: list[str] = []
    for item in items:
        if isinstance(item, str):
            lines.append(f"- {item}")
        elif isinstance(item, dict):
            description = item.get("description") or item.get("text") or "Item sem descrição"
            evidence = item.get("evidence")
            certainty = item.get("certainty")
            details = "; ".join(f"{label}: {item[key]}" for key, label in
                                (("responsible", "responsável"), ("due", "prazo")) if item.get(key))
            lines.append("- " + (f"[{certainty}] " if certainty else "") + str(description)
                         + (f" ({details})" if details else "") + (f" — {evidence}" if evidence else ""))
        else:
            lines.append(f"- {item}")
    return "\n".join(lines)


class ReportWriter:
    FILES = (
        "TRANSCRICAO.md", "RELATORIO.md", "RESUMO_EXECUTIVO.md", "DECISOES.md",
        "PENDENCIAS.md", "RESPONSAVEIS.md", "MINHAS_TAREFAS.md", "RISCOS.md",
        "INCIDENTES.md", "TIMELINE.md", "METADATA.json", "CHECKPOINT.json",
    )

    def __init__(self, project_root: Path):
        self.root = project_root.resolve()

    def meeting_dir(self, meeting: Meeting) -> Path:
        directory = (self.root / meeting.output_dir).resolve()
        if not directory.is_relative_to((self.root / "reunioes").resolve()):
            raise ValueError("Diretório do relatório fora de reunioes")
        return directory

    def write(self, meeting: Meeting, segments: list[dict[str, Any]], state: AnalysisState,
              *, local_user: str, metadata: dict[str, Any]) -> Path:
        directory = self.meeting_dir(meeting)
        directory.mkdir(parents=True, exist_ok=True)
        transcript = [f"# Transcrição — {meeting.title}", "", f"Início: {meeting.started_at}", ""]
        timeline = [f"# Timeline — {meeting.title}", ""]
        for row in segments:
            stamp = format_time(float(row["start_seconds"]))
            end = format_time(float(row["end_seconds"]))
            participant = row["participant_id"]
            text = row["text"].replace("\r", " ").strip()
            transcript.append(f"- **[{stamp}–{end}] {participant} ({row['channel']})**: {text}")
            timeline.append(f"- **{stamp}** — {participant}: {text}")
        transcript_text = "\n".join(transcript) + "\n"
        executive = "\n".join([
            f"# Resumo executivo — {meeting.title}", "",
            state.summary.strip() or "Resumo ainda não disponível. A análise externa está desabilitada ou pendente.", "",
            "## Assuntos", "", _bullets(state.topics), "",
            "## Decisões", "", _bullets(state.decisions), "",
            "## Próximos passos", "", _bullets(state.tasks), "",
        ])
        decisions = f"# Decisões — {meeting.title}\n\n" + _bullets(state.decisions) + "\n"
        tasks = [task for task in state.tasks if self._is_local_task(task, local_user)]
        my_tasks = f"# Minhas tarefas — {local_user}\n\n"
        if not tasks:
            my_tasks += "- Nenhuma tarefa atribuída ao usuário local foi confirmada.\n"
        else:
            for item in tasks:
                my_tasks += "\n".join([
                    f"## {item.get('description', 'Tarefa sem descrição')}",
                    f"- Solicitante: {item.get('requested_by') or 'Não identificado'}",
                    f"- Horário: {item.get('requested_at') or 'Não identificado'}",
                    f"- Prazo: {item.get('due') or 'Não informado'}",
                    f"- Prioridade: {item.get('priority') or 'Não informada'}",
                    f"- Dependências: {', '.join(item.get('dependencies', [])) or 'Nenhuma informada'}",
                    f"- Status: {item.get('status') or 'Não confirmado'}",
                    f"- Referência: {item.get('evidence') or 'Não disponível'}", "",
                ])
        report = "\n".join([
            f"# Relatório técnico — {meeting.title}", "",
            f"- Estado: {meeting.status}", f"- Início: {meeting.started_at}",
            f"- Fim: {meeting.ended_at or 'Em andamento'}", f"- Canal de captura: {meeting.capture_mode}",
            f"- Segmentos persistidos: {len(segments)}", "",
            "## Resumo", "", state.summary.strip() or "Ainda não consolidado.", "",
            "## Assuntos", "", _bullets(state.topics), "",
            "## Decisões", "", _bullets(state.decisions), "",
            "## Tarefas identificadas", "", _bullets(state.tasks), "",
            "## Riscos", "", _bullets(state.risks), "",
            "## Incidentes", "", _bullets(state.incidents), "",
            "## Transcrição", "", transcript_text,
        ])
        responsibilities = f"# Responsáveis — {meeting.title}\n\n"
        responsibility_rows = [t for t in state.tasks if isinstance(t, dict) and t.get("responsible")]
        responsibilities += _bullets(responsibility_rows, "Nenhum responsável foi identificado com segurança.") + "\n"
        content = {
            "TRANSCRICAO.md": transcript_text,
            "RELATORIO.md": report,
            "RESUMO_EXECUTIVO.md": executive,
            "DECISOES.md": decisions,
            "PENDENCIAS.md": f"# Pendências — {meeting.title}\n\n" + _bullets(
                [t for t in state.tasks if isinstance(t, dict) and t.get("status") != "concluída"]
            ) + "\n",
            "RESPONSAVEIS.md": responsibilities,
            "MINHAS_TAREFAS.md": my_tasks,
            "RISCOS.md": f"# Riscos — {meeting.title}\n\n" + _bullets(state.risks) + "\n",
            "INCIDENTES.md": f"# Incidentes — {meeting.title}\n\n" + _bullets(state.incidents) + "\n",
            "TIMELINE.md": "\n".join(timeline) + "\n",
            "METADATA.json": json.dumps({
                "meeting_id": meeting.id, "title": meeting.title, "started_at": meeting.started_at,
                "ended_at": meeting.ended_at, "status": meeting.status,
                "capture_mode": meeting.capture_mode, "segment_count": len(segments),
                "local_user": local_user, **metadata,
            }, ensure_ascii=False, indent=2) + "\n",
            "CHECKPOINT.json": json.dumps({
                "last_segment_id": max((int(s["id"]) for s in segments), default=0),
                "analysis_updated_at": state.updated_at, "updated_at": state.updated_at,
            }, ensure_ascii=False, indent=2) + "\n",
        }
        for filename, text in content.items():
            atomic_write(directory / filename, text)
        return directory

    @staticmethod
    def _is_local_task(task: Any, local_user: str) -> bool:
        if not isinstance(task, dict):
            return False
        who = str(task.get("responsible", "")).strip().casefold()
        return who in {local_user.casefold(), "usuário local", "usuario local", "leonardo"}
