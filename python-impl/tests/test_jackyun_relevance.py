"""回归客服常见的同名操作，以及当前知识库缺少操作依据的场景。"""

from pathlib import Path

import pytest

from jackyun_rag import JackyunKnowledge


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    return JackyunKnowledge(model_dir=Path(tmp_path_factory.getbasetemp()) / "no-dense-model")


@pytest.mark.parametrize(("question", "expected", "forbidden", "details"), [
    ("如何创建订单？", "KC202507210002", ("API 接口与公共参数", "升级日志", "锁库存"),
     ("销售渠道", "点击保存")),
    ("怎么手工建单？", "KC202507210002", ("升级日志", "锁库存"), ("销售渠道", "点击保存")),
    ("Excel怎么导入销售订单？", "KC202507210002", ("员工档案", "导入货品"), ("Excel", "销售单")),
    ("Excel怎么导入货品？", "classdetail_1021003515639956736", ("员工档案", "销售订单流程"),
     ("货品查询", "Excel")),
    ("怎么批量导入员工档案？", "ROLES", ("销售订单流程", "网店商品导入"), ("批量导入员工档案",)),
    ("库存盘点怎么做？", "PDA-COUNT", ("销售订单流程",), ("盘点数量",)),
    ("如何配置员工权限？", "ROLES", ("退款自动处理", "组织机构设置"), ("功能权限", "数据权限")),
])
def test_operational_evidence_stays_on_the_requested_subject(engine, question, expected, forbidden, details):
    result = engine.ask(question)
    assert result["outcome"] == "documented"
    citations = result["citations"]
    matching_quotes = "\n".join(quote["quote"] for quote in citations if quote["source_id"] == expected)
    assert all(detail in matching_quotes for detail in details)
    assert not any(term in quote["title"] for term in forbidden for quote in citations)


def test_order_how_to_followup_preserves_subject(engine):
    result = engine.ask("怎么审核？", [{"role": "user", "content": "如何创建订单？"}])
    assert any(citation["source_id"] == "KC202507210002" and "点击审核按钮" in citation["quote"]
               for citation in result["citations"])


def test_general_api_material_cannot_stand_in_for_the_order_creation_endpoint(engine):
    result = engine.ask("如何用API创建订单？")
    assert result["outcome"] == "evidence_gap"
    assert not result["citations"]


def test_version_question_can_still_cite_release_notes(engine):
    result = engine.ask("销售 V2.82 有没有图片解析创建销售单，旧版也一定能用吗？")
    assert result["route"] == "版本核对"
    assert any("V2.82" in citation["title"] and "解析建单" in citation["quote"]
               for citation in result["citations"])


def test_unspecified_stock_operation_returns_supported_options(engine):
    result = engine.ask("如何设置商品库存？")
    assert result["outcome"] == "documented"
    assert result["retrieval_called"]
    assert {"initial", "count", "warning", "sync"} <= {row["topic"] for row in result["citations"]}
    assert "批量录入" in result["reply_brief"]


def test_initial_inventory_followup_stays_on_its_topic(engine):
    result = engine.ask("期初入库", [{"role": "user", "content": "调整实际库存"}])
    assert result["outcome"] == "documented"
    assert {"KC202305050006:C0248"} == {row["chunk_id"] for row in result["citations"]}
    assert "批量录入" in result["reply_brief"]
    assert "未列出完整菜单" in result["coverage_note"]


def test_inventory_overview_does_not_override_version_or_quote_boundaries(engine):
    result = engine.ask("设置商品库存需要加多少钱？")
    assert result["route"] in {"报价转接", "商务条件"}
    assert result["outcome"] == "limited"
    assert not result.get("reply_brief")


@pytest.mark.parametrize(("question", "title", "phrase"), [
    ("怎么设置商品库存预警？", "警戒库存设置", "上限和下限"),
    ("怎么设置网店库存同步？", "网店库存同步", "自动库存同步"),
])
def test_specific_stock_goals_use_their_own_evidence(engine, question, title, phrase):
    result = engine.ask(question)
    assert result["outcome"] == "documented"
    assert any(title in row["title"] and phrase in row["quote"] for row in result["citations"])
    assert all("设置货品批次" not in " ".join(row.get("section", [])) for row in result["citations"])
