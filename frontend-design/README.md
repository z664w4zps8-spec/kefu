# 客服助手 — 前端

React 19 + Vite 6 + Ant Design 5 + TailwindCSS 3.4 的管理端，对接统一响应 `{code,message,data}`。

## 技术栈

| 类别 | 技术 |
|------|------|
| UI | React 19 + Ant Design 5 + TailwindCSS 3.4 |
| 构建 | Vite 6 |
| 状态 | Zustand + TanStack Query v5 |
| 动画 / 图表 | Framer Motion / ECharts |
| 路由 | React Router v7 |
| HTTP | Axios（`api/client.ts` 自动 unwrap `data`） |

## 功能模块

| 模块 | 说明 |
|------|------|
| 登录 / 注册 | JWT；默认 `admin` / `admin123` |
| 个人资料 | 顶栏入口：显示名、改密 |
| 对话中心 | SSE 流式文本对话、会话列表 |
| 监控面板 | `/api/metrics` 看板数据 |
| 知识库 | 文档 CRUD + 检索 |
| A/B 实验 | 创建、启停、分桶、对比 |
| 会话回放 | Agent 链路时间线 |
| MCP 工具 | 列表、调用、调用日志 |
| 审计日志 | 合规/操作审计（需 admin） |
| 系统设置 | 运行时配置读写 |

对话页底栏已去掉不可靠的语音/图片入口；多模态仍由后端 `/api/multimodal/*` 提供，可用 curl 或后续单独接入。

## 快速开始

```bash
npm install
npm run dev          # 默认 http://localhost:5173
npm run build
npm run preview
```

## 后端对接

开发时 Vite 将 `/api` 代理到 `http://localhost:8000`（Python）：

```ts
// vite.config.ts
server: {
  proxy: {
    '/api': { target: 'http://localhost:8000', changeOrigin: true },
  },
},
```

先启动 Python：

```bash
cd ../python-impl
python -m api.main
```

默认只连接 Python 后端；Vite 代理 `/api` 到 `http://localhost:8000`。

## 项目结构

```
frontend-design/
├── vite.config.ts
├── package.json
└── src/
    ├── main.tsx
    ├── App.tsx
    ├── router/
    ├── api/              # Axios + unwrap
    ├── services/         # 按域拆分的 API 调用
    ├── components/Layout/  # 含 ProfileModal、顶栏搜索/通知/帮助
    ├── pages/
    │   ├── Login/
    │   ├── Chat/
    │   ├── Dashboard/
    │   ├── Knowledge/
    │   ├── Experiment/
    │   ├── Replay/
    │   ├── Tools/
    │   ├── Audit/
    │   └── Settings/
    ├── store/
    ├── hooks/
    └── styles/
```

## 设计约定

- 主色：`#3b82f6`（Blue-500）
- 中性：Slate（surface-50 ~ surface-900）
- 字体：Inter（正文）+ JetBrains Mono（代码）
- 圆角：8 / 12 / 16 px
