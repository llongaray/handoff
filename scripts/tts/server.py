"""TTS local (Chatterbox) no contrato /v1/audio/speech usado pelo bot do Vexa: PCM s16le mono 24 kHz."""
import json
import os
import resource
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import torch
from chatterbox.mtl_tts import ChatterboxMultilingualTTS

LANGUAGE = os.environ.get("TTS_LANGUAGE", "pt")
# Voz de referência opcional (áudio próprio ou licenciado para uso); sem o arquivo, usa a voz padrão.
VOICE = os.environ.get("TTS_VOICE_PATH", "/voices/referencia.wav")
TOKEN = os.environ.get("TTS_API_TOKEN", "")
MAX_CHARS = 600
_lock = threading.Lock()


def load_model() -> ChatterboxMultilingualTTS:
    torch.set_num_threads(int(os.environ.get("TTS_THREADS", "4")))
    original = torch.load
    # Os pesos foram salvos em GPU; força o mapeamento para CPU no carregamento.
    torch.load = lambda *a, **k: original(*a, **{**k, "map_location": "cpu"})
    try:
        return ChatterboxMultilingualTTS.from_pretrained(device="cpu")
    finally:
        torch.load = original


def synthesize(model: ChatterboxMultilingualTTS, text: str) -> bytes:
    with _lock, torch.inference_mode():
        extra = {"audio_prompt_path": VOICE} if os.path.isfile(VOICE) else {}
        wav = model.generate(text, language_id=LANGUAGE, **extra)
    return (wav.squeeze(0).clamp(-1, 1) * 32767).to(torch.int16).numpy().tobytes()


def serve(model: ChatterboxMultilingualTTS) -> None:
    class Handler(BaseHTTPRequestHandler):
        def _reply(self, code: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            self._reply(200 if self.path == "/health" else 404, b'{"status":"ok"}')

        def do_POST(self) -> None:
            if self.path != "/v1/audio/speech":
                return self._reply(404, b"{}")
            if TOKEN and self.headers.get("X-API-Key") != TOKEN:
                return self._reply(401, b"{}")
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 16384)
                text = str(json.loads(self.rfile.read(length))["input"]).strip()
            except (ValueError, KeyError, TypeError):
                return self._reply(400, b"{}")
            if not text or len(text) > MAX_CHARS:
                return self._reply(400, b'{"detail":"texto vazio ou longo demais"}')
            self._reply(200, synthesize(model, text), "audio/pcm")

        def log_message(self, *args) -> None:  # não registra o texto falado
            pass

    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()


def bench(model: ChatterboxMultilingualTTS) -> None:
    for text in ("Olá, sou o assistente de inteligência artificial desta reunião.",
                 "Anotei a decisão: revisar o pool de conexões do PostgreSQL até amanhã."):
        start = time.monotonic()
        audio = synthesize(model, text)
        print(f"BENCH sintese_s={time.monotonic() - start:.1f} audio_s={len(audio) / 2 / model.sr:.1f} sr={model.sr}")
        sys.stdout.flush()
    print(f"BENCH pico_ram_mb={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024}")


if __name__ == "__main__":
    started = time.monotonic()
    loaded = load_model()
    print(f"BENCH carga_s={time.monotonic() - started:.1f}")
    bench(loaded) if "--bench" in sys.argv else serve(loaded)
