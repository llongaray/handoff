#!/usr/bin/env bash
set -euo pipefail
env_file=/opt/aray-vexa/deploy/compose/.env
expected="$(sed -n 's/^ADMIN_TOKEN=//p' "$env_file")"
actual="$(docker exec aray-vexa-admin-api-1 python3 -c 'import os,sys;sys.stdout.write(os.getenv("ADMIN_API_TOKEN", ""))')"
if [[ -n "$expected" && "$expected" == "$actual" ]]; then
  echo 'admin-secret-match=true'
else
  echo 'admin-secret-match=false'
fi
status="$(curl -sS -o /dev/null -w '%{http_code}' -H "X-Admin-API-Key: $expected" 'http://127.0.0.1:28057/admin/users/email/self-host%40vexa.ai')"
echo "admin-auth-status=$status"
unset expected actual
