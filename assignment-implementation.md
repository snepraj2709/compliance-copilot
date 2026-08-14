# Implementation scope

## Source and boundary

This file defines the implementation scope for the [AI Product Engineer build](Build%20Assignment_AI%20Engineering%2BPM%20Role.pdf).

Build a small Compliance Copilot that runs end to end from a clean checkout. A user asks a plain-English question about a small policy corpus and receives an answer grounded in those documents, with the supporting document and section shown.

## Required outcome

The submission is complete when it provides:

1. A simple Next.js chat or query screen.
2. A Python FastAPI backend.
3. PostgreSQL storage for documents, chunks, embeddings, and query history.
4. Ingestion for a selected set of 4 to 6 policy PDFs from `policy_corpus/`.
5. Retrieval over embedded document chunks.
6. A structured answer containing an answer, citations, confidence, and abstention state.
7. Refusal when the retrieved documents do not support an answer.
8. A runnable evaluation script with 6 to 10 test questions.
9. Exact setup instructions and an honest one-page write-up in the README.

Do not start optional work until every item above works from the browser through the database and back.

## Fixed technical choices

Use the smallest stack already approved for this repository:

| Layer | Choice |
| --- | --- |
| Frontend | Next.js, React, TypeScript |
| API | Python, FastAPI, Pydantic, SQLAlchemy |
| Database | PostgreSQL with pgvector |
| PDF parsing and chunking | Docling `DocumentConverter` and `HybridChunker`, with no OCR or managed-parser fallback |
| Embeddings | Configured OpenAI embedding model at 1,024 dimensions |
| Answer model | `gpt-5.6-luna` through the configured synthesis-model variable |
| Local runtime | Docker Compose |
| Evaluation | A small deterministic Python script |

Use one answer-model call per question. Do not add a routing model, verification model, agent loop, model-based evaluator, or cross-encoder reranker.

## Project structure

Keep the code small and organised :

```text
backend/
  app/
    common/       # settings and database connection
    ingestion/    # Docling conversion, HybridChunker, and embedding
    retrieval/    # pgvector query
    answering/    # prompt, structured output, and abstention
    api/           # FastAPI route
  tests/
frontend/
  app/             # one query screen
evals/
  cases.json
  run.py
policy_corpus/
  assignment-files.txt
compose.yaml
.env.example
README.md
```

Create shared code only when more than one module uses it. Do not introduce abstractions for hypothetical future features.

## Corpus scope

Select 4 to 6 representative PDFs from `policy_corpus/` and list their relative paths in `policy_corpus/assignment-files.txt`. Use that manifest as the ingestion input and repeat the same list in the README. Keep the selected set fixed so ingestion and evaluation are reproducible.

The selected set should contain enough variety to test:

- a direct policy question;
- a question whose answer appears in a named section;
- similar language across documents; and
- questions that the documents cannot answer.

Do not implement uploads, corpus management, document deletion, historical versions, authority resolution, or OCR fallbacks. The repository files are the source corpus for this v0 phase.

## Minimal database design

Use three tables.

### `documents`

Store one record per selected PDF:

- `id`;
- `filename`;
- `title`;
- `content_hash`;
- `raw_text`; and
- `created_at`.

Make `content_hash` unique so restarting the stack does not duplicate an unchanged document.

### `chunks`

Store:

- `id`;
- `document_id`;
- `section`;
- `page_number`;
- `content`;
- `chunk_order`; and
- `embedding vector(1024)`.

Each chunk must retain enough metadata to produce a citation without asking the model to invent document details.

### `queries`

Store:

- `id`;
- `question`;
- `response_json`;
- `created_at`.

The v0 build requires some query history. Do not add users, sessions, reviews, retrieval traces, claim tables, or analytics tables.

## Environment configuration

Keep secrets in `.env`, which must remain ignored by Git. Keep only names and safe examples in `.env.example`.

The backend needs:

```dotenv
OPENAI_API_KEY=
OPENAI_SYNTHESIS_MODEL=gpt-5.6-luna
OPENAI_EMBEDDING_MODEL=text-embedding-3-large
OPENAI_EMBEDDING_DIMENSIONS=1024
DATABASE_URL=
```

Validate required settings when the backend starts. Never print keys or full database credentials.

## Implementation instructions

### 1. Build the runnable foundation

1. Create the FastAPI service, Next.js application, and PostgreSQL service.
2. Enable the `vector` extension in the first migration.
3. Add a backend health endpoint.
4. Add Dockerfiles and `compose.yaml`.
5. Make `docker compose up --build` start the database, run migrations and ingestion, then start the API and frontend.
6. Use a named PostgreSQL volume so a restart does not lose ingested data.

