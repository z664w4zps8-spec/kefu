#!/usr/bin/env bash
# Start a disposable local copy. Ctrl-C stops only the processes started here.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-$ROOT/python-impl/.venv/bin/python}"
BACKEND_PORT="${BACKEND_PORT:-18000}"
FRONTEND_PORT="${FRONTEND_PORT:-15173}"
REDIS_PORT="${REDIS_PORT:-16379}"

for port in "$BACKEND_PORT" "$FRONTEND_PORT" "$REDIS_PORT"; do
  if ! [[ "$port" =~ ^[0-9]+$ ]] || (( port < 1 || port > 65535 )); then
    echo "Invalid port: $port" >&2; exit 1
  fi
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN -t >/dev/null 2>&1; then
    echo "Port $port is in use; choose a different port." >&2; exit 1
  fi
done
if [[ "$BACKEND_PORT" == "$FRONTEND_PORT" || "$BACKEND_PORT" == "$REDIS_PORT" || "$FRONTEND_PORT" == "$REDIS_PORT" ]]; then
  echo "Backend, frontend, and Redis ports must differ." >&2; exit 1
fi
if [[ ! -x "$PYTHON_BIN" || ! -f "$ROOT/frontend-design/node_modules/vite/bin/vite.js" ]]; then
  echo "Install the Python and frontend dependencies first; see README.md. PYTHON_BIN can select a Python environment." >&2
  exit 1
fi

RUN_DIR="$(mktemp -d "${TMPDIR:-/tmp}/kefu-test.XXXXXXXX")"
backend_pid=""; frontend_pid=""; redis_pid=""
cleanup() {
  trap - EXIT INT TERM
  for pid in "$frontend_pid" "$backend_pid" "$redis_pid"; do
    if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; fi
  done
  for pid in "$frontend_pid" "$backend_pid" "$redis_pid"; do
    if [[ -n "$pid" ]]; then wait "$pid" 2>/dev/null || true; fi
  done
  rm -rf -- "$RUN_DIR"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

rsync -a --exclude='.git' --exclude='.env*' --exclude='.venv' --exclude='node_modules' \
  --exclude='dist' --exclude='__pycache__' --exclude='.pytest_cache' \
  --exclude='/python-impl/data' --exclude='/python-impl/vector_store' \
  --exclude='/python-impl/*.db' --exclude='/logs' --exclude='/run' "$ROOT/" "$RUN_DIR/project/"
ln -s "$ROOT/frontend-design/node_modules" "$RUN_DIR/project/frontend-design/node_modules"
mkdir -p "$RUN_DIR/project/python-impl/data" "$RUN_DIR/project/python-impl/vector_store" "$RUN_DIR/cache"

if command -v redis-server >/dev/null 2>&1; then
  redis-server --bind 127.0.0.1 --port "$REDIS_PORT" --save '' --appendonly no --dir "$RUN_DIR" >"$RUN_DIR/redis.log" 2>&1 &
  redis_pid=$!
else
  echo "redis-server not found: using the application's in-memory fallback."
fi

JWT_VALUE="$("$PYTHON_BIN" -c 'import secrets; print(secrets.token_urlsafe(48))')"
(
  cd "$RUN_DIR/project/python-impl"
  exec env -i PATH="$PATH" TMPDIR="$RUN_DIR" XDG_CACHE_HOME="$RUN_DIR/cache" HF_HUB_CACHE="$RUN_DIR/cache/models" \
    PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 \
    JWT_SECRET_KEY="$JWT_VALUE" EMBEDDING_PROVIDER=fake \
    REDIS_URL="redis://127.0.0.1:$REDIS_PORT/0" \
    JACKYUN_STATE_DIR="$RUN_DIR/project/python-impl/data/jackyun" \
    JACKYUN_MODEL_DIR="${JACKYUN_MODEL_DIR:-}" \
    "$PYTHON_BIN" -m uvicorn api.main:app --host 127.0.0.1 --port "$BACKEND_PORT"
) >"$RUN_DIR/backend.log" 2>&1 &
backend_pid=$!
(
  cd "$RUN_DIR/project/frontend-design"
  exec env -i PATH="$PATH" TMPDIR="$RUN_DIR" XDG_CACHE_HOME="$RUN_DIR/cache" \
    VITE_API_PROXY_TARGET="http://127.0.0.1:$BACKEND_PORT" \
    node node_modules/vite/bin/vite.js --host 127.0.0.1 --port "$FRONTEND_PORT" --strictPort
) >"$RUN_DIR/frontend.log" 2>&1 &
frontend_pid=$!

for _ in $(seq 1 60); do
  if curl -fsS -m 2 "http://127.0.0.1:$BACKEND_PORT/health" >/dev/null 2>&1 && \
     curl -fsS -m 2 "http://127.0.0.1:$FRONTEND_PORT/" >/dev/null 2>&1; then
    echo "Ready: http://127.0.0.1:$FRONTEND_PORT  (backend :$BACKEND_PORT)"
    echo "Temporary logs: $RUN_DIR/backend.log and $RUN_DIR/frontend.log"
    echo "Temporary data and settings are deleted when you press Ctrl-C."
    wait "$backend_pid"
    exit $?
  fi
  if ! kill -0 "$backend_pid" 2>/dev/null || ! kill -0 "$frontend_pid" 2>/dev/null; then break; fi
  sleep 1
done
echo "Startup failed. Backend and frontend logs:" >&2
tail -n 40 "$RUN_DIR/backend.log" "$RUN_DIR/frontend.log" >&2
exit 1
