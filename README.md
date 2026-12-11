# DocuMind — AI-Powered Document Intelligence Platform

deployed at: https://documind-krrhbjboy-udarladinesh-8432s-projects.vercel.app/

DocuMind is a full-stack AI-powered PDF document intelligence platform built with **React + Vite + Tailwind CSS** on the frontend and **Python 3.12 + FastAPI + MongoDB Atlas + LangChain + ChromaDB + Google Gemini** on the backend. It enables users to upload PDFs, ask grounded questions with clickable page citations, generate cached hierarchical summaries, compare multiple documents side-by-side, and export reports or conversation histories.

---

## Problem Statement

Dense PDF documents—such as legal agreements, internal policies, financial filings, and technical manuals—are slow to review manually. Generic AI chat tools frequently hallucinate answers, lose track of source page numbers, or lack multi-document cross-referencing. DocuMind solves this by indexing user-owned PDFs at the page and chunk level, enforcing strict relevance thresholds and user-scoped vector retrieval, and presenting verifiable page citations alongside an interactive PDF workspace.

---

## Features

- **JWT Authentication & Isolation**: Argon2 password hashing (`pwdlib`), PyJWT Bearer authentication, and strict user-level ownership across MongoDB records, local PDFs, and ChromaDB vectors.
- **PDF Ingestion Pipeline**: Upload validation (`.pdf`, MIME check, magic bytes, 20 MB limit), collision-safe storage, page-by-page extraction (`PyPDFLoader`), configurable overlap chunking (`RecursiveCharacterTextSplitter`), and Gemini embedding indexing (`models/gemini-embedding-001`).
- **Grounded RAG Q&A (LangChain LCEL)**: Single- and multi-document question answering with configurable similarity relevance filtering, prompt-injection defense, follow-up conversation context, and automatic abstention when context is insufficient.
- **Interactive PDF Workspace**: Built-in `react-pdf` viewer with page navigation, zoom controls, suggested questions, active citations list, and click-to-jump from citation chips directly to the cited PDF page.
- **Hierarchical Summarization & Caching**: Single-pass summarization for concise PDFs and recursive map-reduce summarization for large PDFs, producing an executive summary, key points, and section-wise summaries with page references, cached in MongoDB.
- **Multi-Document Comparison**: Compare 2–5 owned documents (with an optional focus topic) to extract common topics, key differences, conflicting statements, and insufficient-evidence notes backed by retrieved chunk citations.
- **Exportable Reports**: Download cached document summaries or full conversation transcripts (with timestamps and citations) as `.pdf` or `.txt` files.

---

## Technology Stack

- **Frontend**: React 19, Vite 8, JavaScript, React Router 7, Tailwind CSS 4, `react-pdf`, `lucide-react`
- **Backend**: Python 3.12, FastAPI, Uvicorn, Pydantic v2, `pydantic-settings`
- **AI & Vector Search**: LangChain (LCEL), `langchain-google-genai` (Gemini Chat & Embeddings), `langchain-chroma`, ChromaDB, `pypdf`
- **Database & Security**: MongoDB Atlas (`pymongo` Async API), PyJWT, `pwdlib` (Argon2), `fpdf2`

---

## Architecture Overview

DocuMind uses a decoupled client-server architecture:
1. **React SPA (`frontend/`)** communicates over REST/JSON and multipart HTTP using a centralized `apiClient` that attaches Bearer tokens, handles `401` expirations, and enforces request timeouts.
2. **FastAPI API (`backend/`)** enforces authentication and ownership before coordinating MongoDB Atlas (users, document metadata, cached summaries, conversations, messages), local PDF storage, ChromaDB vector search, and Google Gemini via LangChain LCEL.

For detailed system diagrams and data-flow documentation, see [ARCHITECTURE.md](./ARCHITECTURE.md).

---

## RAG Pipeline Explanation

