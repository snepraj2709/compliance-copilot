from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app.answering.service import (
    AnswerFunction,
    QuestionResponse,
    answer_question,
    build_answer_function,
)
from app.common.config import Settings, get_settings
from app.common.database import get_db
from app.common.embeddings import EmbeddingFunction, build_embedding_function
from app.common.models import Query
from app.retrieval.service import retrieve_chunks


router = APIRouter(prefix="/api")


class QuestionRequest(BaseModel):
    question: str

    @field_validator("question")
    @classmethod
    def validate_question(cls, value: str) -> str:
        question = value.strip()
        if not question:
            raise ValueError("Question must not be empty")
        return question


def get_embedding_function(
    settings: Annotated[Settings, Depends(get_settings)],
) -> EmbeddingFunction:
    return build_embedding_function(settings)


def get_answer_function(
    settings: Annotated[Settings, Depends(get_settings)],
) -> AnswerFunction:
    return build_answer_function(settings)


@router.post("/questions", response_model=QuestionResponse)
def ask_question(
    request: QuestionRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    embed: Annotated[EmbeddingFunction, Depends(get_embedding_function)],
    generate: Annotated[AnswerFunction, Depends(get_answer_function)],
) -> QuestionResponse:
    retrieval = retrieve_chunks(
        db,
        request.question,
        embed,
        settings.retrieval_min_similarity,
    )
    response = answer_question(request.question, retrieval, generate)
    try:
        db.add(
            Query(
                question=request.question,
                response_json=response.model_dump(mode="json"),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return response
