"""
MCP 工具实现 — 真实 HTTP 调用

环境变量（服务地址）：
- ORDER_SERVICE_URL（订单中心）
- TICKET_SERVICE_URL（工单系统）
- KNOWLEDGE_SERVICE_URL（知识库）
- RISK_SERVICE_URL（操作风险服务）
- MCP_TOOLS_MODE = real | mock（默认 mock，保持向后兼容）
"""

from mcp.tools.order_tool import order_query_handler
from mcp.tools.ticket_tool import ticket_create_handler
from mcp.tools.knowledge_tool import knowledge_search_handler
from mcp.tools.risk_tool import risk_check_handler

__all__ = [
    "order_query_handler",
    "ticket_create_handler",
    "knowledge_search_handler",
    "risk_check_handler",
]
