import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.api import api_router
from app.clients.gemini_client import GeminiAsyncClient
from app.core.config import settings
from app.core.internal_auth import InternalApiKeyMiddleware
from app.core.request_id import RequestIdMiddleware
from app.core.request_path import NormalizeRootPathMiddleware
from app.core.request_limits import (
    RequestBodyLimitMiddleware,
    RequestConcurrencyLimitMiddleware,
)
from app.core.runtime import validate_runtime_dependencies
from app.services.conversation_service import ConversationService
from app.services.question_service import QuestionService
from app.services.report_service import ReportService
from app.services.voice_analysis_service import VoiceAnalysisService
from app.services.voice_transcription_service import VoiceTranscriptionService
from app.services.live_research import LiveResearchProvider

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_runtime_dependencies()
    client = GeminiAsyncClient(api_key=settings.GEMINI_API_KEY)
    llm_semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_LLM_CALLS)
    research = LiveResearchProvider(
        enabled=settings.LIVE_RESEARCH_ENABLED,
        timeout_seconds=settings.LIVE_RESEARCH_TIMEOUT_SECONDS,
        ttl_seconds=settings.LIVE_RESEARCH_CACHE_TTL_SECONDS,
    )
    app.state.research_provider = research

    app.state.question_service = QuestionService(client=client, llm_semaphore=llm_semaphore)
    app.state.conversation_service = ConversationService(client=client, llm_semaphore=llm_semaphore, research_provider=research)
    app.state.report_service = ReportService(client=client, llm_semaphore=llm_semaphore, research_provider=research)
    app.state.voice_analysis_service = VoiceAnalysisService(
        max_duration_seconds=settings.MAX_AUDIO_DURATION_SECONDS,
        sample_rate_hz=settings.AUDIO_ANALYSIS_SAMPLE_RATE_HZ,
        ffmpeg_binary=settings.FFMPEG_BINARY,
        decode_timeout_seconds=settings.AUDIO_ANALYSIS_TIMEOUT_SECONDS,
    )
    app.state.voice_analysis_semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_AUDIO_ANALYSES)
    app.state.voice_transcription_service = VoiceTranscriptionService(client, llm_semaphore)

    warmup = asyncio.create_task(research.warm_cache()) if settings.LIVE_RESEARCH_ENABLED else None
    try:
        yield
    finally:
        if warmup is not None:
            warmup.cancel()
            await asyncio.gather(warmup, return_exceptions=True)
        try:
            await client.aclose()
        finally:
            await research.aclose()


app = FastAPI(title=settings.PROJECT_NAME, version=settings.VERSION, lifespan=lifespan)

app.add_middleware(
    RequestBodyLimitMiddleware,
    limits={
        "/api/v1/questions/daily": settings.MAX_QUESTION_REQUEST_BYTES,
        "/api/v1/conversations/reply": settings.MAX_CONVERSATION_REQUEST_BYTES,
        "/api/v1/reports/emotion-analysis": settings.MAX_REPORT_REQUEST_BYTES,
        "/api/v1/reports/generate": settings.MAX_REPORT_REQUEST_BYTES,
        "/api/v1/voice/analyze": settings.MAX_VOICE_REQUEST_BYTES,
    },
    receive_timeouts={
        "/api/v1/questions/daily": settings.API_BODY_TIMEOUT_SECONDS,
        "/api/v1/conversations/reply": settings.API_BODY_TIMEOUT_SECONDS,
        "/api/v1/reports/emotion-analysis": settings.API_BODY_TIMEOUT_SECONDS,
        "/api/v1/reports/generate": settings.API_BODY_TIMEOUT_SECONDS,
        "/api/v1/voice/analyze": settings.AUDIO_UPLOAD_TIMEOUT_SECONDS,
    },
)
app.add_middleware(
    RequestConcurrencyLimitMiddleware,
    path="/api/v1/voice/analyze",
    max_concurrent_requests=settings.MAX_CONCURRENT_VOICE_REQUESTS,
    queue_timeout_seconds=settings.AUDIO_QUEUE_TIMEOUT_SECONDS,
)
app.add_middleware(InternalApiKeyMiddleware)
app.add_middleware(NormalizeRootPathMiddleware)
app.add_middleware(RequestIdMiddleware)

app.include_router(api_router, prefix="/api/v1")


@app.get("/")
def health_check():
    return {"status": "ok", "project": settings.PROJECT_NAME}
