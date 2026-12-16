#!/usr/bin/env bash
set -euo pipefail

repo="/opt/aray-vexa"
project="$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)"
expected_commit="f1a62fbbdfd2c98cb162582d82c31fe8102acc89"

if [[ ! -d "$repo/.git" ]]; then
  git clone --branch v0.12.28 --depth 1 https://github.com/Vexa-ai/vexa.git "$repo"
fi
actual_commit="$(git -C "$repo" rev-parse HEAD)"
[[ "$actual_commit" == "$expected_commit" ]] || {
  echo "Checkout Vexa inesperado; esperado v0.12.28." >&2
  exit 1
}

install -m 0644 "$project/scripts/wsl/docker-compose.aray-limits.yml" \
  "$repo/deploy/compose/docker-compose.aray-limits.yml"
install -m 0644 "$project/scripts/wsl/docker-compose.transcription-aray.yml" \
  "$repo/deploy/transcription/docker-compose.transcription-aray.yml"

env_file="$repo/deploy/compose/.env"
if [[ ! -e "$env_file" ]]; then
  install -m 0600 "$repo/deploy/compose/.env.example" "$env_file"
else
  chmod 0600 "$env_file"
fi

set_env() {
  local key="$1" value="$2" temporary
  temporary="$(mktemp "${env_file}.XXXXXX")"
  awk -v key="$key" -v value="$value" '
    BEGIN { updated = 0 }
    index($0, key "=") == 1 { print key "=" value; updated = 1; next }
    { print }
    END { if (!updated) print key "=" value }
  ' "$env_file" > "$temporary"
  chmod 0600 "$temporary"
  mv -f "$temporary" "$env_file"
}

set_secret_once() {
  local key="$1" value="$2" existing
  existing="$(awk -v key="$key" 'index($0, key "=") == 1 { print substr($0, length(key) + 2); exit }' "$env_file")"
  if [[ -z "$existing" || "$existing" =~ ^(changeme|change-me|replace-me|replace_me|your[-_].*|dev[-_].*)$ ]]; then
    set_env "$key" "$value"
  fi
  unset existing
}

random_hex() { openssl rand -hex 32; }

# Ports are reserved for this daemon; the existing Ubuntu-22.04 uses 18081/18090.
set_env COMPOSE_PROJECT_NAME aray-vexa
set_env API_GATEWAY_HOST_PORT 28056
set_env ADMIN_API_PORT 28057
set_env MEETING_API_PORT 28080
set_env RUNTIME_API_PORT 28090
set_env AGENT_API_PORT 28100
set_env TERMINAL_PORT 23000
set_env POSTGRES_HOST_PORT 25458
set_env STORAGE_HOST_PORT 28900
set_env FLOWS_API_HOST_PORT 28200
set_env MCP_HOST_PORT 28010
set_env IMAGE_TAG v012
set_env VEXA_ENV production
set_env DEFAULT_BOT_NAME 'Codex - Assistente IA'
set_env TRANSCRIPTION_SERVICE_URL http://transcription-api
set_secret_once TRANSCRIPTION_SERVICE_TOKEN "$(random_hex)"
set_env API_TOKEN "$(awk -F= '$1 == "TRANSCRIPTION_SERVICE_TOKEN" { print substr($0, index($0, "=") + 1); exit }' "$env_file")"
set_env TRANSCRIPTION_MODEL whisper-1
set_env MODEL_SIZE base
set_env CPU_THREADS 2
set_env TRANSCRIPTION_LB_PORT 28083
set_env TRANSCRIBE_ENABLED true
set_env RECORDING_ENABLED false
set_env BOT_AUTHENTICATED false
set_secret_once DB_PASSWORD "$(random_hex)"
set_secret_once MINIO_ACCESS_KEY "aray$(openssl rand -hex 16)"
set_secret_once MINIO_SECRET_KEY "$(random_hex)"
set_secret_once ADMIN_TOKEN "$(random_hex)"
set_secret_once INTERNAL_API_SECRET "$(random_hex)"
set_secret_once VEXA_DISPATCH_SIGNING_KEY "$(random_hex)"
set_secret_once NEXTAUTH_SECRET "$(random_hex)"
set_secret_once VEXA_FLOWS_API_KEY "$(random_hex)"
set_secret_once VEXA_FLOWS_TIMELINE_KEY "$(random_hex)"

chmod 0600 "$env_file"
echo "Vexa v0.12.28 preparado; .env privado e configuração de gravação/STT local aplicada."
