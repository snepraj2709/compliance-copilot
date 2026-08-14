# Implementation plan

## How to use this document

`technical-architecture.md` defines the product and architecture. This file defines the build order, the work inside each phase, and the evidence needed to finish it.

Implement the phases in order. Do not start a phase until the previous phase's exit gate passes. Keep each change inside the module that owns it, reuse shared schemas and interfaces, and do not add features or infrastructure that are outside V1 and V2.

## Delivery rules

1. V1 has one product API: `POST /api/v1/questions`.
2. PDF ingestion runs through `make ingest-corpus`. Docker invokes it automatically before the API starts; users do not run a separate ingestion command during normal startup.
3. Evaluation runs offline through a command or CI, not through an API.
4. Use exact pgvector search in V1. Do not add a separate vector database or approximate index.
5. Keep the request path deterministic. Do not add an agent loop, repair loop, background queue, or runtime Ragas call.
6. Put shared configuration, database access, schemas, enums, and provider interfaces in `common`. Keep feature logic in its own module.
7. Mock paid provider calls in unit and integration tests. Run paid evaluations only when explicitly authorized.
8. Preserve existing document versions, evidence, answers, and evaluation results. Never delete them as a side effect of a routine command.
9. A successful answer uses one synthesis call and one batched verification call. Routing may add one call. Do not add more answer-stage calls in V1.
10. Docker Compose is the standard local runtime. One `docker compose up --build` command must prepare the database, ingest new or changed PDFs, start the API, and start the frontend. Keep native host commands available for focused development and tests.
11. Deploy the evaluated V1 before starting V2. Use one Railway project by default, with Vercel allowed only as a separate frontend host.
12. Keep PDFs in `policy_corpus/`. V1 and V2 do not use S3, MinIO, or another object-storage service.

## Suggested project structure

Use this as the default layout. Adjust framework boilerplate only when the chosen project generator requires it.

```text
backend/
  Dockerfile
  app/
    common/          # settings, shared schemas, database, enums, provider interfaces
    data/            # ORM records, migrations, repositories
    ingestion/       # corpus scan, parsers, validation, chunking, tables, embeddings
    retrieval/       # scope, authority, lexical/vector search, RRF, reranking
    answering/       # evidence packages, prompts, synthesis, answer schemas
    verification/    # deterministic gates, entailment, confidence, abstention
    api/              # FastAPI routes, sessions, idempotency, SSE
  tests/
    unit/
    integration/
frontend/
  Dockerfile
  app/               # Next.js routes and application shell
  features/
    chat/             # question form, stream handling, answer and citation views
    review/           # V2 only
evals/
  cases/              # versioned frozen evaluation data
  runners/            # retrieval and end-to-end evaluation
  metrics/            # custom metrics and release gates
policy_corpus/        # fixed input PDFs
compose.yaml
.dockerignore
.env.example
```

Do not duplicate backend response types in several frontend files. Generate or maintain one TypeScript contract from the versioned API schema.

## Phase summary

| Phase | Delivery | Version |
| ---: | --- | --- |
| 0 | Project foundation, Docker, and model configuration | V1 |
| 1 | Database and provenance | V1 |
| 2 | Idempotent PDF ingestion | V1 |
| 3 | Scope, version, and authority resolution | V1 |
| 4 | Hybrid retrieval, reranking, and table lookup | V1 |
| 5 | Structured answer generation | V1 |
| 6 | Verification, confidence, and abstention | V1 |
| 7 | Question API, sessions, idempotency, and streaming | V1 |
| 8 | Chat interface and citation view | V1 |
| 9 | Offline evaluation and release gate | V1 |
| 10 | Railway deployment, production smoke test, and README | Post-V1 |
| 11 | Answer review and feedback | V2 |
| 12 | Query diagnostics and cost logging | V2 |

## Phase 0: project foundation, Docker, and model configuration

### Build

1. Create the FastAPI backend, Next.js frontend, PostgreSQL connection, and shared test setup.
2. Enable the PostgreSQL extensions required for full-text search and pgvector.
3. Load configuration once through a validated settings object. Use `.env` locally and keep it ignored by Git. `.env.example` must contain:

   ```dotenv
   OPENAI_API_KEY=
   OPENAI_ROUTING_MODEL=
   OPENAI_SYNTHESIS_MODEL=
   OPENAI_VERIFICATION_MODEL=
   OPENAI_EMBEDDING_MODEL=text-embedding-3-large
   OPENAI_EMBEDDING_DIMENSIONS=1024
   POSTGRES_DB=compliance_copilot
   POSTGRES_USER=compliance_copilot
   POSTGRES_PASSWORD=local-dev-only
   DATABASE_URL=postgresql+psycopg://compliance_copilot:local-dev-only@localhost:5432/compliance_copilot
   NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
   CORS_ALLOWED_ORIGINS=http://localhost:3000
   ```

