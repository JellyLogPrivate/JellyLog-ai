import logging

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_report_service
from app.schemas.report_schema import (
    EmotionAnalysisRequest,
    EmotionAnalysisResponse,
    ReportGenerateRequest,
    ReportGenerateResponse,
)
from app.services.report_service import EmotionAnalysisUnavailable, ReportService

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("/emotion-analysis", response_model=EmotionAnalysisResponse)
async def analyze_emotions(
    request: EmotionAnalysisRequest,
    report_service: ReportService = Depends(get_report_service),
):
    try:
        data = await report_service.analyze_emotions(request)
    except EmotionAnalysisUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="감정 강도 분석을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.",
        ) from exc
    except Exception as exc:
        logger.exception("Emotion analysis failed unexpectedly.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="감정 강도 분석을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.",
        ) from exc

    return EmotionAnalysisResponse(data=data)


@router.post("/generate", response_model=ReportGenerateResponse)
async def generate_report(
    request: ReportGenerateRequest,
    report_service: ReportService = Depends(get_report_service),
):
    try:
        data = await report_service.generate(request)
    except EmotionAnalysisUnavailable as exc:
        raise HTTPException(status_code=502, detail="기록 분석을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.") from exc
    except Exception as exc:
        logger.exception("Report generation failed unexpectedly.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="리포트를 생성하지 못했습니다. 잠시 후 다시 시도해 주세요.",
        ) from exc

    message = "리포트가 생성되었습니다."
    if data.status == "insufficient_data":
        message = "분석 가능한 내용이 부족합니다." if data.coverage.text_entry_count == 0 else "기록이 적어 간단한 리포트로 정리했습니다."
    elif data.status == "safety_support":
        message = "지금의 안전을 먼저 살펴봐요."
    return ReportGenerateResponse(message=message, data=data)
