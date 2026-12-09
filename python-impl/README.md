# Python 实现 — LangGraph + FastAPI

基于 LangGraph StateGraph 的 ERP 客服后端。**前端默认对接本服务（:8000）**，契约以此为准。

## 技术栈

| 组件 | 技术 |
|------|------|
| Agent编排 | LangGraph StateGraph + MemorySaver |
| HTTP | FastAPI + Uvicorn |
| LLM | LangChain ChatOpenAI (lazy import) |
| 向量检索 | FAISS |
| 短期记忆 | Redis (aioredis) |
| 长期记忆 | FAISS + sentence-transformers |
| 数据库 | SQLAlchemy 2.0 (async) + Alembic + SQLite/PostgreSQL |
| 认证 | JWT (python-jose) + bcrypt；用户可落盘 `data/users.json` |
| 响应格式 | `{code, message, data}`（`api/response.py`） |
| 限流 | slowapi |
| 熔断 | pybreaker |
| 追踪 | OpenTelemetry + Jaeger + LangSmith |
| 指标 | Prometheus + Grafana |
| 工具 | MCP 语义（HTTP `/api/tools`；`call` 体为 `name` + `arguments`） |
| 评估 | A/B 实验 + 质量评估 |

## 快速开始

### 虚拟环境配置

```bash
# 创建虚拟环境
python -m venv .venv

# 激活虚拟环境
# macOS / Linux
source .venv/bin/activate
# Windows
.venv\Scripts\activate

# 升级 pip
pip install --upgrade pip
```

### 启动服务

```bash
# 安装依赖
pip install -r requirements.txt

# 配置环境变量
cp .env.example .env
# 编辑 .env 填入 OPENAI_API_KEY（或 DASHSCOPE_API_KEY）

# 初始化数据库
alembic upgrade head

# 方式一：直接运行（开发模式，内置 reload）
python -m api.main

# 方式二：使用 uvicorn 启动（推荐生产环境）
uvicorn api.main:app --host 0.0.0.0 --port 8000

# 方式三：uvicorn + 多 worker（生产高并发）
uvicorn api.main:app --host 0.0.0.0 --port 8000 --workers 4

# 方式四：uvicorn + 热重载（开发调试）
uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
```

> 服务启动后访问 http://localhost:8000/docs 查看 Swagger UI。  
> 默认账号：`admin` / `admin123`。联调前端见 `../frontend-design/README.md`。

### 常用 uvicorn 参数

| 参数 | 说明 |
|------|------|
| `--host` | 绑定地址，默认 `127.0.0.1`，对外服务用 `0.0.0.0` |
| `--port` | 绑定端口，默认 `8000` |
| `--workers` | 工作进程数，建议设置为 CPU 核心数 |
| `--reload` | 代码变更自动重载（仅开发环境） |
| `--log-level` | 日志级别：`debug` / `info` / `warning` / `error` |
| `--access-log` | 启用/禁用访问日志 |
| `--ssl-keyfile` / `--ssl-certfile` | 启用 HTTPS |

### 运行测试

```bash
# 安装开发依赖
pip install -r requirements-dev.txt

# 运行全部测试（Mock LLM，无需 OPENAI_API_KEY）
pytest

# 运行指定模块测试
pytest tests/test_embedding.py -v

# 查看覆盖率
pytest --cov=. --cov-report=html
```

## 项目结构

```
python-impl/
├── agents/                     # Agent实现
│   ├── supervisor.py           # Supervisor编排Agent（StateGraph核心）
│   ├── intent_router.py        # 意图路由Agent
│   ├── knowledge_rag.py        # RAG知识检索Agent
│   ├── ticket_handler.py       # 工单处理Agent
│   ├── compliance_checker.py   # 合规审查Agent
│   ├── handoff_agent.py        # 转人工Agent
│   ├── rag_enhanced.py         # 增强版RAG（查询改写+重排序）
│   └── llm.py                  # LLM懒加载工具（避免FAISS/PyTorch冲突）
├── memory/                     # 三层记忆系统
│   ├── working_memory.py       # 工作记忆（进程内存）
│   ├── short_term.py           # 短期记忆（Redis，30min TTL）
│   ├── long_term.py            # 长期记忆（FAISS向量库）
│   ├── vector_store.py         # 向量存储抽象层
│   └── embedding.py            # Embedding提供者（OpenAI/sentence-transformers）
├── mcp/                        # MCP工具协议
│   ├── mcp_server.py           # 工具注册与调用
│   └── tools/                  # 工具定义目录
├── api/                        # FastAPI 接口层
│   ├── main.py                 # REST + SSE
│   ├── response.py             # 统一 {code,message,data}
│   ├── auth.py                 # JWT + 用户（注册/资料/改密）
│   ├── dependencies.py
│   ├── rate_limit.py
│   ├── audit.py
│   ├── metrics.py
│   ├── tenant.py
│   ├── admin.py                # 运行时配置
│   ├── knowledge.py
│   ├── experiment.py
│   ├── session_replay.py
│   └── multimodal.py
├── db/                         # 数据库
│   ├── models.py               # SQLAlchemy模型
│   ├── session.py              # 数据库会话管理
│   └── repository/             # 数据仓库层
├── alembic/                    # 数据库迁移
│   ├── env.py                  # 迁移环境配置
│   └── versions/               # 迁移版本
├── evaluation/                 # 评估框架
│   ├── experiment.py           # A/B实验框架
│   ├── quality.py              # 质量评估器（LLM-as-Judge）
│   └── prompt_manager.py       # 提示词管理
├── tracing/                    # 可观测性
│   ├── otel_config.py          # OpenTelemetry配置 + Agent装饰器
│   └── langsmith_tracing.py    # LangSmith追踪
├── monitoring/                 # 监控配置
│   ├── grafana_dashboard.json  # Grafana仪表盘（9面板）
│   └── alerting_rules.yml      # 告警规则（5组18条）
├── tests/                      # 测试
├── requirements.txt
├── requirements-dev.txt
├── pytest.ini
├── Dockerfile
├── alembic.ini
└── .env.example
```