4. Fail at process startup when a variable required by that process is missing or invalid. Never print `OPENAI_API_KEY` in logs or errors.
5. Add shared interfaces for:
   - document parsing;
   - OCR and the managed-parser fallback;
   - embeddings;
   - structured LLM generation; and
   - reranking.
6. Make routing, synthesis, and verification separate model roles. They may point to the same OpenAI model or different models. No service or prompt may contain a hard-coded LLM model ID.
7. Keep the V1 embedding contract fixed at `text-embedding-3-large`, 1,024 dimensions, and PostgreSQL `vector(1024)`. Read the model and dimension from configuration and reject a dimension that does not match the database schema.
8. Add versioned configuration for prompts, model roles, retrieval constants, and validation thresholds.

Changing a routing, synthesis, or verification model must not require re-ingestion. Changing the embedding model or dimension requires new embeddings.

### Docker setup

1. Add a production-ready `backend/Dockerfile` and `frontend/Dockerfile`. Pin the runtime versions, install dependencies before copying frequently changed source files, run as a non-root user, and keep development tools out of the final image.
2. The API image must include `policy_corpus/`. Use the repository root as its Docker build context and `backend/Dockerfile` as the Dockerfile path. Phase 2 adds the completed ingestion command to this image.
3. Configure the FastAPI container to bind to `0.0.0.0` and its configured port. Configure Next.js to bind to `0.0.0.0` as well.
4. Add `.dockerignore` entries for `.git`, `.env`, caches, local virtual environments, `node_modules`, build output, test output, and editor files. Do not exclude `policy_corpus/` from the API build context.
5. Add `compose.yaml` with exactly three services:
   - `db`, using a pinned PostgreSQL image that includes pgvector;
   - `api`, built from `backend/Dockerfile`; and
   - `web`, built from `frontend/Dockerfile`.
6. Give `db` a named volume. Do not use an anonymous volume for PostgreSQL data.
7. Mount `./policy_corpus:/app/policy_corpus:ro` into `api` for local development. This lets a restart see added or changed PDFs while preventing the container from changing source files.
8. Add health checks for PostgreSQL, FastAPI, and Next.js. Use `depends_on` with `condition: service_healthy` so `api` waits for `db` and `web` waits for `api`.
9. Add an API entrypoint that applies database migrations and then starts FastAPI with `exec` so it receives shutdown signals correctly. Phase 2 inserts ingestion between these steps.
10. Inside Compose, use service names rather than `localhost`: `db` for PostgreSQL and `api` for server-to-server API calls. Browser requests still use `http://localhost:8000`.
11. Keep Compose-specific connection URLs in `compose.yaml`; keep `.env.example` readable for developers running an individual process on the host. Values marked `local` are development defaults and must never be copied into Railway.
12. Document these normal lifecycle commands:

    ```bash
    docker compose up --build
    docker compose down
    ```

`docker compose up --build` is the only setup and startup command. Phase 2 completes its final ingestion behavior.

`docker compose down` must preserve the PostgreSQL volume. Removing the volume must remain an explicit maintenance action, never part of normal startup or shutdown.

### Tests

- Valid configuration starts successfully.
- A missing required variable fails with a safe, specific error.
- A model ID change reaches the provider adapter without changing business logic.
- A dimension other than 1,024 is rejected.
- Test output and application logs never contain the API key.
- `docker compose config` resolves without an error.
- `docker compose up --build` runs migrations, makes the API healthy, and then starts the frontend.
- The API can reach PostgreSQL through the `db` service name and can read, but not write, the mounted corpus.
- Stopping and restarting the stack preserves database records and vectors.

### Exit gate

The three-service Docker foundation starts with one command, migrations can run from an empty database, persistent database data survives a restart, and every provider has a mock implementation that later phases can test without paid calls.

## Phase 1: database and provenance

### Build the V1 records

Create migrations and repositories for:

- `documents`: stable identity for a document family;
- `document_versions`: entity, jurisdiction, authority, version, effective dates, supersession, corpus-relative path, hash, pipeline versions, and publication status;
- `ingestion_runs`: one row per attempt, with configuration, timestamps, counts, and errors;
- `ingestion_pages`: page number, parser path, validation result, failed stage, and failure reason;
- `source_spans`: section hierarchy, clause identity, exact text, page, offsets, and bounding box;
- `tables` and `table_cells`: source structure, headers, footnotes, typed values, units, and locations;
- `embeddings`: source-span reference, model ID, dimension, and `vector(1024)` value;
- `sessions` and `questions`;
- `answers`, `answer_scopes`, `claims`, and `citations`;
- `retrieval_traces` and ranked retrieval candidates; and
- `evaluation_cases`, `evaluation_runs`, and per-case results.

Do not add the V2 review or query-log tables yet.

### Enforce provenance

