# Compliance Copilot

Compliance Copilot answers questions about a fixed policy corpus. It retrieves the five closest stored chunks, asks one configured answer model to use only that evidence, and returns the answer with document, section, page, and quote citations. If the evidence does not support an answer, it abstains.

## Run from a clean checkout

You need Docker with Compose and an OpenAI API key.

1. Copy the environment template:

   ```bash
   cp .env.example .env
   ```

2. Add the required local credentials to `.env`. At minimum, set `OPENAI_API_KEY`. Keep the configured model names and 1,024 embedding dimensions unchanged.

3. Start the stack:

   ```bash
   docker compose up --build
   ```

Compose starts PostgreSQL with pgvector, applies the migration, ingests unchanged corpus files only once, then starts FastAPI and Next.js.

- Frontend: <http://localhost:3000>
- Backend health: <http://localhost:8000/health>
- Question endpoint: `POST http://localhost:8000/api/questions`

`BACKEND_HOST_PORT` and `FRONTEND_HOST_PORT` may be changed when an isolated test stack must run beside the default stack.

Stop the stack with `docker compose down`. This keeps the named PostgreSQL volume.

## Selected documents

`policy_corpus/assignment-files.txt` fixes the ingestion set to these six PDFs:

- `NFS-POL-001_v2.1_Data_Protection_and_Privacy_Policy.pdf`
- `NFS-POL-005_v1.2_Third_Party_Risk_and_Incident_Response_Policy.pdf`
- `NFS-POL-011_v2.0_Records_Retention_Schedule.pdf`
- `NFS-REG-001_v1.1_Regulatory_Reporting_Calendar.pdf`
- `NFS-SOP-001_v2.1_Incident_Response_Runbook.pdf`
- `NFS-SOP-003_v1.2_Data_Subject_Request_Handling_Procedure.pdf`

Only manifest files are ingested. Each file is keyed by its SHA-256 content hash, so a restart skips unchanged content.

## What was built

- One Next.js question screen with loading, error, answer, confidence, citation, and abstention states.
- One FastAPI question endpoint and a database-backed health endpoint.
- PostgreSQL tables for documents, chunks, 1,024-dimensional vectors, and query history.
- Direct PDF conversion with Docling and structure-aware chunking with `HybridChunker`.
- cosine retrieval over the five nearest chunks.
- One structured `gpt-5.6-luna` response per supported question.
- Server-side citation validation and fixed abstention response.
- Eight evaluation cases: five answerable and three unsupported.

Sample manual questions are in `sample-questions.md`.

## Chunking, retrieval, and answers

Ingestion creates one Docling converter and chunker per run. OCR is disabled. The OpenAI tokenizer for `text-embedding-3-large` targets about 500 tokens and merges peer chunks. Stored quotes use the original chunk text; embeddings use Docling's contextualized text so headings influence retrieval.

Each chunk stores its order, deepest heading, and first available PDF page. If a chunk spans pages, the lowest page is displayed. Ingestion fails rather than inventing a page when Docling provides no provenance.

Questions use the same embedding model and dimension as the corpus. Retrieval performs an exact pgvector cosine-distance query and returns at most five chunks above `RETRIEVAL_MIN_SIMILARITY`.

The answer model receives only the question and retrieved evidence. Its structured result contains answer text, cited chunk IDs, confidence, and an insufficient-evidence flag. The backend rejects missing or unknown chunk IDs and builds citations from stored database metadata, not model-written source fields. Insufficient retrieval or an invalid model citation returns `INSUFFICIENT_EVIDENCE` with no citations.

## Models and expected cost

The assignment fixes `text-embedding-3-large` at 1,024 dimensions and `gpt-5.6-luna` for synthesis. As of August 14, 2026, OpenAI's standard pricing is $0.13 per million embedding tokens, $0.20 per million short-context `gpt-5.6-luna` input tokens, and $1.20 per million output tokens. See the [embedding model page](https://developers.openai.com/api/docs/models/text-embedding-3-large) and [API pricing](https://developers.openai.com/api/docs/pricing).

The current corpus produces 87 chunks. At the 500-token target, embedding all chunks costs about $0.006. An eight-case evaluation costs about $0.0072 for synthesis when each call uses roughly 3,000 input tokens and 250 output tokens, plus a negligible amount for query embeddings. Both estimates remain below one cent. Actual cost depends on extracted text, generated output, and whether weak retrieval causes the backend to abstain before synthesis.

## Evaluation

Run the real evaluation inside the backend container:

```bash
docker compose exec backend python /app/evals/run.py
```

The script runs the real retrieval and answer services and prints each case plus:

