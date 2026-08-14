from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import tiktoken
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.transforms.chunker import DocChunk, HybridChunker
from docling_core.transforms.chunker.tokenizer.openai import OpenAITokenizer
from docling_core.types.doc import DocItemLabel, DoclingDocument
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.embeddings import EmbeddingFunction
from app.common.models import Chunk, Document


CORPUS_DIRECTORY = Path(__file__).resolve().parents[3] / "policy_corpus"
MANIFEST_FILENAME = "assignment-files.txt"
DEFAULT_SECTION = "Document start"


@dataclass(frozen=True)
class PreparedChunk:
    content: str
    contextualized_content: str
    section: str
    page_number: int
    chunk_order: int


@dataclass(frozen=True)
class PreparedDocument:
    filename: str
    title: str
    content_hash: str
    raw_text: str
    chunks: list[PreparedChunk]


@dataclass(frozen=True)
class IngestionSummary:
    ingested_documents: int
    skipped_documents: int
    ingested_chunks: int


def load_manifest(corpus_directory: Path = CORPUS_DIRECTORY) -> list[Path]:
    manifest_path = corpus_directory / MANIFEST_FILENAME
    filenames = sorted(
        line.strip()
        for line in manifest_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )
    if not filenames:
        raise ValueError(f"{manifest_path}: manifest contains no PDF files")

    pdf_paths = [corpus_directory / filename for filename in filenames]
    for pdf_path in pdf_paths:
        if pdf_path.suffix.lower() != ".pdf":
            raise ValueError(f"{pdf_path.name}: manifest entry is not a PDF")
        if not pdf_path.is_file():
            raise FileNotFoundError(f"{pdf_path}: manifest PDF does not exist")
    return pdf_paths


def build_docling_pipeline(
    embedding_model: str,
) -> tuple[DocumentConverter, HybridChunker]:
    pipeline_options = PdfPipelineOptions(
        do_ocr=False,
        do_table_structure=True,
    )
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
        },
    )
    tokenizer = OpenAITokenizer(
        tokenizer=tiktoken.encoding_for_model(embedding_model),
        max_tokens=500,
    )
    chunker = HybridChunker(tokenizer=tokenizer, merge_peers=True)
    return converter, chunker


def _document_title(document: DoclingDocument, pdf_path: Path) -> str:
    for item in document.texts:
        if item.label == DocItemLabel.TITLE and item.text.strip():
            return item.text.strip()
    return pdf_path.stem


def _chunk_page_number(chunk: DocChunk, pdf_path: Path, chunk_order: int) -> int:
    page_numbers = [
        provenance.page_no
        for item in chunk.meta.doc_items
        for provenance in item.prov
        if provenance.page_no is not None
    ]
    if not page_numbers:
        raise ValueError(
            f"{pdf_path.name}: chunk {chunk_order} has no page provenance"
        )
    return min(page_numbers)


def prepare_pdf(
    pdf_path: Path,
    content_hash: str,
    converter: DocumentConverter,
    chunker: HybridChunker,
) -> PreparedDocument:
    document = converter.convert(pdf_path).document
    raw_text = document.export_to_text().strip()
    if not raw_text:
        raise ValueError(f"{pdf_path.name}: Docling extracted no text")

    prepared_chunks: list[PreparedChunk] = []
    for chunk in chunker.chunk(document):
        content = chunk.text.strip()
        if not content:
            continue
        headings = [
            heading.strip()
            for heading in chunk.meta.headings or []
            if heading.strip()
        ]
        prepared_chunks.append(
            PreparedChunk(
                content=content,
                contextualized_content=chunker.contextualize(chunk).strip(),
                section=headings[-1] if headings else DEFAULT_SECTION,
                page_number=_chunk_page_number(chunk, pdf_path, len(prepared_chunks)),
                chunk_order=len(prepared_chunks),
            )
        )

    if not prepared_chunks:
        raise ValueError(f"{pdf_path.name}: Docling produced no usable chunks")

    return PreparedDocument(
        filename=pdf_path.name,
        title=_document_title(document, pdf_path),
        content_hash=content_hash,
        raw_text=raw_text,
        chunks=prepared_chunks,
    )


def ingest_pdf(
    session: Session,
    pdf_path: Path,
    converter: DocumentConverter,
    chunker: HybridChunker,
    embed: EmbeddingFunction,
) -> tuple[bool, int]:
    content_hash = sha256(pdf_path.read_bytes()).hexdigest()
    existing_document_id = session.scalar(
        select(Document.id).where(Document.content_hash == content_hash)
    )
    if existing_document_id is not None:
        return False, 0

    try:
        prepared = prepare_pdf(pdf_path, content_hash, converter, chunker)
        document = Document(
            filename=prepared.filename,
            title=prepared.title,
            content_hash=prepared.content_hash,
            raw_text=prepared.raw_text,
            chunks=[
                Chunk(
                    section=chunk.section,
                    page_number=chunk.page_number,
                    content=chunk.content,
                    chunk_order=chunk.chunk_order,
                    embedding=embed(chunk.contextualized_content),
                )
                for chunk in prepared.chunks
            ],
        )
        session.add(document)
        session.commit()
    except Exception:
        session.rollback()
        raise

    return True, len(prepared.chunks)


def ingest_manifest(
    session: Session,
    embedding_model: str,
    embed: EmbeddingFunction,
    corpus_directory: Path = CORPUS_DIRECTORY,
) -> IngestionSummary:
    converter, chunker = build_docling_pipeline(embedding_model)
    ingested_documents = 0
    skipped_documents = 0
    ingested_chunks = 0

    for pdf_path in load_manifest(corpus_directory):
        was_ingested, chunk_count = ingest_pdf(
            session,
            pdf_path,
            converter,
            chunker,
            embed,
        )
        if was_ingested:
            ingested_documents += 1
            ingested_chunks += chunk_count
        else:
            skipped_documents += 1

    return IngestionSummary(
        ingested_documents=ingested_documents,
        skipped_documents=skipped_documents,
        ingested_chunks=ingested_chunks,
    )