Do not add deployment configuration during this step.

### 2. Ingest the selected PDFs

Use Docling for both PDF conversion and structure-aware chunking. Add `docling`, `tiktoken`, and `docling-core[chunking-openai]` to the backend dependencies, and pin them in the dependency lock file. Do not export to Markdown and then re-read it because that discards the page provenance needed for citations.

Create one `DocumentConverter` and one `HybridChunker` per ingestion run, not once per page or chunk. Configure the chunker with Docling's `OpenAITokenizer`, the tokenizer for `OPENAI_EMBEDDING_MODEL`, a target of about 500 tokens, and `merge_peers=True`. This keeps chunks within the embedding budget while retaining Docling's heading and document-item metadata.

The minimal flow is:

```python
import tiktoken
from docling.chunking import HybridChunker
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.transforms.chunker.tokenizer.openai import OpenAITokenizer

tokenizer = OpenAITokenizer(
    tokenizer=tiktoken.encoding_for_model(settings.openai_embedding_model),
    max_tokens=500,
)
converter = DocumentConverter(
    allowed_formats=[InputFormat.PDF],
    format_options={
        InputFormat.PDF: PdfFormatOption(
            pipeline_options=PdfPipelineOptions(
                do_ocr=False,
                do_table_structure=True,
            )
        )
    },
)
chunker = HybridChunker(tokenizer=tokenizer, merge_peers=True)

docling_document = converter.convert(source=pdf_path).document
chunks = list(chunker.chunk(dl_doc=docling_document))
```

For each selected PDF:

1. Read only the files in `assignment-files.txt`, in a stable filename order.
2. Calculate a SHA-256 hash before conversion.
3. Skip the file when its hash already exists in `documents`.
4. Convert the original PDF directly with `DocumentConverter`. Export the converted document to plain text only for `documents.raw_text`; keep the in-memory `DoclingDocument` for chunking.
5. Pass that `DoclingDocument` directly to `HybridChunker`. Do not add separate regex, character, or recursive chunking on top of Docling.
6. For every emitted chunk, store `chunk.text` as `content`, the deepest available value from `chunk.meta.headings` as `section`, the first page found in the chunk's document-item provenance as `page_number`, and the loop index as `chunk_order`.
7. Use `chunker.contextualize(chunk)` as the embedding input so the vector includes the heading context. Keep the original `chunk.text` as the quote shown to users.
8. Create one 1,024-dimensional embedding for every non-empty chunk.
9. Insert the document and all its chunks in one transaction.
10. Stop with a clear error when conversion produces no usable text or no chunks. Record an unfixable parsing limitation in the README rather than adding another parser inside the time box.

When a chunk spans more than one page, use the lowest page number as the displayed citation page. If Docling returns no heading, use a stable fallback such as `Document start`; if it returns no PDF page provenance, fail ingestion for that file so citations are not silently fabricated.

Do not add page-quality scoring, OCR, fallback parsers, retry ledgers, publication states, or document version history.

### 3. Implement retrieval

1. Embed the user's question with the same embedding model and dimensions used during ingestion.
2. Search `chunks` with exact cosine distance through pgvector.
3. Return the five nearest chunks.
4. Include each chunk's stable ID, document title, section, page, and text in the evidence passed to the answer model.
5. Keep a configurable minimum relevance threshold.
6. Treat a result set with no chunk above that threshold as insufficient evidence.

Do not add reciprocal rank fusion, a second retrieval system, query rewriting, reranking, or an approximate vector index.

### 4. Generate a structured answer

Send the original question and retrieved evidence to `gpt-5.6-luna` in one structured-output request.

Require this internal model result:

```json
{
  "answer": "string",
  "cited_chunk_ids": ["chunk-id"],
  "confidence": "high | medium | low",
  "insufficient_evidence": false
}
```

The prompt must tell the model to:

- use only the supplied evidence;
- cite only supplied chunk IDs;
- give a concise answer;
- set `insufficient_evidence` when the evidence does not answer the question; and
- avoid filling gaps with general knowledge.

After the model responds:

1. Validate the result with Pydantic.
2. Confirm that every cited chunk ID came from the retrieved evidence.
3. Build citation details from database metadata rather than model-written source fields.
4. Abstain if the model reports insufficient evidence, returns no citation for a factual answer, or cites an unknown chunk ID.
5. Save the final response in `queries`.

This validation is intentionally narrow. Do not add a second LLM verification call.

### 5. Expose one question endpoint

Implement:

```http
POST /api/questions
Content-Type: application/json
```

Request:

```json
{
  "question": "What is the incident reporting deadline?"
}
```

Response:

