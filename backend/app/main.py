from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.api.questions import router as questions_router
from app.common.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Compliance Copilot API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(health_router)
    app.include_router(questions_router)
    return app


app = create_app()
