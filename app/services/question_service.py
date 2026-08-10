import re
import ollama
from app.core.config import settings
from app.core.prompts import SYSTEM_QUESTION_PROMPT
from app.schemas.question_schema import DailyQuestionRequest

class QuestionService:
    async def generate_daily_question(self, req: DailyQuestionRequest) -> str:
        user_prompt = f"""[사용자 정보 및 맥락]
- 이름: {req.user_name}
- 현재 시간대: {req.time_zone}
- 오늘의 질문 카테고리: {req.category}
- 이전 대화/메모: {req.past_context or '특이사항 없음'}

위 맥락을 바탕으로, {req.user_name}에게 오늘 건넬 가볍고 구체적인 질문 1개만 이모지 없이 작성하세요."""

        client = ollama.AsyncClient()
        max_retries = 3

        for attempt in range(1, max_retries + 1):
            try:
                response = await client.chat(
                    model=settings.OLLAMA_MODEL,
                    messages=[
                        {'role': 'system', 'content': SYSTEM_QUESTION_PROMPT},
                        {'role': 'user', 'content': user_prompt},
                    ],
                    options={
                        'temperature': 0.5,
                        'top_p': 0.9,
                        'repeat_penalty': 1.1,
                        'num_predict': 128,
                        'stop': ["\n", "사용자:", "답변:"]
                    }
                )

                raw_content = response['message']['content'].strip()

                cleaned_question = self._clean_generated_text(raw_content)
                if cleaned_question:
                    return cleaned_question


            except Exception as e:
                print(f"[{attempt}차 시도 오류] {e}")

        return f"{req.user_name}아, 오늘 집에 오자마자 제일 먼저 한 게 뭐야?"

    def _clean_generated_text(self, text: str) -> str | None:
        first_line = text.split("\n")[0].strip()
        first_line = re.sub(r'[^\w\s\.\?\!,가-힣]', '', first_line)
        first_line = re.sub(r'([!?\.,])\1+', r'\1', first_line)
        first_line = re.sub(r'\s+', ' ', first_line).strip(' "\'')

        hangul_count = len(re.findall(r'[가-힣]', first_line))
        if hangul_count < 5:
            return None

        if "?" not in first_line:
            return None

        if len(first_line) < 8:
            return None

        banned_words = ["어땠어", "무슨 일", "지냈어", "안녕", "어떠셨"]
        if any(word in first_line for word in banned_words):
            return None

        return first_line

question_service = QuestionService()