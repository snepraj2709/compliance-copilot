# Approach

Use Open-core evidence-first hybrid RAG as it has the best balance of accuracy, control, cost, and future scale , the only drawback is it Requires thoughtful ingestion and evaluation.

An evidence-first, version-aware hybrid RAG system built around:

1. Docling for local PDF parsing, OCR, layout, and tables.
2. PostgreSQL with full-text search, JSONB, and pgvector.
3. Object storage for immutable original PDFs.
4. FastAPI, Pydantic, SQLAlchemy, and background ingestion workers.
5. GPT-5.6 Luna for routing/query understanding and GPT-5.6 Terra for final synthesis.
6. Deterministic citation, table, authority, and version validation before returning an answer.
7. Managed document parsing only as a fallback for pages that fail local extraction.

It follows this step by step -

PDF upload
   ↓
Immutable PDF + document/version metadata
   ↓
Docling parsing ── low-quality pages → managed parser fallback
   ↓
Source spans + sections + structured tables
   ↓
PostgreSQL: metadata + text search + pgvector + table rows
   ↓
Metadata filters → keyword/vector retrieval → reranking
   ↓
Evidence package → LLM answer → claim/citation verification
   ↓
Answer or explicit abstention


# Tech Stack -

| Layer          | Choice                                                       |
| -------------- | ------------------------------------------------------------ |
| Frontend       | Next.js, React, TypeScript                                   |
| API            | Python, FastAPI, Pydantic                                    |
| Persistence    | PostgreSQL, JSONB, pgvector                                  |
| Original files | S3-compatible object storage                                 |
| Parsing        | Docling; conditional OCR; managed fallback                   |
| Jobs           | Redis with Dramatiq initially; managed queue later        |
| Retrieval      | PostgreSQL FTS + dense vectors + reciprocal-rank fusion      |
| Reranking      | Local cross-encoder; optionally Cohere/Jina after evaluation |
| LLM            | GPT-5.6 Luna router; GPT-5.6 Terra answerer                  |
| Evaluation     | Pytest, custom gold-set scorer, Ragas                        |
| Observability  | OpenTelemetry plus Langfuse or equivalent                    |
| Deployment     | Containers on Railway/Render/Fargate/Cloud Run initially     |


At 85 pages, use exact vector retrieval rather than approximate search. pgvector documents that exact nearest-neighbour search provides perfect recall; HNSW can be introduced later when latency demands it, accepting its speed/recall tradeoff. It also supports combining vector retrieval with PostgreSQL full-text search.

PostgreSQL can hold document versions, review decisions, sessions, tables, citations, evaluation cases, and embeddings. That avoids operating separate metadata, vector, review, and logging databases.

Docling runs locally and preserves document structure, tables, OCR results, and reading order instead of flattening everything into plain text.

Managed parsing is paid only for pages where extraction validation fails.

It supports migration to OpenSearch or Qdrant without changing the authoritative data model.


# Data Design
Do not store only chunks and embeddings. Use this provenance chain: 
Answer → Claim → Source span/table cells → Document version → Original PDF

### Every document version should include:
Document family and identifier.
Version number and status.
Legal entity and jurisdiction.
Document type and authority level.
Published date.
Effective-from and effective-to dates.
Supersedes/superseded-by relationships.
Content hash.
Parser, chunker, schema, and embedding versions.

Use both:
Valid time: when a policy requirement applied.
Transaction time: when the system ingested or learned it.

Default retrieval should select the active authoritative version as of the requested date. A comparison question should explicitly retrieve both versions. Superseded documents remain searchable for audit questions but must never silently support a current-policy answer.

### Tables
Tables require a separate retrieval path
Do not turn every table into ordinary prose.

Store:

1. The original table structure: rows, columns, merged headers, footnotes, page and bounding box.
2. Normalized typed values: dates, durations, amounts, percentages, units.
3. Row-level text representations for semantic retrieval.
4. Cell-level source references for citations.

For numeric or calendar questions:
1. Retrieve the relevant table.
2. Execute constrained, deterministic filtering or aggregation.
3. Give the resulting rows and cell citations to the LLM.
4. Let LLM explain the result, not calculate it from flattened text.

This prevents mistakes such as confusing “seven years” with “seven months” or applying a retention period belonging to another entity.

# LLM Model
GPT-5.6 Luna: query classification, entity/date extraction, query rewriting, and routine low-risk answers.
GPT-5.6 Terra: final evidence synthesis and escalated questions.
GPT-5.6 Sol: evaluation or rare difficult cases—not the default.
text-embedding-3-large: initial quality baseline; retain it only if it measurably beats the small model.
A local cross-encoder reranker before generation.

Note - Before locking the vendor, run the same gold set against GPT-5.6 Terra, Claude Sonnet 5, and Gemini 3.5 Flash. Select by grounded claim accuracy, citation accuracy, abstention, latency, and total cost—not general model benchmarks.

# Answer and confidence contract

The returned structure should contain:
answer
claims[], each with citation IDs
citations[]: document ID, version, entity, clause, page, bounding box, exact source span
as_of_date
authority_resolution
confidence_band
confidence_components
abstained
abstain_reason
retrieval_trace_id
model, prompt, parser, and index versions

Do not use the LLM’s self-reported confidence. Derive confidence from:
1. Correct entity/version/authority resolution.
2. Retrieval coverage.
3. Percentage of claims supported by citations.
4. Citation entailment.
5. Table/numeric validation.
6. Conflict detection.
7. Parser confidence.

If it cannot pass those gates, abstain with a precise reason such as NO_EVIDENCE, AMBIGUOUS_ENTITY, UNRESOLVED_CONFLICT, SUPERSEDED_ONLY, or EXTRACTION_UNRELIABLE.

# Evaluation strategy
Build a 100–200-question gold set covering:
Direct single-clause answers.
Tables and numeric comparisons.
Current versus superseded policies.
Entity-specific near-duplicates.
Summary versus governing policy.
Conflicting documents and precedence.
As-of-date questions.
Multi-document questions.
Unanswerable and adversarial questions.

### Primary metrics:
Retrieval Recall@k, MRR, and version/entity filter accuracy.
Table cell and clause extraction accuracy.
Claim-level factual precision and recall.
Citation precision, citation recall, and source-span correctness.
Answerable-question success rate.
False-answer rate on unanswerable questions.
Abstention precision and recall.
Latency and cost percentiles.

Use Ragas[https://docs.ragas.io/en/stable/tutorials/rag/] for evaluation, it provides context precision, context recall, and faithfulness, but custom ID-based citation and version/entity tests should be the release gates for this product.