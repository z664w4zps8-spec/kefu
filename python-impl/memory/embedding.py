"""
Embedding Provider — 抽象接口 + 多种实现

支持：
- OpenAIEmbeddingProvider：调用 OpenAI Embedding API（text-embedding-3-small）
- DashScopeEmbeddingProvider：调用通义千问 Embedding API（text-embedding-v3）
- LocalEmbeddingProvider：本地 bge-m3 模型（离线场景）
- FakeEmbeddingProvider：保留原假实现，用于测试/降级

通过环境变量 EMBEDDING_PROVIDER 切换。
"""

from __future__ import annotations

import hashlib
import os
from abc import ABC, abstractmethod

import numpy as np

# DashScope text-embedding-v* 常见上限为 2048；预留余量避免中英混合超标
_DEFAULT_EMBED_MAX_CHARS = 2000


def _clip_embed_texts(texts: list[str], max_chars: int | None = None) -> list[str]:
    """裁剪到 Embedding 允许长度；空串替换为占位，避免 length < 1"""
    limit = max_chars or int(os.getenv("EMBEDDING_MAX_CHARS", str(_DEFAULT_EMBED_MAX_CHARS)))
    limit = max(1, limit)
    out: list[str] = []
    for t in texts:
        s = (t or "").strip()
        if not s:
            s = "."
        if len(s) > limit:
            s = s[:limit]
        out.append(s)
    return out


class EmbeddingProvider(ABC):
    """Embedding 抽象接口"""

    @property
    @abstractmethod
    def dim(self) -> int:
        """返回向量维度"""
        ...

    @abstractmethod
    async def embed(self, text: str) -> np.ndarray:
        """将文本编码为向量"""
        ...

    @abstractmethod
    async def embed_batch(self, texts: list[str]) -> list[np.ndarray]:
        """批量编码"""
        ...


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """
    OpenAI Embedding API 实现。

    环境变量：
    - OPENAI_API_KEY
    - OPENAI_BASE_URL（兼容 Azure / 代理）
    - EMBEDDING_MODEL（默认 text-embedding-3-small）
    """

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ):
        self._api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        self._base_url = (base_url or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
        self._model = model or os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")

        # 维度映射
        _dim_map = {
            "text-embedding-3-small": 1536,
            "text-embedding-3-large": 3072,
            "text-embedding-ada-002": 1536,
        }
        self._dim = _dim_map.get(self._model, 1536)
        self._client = None

    @property
    def dim(self) -> int:
        return self._dim

    async def _get_client(self):
        if self._client is None:
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(api_key=self._api_key, base_url=self._base_url)
        return self._client

    async def embed(self, text: str) -> np.ndarray:
        result = await self.embed_batch([text])
        return result[0]

    async def embed_batch(self, texts: list[str]) -> list[np.ndarray]:
        if not texts:
            return []

        client = await self._get_client()
        response = await client.embeddings.create(
            model=self._model,
            input=_clip_embed_texts(texts),
        )

        return [
            np.array(item.embedding, dtype=np.float32)
            for item in sorted(response.data, key=lambda x: x.index)
        ]


class DashScopeEmbeddingProvider(EmbeddingProvider):
    """
    通义千问 Embedding API 实现。

    环境变量：
    - DASHSCOPE_API_KEY（或 OPENAI_API_KEY 回退）
    - DASHSCOPE_BASE_URL（默认 https://dashscope.aliyuncs.com/compatible-mode/v1）
    - DASHSCOPE_EMBEDDING_MODEL（默认 text-embedding-v3）

    支持模型：
    - text-embedding-v1: 1024 维
    - text-embedding-v2: 1536 维
    - text-embedding-v3: 1024 维（默认，768/512/256/128 可选）
    """

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ):
        self._api_key = api_key or os.getenv("DASHSCOPE_API_KEY") or os.getenv("OPENAI_API_KEY", "")
        self._base_url = (
            base_url
            or os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
        ).rstrip("/")
        self._model = model or os.getenv("DASHSCOPE_EMBEDDING_MODEL", "text-embedding-v3")

        # 维度映射
        _dim_map = {
            "text-embedding-v1": 1024,
            "text-embedding-v2": 1536,
            "text-embedding-v3": 1024,
        }
        self._dim = _dim_map.get(self._model, 1024)
        self._client = None

    @property
    def dim(self) -> int:
        return self._dim

    async def _get_client(self):
        if self._client is None:
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(api_key=self._api_key, base_url=self._base_url)
        return self._client

    async def embed(self, text: str) -> np.ndarray:
        result = await self.embed_batch([text])
        return result[0]

    async def embed_batch(self, texts: list[str]) -> list[np.ndarray]:
        if not texts:
            return []

        client = await self._get_client()
        # 通义兼容接口：input length 需在 [1, 2048]
        response = await client.embeddings.create(
            model=self._model,
            input=_clip_embed_texts(texts, max_chars=2000),
        )

        return [
            np.array(item.embedding, dtype=np.float32)
            for item in sorted(response.data, key=lambda x: x.index)
        ]


