#!/usr/bin/env bash
# Sends one real request to a running backend (uses your API key; costs a few cents).
set -euo pipefail
API="${API:-http://localhost:8000}"
curl -sS -X POST "$API/api/chat" -H 'Content-Type: application/json' -H 'X-Client-Id: smoke-test-client' \
  -d '{"message":"3 days, $800 for two, beaches and food, within 4 hours drive of San Jose, CA"}' |
  python3 -c 'import sys,json; d=json.load(sys.stdin); print(d["assistant_message"]); [print(o["rank"], o["destination"], round(o["budget"]["total"])) for o in d["options"]]'
