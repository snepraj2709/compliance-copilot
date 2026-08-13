# Technical architecture

## Goal

Build a version-aware compliance copilot that answers questions only from the supplied policy corpus. Every material claim must point to an exact source. If the evidence is missing, conflicting, outdated, or too weak, the system must abstain.

Use an open-core, evidence-first hybrid RAG architecture. It gives us control over document authority, retrieval, citations, evaluation, and cost without adding infrastructure that the current corpus does not need.

## Core rules

1. Treat the original PDF as the immutable source of record.
2. Keep document identity, legal entity, authority, version, and effective dates as first-class metadata.
3. Retrieve with metadata filters, full-text search, and vector search. Do not rely on embeddings alone.
4. Keep tables structured. Do not flatten them into prose and expect the LLM to calculate from them.
5. Build every answer from a bounded evidence package, then verify its claims and citations.
6. Derive confidence from measurable pipeline signals. Never use the LLM's self-reported confidence.
7. Prefer an explicit abstention over an unsupported or ambiguous answer.

## System flow

```text
PDF upload
  -> immutable file and document-version record
  -> Docling parse, with OCR only when needed
  -> extraction validation
       -> managed parser fallback for failed pages
  -> sections, source spans, clauses, and structured tables
  -> PostgreSQL full-text index, embeddings, metadata, and table rows
  -> metadata filtering and hybrid retrieval
  -> reranking and evidence-package construction
  -> LLM synthesis with structured output
  -> deterministic claim, citation, authority, version, and numeric checks
  -> grounded answer or explicit abstention
```

## Technology choices

| Layer | Choice |
| --- | --- |
| Frontend | Next.js, React, TypeScript |
| API | Python, FastAPI, Pydantic, SQLAlchemy |
| Database | PostgreSQL with JSONB, full-text search, and pgvector |
| Original files | S3-compatible object storage with versioning enabled |
| Parsing | Docling, conditional OCR, managed parser fallback |
| Background jobs | Redis and Dramatiq initially; move to a managed queue when needed |
| Retrieval | Metadata filters + PostgreSQL FTS + dense vectors + reciprocal rank fusion |
| Reranking | Local cross-encoder; evaluate a managed reranker only if it improves the gold set |
| LLM | GPT-5.6 Luna for routing; GPT-5.6 Terra for final synthesis |
| Embeddings | `text-embedding-3-large` as the quality baseline; keep it only if it beats the small model |
| Evaluation | Pytest, a versioned gold set, custom scorers, and Ragas |
| Observability | OpenTelemetry and Langfuse, or an equivalent trace store |
| Deployment | Containers on Railway |

For the current corpus, use exact vector search. Add HNSW only after measured query latency requires it and recall remains within the release threshold. Keep PostgreSQL as the system of record even if retrieval later moves to OpenSearch or Qdrant.

## Component responsibilities

### Ingestion service

- Store the original PDF before parsing it.
- Calculate a content hash and make ingestion idempotent.
- Extract document metadata, clauses, page locations, source spans, and tables.
- Record the parser, OCR, schema, chunker, and embedding versions.
- Validate page coverage, reading order, table structure, and required metadata.
- Send only failed or low-confidence pages to the managed parser fallback.
- Publish a new searchable index version atomically. Never expose a partially ingested document.

### Retrieval service

- Parse the question into entity, jurisdiction, document type, date, and version constraints.
- Resolve the applicable document set before semantic search.
- Run full-text and dense-vector retrieval in parallel, then combine the rankings with reciprocal rank fusion.
- Rerank a bounded candidate set and preserve the original retrieval scores.
- Retrieve neighboring clauses only when they are needed to preserve meaning.
- Return an evidence package, not a generated answer.

### Answer service

- Generate an answer only from the evidence package.
- Require every material claim to reference one or more citation IDs.
- Use structured output validated by Pydantic.
- Run deterministic checks after generation.
- Return an abstention if any required gate fails.

The main question-answering path should be a deterministic workflow, not an autonomous agent loop. Do not add LangGraph, a graph database, or GraphRAG in V1 unless evaluation proves that a simpler pipeline cannot answer a required question class.

## Data and provenance model

Preserve this chain for every answer:

```text
Answer -> Claim -> Source span or table cells -> Document version -> Original PDF
```

Each document version must record:

- document family and identifier;
- title, document type, and authority level;
- version number and status;
- legal entity and jurisdiction;
- published, effective-from, and effective-to dates;
- `supersedes` and `superseded_by` relationships;
- original file URI and content hash;
- parser, OCR, schema, chunker, and embedding versions;
- ingestion status and validation results.

Use bitemporal fields:

- `valid_time`: when the policy requirement applied;
- `transaction_time`: when the system learned or stored it.

Default retrieval must select the authoritative version that was active on the requested date. If no date is supplied, use the current active version. Superseded documents may support audit or comparison questions, but must never silently support a current-policy answer.

Encode authority and conflict rules as data and deterministic logic. Do not leave them only in the prompt. At minimum, distinguish governing policies, standards, procedures, entity-specific documents, summaries, and superseded material.

## Chunking and citations

