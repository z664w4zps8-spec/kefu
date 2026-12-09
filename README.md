# 客服助手 — 代码目录

v1.1.1 的默认应用是客服助手，使用 React 页面和内置售前知识的 Python 后端。

## 架构概览

```
用户消息 → Supervisor（LangGraph）
  → IntentRouter → knowledge / action / handoff / unsafe
  → Guardrail（PII、凭据、绝对承诺、越权操作）
  → 最终回复
```

| 组件 | 职责 |
|---|---|
| Supervisor | LangGraph 编排、会话状态、结果汇总 |
| IntentRouter | 规则路由：知识 / 实时数据 / 转人工 / 拒绝 |
| KnowledgeAgent | 调用已发布知识库，拿证据与引用 |
| AnswerComposer | 证据/模型答复组织，保留 citations 与 answer_mode |
| ActionAgent | 实时业务数据边界，不伪造订单/库存 |
| HandoffAgent | 技能组、优先级、上下文工单 |
| Guardrail | ERP 合规检查与 PII 脱敏 |

## Agent 编排（v1.1.1）

```
IntentRouter（规则优先）→ knowledge / action / handoff / unsafe
knowledge  → KnowledgeAgent（检索证据）→ AnswerComposer（组织答复）
action     → ActionAgent（实时业务数据边界，不伪造数据）
handoff    → HandoffAgent（技能组 / 优先级 / 上下文工单）
unsafe     → 凭据与他人数据请求直接拒绝
→ Guardrail（PII、凭据、绝对承诺、越权操作）→ 最终回复
```

- `IntentRouter` 不调用模型，避免每轮增加延迟；知识层的售前/商务/范围策略仍由 `jackyun_rag` 负责。
- 知识检索前做 ERP 同义词规范化（单子→销售订单、老货→期初库存、点数→盘点等），只扩展检索词，原问题仍用于路由和回答，零额外模型调用。
- 业务数据在未接入 ERP 接口前只给查询路径和转人工，不返回 mock 订单。
- `CHANGELOG.md` 仅本地留档，不再入库。

## 目录

| 目录 | 说明 | 默认端口 |
|------|------|----------|
| [python-impl/](./python-impl/README.md) | LangGraph + FastAPI（前端默认后端） | 8000 |
| [frontend-design/](./frontend-design/README.md) | React 管理端（Vite 代理 `/api`） | 5173 |

## 快速启动

### Docker Compose

```bash
cd code
cp .env.example .env   # 填入 OPENAI_API_KEY

# 默认：Redis + Python（前端联调）
docker compose up -d --build

# 可选：启动 Jaeger
docker compose --profile observability up -d --build
```

| 服务 | 地址 | Profile |
|------|------|---------|
| Python | http://localhost:8000/docs | （默认） |
| Jaeger | http://localhost:16686 | `observability` |
| Redis | localhost:6379 | （默认） |

数据目录已挂卷（SQLite / users / 向量索引）。不含前端，管理端仍本地 `npm run dev`。

### 本地联调（推荐）

```bash
# 终端 1：Python
cd python-impl && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && cp .env.example .env
python -m api.main

# 终端 2：前端
cd frontend-design && npm install && npm run dev
# 浏览器打开 Vite 提示的地址（默认 http://localhost:5173）
# 默认账号 admin / admin123
```


## 统一 API 契约

成功/失败均包一层：

```json
{ "code": 0, "message": "ok", "data": { } }
```

`code !== 0` 时 `data` 多为 `null`，`message` 为错误说明。前端 `api/client.ts` 会 unwrap `data`。

