# Compliance Copilot

Compliance Copilot lets you ask questions about six policy documents in plain English. It answers from those documents, shows the document, section, page, and supporting quote, and says when the documents do not contain enough information.

## Run the project

You need Docker with Compose and an OpenAI API key.

1. Create your local environment file:

   ```bash
   cp .env.example .env
   ```

2. Open `.env` and replace `your-openai-api-key` with your OpenAI API key. Keep this file private.

3. Start the application:

   ```bash
   docker compose up --build
   ```

Wait for the services to finish starting, then open <http://localhost:3000>.

- Application: <http://localhost:3000>
- Backend health check: <http://localhost:8000/health>
- Question endpoint: `POST http://localhost:8000/api/questions`

Stop the application with:

```bash
docker compose down
```

Your imported documents and question history remain in the local database when the application stops.

## How it works

1. [Docling](https://github.com/docling-project/docling) reads each PDF and keeps useful details such as headings, tables, and page numbers.
2. Docling's `HybridChunker` groups related text into passages of about 500 tokens. This is usually a few paragraphs.
3. OpenAI's `text-embedding-3-large` model turns each passage into a **1,024-dimensional vector**, a list of 1,024 numbers that represents its meaning. The project stores each passage and its vector in PostgreSQL using **pgvector**.
4. When you ask a question, the same OpenAI model creates a numerical representation of the question. The application compares it with the stored passages and selects the five closest matches.
5. `gpt-5.6-luna` answers using only those matches. The application adds the document, section, page, and quote from the database. If the matches do not support an answer, it returns a clear refusal instead of guessing.

The final question and response are saved in the local database.

Only PDFs listed in [policy_corpus/assignment-files.txt](policy_corpus/assignment-files.txt) are imported. OCR is disabled, so the project works with text-based PDFs rather than scanned images. 

Each PDF has a content fingerprint. When the application restarts, it compares the current fingerprint with the stored one. If the fingerprint has not changed, the PDF is skipped instead of being read and embedded again.

## Documents included

- `ingested/NFS-POL-001_v2.1_Data_Protection_and_Privacy_Policy.pdf`
- `ingested/NFS-POL-005_v1.2_Third_Party_Risk_and_Incident_Response_Policy.pdf`
- `ingested/NFS-POL-011_v2.0_Records_Retention_Schedule.pdf`
- `ingested/NFS-REG-001_v1.1_Regulatory_Reporting_Calendar.pdf`
- `ingested/NFS-SOP-001_v2.1_Incident_Response_Runbook.pdf`
- `ingested/NFS-SOP-003_v1.2_Data_Subject_Request_Handling_Procedure.pdf`

Ten ready-to-use questions are available in [sample-questions.md](sample-questions.md).

## What was built

- A simple browser page for asking questions and reading answers.
- A Python service that finds evidence, creates answers, checks citations, and saves question history.
- A PostgreSQL database containing documents, passages, search data, and saved responses.
- Automatic import for the six selected PDFs.
- A clear refusal when the documents do not support an answer.
- An eight-question evaluation with five answerable and three unsupported cases.

## Built with

- Next.js, React, and TypeScript for the browser page.
- FastAPI, Pydantic, and SQLAlchemy for the Python service.
- PostgreSQL with pgvector for storage and meaning-based search.
- [Docling](https://github.com/docling-project/docling) for reading and dividing PDFs.
- `text-embedding-3-large` at 1,024 dimensions for search.
- `gpt-5.6-luna` for answers.
- Docker Compose for local setup.

## How answers stay grounded

The answer model receives the question and the five selected passages, with instructions to use only that material. It returns answer text, confidence, and the IDs of the passages it used.

The server checks every passage ID. It then builds each citation from stored document information rather than trusting the model to write source details. A factual answer without a valid citation is replaced with:

> I could not find enough evidence in the provided documents to answer this question.

This approach reduces unsupported answers, but it does not guarantee that every sentence is correct.

## Models and cost

The models used are `text-embedding-3-large` and `gpt-5.6-luna`.

As of August 14, 2026, OpenAI lists embedding input at $0.13 per million tokens. Standard short-context `gpt-5.6-luna` pricing is $0.20 per million input tokens and $1.20 per million output tokens. See the [embedding model page](https://developers.openai.com/api/docs/models/text-embedding-3-large) and [API pricing](https://developers.openai.com/api/docs/pricing).

The six PDFs produce 87 passages. Importing them costs about $0.006. Running all eight evaluation questions costs about $0.0072 for answer generation, plus a small amount for question embeddings. Both estimates are below one cent, though the exact cost depends on text length and answer length.

## Evaluation results

Run the real evaluation with:

```bash
`docker compose exec backend python /app/evals/run.py`
```

The evaluation ran against a fresh local database on August 14, 2026.

| Measure | What it checks | Result |
| --- | --- | --- |
| Retrieval hit rate | The expected document and section were among the five selected passages. | 5/5 (100%) |
| Citation accuracy | The answer cited selected evidence from the expected source. | 5/5 (100%) |
| Refusal accuracy | Unsupported questions received a refusal. | 3/3 (100%) |
| Answer success rate | Supported questions received a non-empty answer with a citation. | 5/5 (100%) |

All eight cases passed.

## Developer checks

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

- Backend tests: 19 passed.
- Frontend lint: passed.
- Frontend production build: passed.
- Database check: 6 documents and 87 passages, each with section, page, and 1,024-number search data.

## Limits

- The application answers only from the six included PDFs.
- Scanned or damaged PDFs may fail because OCR and backup parsers are not included.
- V0 does not decide which policy wins when two documents conflict, and it does not manage document versions.
- Search is tuned for this small set of 87 passages. A larger document library would need a different search design.
- A question may be refused when its wording is too different from the relevant policy text.
- Citations show which passages were used, but there is no second AI model checking every claim.

## What V0 leaves out

It focuses on the smallest complete question-and-answer workflow. V0 therefore does not include -

 user accounts, document uploads, OCR, document management, policy approval workflows, advanced search and reranking, a second verification model, sessions, streaming responses, analytics, deployment configuration, or a polished design.

## What production would need

Production work will follow the V1 and V2 plan in [technical-architecture.md](docs/technical-architecture.md). V1 adds more reliable PDF processing, document version and scope handling, combined keyword and vector search, a second relevance check, answer verification, retry mechanism, streamed responses, managed database backup, stronger evaluation gates, and deployment. After V1 passes its release checks, V2 adds human review for approved and rejected answers, along with per-query records for prompts, response time, token use, cost, and errors. The detailed execution of both versions will follow the architecture and implementation sequence defined in that document.

Quality checks should run after any change to documents, models, prompts, search settings, or passage size. Teams should track source matching, citation accuracy, refusal accuracy, and answer success separately. Low-confidence answers and refusals should also be reviewed by people.

## AI coding tool used

Codex was used throughout the project to implement this project, write code and tests, run local checks, and draft this README.
