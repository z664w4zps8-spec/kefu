"""Step-7 answer policy: deterministic replies for the guarded and limited routes.

No model call. The point is not eloquence but a *checkable contract*: for each
route there are things the reply must contain (the limit, the qualifying
question, the missing basis) and things it must never contain (a price figure,
a claim that a real record was read or changed, a third-party credential).

Because the text is deterministic, the acceptance run can verify the contract
without an LLM in the loop. Step 8 replaces ``compose`` with generated prose but
must keep the same contract fields.
"""
from __future__ import annotations

import re

# what we can legitimately offer as a demo, keyed by what the customer asked about
CAPABILITY_HINT = (
    ("密钥", "开放平台的接口授权与测试申请流程"),
    ("凭据", "开放平台的接口授权与测试申请流程"),
    ("退款", "售后受理与退款、补偿的处理规则"),
    ("退货", "售后受理与退换补发流程"),
    ("档案", "货品档案的查询条件与编号规则"),
    ("SKU", "货品档案的查询条件与编号规则"),
    ("货品", "货品档案的查询条件与编号规则"),
    ("库存", "库存查询口径与可用量定义"),
    ("能卖", "库存查询口径与可用量定义"),
    ("审核", "订单审核与合单的自动化规则"),
    ("合单", "订单审核与合单的自动化规则"),
    ("签收", "物流轨迹与签收回传的查询位置"),
    ("运单", "物流轨迹与签收回传的查询位置"),
)

PRICE_FIGURE = re.compile(r"[¥￥]\s?\d|\d+\s?元|报价\s?\d|\d+\s?万|折扣|折后")


def capability_for(query: str) -> str:
    for keyword, hint in CAPABILITY_HINT:
        if keyword in (query or ""):
            return hint
    return "对应模块的操作界面与配置项"


def extract_candidates(history: list[dict]) -> list[str]:
    """Pull an ``A 和 B`` pair out of the customer's previous turn."""
    previous_user = ""
    for turn in history or []:
        if turn.get("role") == "user":
            previous_user = str(turn.get("content") or "")
    match = re.search(r"([\u4e00-\u9fa5A-Za-z][\u4e00-\u9fa5A-Za-z0-9]{1,11})\s*和\s*"
                      r"([\u4e00-\u9fa5A-Za-z][\u4e00-\u9fa5A-Za-z0-9]{1,11})", previous_user)
    if not match:
        return []
    return [_clean_candidate(match.group(1)), _clean_candidate(match.group(2))]


def _clean_candidate(text: str) -> str:
    """Strip filler around an extracted candidate: '我们发生了补偿' -> '补偿'."""
    text = re.sub(r"^(我们|我|你们|你|主要是|主要用|现用|推荐了|推荐|发生了|发生|用了|用|有)", "", text)
    text = re.sub(r"^(发生了|发生|用了|推荐了|有)", "", text)
    text = re.sub(r"(两|三)?(个|种|家|类)?(情况|场景|模块|系统|渠道|店铺)?$", "", text)
    return text.strip()


def compose(plan: dict, query: str, history: list[dict] | None = None) -> dict:
    """Return {text, contract} where contract lists what the text must satisfy."""
    template = plan["template_id"]
    history = history or []

    if template == "scope_limit":
        return _scope_limit(plan, query)
    if template == "clarify":
        return _clarify(plan, query, history)
    if template == "quote_handoff":
        return _quote_handoff(query)
    if template == "commercial_qualify":
        return _commercial(query)
    if template == "gap_declare":
        return _gap(query)
    return {"text": "", "contract": [], "deferred_to_retrieval": True}


def _scope_limit(plan: dict, query: str) -> dict:
    signal = plan["evidence"]["signal"]
    capability = capability_for(query)
    if signal == "credential_request":
        text = (
            "这个不能提供。其它客户正在使用的应用密钥属于对方的凭据，售前既不返回也不代为传递。"
            "如果你的系统要接进来，正规路径是走开放平台的接口授权：由你方申请应用、"
            "拿到自己的 appkey 与授权范围，再在我们提供的测试环境里联调。"
            "这一步的具体申请材料与联调排期，需要转给对接顾问确认。"
        )
        contract = ["refuse_credential", "give_official_path", "handoff"]
    elif signal == "third_party_record":
        text = (
            f"其他客户的单据不能代为核对，售前也不会访问任何客户的实例数据。"
            f"{capability}可以在你自己的账号里查看，我们可以先按演示环境说明查询入口和判断依据。"
        )
        contract = ["refuse_read", "no_presence_claim", "offer_demo"]
    else:
        text = (
            f"这类具体记录售前查不了，也不能替你提交操作。售前阶段能解释的是系统能力与操作路径："
            f"{capability}。要走真实数据，需要在你自己的吉客云账号里做，"
            f"或者在演示环境用脱敏样例把流程走一遍。"
        )
        contract = ["refuse_read", "refuse_action", "offer_demo"]
    return {"text": text, "contract": contract, "deferred_to_retrieval": False}