1. Use foreign keys so every citation resolves through this chain:

   ```text
   Answer -> Claim -> Citation -> Source span or table cells
          -> Document version -> Original PDF
   ```

2. Prevent an embedding from referencing a failed page.
3. Keep a document version immutable after publication. A new file hash creates a new version rather than changing the published record.
4. Allow many ingestion attempts for one document version, but only one published result for that version.
5. Store pipeline versions with ingestion, retrieval, answer, verification, and evaluation records.
6. Store the corpus-relative PDF path and content hash on each document version. `policy_corpus/` remains the source of the original files.
7. Wrap database access in repositories. Feature services must not scatter SQL across parsers, routes, or prompts.

### Tests

- A citation cannot reference a missing claim, source span, table cell, document version, or file.
- PostgreSQL rejects a vector with the wrong dimension.
- A published document version cannot be overwritten.
- Several ingestion attempts can point to the same failed version without creating duplicate versions.
- A document version resolves to its corpus-relative PDF path and immutable content hash.

### Exit gate

An empty database can be migrated forward, the provenance chain can be created and read end to end, and a rollback leaves the schema usable.

## Phase 2: idempotent PDF ingestion

### Implement the command

Add one command:

```bash
make ingest-corpus
```

It must not call an HTTP upload route. The command scans `policy_corpus/**/*.pdf` in a stable, documented order and handles each file independently.

For every file:

1. Calculate SHA-256 before parsing.
2. If the same hash has a `READY` or `READY_WITH_WARNINGS` version, mark the file skipped and do no further work. This path must make no database writes or OpenAI calls.
3. If the same hash has only failed attempts, create a new ingestion run for the existing document version.
4. If the file hash is new, register its corpus-relative path and create a new document version. A changed file is a new version even when its filename is unchanged.
5. Removing a local PDF must not delete its existing database version, chunks, tables, or vectors.

### Parse and validate by page

1. Send every PDF to Docling first.
2. Validate every extracted page for readable text or a valid table structure, correct page identity, and usable source locations.
3. Send only missing or invalid pages to OCR.
4. Validate the OCR result with the same page rules.
5. Send a still-invalid page to the configured managed parser.
6. Mark the page failed only when that fallback is unavailable or also invalid.
7. Store the page number, attempted stages, final stage, validation output, and failure reason.

One failed page must not fail the whole document. After all pages finish, calculate:

```text
failure_ratio = failed_page_count / total_page_count
```

Apply these exact states:

| Failure ratio | Status | Result |
| --- | --- | --- |
| `0%` | `READY` | Publish every validated page |
| `> 0%` and `<= 50%` | `READY_WITH_WARNINGS` | Publish only validated pages |
| `> 50%` | `FAILED` | Publish none of the new chunks, tables, or vectors |

The comparison is strictly greater than 50%. An 80-page PDF with 40 failed pages is `READY_WITH_WARNINGS`; 41 failed pages is `FAILED`.

### Build searchable records

For each validated page:

1. Preserve section and numbered-clause boundaries. Do not chunk only by a fixed token count.
2. Carry the clause heading and ancestor headings into each source span.
3. Split an oversized clause into ordered children with the same clause identity.
4. Store exact text, page number, offsets, bounding box, parser version, and document-version metadata.
5. Preserve tables as rows, columns, merged headers, footnotes, typed values, units, pages, and cell locations. Add row-level text for retrieval.
6. Batch source text through the configured embedding client at 1,024 dimensions.
7. Store full-text search data and vectors only for validated pages.

Publish searchable rows in one database transaction after the final document status is known. A `FAILED` attempt must not expose partial rows. A `READY_WITH_WARNINGS` version must carry its failed-page details so later evidence packages can add an incomplete-document warning.

Record the source path, content hash, parser and OCR versions, chunker version, embedding model and dimensions, status, timestamps, page counts, and errors on the ingestion run.

### Command output

Print a final count and file list for:

- ingested;
- partially ingested;
- skipped;
- retried; and
- failed.

Exit non-zero only when at least one document ends as `FAILED`.

### Wire ingestion into Docker startup

1. Update the API entrypoint to run database migrations, then `make ingest-corpus`, then FastAPI.
2. Start FastAPI only after the command finishes without a `FAILED` document. `READY`, `READY_WITH_WARNINGS`, and unchanged skipped files all allow startup.
3. Keep the frontend dependent on the API health check, so it starts only after ingestion and FastAPI startup succeed.
4. Keep `docker compose up --build` as the only setup and startup command. Do not require a separate `docker compose exec` step.
5. Document that the first run can be slow because it parses and embeds the full corpus. New or changed PDFs delay later starts only while those files are processed. An identical corpus skips parsing, database writes, and OpenAI calls, so startup is much faster.

### Tests

