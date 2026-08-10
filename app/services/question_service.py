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
        
        try:
            response = await client.chat(
                model=settings.OLLAMA_MODEL,
                messages=[
                    {'role': 'system', 'content': SYSTEM_QUESTION_PROMPT},
                    {'role': 'user', 'content': user_prompt},
                ],
                options={
                    'temperature': 0.4,
                    'top_p': 0.8,
                    'repeat_penalty': 1.3,
                    'num_predict': 60,
                    'stop': ["\n", "(#@", "[서연", "사용자:", "답변:"]
                }
            )
            
            raw_content = response['message']['content'].strip()
            cleaned_question = self._clean_generated_text(raw_content, req.user_name)
            return cleaned_question

        except Exception as e:
            return f"{req.user_name}아, 오늘 집에 오자마자 제일 먼저 한 게 뭐야?"

    def _clean_generated_text(self, text: str, user_name: str) -> str:
        # ai가 생성한 텍스트에서 반복되는 문자, 공백 등등 제거.
        first_line = text.split("\n")[0].strip()
        first_line = re.sub(r'[^\w\s\.\?\!,가-힣]', '', first_line)
        
        first_line = re.sub(r'([!?\.,])\1+', r'\1', first_line)
        first_line = re.sub(r'\s+', ' ', first_line).strip(' "\'')
        
        banned_words = ["어땠어", "무슨 일", "지냈어", "안녕", "어떠셨"]
        is_banned = any(word in first_line for word in banned_words)
        
        if len(first_line) < 8 or is_banned:
            return f"{user_name}아, 오늘 하루 동안 기억에 남는 소소한 순간이 있었어?"
            
        return first_line

question_service = QuestionService()