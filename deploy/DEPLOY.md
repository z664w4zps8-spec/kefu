# 云服务器部署指南（智能客服多 Agent 系统）

> 目标目录：`/opt/kefu`　| 对外入口：`http://<公网IP>/`　| 默认账号：`admin / admin123`

## 0. 包内结构

```
kefu/
├── python-impl/            # 后端（已含 .env 与 requirements-local.txt）
├── frontend-design/dist/   # 已构建好的前端静态文件
├── deploy/                 # nginx 配置 / 启停脚本 / systemd 单元
└── README.md
```

## 1. 解压

```bash
mkdir -p /opt
unzip -q ~/kefu-deploy.zip -d /opt
ls /opt/kefu
```

## 2. 系统依赖

```bash
apt-get update
apt-get install -y nginx unzip curl redis-server
redis-server --daemonize yes || true
redis-cli ping
```

> 容器实例没有 systemd 也没关系，redis/nginx 都可以手动启动。

## 3. Python 环境

```bash
cd /opt/kefu/python-impl
python3 -V                       # 需要 3.10+，本项目在 3.12 验证
python3 -m venv .venv
.venv/bin/pip install -U pip -i https://pypi.tuna.tsinghua.edu.cn/simple
.venv/bin/pip install -r requirements-local.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
mkdir -p data vector_store
chmod 600 .env
```

> `requirements-local.txt` 已去掉 `sentence-transformers`（本部署用 `EMBEDDING_PROVIDER=fake`，无需 PyTorch）。

## 4. 启动后端

```bash
cd /opt/kefu/python-impl
nohup .venv/bin/uvicorn api.main:app \
  --host 127.0.0.1 --port 8000 \
  --proxy-headers --forwarded-allow-ips=127.0.0.1 \
  > /opt/kefu/logs/backend.log 2>&1 &
echo $! > /opt/kefu/run/backend.pid

sleep 12
curl -s http://127.0.0.1:8000/health
tail -n 30 /opt/kefu/logs/backend.log
```

## 5. nginx

```bash
cp /opt/kefu/deploy/nginx-kefu.conf /etc/nginx/conf.d/kefu.conf
rm -f /etc/nginx/sites-enabled/default
nginx -t
nginx -s reload 2>/dev/null || nginx
curl -sI http://127.0.0.1/ | head -3
curl -s http://127.0.0.1/api/metrics | head -c 120
```

## 6. 放行端口

在云厂商控制台 → **外网防火墙 / 安全组** 添加入站规则：

| 端口 | 协议 | 用途 |
|------|------|------|
| 80 | TCP | 网站入口 |
| 443 | TCP | HTTPS（可选，需域名证书） |
| 8000 | TCP | 仅调试时临时开放，正式环境建议关闭 |

## 7. 验证

浏览器打开 `http://<公网IP>/` → 用 `admin / admin123` 登录 → 对话中心发一条消息，应能看到 Agent 过程与逐段回复。

## 8. 日常运维

```bash
# 从 GitHub 更新到最新 main
bash /opt/kefu/deploy/deploy.sh

# 回滚到历史 tag（如 v1.0.0）
bash /opt/kefu/deploy/deploy.sh v1.0.0

# 重启（改完代码/配置后）
bash /opt/kefu/deploy/restart.sh

# 看日志
tail -f /opt/kefu/logs/backend.log

# 停止
bash /opt/kefu/deploy/stop.sh

# 后端健康
curl -s http://127.0.0.1:8000/health
```

## 9. 可选：systemd 托管（有 systemd 的服务器）

```bash
cp /opt/kefu/deploy/kefu.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now kefu
systemctl status kefu --no-pager
```

## 10. 常见问题

| 现象 | 处理 |
|------|------|
| 浏览器打不开 | 检查防火墙 80 端口；`curl -I http://127.0.0.1` 是否 200 |
| 页面能开但接口 502 | 后端没起来：`tail -n 100 /opt/kefu/logs/backend.log` |
| 登录 401/500 | 确认 `.env` 的 `JWT_SECRET_KEY` 非空；删掉 `python-impl/data/users.json` 可重置默认账号 |
| 对话报 401/超时 | `.env` 中 `OPENAI_API_KEY`/`OPENAI_BASE_URL`/`MODEL_NAME` 是否正确 |
| 流式变成一次性返回 | nginx 是否用了本包配置（`proxy_buffering off`） |
| pip 安装慢 | 已用清华镜像；可改阿里云 `https://mirrors.aliyun.com/pypi/simple` |

## 11. 安全提醒

- `.env` 内有真实大模型 Key，权限保持 `600`，不要提交到仓库；v1.0.1 起也可在「系统设置 → 模型配置」在线修改（会写回本机 `.env`，接口不回传明文）。
- 部署完成后删除服务器上的 `kefu-deploy.zip`。
- 当前 `/api/chat` 未强制鉴权，公网长期运行建议加网关鉴权或补 JWT 依赖。
- SQLite 数据在 `python-impl/data/`，定期备份该目录。
