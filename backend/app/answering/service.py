import json
from collections.abc import Callable
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel, ConfigDict, field_validator

from app.common.config import Settings
from app.retrieval.service import RetrievalResult, RetrievedChunk


Confidence = Literal["high", "medium", "low"]
ABSTAIN_ANSWER = (
    "I could not find enough evidence in the provided documents to answer this "
    "question."
)
ABSTAIN_REASON = "INSUFFICIENT_EVIDENCE"


class ModelAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str
    cited_chunk_ids: list[str]
    confidence: Confidence
    insufficient_evidence: bool

    @field_validator("answer")
    @classmethod
    def strip_answer(cls, value: str) -> str:
        return value.strip()


class Citation(BaseModel):
    document: str
    section: str
    page: int
    quote: str


class QuestionResponse(BaseModel):
    answer: str
    citations: list[Citation]
    confidence: Confidence
    abstained: bool
    abstain_reason: Literal["INSUFFICIENT_EVIDENCE"] | None


AnswerFunction = Callable[[str, list[RetrievedChunk]], ModelAnswer]

SYSTEM_INSTRUCTIONS = """You answer compliance questions using only the supplied evidence.
Give a concise answer and cite only chunk IDs present in the evidence.
Do not use general knowledge or fill gaps.
Set insufficient_evidence to true when the evidence does not answer the question."""


def build_answer_function(settings: Settings) -> AnswerFunction:
    client = OpenAI(api_key=settings.openai_api_key.get_secret_value())

    def generate(question: str, chunks: list[RetrievedChunk]) -> ModelAnswer:
        evidence = [
            {
                "chunk_id": str(chunk.chunk_id),
                "document": chunk.document_title,
                "section": chunk.section,
                "page": chunk.page_number,
                "text": chunk.text,
            }
            for chunk in chunks
        ]
        response = client.responses.parse(
            model=settings.openai_synthesis_model,
            instructions=SYSTEM_INSTRUCTIONS,
            input=json.dumps({"question": question, "evidence": evidence}),
            text_format=ModelAnswer,
            store=False,
        )
        if response.output_parsed is None:
            raise RuntimeError("The answer model returned no structured result")
        return response.output_parsed

    return generate


def _abstain() -> QuestionResponse:
    return QuestionResponse(
        answer=ABSTAIN_ANSWER,
        citations=[],
        confidence="low",
        abstained=True,
        abstain_reason=ABSTAIN_REASON,
    )


def answer_question(
    question: str,
    retrieval: RetrievalResult,
    generate: AnswerFunction,
) -> QuestionResponse:
    if retrieval.insufficient_evidence or not retrieval.chunks:
        return _abstain()

    model_answer = generate(question, retrieval.chunks)
    evidence_by_id = {str(chunk.chunk_id): chunk for chunk in retrieval.chunks}
    if (
        model_answer.insufficient_evidence
        or not model_answer.answer
        or not model_answer.cited_chunk_ids
        or any(chunk_id not in evidence_by_id for chunk_id in model_answer.cited_chunk_ids)
    ):
        return _abstain()

    citations = [
        Citation(
            document=evidence_by_id[chunk_id].document_title,
            section=evidence_by_id[chunk_id].section,
            page=evidence_by_id[chunk_id].page_number,
            quote=evidence_by_id[chunk_id].text,
        )
        for chunk_id in model_answer.cited_chunk_ids
    ]
    return QuestionResponse(
        answer=model_answer.answer,
        citations=citations,
        confidence=model_answer.confidence,
        abstained=False,
        abstain_reason=None,
    )
