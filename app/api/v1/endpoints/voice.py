from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.api.deps import get_voice_analysis_service
from app.core.config import settings
from app.schemas.voice_schema import VoiceAnalysisResponse
from app.services.voice_analysis_service import VoiceAnalysisError, VoiceAnalysisService

router = APIRouter()

WAV_CONTENT_TYPES = {"audio/wav", "audio/x-wav", "audio/wave", "application/octet-stream"}


@router.post("/analyze", response_model=VoiceAnalysisResponse)
async def analyze_voice(
    audio: Annotated[UploadFile, File(description="16-bit PCM WAV 음성 파일")],
    transcript: Annotated[str | None, Form(max_length=5_000)] = None,
    voice_analysis_service: VoiceAnalysisService = Depends(get_voice_analysis_service),
):

    filename = (audio.filename or "").lower()
    if audio.content_type not in WAV_CONTENT_TYPES and not filename.endswith(".wav"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="현재는 16-bit PCM WAV 파일만 지원합니다.",
        )

    content = await audio.read(settings.MAX_AUDIO_UPLOAD_BYTES + 1)
    await audio.close()
    if len(content) > settings.MAX_AUDIO_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"음성 파일은 최대 {settings.MAX_AUDIO_UPLOAD_BYTES // (1024 * 1024)}MB까지 업로드할 수 있습니다.",
        )
    if not content:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="빈 음성 파일입니다.")

    try:
        data = voice_analysis_service.analyze(content, transcript)
    except VoiceAnalysisError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return VoiceAnalysisResponse(data=data)
