"""MCP 知识工具与客服对话共用已经发布的吉客云知识。"""

from __future__ import annotations

import asyncio
from typing import Any


_knowledge_library = None


def set_knowledge_library(library) -> None:
    global _knowledge_library
    _knowledge_library = library


async def knowledge_search_handler(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    question = (query or "").strip()
    if not question or len(question) > 2000:
        raise ValueError("请输入 1 至 2000 个字符的检索问题")
    if _knowledge_library is None:
        raise RuntimeError("知识库未初始化")
    return await asyncio.to_thread(_knowledge_library.search, question, max(1, min(top_k, 50)))