## 核心特性

### Supervisor编排

LangGraph StateGraph：

```python
graph.add_edge("supervisor_route", "intent_router")
graph.add_conditional_edges(
    "intent_router",
    route_erp,
    {
        "knowledge_rag": "knowledge_rag",
        "action_agent": "action_agent",
        "ticket_handler": "ticket_handler",
        "unsafe_response": "unsafe_response",
    },
)
graph.add_edge("knowledge_rag", "reply_agent")
graph.add_edge("reply_agent", "compliance_check")
graph.add_edge("action_agent", "compliance_check")
graph.add_edge("ticket_handler", "compliance_check")
graph.add_edge("unsafe_response", "compliance_check")
graph.add_edge("compliance_check", "synthesize")
```

`supervisor_route` 读工作记忆并注入 `sub_results["_wm_context"]`；`intent_router` 用规则路由写入 `state.intent`，并把本轮实体合并到工作记忆。

### 工作记忆激活

工作记忆在单次请求内维护跨轮状态，通过 `sub_results["_wm_context"]` 通道注入 AgentState：

| 字段 | 写入时机 | 消费者 |
|------|---------|--------|
| `last_intent` | `intent_router_node` 完成后 | 路由与调试 |
| `accumulated_entities` | 每轮实体合并（新覆盖旧） | 会话实体补全与转人工上下文 |
| `turn_count` | 每轮递增 | 监控/调试 |

请求结束时 `api/main.py` 调用 `export_for_persistence` 将工作记忆快照持久化到短期记忆。

### 知识检索管线

1. ERP 同义词规范化（单子→销售订单、老货→期初库存、点数→盘点等），只扩展检索词
2. 词法/BM25 检索 + 可选 BGE-M3 稠密检索
3. 候选重排与证据选择（最多 5 条）
4. 证据模式直接组织答复；配置模型时基于证据生成并校验，未通过则回退证据
5. 输出 citations、answer_mode、knowledge_version

### 合规与输出护栏

1. **规则引擎**（<2ms）：PII、API Key/密码、绝对化承诺、越权数据操作、内部信息
2. **可选 LLM 复核**：默认关闭，规则优先
3. 高风险直接拦截；PII 自动脱敏

### MCP工具

已注册工具：
- `order_query` — 订单查询（mock / real）
- `ticket_create` — 工单创建
- `knowledge_search` — 知识检索
- `risk_check` — 操作风险检查

### 认证与授权

- JWT Token 认证
- 角色：admin / agent / viewer
- bcrypt 密码哈希；支持注册、改资料、改密
- ContextVar 租户隔离
- 统一 JSON 信封：成功 `code=0`，业务数据在 `data`

### 限流与熔断

- slowapi 基于 IP 的滑动窗口限流
- pybreaker 熔断器保护外部服务调用
- 可配置的多级限流策略

### 会话回放

- 自动记录每次会话的完整 Agent 调用链路
- 事件时间线：agent_start / tool_call / agent_end / compliance_check
- JSON 导出 + 逐步回放可视化

### A/B 实验

- 多臂设计（对照组 + 多个实验组）
- 流量分配与指标采集
- 统计显著性检验（t-test）
- 状态：draft → running → paused → completed

### 多模态输入

- Whisper 转写、Vision 识图，以及 `voice-chat` / `image-chat` HTTP 端点
- 管理端对话页当前仅文本 SSE；多模态走 `/api/multimodal/*`

### 监控与告警

- **Prometheus 指标**：请求量、延迟、Token使用、合规拦截率
- **Grafana 仪表盘**：9个面板覆盖 HTTP/Agent/业务/资源
- **告警规则**：5组18条规则（可用性/延迟/业务/MCP/资源）

### 评估

- **质量评估**：LLM-as-Judge（准确性/完整性/安全性/友好度）
- **提示词管理**：版本化模板 + 实验关联
- **A/B 测试**：实验生命周期 + 统计分析

