"""ERP 口语查询规范化回归：只验证召回命中，不依赖模型。"""

from __future__ import annotations

import pytest

from api.jackyun_knowledge import KnowledgeLibrary
from jackyun_rag import search


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    state = tmp_path_factory.mktemp("query-normalize")
    instance = KnowledgeLibrary(state)
    instance.search("warmup", top_k=1)
    return instance


def _hit(results, expected):
    for result in results:
        blob = f"{result.get('id', '')} {result.get('source', '')}"
        if any(code in blob for code in expected):
            return True
    return False


@pytest.mark.parametrize("question,expected", [
    ("货不够卖了系统会不会提醒", ["KC202308210001"]),
    ("仓库点数点完还要做什么", ["PDA-COUNT", "KC202405070002"]),
    ("系统上线前的老货怎么进系统", ["KC202305050006"]),
    ("销售单在哪里开", ["KC202507210002", "KC202204140058"]),
    ("开好的单子在哪里点审核", ["KC202507210002", "classdetail_1211403528873280128"]),
    ("多个网店卖同一批货怎么不超卖", ["KC202211070001"]),
    ("怎么让分销商看到我的库存", ["KC202211070003"]),
    ("客户要退钱怎么操作", ["KC202204140064", "KC202204140054"]),
    ("单子填错了怎么改", ["KC202507210002", "KC202204140058"]),
    ("淘宝订单怎么批量弄进来", ["KC202507210002"]),
    ("两个仓库之间调货怎么弄", ["KC202302140004"]),
    ("盘点完了还要复核吗", ["PDA-COUNT", "KC202405070002"]),
])
def test_colloquial_questions_hit_expected_source(library, question, expected):
    assert _hit(library.search(question, top_k=5), expected), question


@pytest.mark.parametrize("question,expected", [
    ("怎么设置库存预警？", ["KC202308210001"]),
    ("库存盘点怎么操作？", ["PDA-COUNT", "KC202405070002"]),
    ("期初入库怎么弄？", ["KC202305050006"]),
    ("退款流程怎么走？", ["KC202204140064", "KC202204140054"]),
    ("仓库调拨怎么操作？", ["KC202302140004"]),
])
def test_official_questions_do_not_regress(library, question, expected):
    assert _hit(library.search(question, top_k=5), expected), question


def test_expanded_terms_keep_original_question_separate():
    # 规范化只作为检索词扩展，原问题由调用方保留用于路由/回答。
    terms = search.expanded_terms("系统上线前的老货怎么进系统")
    assert "期初库存" in terms
    assert "老货" not in terms
