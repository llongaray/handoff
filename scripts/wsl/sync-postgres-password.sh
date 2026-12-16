#!/usr/bin/env bash
set -euo pipefail

env_file=/opt/aray-vexa/deploy/compose/.env
password="$(sed -n 's/^DB_PASSWORD=//p' "$env_file")"
user="$(sed -n 's/^DB_USER=//p' "$env_file" | head -1)"
database="$(sed -n 's/^DB_NAME=//p' "$env_file" | head -1)"
user="${user:-postgres}"
database="${database:-vexa}"
[[ "$password" =~ ^[a-f0-9]{64}$ ]] || { echo 'DB password format rejected.' >&2; exit 1; }
[[ "$user" =~ ^[A-Za-z_][A-Za-z0-9_]*$ && "$database" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || {
  echo 'Database identifier format rejected.' >&2
  exit 1
}
printf "ALTER ROLE \"%s\" WITH PASSWORD '%s';\n" "$user" "$password" |
  docker exec -i --user postgres aray-vexa-postgres-1 psql -v ON_ERROR_STOP=1 -U "$user" -d postgres >/dev/null
printf '%s\n' "$password" |
  docker exec -i aray-vexa-postgres-1 sh -c 'IFS= read -r PGPASSWORD; export PGPASSWORD; exec psql -h 127.0.0.1 -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "SELECT 1"' |
  grep -qx '1'
unset password user database
echo 'PostgreSQL credential synchronized with the local Vexa environment.'
