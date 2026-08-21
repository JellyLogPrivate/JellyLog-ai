import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_question_service
from app.schemas.question_schema import DailyQuestionRequest, DailyQuestionResponse, DailyQuestionData
from app.services.question_service import QuestionService

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/daily", response_model=DailyQuestionResponse)
async def create_daily_question(
    request: DailyQuestionRequest,
    question_service: QuestionService = Depends(get_question_service),
):
    try:
        result = await question_service.generate_daily_question(request)
    except Exception as exc:
        logger.exception("Question generation failed unexpectedly.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="질문을 생성하지 못했습니다. 잠시 후 다시 시도해 주세요.",
        ) from exc

    return DailyQuestionResponse(
        data=DailyQuestionData(
            user_name=request.user_name,
            category=request.category,
            time_zone=request.time_zone,
            question=result.question,
            generation_mode=result.generation_mode,
            safety=result.safety,
        )
    )
