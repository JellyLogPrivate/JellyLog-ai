from fastapi import Request

from app.services.question_service import QuestionService
from app.services.report_service import ReportService
from app.services.voice_analysis_service import VoiceAnalysisService


def get_question_service(request: Request) -> QuestionService:
    return request.app.state.question_service


def get_voice_analysis_service(request: Request) -> VoiceAnalysisService:
    return request.app.state.voice_analysis_service


def get_report_service(request: Request) -> ReportService:
    return request.app.state.report_service