1. **Ingestion**: Uploaded PDFs are validated, saved under a unique `ObjectId` filename, extracted page-by-page (`PyPDFLoader`), and split into overlapping chunks (`chunk_size=1000`, `chunk_overlap=200`) tagged with `user_id`, `document_id`, `source`, `page`, and `chunk_id`.
2. **Embedding & Indexing**: Non-empty chunks are embedded via `GoogleGenerativeAIEmbeddings` (`models/gemini-embedding-001`) and persisted in ChromaDB.
3. **Retrieval**: Queries filter ChromaDB strictly by `user_id` (and optional `document_ids`), score chunks using normalized distance relevance (`1 / (1 + distance)`), and drop chunks below `RETRIEVAL_SCORE_THRESHOLD` (`0.45`).
4. **Generation (LCEL)**: If no chunks pass the threshold, the chain short-circuits with an explicit abstention message and `citations: []`. Otherwise, retrieved chunks are formatted as untrusted reference context alongside bounded recent history (`MAX_HISTORY_MESSAGES=6`) and sent to `ChatGoogleGenerativeAI` (`gemini-3.5-flash`). Citations are derived strictly from the retrieved chunk metadata.

---

## Project Folder Structure

```text
Documind/
├── .gitignore
├── ARCHITECTURE.md
├── README.md
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py
│   │   ├── database.py
│   │   ├── api/
│   │   │   ├── auth.py
│   │   │   ├── chat.py
│   │   │   ├── deps.py
│   │   │   ├── documents.py
│   │   │   └── health.py
│   │   ├── core/
│   │   │   └── config.py
│   │   ├── models/
│   │   │   ├── conversation.py
│   │   │   ├── document.py
│   │   │   ├── message.py
│   │   │   ├── summary.py
│   │   │   └── user.py
│   │   ├── schemas/
│   │   │   ├── auth.py
│   │   │   ├── chat.py
│   │   │   ├── document.py
│   │   │   └── intelligence.py
│   │   ├── services/
│   │   │   ├── auth_service.py
│   │   │   ├── comparison_service.py
│   │   │   ├── conversation_service.py
│   │   │   ├── document_processing_service.py
│   │   │   ├── embedding_service.py
│   │   │   ├── export_service.py
│   │   │   ├── llm_service.py
│   │   │   ├── pdf_service.py
│   │   │   ├── rag_service.py
│   │   │   ├── retrieval_service.py
│   │   │   ├── suggestion_service.py
│   │   │   ├── summarization_service.py
│   │   │   └── vector_store_service.py
│   │   └── utils/
│   │       └── security.py
│   └── tests/
│       ├── test_auth.py
│       ├── test_documents.py
│       ├── test_intelligence.py
│       ├── test_rag_chat.py
│       └── test_security_audit.py
└── frontend/
    ├── .env.example
    ├── index.html
    ├── package.json
    ├── vite.config.js
    ├── public/
    │   └── favicon.svg
    └── src/
        ├── App.jsx
        ├── index.css
        ├── main.jsx
        ├── components/
        │   ├── chat/
        │   ├── common/
        │   ├── dashboard/
        │   ├── documents/
        │   └── layout/
        ├── context/
        ├── hooks/
        ├── pages/
        ├── routes/
        ├── services/
        └── utils/
```

---

## Screenshots

> Add screenshots to `docs/screenshots/` when capturing live UI previews.

- **Landing Page**: `![DocuMind Landing Page](docs/screenshots/landing.png)` *(Placeholder)*
- **Dashboard**: `![DocuMind Dashboard](docs/screenshots/dashboard.png)` *(Placeholder)*
- **Document Workspace (PDF Viewer + AI Chat + Citations)**: `![DocuMind Workspace](docs/screenshots/workspace.png)` *(Placeholder)*
- **Multi-Document Comparison**: `![DocuMind Comparison](docs/screenshots/compare.png)` *(Placeholder)*
- **Chat History & Export**: `![DocuMind History](docs/screenshots/history.png)` *(Placeholder)*

---

## Prerequisites

- **Python 3.12** (specifically 3.12.x)
- **Node.js 18+** (tested with v22.18.0) and **npm**
- **MongoDB Atlas** cluster (or compatible MongoDB instance)
- **Google Gemini API Key** (from Google AI Studio)

---

## Installation Instructions

### 1. Clone the repository

```bash
git clone <your-repository-url>
cd Documind
```

### 2. Backend Setup (`backend/`)

**Windows (PowerShell):**

```powershell
cd backend
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

**macOS / Linux:**

```bash
cd backend
python3.12 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### 3. Frontend Setup (`frontend/`)

```bash
cd frontend
npm install
cp .env.example .env   # Windows PowerShell: Copy-Item .env.example .env
```

---

## Environment Variable Setup

### Backend (`backend/.env`)

Never commit `.env` files to Git (already ignored by `.gitignore`).

