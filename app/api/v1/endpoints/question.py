from fastapi import APIRouter, HTTPException, status
from app.schemas.question_schema import DailyQuestionRequest, DailyQuestionResponse, DailyQuestionData
from app.services.question_service import question_service

router = APIRouter()

@router.post("/daily", response_model=DailyQuestionResponse)
async def create_daily_question(request: DailyQuestionRequest):
    try:
        question = await question_service.generate_daily_question(request)
        return DailyQuestionResponse(
            data=DailyQuestionData(
                user_name=request.user_name,
                category=request.category,
                time_zone=request.time_zone,
                question=question
            )
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"질문 생성 실패: {str(e)}"
        )