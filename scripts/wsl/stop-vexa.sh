#!/usr/bin/env bash
set -euo pipefail

vexa=/opt/aray-vexa
docker compose --env-file "$vexa/deploy/compose/.env" -p aray-vexa-stt \
  -f "$vexa/deploy/transcription/docker-compose.cpu.yml" \
  -f "$vexa/deploy/transcription/docker-compose.transcription-aray.yml" down
docker compose --env-file "$vexa/deploy/compose/.env" -p aray-vexa \
  -f "$vexa/deploy/compose/docker-compose.yml" \
  -f "$vexa/deploy/compose/docker-compose.aray-limits.yml" down --remove-orphans
systemctl stop docker.socket docker.service
echo 'Vexa parado; volumes persistentes preservados.'
