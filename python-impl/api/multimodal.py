"""
多模态支持 — 图片/语音输入处理

功能：
1. 语音输入：Whisper 语音转文字 → 走正常聊天流程
2. 图片输入：Vision API 图片理解 → 生成描述 → 走正常聊天流程
3. 混合输入：文字 + 图片组合

依赖：
- openai (Whisper API + Vision API)
- python-multipart (文件上传)
"""

from __future__ import annotations

import base64
import os
import tempfile
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from api.response import ok
from api.dependencies import get_current_user, UserInfo

router = APIRouter(prefix="/api/multimodal", tags=["multimodal"])


# ── 响应模型 ──

class TranscriptionResponse(BaseModel):
    text: str
    language: str = "zh"
    duration_seconds: float = 0.0


class ImageUnderstandingResponse(BaseModel):
    description: str
    objects: list[str] = []
    text_content: str = ""


class MultimodalChatResponse(BaseModel):
    response: str
    session_id: str
    input_type: str  # text / voice / image / mixed
    transcription: str | None = None
    image_description: str | None = None
    citations: list[dict] = []
    knowledge_version: str | None = None
    answer_mode: str | None = None


# ── Whisper 语音转文字 ──

async def transcribe_audio(audio_bytes: bytes, filename: str = "audio.wav") -> TranscriptionResponse:
    """
    使用 OpenAI Whisper API 将语音转为文字。
    支持格式：wav, mp3, m4a, webm, ogg
    """
    try:
        from openai import AsyncOpenAI
    except ImportError:
        raise HTTPException(status_code=500, detail="openai 库未安装")

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="OPENAI_API_KEY 未配置")

    client = AsyncOpenAI(api_key=api_key)

    # 写入临时文件
    suffix = os.path.splitext(filename)[1] or ".wav"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(audio_bytes)
        tmp_path = tmp.name

    try:
        with open(tmp_path, "rb") as audio_file:
            result = await client.audio.transcriptions.create(
                model="whisper-1",
                file=audio_file,
                language=os.getenv("WHISPER_LANGUAGE", "zh"),
                response_format="verbose_json",
            )

        return TranscriptionResponse(
            text=result.text,
            language=getattr(result, "language", "zh"),
            duration_seconds=getattr(result, "duration", 0.0),
        )
    finally:
        os.unlink(tmp_path)


# ── Vision API 图片理解 ──

async def understand_image(image_bytes: bytes, prompt: str = "请详细描述这张图片的内容") -> ImageUnderstandingResponse:
    """
    使用 OpenAI Vision API 理解图片内容。
    """
    try:
        from openai import AsyncOpenAI
    except ImportError:
        raise HTTPException(status_code=500, detail="openai 库未安装")

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="OPENAI_API_KEY 未配置")

    client = AsyncOpenAI(api_key=api_key)

    # Base64 编码
    b64_image = base64.b64encode(image_bytes).decode("utf-8")

    # 判断图片格式
    if image_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        mime = "image/png"
    elif image_bytes[:3] == b"\xff\xd8\xff":
        mime = "image/jpeg"
    elif image_bytes[:4] == b"RIFF":
        mime = "image/webp"
    else:
        mime = "image/jpeg"

    response = await client.chat.completions.create(
        model=os.getenv("VISION_MODEL", os.getenv("MODEL_NAME", "gpt-4o")),
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64_image}"},
                    },
                ],
            }
        ],
        max_tokens=500,
    )

    description = response.choices[0].message.content or ""

    return ImageUnderstandingResponse(
        description=description,
        objects=[],  # 可扩展为结构化输出
        text_content="",
    )


# ── API 端点 ──

@router.post("/transcribe")
async def transcribe_endpoint(file: UploadFile = File(...)):
    """语音转文字"""
    allowed_types = {"audio/wav", "audio/mp3", "audio/mpeg", "audio/m4a", "audio/webm", "audio/ogg", "audio/x-wav"}
    if file.content_type and file.content_type not in allowed_types:
        ext = os.path.splitext(file.filename or "")[1].lower()
        if ext not in {".wav", ".mp3", ".m4a", ".webm", ".ogg", ".flac"}:
            raise HTTPException(status_code=400, detail=f"不支持的音频格式: {file.content_type}")

    audio_bytes = await file.read()
    if len(audio_bytes) > 25 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="音频文件过大（最大 25MB）")

    result = await transcribe_audio(audio_bytes, filename=file.filename or "audio.wav")
    return ok(result.model_dump())


