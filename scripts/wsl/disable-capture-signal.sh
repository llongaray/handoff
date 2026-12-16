#!/usr/bin/env bash
set -euo pipefail

compose=(docker compose --env-file /opt/aray-vexa/deploy/compose/.env \
  -p aray-vexa -f /opt/aray-vexa/deploy/compose/docker-compose.yml \
  -f /opt/aray-vexa/deploy/compose/docker-compose.aray-limits.yml)

"${compose[@]}" exec -T admin-api python - <<'PY'
import json
import os
import urllib.request

url = "http://127.0.0.1:8001/internal/settings/diagnostics"
headers = {
    "X-Internal-Secret": os.environ["INTERNAL_API_SECRET"],
    "Content-Type": "application/json",
}
body = json.dumps({"capture_signal": "false"}).encode()
request = urllib.request.Request(url, data=body, headers=headers, method="PUT")
with urllib.request.urlopen(request, timeout=10) as response:
    setting = json.load(response)
if setting.get("value", {}).get("capture_signal") != "false":
    raise SystemExit("Não foi possível desabilitar capture_signal.")
request = urllib.request.Request(url, headers=headers, method="GET")
with urllib.request.urlopen(request, timeout=10) as response:
    setting = json.load(response)
if setting.get("value", {}).get("capture_signal") != "false":
    raise SystemExit("capture_signal não persistiu desativado.")
print("capture_signal=false (persistente)")
PY
