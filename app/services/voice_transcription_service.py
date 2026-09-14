import asyncio
import io
import logging
import wave

from pydantic import BaseModel, ConfigDict, Field

from app.clients.gemini_client import GeminiAsyncClient
from app.core.config import settings
from app.schemas.voice_schema import VoiceAnalysisData
from app.services.voice_analysis_service import VoiceAnalysisError
from app.services.voice_methodology import transcript_rates

logger = logging.getLogger(__name__)


class TranscriptionResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    transcript: str = Field(max_length=5_000)


class VoiceTranscriptionService:
    def __init__(self, client: GeminiAsyncClient, semaphore: asyncio.Semaphore):
        self._client = client
        self._semaphore = semaphore

    async def complete(self, data: VoiceAnalysisData, wav: bytes) -> VoiceAnalysisData:
        if len(wav) > 14 * 1024 * 1024:
            raise VoiceAnalysisError("전사 가능한 크기를 초과했습니다. 더 짧게 녹음해 주세요.", 413)
        if data.metrics.speech_duration_seconds < 0.5:
            with wave.open(io.BytesIO(wav), "rb") as decoded:
                has_signal = any(decoded.readframes(decoded.getnframes()))
            if not has_signal:
                raise VoiceAnalysisError("말소리를 충분히 확인하지 못했습니다. 다시 녹음해 주세요.", error_code="NO_SPEECH_DETECTED")
        try:
            async with asyncio.timeout(settings.AUDIO_TRANSCRIPTION_TIMEOUT_SECONDS):
                async with self._semaphore:
                    raw = await self._client.transcribe_audio(model=settings.GEMINI_MODEL, audio=wav)
            text = TranscriptionResult.model_validate_json(raw).transcript
        except TimeoutError as exc:
            raise VoiceAnalysisError("음성 전사 시간이 초과되었습니다. 더 짧게 녹음해 주세요.", 408) from exc
        except Exception as exc:
            logger.warning("Voice transcription failed type=%s status=%s", type(exc).__name__, getattr(exc, "code", None))
            raise VoiceAnalysisError("음성을 전사하지 못했습니다. 잠시 후 다시 시도해 주세요.", 502) from exc
        if not text:
            raise VoiceAnalysisError("인식할 수 있는 말소리가 없습니다. 다시 녹음해 주세요.", error_code="TRANSCRIPT_EMPTY")
        rate, overall_rate = transcript_rates(text, data.metrics.speech_duration_seconds, data.metrics.duration_seconds)
        notes = list(data.quality_notes)
        if rate is None:
            notes.append(
                "발화 추정 길이가 짧아 말하기 속도는 제외했어요."
                if data.metrics.speech_duration_seconds < 0.5
                else "전사문과 발화 추정 길이가 크게 달라 말하기 속도는 제외했어요."
            )
        payload = data.model_dump()
        payload.update(transcript=text, transcript_source="server", quality_notes=notes[:10])
        if notes and data.quality == "good":
            payload["quality"] = "low"
        payload["metrics"]["speaking_rate_words_per_second"] = rate
        payload["metrics"]["articulation_rate_eojeol_per_second"] = rate
        payload["metrics"]["speaking_rate_eojeol_per_second"] = overall_rate
        return VoiceAnalysisData.model_validate(payload)
