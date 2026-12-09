"""MCP 服务端测试 — JSON-RPC + 工具注册/调用"""

from __future__ import annotations

import pytest

from mcp.mcp_server import MCPToolServer, ToolDefinition, create_default_tools


@pytest.fixture
def server():
    return create_default_tools(MCPToolServer())


class TestToolRegistration:
    def test_list_tools_returns_all(self, server):
        tools = server.list_tools()
        names = {t["name"] for t in tools}
        assert "order_query" in names
        assert "ticket_create" in names
        assert "knowledge_search" in names
        assert "risk_check" in names

    def test_list_tools_filter_by_category(self, server):
        tools = server.list_tools(category="order")
        assert len(tools) == 1
        assert tools[0]["name"] == "order_query"

    def test_register_decorator(self):
        srv = MCPToolServer()

        @srv.register(
            name="test_tool",
            description="测试工具",
            input_schema={"type": "object", "properties": {"x": {"type": "integer"}}},
        )
        async def handler(x: int = 0) -> dict:
            return {"result": x}

        tools = srv.list_tools()
        assert any(t["name"] == "test_tool" for t in tools)


class TestToolInvocation:
    @pytest.mark.asyncio
    async def test_call_existing_tool(self, server):
        result = await server.call_tool("order_query", {"order_id": "ORD-001"})
        assert result.success is True
        assert result.result["order_id"] == "ORD-001"

    @pytest.mark.asyncio
    async def test_call_unknown_tool(self, server):
        result = await server.call_tool("nonexistent", {})
        assert result.success is False
        assert "not found" in result.error

    @pytest.mark.asyncio
    async def test_call_tool_with_handler_error(self):
        srv = MCPToolServer()

        @srv.register(name="failing", description="x", input_schema={"type": "object", "properties": {}})
        async def handler():
            raise RuntimeError("boom")

        result = await srv.call_tool("failing", {})
        assert result.success is False
        assert "boom" in result.error

    @pytest.mark.asyncio
    async def test_call_log_records(self, server):
        await server.call_tool("order_query", {"order_id": "1"})
        await server.call_tool("order_query", {"order_id": "2"})
        log = server.get_call_log(last_n=10)
        assert len(log) == 2
        assert log[0]["tool_name"] == "order_query"
        assert "tool" not in log[0]


class TestJsonRpc:
    @pytest.mark.asyncio
    async def test_tools_list(self, server):
        req = {"jsonrpc": "2.0", "method": "tools/list", "params": {}, "id": 1}
        resp = await server.handle_jsonrpc(req)
        assert "result" in resp
        assert isinstance(resp["result"], list)

    @pytest.mark.asyncio
    async def test_tools_call(self, server):
        req = {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": "ticket_create", "arguments": {"title": "test", "description": "test"}},
            "id": 2,
        }
        resp = await server.handle_jsonrpc(req)
        assert resp["result"]["success"] is True

    @pytest.mark.asyncio
    async def test_ping(self, server):
        req = {"jsonrpc": "2.0", "method": "ping", "params": {}, "id": 3}
        resp = await server.handle_jsonrpc(req)
        assert resp["result"]["status"] == "ok"

    @pytest.mark.asyncio
    async def test_unknown_method(self, server):
        req = {"jsonrpc": "2.0", "method": "unknown", "params": {}, "id": 4}
        resp = await server.handle_jsonrpc(req)
        assert "error" in resp
        assert resp["error"]["code"] == -32601