| Variable | Default / Example | Required | Description |
| --- | --- | --- | --- |
| `APP_NAME` | `DocuMind API` | No | FastAPI application title |
| `APP_VERSION` | `0.1.0` | No | API version |
| `ENVIRONMENT` | `development` | No | `development` or `production` |
| `HOST` | `127.0.0.1` | No | Server bind host |
| `PORT` | `8000` | No | Server bind port |
| `FRONTEND_ORIGIN` | `http://localhost:5173` | Yes | Primary frontend origin for CORS |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Yes | Comma-separated allowed CORS origins |
| `MONGODB_URI` | `mongodb+srv://...` | Yes | MongoDB Atlas connection string |
| `MONGODB_DATABASE` | `documind` | Yes | MongoDB database name |
| `JWT_SECRET_KEY` | *(random 32+ byte string)* | Yes | Secret for signing JWTs (`python -c "import secrets; print(secrets.token_urlsafe(32))"`) |
| `JWT_ALGORITHM` | `HS256` | No | Allowed: `HS256/384/512`, `RS*`, `ES*` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | No | JWT expiration in minutes |
| `GOOGLE_API_KEY` | *(AI Studio key)* | Yes | Google Gemini API key |
| `GEMINI_EMBEDDING_MODEL` | `models/gemini-embedding-001` | No | Gemini embedding model |
| `GEMINI_CHAT_MODEL` | `gemini-3.5-flash` | No | Gemini chat model |
| `GEMINI_TEMPERATURE` | `0.2` | No | Sampling temperature |
| `LLM_REQUEST_TIMEOUT_SECONDS` | `60.0` | No | Timeout for Gemini chat requests |
| `RETRIEVAL_TOP_K` | `4` | No | Default chunks retrieved per query |
| `RETRIEVAL_SCORE_THRESHOLD` | `0.45` | No | Minimum relevance score in `(0, 1]` (`0` disables) |
| `MAX_HISTORY_MESSAGES` | `6` | No | Max prior messages sent for follow-up context |
| `SUMMARY_GROUP_CHAR_LIMIT` | `8000` | No | Character budget per map-reduce batch |
| `COMPARE_MAX_DOCUMENTS` | `5` | No | Max documents allowed per comparison |
| `COMPARE_CHUNKS_PER_DOC` | `4` | No | Chunks retrieved per document in comparison |
| `DEFAULT_SUGGESTED_QUESTIONS` | `5` | No | Default suggested question count |
| `CHROMA_PERSIST_DIRECTORY` | `./chroma_db` | No | Local ChromaDB storage directory |
| `CHROMA_COLLECTION_NAME` | `documind_documents` | No | ChromaDB collection name |
| `UPLOAD_DIR` | `./uploads` | No | Local PDF storage directory |
| `MAX_UPLOAD_SIZE_MB` | `20` | No | Maximum PDF upload size (MB) |
| `CHUNK_SIZE` | `1000` | No | Text splitter chunk size |
| `CHUNK_OVERLAP` | `200` | No | Text splitter overlap size |

### Frontend (`frontend/.env`)

| Variable | Example | Description |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000/api` | Base URL of the FastAPI backend API |

---

## Startup Instructions

### Run Backend Locally

```powershell
cd backend
.\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- API Health: `http://127.0.0.1:8000/api/health`
- Interactive Swagger Docs: `http://127.0.0.1:8000/docs`

### Run Frontend Locally (separate terminal)

```bash
cd frontend
npm run dev
```

- Local Web App: `http://localhost:5173`

---

## Testing Instructions

### Backend Tests

From `backend/` with `venv` activated:

```bash
# Run unit, API, and security tests (no external API keys required)
python -m unittest tests.test_auth.AuthAPITestCase tests.test_documents.PDFAndEmbeddingUnitTests tests.test_documents.ChromaPersistenceAndIsolationTests tests.test_documents.DocumentAPITests tests.test_rag_chat.LLMAndRetrievalUnitTests tests.test_rag_chat.ChatAPITests tests.test_intelligence.Phase5IntelligenceTests tests.test_security_audit.SecurityAndReliabilityAuditTests -v

# Run full suite including live MongoDB Atlas & Gemini integration tests (requires .env credentials)
python -m unittest discover -s tests -v
```

### Frontend Lint & Production Build

From `frontend/`:

