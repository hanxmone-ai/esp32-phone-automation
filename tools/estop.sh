#!/usr/bin/env bash
# Emergency stop: release HID inputs and cancel the active automation task
set -euo pipefail
BASE="${WORKBENCH_BASE:-http://127.0.0.1:8890}"
CSRF=$(curl -s -m 5 "$BASE/api/session" | python3 -c 'import sys,json;print(json.load(sys.stdin)["csrf"])')
curl -s -m 10 -X POST "$BASE/api/stop" \
  -H 'Content-Type: application/json' \
  -H "x-agent-csrf: $CSRF" \
  -d '{}'
echo
