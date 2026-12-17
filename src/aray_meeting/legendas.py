"""Legendas ao vivo do Teams, lidas do log local do bot (nada sai desta máquina)."""
from __future__ import annotations

import re
import subprocess
from datetime import datetime, timezone

LINE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z .*?teams-caption stable (.*?): (.+)$")
SCRIPT = ('c=$(docker ps -q --filter "name=vexa-mtg-$1-" | head -1); [ -n "$c" ] && '
          'docker logs -t --since "$2" "$c" 2>&1 | grep -F "teams-caption stable " || true')


def parse(output: str) -> list[tuple[float, str, str, str]]:
    rows = []
    for line in output.splitlines():
        match = LINE.match(line)
        if match:
            stamp, speaker, text = match.groups()
            moment = datetime.fromisoformat(stamp[:19]).replace(tzinfo=timezone.utc)
            rows.append((moment.timestamp() + float("0" + stamp[19:]), speaker.strip(), text.strip(), stamp + "Z"))
    return rows


def read(record_id: str, since: str) -> list[tuple[float, str, str, str]]:
    if not str(record_id).isdigit():
        return []
    try:
        result = subprocess.run(
            ["wsl.exe", "-d", "ARAY-Vexa", "-u", "root", "--exec", "sh", "-c", SCRIPT, "sh", str(record_id), since],
            capture_output=True, encoding="utf-8", errors="replace", timeout=20, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse(result.stdout)
