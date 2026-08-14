import json
from types import SimpleNamespace
from uuid import uuid4

from app.answering.service import (
    ABSTAIN_ANSWER,
    ModelAnswer,
    answer_question,
    build_answer_function,
)
from app.common.config import Settings
from app.retrieval.service import RetrievalResult, RetrievedChunk


def chunk() -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=uuid4(),
        document_title="Incident Response Policy",
        section="4. Notification",
        page_number=3,
        text="Notify the regulator within 72 hours.",
        relevance=0.9,
    )


def test_supported_answer_uses_retrieved_citation_metadata() -> None:
    evidence = chunk()
    result = answer_question(
        "When must the regulator be notified?",
        RetrievalResult(chunks=[evidence], insufficient_evidence=False),
        lambda question, chunks: ModelAnswer(
            answer="The regulator must be notified within 72 hours.",
            cited_chunk_ids=[str(evidence.chunk_id)],
            confidence="high",
            insufficient_evidence=False,
        ),
    )

    assert result.model_dump() == {
        "answer": "The regulator must be notified within 72 hours.",
        "citations": [
            {
                "document": "Incident Response Policy",
                "section": "4. Notification",
                "page": 3,
                "quote": "Notify the regulator within 72 hours.",
            }
        ],
        "confidence": "high",
        "abstained": False,
        "abstain_reason": None,
    }


def test_unknown_citation_id_causes_abstention() -> None:
    evidence = chunk()
    result = answer_question(
        "When must the regulator be notified?",
        RetrievalResult(chunks=[evidence], insufficient_evidence=False),
        lambda question, chunks: ModelAnswer(
            answer="Within 72 hours.",
            cited_chunk_ids=[str(uuid4())],
            confidence="high",
            insufficient_evidence=False,
        ),
    )

    assert result.abstained
    assert result.answer == ABSTAIN_ANSWER
    assert result.citations == []
    assert result.confidence == "low"
    assert result.abstain_reason == "INSUFFICIENT_EVIDENCE"


def test_insufficient_retrieval_abstains_without_calling_model() -> None:
    model_calls = 0

    def generate(question: str, chunks: list[RetrievedChunk]) -> ModelAnswer:
        nonlocal model_calls
        model_calls += 1
        raise AssertionError("The answer model must not be called")

    result = answer_question(
        "What is the office dress code?",
        RetrievalResult(chunks=[], insufficient_evidence=True),
        generate,
    )

    assert result.abstained
    assert model_calls == 0


def test_answer_model_uses_one_structured_output_request(monkeypatch) -> None:
    evidence = chunk()
    calls: list[dict[str, object]] = []

    class ResponsesStub:
        def parse(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                output_parsed=ModelAnswer(
                    answer="Within 72 hours.",
                    cited_chunk_ids=[str(evidence.chunk_id)],
                    confidence="high",
                    insufficient_evidence=False,
                )
            )

    monkeypatch.setattr(
        "app.answering.service.OpenAI",
        lambda api_key: SimpleNamespace(responses=ResponsesStub()),
    )
    settings = Settings(
        openai_api_key="test-key",
        openai_synthesis_model="gpt-5.6-luna",
        openai_embedding_model="text-embedding-3-large",
        openai_embedding_dimensions=1024,
        database_url="postgresql+psycopg://test:test@localhost/test",
        _env_file=None,
    )

    result = build_answer_function(settings)("When?", [evidence])

    assert result.answer == "Within 72 hours."
    assert len(calls) == 1
    assert calls[0]["model"] == "gpt-5.6-luna"
    assert calls[0]["text_format"] is ModelAnswer
    assert calls[0]["store"] is False
    payload = json.loads(str(calls[0]["input"]))
    assert payload["question"] == "When?"
    assert payload["evidence"][0]["chunk_id"] == str(evidence.chunk_id)