- retrieval hit rate over the five answerable cases;
- citation accuracy over the five answerable cases;
- refusal accuracy over the three unsupported cases; and
- answer success rate over the five answerable cases.

The real evaluation ran against a fresh isolated database on August 14, 2026:

| Metric | Result |
| --- | --- |
| Retrieval hit rate | 5/5 (100%) |
| Citation accuracy | 5/5 (100%) |
| Refusal accuracy | 3/3 (100%) |
| Answer success rate | 5/5 (100%) |

All eight cases passed. The same metric logic also has mocked coverage so failures can be tested without paid calls.

## Local checks

Install local development dependencies, then run the focused checks:

```bash
cd backend
uv sync --dev
.venv/bin/pytest -q

cd ../frontend
npm ci
npm run lint
npm run build
```

Verified on August 14, 2026:

- backend: 19 passed;
- frontend lint: passed;
- frontend production build: passed; and
- selected corpus in the current database: 6 documents and 87 ordered chunks, all with section, page, and 1,024-dimensional vector metadata.

## V0 acceptance status

This table records the final V0 verification completed on August 14, 2026. All 11 acceptance items passed.

| Acceptance item | Status | Evidence |
| --- | --- | --- |
| `docker compose up --build` starts database, backend, and frontend | PASS | `docker compose ps` reports all three long-running services healthy; migration `0001` is applied. |
| Docling converts every selected PDF into ordered chunks with section and page metadata | PASS | `backend/tests/test_ingestion_pdfs.py`; full backend suite passed. |
| Selected PDFs are stored and searchable in PostgreSQL | PASS | Database audit found 6 manifest documents and 87 chunks with 1,024-dimensional vectors. |
| A browser question reaches FastAPI and displays an answer | PASS | A real Playwright browser submission returned `POST /api/questions` 200 and visibly rendered a high-confidence answer. |
| Every supported answer displays a stored document and section citation | PASS | The browser displayed two citations with document, section, page, and quote fields that matched the FastAPI JSON. |
| An outside-corpus question clearly abstains without unsupported text | PASS | All 3 real unsupported evaluation cases abstained. |
| Responses always match the documented schema | PASS | `backend/tests/test_answering.py` and `backend/tests/test_questions.py`. |
| Query history is stored in PostgreSQL | PASS | Endpoint test verifies persistence; the current database contains query records. |
| The eight-case evaluation reports all four metrics | PASS | Real isolated run: retrieval 5/5, citations 5/5, refusals 3/3, answers 5/5. |
| `.env` and credentials are absent from Git | PASS | `.gitignore`, `git check-ignore -v .env`, and `git ls-files .env`. |
| README setup works from a clean checkout | PASS | An isolated source snapshot created a new Compose project and volume, applied migration `0001`, ingested 6 PDFs into 87 chunks, and started healthy services on alternate ports. |

Final V0 audit: 11 PASS, 0 NOT VERIFIED.

## Limits and assumptions

- The six checked-in, text-based PDFs are the only trusted corpus. V0 does not resolve conflicting policy authority or document versions.
- Docling runs without OCR or a fallback parser. A scanned or malformed PDF may fail ingestion.
- Exact vector search is suitable for 87 chunks, not a large corpus.
- A fixed similarity threshold may miss paraphrases or pass weak matches. The answer model remains responsible for refusing retrieved text that does not answer the question.
- Citations prove which stored chunks were used. V0 does not run a second model to verify every claim in the prose.
- The application is a local demonstration, not legal advice or a production compliance control.

## Intentionally left out

V0 has no authentication, uploads, corpus administration, OCR fallback, document versioning, authority resolution, hybrid retrieval, reranking, approximate vector index, verification-model call, agent loop, sessions, streaming, review workflow, analytics, deployment configuration, or polished design. These items are outside the V0 scope features.

## Production considerations

A production version would need managed PostgreSQL and backups, secret management, TLS, network controls, authentication and authorization, rate limits, provider retry policy, background ingestion, audit-ready operational logs, and a controlled document publication process. It would also need explicit retention rules for query history and a reviewed policy-authority model before serving regulated decisions.

Quality monitoring should rerun a versioned evaluation set after changes to documents, models, prompts, chunking, or thresholds. Track retrieval hit rate, citation accuracy, refusal accuracy, and answer success separately. Review a sample of low-confidence answers and refusals, and alert on regressions rather than combining the measures into one score.

## AI coding tools

OpenAI Codex was used to inspect the repository, implement the V0 code and tests, run local checks, and draft this README. It helped keep the API, database, frontend, and evaluation contracts consistent. It also made a few environment assumptions that needed correction, including trying the safe default database user instead of the local Compose user and trying to run `pytest` in the production image, which intentionally excludes development dependencies. The fixed evaluation cases and all generated code still require human review.
