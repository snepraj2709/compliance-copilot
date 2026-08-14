# Technical architecture

## Purpose

Build a compliance copilot that answers questions from the fixed PDF corpus in `policy_corpus/`. Every factual claim must be traceable to an exact source. If no scope has enough validated evidence, the system must abstain.

This document is the implementation contract for the V1 and V2 features in `project-plan.md`. Do not add capabilities outside this scope.

## Product scope

### V1

1. Start the complete local system with one Docker command that runs incremental corpus ingestion before serving requests.
2. Provide a chat interface backed by one question API.
3. Return a structured answer with per-scope claims, citations, confidence, and provenance.
4. Abstain for any scope whose claims cannot be fully supported.
5. Evaluate retrieval, citation accuracy, answer success, and abstention behavior against a frozen test set.

### V2

1. Add a review section for approved and rejected answers, with approve and reject actions. Preserve the answer, question, and session ID for review.
2. Log prompts, response latency, token usage, and estimated cost per query for error analysis and optimization.

Anything else is out of scope for this architecture.

## Technology choices

| Layer | V1 choice |
| --- | --- |
| Frontend | Next.js, React, TypeScript |
| API | Python, FastAPI, Pydantic, SQLAlchemy |
| Database | PostgreSQL with JSONB, full-text search, and pgvector |
| Corpus files | Fixed PDFs in `policy_corpus/`; PostgreSQL stores each relative path and SHA-256 hash |
| Parsing | Docling, conditional OCR, then a configured managed-parser fallback |
| Embeddings | OpenAI `text-embedding-3-large` as the configured V1 default, requested at 1,024 dimensions |
| Retrieval | Metadata filters, PostgreSQL full-text search, exact pgvector search, and reciprocal rank fusion |
| Reranking | `sentence-transformers` with pinned `BAAI/bge-reranker-v2-m3` |
| LLM access | OpenAI API with separate environment-configured models for routing, synthesis, and verification |
| Evaluation | Pytest, custom metrics, a versioned gold set, and offline Ragas |
| Local runtime | Docker Compose for the frontend, API, and pgvector PostgreSQL |
| Deployment | Railway by default; Vercel may host the frontend separately |

Store embeddings as `vector(1024)`. V1 uses exact vector search; it does not require a separate vector database or an approximate index.

### Model configuration

Use one validated settings object to load OpenAI configuration from `.env`:

```dotenv
OPENAI_API_KEY=
OPENAI_ROUTING_MODEL=
OPENAI_SYNTHESIS_MODEL=
OPENAI_VERIFICATION_MODEL=
OPENAI_EMBEDDING_MODEL=text-embedding-3-large
OPENAI_EMBEDDING_DIMENSIONS=1024
```

The three LLM roles may use the same model or different OpenAI models. Application code and prompts must refer to roles rather than hard-coded model IDs. Keep OpenAI access behind shared embedding and structured-generation interfaces.

Keep `.env` local and ignored by Git. Put only variable names and safe defaults in `.env.example`. Validate the variables needed by each process at startup, and never log the API key.

Record the resolved model IDs on ingestion runs, answers, verification results, and evaluation runs. Routing, synthesis, and verification models can change without re-ingesting the corpus. A change to the embedding model or dimensions requires new embeddings; the V1 database column remains `vector(1024)`.

### Local and production runtime

Use Docker for a repeatable local setup. `compose.yaml` must start three services:

- `db`: PostgreSQL with pgvector;
- `api`: the FastAPI application; and
- `web`: the Next.js application.

Mount `./policy_corpus` read-only at `/app/policy_corpus` in the local API container. Keep the corpus in the API image for production deployments, where the local bind mount is unavailable. V1 and V2 do not use S3, MinIO, or another object-storage service.

The complete local stack starts with one command:

```bash
docker compose up --build
```

Compose must enforce this startup sequence:

1. Start `db` and wait for its health check.
2. Run database migrations in the `api` entrypoint.
3. Run `make ingest-corpus` in the same entrypoint.
4. Start FastAPI only when ingestion finishes without a `FAILED` document.
5. Mark `api` healthy, then start `web`.

`READY_WITH_WARNINGS` permits API startup; `FAILED` stops the API and leaves the frontend unavailable. A first run, changed PDF, or new PDF may make startup slow because parsing and embedding must finish first. When every file hash is already published, ingestion skips parsing, database writes, and OpenAI calls, so startup is much faster. Give PostgreSQL a named volume so its records and vectors survive normal restarts.

