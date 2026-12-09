"""Evidence-first inventory overview, built only from the active knowledge view."""
import re
from urllib.parse import urlsplit

from . import search
from .answering import MONEY, PRIVATE, ABSOLUTE

# These patterns locate claims in available text. They do not provide facts:
# every returned quote and offset comes from a visible active source.
_PATTERNS = {
    'initial': re.compile(r'期初库存[：:][^。\n]{5,120}(?:批量录入|录入)[^。\n]*'),
    'count': re.compile(r'在【盘点数量】处录入[^。\n]{5,100}'),
    'audit': re.compile(r'库存盘点录入后[^。\n]{0,35}盘点审核后才能生效'),
    'warning': re.compile(r'【货品查询】界面双击对应货品[^。\n]{0,120}警戒库存[^。\n]{0,40}(?:上限|下限)[^。\n]*'),
    'sync': re.compile(r'库存同步是指[^。\n]{10,180}设置同步规则[^。\n]{0,100}'),
}


def classify(query):
    # The system's generic inbound flow is not evidence of the initial-stock workflow.
    if re.search(r'期初|初始|初始化', query) and re.search(r'库存|入库|期初', query):
        return 'initial'
    if not re.search(r'库存', query) or not re.search(r'设置|设定|配置|调整|修改|录入|怎么设|如何设', query):
        return ''
    if re.search(r'预警|警戒|安全库存|阈值|上下限|上限|下限|同步|回传|店铺|网店|平台|入库|出库|可用|可售|盘点|锁定|锁库|仓库|分仓|补货|冻结|批次|效期|保质期|序列号|唯一码', query):
        return ''
    return 'actual' if re.search(r'数量|现有|实际|调整|修改|录入', query) else 'broad'


def collect(service, query, plan, kind):
    categories = ['initial'] if kind == 'initial' else ['initial', 'count', 'audit']
    if kind == 'broad':
        categories += ['warning', 'sync']
    citations, missing = [], []
    for category in categories:
        candidates = []
        for chunk in service.source_docs.values():
            if chunk.get('visibility') != 'public' or not search.links_allowed(chunk, query, plan):
                continue
            url = urlsplit(chunk.get('url', ''))
            if not chunk.get('_uploaded') and (url.scheme not in ('http', 'https') or not url.hostname):
                continue
            text = search.evidence_text(chunk)
            for match in _PATTERNS[category].finditer(text):
                quote = match.group().strip()
                if category == 'sync':
                    quote = re.split(r'[，,]\s*那么', quote, maxsplit=1)[0]
                if not quote or MONEY.search(quote) or PRIVATE.search(quote) or ABSOLUTE.search(quote):
                    continue
                # Prefer official operational documentation over announcements or anecdotes.
                rank = (chunk.get('category') == '操作与流程', not chunk.get('_uploaded'), -len(quote))
                candidates.append((rank, chunk, quote))
        if not candidates:
            missing.append(category)
            continue
        _, chunk, quote = max(candidates, key=lambda row: row[0])
        start = search.evidence_text(chunk).index(quote)
        citation = {'id': len(citations) + 1, 'source_id': chunk['source_id'], 'chunk_id': chunk['child_id'],
                    'block_ids': chunk['block_ids'], 'title': chunk['title'], 'url': chunk['url'],
                    'section': chunk['section_path'], 'version': (chunk.get('version') or {}).get('label'),
                    'quote': quote, 'quote_range': [start, start + len(quote)], 'topic': category}
        if chunk.get('_uploaded'):
            citation['source'] = chunk.get('source_name', '')
        citations.append(citation)
    return citations, missing


def summarize(citations):
    refs = {c['topic']: c['id'] for c in citations}
    pieces = []
    if 'initial' in refs:
        pieces.append(f"已有库存可通过期初库存批量录入[{refs['initial']}]。")
    if 'count' in refs:
        text = f"盘点时可录入实际清点数量[{refs['count']}]"
        if 'audit' in refs:
            text += f"，盘点录入后需审核才能生效[{refs['audit']}]"
        pieces.append(text + '。')
    if 'warning' in refs:
        pieces.append(f"库存预警可设置警戒库存上下限[{refs['warning']}]。")
    if 'sync' in refs:
        pieces.append(f"店铺库存同步需要匹配平台商品并设置同步规则[{refs['sync']}]。")
    if not pieces:
        return '当前资料不足以核实具体操作，请提供使用场景或版本。'
    return '\n\n'.join(pieces)
