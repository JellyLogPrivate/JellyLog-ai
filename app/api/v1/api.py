from fastapi import APIRouter
from app.api.v1.endpoints import question, report, voice

api_router = APIRouter()

# /api/v1/questions/daily
api_router.include_router(question.router, prefix="/questions", tags=["Question Generation"])
api_router.include_router(voice.router, prefix="/voice", tags=["Voice Analysis"])
api_router.include_router(report.router, prefix="/reports", tags=["Report Generation"])