Deploy V1 after the frozen evaluation gate passes. The default production layout is one Railway project with separate API, frontend, and pgvector PostgreSQL services. Railway maps the deployable containers to separate services rather than running Compose as one production unit.

Both web services must listen on Railway's `PORT`, expose a health check, and use public domains. The API connects to PostgreSQL through Railway's private service reference. Its container entrypoint must run migrations and the same incremental ingestion command before starting FastAPI. Set a health-check timeout long enough for first-deploy corpus ingestion.

The optional split layout keeps the API and pgvector database on Railway and deploys only `frontend/` to Vercel. Set the frontend's public API URL to the Railway API domain and allow the Vercel production domain in the API's CORS configuration. OpenAI and database credentials remain on Railway and must never be exposed to the frontend.

## V1 system flow

```text
policy_corpus/*.pdf
  -> make ingest-corpus
  -> Docling -> page validation -> OCR -> managed parser
  -> source spans, structured tables, and 1,024-dimensional embeddings
  -> PostgreSQL, with provenance back to `policy_corpus/`

POST /api/v1/questions
  -> scope and active-version resolution
  -> lexical + vector retrieval
  -> RRF fusion -> cross-encoder reranking
  -> scope-specific evidence packages
  -> configured synthesis model
  -> deterministic validation
  -> one batched verification-model call
  -> validated cited answer or scope-level abstention
```

## 1. Corpus ingestion

Ingestion runs only through:

```bash
make ingest-corpus
```

The Docker API entrypoint invokes this command automatically after migrations and before FastAPI starts. Do not build an upload or ingestion HTTP endpoint.

The command must:

1. Scan PDFs under `policy_corpus/` in a stable order and calculate each file's SHA-256 hash before parsing.
2. Skip a hash that already has a `READY` or `READY_WITH_WARNINGS` document version. A no-change run must make no database changes and no OpenAI calls.
3. For a new hash, register its corpus-relative path, create or resolve its document version, and process every page.
4. Treat a changed file as a new document version while preserving the older version and its vectors.
5. Retry a `FAILED` hash as a new ingestion attempt against the same document version. Do not create a duplicate version.
6. Never delete stored data merely because a PDF was removed from the folder.
7. Report ingested, partially ingested, skipped, retried, and failed files. Exit non-zero only when a document finishes as `FAILED`.

### Page processing

Process and validate each page independently:

```text
Docling
  -> invalid page: OCR
  -> still invalid: configured managed parser
  -> still invalid or fallback unavailable: failed page
```

Only validated pages may produce source spans, table records, embeddings, or searchable rows. Store the page number, failed stage, reason, and validation result for every failed page.

After processing, calculate `failed_page_count / total_page_count`:

| Failed pages | Document status | Publication rule |
| --- | --- | --- |
| `0%` | `READY` | Publish all validated pages |
| `> 0%` and `<= 50%` | `READY_WITH_WARNINGS` | Publish only validated pages and attach an incomplete-document warning to retrieval and answers |
| `> 50%` | `FAILED` | Publish none of the new chunks or vectors |

The threshold is strictly greater than 50%. For an 80-page PDF, 40 failed pages produce `READY_WITH_WARNINGS`; 41 produce `FAILED`. A partial or failed attempt must not alter a previously published version.

Record the source path, content hash, parser and OCR versions, chunker version, embedding model and dimensions, status, timestamps, and errors for every ingestion run.

### Structure and provenance

Chunk by document section and numbered clause, not by a fixed token window alone. Preserve headings, page number, character offsets, bounding box, exact text, and document-version metadata. Split oversized clauses into ordered child chunks without losing their clause identity.

Keep this provenance chain intact:

```text
Answer -> Claim -> Citation -> Source span or table cells
       -> Document version -> Original PDF
```

At minimum, persist documents, document versions, ingestion runs, source spans, tables and cells, embeddings, sessions, questions, answers, claims, citations, evaluation cases, and evaluation runs. V2 adds review and query-log records.

Each document version must carry its document identity, title, type, entity, jurisdiction, authority, version, effective dates, supersession link, corpus-relative path, content hash, pipeline versions, and ingestion status.

### Tables and numeric values

Preserve table rows, columns, merged headers, footnotes, typed values, units, pages, and cell locations. Also store row-level text for retrieval.

For table or numeric questions, retrieve the relevant table, perform filtering or arithmetic in Python or SQL, and send the result with cell citations to the answer model. The model may explain the result, but it must not calculate from flattened table text.

