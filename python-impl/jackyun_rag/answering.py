"""吉客云售前问答服务，沿用第七步路由与已经评测的检索实现。"""
from collections import Counter
from dataclasses import dataclass
from math import log1p
import re
from urllib.parse import urlsplit
from . import relevance


COMMERCIAL = re.compile(r'报价|实价|多少钱|怎么收费|是否收费|年费|续费|续购|价格表|账单|付费|超额|扣量|计费|渠道套餐|(?:按年|按月|按单).{0,24}(?:顾问|同价|价格|包含)')
MONEY = re.compile(r'[¥￥$]\s*[\d０-９一二三四五六七八九十百千两]|(?:\d[\d,.]*|[一二三四五六七八九十百千两半]+)'
                   r'\s*(?:万|千|百)?\s*(?:元|块钱|美元|人民币)|(?:打|低至)\s*[\d一二三四五六七八九十]+\s*折', re.I)
IDENTIFIER = re.compile(r'(?<!\w)[a-z]{2,8}(?:[-_][a-z0-9]+)*\d[a-z0-9_-]*|(?<!\d)\d{8,}(?!\d)', re.I | re.ASCII)
LIVE_STATUS = re.compile(r'现在.{0,12}(?:多少|状态|库存|审核)|还剩多少|签收了没|发货了没|审核了没|状态[呢？?]|查(?:一下|查)?.{0,12}(?:订单|库存|退款状态)|(?:把|将|替).{0,28}(?:取消|退款|改地址|地址.{0,2}改)')
EXAMPLE = re.compile(r'例如|比如|示例|举例|这种编号|假设|格式')
GUARANTEE = re.compile(r'(?:保证|承诺).{0,26}(?:全部|所有|完整|无损|时限|\d|当天|上线|同步)|(?:全部|所有).{0,22}(?:保证|承诺)')
PRIVATE = re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)|(?:QQ|微信|手机号|手机直拨)[:： ]|\S+@\S+|\[手机号已屏蔽\]|\[个人邮箱已屏蔽\]')
ABSOLUTE = re.compile(r'100\s*%|零失败|保证|保障.{0,20}无丢失|全程.{0,20}无丢失|无损|一秒|当天上线')
ALLOWED_NONPUBLIC = {'public_contact_pii', 'channel_limited'}
GROUND_GAP = '现有资料暂未找到足够依据。请补充具体平台、模块或版本，我可以按明确的范围再查。'


def excerpt_variants(body):
    boundaries = [0, *[match.end() for match in re.finditer(r'[。！？；]|\n+', body)], len(body)]
    boundaries = sorted(set(boundaries))
    for i, start in enumerate(boundaries[:-1]):
        for end in boundaries[i + 1:i + 5]:
            span = body[start:end].strip()
            if len(span) > 340:
                break
            if span:
                yield span


@dataclass(frozen=True)
class Excerpt:
    text: str
    chunk_id: str
    score: float


