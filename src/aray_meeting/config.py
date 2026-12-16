from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any


DEFAULTS: dict[str, Any] = {
    "app": {"local_user": "Leonardo", "language": "pt", "reports_root": "reunioes", "database": "data/meetings.sqlite3"},
    "capture": {"backend": "process", "process_name": "ms-teams", "loopback_fallback": False, "microphone_id": "default", "sample_rate": 16000, "channels": 1, "chunk_seconds": 20, "read_timeout_ms": 300, "silence_rms_threshold": 0.004, "retain_audio": False},
    "transcription": {"model": "base", "device": "cpu", "compute_type": "int8", "cpu_threads": 2, "beam_size": 1, "language": "pt", "initial_prompt": "Avansat, Zabbix, Grafana, Moovsec, VisionBot, SIGA, Docker, Kubernetes, PostgreSQL, MongoDB, Redis, Kafka, Nginx, Oracle Cloud, SSL, TLS, API, VPN, Firewall, SSH, DNS, SMTP, Active Directory, Windows Server, Linux, NOC, infraestrutura", "local_files_only": False},
    "analysis": {"codex_enabled": False, "model": "", "reasoning_effort": "low", "report_interval_seconds": 180, "decisions_interval_seconds": 300, "request_timeout_seconds": 120, "max_retries": 3, "external_processing_authorized": False},
    "retention": {"keep_transcripts": True, "keep_reports": True, "delete_temp_audio_on_stop": True},
    "vexa": {"base_url": "http://127.0.0.1:28056", "bot_name": "Codex - Assistente IA",
             "language": "pt",
             "poll_interval_seconds": 3, "timeout_seconds": 15, "speaker_names": {}},
}


def load_config(project_root: Path) -> dict[str, Any]:
    path = project_root / "config" / "meeting.toml"
    config = {section: values.copy() for section, values in DEFAULTS.items()}
    if not path.exists():
        return config
    with path.open("rb") as stream:
        supplied = tomllib.load(stream)
    for section, values in supplied.items():
        if section not in config or not isinstance(values, dict):
            continue
        config[section].update(values)
    return config