## 2. Scope resolution and retrieval

Resolve the applicable entity, jurisdiction, document type, version, and date before retrieval. If no date is supplied, use the current active version. A summary or guide may help retrieval but must not override a governing policy, standard, or procedure.

Missing entity, jurisdiction, date, or document details must not cause an abstention when several documents can answer. Return either:

- `SINGLE_SCOPE` for one applicable scope; or
- `MULTI_SCOPE` with a separate evidence package for every applicable entity or document scope.

Do not guess which scope the user meant. Preserve differences and conflicts between applicable documents. If authoritative sources conflict and their precedence cannot be resolved, mark that scope `UNRESOLVED_CONFLICT` and cite both sources.

### Hybrid retrieval

Apply the resolved entity, version, jurisdiction, date, and applicable access filters before searching.

1. Fetch the top 20 lexical candidates with PostgreSQL full-text search.
2. Fetch the top 20 dense candidates with exact pgvector search.
3. Merge them by `chunk_id` with equal-weight reciprocal rank fusion:

   ```text
   RRF(chunk) = 1 / (60 + lexical_rank) + 1 / (60 + vector_rank)
   ```

4. Start ranks at 1. A missing rank contributes zero.
5. Send the top 20 unique RRF results to the reranker.
6. Preserve lexical rank, vector rank, both RRF contributions, and the combined RRF score in the retrieval trace.

Keep the candidate counts, weights, and RRF constant configurable. Use these defaults in V1 and change them only when the frozen retrieval evaluation improves.

### Reranking and evidence packages

Load the pinned `BAAI/bge-reranker-v2-m3` cross-encoder once per service process. Score all 20 `(question, chunk)` pairs in one batch and retain at most the best eight complete evidence items. Never truncate a source in the middle of a claim.

Store the reranker score alongside the retrieval scores. It measures relevance, not factual correctness or confidence. Do not fine-tune the reranker in V1; replace it only if another pinned model performs better on the same frozen gold set.

Build a separate `EvidencePackage` for each resolved scope. It must contain the scope and authority decision, document versions, ranked complete evidence, source locations, retrieval scores, and extraction warnings. Answer generation must use only these packages and must not run untracked retrieval.

## 3. Answer generation

A successful answer uses two answer-stage LLM calls: one call to the configured synthesis model and one batched call to the configured verification model. Query routing may add one call to the configured routing model.

The synthesis model receives the original question and every applicable evidence package. It must return structured, atomic factual claims containing:

- `claim_id`;
- `scope_id`;
- claim text; and
- supporting citation IDs.

Treat every factual claim as material in V1. Each returned scope must be clearly labelled with its entity, document title, version, effective date, authority, answer, citations, confidence, and warnings. Show differences directly rather than merging separate requirements into one rule.

Give supported answers before asking an optional follow-up question. A missing detail must not block the initial multi-scope answer. Set overall `abstained` to `false` when at least one scope is supported; abstain completely only when no scope is supported.

The response schema must include:

```text
answer
scopes[]
claims[]
citations[]
as_of_date
authority_resolution
confidence_band
confidence_components
abstained
abstain_reason
session_id
answer_id
retrieval_trace_id
pipeline_versions
warnings[]
```

A citation must identify the document and version, entity, clause or table cells, page, bounding box, exact source span, and corpus-relative file path.

## 4. Verification, confidence, and abstention

Use Pydantic and Python for deterministic validation, followed by one batched call to the configured verification model. Do not put Ragas or another evaluation framework in the live answer path.

### Deterministic gates

Before calling the verification model, verify:

1. The response matches the versioned schema.
2. Every claim cites evidence in its own evidence package.
3. Every source location and quoted span matches stored data.
4. Entity, document version, authority, applicable access, and effective date are valid.
5. Numeric and table-derived values match the structured source.
6. No unresolved conflict changes the claim.

If a deterministic gate fails, skip semantic verification and abstain for that scope.

### Batched semantic verification

Send all remaining claims and their complete cited evidence in one call. The verification model may judge support only; it must not retrieve, rewrite, or add facts.

A claim is supported only when its deterministic checks pass and its entailment score meets the threshold calibrated on the frozen gold set. For each scope:

```text
material_claim_support = supported_material_claims / total_material_claims
citation_entailment = minimum entailment score among material claims
```

`material_claim_support` must equal `1.0`. Render only validated claims. If any material claim fails, abstain for that scope; do not add a repair or regeneration call in V1.

### Confidence

After all gates pass, assign `high`, `medium`, or `low` to:

