"""Voz local (Piper pt-BR) no contrato /v1/audio/speech do bot Vexa: PCM s16le mono 24 kHz."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
from piper import PiperVoice

RATE = 24000
voice = PiperVoice.load("/voices/pt_BR-faber-medium.onnx")
lock = threading.Lock()


def synthesize(text: str) -> bytes:
    with lock:
        chunks = list(voice.synthesize(text))
    audio = np.concatenate([chunk.audio_float_array for chunk in chunks])
    source = chunks[0].sample_rate
    target = np.linspace(0, len(audio) - 1, int(len(audio) * RATE / source))
    resampled = np.interp(target, np.arange(len(audio)), audio)
    return (np.clip(resampled, -1, 1) * 32767).astype(np.int16).tobytes()


class Handler(BaseHTTPRequestHandler):
    def reply(self, code: int, body: bytes, kind: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self.reply(200 if self.path == "/health" else 404, b"{}")

    def do_POST(self) -> None:
        if self.path != "/v1/audio/speech":
            return self.reply(404, b"{}")
        try:
            text = str(json.loads(self.rfile.read(min(int(self.headers["Content-Length"]), 16384)))["input"]).strip()
        except (ValueError, KeyError, TypeError):
            return self.reply(400, b"{}")
        if not text or len(text) > 600:
            return self.reply(400, b"{}")
        self.reply(200, synthesize(text), "audio/pcm")

    def log_message(self, *args) -> None:  # não registra o texto falado
        pass


ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
