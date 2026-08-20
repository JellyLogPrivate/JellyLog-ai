import asyncio
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status

from app.api.deps import get_voice_analysis_service
from app.core.config import settings
from app.schemas.voice_schema import VoiceAnalysisResponse
from app.services.voice_analysis_service import VoiceAnalysisError, VoiceAnalysisService

router = APIRouter()

SUPPORTED_SUFFIXES = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".webm"}
SUPPORTED_CONTENT_TYPES = {
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/mpeg",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
    "audio/aac",
    "audio/x-aac",
    "audio/ogg",
    "audio/opus",
    "audio/webm",
    "video/webm",
    "application/ogg",
}


def _source_format(audio: UploadFile) -> str:
    suffix = Path(audio.filename or "").suffix.lower().lstrip(".")
    if suffix:
        return suffix
    return (audio.content_type or "unknown").split("/")[-1]


@router.post("/analyze", response_model=VoiceAnalysisResponse)
async def analyze_voice(
    request: Request,
    audio: Annotated[UploadFile, File(description="WAV, MP3, M4A, AAC, OGG, OPUS 또는 WebM 음성 파일")],
    transcript: Annotated[str | None, Form(max_length=5_000)] = None,
    voice_analysis_service: VoiceAnalysisService = Depends(get_voice_analysis_service),
):
    """Analyze audio features in memory; the API never stores the raw upload."""
    suffix = Path(audio.filename or "").suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES and audio.content_type not in SUPPORTED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="WAV, MP3, M4A, AAC, OGG, OPUS 또는 WebM 음성 파일만 지원합니다.",
        )

    try:
        content = await audio.read(settings.MAX_AUDIO_UPLOAD_BYTES + 1)
    finally:
        await audio.close()
    if len(content) > settings.MAX_AUDIO_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"음성 파일은 최대 {settings.MAX_AUDIO_UPLOAD_BYTES // (1024 * 1024)}MB까지 업로드할 수 있습니다.",
        )
    if not content:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="빈 음성 파일입니다.")

    try:
        async with request.app.state.voice_analysis_semaphore:
            data = await asyncio.wait_for(
                asyncio.to_thread(
                    voice_analysis_service.analyze,
                    content,
                    _source_format(audio),
                    transcript,
                ),
                timeout=settings.AUDIO_ANALYSIS_TIMEOUT_SECONDS + 1,
            )
    except asyncio.TimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_408_REQUEST_TIMEOUT,
            detail="음성 분석 시간이 초과되었습니다. 더 짧은 녹음으로 다시 시도해 주세요.",
        ) from exc
    except VoiceAnalysisError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return VoiceAnalysisResponse(data=data)