### 核心端点

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/chat` | POST | 同步聊天 |
| `/api/chat/stream` | POST | SSE 流式（含 token 等事件） |
| `/api/history/{session_id}` | GET | 对话历史 |
| `/api/sessions` | GET / DELETE | 会话列表 / 删除 |
| `/api/auth/login` | POST | 登录 |
| `/api/auth/register` | POST | 注册 |
| `/api/auth/me` | GET | 当前用户 |
| `/api/auth/profile` | PUT | 更新资料 |
| `/api/auth/change-password` | POST | 改密 |
| `/api/kb/documents` | CRUD | 浏览知识和暂存变更 |
| `/api/kb/upload`、`/api/kb/search` | POST | 暂存文件内容、检索已发布知识 |
| `/api/kb/status` | GET | 知识版本与草稿数量 |
| `/api/kb/publish`、`/api/kb/discard`、`/api/kb/rollback` | POST | 管理员发布、放弃草稿、回滚 |
| `/api/tools` | GET | 工具列表 |
| `/api/tools/call` | POST | 调用：`{"name","arguments"}` |
| `/api/tools/logs` | GET | 工具调用日志 |
| `/api/experiments` | * | A/B 实验生命周期与对比 |
| `/api/multimodal/*` | POST | 转写 / 识图 / 语音聊天 / 图片聊天 |
| `/api/replay/sessions` | GET | 会话回放 |
| `/api/metrics` | GET | 看板指标（含 overview 字段） |
| `/api/audit/logs` | GET | 审计（需 admin） |
| `/health` 或 `/api/health/*` | GET | 存活/就绪 |

### 聊天示例

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <token>" \
  -d '{"message": "库存盘点怎么操作？"}'
```

### 工具调用示例

```bash
curl -X POST http://localhost:8000/api/tools/call \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <token>" \
  -d '{"name": "knowledge_search", "arguments": {"query": "库存盘点怎么操作？"}}'
```

## 环境变量

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `OPENAI_API_KEY` | LLM API 密钥 | 无 |
| `OPENAI_BASE_URL` | API 端点 | `https://api.openai.com/v1` |
| `MODEL_NAME` | 模型名 | `gpt-4o` |
| `REDIS_URL` | Redis（Python/Go） | `redis://localhost:6379/0` |
| `OTEL_SERVICE_NAME` | 追踪服务名 | 各实现自定 |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP | `http://localhost:4317` |

## 项目结构

```
code/
├── docker-compose.yml          # Redis + Python + Jaeger（可选）
├── python-impl/                # LangGraph + FastAPI
├── frontend-design/            # React 管理端
└── deploy/                     # 部署与隔离试用脚本
```

Python 内部目录与启动细节见 [python-impl/README.md](./python-impl/README.md)。

## 本地隔离试用

Python 服务内置售前知识检索，不需要另起 RAG 服务。它使用随代码交付的知识快照；不能查询或修改客户 ERP 实时数据。默认可在没有大模型文件的情况下使用词法检索；可选稠密检索需另行准备固定版本的 BGE-M3 模型和依赖。

首次准备 Python 3.12、Node.js 与 npm 后，在仓库根目录安装：

```bash
python3.12 -m venv python-impl/.venv
python-impl/.venv/bin/pip install -r python-impl/requirements-local.txt
cd frontend-design && npm ci && cd ..
```

运行 `bash deploy/run-isolated.sh` 可在临时副本启动后端 `127.0.0.1:18000` 和前端 `127.0.0.1:15173`。使用仅供本机试用的初始管理员账户 `admin`（密码 `admin123`）登录。试用脚本不读取已有 `.env` 或业务数据，退出时清理临时数据。按 Ctrl-C 停止。端口可用 `BACKEND_PORT`、`FRONTEND_PORT` 和 `REDIS_PORT` 覆盖，`PYTHON_BIN` 可指定已准备的 Python 环境。若本机没有安装 `redis-server`，会话使用内存存储。持久部署应配置独立的 JWT 密钥与账号密码。

文字问答无需配置生成模型；已配置可用的生成模型时，普通资料问答可基于检索证据生成并校验答复。缺少 Key、模型调用失败或结果未通过校验时，系统回退到证据答复或说明资料不足；特殊边界问题使用规则处理。页面展示答复模式，引用应结合原文核对。

对话、会话历史和工具接口需要登录，知识库发布需要管理员权限。新增资料支持 PDF、Markdown 和 TXT，发布后供对话、知识搜索和 MCP 知识工具共同使用。检索使用随仓库交付的知识快照，知识资料的原始采集文件与独立项目可继续保留。

若需本地稠密检索，可在同一 Python 环境安装 `python-impl/requirements-rag-dense.txt`，并使用 `JACKYUN_MODEL_DIR` 指向已准备好的 `BAAI/bge-m3` 模型快照（修订 `5617a9f61b028005a4858fdac845db406aefb181`）。模型依赖和文件须分别准备；离线部署需提前提供，不会自动下载。缺少依赖或模型时降级为词法检索。

持久运行时，`JACKYUN_STATE_DIR` 可指定知识库状态目录，默认 `python-impl/data/jackyun`；应与数据库、配置一并备份，切换代码版本时也要核对知识快照及状态。开发测试依赖可另安装 `python-impl/requirements-test.txt`。

## Git 部署流程

- `main` 为生产分支：本地测试通过后推送，服务器再拉取。
- 服务器仓库位于 `/opt/kefu`，更新并重启：

```bash
bash /opt/kefu/deploy/deploy.sh
```

该脚本会 `git fetch` + `reset --hard`，按需安装 Python 依赖、构建前端，最后重启并做健康检查。它会覆盖服务器上已跟踪文件的本地修改；失败时会重置代码并重启，但不保证恢复依赖和前端构建产物。部署前应核对服务器修改、备份数据与配置，并准备完整回滚方案。

回滚到任意历史版本（每次发布打 tag）：

```bash
bash /opt/kefu/deploy/deploy.sh v1.0.0
```

- 以下内容**不入库**，每台环境各自保留：`.env`、`python-impl/data/`、`python-impl/vector_store/`、`.venv`、`node_modules`、`dist`。
- 前端构建用 `npm run build`（含 TypeScript 检查）；只想快速出包时可用 `./node_modules/.bin/vite build`。
- 首次部署、nginx / systemd 配置见 `deploy/DEPLOY.md`。
