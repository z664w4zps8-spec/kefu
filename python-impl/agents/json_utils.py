"""LLM 输出 JSON 解析 — 兼容 markdown 围栏与杂质文本"""

from __future__ import annotations

import json
import re
from typing import Any


_FENCE_RE = re.compile(
    r"```(?:json|JSON)?\s*\n?(.*?)\n?\s*```",
    re.DOTALL,
)
_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)
_ARRAY_RE = re.compile(r"\[.*\]", re.DOTALL)


def extract_json_text(raw: str) -> str:
    """从模型原文中抽出最可能的 JSON 文本"""
    text = (raw or "").strip()
    if not text:
        raise json.JSONDecodeError("empty content", raw or "", 0)

    m = _FENCE_RE.search(text)
    if m:
        text = m.group(1).strip()

    try:
        json.loads(text)
        return text
    except json.JSONDecodeError:
        pass

    for pattern in (_OBJECT_RE, _ARRAY_RE):
        m = pattern.search(text)
        if not m:
            continue
        candidate = m.group(0)
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            continue

    return text


def parse_llm_json(content: Any, default: dict | list | None = None) -> Any:
    """
    解析 LLM 返回内容为 JSON。
    失败时返回 default；default 为 None 时抛出 JSONDecodeError。
    """
    if isinstance(content, (dict, list)):
        return content

    if content is None:
        if default is not None:
            return default
        raise json.JSONDecodeError("null content", "", 0)

    text = content if isinstance(content, str) else str(content)
    try:
        return json.loads(extract_json_text(text))
    except json.JSONDecodeError:
        if default is not None:
            return default
        raise
