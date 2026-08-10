import asyncio
import logging

import ollama

from app.core.config import settings
from app.core.prompts import SYSTEM_QUESTION_PROMPT
from app.schemas.question_schema import DailyQuestionRequest
from app.services.question_Validator import question_validator

logger = logging.getLogger(__name__)


class QuestionService:
    def __init__(self, client: ollama.AsyncClient, llm_semaphore: asyncio.Semaphore):
        self._client = client
        self._semaphore = llm_semaphore

    async def generate_daily_question(self, req: DailyQuestionRequest) -> str:
        user_prompt = f"""[사용자 정보 및 맥락]
- 이름: {req.user_name}
- 현재 시간대: {req.time_zone}
- 오늘의 질문 카테고리: {req.category}
- 이전 대화/메모: {req.past_context or '특이사항 없음'}

위 맥락을 바탕으로, {req.user_name}에게 오늘 건넬 가볍고 구체적인 질문 1개만 이모지 없이 작성하세요."""

        for attempt in range(1, settings.MAX_GENERATION_RETRIES + 1):
            temperature = 0.5 + (attempt - 1) * 0.15

            raw_content = await self._call_llm(
                messages=[
                    {'role': 'system', 'content': SYSTEM_QUESTION_PROMPT},
                    {'role': 'user', 'content': user_prompt},
                ],
                temperature=temperature,
                num_predict=128,
                stop=["\n", "사용자:", "답변:"],
                attempt=attempt,
            )
            if raw_content is None:
                continue

            cleaned = question_validator.clean_by_rules(raw_content)
            if cleaned is None:
                logger.info("[%d차 시도] 규칙 기반 필터 탈락: %r", attempt, raw_content)
                continue

            is_valid = await question_validator.validate_by_ai(self._client, cleaned, req)
            if not is_valid:
                logger.info("[%d차 시도] AI 검증 탈락: %r", attempt, cleaned)
                continue

            return cleaned

        logger.warning("모든 재시도(%d회) 실패, fallback 질문 반환", settings.MAX_GENERATION_RETRIES)
        return f"{req.user_name}아, 오늘 집에 오자마자 제일 먼저 한 게 뭐야?"

    async def _call_llm(
        self,
        messages: list[dict],
        temperature: float,
        num_predict: int,
        stop: list[str],
        attempt: int,
    ) -> str | None:
        try:
            async with self._semaphore:
                response = await asyncio.wait_for(
                    self._client.chat(
                        model=settings.OLLAMA_MODEL,
                        messages=messages,
                        options={
                            'temperature': temperature,
                            'top_p': 0.9,
                            'repeat_penalty': 1.1,
                            'num_predict': num_predict,
                            'stop': stop,
                        },
                    ),
                    timeout=settings.OLLAMA_TIMEOUT,
                )
            return response['message']['content'].strip()
        except asyncio.TimeoutError:
            logger.warning("[%d차 시도] Ollama 응답 타임아웃(%.1fs)", attempt, settings.OLLAMA_TIMEOUT)
        except Exception:
            logger.exception("[%d차 시도] Ollama 호출 실패", attempt)
        return None