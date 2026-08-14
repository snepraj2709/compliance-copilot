from app.common.config import get_settings
from app.common.database import get_session_factory
from app.common.embeddings import build_embedding_function
from app.ingestion.service import ingest_manifest


def main() -> None:
    settings = get_settings()
    embed = build_embedding_function(settings)

    with get_session_factory()() as session:
        summary = ingest_manifest(
            session,
            embedding_model=settings.openai_embedding_model,
            embed=embed,
        )

    print(
        "Ingestion complete: "
        f"{summary.ingested_documents} documents ingested, "
        f"{summary.skipped_documents} unchanged documents skipped, "
        f"{summary.ingested_chunks} chunks stored."
    )


if __name__ == "__main__":
    main()
