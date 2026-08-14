from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

from app.answering.service import ModelAnswer
from app.api.questions import get_answer_function, get_embedding_function
from app.common.database import get_db
from app.common.models import Query
from app.main import create_app


class RowsStub:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self.rows = rows

    def all(self) -> list[tuple[object, ...]]:
        return self.rows


class SessionStub:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self.rows = rows
        self.queries: list[Query] = []
        self.commits = 0
        self.rollbacks = 0

    def execute(self, statement: object) -> RowsStub:
        return RowsStub(self.rows)

    def add(self, query: Query) -> None:
        self.queries.append(query)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


def test_question_endpoint_runs_mocked_end_to_end_and_stores_query(
    monkeypatch,
) -> None:
    chunk_id = uuid4()
    db = SessionStub(
        [
            (
                chunk_id,
                "Incident Response Policy",
                "4. Notification",
                3,
                "Notify the regulator within 72 hours.",
                0.1,
            )
        ]
    )
    embedding_calls: list[dict[str, object]] = []
    answer_calls: list[dict[str, object]] = []

    class EmbeddingsStub:
        def create(self, **kwargs):
            embedding_calls.append(kwargs)
            return SimpleNamespace(
                data=[SimpleNamespace(embedding=[0.0] * 1024)]
            )

    class ResponsesStub:
        def parse(self, **kwargs):
            answer_calls.append(kwargs)
            return SimpleNamespace(
                output_parsed=ModelAnswer(
                    answer="The regulator must be notified within 72 hours.",
                    cited_chunk_ids=[str(chunk_id)],
                    confidence="high",
                    insufficient_evidence=False,
                )
            )

    monkeypatch.setattr(
        "app.common.embeddings.OpenAI",
        lambda api_key: SimpleNamespace(embeddings=EmbeddingsStub()),
    )
    monkeypatch.setattr(
        "app.answering.service.OpenAI",
        lambda api_key: SimpleNamespace(responses=ResponsesStub()),
    )

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    response = client.post(
        "/api/questions",
        json={"question": "  When must the regulator be notified?  "},
    )

    assert response.status_code == 200
    assert response.json() == {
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
    assert len(embedding_calls) == 1
    assert len(answer_calls) == 1
    assert len(db.queries) == 1
    assert db.queries[0].question == "When must the regulator be notified?"
    assert db.queries[0].response_json == response.json()
    assert db.commits == 1
    assert db.rollbacks == 0


def test_question_endpoint_rejects_whitespace_only_question() -> None:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: SessionStub([])

    response = TestClient(app).post("/api/questions", json={"question": "   "})

    assert response.status_code == 422


def test_question_endpoint_returns_abstention_schema_for_insufficient_retrieval() -> None:
    db = SessionStub(
        [(uuid4(), "Policy", "Scope", 1, "Unrelated evidence", 0.9)]
    )
    model_calls = 0

    def generate(question, chunks):
        nonlocal model_calls
        model_calls += 1
        raise AssertionError("The answer model must not be called")

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_embedding_function] = lambda: lambda question: [
        0.0
    ] * 1024
    app.dependency_overrides[get_answer_function] = lambda: generate

    response = TestClient(app).post(
        "/api/questions",
        json={"question": "What is the office dress code?"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "answer": (
            "I could not find enough evidence in the provided documents to answer "
            "this question."
        ),
        "citations": [],
        "confidence": "low",
        "abstained": True,
        "abstain_reason": "INSUFFICIENT_EVIDENCE",
    }
    assert model_calls == 0
    assert len(db.queries) == 1
