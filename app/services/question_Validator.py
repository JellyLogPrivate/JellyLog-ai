import re
import ollama
from app.core.config import settings
from app.schemas.question_schema import DailyQuestionRequest

class QuestionValidator:
    def clean_by_rules(self, text: str) -> str | None:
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

    async def validate_by_ai(
        self, 
        client: ollama.AsyncClient, 
        candidate_question: str, 
        req: DailyQuestionRequest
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
                options={
                    'temperature': 0.0,
                    'num_predict': 10
                }
            )
            
            result = response['message']['content'].strip().upper()
            return "PASS" in result

        except Exception as e:
            print(e)
            return True

question_validator = QuestionValidator()