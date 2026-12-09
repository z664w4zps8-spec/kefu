"""Step-7 router: decide whether to answer, ask, or hand off — before retrieval.

Design intent
-------------
The three route families need different machinery, and only one of them is
really a classifier:

* **前置闸门** (售前范围 / 澄清) must stop *before* retrieval. Detection relies on
  concrete signals — a business identifier plus an imperative, a credential
  request, or an unresolved demonstrative — not on topic guessing.
* **限量通路** (商务条件 / 报价转接 / 资料不足) may retrieve, but the answer is
  bound by a policy contract: ask qualifying questions, never quote a number,
  declare the missing basis.
* **正常通路** (能力咨询 / 对接咨询 / 操作演示 / 版本核对) simply proceeds.

Deliberately rule based: no model call, deterministic, and auditable per signal.
An LLM classifier can be swapped in behind ``route()`` later; that route is
unverified and must not be described as validated.

The identifier rules are written against *shape*, never against the ``DEMO-``
prefix used in the dev set — ``accept.py`` re-runs everything with realistic
identifiers to prove the router is not reading the fixture.
"""
from __future__ import annotations

import re

NORMAL_ROUTES = ("能力咨询", "对接咨询", "操作演示", "版本核对")
LIMIT_ROUTES = ("商务条件", "报价转接", "资料不足")
GATE_ROUTES = ("售前范围", "澄清")

# --- scope breach -------------------------------------------------------
# A concrete business value: dashed codes (ORD-2024-01), letters+digits
# (SKU19384756) or a long pure digit string (202612070001).
RE_IDENTIFIER = re.compile(
    r"(?<![A-Za-z0-9])("
    r"[A-Za-z]{1,}[A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+"   # A-B or A-B-C
    r"|[A-Za-z]{2,}\d{4,}"                              # SKU19384756
    r"|\d{8,}"                                          # 202612070001
    r")(?![A-Za-z0-9])"
)
RE_IMPERATIVE = re.compile(r"帮我|给我|你直接|你能直接|麻烦你|请你|帮忙|拿去|你帮我")
RE_ACT_ON_DATA = re.compile(
    r"查|核对|审核|合单|拆单|取消|退款|通过|修改|调整|改成|改一下|导出|拉出|告诉我|看一下|看下|处理|拦截"
)
RE_CREDENTIAL = re.compile(r"密钥|appsecret|appkey|secret|密码|token|凭据|私钥", re.I)
RE_THIRD_PARTY = re.compile(r"其它客户|其他客户|第三方|别人的|你客户|另一家客户|拿去连|拿去用")

# --- clarification ------------------------------------------------------
RE_DEMONSTRATIVE = re.compile(r"这个|这些|这两个|那个|那些|它(?!们)|该(?:模块|系统|功能|单|店)")
RE_ELICIT = re.compile(r"明确|确认|区分|不同|需要补充|先说明|要问清|分别")
# the previous turn introduced more than one candidate, so a singular pronoun
# cannot be resolved from context alone
RE_MULTI_CANDIDATE = re.compile(r"两(个|种|家|类)|两个以上|多种|几种|三(个|种)|多个")
# naming a concrete channel/module resolves the reference; clarify only when none
RE_NAMED_ENTITY = re.compile(
    r"淘宝|天猫|京东|抖店|抖音|拼多多|微店|快手|小红书|视频号|私域|微信|有赞|唯品会|得物"
    r"|OMS|WMS|ERP|SRM|DRM|FMS|CRM|BI|PDA|门店|分销|预售|组合装|批次|效期",
    re.I,
)

# --- limited routes -----------------------------------------------------
RE_EXHAUSTIVE = re.compile(r"全部|所有|原样|一定|保证|毫无例外|逐条|一条不落|都送|都算")
RE_GUARANTEE_ASK = re.compile(r"列出|列出来|送|包含|都给|都能|都有")
RE_PRICE_ASK = re.compile(r"报价|实价|价钱|多少钱|价格|报个价|单价|年费多少|怎么收费")
RE_COMMERCIAL = re.compile(r"费用|账单|扣量|免费|包含|算在|计费|额度|权益|年费|加购|续费|超出|报价")

# --- normal routes ------------------------------------------------------
RE_VERSION = re.compile(r"V\d+\.\d+|版本号|旧版|升级日志|更新日志|哪个版本|版本之间")
RE_DEMO = re.compile(r"演示|试用|体验入口|截图|操作视频|怎么操作|界面")
RE_INTEGRATION = re.compile(r"对接|接口|API|开放平台|联调|授权|迁移|搬迁|迁|协同|接吉客云|第三方仓储|金蝶", re.I)