async def _understand_image_impl(
    file: UploadFile,
    prompt: str = "请详细描述这张图片的内容",
):
    allowed_types = {"image/jpeg", "image/png", "image/webp", "image/gif"}
    if file.content_type and file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail=f"不支持的图片格式: {file.content_type}")

    image_bytes = await file.read()
    if len(image_bytes) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="图片文件过大（最大 20MB）")

    result = await understand_image(image_bytes, prompt=prompt)
    return ok(result.model_dump())


@router.post("/understand-image")
async def understand_image_endpoint(
    file: UploadFile = File(...),
    prompt: str = Form("请详细描述这张图片的内容"),
):
    """图片理解"""
    return await _understand_image_impl(file, prompt)


@router.post("/understand")
async def understand_image_alias(
    file: UploadFile = File(...),
    prompt: str = Form("请详细描述这张图片的内容"),
):
    """前端兼容别名 → /understand-image"""
    return await _understand_image_impl(file, prompt)


async def _voice_chat_impl(
    file: UploadFile,
    user_id: str = "anonymous",
    session_id: str | None = None,
):
    audio_bytes = await file.read()
    transcription = await transcribe_audio(audio_bytes, filename=file.filename or "audio.wav")

    from api.main import _process_multimodal_chat
    chat_result = await _process_multimodal_chat(
        message=transcription.text,
        user_id=user_id,
        session_id=session_id,
    )

    return ok(MultimodalChatResponse(
        response=chat_result["response"],
        session_id=chat_result["session_id"],
        input_type="voice",
        transcription=transcription.text,
        citations=chat_result.get("citations", []),
        knowledge_version=chat_result.get("knowledge_version"),
        answer_mode=chat_result.get("answer_mode"),
    ).model_dump())


@router.post("/voice-chat")
async def voice_chat(
    file: UploadFile = File(...),
    session_id: str | None = Form(None),
    user: UserInfo = Depends(get_current_user),
):
    """语音聊天：语音转文字 → 走正常聊天流程"""
    return await _voice_chat_impl(file, user.user_id, session_id)


@router.post("/voice_chat")
async def voice_chat_alias(
    file: UploadFile = File(...),
    session_id: str | None = Form(None),
    user: UserInfo = Depends(get_current_user),
):
    """前端兼容别名 → /voice-chat"""
    return await _voice_chat_impl(file, user.user_id, session_id)


async def _image_chat_impl(
    file: UploadFile,
    text: str = "",
    user_id: str = "anonymous",
    session_id: str | None = None,
):
    image_bytes = await file.read()
    image_understanding = await understand_image(image_bytes)

    if text:
        combined_message = f"[图片内容: {image_understanding.description}]\n\n{text}"
    else:
        combined_message = f"[图片内容: {image_understanding.description}]\n\n请根据图片内容回答用户的问题"

    from api.main import _process_multimodal_chat
    chat_result = await _process_multimodal_chat(
        message=combined_message,
        user_id=user_id,
        session_id=session_id,
    )

    input_type = "mixed" if text else "image"
    return ok(MultimodalChatResponse(
        response=chat_result["response"],
        session_id=chat_result["session_id"],
        input_type=input_type,
        image_description=image_understanding.description,
        citations=chat_result.get("citations", []),
        knowledge_version=chat_result.get("knowledge_version"),
        answer_mode=chat_result.get("answer_mode"),
    ).model_dump())


@router.post("/image-chat")
async def image_chat(
    file: UploadFile = File(...),
    text: str = Form(""),
    session_id: str | None = Form(None),
    user: UserInfo = Depends(get_current_user),
):
    """图片聊天：图片理解 → 结合文字 → 走正常聊天流程"""
    return await _image_chat_impl(file, text, user.user_id, session_id)


@router.post("/image_chat")
async def image_chat_alias(
    file: UploadFile = File(...),
    text: str = Form(""),
    session_id: str | None = Form(None),
    user: UserInfo = Depends(get_current_user),
):
    """前端兼容别名 → /image-chat"""
    return await _image_chat_impl(file, text, user.user_id, session_id)