- Chunk by document structure and numbered clause, not by a fixed token window alone.
- Keep clause headings and ancestor headings with each chunk.
- Split an oversized clause into ordered child chunks that retain the same clause identity.
- Store page number, bounding box, character offsets, and exact source text for every chunk.
- Never invent a clause or page reference after generation. Citation locations must come from stored source metadata.
- Return the smallest source span that fully supports the claim, with enough surrounding context for a reviewer to verify it.

## Tables

Tables use a separate structured retrieval path. Store:

1. The original structure, including rows, columns, merged headers, footnotes, page, and bounding box.
2. Normalized typed values such as dates, durations, amounts, percentages, and units.
3. Row-level text for lexical and semantic retrieval.
4. Cell-level source references for citations.

For numeric, retention, or calendar questions:

1. Retrieve the relevant table using document and metadata filters.
2. Run constrained filtering or aggregation in application code or SQL.
3. Pass only the resulting rows and cell citations to the LLM.
4. Let the LLM explain the result; do not let it calculate from flattened table text.

## Model policy

- Use GPT-5.6 Luna for query classification, entity and date extraction, query rewriting, and low-risk routing.
- Use GPT-5.6 Terra for final evidence synthesis and escalated questions.
- Reserve GPT-5.6 Sol for evaluation and rare cases where it produces a measured improvement.
- Use temperature `0` where supported and pin model snapshots in evaluated environments.
- Keep model IDs, prompts, reasoning settings, and thresholds in versioned configuration.
- Keep providers behind small interfaces so they can be replaced without changing the domain model.

Before locking the provider, run the same gold set against GPT-5.6 Terra, Claude Sonnet 5, and Gemini 3.5 Flash. Choose by grounded claim accuracy, citation accuracy, abstention quality, latency, and total cost. General model benchmarks are not a release criterion.

## Answer contract

Every response must follow a versioned schema with these fields:

```text
answer
claims[]                  # claim text and supporting citation IDs
citations[]               # document ID, version, entity, clause, page,
                          # bounding box, exact source span, file reference
as_of_date
authority_resolution
confidence_band
confidence_components
abstained
abstain_reason
retrieval_trace_id
pipeline_versions         # model, prompt, parser, chunker, schema, index
```

Derive confidence from:

- entity, version, date, and authority resolution;
- retrieval coverage and reranker scores;
- the percentage of claims supported by citations;
- citation entailment;
- table and numeric validation;
- unresolved conflicts;
- parser and extraction quality.

Do not treat confidence as a generic probability unless it has been calibrated on the gold set. A simple `high`, `medium`, or `low` band with visible components is safer for V1.

Use explicit abstention codes:

- `NO_EVIDENCE`
- `AMBIGUOUS_ENTITY`
- `AMBIGUOUS_DATE`
- `UNRESOLVED_CONFLICT`
- `SUPERSEDED_ONLY`
- `EXTRACTION_UNRELIABLE`
- `CITATION_VALIDATION_FAILED`

## Validation gates

Before returning an answer, verify that:

1. Each material claim has a valid citation.
2. Each citation exists in the retrieved evidence package.
3. The quoted span supports the claim.
4. The entity, version, authority, and effective date are applicable.
5. Numeric and table-derived values match the structured source.
6. No unresolved conflict changes the answer.

Failure of any required gate must produce an abstention, not a partially grounded answer.

## Evaluation and release criteria

Build a versioned gold set of 100 to 200 questions covering:

- direct clause answers;
- tables and numeric comparisons;
- current and superseded versions;
- entity-specific near-duplicates;
- summaries versus governing documents;
- conflicts and precedence rules;
- as-of-date and multi-document questions;
- unanswerable and adversarial questions.

Track these metrics:

- Retrieval Recall@k, MRR, and entity/version filter accuracy.
- Clause and table-cell extraction accuracy.
- Claim-level factual precision and recall.
- Citation precision, recall, entailment, and source-span accuracy.
- Answerable-question success rate.
- False-answer rate on unanswerable questions.
- Abstention precision and recall.
- End-to-end latency and cost percentiles.

Ragas may provide context precision, context recall, and faithfulness. Custom ID-based citation, authority, entity, date, and version tests remain the release gates.

Do not promote a parser, chunker, embedding model, reranker, prompt, or LLM without comparing it against the current baseline on the same frozen test set.

## Security and operations

- Encrypt files and database storage in transit and at rest.
- Apply tenant and document access filters before retrieval, not after generation.
- Use least-privilege service identities and keep secrets outside source control.
- Treat document text and user questions as sensitive. Do not log full content by default.
- Record trace IDs, timings, token usage, estimated cost, selected evidence IDs, pipeline versions, and validation outcomes.
- Keep original files, ingestion events, answers, citations, and review decisions auditable.

## Delivery boundaries

V1 includes ingestion, version-aware hybrid retrieval, structured table lookup, cited answers, abstention, evaluation, and basic observability.

V2 adds human review, approve/reject feedback, answer history, prompt and pipeline comparison, and operational dashboards.

Defer these until measurements justify them:

- HNSW or a dedicated vector database;
- OpenSearch or Qdrant;
- GraphRAG or a graph database;
- Kubernetes;
- fine-tuning;
- autonomous multi-agent workflows.
