from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.embeddings import EmbeddingFunction
from app.common.models import Chunk, Document


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: UUID
    document_title: str
    section: str
    page_number: int
    text: str
    relevance: float


@dataclass(frozen=True)
class RetrievalResult:
    chunks: list[RetrievedChunk]
    insufficient_evidence: bool


def retrieve_chunks(
    session: Session,
    question: str,
    embed: EmbeddingFunction,
    min_similarity: float,
) -> RetrievalResult:
    question = question.strip()
    if not question:
        raise ValueError("Question must not be empty")

    question_embedding = embed(question)
    cosine_distance = Chunk.embedding.cosine_distance(question_embedding).label(
        "cosine_distance"
    )
    statement = (
        select(
            Chunk.id,
            Document.title,
            Chunk.section,
            Chunk.page_number,
            Chunk.content,
            cosine_distance,
        )
        .join(Document, Chunk.document_id == Document.id)
        .order_by(cosine_distance)
        .limit(5)
    )

    chunks = [
        RetrievedChunk(
            chunk_id=chunk_id,
            document_title=document_title,
            section=section,
            page_number=page_number,
            text=text,
            relevance=1.0 - float(distance),
        )
        for (
            chunk_id,
            document_title,
            section,
            page_number,
            text,
            distance,
        ) in session.execute(statement).all()
        if 1.0 - float(distance) >= min_similarity
    ]
    return RetrievalResult(chunks=chunks, insufficient_evidence=not chunks)
