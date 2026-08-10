import ollama
from app.core.config import settings
from app.core.prompts import SYSTEM_QUESTION_PROMPT
from app.schemas.question_schema import DailyQuestionRequest

class QuestionService:
    async def generate_daily_question(self, req: DailyQuestionRequest) -> str:
        user_prompt = f"""(사용자 정보 및 맥락)
- 이름: {req.user_name}
- 현재 시간대: {req.time_zone}
- 오늘의 질문 카테고리: {req.category}
- 이전 대화/메모: {req.past_context or '특이사항 없음'}

위 맥락을 바탕으로, {req.user_name}에게 오늘 건넬 가볍고 다정한 질문 1개를 생성해 주세요."""

        client = ollama.AsyncClient()
        response = await client.chat(
            model=settings.OLLAMA_MODEL,
            messages=[
                {'role': 'system', 'content': SYSTEM_QUESTION_PROMPT},
                {'role': 'user', 'content': user_prompt},
            ],
            options={'temperature': 0.7, 'top_p': 0.9}
        )
        
        return response['message']['content'].strip().strip('"\'')

question_service = QuestionService()