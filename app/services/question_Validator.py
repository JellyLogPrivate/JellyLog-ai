import logging
import re

import ollama

from app.core.config import settings
from app.schemas.question_schema import DailyQuestionRequest

logger = logging.getLogger(__name__)

_BANNED_WORDS = ("어땠어", "무슨 일", "지냈어", "안녕", "어떠셨")
_ALLOWED_CHARS_PATTERN = re.compile(r'[^\w\s\.\?\!,가-힣]')
_REPEAT_PUNCT_PATTERN = re.compile(r'([!?\.,])\1+')
_WHITESPACE_PATTERN = re.compile(r'\s+')
_HANGUL_PATTERN = re.compile(r'[가-힣]')


class QuestionValidator:
    def clean_by_rules(self, text: str) -> str | None:
        first_line = text.split("\n")[0].strip()
        first_line = _ALLOWED_CHARS_PATTERN.sub('', first_line)
        first_line = _REPEAT_PUNCT_PATTERN.sub(r'\1', first_line)
        first_line = _WHITESPACE_PATTERN.sub(' ', first_line).strip(' "\'')

        if len(_HANGUL_PATTERN.findall(first_line)) < 5:
            return None
        if "?" not in first_line:
            return None
        if len(first_line) < 8:
            return None
        if any(word in first_line for word in _BANNED_WORDS):
            return None

        return first_line

    async def validate_by_ai(
        self,
        client: ollama.AsyncClient,
        candidate_question: str,
        req: DailyQuestionRequest,
    ) -> bool:
        eval_prompt = f"""다음 질문이 주어진 조건과 맥락에 비추어 볼 때 적절한지 엄격하게 평가해주세요.

[생성된 질문]: "{candidate_question}"
[수신자 이름]: {req.user_name}
[카테고리]: {req.category}
[이전 맥락]: {req.past_context or '없음'}

[평가 기준]
1. 질문이 자연스러운 한국어 문장인가?
2. 이모지나 특수문자가 비정상적으로 반복되지 않은 구체적인 질문인가?
3. 너무 진부하거나 광범위한 질문(예: 오늘 하루 어땠어?, 잘 지냈어?)이 아닌가?

위 3가지 기준을 모두 만족하면 'PASS', 하나라도 부족하면 'FAIL'만 정확히 출력하세요."""

        try:
            response = await client.chat(
                model=settings.OLLAMA_MODEL,
                messages=[{'role': 'user', 'content': eval_prompt}],
                options={'temperature': 0.0, 'num_predict': 10},
            )
            result = response['message']['content'].strip().upper()
            return "PASS" in result
        except Exception:
            logger.exception("AI 검증 호출 실패 - 검증을 통과시키고 진행합니다.")
            return True


question_validator = QuestionValidator()