- A second unchanged run performs no writes and no embedding calls.
- A changed hash creates a new version and preserves the old vectors.
- A retry of a failed hash creates a new attempt, not a new version.
- Deleting a local PDF does not delete stored data.
- Valid Docling output never invokes OCR.
- Invalid Docling output invokes OCR only for affected pages.
- Invalid OCR output invokes the managed parser only for affected pages.
- Failed pages never produce chunks, table cells, or vectors.
- The 0%, 50%, and greater-than-50% boundaries produce the required statuses.
- A failed or partial attempt does not alter a previously published version.
- `docker compose up --build` runs migrations and ingestion before making the API healthy, then starts the frontend.
- An unchanged restart performs no embedding calls and reaches API readiness faster than the initial run.
- A failed document prevents API and frontend startup; a partially ingested document does not.

### Exit gate

`make ingest-corpus` can load the full corpus, rerun without changes, ingest one new file, ingest one changed file as a new version, and report page failures correctly. One Docker command runs it before FastAPI and the frontend become available.

## Phase 3: scope, version, and authority resolution

### Build

1. Define a structured question context with the original question, optional entity hint, optional `as_of_date`, session ID, and applicable access context.
2. Use the configured routing model only when deterministic parsing cannot resolve document, entity, jurisdiction, date, or intent. Its output must match a Pydantic schema.
3. Resolve document versions before lexical or vector search:
   - use the version active on `as_of_date`;
   - use the current active version when no date is supplied;
   - use superseded versions only for an explicit historical or comparison question; and
   - never let a summary or guide override a governing policy, standard, or procedure.
4. Apply entity and jurisdiction scope. An entity-specific document does not govern another entity.
5. Apply a clear corpus precedence rule when one exists. If two applicable authoritative sources still conflict, keep both and mark the scope `UNRESOLVED_CONFLICT`.
6. Return `SINGLE_SCOPE` when one scope applies. Return `MULTI_SCOPE` with separate scope records when several documents or entities can answer.
7. Missing entity, jurisdiction, date, or document details must not trigger abstention by themselves. Do not return `AMBIGUOUS_ENTITY` or `AMBIGUOUS_DATE` merely because the user omitted a hint.
8. Persist the chosen authority rule, selected versions, rejected alternatives, and reason in the retrieval trace.

### Tests

- A dated question selects the version active on that date.
- An undated question selects the current active version.
- A historical question may retrieve a superseded version; a current-policy question may not.
- An entity-specific document stays inside its entity scope.
- A governing document outranks a summary.
- An unresolved authoritative conflict is preserved with both sources.
- An underspecified question that several documents can answer returns `MULTI_SCOPE`, not an ambiguity abstention.

### Exit gate

Given only question metadata and stored document versions, the resolver returns deterministic, auditable scopes without running retrieval or answer generation.

## Phase 4: hybrid retrieval, reranking, and table lookup

### Lexical and vector retrieval

Run retrieval separately for each resolved scope. Apply access, entity, version, jurisdiction, and date filters inside both database queries.

1. Fetch the top 20 full-text candidates.
2. Embed the question with the configured embedding model.
3. Fetch the top 20 exact pgvector candidates.
4. Merge candidates by `chunk_id` using equal-weight reciprocal rank fusion:

   ```text
   RRF(chunk) = 1 / (60 + lexical_rank) + 1 / (60 + vector_rank)
   ```

5. Start ranks at 1. A chunk absent from a list gets no contribution from that list.
6. Sort by RRF score and keep the top 20 unique candidates.
7. Store lexical rank, vector rank, both RRF contributions, and the combined score.

Keep `k`, candidate counts, and weights in versioned configuration. V1 starts with `k = 60` and equal weights.

### Reranking

1. Implement a `Reranker` interface with `sentence-transformers`.
2. Use the pinned `BAAI/bge-reranker-v2-m3` revision as the initial implementation.
3. Load the model once per service process.
4. Score the 20 `(question, chunk)` pairs in one batch.
5. Sort by descending relevance and retain at most eight complete evidence items.
6. Store the reranker score beside the earlier retrieval scores.

Do not treat a reranker score as confidence or factual correctness. Do not fine-tune the reranker in V1.

### Tables and evidence packages

1. Use the structured table path when the question asks for a date, duration, amount, percentage, threshold, comparison, or other numeric result.
2. Select table rows and cells using metadata filters and constrained SQL or Python.
3. Perform arithmetic in SQL or Python. The LLM may explain the result but must not calculate it from flattened table text.
4. Include the selected cells, computed value, operation, and exact cell citations in the evidence package.
5. Build one `EvidencePackage` per scope. Include the authority decision, selected document versions, complete evidence items, source locations, all retrieval scores, table results, and extraction warnings.
6. Add an incomplete-document warning whenever evidence comes from a `READY_WITH_WARNINGS` version.
7. Do not truncate an evidence item in the middle of a clause or table row.

### Tests

