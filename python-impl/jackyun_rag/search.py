"""售前资料的召回、融合和证据输出。适配第七步注入的 retriever。"""
from collections import Counter
import re
import unicodedata

import numpy as np

CANDIDATE_LIMIT = 20
EVIDENCE_LIMIT = 5
CONCEPTS = (
    ('货品编号', '商品编码', '料号', '货号', '商品编号'),
    ('档案', '主数据', '商品资料', '货品资料'),
    ('规格', 'sku', '颜色尺码', '尺寸'),
    ('货品匹配', '商品映射', '规格匹配', '平台货品对应'),
    ('组套', '组合装', '套装', '礼盒', '子件'),
    ('导入', '批量建档', '上传表格', '旧品更新'),
    ('网店', '电商平台', '店铺', '网店订单'),
    ('抖店', '抖音'),
    ('淘宝', '天猫', '淘系'),
    ('手工新建', '手工录入', '补录', '人工建单'),
    ('自动审核', '自动审单', '自动批准'),
    ('异常单', '异常订单', '异常拦截'),
    ('仓库调拨', '跨仓转移', '分仓调拨', '库存调拨'),
    ('库存同步', '库存回传', '同步库存'),
    ('可用库存', '可卖库存', '可售数量', '能卖的件数', '占用库存', '锁库存'),
    ('批次', '批号', '生产批号'),
    ('效期', '保质期', '有效期'),
    ('唯一码', '序列号', '一物一码'),
    ('盘点差异', '差异盘点', '盘盈', '盘亏'),
    ('播报面单', '验货语音', '语音播报'),
    ('波次配货', '一起拣', '合批拣货', '波次拣货'),
    ('出库验货', '扫码验货', '发货复核'),
    ('打印策略', '打单配置', '面单模板', '电子面单'),
    ('物流回传', '平台同步发货', '回传单号', '上传物流', '运单回传'),
    ('一单多包', '多包裹', '多个包裹', '发两箱'),
    ('云仓', '委外仓', '三方仓', '第三方仓'),
    ('无头件', '无单收货', '无单退件', '无单退货'),
    ('退换补发', '退换补货', '换货补发', '退回补发'),
    ('补偿退款', '差额补偿', '赔付', '补差价'),
    ('物流拦截', '在途拦截', '快递拦截'),
    ('数据迁移', '迁移历史数据', '历史导入'),
    ('角色权限', '账号权限', '岗位权限', '数据范围'),
    ('入门课程', '客户经理', '上线培训'),
    ('开放平台', 'api', '接口文档', '第三方对接'),
    ('申请试用', '试用体验', '演示账号'),
    ('云商店', '云市场', '渠道商品', '渠道套餐'),
    ('顾问定制报价', '正式报价', '询价', '价格', '实价', '报价'),
    ('实施服务', '实施深度', '上线费用', '交付范围'),
    ('按年', '年费', '按单', '订单体量', '订单单量', '扣量'),
    ('续购', '续费', '加购', '扩容'),
    # ── ERP 客服口语/简称映射（仅扩展检索词，不改变路由与原问题）──
    ('销售订单', '单子', '销售单', '开单', '建单', '下单', '淘宝订单'),
    ('期初库存', '老货', '老库存', '以前的库存', '上线前库存', '期初', '初始库存'),
    ('库存盘点', '点数', '盘货', '盘点', '盘点单', '盘点数量'),
    ('退款', '退钱', '退费', '退款'),
    ('超卖', '卖超', '超卖'),
    ('修改', '填错', '录错', '开错', '改错', '修改'),
    ('分销商库存同步', '分销商', '看到我的库存', '给分销商看'),
    ('库存预警', '货不够', '缺货', '库存不足', '预警', '警戒'),
    ('审核', '复核', '审核', '审批'),
    ('多平台库存同步', '多个网店', '多店', '多平台', '共享库存', '同一批货'),
    ('采购入库', '采购入库', '采购进货', '进货入库'),
    ('货品条码', '商品条码', '货品条码', '条码'),
)
WORD = re.compile(r'[\u3400-\u9fff]+|[a-z]+[a-z0-9.-]*|[0-9]+(?:\.[0-9]+)*')
VERSION = re.compile(r'(?i)(?<![\d.])v\s*(\d+(?:\.\d+){1,2})(?![\d.])')
CHANNELS = re.compile(r'华为云|云商店|云市场|marketplace', re.I)
TRIAL = re.compile(r'试用|体验入口|演示账号|体验账号')
TRAINING = re.compile(r'培训|上线支持|上线指导')
COMMERCIAL = ('报价转接', '商务条件')


def normalize(text):
    return ''.join(unicodedata.normalize('NFKC', text).casefold().split())