class LocalEmbeddingProvider(EmbeddingProvider):
    """
    本地模型实现（sentence-transformers / bge-m3）。

    环境变量：
    - LOCAL_EMBEDDING_MODEL（默认 BAAI/bge-m3）
    """

    def __init__(self, model_name: str | None = None):
        self._model_name = model_name or os.getenv("LOCAL_EMBEDDING_MODEL", "BAAI/bge-m3")
        self._model = None
        self._dim = None

    def _load_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self._model_name)
            self._dim = self._model.get_sentence_embedding_dimension()

    @property
    def dim(self) -> int:
        if self._dim is None:
            self._load_model()
        return self._dim

    async def embed(self, text: str) -> np.ndarray:
        import asyncio

        self._load_model()
        loop = asyncio.get_event_loop()
        vec = await loop.run_in_executor(None, lambda: self._model.encode(text, normalize_embeddings=True))
        return vec.astype(np.float32)

    async def embed_batch(self, texts: list[str]) -> list[np.ndarray]:
        import asyncio

        if not texts:
            return []

        self._load_model()
        loop = asyncio.get_event_loop()
        vecs = await loop.run_in_executor(
            None,
            lambda: self._model.encode(texts, normalize_embeddings=True, batch_size=32),
        )
        return [v.astype(np.float32) for v in vecs]


class FakeEmbeddingProvider(EmbeddingProvider):
    """
    假 Embedding（SHA-256 种子随机向量）。
    仅用于测试或降级场景。

    使用本地 Generator 避免全局随机状态污染（兼容 numpy 2.x + 多线程）。
    """

    def __init__(self, dim: int = 1536):
        self._dim = dim

    @property
    def dim(self) -> int:
        return self._dim

    async def embed(self, text: str) -> np.ndarray:
        return self._random_vec(text)

    async def embed_batch(self, texts: list[str]) -> list[np.ndarray]:
        return [self._random_vec(t) for t in texts]

    def _random_vec(self, text: str) -> np.ndarray:
        text_hash = hashlib.sha256(text.encode()).hexdigest()
        seed = int(text_hash[:8], 16) % (2**32)
        rng = np.random.default_rng(seed)
        vec = rng.standard_normal(self._dim).astype(np.float32)
        norm = np.linalg.norm(vec)
        if norm > 0:
            vec /= norm
        return vec


def create_embedding_provider() -> EmbeddingProvider:
    """
    工厂函数：根据环境变量创建 EmbeddingProvider。

    环境变量：EMBEDDING_PROVIDER = openai | dashscope | local | fake（默认 fake）
    """
    provider = os.getenv("EMBEDDING_PROVIDER", "fake").lower()

    if provider == "openai":
        try:
            return OpenAIEmbeddingProvider()
        except Exception:
            return FakeEmbeddingProvider()

    if provider == "dashscope":
        try:
            return DashScopeEmbeddingProvider()
        except Exception:
            return FakeEmbeddingProvider()

    if provider == "local":
        try:
            return LocalEmbeddingProvider()
        except ImportError:
            return FakeEmbeddingProvider()

    return FakeEmbeddingProvider()
