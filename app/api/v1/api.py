from fastapi import APIRouter, Depends

from app.api.deps import require_internal_api_key
from app.api.v1.endpoints import conversation, question, report, voice

api_router = APIRouter(dependencies=[Depends(require_internal_api_key)])

# /api/v1/questions/daily
api_router.include_router(question.router, prefix="/questions", tags=["Question Generation"])
api_router.include_router(conversation.router, prefix="/conversations", tags=["Follow-up Conversation"])
api_router.include_router(voice.router, prefix="/voice", tags=["Voice Analysis"])
api_router.include_router(report.router, prefix="/reports", tags=["Report Generation"])
