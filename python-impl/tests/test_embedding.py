"""Embedding Provider 测试"""

from __future__ import annotations

import numpy as np
import pytest

from memory.embedding import FakeEmbeddingProvider, OpenAIEmbeddingProvider, LocalEmbeddingProvider


class TestFakeEmbeddingProvider:
    @pytest.fixture
    def provider(self):
        return FakeEmbeddingProvider(dim=128)

    @pytest.mark.asyncio
    async def test_dim_property(self, provider):
        assert provider.dim == 128

    @pytest.mark.asyncio
    async def test_embed_returns_ndarray(self, provider):
        vec = await provider.embed("hello")
        assert isinstance(vec, np.ndarray)
        assert vec.shape == (128,)

    @pytest.mark.asyncio
    async def test_embed_normalized(self, provider):
        vec = await provider.embed("test text")
        norm = np.linalg.norm(vec)
        assert abs(norm - 1.0) < 1e-5

    @pytest.mark.asyncio
    async def test_same_text_same_vector(self, provider):
        v1 = await provider.embed("same text")
        v2 = await provider.embed("same text")
        np.testing.assert_array_equal(v1, v2)

    @pytest.mark.asyncio
    async def test_different_text_different_vector(self, provider):
        v1 = await provider.embed("text A")
        v2 = await provider.embed("text B")
        assert not np.array_equal(v1, v2)

    @pytest.mark.asyncio
    async def test_embed_batch(self, provider):
        vecs = await provider.embed_batch(["a", "b", "c"])
        assert len(vecs) == 3
        for v in vecs:
            assert v.shape == (128,)

    @pytest.mark.asyncio
    async def test_embed_batch_empty(self, provider):
        vecs = await provider.embed_batch([])
        assert vecs == []


class TestOpenAIEmbeddingProvider:
    def test_dim_map_small(self):
        p = OpenAIEmbeddingProvider(api_key="test", model="text-embedding-3-small")
        assert p.dim == 1536

    def test_dim_map_large(self):
        p = OpenAIEmbeddingProvider(api_key="test", model="text-embedding-3-large")
        assert p.dim == 3072

    def test_dim_map_ada(self):
        p = OpenAIEmbeddingProvider(api_key="test", model="text-embedding-ada-002")
        assert p.dim == 1536

    def test_dim_map_unknown_default(self):
        p = OpenAIEmbeddingProvider(api_key="test", model="unknown-model")
        assert p.dim == 1536


class TestLocalEmbeddingProvider:
    def test_default_model(self):
        # 不加载模型，仅测试配置
        p = LocalEmbeddingProvider(model_name="BAAI/bge-m3")
        assert "bge-m3" in p._model_name
        assert p._model is None  # 延迟加载


class TestCreateEmbeddingProvider:
    def test_default_is_fake(self, monkeypatch):
        monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
        from memory.embedding import create_embedding_provider

        p = create_embedding_provider()
        assert isinstance(p, FakeEmbeddingProvider)

    def test_fake_explicit(self, monkeypatch):
        monkeypatch.setenv("EMBEDDING_PROVIDER", "fake")
        from memory.embedding import create_embedding_provider

        p = create_embedding_provider()
        assert isinstance(p, FakeEmbeddingProvider)
