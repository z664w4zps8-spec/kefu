"""LLM JSON 解析工具测试"""

from __future__ import annotations

import json

import pytest

from agents.json_utils import extract_json_text, parse_llm_json


class TestParseLlmJson:
    def test_plain_json(self):
        assert parse_llm_json('{"a": 1}') == {"a": 1}

    def test_markdown_fence(self):
        raw = '```json\n{"confidence": 0.9, "suggested_agent": "knowledge_rag"}\n```'
        result = parse_llm_json(raw)
        assert result["confidence"] == 0.9
        assert result["suggested_agent"] == "knowledge_rag"

    def test_fence_without_lang(self):
        raw = '```\n{"ok": true}\n```'
        assert parse_llm_json(raw)["ok"] is True

    def test_embedded_in_text(self):
        raw = '分析结果如下：\n{"primary_intent": "consultation", "confidence": 0.88}\n以上。'
        result = parse_llm_json(raw)
        assert result["primary_intent"] == "consultation"

    def test_default_on_failure(self):
        assert parse_llm_json("not json", default={"x": 1}) == {"x": 1}

    def test_raise_without_default(self):
        with pytest.raises(json.JSONDecodeError):
            parse_llm_json("not json")

    def test_dict_passthrough(self):
        assert parse_llm_json({"a": 2}) == {"a": 2}

    def test_extract_json_text_fence(self):
        text = extract_json_text('prefix\n```json\n{"k": 1}\n```\nsuffix')
        assert json.loads(text) == {"k": 1}