```json
{
  "answer": "Incidents must be reported within ...",
  "citations": [
    {
      "document": "Policy title",
      "section": "4.2 Incident reporting",
      "page": 3,
      "quote": "Exact supporting text"
    }
  ],
  "confidence": "high",
  "abstained": false,
  "abstain_reason": null
}
```

For unsupported questions, return the same schema:

```json
{
  "answer": "I could not find enough evidence in the provided documents to answer this question.",
  "citations": [],
  "confidence": "low",
  "abstained": true,
  "abstain_reason": "INSUFFICIENT_EVIDENCE"
}
```

Reject an empty question with a normal validation error. Return infrastructure and provider failures as errors, not as evidence-based abstentions.

Do not add sessions, answer history endpoints, streaming, Server-Sent Events, idempotency keys, or upload routes.

### 6. Build the frontend

Create one screen with:

- a question input;
- a submit button;
- a loading state;
- the returned answer;
- confidence;
- citations showing document, section, page, and supporting quote; and
- a clear abstention message.

Keep the visual design readable but basic. It does not require authentication, saved conversations, a polished component system, streaming output, or a review screen.

### 7. Add the evaluation

Create 8 fixed cases in `evals/cases.json`:

- 5 answerable questions; and
- 3 questions that the selected documents cannot answer.

For each answerable case, record the expected document and section. For each unanswerable case, record `answerable: false`.

`evals/run.py` must run the cases through the real retrieval and answer path and report:

1. Retrieval hit rate: the expected document and section appeared in the top five chunks.
2. Citation accuracy: the answer cited a retrieved source and included the expected source.
3. Refusal accuracy: unanswerable cases returned `abstained: true`.
4. Answer success rate: answerable cases returned a non-empty, cited answer.

Print per-case results and totals. Keep the evaluation deterministic apart from the configured answer-model call. Do not add Ragas, an LLM judge, threshold calibration, a large gold set, or CI release gates.

### 8. Add focused checks

Add only the tests needed to protect the core behavior:

- one representative PDF converted and chunked by Docling produces ordered, non-empty chunks with stored section and page metadata;
- unchanged ingestion does not duplicate documents or chunks;
- retrieval returns stored chunk metadata;
- an unknown citation ID causes abstention;
- insufficient retrieval causes abstention;
- the question endpoint returns the documented schema; and
- one end-to-end smoke test works with mocked OpenAI calls.

Full test coverage is outside the scope.

### 9. Finish the deployment

The README must give these exact clean-checkout steps:

1. Run `cp .env.example .env`.
2. Add the required local credentials to `.env`.
3. Run `docker compose up --build`.

Also document:

- the 4 to 6 selected source documents;
- what was built;
- what was left out and why;
- chunking and retrieval choices;
- the model choice and expected cost;
- how structured output and citations are enforced;
- how unsupported questions are refused;
- evaluation commands and current results;
- assumptions and known limitations;
- what would change for production;
- how retrieval, citation, and refusal quality would be monitored; and
- which AI coding tools were used, where they helped, and where they got in the way.

Run the documented setup from a fresh checkout or an equivalent clean temporary worktree before marking it ready for deployment.

## Acceptance checklist

The core is ready only when all of these are true:

- [ ] `docker compose up --build` starts the database, backend, and frontend.
- [ ] Docling converts every selected PDF and produces ordered chunks with section and page metadata.
- [ ] The selected PDFs are stored as document records and searchable chunks in PostgreSQL.
- [ ] A browser question reaches FastAPI and returns a visible answer.
- [ ] Every supported answer displays at least one stored document and section citation.
- [ ] A question outside the corpus produces a clear abstention without unsupported answer text.
- [ ] The response always matches the documented schema.
- [ ] Query history is stored in PostgreSQL.
- [ ] The 8-case evaluation script runs and reports all four metrics.
- [ ] `.env` and credentials are absent from Git.
- [ ] The README works from a clean checkout and states limitations honestly.

## Explicitly out of scope

Do not implement these in this v0 build phase:

- authentication or user accounts;
- uploads or corpus administration;
- OCR or managed parser fallbacks;
- document versioning or policy authority resolution;
- multi-entity scope resolution;
- hybrid retrieval, reciprocal rank fusion, or reranking;
- approximate vector indexes;
- a separate verification-model call;
- agent or repair loops;
- sessions, streaming, or idempotency handling;
- review and approval workflows;
- prompt, token, cost, and latency analytics;
- production deployment;
- a polished UI;
- full test coverage; or
- any optional extra before the core submission is complete.

Function calling, review workflows, deployment, and detailed operational logging remain future work. Mention them in the README only where they explain what would change in production.