def tokens(text):
    parts = WORD.findall(unicodedata.normalize('NFKC', text).casefold())
    result = []
    for part in parts:
        if '\u3400' <= part[0] <= '\u9fff' and len(part) > 1:
            result.extend(part[i:i + 2] for i in range(len(part) - 1))
        else:
            result.append(part)
    return result


def expanded_terms(query):
    key = normalize(query)
    # 已经出现规范词的查询不再重复扩展，避免把“设置预警”稀释成泛泛的“库存预警”。
    return [group[0] for group in CONCEPTS
            if group[0] not in key and any(alias in key for alias in group)]


class BM25:
    def __init__(self, texts):
        postings = {}
        counters = [Counter(tokens(text)) for text in texts]
        lengths = np.array([sum(d.values()) for d in counters], dtype='float32')
        self.size = len(texts)
        self.length_norm = 1.2 * (0.25 + 0.75 * lengths / max(1.0, lengths.mean()))
        for i, counts in enumerate(counters):
            for term, freq in counts.items():
                postings.setdefault(term, []).append((i, freq))
        self.postings = {term: np.asarray(posting, dtype=int).T for term, posting in postings.items()}

    def score(self, query):
        scores = np.zeros(self.size)
        for term in set(tokens(query)):
            posting = self.postings.get(term)
            if posting is not None:
                positions, freq = posting
                idf = np.log1p((self.size - len(positions) + .5) / (len(positions) + .5))
                scores[positions] += idf * 2.2 * freq / (freq + self.length_norm[positions])
        return scores


def order(scores, allowed, limit):
    ranked = np.argsort(-scores, kind='stable')
    return [int(i) for i in ranked if i in allowed][:limit]


def fuse(channels, allowed, limit=CANDIDATE_LIMIT, *, k=60):
    scores = {}
    for weight, ranked in channels:
        for rank, index in enumerate(ranked, 1):
            if index in allowed:
                scores[index] = scores.get(index, 0) + weight / (k + rank)
    return sorted(scores, key=lambda i: (-scores[i], i))[:limit]


def evidence_text(chunk):
    cta = chunk.get('page_cta') or []
    return chunk['body'] + '\n' + '\n'.join(str(part) for part in cta)


def links_allowed(chunk, query, plan):
    visibility = chunk['visibility']
    if visibility not in plan['filters']['visibility_allow'] or visibility == 'reference_only':
        return False
    if visibility == 'channel_limited' and not CHANNELS.search(query):
        return False
    match = VERSION.search(query)
    if plan['filters']['require_version_match'] and match:
        label = str((chunk.get('version') or {}).get('label') or '')
        found = VERSION.search(label)
        return bool(found and found[1] == match[1])
    return True


