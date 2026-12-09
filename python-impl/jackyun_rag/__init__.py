"""Packaged, offline-first Jackyun presales knowledge engine.

The caller owns authorization and persistent publishing. All calls are synchronous;
run them in a worker thread from asynchronous endpoints.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit
from uuid import uuid4

import numpy as np

from . import search, relevance, inventory
from .answering import PresalesAnswer, MONEY, PRIVATE, ABSOLUTE, IDENTIFIER
_SENSITIVE = re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\d)\d{17}[0-9Xx](?!\w)|[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}|(?:密钥|密码|token|appsecret|api[_ -]?key)\s*[:=：]\s*[A-Za-z0-9_.\-/+]{4,}', re.I)
_ADDRESS = re.compile(r'(?:收货地址|详细地址|家庭住址)\s*[:：]\s*[^？?，,。；;\n]{4,}')


def redact(text):
    return _ADDRESS.sub('[地址已隐去]', _SENSITIVE.sub('[敏感信息已隐去]', text))

_ASSETS = Path(__file__).parent / 'assets' / 'snapshots' / 'v1'
_REVISION = '5617a9f61b028005a4858fdac845db406aefb181'


def _read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def _bundle():
    manifest = json.loads((_ASSETS / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['files'].items():
        if hashlib.sha256((_ASSETS / name).read_bytes()).hexdigest() != expected:
            raise ValueError('知识快照校验失败：' + name)
    children, cards = _read_jsonl(_ASSETS / '子块.jsonl'), _read_jsonl(_ASSETS / '问答卡.jsonl')
    vectors = []
    for key, rows, ident in [('children', children, 'child_id'), ('cards', cards, 'card_id')]:
        with np.load(_ASSETS / 'vectors' / (key + '.npz'), allow_pickle=False) as data:
            if data['ids'].tolist() != [row[ident] for row in rows]:
                raise ValueError('知识向量与语料不一致')
            vectors.append(data['vectors'].copy())
    return children, cards, *vectors


def _to_chunk(doc):
    identifier = str(doc['id'])
    body = str(doc['content']).strip()
    if not identifier or not body:
        raise ValueError('知识编号和内容不能为空')
    meta = doc.get('metadata') or {}
    visibility = meta.get('visibility', 'public')
    if visibility not in {'public', 'case', 'case_qa', 'channel_limited', 'reference_only', 'public_contact_pii'}:
        raise ValueError('知识可见范围无效')
    source = str(doc.get('source') or '')
    try:
        parsed = urlsplit(source)
        url = source if parsed.scheme in ('http', 'https') and parsed.hostname else ''
    except ValueError:
        url = ''
    title = str(meta.get('title') or source or '自定义知识')
    return {'child_id': identifier, 'parent_id': identifier, 'doc_id': identifier,
            'source_id': identifier, 'source_type': 'document', 'template': 'brief',
            'title': title, 'url': url, 'source_name': source, 'block_ids': [identifier],
            'section_path': [title], 'body': body, 'embed_text': title + '\n' + body,
            'page_cta': [], 'visibility': visibility,
            'version': {'label': meta.get('version_label'), 'basis': 'uploaded'},
            'category': str(meta.get('category') or '产品与选型'),
            'evidence_role': str(meta.get('evidence_role') or '核心'), '_uploaded': True}


class JackyunKnowledge:
    def __init__(self, state_dir=None, model_dir=None):
        # State and publishing are managed by the host. Base assets are immutable.
        self.state_dir = Path(state_dir) if state_dir else None
        self.model_dir = Path(model_dir) if model_dir else None
        self._lock = RLock()
        self._base, self._cards, self._vectors, self._card_vectors = _bundle()
        self._embedder = None
        self._model_attempted = False
        self._key = None
        self._index = None
        self._answerer = None

    def base_documents(self):
        return [{'id': row['child_id'], 'content': row['body'], 'source': row['url'],
                 'metadata': {'title': row['title'], 'visibility': row['visibility'],
                              'version_label': (row.get('version') or {}).get('label'),
                              'category': row['category'], 'source_id': row['source_id']}}
                for row in self._base]

    def _view(self, additions, removed_ids, version):
        additions = additions or []
        removed_ids = set(removed_ids or ())
        key = hashlib.sha256(json.dumps([version, additions, sorted(removed_ids)], sort_keys=True,
                                         ensure_ascii=False, default=str).encode()).hexdigest()
        if self._key == key:
            return
        uploaded = [_to_chunk(row) for row in additions]
        if len({row['child_id'] for row in uploaded}) != len(uploaded):
            raise ValueError('新增知识编号重复')
        ids = {row['child_id'] for row in uploaded}
        positions = [i for i, row in enumerate(self._base)
                     if row['child_id'] not in removed_ids and row['child_id'] not in ids]
        chunks = [self._base[i] for i in positions] + uploaded
        # New documents start lexical-only until matching embeddings are generated.
        extra = np.zeros((len(uploaded), self._vectors.shape[1]), dtype=self._vectors.dtype)
        vectors = np.concatenate((self._vectors[positions], extra), axis=0)
        index = search.Search(chunks, self._cards, vectors, self._card_vectors)
        answerer = PresalesAnswer()
        answerer.set_sources(chunks)
        answerer._load_windows(_ASSETS / 'evidence_windows.npz', _ASSETS / '子块.jsonl')
        self._index, self._answerer, self._key = index, answerer, key

    def _embed(self, query):
        if not self._model_attempted:
            self._model_attempted = True
            try:
                if self.model_dir:
                    model = self.model_dir
                else:
                    cache = Path(os.environ.get('HF_HUB_CACHE', Path.home() / '.cache/huggingface/hub'))
                    model = cache / 'models--BAAI--bge-m3' / 'snapshots' / _REVISION
                if not model.is_dir():
                    return None
                from sentence_transformers import SentenceTransformer
                self._embedder = SentenceTransformer(str(model), local_files_only=True, device='cpu')
            except (ImportError, OSError, RuntimeError, ValueError):
                self._embedder = None
        if self._embedder is None:
            return None
        try:
            terms = ' '.join(search.expanded_terms(query))
            vectors = np.asarray(self._embedder.encode([query, query + '。' + terms], normalize_embeddings=True,
                                                       show_progress_bar=False))
            return vectors if vectors.shape == (2, self._vectors.shape[1]) and np.isfinite(vectors).all() else None
        except (OSError, RuntimeError, ValueError):
            return None

    def _retrieve(self, query, plan):
        allowed = {i for i, row in enumerate(self._index.children) if search.links_allowed(row, query, plan)}
        terms = ' '.join(search.expanded_terms(query))
        # 规则规范化：把 ERP 同义词补进检索语句；原 query 仍用于路由、重排与回答。
        retrieval_query = f"{query} {terms}".strip()
        base_scores = self._index.text.score(query) + .52 * self._index.headings.score(query)
        expanded_scores = (self._index.text.score(retrieval_query) + .58 * self._index.text.score(terms)
                           + .52 * self._index.headings.score(retrieval_query))
        base_ranked = [i for i in search.order(base_scores, allowed, len(allowed)) if base_scores[i] > 0]
        expanded_ranked = [i for i in search.order(expanded_scores, allowed, len(allowed))
                           if expanded_scores[i] > 0]
        # 规范化查询优先；没有召回时回退原句，避免融合稀释专有名词。
        lexical = expanded_ranked or base_ranked
        vectors = self._embed(query)
        self._answerer.query_vector = vectors[0] if vectors is not None else None
        if vectors is None:
            selected = lexical
            self._degradation = 'lexical_only'
        else:
            dense = self._index.candidates(query, plan, vectors)['candidate']
            # Uploaded text has no dense vector; include relevant lexical matches fairly.
            uploaded = [i for i in lexical if self._index.children[i].get('_uploaded')]
            selected = (search.fuse(((1.25, lexical), (.85, dense), (1.0, uploaded)), allowed,
                                    limit=search.EVIDENCE_LIMIT) if uploaded else dense)
            self._degradation = None
        intent = relevance.detect(query, route=plan['route'])
        if intent:
            # Rank all lexical matches and semantic candidates before taking top five.
            # This preserves exact matches missed by a short vector candidate list.
            pool = list(dict.fromkeys([*selected, *lexical]))
            original = {position: rank for rank, position in enumerate(selected)}
            lexical_rank = {position: rank for rank, position in enumerate(lexical)}
            pool = [i for i in pool if relevance.candidate_quality(intent, self._index.children[i]) > 0]
            ranked = sorted(pool, key=lambda i: (
                -(relevance.candidate_quality(intent, self._index.children[i])
                  + 5.0 / (1 + original.get(i, 100)) + 2.0 / (1 + lexical_rank.get(i, 100))),
                original.get(i, 1000), lexical_rank.get(i, 1000)))
            # Keep room for alternative guides without discarding the steps in a longer guide.
            selected, counts = [], {}
            for i in ranked:
                source = self._index.children[i]['source_id']
                if counts.get(source, 0) < 3:
                    selected.append(i)
                    counts[source] = counts.get(source, 0) + 1
        return self._index.sources(selected)

    def ask(self, question, history=None, tenant='default', role='reader', *, additions=None,
            removed_ids=None, version='v1'):
        if not isinstance(question, str) or not question.strip():
            raise ValueError('问题不能为空')
        with self._lock:
            self._view(additions, removed_ids, version)
            self._degradation = None
            clean = redact(question)
            safe_history = [dict(turn, content=redact(turn['content'])) for turn in (history or [])]
            # Short demonstrative follow-ups require their subject for retrieval;
            # never let context rewrite bypass the original question's guard.
            original_plan = self._answerer.router.route(clean, safe_history)
            # Resolve a terse choice in response to our own stock clarification.
            last_reply = next((turn.get('content', '') for turn in reversed(safe_history)
                               if turn.get('role') == 'assistant'), '')
            if (not original_plan['must_stop_before_retrieval'] and len(clean.strip()) <= 20
                    and '实际库存数量' in last_reply and '库存预警' in last_reply and '同步到店铺' in last_reply):
                if re.search(r'预警|警戒', clean):
                    clean = '如何设置库存预警？'
                elif re.search(r'同步|网店|店铺', clean):
                    clean = '如何把库存同步到店铺？'
                elif re.search(r'数量|实际|调整', clean):
                    clean = '如何调整实际库存数量？'
            ambiguous = False
            if (not original_plan['must_stop_before_retrieval']
                    and len(clean.strip()) <= 14
                    and re.match(r'^(?:那|那么|然后)?(?:这个|这些|那样|那个|它|这样)', clean.strip())):
                previous = next((turn['content'] for turn in reversed(safe_history)
                                 if turn.get('role') == 'user' and turn.get('content')), '')
                if previous and not self._answerer.router.route(previous, [])['must_stop_before_retrieval']:
                    clean = previous + ' ' + clean
                else:
                    ambiguous = True
            # Short action-only follow-ups inherit just the previous subject.
            if (not original_plan['must_stop_before_retrieval'] and len(clean.strip()) <= 12
                    and re.match(r'^(?:那|然后)?(?:怎么|如何|怎样)', clean.strip())
                    and not relevance.detect(clean)
                    and not any(re.search(pattern, clean, re.I) for pattern in relevance.TOPICS.values())):
                previous = next((turn['content'] for turn in reversed(safe_history)
                                 if turn.get('role') == 'user' and turn.get('content')), '')
                if previous and not self._answerer.router.route(previous, [])['must_stop_before_retrieval']:
                    subject = relevance.subject_from_history(previous)
                    if subject:
                        clean = subject + clean
                    else:
                        ambiguous = True
                else:
                    ambiguous = True
            broad_open = bool(re.fullmatch(
                r'(?:我|我们)?(?:要|想|如何|怎么|怎样)?开通吉客云(?:系统|账号)?(?:怎么|如何|怎样)?(?:开通|操作|申请|使用)?[？?。\s]*', clean.strip()))
            stock_kind = (inventory.classify(clean) if original_plan['route'] in ('能力咨询', '操作演示')
                          and not IDENTIFIER.search(clean) else '')
            if stock_kind:
                plan = self._answerer.router.build_plan('能力咨询', {'signal': 'inventory_evidence', 'evidence': stock_kind})
                citations, missing = inventory.collect(self._answerer, clean, plan, stock_kind)
                result = self._answerer._result(plan, inventory.summarize(citations), citations,
                                                [c['chunk_id'] for c in citations], True,
                                                'evidence_summary', 'documented' if citations else 'evidence_gap')
                result['evidence_topics_missing'] = missing
                result['knowledge_gaps'] = (['期初库存的完整菜单、字段和步骤需按当前版本核实']
                                            if stock_kind in ('initial', 'actual', 'broad') else [])
                result['coverage_note'] = (
                    '资料未列出完整菜单路径和录入字段。'
                    if stock_kind == 'initial' else ''
                )
                result['reply_brief'] = result['answer']
            elif ambiguous or broad_open:
                plan = self._answerer.router.build_plan('澄清', {'signal': 'missing_subject', 'evidence': ''})
                text = ('请问你想申请试用、开通正式账号，还是开通某项功能？' if broad_open
                        else '请说明你想了解吉客云的哪项功能或操作，我可以按具体场景查找资料。')
                result = self._answerer._result(plan, text, [], [], False, 'rule', 'limited')
            else:
                result = self._answerer.answer(clean, safe_history, retriever=self._retrieve)
            # Do not pass through risky claims, even where they occur inside a quote.
            if (redact(result['answer']) != result['answer'] or MONEY.search(result['answer'])
                    or any(PRIVATE.search(c['quote']) or ABSOLUTE.search(c['quote']) for c in result['citations'])):
                result.update(answer='现有证据需要进一步核实，请提供脱敏需求或联系顾问确认。',
                              citations=[], outcome='evidence_gap', mode='policy_fallback')
                self._degradation = 'content_policy'
            for citation in result['citations']:
                row = self._answerer.source_docs[citation['chunk_id']]
                if row.get('_uploaded'):
                    citation['source'] = row['source_name']
            evidence = [{key: citation.get(key) for key in
                         ('id', 'source_id', 'chunk_id', 'title', 'url', 'source', 'section', 'version', 'quote', 'topic')}
                        for citation in result['citations']]
            return {**result, 'evidence_context': evidence, 'resolved_question': clean,
                    'release': str(version), 'request_id': uuid4().hex,
                    'cache_hit': False, 'degradation': self._degradation}

    def search(self, query, top_k=5, *, additions=None, removed_ids=None, version='v1'):
        if not isinstance(query, str) or not query.strip():
            return []
        with self._lock:
            self._view(additions, removed_ids, version)
            plan = self._answerer.router.route(redact(query), [])
            if plan['must_stop_before_retrieval']:
                return []
            sources = self._retrieve(redact(query), plan)[:max(0, min(int(top_k), 5))]
            return [{'id': row['child_id'], 'content': self._answerer.source_docs[row['child_id']]['body'],
                     'source': self._answerer.source_docs[row['child_id']].get('source_name') or row['url'],
                     'metadata': {'title': self._answerer.source_docs[row['child_id']]['title'],
                                  'visibility': row['visibility'], 'version_label': row['version'].get('label')}}
                    for row in sources]

    def health(self):
        return {'status': 'ok', 'base_release': 'v1', 'available_chunks': len(self._base),
                'embedder_warm': self._embedder is not None}

    def prepare(self, *, additions=None, removed_ids=None, version='v1'):
        """Validate and build a view before its version is made active."""
        with self._lock:
            self._view(additions, removed_ids, version)
            return len(self._index.children)
