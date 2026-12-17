"""Legendas ao vivo do Teams, lidas do log local do bot (nada sai desta máquina)."""
from __future__ import annotations

import queue
import re
import subprocess
import threading
import time
from datetime import datetime, timezone

LINE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z .*?teams-caption stable (.*?): (.+)$")
SCRIPT = ('c=$(docker ps -q --filter "name=vexa-mtg-$1-" | head -1); [ -n "$c" ] && '
          'docker logs -f -t "$c" 2>&1 | grep --line-buffered -F "teams-caption stable "')


def parse(output: str) -> list[tuple[float, str, str]]:
    rows = []
    for line in output.splitlines():
        match = LINE.match(line)
        if match:
            stamp, speaker, text = match.groups()
            moment = datetime.fromisoformat(stamp[:19]).replace(tzinfo=timezone.utc)
            rows.append((moment.timestamp() + float("0" + stamp[19:]), speaker.strip(), text.strip()))
    return rows


class Follower:
    """Uma única leitura contínua: várias chamadas seguidas ao wsl.exe travam o WSL desta máquina."""

    def __init__(self, record_id: str):
        self.record_id = str(record_id)
        self.lines: queue.Queue[str] = queue.Queue()
        self.process: subprocess.Popen | None = None
        self.retry_at = 0.0

    def read(self) -> list[tuple[float, str, str]]:
        running = self.process is not None and self.process.poll() is None
        if self.record_id.isdigit() and not running and time.monotonic() >= self.retry_at:
            self.retry_at = time.monotonic() + 15
            self._start()
        pending = []
        while not self.lines.empty():
            pending.append(self.lines.get())
        return parse("".join(pending))

    def _start(self) -> None:
        try:
            self.process = subprocess.Popen(
                ["wsl.exe", "-d", "ARAY-Vexa", "-u", "root", "--exec", "sh", "-c", SCRIPT, "sh", self.record_id],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            return
        threading.Thread(target=self._pump, args=(self.process.stdout,), daemon=True).start()

    def _pump(self, stream) -> None:
        for line in stream:
            self.lines.put(line)

    def close(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