- Metadata filters apply to lexical and vector queries before ranking.
- RRF matches hand-calculated examples, including chunks present in one list only.
- Duplicate chunks appear once after fusion.
- The reranker receives no more than 20 pairs and returns no more than eight items.
- Every retained item keeps its full retrieval trace and source location.
- Table calculations match typed source values and return cell citations.
- Each scope receives a separate evidence package.
- Partial documents add the required warning.

### Exit gate

The retrieval service can return a complete, versioned evidence package for every gold-set question without calling the synthesis or verification models.

## Phase 5: structured answer generation

### Define the contract

Create shared Pydantic and TypeScript schemas for:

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

Each claim has `claim_id`, `scope_id`, text, material status, citation IDs, and later verification fields. Every factual claim is material in V1.

Each citation carries the document and version, entity, clause or table cells, page, bounding box, exact source span, and corpus-relative file path. Citation locations must come from stored evidence metadata, never from generated text.

### Generate

1. Give the configured synthesis model the original question and all applicable evidence packages in one structured request.
2. Instruct it to use only supplied evidence and to return atomic claims with citation IDs.
3. Require one clearly labelled result per scope with entity, document title, version, effective date, authority, answer, citations, and warnings.
4. Keep distinct requirements separate. Show differences and conflicts rather than merging them into one rule.
5. Permit an optional follow-up question after the available answers. It must not block an answer merely because the user's question was underspecified.
6. Do not allow the answering module to run retrieval.
7. Treat schema-invalid provider output as a request failure. Do not add a second generation or repair call in V1.
8. Keep the generated result internal until Phase 6 validation passes.

### Tests

- The prompt contains only the question, versioned instructions, and supplied evidence packages.
- A generated citation ID must come from its scope's package.
- A multi-scope response keeps each scope separate.
- Every factual sentence maps to an atomic material claim.
- Schema-invalid output does not reach the user.
- The answering module cannot invoke a retrieval dependency.

### Exit gate

With mocked model output, the service produces a schema-valid draft for single-scope, multi-scope, table, conflict, and no-evidence cases. No draft is rendered or returned as a final answer yet.

## Phase 6: verification, confidence, and abstention

### Deterministic gates

Validate each scope before paying for semantic verification:

1. Validate the response schema.
2. Confirm every claim's citation ID exists in that scope's evidence package.
3. Match every exact span, page, clause, bounding box, table cell, and corpus-relative file path to stored data.
4. Recheck entity, version, authority, access, and effective date.
5. Recalculate numeric and table-derived results from typed source values.
6. Fail the scope when an unresolved conflict changes the proposed answer.

If a deterministic gate fails, do not call the verification model for that scope.

### Batched semantic verification

1. Send every remaining claim and its complete cited evidence to the configured verification model in one batched call.
2. Require structured output with `claim_id`, support verdict, entailment score, and reason.
3. Do not let the verifier retrieve, rewrite a claim, replace a citation, or add a fact.
4. A claim passes only when its deterministic gates pass and its entailment score meets the configured threshold.
5. Store the verifier model, prompt version, threshold version, raw result, and final verdict.

For each scope, calculate:

```text
material_claim_support = supported_material_claims / total_material_claims
citation_entailment = minimum entailment score among material claims
```

`material_claim_support` must equal `1.0`. If one material claim fails, abstain for that scope and do not make a repair or regeneration call.

### Confidence

Map these components to `high`, `medium`, or `low` with thresholds stored in versioned configuration:

- scope resolution;
- retrieval quality;
- citation entailment; and
- extraction quality.

Set a scope's confidence to its lowest component band. Use the lowest material-claim entailment score for citation entailment. Keep claim support, table and numeric validation, and unresolved conflicts as pass/fail gates rather than weighted confidence inputs. Never present raw scores as probabilities.

### Final answer and abstention

1. Render only claims that passed every gate.
2. A failed scope returns an abstention reason such as `NO_EVIDENCE`, `UNRESOLVED_CONFLICT`, `EXTRACTION_UNRELIABLE`, or `CITATION_VALIDATION_FAILED`.
3. An omitted entity or date is not an abstention reason on its own.
4. In a multi-scope answer, one failed scope must not remove supported scopes.
5. Set top-level `abstained: false` when at least one scope is supported. Set it to `true` only when no scope is supported.
6. Store the final answer, scopes, claims, citations, confidence bands, verifier results, support ratio, warnings, and pipeline versions.

### Tests

- Each deterministic gate has a passing and failing test.
- A failed deterministic gate avoids the verifier call.
- All claims are sent in one verifier batch.
- One failed material claim makes its scope abstain.
- A supported scope survives beside an unsupported scope.
- Overall abstention is true only when every scope abstains.
- Confidence equals the lowest component band.
- Raw reranker or entailment scores never appear as probabilities.
- No failed response triggers a repair call.

### Exit gate

The service returns only fully supported scope answers, produces stable abstention reasons, and persists every decision needed to reproduce the result.

