import hmac
from typing import Annotated

from fastapi import Header, HTTPException, Request, status

from app.core.config import settings

from app.services.question_service import QuestionService
from app.services.report_service import ReportService
from app.services.voice_analysis_service import VoiceAnalysisService
from app.services.conversation_service import ConversationService


def get_question_service(request: Request) -> QuestionService:
    return request.app.state.question_service


def get_conversation_service(request: Request) -> ConversationService:
    return request.app.state.conversation_service


def get_voice_analysis_service(request: Request) -> VoiceAnalysisService:
    return request.app.state.voice_analysis_service


def get_report_service(request: Request) -> ReportService:
    return request.app.state.report_service


def require_internal_api_key(
    x_ai_server_key: Annotated[str | None, Header()] = None,
) -> None:
    """Require an internal service key only when deployment configured one."""
    if settings.INTERNAL_API_KEY is None:
        return
    if x_ai_server_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="유효한 내부 서비스 인증 정보가 필요합니다.",
        )
    try:
        supplied_key = x_ai_server_key.encode("latin-1")
    except UnicodeEncodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="유효한 내부 서비스 인증 정보가 필요합니다.",
        ) from exc
    if not hmac.compare_digest(supplied_key, settings.INTERNAL_API_KEY.encode("ascii")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="유효한 내부 서비스 인증 정보가 필요합니다.",
        )