- scope resolution;
- retrieval quality;
- citation entailment; and
- extraction quality.

The scope's confidence is the lowest of those four bands. Citation entailment uses the lowest supported material-claim score. Claim support, numeric and table validation, and unresolved conflicts remain pass/fail gates rather than weighted confidence inputs.

Store claims, citation links, verifier results, component bands, support ratio, and model and prompt versions. Keep thresholds in versioned configuration and calibrate them on the frozen gold set. Raw model and reranker scores are not probabilities.

Use explicit abstention reasons such as `NO_EVIDENCE`, `UNRESOLVED_CONFLICT`, `EXTRACTION_UNRELIABLE`, and `CITATION_VALIDATION_FAILED`. Omitted entity or date details alone are not abstention reasons.

## 5. Minimal V1 API and streaming

V1 exposes one product endpoint:

| Endpoint | Responsibility |
| --- | --- |
| `POST /api/v1/questions` | Create or continue a session, retrieve evidence, generate and verify claims, and return the result |

The request accepts `question`, optional `session_id`, optional `entity`, and optional `as_of_date`. Create and return a session ID when one is not supplied. Require an `Idempotency-Key` header and store the final result against it.

Use content negotiation on the same endpoint:

- `Accept: application/json` returns the complete validated response.
- `Accept: text/event-stream` returns Server-Sent Events through FastAPI. The browser client must use `fetch()` because `EventSource` cannot send a POST request.

The SSE stream may emit `metadata`, `status`, `answer_delta`, `complete`, and `error`. Status events may describe retrieval, synthesis, and verification progress. Do not emit `answer_delta` until deterministic and configured-model verification have passed. Send heartbeat comments while processing.

The `complete` event must contain the full response schema. Abstention is a valid `complete` event; reserve `error` for infrastructure or provider failures. A retry with a completed idempotency key must replay the stored response without repeating retrieval or LLM calls.

Do not add separate upload, ingestion-status, document-version, session, answer-history, or evaluation endpoints in V1. Ingestion and evaluation remain command or CI workflows.

## 6. Evaluation and V1 release gate

Create a versioned, frozen gold set of 20 to 50 questions covering direct clauses, tables and calculations, current and superseded versions, similar entity-specific documents, conflicts, multi-document answers, and unanswerable questions.

Run evaluation offline with Pytest, custom ID-based checks, and Ragas where useful. Measure:

- Retrieval Recall@k, MRR, and entity/version filter accuracy;
- citation precision, recall, entailment, and source-location accuracy;
- answerable-question success rate;
- unsupported-claim rate;
- abstention precision and recall; and
- table and numeric accuracy.

Ragas may measure offline context precision, context recall, and faithfulness. It must not calculate runtime confidence or run on the live request path.

The initial V1 release gates are:

- 100% valid citation IDs;
- 100% entity/version filter accuracy;
- no unsupported material claims in the frozen set;
- Retrieval Recall@10 of at least 95%; and
- abstention recall of at least 95%.

Store thresholds in versioned evaluation configuration. Test each candidate model by changing the relevant environment variable and running the same frozen set. Do not adopt a parser, chunker, embedding model, reranker, prompt, or LLM unless it performs better than the current baseline.

## V2 additions only

After V1 passes its release gate:

1. Add a review screen that lists approved and rejected answers and provides approve and reject actions. Save each decision with its answer, question, session ID, timestamp, and optional reviewer note.
2. Add per-query prompt logging, stage latency, token usage, estimated cost, and error details. Use these records to diagnose failures and optimize the pipeline.

Define V2 review endpoints only when implementing that screen. Do not add them to the V1 API.

## Implementation order

1. Add the Dockerfiles, Compose stack, configuration, and local health checks.
2. Create the PostgreSQL schema, pgvector migration, and provenance constraints.
3. Implement and test `make ingest-corpus`, including page fallbacks, idempotency, version preservation, and publication rules.
4. Implement scope resolution, hybrid retrieval, RRF, reranking, structured table lookup, and evidence packages.
5. Implement configurable synthesis, deterministic validation, batched model verification, confidence bands, and scope-level abstention.
6. Implement `POST /api/v1/questions`, its JSON and SSE modes, and the chat interface with citation lookup.
7. Build the frozen evaluation set, run the full pipeline, and enforce the V1 release gates.
8. Deploy the accepted V1 to Railway, or Railway with a separate Vercel frontend, and run production smoke tests.
9. Start the two V2 additions only after the V1 deployment passes.
