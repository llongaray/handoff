#!/usr/bin/env bash
set -euo pipefail

vexa=/opt/aray-vexa
project="$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)"

systemctl start docker.service
bash "$project/scripts/wsl/setup-voz.sh"
docker compose --env-file "$vexa/deploy/compose/.env" -p aray-vexa \
  -f "$vexa/deploy/compose/docker-compose.yml" \
  -f "$vexa/deploy/compose/docker-compose.aray-limits.yml" \
  up -d --wait --wait-timeout 120 postgres redis storage
bash "$project/scripts/wsl/sync-postgres-password.sh"
docker compose --env-file "$vexa/deploy/compose/.env" -p aray-vexa \
  -f "$vexa/deploy/compose/docker-compose.yml" \
  -f "$vexa/deploy/compose/docker-compose.aray-limits.yml" \
  up -d --wait --wait-timeout 300
docker compose --env-file "$vexa/deploy/compose/.env" -p aray-vexa-stt \
  -f "$vexa/deploy/transcription/docker-compose.cpu.yml" \
  -f "$vexa/deploy/transcription/docker-compose.transcription-aray.yml" \
  up -d --build --wait --wait-timeout 600
bash "$project/scripts/wsl/disable-capture-signal.sh"
