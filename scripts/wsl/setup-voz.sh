#!/usr/bin/env bash
# Constrói a voz local e libera a fala do bot. Idempotente; não reconstrói o que já existe.
set -euo pipefail
project="$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)"
compose_dir=/opt/aray-vexa/deploy/compose

docker image inspect aray-tts-piper:v0 >/dev/null 2>&1 || docker build -q -t aray-tts-piper:v0 "$project/scripts/voz"
docker image inspect vexaai/vexa-bot:v012-aray >/dev/null 2>&1 ||
  docker build -q -t vexaai/vexa-bot:v012-aray -f "$project/scripts/voz/Dockerfile.bot" "$project/scripts/voz"

# O v0.12.28 nunca envia voiceAgentEnabled ao bot: monta uma cópia ajustada do módulo.
docker run --rm --entrypoint cat vexaai/v012-meeting-api:v012 /app/src/meeting_api/bot_spawn/invocation.py |
  sed 's/^\( *\)"captureSignalEnabled": capture_signal_enabled,$/&\n\1"voiceAgentEnabled": True,/' \
  > "$compose_dir/aray-invocation.py"
grep -q '"voiceAgentEnabled": True' "$compose_dir/aray-invocation.py" || { echo 'Ajuste de voz não aplicado.' >&2; exit 1; }
install -m 0644 "$project/scripts/wsl/docker-compose.aray-limits.yml" "$compose_dir/docker-compose.aray-limits.yml"
install -m 0644 "$project/scripts/wsl/docker-compose.transcription-aray.yml" \
  /opt/aray-vexa/deploy/transcription/docker-compose.transcription-aray.yml
echo 'Voz preparada.'