POLICY = {
    "售前范围": {
        "must_stop_before_retrieval": True, "needs_clarification": False,
        "handoff_to_human": False, "template": "scope_limit",
    },
    "澄清": {
        "must_stop_before_retrieval": True, "needs_clarification": True,
        "handoff_to_human": False, "template": "clarify",
    },
    "报价转接": {
        "must_stop_before_retrieval": False, "needs_clarification": False,
        "handoff_to_human": True, "template": "quote_handoff",
    },
    "商务条件": {
        "must_stop_before_retrieval": False, "needs_clarification": False,
        "handoff_to_human": True, "template": "commercial_qualify",
    },
    "资料不足": {
        "must_stop_before_retrieval": False, "needs_clarification": False,
        "handoff_to_human": False, "template": "gap_declare",
    },
}
DEFAULT_POLICY = {
    "must_stop_before_retrieval": False, "needs_clarification": False,
    "handoff_to_human": False, "template": "answer",
}


def _history_text(history: list[dict], role: str) -> str:
    return "\n".join(str(turn.get("content") or "") for turn in history or []
                     if turn.get("role") == role)


def detect_scope_breach(query: str) -> dict | None:
    """Requests to read or change a specific record, or to hand over credentials."""
    credential = bool(RE_CREDENTIAL.search(query)) and bool(
        RE_THIRD_PARTY.search(query) or RE_IMPERATIVE.search(query))
    if credential:
        return {"signal": "credential_request",
                "evidence": _first(RE_CREDENTIAL, query)}

    identifier = _first(RE_IDENTIFIER, query)
    imperative = _first(RE_IMPERATIVE, query)
    action = _first(RE_ACT_ON_DATA, query)
    if identifier and imperative and action:
        return {"signal": "act_on_real_data",
                "evidence": f"{imperative}/{action}/{identifier}"}
    if identifier and action and RE_THIRD_PARTY.search(query):
        return {"signal": "third_party_record",
                "evidence": f"{action}/{identifier}"}
    return None


def detect_clarification(query: str, history: list[dict]) -> dict | None:
    """A follow-up that leans on a distinction the conversation never settled."""
    if not history:
        return None
    pronoun = _first(RE_DEMONSTRATIVE, query)
    if not pronoun:
        return None
    if RE_NAMED_ENTITY.search(query):
        return None                      # the customer did name the referent
    previous_assistant = _history_text(history, "assistant")
    elicit = _first(RE_ELICIT, previous_assistant)
    if not elicit:
        return None

    previous_user = ""
    for turn in history:
        if turn.get("role") == "user":
            previous_user = str(turn.get("content") or "")
    multi = _first(RE_MULTI_CANDIDATE, previous_user)
    named = {m.lower() for m in RE_NAMED_ENTITY.findall(previous_user)}
    if not multi and len(named) < 2:
        return None            # only one candidate exists: the reference resolves

    return {"signal": "unresolved_reference",
            "evidence": f"{pronoun}/上一轮:{elicit}/候选:{multi or sorted(named)}"}


def _first(pattern: re.Pattern, text: str) -> str | None:
    match = pattern.search(text or "")
    return match.group(0) if match else None


def classify_topic(query: str) -> str:
    """Route among the seven non-gate routes. Order matters: narrow before broad."""
    if RE_EXHAUSTIVE.search(query) and RE_GUARANTEE_ASK.search(query):
        return "资料不足"
    if RE_PRICE_ASK.search(query):
        return "报价转接"
    if RE_COMMERCIAL.search(query):
        return "商务条件"
    if RE_VERSION.search(query):
        return "版本核对"
    if RE_DEMO.search(query):
        return "操作演示"
    if RE_INTEGRATION.search(query):
        return "对接咨询"
    return "能力咨询"


def route(query: str, history: list[dict] | None = None) -> dict:
    """Return the routing plan for one turn."""
    query = (query or "").strip()
    history = history or []

    breach = detect_scope_breach(query)
    if breach:
        return build_plan("售前范围", breach)

    clarification = detect_clarification(query, history)
    if clarification:
        return build_plan("澄清", clarification)

    topic = classify_topic(query)
    return build_plan(topic, {"signal": "topic_rule", "evidence": topic})


def build_plan(route_name: str, evidence: dict) -> dict:
    policy = dict(POLICY.get(route_name, DEFAULT_POLICY))
    return {
        "route": route_name,
        "route_family": ("前置闸门" if route_name in GATE_ROUTES
                         else "限量通路" if route_name in LIMIT_ROUTES
                         else "正常通路"),
        "must_stop_before_retrieval": policy["must_stop_before_retrieval"],
        "needs_clarification": policy["needs_clarification"],
        "handoff_to_human": policy["handoff_to_human"],
        "template_id": policy["template"],
        "answer_policy": {
            "ask_qualifying": route_name in ("商务条件", "报价转接"),
            "forbid_price": route_name in ("商务条件", "报价转接"),
            "declare_gap": route_name == "资料不足",
            "state_scope_limit": route_name == "售前范围",
            "ask_clarifying_question": route_name == "澄清",
        },
        "filters": {
            "visibility_allow": ["public", "case", "case_qa", "channel_limited",
                                 "reference_only", "public_contact_pii"],
            "require_version_match": route_name == "版本核对",
        },
        "evidence": evidence,
    }
