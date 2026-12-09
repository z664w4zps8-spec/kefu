#!/bin/bash
# 重启后端 + 重载 nginx（适用于无 systemd 的容器实例）
set -u
ROOT=/opt/kefu
mkdir -p "$ROOT/logs" "$ROOT/run"

if [ -f "$ROOT/run/backend.pid" ]; then
  kill "$(cat "$ROOT/run/backend.pid")" 2>/dev/null || true
fi
pkill -f "uvicorn api.main:app" 2>/dev/null || true
sleep 1

cd "$ROOT/python-impl" || exit 1
nohup .venv/bin/uvicorn api.main:app \
  --host 127.0.0.1 --port 8000 \
  --proxy-headers --forwarded-allow-ips=127.0.0.1 \
  > "$ROOT/logs/backend.log" 2>&1 &
echo $! > "$ROOT/run/backend.pid"

if nginx -t >/dev/null 2>&1; then
  nginx -s reload 2>/dev/null || nginx
fi

for _ in $(seq 1 30); do
  curl -fsS -m 2 http://127.0.0.1:8000/health >/dev/null 2>&1 && break
  sleep 1
done

echo "backend pid: $(cat "$ROOT/run/backend.pid")"
curl -s -m 3 http://127.0.0.1:8000/health; echo
curl -s -o /dev/null -w "frontend: HTTP %{http_code}\n" http://127.0.0.1/
