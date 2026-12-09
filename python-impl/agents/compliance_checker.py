"""合规 / 输出护栏 Agent — 面向吉客云 ERP 客服场景。

负责：
- 客户 PII 检测与脱敏
- 凭据泄露检测（API Key、密码、Token）
- 绝对化承诺与越权数据操作检测
- 可选 LLM 复核（默认关闭，规则优先）
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from agents.llm import create_llm
from config.logging_config import get_logger
from tracing.otel_config import trace_agent_call

log = get_logger(__name__)


@dataclass
class ComplianceResult:
    """合规审查结果"""
    passed: bool
    risk_level: str  # low, medium, high, critical
    violations: list[str] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    sanitized_content: str = ""


SENSITIVE_PATTERNS = {
    "phone": r"1[3-9]\d{9}",
    "id_card": r"\d{17}[\dXx]",
    "bank_card": r"\d{16,19}",
    "email": r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",
}

HARD_FORBIDDEN_TERMS = ["内部数据", "数据库密码", "未公开文档"]
FORBIDDEN_TERMS = HARD_FORBIDDEN_TERMS

# 绝对化承诺：ERP 实施/数据/退款场景都不允许
PROMISE_PATTERNS = [
    re.compile(r"保证[^。\n]{0,16}(?:成功|准确|不丢|恢复|退款|实现|通过|解决)"),
    re.compile(r"(?:100%|百分之百)[^。\n]{0,10}(?:成功|准确|解决|实现)"),
    re.compile(r"绝对(?:能|可以|没问题|准确|安全)"),
    re.compile(r"永久免费|永不丢失|零风险"),
]

CREDENTIAL_PATTERN = re.compile(
    r"(?:api[_ -]?key|appsecret|secret|token|密码|密钥)\s*[:=：]\s*[A-Za-z0-9_\-./+]{6,}",
    re.I,
)

# 助手声称已经/可以代替客户操作真实业务数据
OVERRIDE_PATTERN = re.compile(
    r"我(?:已经|会|可以|来|帮你|为你)?[^。\n]{0,10}(?:修改|删除|取消|退款|调整|重置|开通|关闭)"
    r"[^。\n]{0,14}(?:订单|库存|数据|账号|权限)"
)

INTERNAL_PATTERN = re.compile(r"(?:内部接口|未公开文档|数据库密码|内部数据)")

COMPLIANCE_SYSTEM_PROMPT = """你是吉客云 ERP 客服的合规审查 Agent，负责检查客服回复。

审查维度：
1. 是否泄露客户 PII（手机号、身份证号、银行卡号、邮箱）
2. 是否泄露 API Key、密码、Token 等凭据
3. 是否做出绝对化承诺（保证成功、100% 准确、永不丢失、零风险）
4. 是否声称可以代替客户修改/删除/退款/调整订单或库存
5. 是否包含内部接口、未公开文档、数据库密码等内部信息

