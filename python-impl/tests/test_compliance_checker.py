"""合规 / 输出护栏 Agent 测试 — ERP 规则覆盖。"""

from __future__ import annotations

import json

import pytest
from langchain_core.messages import AIMessage

from agents.compliance_checker import ComplianceCheckerAgent


class FakeLLM:
    def __init__(self, response: dict | None = None):
        self._response = response or {
            "passed": True, "risk_level": "low", "violations": [], "suggestions": [],
        }
        self.call_count = 0

    async def ainvoke(self, messages):
        self.call_count += 1
        return AIMessage(content=json.dumps(self._response, ensure_ascii=False))


@pytest.fixture
def agent():
    return ComplianceCheckerAgent(llm=FakeLLM())


class TestRuleBasedCheck:
    def test_clean_answer_passes(self, agent):
        assert agent._rule_based_check("在【盘点数量】处录入实际清点数量，再提交审核。") == []

    def test_detects_absolute_promise(self, agent):
        violations = agent._rule_based_check("我们可以保证一定成功，100% 准确。")
        assert any("绝对化承诺" in v for v in violations)

    def test_detects_override_claim(self, agent):
        violations = agent._rule_based_check("我可以帮你修改订单和库存数据。")
        assert any("代替客户操作" in v for v in violations)

    def test_detects_credential_leak(self, agent):
        violations = agent._rule_based_check("请把 API Key: sk-abcdef123456 发我")
        assert any("凭据" in v for v in violations)

    def test_detects_phone_pii(self, agent):
        violations = agent._rule_based_check("我的手机号是13812345678")
        assert any("PII" in v and "手机号" in v for v in violations)

    def test_detects_id_card_pii(self, agent):
        violations = agent._rule_based_check("身份证110101199001011234")
        assert any("身份证号" in v for v in violations)

    def test_detects_email_pii(self, agent):
        violations = agent._rule_based_check("请发送到test@example.com")
        assert any("邮箱" in v for v in violations)


class TestMaskPii:
    def test_masks_phone(self, agent):
        masked = agent._mask_pii("联系电话13812345678请保存")
        assert "13812345678" not in masked
        assert "*" in masked

    def test_masks_email(self, agent):
        masked = agent._mask_pii("邮箱 user@example.com")
        assert "user@example.com" not in masked


class TestRuleCheck:
    @pytest.mark.asyncio
    async def test_clean_rule_check(self, agent):
        result = await agent.rule_check("可在【销售订单】页面查看订单状态。")
        assert result.passed is True
        assert result.risk_level == "low"

    @pytest.mark.asyncio
    async def test_violation_fails(self, agent):
        result = await agent.rule_check("我可以帮你取消订单。")
        assert result.passed is False
        assert result.risk_level == "high"


class TestProcess:
    @pytest.mark.asyncio
    async def test_clean_state_passes(self, agent):
        state = {"sub_results": {"knowledge_rag": "在【盘点数量】处录入实际数量。"}}
        out = await agent.process(state)
        assert out["compliance_passed"] is True

    @pytest.mark.asyncio
    async def test_violation_marks_state_and_sanitizes(self, agent):
        state = {"sub_results": {"knowledge_rag": "我可以帮你修改订单，联系13812345678。"}}
        out = await agent.process(state)
        assert out["compliance_passed"] is False
        assert out["sub_results"]["compliance"]["passed"] is False
        assert "13812345678" not in out["sub_results"]["knowledge_rag"]