class Search:
    def __init__(self, children, cards, embeddings, card_embeddings):
        self.children = children
        self.cards = cards
        self.embeddings = embeddings
        self.card_embeddings = card_embeddings
        self.by_id = {chunk['child_id']: i for i, chunk in enumerate(children)}
        self.source_chunks = {}
        for i, chunk in enumerate(children):
            self.source_chunks.setdefault(chunk['source_id'], []).append(i)
        self.text = BM25([chunk['embed_text'] for chunk in children])
        self.cta = BM25([' '.join(chunk['page_cta']) for chunk in children])
        self.headings = BM25([' '.join([chunk['title'], *chunk['section_path']]) for chunk in children])
        self.card_terms = [self.text.score(card['topic'] + ' ' + card['question']) for card in cards]

    def candidates(self, query, plan, vectors, live=None):
        if plan['must_stop_before_retrieval']:
            raise ValueError('守卫路由不应进入召回')
        allowed = {i for i, chunk in enumerate(self.children) if links_allowed(chunk, query, plan)}
        dense_scores, dense_expanded = (self.embeddings @ vectors.T).T
        lexical_scores = self.text.score(query)
        expansion = ' '.join(expanded_terms(query))
        headings = self.headings.score(query) + .55 * self.headings.score(expansion)
        lexical_expanded = lexical_scores + .58 * self.text.score(expansion) + .52 * headings
        raw_dense = order(dense_scores, allowed, 30)
        raw_lexical = order(lexical_scores, allowed, 30)
        if live:
            raw_dense = [self.by_id[id_] for id_ in live('dense', query, vectors[0], allowed) if id_ in self.by_id]
            raw_lexical = [self.by_id[id_] for id_ in live('lexical', query, vectors[0], allowed) if id_ in self.by_id]
        norm_dense = order(.65 * dense_scores + .35 * dense_expanded, allowed, 30)
        norm_lexical = order(lexical_expanded, allowed, 30)
        if len(self.cards):
            card_scores = .7 * (self.card_embeddings @ vectors[0]) + .3 * (self.card_embeddings @ vectors[1])
            # Seed original evidence from nearby cards; card paraphrases never count as citations.
            proposals = {}
            for card_rank, card_id in enumerate(np.argsort(-card_scores, kind='stable')[:3], 1):
                for source_rank, source in enumerate(self.cards[card_id]['source_ids']):
                    positions = [i for i in self.source_chunks.get(source, ()) if i in allowed]
                    if not positions:
                        continue
                    top = max(positions, key=lambda i: dense_scores[i] + .027 * lexical_expanded[i]
                              + .027 * self.card_terms[card_id][i])
                    weight = 1 / (2 + card_rank + .14 * source_rank)
                    proposals[top] = max(proposals.get(top, 0), weight)
            hints = sorted(proposals, key=lambda i: (-proposals[i], i))
        else:
            hints = []
        baseline = fuse(((1, raw_dense), (1, raw_lexical)), allowed)
        expanded = fuse(((.85, norm_dense), (1.25, norm_lexical)), allowed)
        policy_hints = self.policy_hints(query, plan, allowed, lexical_expanded, dense_scores)
        channels = ((.85, norm_dense), (1.25, norm_lexical), (.65, hints), (.75, policy_hints))
        ranked = fuse(channels, allowed, limit=len(allowed))
        reserved = set(policy_hints[:2])
        remaining = [i for i in ranked if i not in reserved]
        selected = reserved | set(remaining[:CANDIDATE_LIMIT - len(reserved)])
        pool = [i for i in ranked if i in selected][:CANDIDATE_LIMIT]
        # Lexical scores locate named functions; embedding preserves paraphrased intent.
        scores = .60 * _scaled(lexical_expanded, pool) + .40 * _scaled(dense_scores, pool)
        sorted_pool = [pool[i] for i in np.argsort(-scores, kind='stable')]
        return {
            'dense': raw_dense[:CANDIDATE_LIMIT], 'lexical': raw_lexical[:CANDIDATE_LIMIT],
            'baseline_rrf': baseline, 'expanded_no_qa': expanded, 'candidate': pool,
            'sorted': sorted_pool, 'hints': hints, 'policy_hints': policy_hints,
        }

    def policy_hints(self, query, plan, allowed, lexical, dense):
        selected = []
        if plan['route'] in COMMERCIAL:
            selected = [i for i in allowed if self.children[i]['category'] == '费用与报价'
                        and self.children[i]['evidence_role'] in ('核心', '渠道限定')]
            values = dense + .025 * lexical
        elif TRIAL.search(query):
            actions = self.cta.score('试用 申请试用 试用体验')
            selected = [i for i in allowed if actions[i] > 0
                        and self.children[i]['template'] in ('solution', 'brief')]
            values = dense + .025 * lexical + .24 * actions
        elif TRAINING.search(query):
            selected = [i for i in allowed if self.children[i]['category'] in ('实施与对接', '产品与选型')
                        and re.search(r'入门|培训|服务中心|客户经理', self.children[i]['title']
                                      + self.children[i]['body'])]
            values = dense + .02 * lexical
        else:
            return []
        ranked = sorted(selected, key=lambda i: (-values[i], i))
        seen = set()
        hints = []
        for i in ranked:
            source = self.children[i]['source_id']
            if source not in seen:
                seen.add(source)
                hints.append(i)
        return hints[:4]

    @staticmethod
    def rank_with_model(ordering, model_scores):
        plain = _scaled(np.asarray(model_scores), list(range(len(ordering))))
        prior = np.linspace(1.0, 0.0, len(ordering))
        mixed = .40 * plain + .60 * prior
        return [ordering[i] for i in np.argsort(-mixed, kind='stable')]

    def rerank_passage(self, i):
        chunk = self.children[i]
        header = ' › '.join([chunk['title'], *chunk['section_path']])
        return header + '\n' + evidence_text(chunk)

    def sources(self, order_):
        return [
            {'child_id': chunk['child_id'], 'source_id': chunk['source_id'], 'url': chunk['url'],
             'section_path': chunk['section_path'], 'block_ids': chunk['block_ids'],
             'text': evidence_text(chunk), 'visibility': chunk['visibility'],
             'version': chunk['version'], 'evidence_role': chunk['evidence_role']}
            for chunk in (self.children[i] for i in order_[:EVIDENCE_LIMIT])
        ]


def _scaled(scores, positions):
    chosen = np.asarray([scores[i] for i in positions])
    if not len(chosen):
        return chosen
    span = chosen.max() - chosen.min()
    return (chosen - chosen.min()) / span if span > 0 else np.zeros(len(chosen))
