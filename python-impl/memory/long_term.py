"""
长期记忆 — 基于向量数据库的持久化记忆
存储用户画像、历史工单、知识库文档等需要持久化的信息。
支持语义相似度检索，用于RAG知识检索Agent。
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any

# FAISS 导入前必须放行重复 OpenMP（macOS 上与其它原生库冲突会直接 abort）
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import numpy as np

try:
    import faiss
except ImportError:
    faiss = None

import logging

from memory.embedding import EmbeddingProvider, FakeEmbeddingProvider

log = logging.getLogger(__name__)


class LongTermMemory:
    """
    长期记忆：基于FAISS的向量检索。

    特点：
    - 向量化存储，支持语义相似度检索
    - 持久化到磁盘，跨会话保持
    - 支持增量更新和批量导入
    - 生产环境可切换为Milvus/Pinecone

    文档分块策略：
    - 固定长度分块 (512 tokens) + 重叠窗口 (128 tokens)
    - 按段落自然分割优先
    """

    def __init__(
        self,
        index_path: str = "./vector_store/faiss_index",
        embedding_dim: int = 1536,
        embedding_provider: EmbeddingProvider | None = None,
    ):
        self.index_path = Path(index_path)
        self.embedding_dim = embedding_dim
        self._documents: list[dict[str, Any]] = []
        self._doc_ids: list[str] = []
        self._embeddings: list[np.ndarray] = []
        self._index = None
        self._embedding_provider = embedding_provider or FakeEmbeddingProvider(dim=embedding_dim)
        self._init_index()

    def _init_index(self):
        """初始化 FAISS 索引，并从 meta 恢复文档列表 / _doc_ids"""
        metadata_path = self.index_path.with_suffix(".meta.json")
        if metadata_path.exists():
            try:
                with open(metadata_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, list):
                    self._documents = loaded
                    self._doc_ids = [d["id"] for d in self._documents if d.get("id")]
            except Exception as e:
                log.warning("long_term.load_meta_failed", error=str(e)[:200])

        if faiss is None:
            self._index = None
            return

        if self.index_path.exists():
            try:
                self._index = faiss.read_index(str(self.index_path))
            except Exception:
                self._index = faiss.IndexFlatIP(self.embedding_dim)
        else:
            self._index = faiss.IndexFlatIP(self.embedding_dim)

        # 索引与文档数一致时从 FAISS 还原向量缓存，避免删改时全量重算 embedding
        if (
            self._documents
            and self._index is not None
            and getattr(self._index, "ntotal", 0) == len(self._documents)
        ):
            self._load_embeddings_from_index()
        elif self._documents and (
            self._index is None or getattr(self._index, "ntotal", 0) != len(self._documents)
        ):
            self._rebuild_index()

    def _load_embeddings_from_index(self) -> None:
        """从已有 FAISS 索引还原内存向量缓存"""
        if self._index is None or not hasattr(self._index, "reconstruct"):
            self._embeddings = []
            return
        try:
            self._embeddings = [
                np.asarray(self._index.reconstruct(i), dtype=np.float32)
                for i in range(self._index.ntotal)
            ]
        except Exception as e:
            log.warning("long_term.load_embeddings_failed", error=str(e)[:200])
            self._embeddings = []

    async def _embed_text(self, text: str) -> np.ndarray:
        """通过 Provider 生成向量"""
        vec = await self._embedding_provider.embed(text)
        return vec

    def add_document(
        self,
        content: str,
        source: str = "",
        metadata: dict | None = None,
        *,
        doc_id: str | None = None,
        persist: bool = False,
    ) -> str:
        """添加文档到向量库。默认使用稳定随机 ID，不再按正文 MD5 覆盖。"""
        new_id = doc_id or uuid.uuid4().hex[:12]
        if new_id in self._doc_ids:
            new_id = uuid.uuid4().hex[:12]

        doc = {
            "id": new_id,
            "content": content,
            "source": source,
            "metadata": metadata or {},
        }
        embedding = self._sync_embed(content)
        self._documents.append(doc)
        self._doc_ids.append(new_id)
        self._embeddings.append(embedding)

        if self._index is not None:
            self._index.add(embedding.reshape(1, -1))

        if persist:
            self.save()
        return new_id

    def update_document(
        self,
        doc_id: str,
        *,
        content: str | None = None,
        source: str | None = None,
        metadata: dict | None = None,
        persist: bool = True,
    ) -> bool:
        if doc_id not in self._doc_ids:
            return False
        idx = self._doc_ids.index(doc_id)
        doc = self._documents[idx]
        content_changed = False
        if content is not None and content != doc.get("content"):
            doc["content"] = content
            content_changed = True
        if source is not None:
            doc["source"] = source
        if metadata is not None:
            doc["metadata"] = metadata
        if content_changed:
            # 只重算当前文档向量，再从缓存重建索引（不再对全库逐条调 API）
            if len(self._embeddings) != len(self._documents):
                self._ensure_embedding_cache()
            self._embeddings[idx] = self._sync_embed(doc["content"])
            self._rebuild_index_from_cache()
        if persist:
            self.save()
        return True

    def delete_document(self, doc_id: str, *, persist: bool = True) -> bool:
        if doc_id not in self._doc_ids:
            return False
        idx = self._doc_ids.index(doc_id)
        self._documents.pop(idx)
        self._doc_ids.pop(idx)
        if len(self._embeddings) == len(self._documents) + 1:
            self._embeddings.pop(idx)
            self._rebuild_index_from_cache()
        else:
            # 缓存与文档不同步时，对剩余文档批量重建（不逐条调 API）
            self._rebuild_index()
        if persist:
            self.save()
        return True

    def has_source(self, source: str) -> bool:
        return any(d.get("source") == source for d in self._documents)

    def _ensure_embedding_cache(self) -> None:
        """保证 _embeddings 与文档一一对应；优先从索引还原，否则批量重算"""
        if len(self._embeddings) == len(self._documents):
            return
        if (
            self._index is not None
            and getattr(self._index, "ntotal", 0) == len(self._documents)
        ):
            self._load_embeddings_from_index()
            if len(self._embeddings) == len(self._documents):
                return
        self._rebuild_index()

    def _rebuild_index_from_cache(self) -> None:
        """用内存向量缓存重建 FAISS，不调用 embedding API"""
        if faiss is None:
            self._index = None
            return
        self._index = faiss.IndexFlatIP(self.embedding_dim)
        if not self._embeddings:
            return
        matrix = np.vstack(
            [np.asarray(v, dtype=np.float32).reshape(1, -1) for v in self._embeddings]
        )
        self._index.add(matrix)

    def _rebuild_index(self):
        """全量重建：批量 embedding 后写入缓存与 FAISS"""
        if faiss is None:
            self._index = None
            self._embeddings = []
            return
        if not self._documents:
            self._embeddings = []
            self._index = faiss.IndexFlatIP(self.embedding_dim)
            return
        texts = [doc["content"] for doc in self._documents]
        self._embeddings = self._sync_embed_batch(texts)
        self._rebuild_index_from_cache()

    def _run_coro_sync(self, factory):
        """在同步上下文执行协程；若已有事件循环则放到独立线程"""
        import asyncio
        import concurrent.futures

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(factory())
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(lambda: asyncio.run(factory())).result(timeout=120)

    def _sync_embed(self, text: str) -> np.ndarray:
        """同步 embedding（避免在已有事件循环里 asyncio.run，防止死锁）"""
        provider = self._embedding_provider
        return self._run_coro_sync(lambda: provider.embed(text))

    def _sync_embed_batch(self, texts: list[str]) -> list[np.ndarray]:
        """批量同步 embedding，按批切分以适配上游限流"""
        if not texts:
            return []
        provider = self._embedding_provider
        batch_size = 25
        out: list[np.ndarray] = []
        for i in range(0, len(texts), batch_size):
            chunk = texts[i : i + batch_size]
            out.extend(self._run_coro_sync(lambda c=chunk: provider.embed_batch(c)))
        return out

    def add_documents_batch(self, documents: list[dict]) -> list[str]:
        """批量添加文档"""
        doc_ids = []
        for doc in documents:
            doc_id = self.add_document(
                content=doc.get("content", ""),
                source=doc.get("source", ""),
                metadata=doc.get("metadata", {}),
            )
            doc_ids.append(doc_id)
        return doc_ids

    def _pack_faiss_hits(self, scores, indices) -> list[dict]:
        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0 or idx >= len(self._documents):
                continue
            doc = self._documents[idx].copy()
            doc["score"] = float(score)
            results.append(doc)
        return results

    def search(self, query: str, top_k: int = 5) -> list[dict]:
        """语义相似度检索；FAISS 异常时回退关键词检索"""
        if self._index is None or not self._documents:
            return self._fallback_search(query, top_k)

        try:
            query_vec = self._sync_embed(query).reshape(1, -1)
            scores, indices = self._index.search(query_vec, min(top_k, len(self._documents)))
            results = self._pack_faiss_hits(scores, indices)
            if results:
                return results
        except Exception as e:
            log.warning("long_term.search_faiss_failed", error=str(e)[:200])

        return self._fallback_search(query, top_k)

    async def asearch(self, query: str, top_k: int = 5) -> list[dict]:
        """异步语义检索（供 Agent 在事件循环中调用，避免嵌套 loop）"""
        if self._index is None or not self._documents:
            return self._fallback_search(query, top_k)

        try:
            vec = await self._embedding_provider.embed(query)
            query_vec = np.asarray(vec, dtype=np.float32).reshape(1, -1)
            scores, indices = self._index.search(query_vec, min(top_k, len(self._documents)))
            results = self._pack_faiss_hits(scores, indices)
            if results:
                return results
        except Exception as e:
            log.warning("long_term.asearch_faiss_failed", error=str(e)[:200])

        return self._fallback_search(query, top_k)

    def _fallback_search(self, query: str, top_k: int) -> list[dict]:
        """关键词/子串回退（兼容中文无空格分词）"""
        scored = []
        q = (query or "").lower().strip()
        if not q:
            return []

        space_terms = [t for t in q.split() if len(t) >= 2]
        # 中文双字片段
        grams = [q[i:i + 2] for i in range(max(0, len(q) - 1)) if not q[i].isspace()]

        for doc in self._documents:
            content_lower = doc["content"].lower()
            score = 0
            if q in content_lower:
                score += 20
            for term in space_terms:
                if term in content_lower:
                    score += 5
            for g in grams:
                if g in content_lower:
                    score += 1
            # 常见业务词加权
            for kw in ("库存", "订单", "盘点", "退款", "仓库", "采购"):
                if kw in q and kw in content_lower:
                    score += 3
            if score > 0:
                scored.append((score, doc))

        scored.sort(key=lambda x: x[0], reverse=True)
        out = []
        for score, doc in scored[:top_k]:
            item = doc.copy()
            item["score"] = float(score)
            out.append(item)
        return out
    def save(self):
        """持久化索引到磁盘"""
        self.index_path.parent.mkdir(parents=True, exist_ok=True)

        if self._index is not None:
            faiss.write_index(self._index, str(self.index_path))

        metadata_path = self.index_path.with_suffix(".meta.json")
        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(self._documents, f, ensure_ascii=False, indent=2)

    def load_knowledge_base(self, kb_dir: str) -> int:
        """从目录批量加载知识库文档"""
        kb_path = Path(kb_dir)
        if not kb_path.exists():
            return 0

        count = 0
        for file_path in kb_path.glob("**/*.txt"):
            content = file_path.read_text(encoding="utf-8")
            chunks = self._chunk_text(content)
            for chunk in chunks:
                self.add_document(
                    content=chunk,
                    source=str(file_path.name),
                    metadata={"file": str(file_path)},
                )
                count += 1

        return count

    @staticmethod
    def _hard_split(text: str, chunk_size: int, overlap: int) -> list[str]:
        """按字符硬切，保证每块不超过 chunk_size（适配 Embedding 长度上限）"""
        text = text.strip()
        if not text:
            return []
        if len(text) <= chunk_size:
            return [text]
        step = max(1, chunk_size - overlap)
        out: list[str] = []
        for i in range(0, len(text), step):
            part = text[i:i + chunk_size].strip()
            if part:
                out.append(part)
            if i + chunk_size >= len(text):
                break
        return out

    @staticmethod
    def _chunk_text(text: str, chunk_size: int = 800, overlap: int = 120) -> list[str]:
        """
        文本分块：段落 → 句子 → 硬切。
        每块严格 <= chunk_size，避免触发 Embedding「input length [1, 2048]」。
        """
        text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if not text:
            return []

        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        if not paragraphs:
            paragraphs = [text]

        chunks: list[str] = []
        current = ""

        def flush() -> None:
            nonlocal current
            if current.strip():
                chunks.append(current.strip())
            current = ""

        for para in paragraphs:
            # 过长段落先按句切，再硬切
            units = [para] if len(para) <= chunk_size else []
            if not units:
                for s in para.replace("。", "。\n").replace("！", "！\n").replace("？", "？\n").replace(". ", ".\n").split("\n"):
                    s = s.strip()
                    if s:
                        units.extend(LongTermMemory._hard_split(s, chunk_size, overlap))

            for unit in units:
                if len(unit) > chunk_size:
                    flush()
                    chunks.extend(LongTermMemory._hard_split(unit, chunk_size, overlap))
                    continue
                if not current:
                    current = unit
                elif len(current) + 1 + len(unit) <= chunk_size:
                    current = f"{current}\n{unit}"
                else:
                    flush()
                    current = unit

        flush()
        # 最终兜底，防止任何超长块漏网
        safe: list[str] = []
        for c in chunks:
            if len(c) <= chunk_size:
                safe.append(c)
            else:
                safe.extend(LongTermMemory._hard_split(c, chunk_size, overlap))
        return safe if safe else LongTermMemory._hard_split(text, chunk_size, overlap)
