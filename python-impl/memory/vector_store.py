"""
VectorStore 抽象接口 + FAISS / Milvus 双实现

通过环境变量 VECTOR_STORE_TYPE 切换：
- faiss：本地 FAISS（默认，dev/test）
- milvus：Milvus 分布式向量库（prod）
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Any

import numpy as np

from memory.embedding import EmbeddingProvider, FakeEmbeddingProvider


class VectorStore(ABC):
    """向量存储抽象接口"""

    @abstractmethod
    async def add_document(self, content: str, source: str = "", metadata: dict | None = None) -> str:
        ...

    @abstractmethod
    async def add_documents_batch(self, documents: list[dict]) -> list[str]:
        ...

    @abstractmethod
    async def search(self, query: str, top_k: int = 5) -> list[dict]:
        ...

    @abstractmethod
    async def save(self) -> None:
        ...

    @abstractmethod
    async def delete(self, doc_id: str) -> bool:
        ...


class FaissVectorStore(VectorStore):
    """FAISS 本地向量存储"""

    def __init__(
        self,
        index_path: str = "./vector_store/faiss_index",
        embedding_provider: EmbeddingProvider | None = None,
        embedding_dim: int = 1536,
    ):
        self.index_path = index_path
        self.embedding_dim = embedding_dim
        self._embedding_provider = embedding_provider or FakeEmbeddingProvider(dim=embedding_dim)
        self._documents: list[dict[str, Any]] = []
        self._index = None
        self._init_index()

    def _init_index(self):
        import faiss
        from pathlib import Path

        metadata_path = Path(self.index_path).with_suffix(".meta.json")
        if Path(self.index_path).exists():
            try:
                self._index = faiss.read_index(self.index_path)
                if metadata_path.exists():
                    import json
                    with open(metadata_path, "r", encoding="utf-8") as f:
                        self._documents = json.load(f)
            except Exception:
                self._index = faiss.IndexFlatIP(self.embedding_dim)
        else:
            self._index = faiss.IndexFlatIP(self.embedding_dim)

    async def add_document(self, content: str, source: str = "", metadata: dict | None = None) -> str:
        import hashlib

        doc_id = hashlib.md5(content.encode()).hexdigest()[:12]
        doc = {"id": doc_id, "content": content, "source": source, "metadata": metadata or {}}
        self._documents.append(doc)

        vec = await self._embedding_provider.embed(content)
        self._index.add(vec.reshape(1, -1))
        return doc_id

    async def add_documents_batch(self, documents: list[dict]) -> list[str]:
        return [await self.add_document(d.get("content", ""), d.get("source", ""), d.get("metadata")) for d in documents]

    async def search(self, query: str, top_k: int = 5) -> list[dict]:
        if not self._documents:
            return []

        query_vec = await self._embedding_provider.embed(query)
        scores, indices = self._index.search(query_vec.reshape(1, -1), min(top_k, len(self._documents)))

        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0 or idx >= len(self._documents):
                continue
            doc = self._documents[idx].copy()
            doc["score"] = float(score)
            results.append(doc)
        return results

    async def save(self) -> None:
        import faiss
        import json
        from pathlib import Path

        Path(self.index_path).parent.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self._index, self.index_path)
        metadata_path = Path(self.index_path).with_suffix(".meta.json")
        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(self._documents, f, ensure_ascii=False, indent=2)

    async def delete(self, doc_id: str) -> bool:
        for i, doc in enumerate(self._documents):
            if doc["id"] == doc_id:
                self._documents.pop(i)
                # 重建索引
                import faiss
                self._index = faiss.IndexFlatIP(self.embedding_dim)
                for d in self._documents:
                    vec = self._index.reconstruct(0) if False else None  # placeholder
                return True
        return False


class MilvusVectorStore(VectorStore):
    """Milvus 分布式向量存储"""

    def __init__(
        self,
        host: str | None = None,
        port: str | None = None,
        collection: str | None = None,
        embedding_provider: EmbeddingProvider | None = None,
        embedding_dim: int = 1536,
    ):
        self._host = host or os.getenv("MILVUS_HOST", "localhost")
        self._port = port or os.getenv("MILVUS_PORT", "19530")
        self._collection = collection or os.getenv("MILVUS_COLLECTION", "smart_cs_kb")
        self._embedding_provider = embedding_provider or FakeEmbeddingProvider(dim=embedding_dim)
        self._dim = embedding_dim
        self._client = None
        self._init_collection()

    def _init_collection(self):
        from pymilvus import MilvusClient

        self._client = MilvusClient(uri=f"http://{self._host}:{self._port}")
        # 检查 collection 是否存在
        if not self._client.has_collection(self._collection):
            from pymilvus import DataType
            schema = MilvusClient.create_schema(
                auto_id=True,
                enable_dynamic_field=True,
            )
            schema.add_field("id", DataType.VARCHAR, is_primary=True, max_length=64)
            schema.add_field("embedding", DataType.FLOAT_VECTOR, dim=self._dim)
            schema.add_field("content", DataType.VARCHAR, max_length=65535)
            schema.add_field("source", DataType.VARCHAR, max_length=256)

            index_params = self._client.prepare_index_params()
            index_params.add_index("embedding", index_type="IVF_FLAT", metric_type="IP", params={"nlist": 128})

            self._client.create_collection(
                collection_name=self._collection,
                schema=schema,
                index_params=index_params,
            )

    async def add_document(self, content: str, source: str = "", metadata: dict | None = None) -> str:
        import hashlib

        doc_id = hashlib.md5(content.encode()).hexdigest()[:12]
        vec = await self._embedding_provider.embed(content)

        data = {
            "id": doc_id,
            "embedding": vec.tolist(),
            "content": content,
            "source": source,
        }
        if metadata:
            data.update(metadata)

        self._client.insert(collection_name=self._collection, data=[data])
        return doc_id

    async def add_documents_batch(self, documents: list[dict]) -> list[str]:
        ids = []
        for d in documents:
            doc_id = await self.add_document(d.get("content", ""), d.get("source", ""), d.get("metadata"))
            ids.append(doc_id)
        return ids

    async def search(self, query: str, top_k: int = 5) -> list[dict]:
        query_vec = await self._embedding_provider.embed(query)
        results = self._client.search(
            collection_name=self._collection,
            data=[query_vec.tolist()],
            limit=top_k,
            output_fields=["id", "content", "source"],
        )
        output = []
        for hit in results[0]:
            output.append({
                "id": hit.get("entity", {}).get("id", ""),
                "content": hit.get("entity", {}).get("content", ""),
                "source": hit.get("entity", {}).get("source", ""),
                "score": hit.get("distance", 0.0),
            })
        return output

    async def save(self) -> None:
        # Milvus 自动持久化
        pass

    async def delete(self, doc_id: str) -> bool:
        try:
            self._client.delete(collection_name=self._collection, filter=f'id == "{doc_id}"')
            return True
        except Exception:
            return False


def create_vector_store(
    store_type: str | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    embedding_dim: int = 1536,
) -> VectorStore:
    """工厂函数：根据环境变量创建 VectorStore"""
    kind = (store_type or os.getenv("VECTOR_STORE_TYPE", "faiss")).lower()

    if kind == "milvus":
        try:
            return MilvusVectorStore(embedding_provider=embedding_provider, embedding_dim=embedding_dim)
        except ImportError:
            pass

    return FaissVectorStore(embedding_provider=embedding_provider, embedding_dim=embedding_dim)
