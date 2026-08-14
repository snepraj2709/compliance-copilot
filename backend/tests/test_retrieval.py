from uuid import uuid4

from app.retrieval.service import retrieve_chunks


class RowsStub:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self.rows = rows

    def all(self) -> list[tuple[object, ...]]:
        return self.rows


class SessionStub:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self.rows = rows
        self.statement = None

    def execute(self, statement: object) -> RowsStub:
        self.statement = statement
        return RowsStub(self.rows)


def test_retrieval_returns_stored_citation_metadata_and_filters_threshold() -> None:
    relevant_id = uuid4()
    session = SessionStub(
        [
            (
                relevant_id,
                "Incident Response Policy",
                "Notification",
                7,
                "Notify the regulator within the required period.",
                0.1,
            ),
            (
                uuid4(),
                "Privacy Policy",
                "Scope",
                2,
                "This policy applies to personal data.",
                0.8,
            ),
        ]
    )
    embedded_questions: list[str] = []

    result = retrieve_chunks(
        session,  # type: ignore[arg-type]
        "  When must we notify the regulator?  ",
        lambda question: embedded_questions.append(question) or [0.0] * 1024,
        min_similarity=0.3,
    )

    assert embedded_questions == ["When must we notify the regulator?"]
    assert not result.insufficient_evidence
    assert len(result.chunks) == 1
    assert result.chunks[0].chunk_id == relevant_id
    assert result.chunks[0].document_title == "Incident Response Policy"
    assert result.chunks[0].section == "Notification"
    assert result.chunks[0].page_number == 7
    assert result.chunks[0].text.startswith("Notify the regulator")
    assert result.chunks[0].relevance == 0.9
    assert "<=>" in str(session.statement)


def test_retrieval_marks_no_above_threshold_chunks_as_insufficient() -> None:
    session = SessionStub(
        [(uuid4(), "Policy", "Scope", 1, "Weak match", 0.9)]
    )

    result = retrieve_chunks(
        session,  # type: ignore[arg-type]
        "Question",
        lambda question: [0.0] * 1024,
        min_similarity=0.3,
    )

    assert result.chunks == []
    assert result.insufficient_evidence
