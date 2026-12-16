#!/usr/bin/env bash
set -euo pipefail
log="$(docker logs --tail 300 aray-vexa-admin-api-1 2>&1 || true)"
printf 'lines=%s traceback=%s database=%s import=%s permission=%s\n' \
  "$(printf '%s' "$log" | wc -l)" \
  "$(printf '%s' "$log" | grep -ci 'Traceback' || true)" \
  "$(printf '%s' "$log" | grep -ciE 'database|postgres|sqlalchemy|connection refused' || true)" \
  "$(printf '%s' "$log" | grep -ciE 'ModuleNotFoundError|ImportError' || true)" \
  "$(printf '%s' "$log" | grep -ci 'PermissionError' || true)"
types="$(printf '%s' "$log" | grep -E '^[A-Za-z_][A-Za-z0-9_.]*(Error|Exception):' | sed -E 's/:.*//' | sort -u | tr '\n' ',')"
printf 'exception_types=%s conn_refused=%s auth_failed=%s migration=%s missing_relation=%s\n' \
  "${types:-none}" \
  "$(printf '%s' "$log" | grep -ci 'connection refused' || true)" \
  "$(printf '%s' "$log" | grep -ci 'password authentication failed' || true)" \
  "$(printf '%s' "$log" | grep -ciE 'alembic|migration' || true)" \
  "$(printf '%s' "$log" | grep -ci 'does not exist' || true)"
unset log
