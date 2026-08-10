from typing import Optional

from pydantic import BaseModel, Field


class DailyQuestionRequest(BaseModel):
    user_name: str = Field(..., min_length=1, max_length=20, description="사용자 이름", example="서연")
    category: str = Field(default="휴식", max_length=20, description="질문 카테고리", example="휴식")
    time_zone: str = Field(default="22시 (밤)", max_length=20, description="현재 시간대", example="22시 (밤)")
    past_context: Optional[str] = Field(default="", max_length=300, description="이전 대화 맥락", example="어제 야근함")


class DailyQuestionData(BaseModel):
    user_name: str
    category: str
    time_zone: str
    question: str


class DailyQuestionResponse(BaseModel):
    success: bool = True
    message: str = "질문이 성공적으로 생성되었습니다."
    data: DailyQuestionData