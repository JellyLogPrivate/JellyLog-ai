import asyncio
import logging
from contextlib import asynccontextmanager

import ollama
from fastapi import FastAPI

from app.api.v1.api import api_router
from app.core.config import settings
from app.services.question_service import QuestionService

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    client = ollama.AsyncClient(host=settings.OLLAMA_HOST)
    llm_semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_LLM_CALLS)

    app.state.question_service = QuestionService(client=client, llm_semaphore=llm_semaphore)

    yield

    close = getattr(client, "aclose", None) or getattr(client, "close", None)
    if close is not None:
        result = close()
        if asyncio.iscoroutine(result):
            await result


app = FastAPI(title=settings.PROJECT_NAME, version=settings.VERSION, lifespan=lifespan)

app.include_router(api_router, prefix="/api/v1")


@app.get("/")
def health_check():
    return {"status": "ok", "project": settings.PROJECT_NAME}