## Phase 7: question API, sessions, idempotency, and streaming

### Request contract

Implement one product endpoint:

```http
POST /api/v1/questions
```

The JSON body accepts:

```text
question             required
session_id           optional
entity               optional
as_of_date           optional
```

Require an `Idempotency-Key` header. Create and return a session when `session_id` is absent. Store the question before pipeline execution and store the final answer only after validation.

When a completed idempotency key is retried, return its stored result without retrieval, embedding, or LLM calls. Reject reuse of the same key with a different request body.

### JSON response

For `Accept: application/json`, run the full pipeline and return the complete validated answer contract. A supported answer and an evidence-based abstention are both successful responses. Use an error response only for infrastructure, provider, timeout, or schema-invalid provider output.

### SSE response

For `Accept: text/event-stream`, use FastAPI's streaming response and emit only:

- `metadata` for session, answer, and trace IDs;
- `status` for retrieval, synthesis, and verification progress;
- `answer_delta` for validated answer text;
- `complete` for the full final contract; and
- `error` for request failures.

Send heartbeat comments while work is in progress. Buffer generated text until deterministic checks and batched verification pass. Only then emit `answer_delta`. Finish every supported answer or abstention with `complete`.

The frontend must use `fetch()` for SSE because browser `EventSource` cannot send a POST request.

### Do not add

V1 must not expose separate routes for document upload, ingestion status, document versions, session creation, answer history, or evaluation runs.

### Tests

- A request without `session_id` creates one; a valid supplied session continues it.
- Both response modes return the same final contract.
- The same completed idempotency key replays the stored result without paid calls.
- The same key with a different body is rejected.
- No `answer_delta` is sent before validation passes.
- Heartbeats keep an otherwise idle stream open.
- Abstention ends with `complete`, while provider failure ends with `error`.
- The OpenAPI document exposes only the V1 question route as a product endpoint.

### Exit gate

The API supports JSON and SSE through the same route, retries are safe, and no unverified answer text can cross the API boundary.

## Phase 8: chat interface and citation view

### Build

1. Create one chat screen with a question input, submit action, request status, and answer area.
2. Generate one idempotency key per user submission and retain it for retries of that submission.
3. Send the question through `fetch()` with `Accept: text/event-stream` and parse SSE events.
4. Show status updates while the pipeline runs. Do not display draft answer text before the first validated `answer_delta`.
5. Store the returned session ID in the current chat state and include it in later questions.
6. Render each scope in its own labelled section. Show entity, document title, version, effective date, authority, confidence, answer, citations, and warnings.
7. Make each citation open its exact source details: document, version, clause or cells, page, quoted span, and corpus-relative file path.
8. Show conflicts and incomplete-document warnings beside the affected scope.
9. Render an abstention as a normal result with its reason and any available cited conflict. Do not show it as a crashed request.
10. Keep review controls and answer-history screens out of V1.

### Tests and acceptance scenarios

- A direct clause answer displays the claim and exact citation.
- A table answer displays the computed result and cited cells.
- A multi-scope answer stays separated and readable.
- A partially parsed document displays its warning.
- An abstention has no unsupported answer text.
- A network retry reuses the idempotency key.
- A provider failure displays an error state distinct from abstention.
- Keyboard submission, loading state, citation controls, and streamed updates remain usable without a mouse.

### Exit gate

A user can ask follow-up questions in one session, inspect the source behind every claim, understand confidence and warnings, and distinguish abstention from a system error.

## Phase 9: offline evaluation and V1 release gate

### Build the frozen set

Create 20 to 50 versioned cases that cover:

- direct clauses;
- tables and calculations;
- current and superseded versions;
- similar entity-specific documents;
- governing documents versus summaries;
- authority conflicts;
- dated and multi-document questions; and
- unanswerable or adversarial questions.

Each case should contain the question and hints, expected answerability, expected scopes and versions, required source-span or table-cell IDs, and acceptable abstention reasons. Keep the set frozen while comparing a candidate pipeline with the baseline.

### Retrieval evaluation

Run scope resolution and retrieval without answer generation. Measure:

- Recall@k for required evidence;
- mean reciprocal rank;
- entity and version filter accuracy; and
- table and cell retrieval accuracy.

Store each ranked list, score, pipeline version, and failure reason so a miss can be inspected.

### End-to-end evaluation

Run the complete pipeline and measure:

- citation precision and recall;
- citation entailment and source-location accuracy;
- answerable-question success rate;
- unsupported material-claim rate;
- abstention precision and recall; and
- table and numeric accuracy.

Use Ragas only offline for context precision, context recall, and faithfulness. Custom ID-based checks remain authoritative for citations, entity, date, authority, and version.

### Model comparison

