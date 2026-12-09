"""Generic subject/action matching for operational knowledge.

This is a conservative supplement to lexical and vector ranking, not a source of
new facts. The same predicates are used for candidate and citation selection.
"""
import re
from dataclasses import dataclass

TOPICS = {
    'order': r'销售订单|订单|销售单',
    'product': r'货品|商品|货号|料号|SKU|商品档案',
    'inventory': r'库存|盘点(?:单|数量)?|可售数量',
    'warehouse': r'仓库|仓储|多仓|仓位',
    'aftersales': r'售后|退换货|退货|补发',
    'refund': r'退款|退钱',
    'logistics': r'物流|快递|运单|面单',
    'account': r'账号|账户|子账号|员工档案',
    'shop': r'店铺|网店|门店',
    'permission': r'权限|角色|岗位',
}
ACTIONS = {
    'create': r'创建|建立|新建|建单|建档|录单|新增|开单|补录',
    'import': r'导入|导单|批量录入|表格录入',
    'query': r'查询|查找|查看|检索|定位|查(?:询|看)?',
    'audit': r'审核|审单|审批',
    'match': r'匹配|映射',
    'configure': r'设置|配置|分配',
    'sync': r'同步|回传',
    'print': r'打印|打单',
    'connect': r'对接|联调|接入',
    'ship': r'发货|出库',
    'count': r'盘点|盘盈|盘亏',
    'authorize': r'授权',
}
API = re.compile(r'API|接口|开放平台', re.I)
LOG = re.compile(r'升级日志|更新日志|更新公告|升级公告|版本更新|更新说明|\bbug\b', re.I)
MANUAL = re.compile(r'手工|手动|人工')
CONTROL = re.compile(r'点击|勾选|选择|搜索框|打开|进入')
INPUT = re.compile(r'录入|输入|填写|扫描|上传|下载模板')
COMPLETE = re.compile(r'保存|递交|提交|完成|导入成功|审核通过')


@dataclass(frozen=True)
class Intent:
    topic: str
    action: str
    api: bool
    manual: bool = False
    scope: str = ""


def detect(query, *, route=None):
    if route is not None and route not in ('能力咨询', '操作演示', '对接咨询'):
        # A version question needs release notes, even when it names an operation.
        return None
    topics = [(key, m.start()) for key, p in TOPICS.items() if (m := re.search(p, query, re.I))]
    actions = [(key, m.start()) for key, p in ACTIONS.items() if (m := re.search(p, query, re.I))]
    if not topics and (m := re.search(r'建单|录单|开单', query)):
        topics = [('order', m.start())]
    # Only constrain the result when the request supplies both a subject and an action.
    if not topics or not actions:
        return None
    action, action_pos = min(actions, key=lambda item: item[1])
    topic, _ = min(topics, key=lambda item: abs(item[1] - action_pos))
    # In compound phrases the business object is inventory, not the product.
    if re.search(r'(?:商品|货品|产品)库存|库存(?:数量|预警|警戒|同步|回传|阈值)', query):
        topic = 'inventory'
    # A specific synchronization goal takes precedence over a generic setup verb.
    if topic == 'inventory' and re.search(r'同步|回传', query):
        action = 'sync'
    # Apply strict operation matching only when a procedural request is explicit.
    # General capability questions retain the established semantic retrieval.
    if action not in ('create', 'import') and not (
            action in ('query', 'audit', 'count', 'configure', 'authorize', 'sync')
            and re.search(r'怎么|如何|怎样|步骤|操作|入口|哪里|在哪|教程', query)):
        return None
    scope = ("distribution" if re.search(r"分销商|分销库存", query) else
             "store" if topic == "inventory" and action == "sync" and re.search(r"店铺|网店|平台", query) else "")
    return Intent(topic, action, bool(API.search(query)), bool(MANUAL.search(query)), scope)


def section_title(chunk):
    return chunk['title'] + ' ' + ' '.join(chunk['section_path'])


def step_signals(text):
    return sum(bool(marker.search(text)) for marker in (CONTROL, INPUT, COMPLETE))


def matches(intent, text):
    topic = TOPICS[intent.topic]
    action = ACTIONS[intent.action]
    # Require a relationship, not merely co-occurrence in a long window.
    before = r'(?:的|数据|信息|记录|档案|表格|文件|批量|可|可以|进行|支持|通过|需|需要|Excel|EXCEL|\s){0,12}'
    after = r'(?:的|数据|信息|记录|档案|表格|文件|批量|新|历史|线下|Excel|EXCEL|\s){0,12}'
    relation = rf'(?:(?:{topic}){before}(?:{action})|(?:{action}){after}(?:{topic}))'
    return any(re.search(relation, piece, re.I) for piece in re.split(r'[。！？；\n]', text))


