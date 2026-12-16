from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


class VexaError(RuntimeError):
    """Erro sanitizado da integração Vexa; não contém URL, token ou corpo remoto."""


@dataclass(frozen=True, slots=True)
class VexaTranscript:
    segment_id: str
    start: float
    end: float
    text: str
    speaker: str | None
    language: str | None
    confidence: float | None


def validate_teams_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url.strip())
    host = (parsed.hostname or "").casefold()
    valid = parsed.scheme == "https" and (
        host == "teams.microsoft.com" or host.endswith(".teams.microsoft.com")
        or host == "teams.live.com" or host == "teams.microsoft.us"
        or host.endswith(".teams.microsoft.us")
    )
    if not valid or parsed.username or parsed.password:
        raise ValueError("Informe uma URL HTTPS válida de reunião do Microsoft Teams")
    return url.strip()


class VexaClient:
    """Cliente REST local-first para o gateway público documentado do Vexa."""

    def __init__(self, base_url: str = "http://127.0.0.1:28056", api_key: str | None = None,
                 timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key if api_key is not None else os.environ.get("ARAY_VEXA_API_KEY", "")
        self.timeout = timeout
        parsed = urllib.parse.urlsplit(self.base_url)
        if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("A chave Vexa só pode ser enviada a HTTPS ou ao gateway local")

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.api_key:
            raise VexaError("Defina ARAY_VEXA_API_KEY no ambiente para acessar o Vexa self-hosted")
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            self.base_url + path, data=data, method=method,
            headers={"X-API-Key": self.api_key, "Accept": "application/json",
                     **({"Content-Type": "application/json"} if data is not None else {})},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            exc.close()
            raise VexaError(f"Vexa respondeu HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise VexaError(f"Vexa indisponível ({type(exc).__name__})") from None
        if not raw:
            return {}
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise VexaError("Resposta JSON inválida do Vexa") from None
        if not isinstance(value, dict):
            raise VexaError("Formato inesperado na resposta do Vexa")
        return value

    def start_bot(self, meeting_url: str, bot_name: str, language: str = "pt") -> dict[str, Any]:
        url = validate_teams_url(meeting_url)
        # Sem credentials para áudio e sem persistência de gravação. O nome identifica o bot.
        result = self._request("POST", "/bots", {
            "platform": "teams", "meeting_url": url, "bot_name": bot_name,
            "language": language, "transcribe_enabled": True, "recording_enabled": False,
        })
        # O meeting-api v0.12.28 devolve o registro com "id"; "meeting_id" é aceito por compatibilidade.
        record_id = result.get("id") or result.get("meeting_id")
        if not record_id:
            raise VexaError("O Vexa não retornou o identificador do registro da reunião")
        return {**result, "meeting_id": record_id}

    def meeting(self, record_id: str | int) -> dict[str, Any]:
        return self._request("GET", f"/meetings/{urllib.parse.quote(str(record_id), safe='')}")

    def status(self) -> dict[str, Any]:
        return self._request("GET", "/bots/status")

    def transcript(self, record_id: str | int) -> tuple[dict[str, Any], list[VexaTranscript]]:
        record = self._request("GET", f"/transcripts/by-id/{urllib.parse.quote(str(record_id), safe='')}")
        segments: list[VexaTranscript] = []
        for row in record.get("segments", []):
            if not isinstance(row, dict) or row.get("completed") is not True:
                continue
            text = row.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            try:
                start = max(0.0, float(row["start"]))
                end = max(start, float(row["end"]))
            except (KeyError, TypeError, ValueError):
                continue
            confidence = row.get("confidence")
            segments.append(VexaTranscript(
                str(row.get("segment_id") or f"{start:.2f}:{end:.2f}:{text}"), start, end,
                text.strip(), row.get("speaker") if isinstance(row.get("speaker"), str) else None,
                row.get("language") if isinstance(row.get("language"), str) else None,
                float(confidence) if isinstance(confidence, (int, float)) else None,
            ))
        return record, segments

    def stop_bot(self, platform: str, native_id: str) -> dict[str, Any]:
        if platform != "teams" or not native_id:
            raise ValueError("Identidade remota incompleta; encerramento não enviado")
        return self._request(
            "DELETE", f"/bots/{urllib.parse.quote(platform, safe='')}/{urllib.parse.quote(native_id, safe='')}"
        )


def poll_delay(attempt: int, base_seconds: float = 3.0, maximum: float = 60.0) -> float:
    return min(maximum, base_seconds * (2 ** min(max(0, attempt), 5)))