## API接口

响应体统一为 `{ "code": 0, "message": "ok", "data": ... }`（错误时 `code` 非 0）。

### 对话

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/chat` | POST | 同步聊天 |
| `/api/chat/stream` | POST | SSE 流式（含 token 等事件） |
| `/api/history/{session_id}` | GET | 对话历史 |
| `/api/sessions` | GET | 会话列表 |
| `/api/sessions/{session_id}` | DELETE | 删除会话 |

### 认证

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/auth/register` | POST | 注册 |
| `/api/auth/login` | POST | 登录 |
| `/api/auth/me` | GET | 当前用户 |
| `/api/auth/profile` | PUT | 更新资料（如显示名） |
| `/api/auth/change-password` | POST | 修改密码 |
| `/api/auth/users` | POST | 管理员创建用户 |

### 知识库

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/knowledge/documents` | GET / POST | 列表 / 新增 |
| `/api/knowledge/documents/{id}` | PUT / DELETE | 更新 / 删除 |
| `/api/knowledge/search` | POST | 语义搜索 |
| `/api/knowledge/rebuild` | POST | 重建索引 |
| `/api/knowledge/upload` | POST | 上传 |

### MCP 工具

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/tools` | GET | 工具列表 |
| `/api/tools/call` | POST | `{"name","arguments"}` |
| `/api/tools/logs` | GET | 调用日志 |

### A/B 实验

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/experiments` | GET / POST | 列表 / 创建 |
| `/api/experiments/{id}` | GET | 详情 |
| `/api/experiments/{id}/start` | POST | 启动 |
| `/api/experiments/{id}/pause` | POST | 暂停 |
| `/api/experiments/{id}/stop` | POST | 停止 |
| `/api/experiments/{id}/assign` | POST | 分桶 |
| `/api/experiments/{id}/record` | POST | 记指标 |
| `/api/experiments/{id}/comparison` | GET | 对比 |

### 会话回放

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/replay/sessions` | GET | 列表 |
| `/api/replay/sessions/{id}` | GET | 详情 |
| `/api/replay/sessions/{id}/timeline` | GET | 时间线 |
| `/api/replay/sessions/{id}/export` | GET | JSON 导出 |
| `/api/replay/sessions/{id}` | DELETE | 删除 |

### 多模态

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/multimodal/transcribe` | POST | 语音转文字 |
| `/api/multimodal/understand-image` | POST | 图片理解（`/understand` 别名） |
| `/api/multimodal/voice-chat` | POST | 语音聊天（`/voice_chat` 别名） |
| `/api/multimodal/image-chat` | POST | 图片聊天（`/image_chat` 别名） |

### 系统

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/metrics` | GET | 看板指标 |
| `/api/runtime/info` | GET | 运行信息 |
| `/api/audit/logs` | GET | 审计（admin） |
| `/api/admin/settings` | * | 运行时配置（admin） |
| `/health`、`/health/live`、`/health/ready` | GET | 健康检查 |

## 测试

```bash
# 基础对话测试
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"user_id": "user_001", "message": "库存盘点怎么操作？"}'

# 登录获取 Token
curl -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username": "admin", "password": "admin123"}'

# 带认证的请求
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <token>" \
  -d '{"user_id": "user_001", "message": "我想查询订单状态"}'
```

## 配置

### 环境变量

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `OPENAI_API_KEY` | LLM API Key | - |
| `OPENAI_BASE_URL` | OpenAI 兼容端点 | `https://api.openai.com/v1` |
| `MODEL_NAME` | 对话模型 | `gpt-4o` |
| `REDIS_URL` | Redis | `redis://localhost:6379/0` |
| `DATABASE_URL` | 数据库 | `sqlite+aiosqlite:///./data/smart_cs.db` |
| `FAISS_INDEX_PATH` | FAISS 索引 | `./vector_store/faiss_index` |
| `EMBEDDING_PROVIDER` | Embedding | `fake` |
| `JWT_SECRET_KEY` | JWT 签名密钥 | - |
| `MCP_TOOLS_MODE` | 工具模式 mock/real | `mock` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP（空则关闭导出） | 空 |
| `EXPERIMENT_STORE_PATH` | A/B 实验落盘 | `./data/experiments.json` |
| `REPLAY_STORE_PATH` | 回放落盘 | `./data/replays.json` |

完整变量见 `.env.example`。Docker Compose 使用上级 `code/.env.example`。

## Docker

```bash
docker build -t smart-cs-python .
docker run -p 8000:8000 --env-file .env smart-cs-python
```

推荐在 `code/` 下用 Compose（默认即起本服务 + Redis）：

```bash
cd ..
cp .env.example .env   # 填 OPENAI_API_KEY
docker compose up -d --build
```

## 数据库迁移

```bash
# 初始化 Alembic（首次）
alembic init alembic

# 创建迁移
alembic revision --autogenerate -m "add new table"

# 执行迁移
alembic upgrade head

# 回滚
alembic downgrade -1
```
