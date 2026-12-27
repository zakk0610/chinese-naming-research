#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"

if [[ "${1:-}" == "--fastapi" ]]; then
  exec uvicorn web.app.fastapi_app:app --host "$HOST" --port "$PORT" --reload
fi

exec python3 -m web.app.server --host "$HOST" --port "$PORT"
