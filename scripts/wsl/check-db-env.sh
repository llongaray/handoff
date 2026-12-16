#!/usr/bin/env bash
set -euo pipefail
expected="$(sed -n 's/^DB_PASSWORD=//p' /opt/aray-vexa/deploy/compose/.env)"
actual="$(docker exec aray-vexa-admin-api-1 python3 -c 'import os,sys;sys.stdout.write(os.getenv("DB_PASSWORD", ""))')"
has_url="$(docker exec aray-vexa-admin-api-1 python3 -c 'import os;print(bool(os.getenv("DATABASE_URL")))')"
if [[ "$expected" == "$actual" ]]; then echo 'admin-db-password-match=true'; else echo 'admin-db-password-match=false'; fi
echo "admin-database-url-configured=$has_url"
unset expected actual has_url
