from typing import Literal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class QuestionSelfCheckContext(BaseModel):
    """자가진단 원문 없이 질문 톤만 조절하기 위한 최소 요약임."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    result_level: Literal["LOW", "CARE", "HIGH"]
    requires_immediate_support: bool = False


class DailyQuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_name: str = Field(..., min_length=1, max_length=20, description="사용자 이름", examples=["서연"])
    category: str = Field(default="휴식", min_length=1, max_length=20, description="질문 카테고리", examples=["휴식"])
    time_zone: str = Field(default="22시 (밤)", min_length=1, max_length=20, description="현재 시간대", examples=["22시 (밤)"])
    past_context: str | None = Field(default="", max_length=300, description="이전 대화 맥락", examples=["어제 야근함"])
    previous_questions: list[Annotated[str, Field(min_length=1, max_length=300)]] = Field(
        default_factory=list, max_length=14,
        description="같은 사용자에게 이전에 제공한 최근 질문임. 최신순 최대 14개이며 답변 본문은 포함하지 않음.",
    )
    self_check_context: QuestionSelfCheckContext | None = Field(
        default=None,
        description="자가진단 결과의 최소 요약임. 원문 답변·점수는 포함하지 않음.",
    )


class QuestionSupportResource(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str
    contact: str
    description: str


class QuestionSafety(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    level: Literal["normal", "support"] = "normal"
    message: str | None = None
    resources: list[QuestionSupportResource] = Field(default_factory=list)


class DailyQuestionData(BaseModel):
    user_name: str
    category: str
    time_zone: str
    question: str
    diversity_checked: bool = Field(default=False, description="전달된 이전 질문과 유사도 검증을 통과했는지 여부임")
    generation_mode: Literal["llm", "fallback", "safety"] = Field(
        description="llm은 모델 생성, fallback은 기본 질문, safety는 지원 우선 질문임"
    )
    safety: QuestionSafety = Field(
        default_factory=QuestionSafety,
        description="safety 모드일 때 일반 서버가 즉시 표시해야 하는 도움 정보임",
    )


class DailyQuestionResponse(BaseModel):
    success: bool = True
    message: str = "질문이 성공적으로 생성되었습니다."
    data: DailyQuestionData
