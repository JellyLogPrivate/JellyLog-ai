import asyncio
import logging
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status

from app.api.deps import get_voice_analysis_service
from app.core.config import settings
from app.schemas.voice_schema import VoiceAnalysisResponse
from app.services.voice_analysis_service import VoiceAnalysisError, VoiceAnalysisService
from app.schemas.voice_schema import VoiceReference

router = APIRouter()
logger = logging.getLogger(__name__)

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

CONTENT_TYPE_FORMATS = {
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/aac": "aac",
    "audio/x-aac": "aac",
    "audio/ogg": "ogg",
    "application/ogg": "ogg",
    "audio/opus": "opus",
    "audio/webm": "webm",
    "video/webm": "webm",
}


def _normalized_content_type(audio: UploadFile) -> str:
    return (audio.content_type or "").split(";", 1)[0].strip().lower()


def _source_format(audio: UploadFile) -> str:
    suffix = Path(audio.filename or "").suffix.lower().lstrip(".")
    if f".{suffix}" in SUPPORTED_SUFFIXES:
        return suffix
    return CONTENT_TYPE_FORMATS.get(_normalized_content_type(audio), "unknown")


def _release_after_background_analysis(task: asyncio.Task, semaphore: asyncio.Semaphore) -> None:
    try:
        task.result()
    except BaseException:
        pass
    finally:
        semaphore.release()


@router.post("/analyze", response_model=VoiceAnalysisResponse)
async def analyze_voice(
    request: Request,
    audio: Annotated[UploadFile, File(description="WAV, MP3, M4A, AAC, OGG, OPUS 또는 WebM 음성 파일")],
    transcript: Annotated[str | None, Form(max_length=5_000, description="구버전 호환용. 입력값은 사용하지 않고 서버에서 전사함")] = None,
    voice_analysis_service: VoiceAnalysisService = Depends(get_voice_analysis_service),
):
    suffix = Path(audio.filename or "").suffix.lower()
    content_type = _normalized_content_type(audio)
    if suffix not in SUPPORTED_SUFFIXES and content_type not in SUPPORTED_CONTENT_TYPES:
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
        logger.warning("Voice upload rejected request_id=%s reason=AUDIO_EMPTY", request.state.request_id)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="빈 음성 파일입니다.", headers={"X-Voice-Error-Code": "AUDIO_EMPTY"})

    semaphore: asyncio.Semaphore = request.app.state.voice_analysis_semaphore
    try:
        await asyncio.wait_for(
            semaphore.acquire(), timeout=settings.AUDIO_QUEUE_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="음성 분석 요청이 많습니다. 잠시 후 다시 시도해 주세요.",
        ) from exc

    worker = asyncio.create_task(
        asyncio.to_thread(
            voice_analysis_service.analyze_with_wav,
            content,
            _source_format(audio),
        )
    )
    release_in_finally = True
    try:
        data, wav = await asyncio.wait_for(
            asyncio.shield(worker), timeout=settings.AUDIO_ANALYSIS_TIMEOUT_SECONDS + 1
        )
        data = await request.app.state.voice_transcription_service.complete(data, wav)
    except asyncio.TimeoutError as exc:
        worker.add_done_callback(
            lambda task: _release_after_background_analysis(task, semaphore)
        )
        release_in_finally = False
        raise HTTPException(
            status_code=status.HTTP_408_REQUEST_TIMEOUT,
            detail="음성 분석 시간이 초과되었습니다. 더 짧은 녹음으로 다시 시도해 주세요.",
        ) from exc
    except asyncio.CancelledError:
        if not worker.done():
            worker.add_done_callback(
                lambda task: _release_after_background_analysis(task, semaphore)
            )
            release_in_finally = False
        raise
    except VoiceAnalysisError as exc:
        logger.warning(
            "Voice analysis rejected request_id=%s status=%s reason=%s",
            request.state.request_id, exc.status_code, exc.error_code,
        )
        raise HTTPException(status_code=exc.status_code, detail=str(exc), headers={"X-Voice-Error-Code": exc.error_code}) from exc
    except Exception as exc:
        logger.exception("Voice analysis failed unexpectedly.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="음성 분석을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.",
        ) from exc
    finally:
        if release_in_finally:
            semaphore.release()

    research = getattr(request.app.state, "research_provider", None)
    if research is not None and data.methodology is not None:
        snapshot = await research.context("voice")
        for study in snapshot.get("studies", []):
            data.methodology.references.append(VoiceReference(
                id=study["id"], title=study["title"], url=study["url"],
                application=study["application"] + " 검색 초록 후보이며 전체 원문 검토나 현재 산식의 검증을 뜻하지 않음.",
            ))
            data.methodology.limitations.append(study["limits"])
    return VoiceAnalysisResponse(data=data)
