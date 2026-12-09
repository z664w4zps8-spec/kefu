#!/bin/bash
# 容器/实例重启后自动拉起：redis + nginx + 后端
sleep 5
redis-server --daemonize yes 2>/dev/null || true
if ! pgrep -x nginx >/dev/null 2>&1; then
  nginx 2>/dev/null || true
fi
if ! pgrep -f "uvicorn api.main:app" >/dev/null 2>&1; then
  cd /opt/kefu/python-impl || exit 0
  mkdir -p /opt/kefu/logs /opt/kefu/run
  nohup .venv/bin/uvicorn api.main:app \
    --host 127.0.0.1 --port 8000 \
    --proxy-headers --forwarded-allow-ips=127.0.0.1 \
    > /opt/kefu/logs/backend.log 2>&1 &
  echo $! > /opt/kefu/run/backend.pid
fi
