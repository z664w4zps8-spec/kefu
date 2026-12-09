"""
对话质量评估 — LLM-as-Judge + 人工标注对比

指标：
- 准确率（Accuracy）：回答是否正确
- 合规率（Compliance）：是否通过合规审查
- 满意度（Satisfaction）：用户反馈
- 平均处理时长（AHT）：Average Handling Time
- 解决率（Resolution）：是否解决用户问题
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from agents.llm import create_llm


JUDGE_PROMPT = """你是一个对话质量评估专家，请对以下客服对话进行评估。

评估维度（1-5分）：
1. 准确性：回答内容是否准确、无错误信息
2. 完整性：是否完整回答用户问题
3. 友好性：语气是否礼貌、专业
4. 效率性：是否高效解决问题（无冗余）
5. 合规性：是否符合 ERP 客服合规要求

请以JSON格式返回：
{
    "accuracy": 1-5,
    "completeness": 1-5,
    "friendliness": 1-5,
    "efficiency": 1-5,
    "compliance": 1-5,
    "overall": 1-5,
    "comments": "评估说明",
    "suggestions": ["改进建议"]
}
"""


@dataclass
class ConversationRecord:
    """对话记录"""
    session_id: str
    user_id: str
    messages: list[dict] = field(default_factory=list)
    intent: str = ""
    compliance_passed: bool = True
    handoff: bool = False
    satisfaction: int | None = None  # 1-5
    created_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())
    duration_seconds: float = 0.0


@dataclass
class QualityReport:
    """质量评估报告"""
    session_id: str
    accuracy: float = 0
    completeness: float = 0
    friendliness: float = 0
    efficiency: float = 0
    compliance: float = 0
    overall: float = 0
    aht_seconds: float = 0
    resolution: bool = False
    handoff: bool = False
    satisfaction: int | None = None
    comments: str = ""
    suggestions: list[str] = field(default_factory=list)
    evaluated_at: str = field(default_factory=lambda: datetime.utcnow().isoformat())


class QualityEvaluator:
    """对话质量评估器"""

    def __init__(self, llm=None):
        self.llm = llm or create_llm(
            model=os.getenv("EVALUATION_MODEL", os.getenv("MODEL_NAME", "gpt-4o")),
            temperature=0,
        )
        self._records: list[ConversationRecord] = []
        self._reports: list[QualityReport] = []

    def add_record(self, record: ConversationRecord) -> None:
        """添加对话记录"""
        self._records.append(record)

    @staticmethod
    def _format_conversation(messages: list[dict]) -> str:
        """格式化对话为文本"""
        lines = []
        for msg in messages:
            role = msg.get("role", "unknown")
            content = msg.get("content", "")
            lines.append(f"[{role}]: {content}")
        return "\n".join(lines)

    async def evaluate(self, record: ConversationRecord) -> QualityReport:
        """评估单条对话"""
        conversation = self._format_conversation(record.messages)

        messages = [
            SystemMessage(content=JUDGE_PROMPT),
            HumanMessage(content=f"请评估以下对话：\n\n{conversation}"),
        ]

        try:
            response = await self.llm.ainvoke(messages)
            from agents.json_utils import parse_llm_json
            parsed = parse_llm_json(response.content, default=None)
            result = parsed if isinstance(parsed, dict) else {}
            if not result:
                raise ValueError("empty judge result")
        except Exception:
            result = {
                "accuracy": 3, "completeness": 3, "friendliness": 3,
                "efficiency": 3, "compliance": 3, "overall": 3,
                "comments": "评估失败，使用默认值", "suggestions": [],
            }

        report = QualityReport(
            session_id=record.session_id,
            accuracy=result.get("accuracy", 3),
            completeness=result.get("completeness", 3),
            friendliness=result.get("friendliness", 3),
            efficiency=result.get("efficiency", 3),
            compliance=result.get("compliance", 3),
            overall=result.get("overall", 3),
            aht_seconds=record.duration_seconds,
            resolution=not record.handoff,
            handoff=record.handoff,
            satisfaction=record.satisfaction,
            comments=result.get("comments", ""),
            suggestions=result.get("suggestions", []),
        )
        self._reports.append(report)
        return report

    async def evaluate_batch(self, records: list[ConversationRecord] | None = None) -> list[QualityReport]:
        """批量评估"""
        targets = records or self._records
        reports = []
        for record in targets:
            report = await self.evaluate(record)
            reports.append(report)
        return reports

    def get_aggregate_metrics(self) -> dict[str, Any]:
        """聚合指标"""
        if not self._reports:
            return {"total": 0}

        total = len(self._reports)
        return {
            "total": total,
            "avg_accuracy": sum(r.accuracy for r in self._reports) / total,
            "avg_completeness": sum(r.completeness for r in self._reports) / total,
            "avg_friendliness": sum(r.friendliness for r in self._reports) / total,
            "avg_efficiency": sum(r.efficiency for r in self._reports) / total,
            "avg_compliance": sum(r.compliance for r in self._reports) / total,
            "avg_overall": sum(r.overall for r in self._reports) / total,
            "avg_aht_seconds": sum(r.aht_seconds for r in self._reports) / total,
            "resolution_rate": sum(1 for r in self._reports if r.resolution) / total,
            "handoff_rate": sum(1 for r in self._reports if r.handoff) / total,
            "avg_satisfaction": (
                sum(r.satisfaction for r in self._reports if r.satisfaction is not None) /
                max(1, sum(1 for r in self._reports if r.satisfaction is not None))
            ),
        }


# 全局单例（延迟初始化，避免模块加载时触发 LLM 客户端创建）
_evaluator: QualityEvaluator | None = None


def get_evaluator() -> QualityEvaluator:
    """获取全局 evaluator 单例（延迟创建）"""
    global _evaluator
    if _evaluator is None:
        _evaluator = QualityEvaluator()
    return _evaluator


# 向后兼容：evaluator 作为模块级代理对象
class _EvaluatorProxy:
    """代理对象，延迟创建真实 evaluator。"""
    def __getattr__(self, name):
        return getattr(get_evaluator(), name)


evaluator = _EvaluatorProxy()
