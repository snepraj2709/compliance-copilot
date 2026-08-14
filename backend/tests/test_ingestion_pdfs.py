from hashlib import sha256
from pathlib import Path

from app.ingestion.service import build_docling_pipeline, load_manifest, prepare_pdf


def test_selected_pdfs_convert_to_ordered_provenance_chunks() -> None:
    corpus_directory = Path(__file__).resolve().parents[2] / "policy_corpus"
    converter, chunker = build_docling_pipeline("text-embedding-3-large")

    for pdf_path in load_manifest(corpus_directory):
        prepared = prepare_pdf(
            pdf_path,
            sha256(pdf_path.read_bytes()).hexdigest(),
            converter,
            chunker,
        )

        assert prepared.raw_text
        assert prepared.chunks
        assert [chunk.chunk_order for chunk in prepared.chunks] == list(
            range(len(prepared.chunks))
        )
        assert all(chunk.content for chunk in prepared.chunks)
        assert all(chunk.contextualized_content for chunk in prepared.chunks)
        assert all(chunk.section for chunk in prepared.chunks)
        assert all(chunk.page_number >= 1 for chunk in prepared.chunks)
