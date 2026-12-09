#!/bin/bash
# 服务器更新/回滚：从 GitHub 拉取指定分支或标签，按需装依赖/构建前端，然后重启并做健康检查
# 用法：
#   bash deploy/deploy.sh              # 部署 origin/main（默认）
#   bash deploy/deploy.sh v1.0.0       # 回滚/部署到某个 tag
#   bash deploy/deploy.sh origin/main  # 指定远端分支
set -euo pipefail

ROOT=/opt/kefu
cd "$ROOT"

REF="${1:-origin/main}"

OLD=$(git rev-parse HEAD)
echo "==> git fetch --tags --prune origin"
git fetch --tags --prune origin
git reset --hard "$REF"
NEW=$(git rev-parse HEAD)
echo "    ref=${REF}  ${OLD:0:8} -> ${NEW:0:8}"

CHANGED=$(git diff --name-only "$OLD" "$NEW" || true)

if echo "$CHANGED" | grep -qE '^python-impl/(requirements\.txt|requirements-local\.txt)$'; then
  echo "==> 安装 Python 依赖"
  python-impl/.venv/bin/pip install -r python-impl/requirements-local.txt \
    -i https://pypi.tuna.tsinghua.edu.cn/simple
fi

if echo "$CHANGED" | grep -qE '^frontend-design/'; then
  echo "==> 构建前端"
  cd frontend-design
  if [ ! -d node_modules ] || echo "$CHANGED" | grep -qE '^frontend-design/package(-lock)?\.json$'; then
    npm ci --no-audit --no-fund
  fi
  ./node_modules/.bin/vite build
  cd "$ROOT"
fi

echo "==> 重启服务"
bash deploy/restart.sh

if ! curl -fsS -m 5 http://127.0.0.1:8000/health >/dev/null; then
  echo "!! 健康检查失败，回滚到 ${OLD:0:8}"
  git reset --hard "$OLD"
  bash deploy/restart.sh
  exit 1
fi
echo "OK: $(curl -s -m 5 http://127.0.0.1:8000/health)"
