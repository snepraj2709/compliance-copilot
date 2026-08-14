from pathlib import Path

from app.common.models import Document
from app.ingestion import service
from app.ingestion.service import PreparedChunk, PreparedDocument, ingest_pdf


class SessionStub:
    def __init__(self) -> None:
        self.documents: list[Document] = []
        self.commits = 0
        self.rollbacks = 0

    def scalar(self, statement: object) -> object | None:
        return object() if self.documents else None

    def add(self, document: Document) -> None:
        self.documents.append(document)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


def test_unchanged_pdf_does_not_duplicate_document_or_chunks(
    tmp_path: Path,
    monkeypatch,
) -> None:
    pdf_path = tmp_path / "policy.pdf"
    pdf_path.write_bytes(b"unchanged policy")
    prepared = PreparedDocument(
        filename=pdf_path.name,
        title="Policy",
        content_hash="ignored by stub",
        raw_text="Policy text",
        chunks=[
            PreparedChunk(
                content="Policy text",
                contextualized_content="Policy\nPolicy text",
                section="Policy",
                page_number=1,
                chunk_order=0,
            )
        ],
    )
    monkeypatch.setattr(service, "prepare_pdf", lambda *args: prepared)
    embedding_calls: list[str] = []

    def embed(text: str) -> list[float]:
        embedding_calls.append(text)
        return [0.0] * 1024

    session = SessionStub()
    first = ingest_pdf(  # type: ignore[arg-type]
        session, pdf_path, object(), object(), embed
    )
    second = ingest_pdf(  # type: ignore[arg-type]
        session, pdf_path, object(), object(), embed
    )

    assert first == (True, 1)
    assert second == (False, 0)
    assert len(session.documents) == 1
    assert len(session.documents[0].chunks) == 1
    assert embedding_calls == ["Policy\nPolicy text"]
    assert session.commits == 1
    assert session.rollbacks == 0


def test_manifest_is_sorted_and_contains_only_listed_pdfs(tmp_path: Path) -> None:
    (tmp_path / "assignment-files.txt").write_text("z.pdf\na.pdf\n", encoding="utf-8")
    (tmp_path / "z.pdf").write_bytes(b"z")
    (tmp_path / "a.pdf").write_bytes(b"a")
    (tmp_path / "unlisted.pdf").write_bytes(b"not selected")

    assert [path.name for path in service.load_manifest(tmp_path)] == ["a.pdf", "z.pdf"]
