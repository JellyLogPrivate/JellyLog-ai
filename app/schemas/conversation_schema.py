"""Request and response contracts for stateless follow-up conversations."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


_CONVERSATION_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]+$")


class ConversationSchema(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ConversationMessage(ConversationSchema):
    """A previously displayed turn supplied by the general server."""

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=800)


class ConversationReplyRequest(ConversationSchema):
    """All state is supplied by the caller; this service does not store turns."""

    conversation_id: str | None = Field(default=None, min_length=1, max_length=64)
    user_name: str = Field(min_length=1, max_length=20)
    daily_question: str = Field(min_length=1, max_length=250)
    messages: list[ConversationMessage] = Field(default_factory=list, max_length=6)
    user_message: str = Field(min_length=1, max_length=1_500)

    @model_validator(mode="after")
    def validate_context(self) -> "ConversationReplyRequest":
        if self.conversation_id and not _CONVERSATION_ID_PATTERN.fullmatch(self.conversation_id):
            raise ValueError("conversation_id에는 영문, 숫자, ., _, :, - 만 사용할 수 있습니다.")
        total_history_length = sum(len(message.content) for message in self.messages)
        if total_history_length > 4_000:
            raise ValueError("messages의 총 길이는 최대 4,000자입니다.")
        if len(self.messages) % 2 != 0:
            raise ValueError("messages는 user, assistant 순서의 완결된 턴으로 보내야 합니다.")
        for index, message in enumerate(self.messages):
            expected_role = "user" if index % 2 == 0 else "assistant"
            if message.role != expected_role:
                raise ValueError("messages는 user, assistant 순서로 보내야 합니다.")
        return self


class ConversationSupportResource(ConversationSchema):
    name: str
    contact: str
    description: str


class ConversationSafety(ConversationSchema):
    level: Literal["normal", "support"] = "normal"
    message: str | None = None
    resources: list[ConversationSupportResource] = Field(default_factory=list)


class ConversationReplyData(ConversationSchema):
    conversation_id: str | None = None
    reply: str = Field(min_length=1, max_length=600)
    generation_mode: Literal["llm", "fallback", "safety"]
    conversation_status: Literal["ongoing", "safety_support"]
    can_continue: bool = True
    safety: ConversationSafety = Field(default_factory=ConversationSafety)


class ConversationReplyResponse(ConversationSchema):
    success: bool = True
    message: str = "대화 응답이 생성되었습니다."
    data: ConversationReplyData
