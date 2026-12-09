"""吉客云知识库的浏览、搜索、草稿与发布接口。"""

from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import PurePosixPath

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field

from api.dependencies import require_admin, require_agent
from api.jackyun_knowledge import KnowledgeLibrary
from api.response import ok


router = APIRouter(prefix="/api/kb", tags=["knowledge"])
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_TEXT_CHARS = 120_000


def get_library(request: Request) -> KnowledgeLibrary:
    library = getattr(request.app.state, "knowledge", None)
    if library is None:
        raise HTTPException(status_code=503, detail="知识库未初始化")
    return library


class DocumentCreate(BaseModel):
    content: str = Field(max_length=MAX_TEXT_CHARS)
    source: str = Field(default="", max_length=1000)
    metadata: dict | None = None


class DocumentUpdate(BaseModel):
    content: str | None = Field(default=None, max_length=MAX_TEXT_CHARS)
    source: str | None = Field(default=None, max_length=1000)
    metadata: dict | None = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=50)


def _validate_content(text: str) -> str:
    content = text.strip()
    if not content or len(content) > MAX_TEXT_CHARS:
        raise HTTPException(status_code=400, detail="资料须包含 1 至 120000 个字符")
    return content


def _chunks(content: str, size: int = 720, overlap: int = 80) -> list[str]:
    chunks = []
    remaining = content
    while len(remaining) > size:
        cut = max(remaining.rfind(sep, size // 2, size) for sep in ("\n", "。", "！", "？"))
        end = cut + 1 if cut > 0 else size
        chunks.append(remaining[:end].strip())
        remaining = remaining[end - overlap:].lstrip()
    if remaining:
        chunks.append(remaining)
    return chunks


async def _stage(library: KnowledgeLibrary, content: str, source: str, metadata: dict | None) -> list:
    chunks = _chunks(_validate_content(content))
    try:
        return await asyncio.to_thread(library.stage_documents, chunks, source, metadata)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/documents", dependencies=[Depends(require_agent)])
async def add_document(doc: DocumentCreate, library: KnowledgeLibrary = Depends(get_library)):
    ids = await _stage(library, doc.content, doc.source, doc.metadata)
    return ok({"id": ids[0], "ids": ids, "chunks": len(ids), "status": "staged"})


@router.delete("/documents/{doc_id}", dependencies=[Depends(require_admin)])
async def delete_document(doc_id: str, library: KnowledgeLibrary = Depends(get_library)):
    if not await asyncio.to_thread(library.stage_delete, doc_id):
        raise HTTPException(status_code=404, detail="文档不存在")
    return ok({"id": doc_id, "status": "staged"})


@router.put("/documents/{doc_id}", dependencies=[Depends(require_agent)])
async def update_document(doc_id: str, doc: DocumentUpdate, library: KnowledgeLibrary = Depends(get_library)):
    content = _validate_content(doc.content) if doc.content is not None else None
    try:
        updated = await asyncio.to_thread(library.stage_update, doc_id, content, doc.source, doc.metadata)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if not updated:
        raise HTTPException(status_code=404, detail="文档不存在")
    return ok({"id": doc_id, "status": "staged"})


@router.get("/documents", dependencies=[Depends(require_agent)])
async def list_documents(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    library: KnowledgeLibrary = Depends(get_library),
):
    documents, total = await asyncio.to_thread(library.list_documents, limit, offset)
    return ok({"documents": documents, "total": total, "limit": limit, "offset": offset})


@router.post("/search", dependencies=[Depends(require_agent)])
async def search_knowledge(req: SearchRequest, library: KnowledgeLibrary = Depends(get_library)):
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="请输入检索问题")
    results = await asyncio.to_thread(library.search, req.query, req.top_k)
    return ok({"query": req.query, "results": results, "total": len(results)})


@router.get("/status", dependencies=[Depends(require_agent)])
async def knowledge_status(library: KnowledgeLibrary = Depends(get_library)):
    return ok(await asyncio.to_thread(library.status))


@router.post("/publish", dependencies=[Depends(require_admin)])
async def publish_knowledge(library: KnowledgeLibrary = Depends(get_library)):
    try:
        return ok(await asyncio.to_thread(library.publish))
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/rollback", dependencies=[Depends(require_admin)])
async def rollback_knowledge(library: KnowledgeLibrary = Depends(get_library)):
    try:
        return ok(await asyncio.to_thread(library.rollback))
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/discard", dependencies=[Depends(require_admin)])
async def discard_drafts(library: KnowledgeLibrary = Depends(get_library)):
    return ok(await asyncio.to_thread(library.discard))


@router.post("/rebuild", dependencies=[Depends(require_admin)])
async def rebuild_index(library: KnowledgeLibrary = Depends(get_library)):
    """索引随正式版本加载，旧重建接口不会发布草稿。"""
    return ok(await asyncio.to_thread(library.rebuild))


def _read_text(content: bytes, suffix: str) -> str:
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted:
            raise ValueError("请上传未加密的 PDF")
        if len(reader.pages) > 250:
            raise ValueError("PDF 最多支持 250 页")
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    return content.decode("utf-8-sig")


@router.post("/upload", dependencies=[Depends(require_agent)])
async def upload_file(file: UploadFile = File(...), library: KnowledgeLibrary = Depends(get_library)):
    filename = PurePosixPath((file.filename or "").replace("\\", "/")).name
    suffix = PurePosixPath(filename).suffix.lower()
    if suffix not in {".pdf", ".md", ".markdown", ".txt"}:
        raise HTTPException(status_code=400, detail="仅支持 PDF、Markdown 和 TXT 格式")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件大小须在 10 MB 内")
    try:
        body = await asyncio.to_thread(_read_text, content, suffix)
    except Exception as error:
        raise HTTPException(status_code=400, detail="无法读取文件内容，请检查格式或编码") from error
    ids = await _stage(library, body, filename, {"title": filename})
    return ok({"filename": filename, "chunks": len(ids), "doc_ids": ids, "status": "staged"})
