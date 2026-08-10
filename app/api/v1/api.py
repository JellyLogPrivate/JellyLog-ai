from fastapi import APIRouter
from app.api.v1.endpoints import question

api_router = APIRouter()

# /api/v1/questions/daily
api_router.include_router(question.router, prefix="/questions", tags=["Question Generation"])