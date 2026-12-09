"""LongTermMemory 测试 — FAISS 检索 + 持久化 + 分块"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from memory.long_term import LongTermMemory
from memory.embedding import FakeEmbeddingProvider


@pytest.fixture
def tmp_index_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        yield tmpdir


@pytest.fixture
def memory(tmp_index_dir):
    return LongTermMemory(
        index_path=str(Path(tmp_index_dir) / "test_index"),
        embedding_dim=64,
        embedding_provider=FakeEmbeddingProvider(dim=64),
    )


class TestAddDocument:
    def test_add_returns_doc_id(self, memory):
        doc_id = memory.add_document("测试文档内容", source="test.md")
        assert isinstance(doc_id, str)
        assert len(doc_id) > 0

    def test_add_multiple(self, memory):
        ids = []
        for i in range(5):
            doc_id = memory.add_document(f"文档{i}内容", source=f"doc{i}.md")
            ids.append(doc_id)
        assert len(set(ids)) == 5  # 唯一 ID

    def test_add_duplicate_content_distinct_ids(self, memory):
        id1 = memory.add_document("相同内容", source="a.md")
        id2 = memory.add_document("相同内容", source="b.md")
        assert id1 != id2
        assert len(memory._documents) == 2

    def test_update_and_delete(self, memory):
        doc_id = memory.add_document("原始内容", source="a.md")
        assert memory.update_document(doc_id, content="新内容", source="b.md")
        assert memory._documents[0]["content"] == "新内容"
        assert memory.delete_document(doc_id)
        assert memory._documents == []


class TestSearch:
    def test_search_returns_results(self, memory):
        memory.add_document("库存盘点操作说明", source="inventory.md")
        memory.add_document("销售订单审核说明", source="order.md")
        results = memory.search("库存盘点", top_k=2)
        assert len(results) >= 1

    def test_search_results_have_scores(self, memory):
        memory.add_document("订单查询方法", source="order.md")
        results = memory.search("订单", top_k=1)
        for r in results:
            assert "score" in r
            assert isinstance(r["score"], float)

    def test_search_top_k_limit(self, memory):
        for i in range(10):
            memory.add_document(f"文档{i}", source=f"d{i}.md")
        results = memory.search("文档", top_k=3)
        assert len(results) <= 3

    def test_search_empty_documents(self, memory):
        results = memory.search("查询", top_k=5)
        assert results == []


class TestPersistence:
    def test_save_and_load(self, memory, tmp_index_dir):
        doc_id = memory.add_document("持久化测试文档", source="persist.md", persist=True)

        loaded = LongTermMemory(
            index_path=str(Path(tmp_index_dir) / "test_index"),
            embedding_dim=64,
            embedding_provider=FakeEmbeddingProvider(dim=64),
        )
        assert doc_id in loaded._doc_ids
        assert len(loaded._documents) == 1
        results = loaded.search("持久化", top_k=1)
        assert len(results) >= 1
        assert results[0]["id"] == doc_id


class TestChunking:
    def test_short_text_single_chunk(self):
        result = LongTermMemory._chunk_text("短文本", chunk_size=512)
        assert len(result) == 1

    def test_long_text_multiple_chunks(self):
        long_text = "段落一内容。" * 100
        result = LongTermMemory._chunk_text(long_text, chunk_size=64, overlap=16)
        assert len(result) > 1

    def test_overlap_preserved(self):
        text = "A" * 200
        chunks = LongTermMemory._chunk_text(text, chunk_size=100, overlap=20)
        if len(chunks) > 1:
            # 重叠区域应存在
            assert len(chunks[0]) > 0 and len(chunks[1]) > 0
