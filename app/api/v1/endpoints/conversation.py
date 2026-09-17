import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_conversation_service
from app.schemas.conversation_schema import (
    ConversationReplyData,
    ConversationReplyRequest,
    ConversationReplyResponse,
)
from app.services.conversation_service import ConversationService

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/reply", response_model=ConversationReplyResponse)
async def create_conversation_reply(
    request: ConversationReplyRequest,
    conversation_service: ConversationService = Depends(get_conversation_service),
):
    try:
        result = await conversation_service.generate_reply(request)
    except Exception as exc:
        logger.exception("Conversation reply generation failed unexpectedly.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="대화 응답을 생성하지 못했습니다. 잠시 후 다시 시도해 주세요.",
        ) from exc

    if result.generation_mode == "fallback" and not result.is_input_guidance:
        logger.warning("Conversation generation exhausted; returning 503 instead of a canned reply.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI 응답을 생성하지 못했습니다. 잠시 후 다시 시도해 주세요.",
        )

    return ConversationReplyResponse(
        data=ConversationReplyData(
            conversation_id=request.conversation_id,
            reply=result.reply,
            generation_mode=result.generation_mode,
            conversation_status=result.conversation_status,
            can_continue=result.can_continue,
            safety=result.safety,
        )
    )