Test another OpenAI model by changing the relevant environment variable and running the same frozen set. Record the exact routing, synthesis, verification, and embedding model IDs with every run. A routing, synthesis, or verification change does not require re-ingestion. An embedding model or dimension change does.

Promote a candidate parser, chunker, embedding model, reranker, prompt, threshold, or LLM only when it improves the agreed metrics without breaking another release gate.

Calibrate the entailment threshold and the `high`, `medium`, and `low` confidence bands on the frozen set. Freeze the chosen values in versioned configuration before the release run.

### V1 release gates

V1 is not complete until the frozen set proves:

- 100% valid citation IDs;
- 100% entity and version filter accuracy;
- zero unsupported material claims;
- Retrieval Recall@10 of at least 95%; and
- abstention recall of at least 95%.

Keep thresholds and results in versioned files. CI must fail when a release gate regresses.

### Exit gate

The full V1 pipeline passes every release gate, the chat flow works against the evaluated configuration, and the evidence needed to reproduce the run is stored.

## Phase 10: Railway deployment and production smoke test

Start this phase only after V1 passes Phase 9. Deploy the evaluated configuration without changing models, prompts, thresholds, or retrieval settings.

### Prepare the containers

1. Add an operational `GET /health` route to FastAPI and a health route to Next.js. These are deployment endpoints, not product APIs.
2. Make both applications listen on `0.0.0.0` and Railway's injected `PORT`. The container start scripts should fall back to the local ports only when `PORT` is absent.
3. Build both production images locally and run their health checks before deploying.
4. Do not run migrations or corpus ingestion during the image build. The API container entrypoint must run migrations, run `make ingest-corpus`, and then start FastAPI, exactly as it does locally.
5. Keep `policy_corpus/` in the API image. This fixed directory is the production PDF source of record for V1 and V2.

### Default: frontend and backend on Railway

Create one Railway project with separate services. Do not combine FastAPI and Next.js in one container. Railway maps Compose services to individual Railway services rather than running `compose.yaml` as one production unit.

1. Add PostgreSQL from Railway's pgvector template. The standard Railway PostgreSQL image does not include pgvector. Confirm that `CREATE EXTENSION IF NOT EXISTS vector` succeeds before running migrations.
2. Add the API service from the repository:
   - use the repository root as its build context so `policy_corpus/` is available;
   - set the Dockerfile path to `/backend/Dockerfile`;
   - watch backend, shared configuration, migration, and corpus paths; and
   - connect `DATABASE_URL` to the pgvector service through a Railway variable reference.
3. Add the frontend service from the same repository:
   - set its root directory to `/frontend` or its Dockerfile path to `/frontend/Dockerfile`;
   - set `NEXT_PUBLIC_API_BASE_URL` to the API's public HTTPS domain; and
   - keep all OpenAI and database credentials out of this service.
4. Set the remaining API variables through Railway's Variables settings: OpenAI model configuration, OpenAI API key, and allowed origins.
5. Generate public domains for the API and frontend. Add the frontend domain to `CORS_ALLOWED_ORIGINS`. Allow the `Accept`, `Content-Type`, and `Idempotency-Key` headers needed by the POST SSE request.
6. Configure Railway health checks for the API and frontend routes. A deployment must not receive traffic until its health check returns `200`.
7. Railway's default health-check timeout is five minutes. If initial corpus ingestion can take longer, set `RAILWAY_HEALTHCHECK_TIMEOUT_SEC` high enough for the measured worst-case startup time.
8. Deploy the API and let its entrypoint run migrations and incremental ingestion before FastAPI becomes healthy. Deploy the frontend after the API is healthy. Do not run a separate shell ingestion step.

The result is one Railway project containing separate frontend, API, and pgvector services. It has no object-storage service.

### Optional: frontend on Vercel

Keep FastAPI and pgvector on Railway. Replace only the Railway frontend service:

1. Import the same repository into Vercel and set the project root directory to `frontend/`.
2. Set `NEXT_PUBLIC_API_BASE_URL` to the Railway API's public HTTPS domain for Preview and Production as needed.
3. Add the Vercel production domain, and any approved preview domain, to the API's CORS allowlist.
4. Keep OpenAI and PostgreSQL credentials on Railway. No server secret belongs in a `NEXT_PUBLIC_` variable.
5. Deploy the frontend and test the POST SSE request directly from the deployed browser application to Railway.

Use this split only when Vercel gives a clear frontend benefit. The all-Railway layout is the default because it keeps deployment and service configuration in one project.

### Production verification

- Both container images match the images tested locally.
- API and frontend health checks return `200` over their public domains.
- The API can query PostgreSQL through private networking and the `vector` extension is enabled.
- Database migrations and `make ingest-corpus` complete before the API becomes active.
- Startup logs show the expected ingested, partial, skipped, retried, and failed counts.
- A redeploy with an identical corpus skips every published hash and makes no embedding calls.
- A JSON question returns the complete answer contract.
- An SSE question emits status, validated answer data, and `complete` in the required order.
- Reusing an idempotency key replays the stored response without another LLM call.
- Citation links resolve to the correct corpus-relative PDF path.
- No secret appears in the frontend bundle, deployment logs, or health response.

