from pydantic import BaseModel, Field
from typing import Optional

class DailyQuestionRequest(BaseModel):
    user_name: str = Field(..., description="사용자 이름", example="서연")
    category: str = Field(default="휴식", description="질문 카테고리", example="휴식")
    time_zone: str = Field(default="22시 (밤)", description="현재 시간대", example="22시 (밤)")
    past_context: Optional[str] = Field(default="", description="이전 대화 맥락", example="어제 야근함")

class DailyQuestionData(BaseModel):
    user_name: str
    category: str
    time_zone: str
    question: str

class DailyQuestionResponse(BaseModel):
    success: bool = True
    message: str = "질문이 성공적으로 생성되었습니다."
    data: DailyQuestionData