def candidate_quality(intent, chunk):
    title = section_title(chunk)
    body = chunk['body']
    if not matches(intent, title + '\n' + body):
        return -100.0
    # Source type matters: API metadata and changelogs don't replace product steps.
    if intent.api and not API.search(title + '\n' + body):
        return -100.0
    if chunk.get('visibility') == 'case_qa':
        return -100.0
    if intent.scope == 'store' and re.search(r'分销|供销', title):
        return -100.0
    score = 8.0
    if intent.scope == 'store' and re.search(r'网店|店铺|平台', title):
        score += 8.0
    if chunk.get('category') == '操作与流程':
        score += 8.0
    if chunk.get('visibility') == 'case':
        score -= 3.0
    if matches(intent, title):
        score += 12.0
    elif re.search(TOPICS[intent.topic], title, re.I):
        score += 5.0
    if re.search(ACTIONS[intent.action], title, re.I):
        score += 4.0
    elif any(re.search(pattern, title, re.I) for key, pattern in ACTIONS.items() if key != intent.action):
        score -= 8.0
    if not intent.api and API.search(title):
        score -= 6.0
    if LOG.search(title):
        score -= 6.0
    if intent.manual and intent.action == 'create' and MANUAL.search(title + '\n' + body):
        score += 3.0
    score += step_signals(body)
    return score


def excerpt_allowed(intent, chunk, text):
    # Require the actual quote, not merely a keyword elsewhere in the same document,
    # to name the subject and action; this rejects e.g. "订单" documents about 商品导入.
    title = section_title(chunk)
    if intent.scope == 'store' and (re.search(r'分销|供销', title)
                                    or not re.search(r'网店|店铺|平台', text)):
        return False
    if not matches(intent, text):
        # A procedural continuation may omit the object named in the section
        # title. Require that title plus a specific action and operation verb.
        section_names_operation = matches(intent, title) or (
            intent.action == 'count'
            and re.search(TOPICS[intent.topic], title, re.I)
            and re.search(ACTIONS[intent.action], title, re.I)
        )
        if not (section_names_operation and re.search(ACTIONS[intent.action], text, re.I)
                and step_signals(text)):
            return False
    if intent.api:
        # Generic API mentions do not establish the requested operation.
        pieces = re.split(r'[。！？；\n]', text)
        if not any(API.search(piece) and matches(intent, piece) for piece in pieces):
            return False
    if not intent.api and (API.search(title) or LOG.search(title)):
        return False
    if intent.manual and intent.action == 'create':
        start = text.split('。', 1)[0]
        if re.match(r'(?:[\d.、（）()\s]+)?导入', start):
            return False
    return True


def excerpt_quality(intent, chunk, text):
    """Reward a supported sequence over mentions in an unrelated procedure."""
    title = section_title(chunk)
    score = 2.5 * step_signals(text)
    if intent.scope == 'store' and re.search(r'开启.{0,12}库存同步|设置同步规则|库存同步.{0,12}设置|商品匹配', text):
        score += 8.0
    if matches(intent, title):
        score += 3.0
    elif intent.topic == 'permission':
        # References to permissions in other procedures are weak evidence.
        score -= 3.0
    if intent.action == 'create' and re.search(r'设置|策略', chunk['section_path'][-1]):
        if not matches(intent, ' '.join(chunk['section_path'][1:])):
            score -= 6.0
    if intent.action == 'count' and re.search(r'自动审核|审批流|审核校验', chunk['section_path'][-1]):
        score -= 5.0
    return score


def subject_from_history(previous):
    """Return an explicit previous subject only, without carrying instructions."""
    matches_ = [(match.start(), match.group()) for pattern in TOPICS.values()
                if (match := re.search(pattern, previous, re.I))]
    if matches_:
        return min(matches_)[1]
    if re.search(r'建单|录单|开单', previous):
        return '订单'
    return ''


def needs_inventory_clarification(query):
    """Do not infer which of several distinct stock settings the user means."""
    return bool(
        re.search(r'库存', query)
        and re.search(r'设置|设定|配置|调整|修改|录入|怎么设|如何设', query)
        and not re.search(
            r'预警|警戒|安全库存|阈值|上下限|上限|下限|同步|回传|店铺|网店|平台|入库|出库|可用|可售|盘点|锁定|锁库|仓库|分仓|补货|冻结|批次|效期|保质期|序列号|唯一码', query)
    )