```bash
npm run lint
npm run build
```

---

## API Overview

| Group | Method & Path | Description |
| --- | --- | --- |
| Health | `GET /api/health` | Service health check |
| Auth | `POST /api/auth/register` | Create user account (Argon2 hash) |
| Auth | `POST /api/auth/login` | Authenticate & return Bearer JWT |
| Auth | `GET /api/auth/me` | Return authenticated user profile |
| Documents | `POST /api/documents/upload` | Upload, parse, chunk, embed & index PDF |
| Documents | `GET /api/documents` | List user's uploaded documents |
| Documents | `GET /api/documents/{document_id}` | Fetch owned document metadata |
| Documents | `GET /api/documents/{document_id}/file` | Stream owned PDF for viewer |
| Documents | `DELETE /api/documents/{document_id}` | Delete PDF, MongoDB record, summary & vectors |
| Intelligence | `POST /api/documents/{document_id}/summarize` | Generate or return cached summary |
| Intelligence | `GET /api/documents/{document_id}/summary` | Retrieve cached summary |
| Intelligence | `POST /api/documents/{document_id}/export-summary` | Export cached summary (`.pdf` / `.txt`) |
| Intelligence | `POST /api/documents/compare` | Compare 2–5 owned documents with citations |
| Intelligence | `GET /api/documents/{document_id}/suggested-questions` | Generate content-grounded questions |
| Chat | `POST /api/chat/ask` | Ask single/multi-doc RAG question |
| Chat | `GET /api/chat/conversations` | List user's conversations |
| Chat | `GET /api/chat/conversations/{conversation_id}` | Get conversation messages & citations |
| Chat | `DELETE /api/chat/conversations/{conversation_id}` | Delete conversation & its messages |
| Chat | `POST /api/chat/conversations/{conversation_id}/export` | Export conversation (`.pdf` / `.txt`) |

---

## Deployment Preparation Notes

DocuMind is structured for deployment with separate frontend static hosting and backend API hosting, subject to the following persistence requirements:

1. **Frontend (`frontend/`)**: Build static assets with `npm run build` (`dist/`), configure `VITE_API_BASE_URL` to your production HTTPS API URL (`https://api.yourdomain.com/api`), and enable SPA fallback routing (`/* -> /index.html`).
2. **Backend (`backend/`)**: Run with `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` (single worker if using embedded local ChromaDB SQLite, or switch to Chroma client-server mode for multi-worker scaling). Set `ENVIRONMENT=production`, a strong `JWT_SECRET_KEY`, and strict `FRONTEND_ORIGIN` / `CORS_ORIGINS`.
3. **MongoDB Atlas**: Already cloud-hosted and persistent; ensure production server outbound IPs are allowed in Atlas Network Access.
4. **Persistent Storage Warning (ChromaDB & PDFs)**: **Do not deploy embedded `CHROMA_PERSIST_DIRECTORY` or local `UPLOAD_DIR` onto an ephemeral container filesystem** (e.g., standard free dynos/serverless containers) without persistent storage—files and vector indexes will be wiped on redeploy/restart. Attach a persistent disk volume (e.g., Render Disk / Railway Volume / AWS EBS) or migrate PDF storage to S3/GCS and vector search to a dedicated Chroma server or managed vector database.

---

## Known Limitations

- **Scanned / Image-Only PDFs**: `PyPDFLoader` extracts embedded text layers; image-only scanned PDFs without OCR text are rejected (`422`).
- **MVP Token Storage**: Frontend stores the JWT in `localStorage` for reload persistence; production hardening should migrate to `HttpOnly; Secure; SameSite=Lax` cookies.
- **No API Rate Limiting**: Request throttling/rate limiting is not yet enforced at the FastAPI layer and should be configured at the reverse proxy or middleware before public launch.
- **Interactive Browser Verification**: Chrome DevTools UI click-through could not run automatically because Chrome remote debugging was unavailable in the test environment (all SPA routes, lint, build, and live HTTP E2E flows were verified).

---

## Future Improvements

- Migrate PDF storage from local `UPLOAD_DIR` to S3 / Google Cloud Storage and ChromaDB to client-server or managed vector storage.
- Add OCR fallback (e.g., Tesseract / Document AI) for scanned PDFs.
- Add server-side rate limiting and `HttpOnly` refresh-token cookies.
- Add streaming token responses (SSE) for AI chat answers.
