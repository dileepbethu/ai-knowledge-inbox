# AI Knowledge Inbox

A local web application for saving notes and public web pages, indexing their contents asynchronously, and asking natural-language questions with citations to the saved sources. Built for the Full Stack Developer design assessment.

**Stack:** React, Vite, Python, FastAPI, SQLite, Gemini embeddings and Gemini generation.

## Features

Note and public URL ingestion, background indexing with retry, semantic retrieval, cited answers, duplicate prevention, searchable previews, cascading source deletion, persistent storage and responsive React UI.

## Run locally

### Prerequisites

- Python 3.11+ and Node.js 20+ (a supported LTS release is recommended).
- Internet access and a Gemini API key with access to the configured chat and embedding models.

### 1. Backend (terminal 1)

From the repository root, on Windows PowerShell:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Set `GEMINI_API_KEY` in `backend/.env` using your own key. The example file lists the configured model names, database location and retrieval similarity threshold. Adjust the model names only if necessary for your account. Never commit the real key.

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On Linux/macOS use `source .venv/bin/activate` and `cp .env.example .env` instead of the corresponding PowerShell commands. If PowerShell blocks virtual environment activation, use `.\.venv\Scripts\python.exe` in place of `python` for the installation and server commands.

API documentation: http://127.0.0.1:8000/docs

### 2. Frontend (terminal 2)

From the repository root:

```sh
cd frontend
npm ci
npm run dev
```

Open **http://127.0.0.1:5173/**. Vite forwards `/api` requests to FastAPI at port 8000. Keep both terminals running. A configured key is required for ingestion and queries; the health endpoint reports configuration, not a live provider verification.

## Quick demonstration

1. Create a note titled **Project Orion** with the following text:

   > The Orion project uses FastAPI, React and PostgreSQL. The engineering lead is Priya. The release is planned for March 15. All review meetings happen on Tuesdays.

2. Wait for the source to become **Ready**. Ask: *Which database does Orion use and when is the release planned?*
3. Expect an answer referencing PostgreSQL and March 15, with a citation to the original note. Exact wording may vary.
4. Save a second note or a public URL such as `https://example.com/`. Ask a question involving the newly indexed content.
5. Ask an unrelated question and check that the app reports insufficient information.
6. Save the same source again to verify duplicate rejection. Delete an unwanted source and verify that it is no longer available for retrieval.

Use synthetic notes or public content for the demonstration; source text and questions are sent to the Gemini service.

## Architecture

```mermaid
flowchart LR
    UI["React UI"] -->|"POST /ingest"| API["FastAPI"]
    API -->|"Persist queued job"| DB[("SQLite")]
    DB -->|"Claim queued job"| W["Async ingestion worker"]
    W -->|"URL: fetch and extract text"| C["Overlapping chunks"]
    W -->|"Note: use supplied text"| C
    C --> E["Gemini document embeddings"]
    E -->|"Store text and vectors"| DB
    UI -->|"Conditional status polling"| API
    UI -->|"POST /query"| API
    API --> Q["Gemini query embedding"]
    Q --> R["Cosine ranking / top-k"]
    DB --> R
    R --> G["Gemini generation"]
    G --> V["Validate citation IDs"]
    V -->|"Answer and actual source excerpts"| UI
```

**Ingestion:** FastAPI persists a queued item and returns HTTP 202. A background worker fetches readable text, chunks it, obtains embeddings and stores the results. Jobs progress through queued, processing, ready or failed; processing jobs interrupted by restart are recovered.

**Polling:** The UI refreshes on initial load, ingestion, retry and when the tab becomes visible. It polls every 2.2 seconds only while indexing is pending. Healthy backend checks run every 60 seconds, with 10-second retry intervals on errors.

**RAG:** Embed the question, rank ready chunks by cosine similarity, pass selected evidence to Gemini, validate its numbered citations, and return actual source excerpts. Insufficient evidence or invalid citations produce an ungrounded response.

**Source management:** An atomic SQLite check and insert rejects exact duplicates before indexing. Deleting a ready or failed source cascades to its stored chunks. Deletion of a cited source clears the affected answer.

## API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/health` | Backend status and AI configuration |
| POST | `/ingest` | Queue a note or URL; HTTP 202, duplicate HTTP 409 |
| GET | `/items` | List sources, status, preview and chunk count |
| POST | `/items/{id}/retry` | Retry a failed source |
| DELETE | `/items/{id}` | Delete a ready/failed source and its chunks |
| POST | `/query` | Return a grounded answer and cited excerpts |

Example ingestion body:

```json
{"source_type":"note","title":"Project Orion","content":"Orion uses PostgreSQL."}
```

Example query body:

```json
{"question":"Which database does Orion use?","top_k":5}
```

See the FastAPI OpenAPI documentation for complete request/response schemas. Validation errors, ingestion failures and unavailable AI services are surfaced in the application. Request IDs, ingestion status and timings are recorded in backend logs.

## Design decisions and tradeoffs

| Decision | Why | For production |
| --- | --- | --- |
| SQLite + serialized embedding vectors | Lightweight, persistent, no extra database service | pgvector or an ANN index as the corpus grows |
| 900-character chunks with up to 150-character overlap | Straightforward bounded chunks; retains nearby context | Token-aware or semantic chunking and retrieval evaluation |
| Exact cosine ranking, configurable similarity threshold | Simple, explainable retrieval for small collections | Benchmark retrieval recall and latency; calibrate thresholds |
| Persistent async jobs + conditional polling | Responsive ingestion without WebSocket or broker infrastructure | Durable job queue, leases, retry budgets and SSE |
| Structured source citations | Links model responses to retrieved text rather than generated URLs | Claim-level entailment checks, evaluation datasets and observability |
| Bounded server-side URL fetching | Standard HTTP(S), public-IP validation, redirect checks, finite download size | Harden egress isolation and fetch time/resource budgets |
| Local single-user deployment | Minimal setup appropriate to the assessment | Authentication, tenant isolation, rate limits and secret management |

## Limitations

- Local, single-user scope; no authentication or tenant isolation.
- URL ingestion supports readable HTML and plain text only. JavaScript-rendered, protected, oversized and unsupported pages may fail. Limits are defined in `backend/app/web_content.py` (download size and extracted text).
- Exact vector scans are suitable for small datasets. Changing embedding models requires compatible re-indexing.
- Citation-ID validation is not proof of factual entailment. A cosine score is similarity, not confidence.
- Duplicate detection uses exact trimmed note text or submitted URL, not semantic equivalence or URL aliases. Search matches titles, URLs and available previews, not full document text.
- Gemini availability, quota, costs and model access depend on the configured account.

## Tests

Run the backend tests from `backend` after installing dependencies:

```sh
python -m unittest discover -s tests -v
```

The tests use mock providers and controlled inputs, including ingestion, retrieval, citations, errors, retry, restart recovery, concurrent duplicate requests and deletion. They do not require a live Gemini key and do not establish live-model answer quality.

Run the frontend production build from `frontend`:

```sh
npm run build
```

Complete the quick demonstration with a real key to validate the live integration.

## Repository structure

```text
backend/
  app/                 FastAPI routes, settings, persistence, worker and RAG
  tests/               Deterministic backend tests
  .env.example         Environment template (no credentials)
  requirements.txt
frontend/
  src/                 React UI, API client and styling
  package.json
  package-lock.json
  vite.config.js
```

The real `.env`, local SQLite database, virtual environment and build/dependency directories are excluded from version control. The application was developed with AI coding assistance; the implementation and its limitations should be reviewed and understood before submitting.