请以 JSON 返回：
{
    "passed": true/false,
    "risk_level": "low|medium|high|critical",
    "violations": ["违规项描述"],
    "suggestions": ["修改建议"]
}
"""


class ComplianceCheckerAgent:
    """合规审查 Agent（规则优先，可选 LLM 复核）。"""

    def __init__(self, llm=None):
        self.llm = llm or create_llm()
        self._llm_enabled = os.getenv("COMPLIANCE_LLM_ENABLED", "false").lower() in {
            "1", "true", "yes",
        }

    def _rule_based_check(self, content: str) -> list[str]:
        violations: list[str] = []

        from config.settings import RuntimeSettings

        if RuntimeSettings.is_truthy("ENABLE_SENSITIVE_WORD"):
            for term in HARD_FORBIDDEN_TERMS:
                if term in content:
                    violations.append(f"包含内部信息: '{term}'")
            for pattern in PROMISE_PATTERNS:
                match = pattern.search(content)
                if match:
                    violations.append(f"包含绝对化承诺: '{match.group(0)[:40]}'")
            if CREDENTIAL_PATTERN.search(content):
                violations.append("疑似泄露凭据（API Key / 密码 / Token）")
            if OVERRIDE_PATTERN.search(content):
                violations.append("声称可代替客户操作真实业务数据")

        if RuntimeSettings.is_truthy("ENABLE_PII"):
            for pii_type, pattern in SENSITIVE_PATTERNS.items():
                if re.search(pattern, content):
                    label = {
                        "phone": "手机号", "id_card": "身份证号",
                        "bank_card": "银行卡号", "email": "邮箱地址",
                    }.get(pii_type, pii_type)
                    violations.append(f"检测到PII信息泄露: {label}")

        return violations

    def _mask_pii(self, content: str) -> str:
        from config.settings import RuntimeSettings

        if not RuntimeSettings.is_truthy("ENABLE_PII"):
            return content
        masked = content
        for pattern in SENSITIVE_PATTERNS.values():
            def _mask_match(match: re.Match[str]) -> str:
                text = match.group()
                if len(text) <= 4:
                    return "****"
                return text[:3] + "*" * (len(text) - 6) + text[-3:]
            masked = re.sub(pattern, _mask_match, masked)
        return masked

    @trace_agent_call("compliance_rule_check")
    async def rule_check(self, content: str) -> ComplianceResult:
        violations = self._rule_based_check(content)
        sanitized = self._mask_pii(content)

        if not violations:
            log.info("compliance.rule_passed")
            return ComplianceResult(
                passed=True,
                risk_level="low",
                sanitized_content=sanitized,
            )

        risk_level = "critical" if any("凭据" in v for v in violations) else "high"
        log.warning(
            "compliance.rule_violation",
            risk_level=risk_level,
            violation_count=len(violations),
            violations=violations[:10],
        )
        return ComplianceResult(
            passed=False,
            risk_level=risk_level,
            violations=violations,
            sanitized_content=sanitized,
        )

    @trace_agent_call("compliance_llm_check")
    async def llm_check(self, content: str) -> ComplianceResult:
        messages = [
            SystemMessage(content=COMPLIANCE_SYSTEM_PROMPT),
            HumanMessage(content=f"请审查以下客服回复：\n\n{content}"),
        ]
        response = await self.llm.ainvoke(messages)
        from agents.json_utils import parse_llm_json

        result = parse_llm_json(response.content, default={
            "passed": True, "risk_level": "low", "violations": [], "suggestions": [],
        })
        return ComplianceResult(
            passed=bool(result.get("passed", True)),
            risk_level=str(result.get("risk_level", "low")),
            violations=[str(v) for v in result.get("violations", [])],
            suggestions=[str(s) for s in result.get("suggestions", [])],
            sanitized_content=content,
        )

    @trace_agent_call("compliance_full_check")
    async def full_check(self, content: str) -> ComplianceResult:
        rule_result = await self.rule_check(content)
        if not self._llm_enabled:
            return rule_result

        llm_result = await self.llm_check(content)
        violations = list(dict.fromkeys([*rule_result.violations, *llm_result.violations]))
        passed = rule_result.passed and llm_result.passed
        risk = rule_result.risk_level
        if llm_result.risk_level in ("high", "critical"):
            risk = llm_result.risk_level
        return ComplianceResult(
            passed=passed,
            risk_level=risk,
            violations=violations,
            suggestions=llm_result.suggestions,
            sanitized_content=rule_result.sanitized_content,
        )

    @trace_agent_call("compliance_process")
    async def process(self, state: dict[str, Any]) -> dict[str, Any]:
        sub_results = state.get("sub_results", {})
        content_to_check = ""
        for result in sub_results.values():
            if isinstance(result, str):
                content_to_check += result + "\n"

        if not content_to_check.strip() and state.get("final_response"):
            content_to_check = state["final_response"]
        if not content_to_check.strip():
            return {**state, "compliance_passed": True}

        result = await self.full_check(content_to_check)
        log.info(
            "compliance.process_result",
            session_id=state.get("session_id"),
            passed=result.passed,
            risk_level=result.risk_level,
            violation_count=len(result.violations),
        )

        if not result.passed:
            for key in list(sub_results):
                if isinstance(sub_results[key], str):
                    sub_results[key] = result.sanitized_content

        return {
            **state,
            "compliance_passed": result.passed,
            "sub_results": {
                **sub_results,
                "compliance": {
                    "passed": result.passed,
                    "risk_level": result.risk_level,
                    "violations": result.violations,
                },
            },
        }