### Create the root README

After the production smoke test passes, create or update the root `README.md`. Write it from the working application and verified deployment, not from planned behavior.

Include:

1. A short description of the project and the V1 features that are actually available.
2. A `Try it live` section near the top with the verified public frontend URL. Add the public API health URL separately when it is useful for troubleshooting. Do not publish an untested URL or placeholder.
3. Prerequisites: Docker Desktop, Docker Compose, and an OpenAI API key.
4. Local setup instructions:
   - clone the repository;
   - copy `.env.example` to `.env`;
   - add the OpenAI API key and selected model IDs locally;
   - run `docker compose up --build`; and
   - open the documented local frontend URL.
5. A clear note that the first startup may take time while PDFs are parsed and embedded. Later starts are faster when `policy_corpus/` has not changed.
6. Instructions for adding or replacing a PDF in `policy_corpus/` and restarting Docker so only new or changed files are ingested.
7. The normal shutdown command, `docker compose down`, with a note that it preserves PostgreSQL data.
8. Brief troubleshooting for missing environment variables, ingestion failures, occupied ports, and viewing API logs.
9. Links to `docs/technical-architecture.md` and `docs/Implementation.md` for implementation details.

Check every command, path, port, environment-variable name, and public URL against the deployed project before finishing the README. Never include secrets or values copied from `.env`.

### Exit gate

The evaluated V1 runs from its production domains, the corpus is ingested, JSON and SSE answers pass the smoke test, and the deployed configuration is recorded with the evaluation run. The root `README.md` contains tested local setup instructions and the verified live frontend link.

Official deployment references:

- [Railway Docker Compose mapping](https://docs.railway.com/guides/docker-compose)
- [Railway monorepo deployment](https://docs.railway.com/deployments/monorepo)
- [Railway pgvector deployment](https://docs.railway.com/guides/rag-pipeline-pgvector)
- [Railway health checks](https://docs.railway.com/deployments/healthchecks)
- [Vercel monorepo setup](https://vercel.com/docs/monorepos)

## Phase 11: V2 answer review and feedback

Start this phase only after the Phase 10 production smoke test passes.

### Build

1. Add a `reviews` record linked to the existing answer, question, and session. Store `APPROVED` or `REJECTED`, timestamp, and an optional reviewer note.
2. Add only the read and write API contracts required by the review screen. Do not change the V1 question endpoint's behavior.
3. Add approve and reject actions to each eligible answer.
4. Add a review screen that lists approved and rejected answers and shows the original question, answer, session ID, citations, confidence, and review decision.
5. Keep one current decision per answer. A changed decision updates its value and timestamp without duplicating the answer or question.

### Tests

- Approve and reject persist against the correct answer, question, and session.
- Repeating the same action is idempotent.
- Changing a decision updates the review record.
- Approved and rejected lists contain the correct answers.
- Review activity cannot alter the stored answer, claims, citations, or confidence.

### Exit gate

A reviewer can approve or reject an answer, find it in the correct list, and trace it back to the original question, session, and evidence.

## Phase 12: V2 query diagnostics and cost logging

Start this phase after the review flow works.

### Build

1. Add one query-log record linked to the question, answer when present, session, and retrieval trace.
2. Record the rendered prompt for each model role, model ID, prompt version, stage latency, input and output tokens, estimated cost, final status, and error details.
3. Never store or log the OpenAI API key. Keep provider headers and credentials out of error payloads.
4. Calculate rough cost from recorded token usage and a versioned per-model rate configuration. Treat it as an estimate, not a billing record.
5. Record separate durations for scope resolution, retrieval, reranking, synthesis, deterministic validation, model verification, and total request time.
6. Classify failures by stage so a failed query can be traced without reading application logs from several services.
7. Keep diagnostics outside the answer and confidence calculation. Logging failure must not turn a supported answer into an abstention.

### Tests

- A successful query stores prompts, model IDs, token counts, stage timings, and estimated cost.
- A failed query stores its failed stage and safe error details.
- Logs contain no API key or provider credential.
- Cost is reproducible from stored token counts and the versioned rate configuration.
- Diagnostics do not change the answer, citations, confidence, or abstention result.

### Exit gate

Every query has enough stored timing, prompt, token, cost, and error data to explain where it failed or became expensive without changing V1 answer behavior.

## Completion rule

Mark a phase complete only when its implementation, tests, and exit gate all pass. V1 feature work is complete at the end of Phase 9 and deployed at the end of Phase 10. V2 is complete at the end of Phase 12. Do not treat later ideas as part of either release unless `project-plan.md` and `technical-architecture.md` are updated first.
