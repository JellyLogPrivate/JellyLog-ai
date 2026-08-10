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

위 맥락을 바탕으로, {req.user_name}에게 오늘 건넬 가볍고 다정한 질문 1개만 작성하세요."""

        client = ollama.AsyncClient()
        
        response = await client.chat(
            model=settings.OLLAMA_MODEL,
            messages=[
                {'role': 'system', 'content': SYSTEM_QUESTION_PROMPT},
                {'role': 'user', 'content': user_prompt},
            ],
            options={
                'temperature': 0.3,
                'top_p': 0.8,
                'repeat_penalty': 1.2,
                'num_predict': 80,
                'stop': ["\n", "(#@", "[서연", "사용자:"]
            }
        )
        
        raw_content = response['message']['content'].strip()
        cleaned_question = self._clean_generated_text(raw_content)
        
        return cleaned_question

    def _clean_generated_text(self, text: str) -> str:
        first_line = text.split("\n")[0].strip()
        first_line = re.sub(r'([!?~@#$%\^&*])\1{2,}', r'\1', first_line) #반복 문자 제거
        
        first_line = first_line.strip('"\'')
        if len(first_line) < 5:
            return "오늘 하루 동안 기억에 남는 소소한 순간이 있었나요?" #정리 후 텍스트가 너무 짧을 경우 대체 질문 반환
            
        return first_line

question_service = QuestionService()