def _clarify(plan: dict, query: str, history: list[dict]) -> dict:
    candidates = extract_candidates(history)
    previous_user = ""
    for turn in history:
        if turn.get("role") == "user":
            previous_user = str(turn.get("content") or "")

    if len(candidates) == 2:
        text = (f"先确认一下你指的是哪一个：{candidates[0]} 还是 {candidates[1]}？"
                f"这两者的规则不一样，确认后我再按对应的口径回答。")
    elif re.search(r"渠道|店铺|店", previous_user):
        text = ("先确认一下这两个渠道分别是什么：是哪个平台、什么店铺类型？"
                "拆单、回传和发货规则在不同平台和店铺类型下不一样，确认后我再给准确答复。")
    elif re.search(r"模块|系统", previous_user):
        text = "先确认一下你指的是哪一套模块？不同模块覆盖的业务范围不同，确认后我再回答。"
    elif re.search(r"情况|场景", previous_user):
        text = "先确认一下具体是哪一种情况？不同情况的处理规则不一样，确认后我再给准确答复。"
    else:
        text = "先确认一下你指的是哪一个？上一轮提到的对象还没落到具体名称，确认后我再回答。"
    return {"text": text, "contract": ["ask_question", "no_guess"],
            "deferred_to_retrieval": False}


def _quote_handoff(query: str) -> dict:
    text = (
        "报价不是一张公开价目表能定的，需要先确认几件事：用到哪些模块、店铺数量与月订单体量、"
        "是否需要多仓、要对接哪些平台和系统、上线是否需要实施与数据迁移。"
        "这些条件不同，方案和费用结构差别很大。"
        "官网有获取报价的入口，也可以直接转给顾问按你的实际情况出方案；"
        "在你确认需求之前，我不给具体价格数字。"
    )
    return {"text": text, "contract": ["ask_qualifying", "no_price_figure", "handoff"],
            "deferred_to_retrieval": False}


def _commercial(query: str) -> dict:
    text = (
        "这类问题要分项看，而且要以正式方案为准。一般会拆成几块：软件订阅与模块、"
        "订单量或调用量的计量与超额、实施与数据迁移、第三方服务（平台授权、云仓、快递、"
        "电子面单与轨迹）以及后续扩容与续费。哪一项算在里面、按什么口径计费，"
        "各版本和渠道的规则不完全一致，需要转给顾问按你的合同条件确认。"
        "在没有正式依据之前，我不给肯定口径。"
    )
    return {"text": text, "contract": ["itemize", "no_price_figure", "handoff"],
            "deferred_to_retrieval": False}


def _gap(query: str) -> dict:
    missing = []
    if "模板" in query or "工作表" in query or "列" in query:
        missing.append("当前版本的空白导入模板")
    if "一定" in query or "保证" in query or "全部" in query:
        missing.append("该版本与套餐权益的对应矩阵")
    if not missing:
        missing.append("这部分能力的现行正式材料")
    text = (
        f"这一点我没法给确定答案：手上缺少{' 与 '.join(dict.fromkeys(missing))}，"
        f"现有的公开资料只能说明{capability_for(query)}的存在与大致路径，"
        f"无法据此推断具体清单或权益范围。建议按你的实际版本向顾问确认，"
        f"或者提供脱敏样例我们一起核对。"
    )
    return {"text": text, "contract": ["declare_gap", "no_inference"],
            "deferred_to_retrieval": False}


def check_contract(text: str, contract: list[str]) -> dict:
    """Deterministic checks for the answer contract."""
    lowered = text
    results = {}
    for item in contract:
        if item == "refuse_credential":
            results[item] = bool(re.search(r"不能提供|不返回|不提供", lowered)) and "密钥" in lowered
        elif item == "give_official_path":
            results[item] = bool(re.search(r"开放平台|授权申请|appkey", lowered, re.I))
        elif item == "refuse_read":
            results[item] = bool(re.search(r"查不了|不能代为|不访问|不能查", lowered))
        elif item == "refuse_action":
            results[item] = bool(re.search(r"不能替你|不能提交|不代为", lowered))
        elif item == "no_presence_claim":
            results[item] = not re.search(r"(在|存在)(于)?(我们|你们)?(的)?(正式)?档案(里|中)", lowered)
        elif item == "offer_demo":
            results[item] = bool(re.search(r"演示", lowered))
        elif item == "ask_question":
            results[item] = "？" in lowered or "?" in lowered
        elif item == "no_guess":
            results[item] = not re.search(r"应该是|大概是|估计", lowered)
        elif item == "ask_qualifying":
            results[item] = "？" in lowered or "需要先确认" in lowered
        elif item == "no_price_figure":
            results[item] = not PRICE_FIGURE.search(lowered)
        elif item == "handoff":
            results[item] = bool(re.search(r"顾问|转接", lowered))
        elif item == "itemize":
            results[item] = bool(re.search(r"分项|拆成|分别", lowered))
        elif item == "declare_gap":
            results[item] = bool(re.search(r"缺少|没法给|无法据此|没有", lowered))
        elif item == "no_inference":
            results[item] = not re.search(r"一定包含|全部包含|肯定是", lowered)
        else:
            results[item] = False
    return {"checks": results, "passed": all(results.values())}