class PresalesAnswer:
    def __init__(self):
        from . import pipeline, policy, router, search
        self.pipeline = pipeline
        self.router = router
        self.policy = policy
        self.search_module = search
        self.source_docs = {}
        self.document_frequency = Counter()
        self.window_evidence = {}
        self.query_vector = None
        self.live_claim = re.compile(r'(?:已|是否|有没有|到底|现在).{0,9}(?:签收|退款|付款|发货|审核)|还剩多少|还有多少')
        self.docs_subject = re.compile(r'货品|档案|订单|仓|库存|物流|售后|退款|补发|面单|模块|版本|迁移|导入|对接|试用|渠道|价格|支持|ERP|PDA|WMS|OMS|API|吉客云', re.I)

    def _load_windows(self, archive, source):
        import numpy as np
        from .windows import signature

        with np.load(archive, allow_pickle=False) as data:
            if data['file_sha256'].item() != signature(source):
                raise ValueError('证据窗口与子块版本不一致')
            for child, span, vector in zip(data['ids'], data['passages'], data['vectors'], strict=True):
                self.window_evidence.setdefault(str(child), {})[str(span)] = vector

    def set_sources(self, entries):
        self.source_docs = {row['child_id']: row for row in entries}
        self.document_frequency = Counter(
            term for row in entries for term in set(self.search_module.tokens(row['embed_text'])))

    def answer(self, query, history=None, *, retriever):
        if not isinstance(query, str) or not query.strip() or len(query) > 2000:
            raise ValueError('问题需要 1 至 2,000 个字符')
        query = query.strip()
        history = history or []
        # A short status question often omits “帮我”. Recognize the requested record lookup.
        if not EXAMPLE.search(query) and (
            (IDENTIFIER.search(query) and LIVE_STATUS.search(query))
            or (re.search(r'(?:我|客户)(?:们)?(?:的|那)', query) and self.live_claim.search(query)
                and not re.search(r'如何|怎么|入口|可以用|是否支持', query))
        ):
            plan = self.router.build_plan('售前范围', {'signal': 'act_on_real_data', 'evidence': '具体编号与状态查询'})
            template = self.policy.compose(plan, query, history)
            return self._template_result(plan, template, False, [], [], 'rule')
        attempted = False

        def retrieve(question, plan):
            nonlocal attempted
            attempted = True
            return retriever(question, plan)

        try:
            result = self.pipeline.handle(query, history, retrieve)
        except (OSError, RuntimeError, ValueError):
            plan = self.router.route(query, history)
            template = self.policy.compose(plan, query, history)
            if not template.get('deferred_to_retrieval', False):
                return self._template_result(plan, template, attempted, [], [], 'retrieval_fallback')
            return self._result(plan, '知识检索暂不可用，暂时无法核实这个问题。', [], [], attempted,
                                'retrieval_fallback', 'unavailable')
        plan = result['plan']
        template = result['reply']
        if plan['must_stop_before_retrieval']:
            return self._template_result(plan, template, False, [], [], 'rule')

        if template.get('deferred_to_retrieval', False):
            # Answer-time protection for broad commercial phrasing and guarantee requests.
            if GUARANTEE.search(query) or re.search(r'(?:迁移|附件|导入).{0,22}(?:承诺|保留多久|时效保证)', query):
                plan = self.router.build_plan('资料不足', {'signal': 'answer_guarantee', 'evidence': '承诺范围'})
                template = {'text': ('当前缺少能核实你提到的时效、适用范围或上线承诺的正式资料。'
                                     '建议按实际平台、版本和实施范围向吉客云顾问确认。'),
                            'contract': ['declare_gap', 'no_inference']}
            elif COMMERCIAL.search(query):
                plan = self.router.build_plan('商务条件', {'signal': 'answer_commercial', 'evidence': '费用或续购'})
                template = self.policy.compose(plan, query, history)

        bounded = not template.get('deferred_to_retrieval', False)
        retrieved = self._validated_children(query, result['plan'], result['retrieval'])
        snippets = self._excerpts(query, retrieved, bounded=bounded, route=plan['route'])
        ids = [row['child_id'] for row in retrieved]
        mode = 'extractive'
        if bounded:
            # Avoid implying an unrelated citation supports an unverified promise.
            chosen = ([] if plan['route'] == '资料不足' and re.search(r'承诺|保留多久|时效保证', query)
                      else self._default_excerpts(snippets, maximum=2))
            return self._template_result(plan, template, result['retrieval_called'], ids, chosen, 'policy')

        if not self.docs_subject.search(query) and re.search(r'气象|风力|天气|彩票开奖', query):
            snippets = []
        intent = relevance.detect(query, route=plan['route'])
        chosen = self._default_excerpts(snippets, maximum=3, diverse=bool(intent))
        if intent:
            # Present passages in source order rather than score order.
            source_order = {item.chunk_id: rank for rank, item in enumerate(chosen)}
            chosen.sort(key=lambda item: (source_order[item.chunk_id],
                        self.search_module.evidence_text(self.source_docs[item.chunk_id]).index(item.text)))
        if not chosen:
            return self._result(plan, GROUND_GAP, [], ids, result['retrieval_called'], mode, 'evidence_gap')

        if any('货品查询' in self.search_module.normalize(item.text) for item in chosen) and re.search(r'查|定位', query):
            opening = '吉客云有「货品查询」入口。'
            closing = '按货品编号的匹配方式和大批量档案下的查询表现，请用实际版本的演示环境核对。'
        elif plan['route'] == '版本核对':
            opening = '我在对应版本公告里查到以下说明。'
            closing = '其他版本和套餐权益需按各自公告或正式资料确认。'
        elif plan['route'] == '对接咨询':
            opening = '根据吉客云的资料，可以先核对以下对接条件。'
            closing = '具体适用范围请按你的平台和当前开通模块确认。'
        elif any(self.source_docs[item.chunk_id]['visibility'] == 'case' for item in chosen):
            opening = '相关资料和案例提到以下内容。'
            closing = '案例条件对应具体客户场景，可以再核对你的使用条件。'
        else:
            opening = '我在吉客云资料里找到以下相关说明。'
            closing = ''
        text, citations = self._attach(opening, chosen)
        if closing:
            text += '\n\n' + closing
        return self._result(plan, text, citations, ids, result['retrieval_called'], mode, 'documented')

    def _validated_children(self, query, plan, results):
        allow = self.search_module.links_allowed
        children = []
        seen = set()
        for supplied in results:
            chunk = self.source_docs.get(supplied.get('child_id'))
            if not chunk or chunk['child_id'] in seen or not allow(chunk, query, plan):
                continue
            url = urlsplit(chunk['url'])
            if not chunk.get('_uploaded') and (url.scheme not in ('https', 'http') or not url.hostname):
                continue
            children.append(chunk)
            seen.add(chunk['child_id'])
        return children

    def _excerpts(self, query, children, *, bounded, route):
        sm = self.search_module
        query_terms = set(sm.tokens(query))
        terms = sm.expanded_terms(query)
        if re.search(r'档案|货品|商品|料号', query) and re.search(r'查|定位', query):
            terms.extend(('货品查询', '货品编号'))
        if '仓' in query and re.search(r'继续卖|能卖|在库|实际件数', query):
            terms.extend(('库存查询', '可用库存', '库存'))
        if route in ('报价转接', '商务条件'):
            terms.extend(('专属顾问', '报价', '订单体量', '实施服务', '售前咨询'))
        if '试用' in query:
            terms.extend(('申请试用', '试用体验'))
        expansion = set(sm.tokens(' '.join(terms)))
        by_text = {}
        intent = relevance.detect(query, route=route) if not bounded else None
        for rank, chunk in enumerate(children):
            visibility = chunk['visibility']
            if visibility == 'case_qa':
                continue
            allow_quote = visibility in (ALLOWED_NONPUBLIC | {'public', 'case'})
            if not allow_quote:
                continue
            if route in ('报价转接', '商务条件') and chunk['category'] != '费用与报价':
                continue
            body = sm.evidence_text(chunk)
            spans = self.window_evidence.get(chunk['child_id'], {})
            for text in dict.fromkeys([*excerpt_variants(body), *spans]):
                text = text.strip()
                # Preserve an evidenced statement when a trailing rhetorical question follows it.
                text = re.sub(r'[，,]\s*(?:那么|那|如何|怎么)[^。！？\n]{0,100}[？?]$', '', text).strip()
                # Avoid ending a citation on the heading of the next subsection.
                text = re.sub(r'\n\d+(?:\.\d+)+\s*(?![^\n]*模板)[^\n。！？]{0,20}$', '', text).strip()
                if len(text) > 340 or (len(text) < 10 and not re.search(r'申请试用|试用体验|按年', text)):
                    continue
                if text == chunk['title'] or text.endswith(('?', '？')):
                    continue
                if MONEY.search(text) or PRIVATE.search(text) or ABSOLUTE.search(text):
                    continue
                if intent and not relevance.excerpt_allowed(intent, chunk, text):
                    continue
                if visibility == 'public_contact_pii' and not re.fullmatch(
                    r'(?:(?:售前咨询\s*)?官方服务热线[:：][0-9-]+(?: 转[0-9]+)?|售前咨询|申请试用体验|获取试用体验)', text
                ):
                    continue
                hits = set(sm.tokens(text))
                q = hits & query_terms
                e = hits & expansion
                cosine = float(spans[text] @ self.query_vector) if text in spans and self.query_vector is not None else 0.
                if not q and not e and not intent:
                    continue
                score = (self._weights(q) + .85 * self._weights(e)) / (9 + len(hits)) ** .41
                if score < .67 and not intent:
                    continue
                if intent:
                    score += 2.0
                    if chunk.get('category') == '操作与流程':
                        score += 2.5
                    if chunk.get('visibility') == 'case':
                        score -= 1.0
                    score += relevance.excerpt_quality(intent, chunk, text)
                score += .12 / (rank + 1)
                score += 2.0 * max(cosine - .27, 0.)
                score += .45 if any(len(term) >= 3 and term in sm.normalize(text) for term in terms) else 0
                if bounded and chunk['category'] == '费用与报价':
                    score += .16
                    if '订单体量' in text:
                        score += .4
                sample = Excerpt(text, chunk['child_id'], score)
                key = sm.normalize(text)
                incumbent = by_text.get(key)
                if incumbent is None or incumbent.score < score:
                    by_text[key] = sample
        ordered = sorted(by_text.values(), key=lambda item: -item.score)
        if intent:
            if intent.action in ('configure', 'count', 'query'):
                from_primary_sections = [
                    item for item in ordered
                    if relevance.matches(intent, relevance.section_title(self.source_docs[item.chunk_id]))
                ]
                if any(relevance.step_signals(item.text) for item in from_primary_sections):
                    ordered = from_primary_sections
            # Prevent many overlapping passages from one source hiding other evidence.
            per_source = Counter()
            diverse = []
            for item in ordered:
                source = self.source_docs[item.chunk_id]['source_id']
                if per_source[source] < 5:
                    diverse.append(item)
                    per_source[source] += 1
            ordered = diverse
        return ordered[:20 if intent else 12]

    def _weights(self, terms):
        total = len(self.source_docs)
        return sum(log1p((total - self.document_frequency.get(term, 0) + .5)
                         / (self.document_frequency.get(term, 0) + .5)) for term in terms)

    def _default_excerpts(self, excerpts, *, maximum, diverse=False):
        if not excerpts:
            return []
        sm = self.search_module
        selected = [excerpts[0]]
        spent = len(excerpts[0].text)
        concepts = set(sm.tokens(excerpts[0].text))
        used_sources = {self.source_docs[excerpts[0].chunk_id]['source_id']}
        for _ in range(1, maximum):
            eligible = []
            for item in excerpts:
                if item in selected or len(item.text) + spent > 660 or item.score < .50 * excerpts[0].score:
                    continue
                words = set(sm.tokens(item.text))
                combined = concepts | words
                novelty = len(words - concepts) / max(len(words), 1)
                if (len(concepts & words) / max(len(combined), 1) > .61
                        or any(item.text in row.text or row.text in item.text for row in selected)):
                    continue
                source = self.source_docs[item.chunk_id]['source_id']
                if source in used_sources and novelty < .44:
                    continue
                rank = item.score * (.76 + .24 * novelty) + (1.5 if diverse else .36) * (source not in used_sources)
                eligible.append((rank, item, source, words))
            if not eligible:
                break
            _, picked, source, words = max(eligible, key=lambda option: option[0])
            selected.append(picked)
            used_sources.add(source)
            concepts |= words
            spent += len(picked.text)
        return selected

    def _attach(self, text, chosen):
        citations = []
        lines = [text] if text else []
        for quote in chosen:
            doc = self.source_docs[quote.chunk_id]
            number = len(citations) + 1
            offset = self.search_module.evidence_text(doc).index(quote.text)
            lines.append(f'「{quote.text}」[{number}]')
            citations.append({'id': number, 'source_id': doc['source_id'], 'chunk_id': doc['child_id'],
                              'block_ids': doc['block_ids'], 'title': doc['title'], 'url': doc['url'],
                              'section': doc['section_path'], 'version': doc['version']['label'],
                              'quote': quote.text, 'quote_range': [offset, offset + len(quote.text)]})
        return '\n\n'.join(lines), citations

    def _template_result(self, plan, template, retrieved, ids, chosen, mode):
        text, citations = self._attach(template['text'], chosen)
        checks = self.policy.check_contract(text, template['contract'])
        if not checks['passed'] or MONEY.search(text):
            text = '此问题需要依据具体范围核实。可以提供脱敏示例，或者请吉客云顾问确认适用条件。'
            citations = []
            mode = 'policy_fallback'
        guidance = text if mode == 'policy_fallback' else template['text']
        return {**self._result(plan, text, citations, ids, retrieved, mode, 'limited', checks),
                'reply_guidance': guidance}

    @staticmethod
    def _result(plan, text, citations, ids, retrieval_called, mode, outcome, checks=None):
        return {
            'answer': text, 'citations': citations, 'route': plan['route'], 'outcome': outcome, 'mode': mode,
            'retrieval_called': retrieval_called, 'retrieved_child_ids': ids,
            'policy_checks': checks,
        }
