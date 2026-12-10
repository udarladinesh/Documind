# DocuMind — System Architecture

This document describes the actual implemented architecture of DocuMind across Phases 1–8.

---

## 1. High-Level System Overview

```mermaid
flowchart LR
    User["User Browser (React 19 + Vite + Tailwind)"] -->|HTTPS / Bearer JWT| API["FastAPI Backend (Python 3.12)"]
    API -->|PyMongo Async| Atlas["MongoDB Atlas<br/>(users, documents, document_summaries,<br/>conversations, messages)"]
    API -->|LangChain Chroma| Chroma["ChromaDB Persistent Store<br/>(chunk text, vectors, metadata)"]
    API -->|Local Disk / Volume| Disk["Uploaded PDFs<br/>(UPLOAD_DIR/{doc_id}.pdf)"]
    API -->|Google GenAI API| Gemini["Google Gemini<br/>(gemini-embedding-001 & gemini-3.5-flash)"]
```

---

## 2. Frontend-to-Backend Communication

- All HTTP requests pass through [apiClient.js](file:///c:/Users/Nitika/Downloads/Documind/frontend/src/services/apiClient.js), configured via `VITE_API_BASE_URL` (normalized to end with `/api`).
- Domain modules ([authService.js](file:///c:/Users/Nitika/Downloads/Documind/frontend/src/services/authService.js), [documentService.js](file:///c:/Users/Nitika/Downloads/Documind/frontend/src/services/documentService.js), [chatService.js](file:///c:/Users/Nitika/Downloads/Documind/frontend/src/services/chatService.js)) wrap endpoint calls so UI components never construct raw URLs or headers.
- `apiRequest` and `apiBlobRequest` attach `Authorization: Bearer <token>`, enforce `AbortController` timeouts (`30s` default, `90s` for AI/export routes), and trigger a centralized `onUnauthorized` handler on `401` responses.
- `apiUploadWithProgress` uses `XMLHttpRequest` (`120s` timeout) to stream multipart upload progress percentages to [UploadDropzone.jsx](file:///c:/Users/Nitika/Downloads/Documind/frontend/src/components/documents/UploadDropzone.jsx).
- Route-level `React.lazy` code splitting in [App.jsx](file:///c:/Users/Nitika/Downloads/Documind/frontend/src/App.jsx) and vendor chunking in [vite.config.js](file:///c:/Users/Nitika/Downloads/Documind/frontend/vite.config.js) isolate `react-pdf` / `pdfjs-dist` into an on-demand `pdf-vendor` chunk.

---

## 3. Authentication & JWT Flow

```mermaid
sequenceDiagram
    participant B as Browser (React)
    participant F as FastAPI (/api/auth/*)
    participant M as MongoDB (users)

    B->>F: POST /api/auth/register {name, email, password}
    F->>F: Normalize email + Hash password (Argon2)
    F->>M: Insert user (unique email index)
    F-->>B: 201 UserResponse (no hashed_password)

    B->>F: POST /api/auth/login {email, password}
    F->>M: Lookup normalized email
    F->>F: Verify Argon2 hash + Sign PyJWT (sub, iat, exp, type=access)
    F-->>B: 200 {access_token, token_type: "bearer"}

    B->>F: GET /api/auth/me (Authorization: Bearer <token>)
    F->>F: Validate signature, safe algorithm allowlist, exp & sub
    F->>M: Fetch user by ObjectId(sub)
    F-->>B: 200 UserResponse
```

- Password hashing uses `pwdlib` with `Argon2Hasher` ([security.py](file:///c:/Users/Nitika/Downloads/Documind/backend/app/utils/security.py)).
- JWT signing/verification uses `PyJWT`, enforcing an explicit safe-algorithm allowlist (`HS256/384/512`, `RS*`, `ES*`), rejecting `"none"`, and requiring `sub` and `exp`.
- FastAPI's `get_current_user` dependency ([auth.py](file:///c:/Users/Nitika/Downloads/Documind/backend/app/api/auth.py)) resolves the authenticated user from MongoDB and returns `401 Unauthorized` for missing, invalid, or expired tokens.
- Frontend stores the JWT in `localStorage` (`documind_access_token`) for MVP persistence across reloads and clears it on explicit logout or any `401` response.

---

## 4. PDF Upload, Extraction, Chunking & Embedding Pipeline

```mermaid
flowchart TD
    Upload["POST /api/documents/upload"] --> Validate["PDFService.read_and_validate_upload<br/>(.pdf ext, MIME, <= 20 MB, %PDF- header)"]
    Validate --> MetaInit["Insert MongoDB document<br/>status = PROCESSING"]
    MetaInit --> SaveDisk["Save to UPLOAD_DIR/{document_id}.pdf<br/>(resolve().is_relative_to guard)"]
    SaveDisk --> Extract["PyPDFLoader(mode='page')<br/>Extract non-empty pages, preserve page numbers"]
    Extract --> Split["RecursiveCharacterTextSplitter<br/>(chunk_size=1000, chunk_overlap=200)"]
    Split --> Embed["EmbeddingService.aembed_texts<br/>(models/gemini-embedding-001)"]
    Embed --> Store["VectorStoreService.add_document_chunks<br/>Upsert to ChromaDB"]
    Store --> Complete["Update MongoDB document<br/>status = COMPLETED, total_pages, total_chunks"]
    Extract -.->|Error| Rollback["Cleanup Chroma vectors + PDF file<br/>Update status = FAILED"]
    Split -.->|Error| Rollback
    Embed -.->|Error| Rollback
    Store -.->|Error| Rollback
```

- Every chunk receives deterministic ID `{document_id}_chunk_{chunk_index}` and flat metadata: `chunk_id`, `document_id`, `user_id`, `source` (original filename), `page` (1-based), `chunk_index`, and `start_index`.
- Document deletion (`DELETE /api/documents/{document_id}`) enforces ownership (`403` cross-user) and removes ChromaDB chunks, the stored PDF file, the MongoDB `documents` record, and any cached `document_summaries` record.

---

## 5. ChromaDB Storage, Retrieval & LangChain LCEL RAG Chain

```mermaid
flowchart LR
    Q["User Question + Recent History"] --> QueryBuild["build_retrieval_query<br/>(Enrich follow-up with recent user turns)"]
    QueryBuild --> Ret["Retriever (_ScoreFilteredRetriever / _MultiDocumentRetriever)<br/>Filter: user_id == current_user.id (+ optional document_ids)"]
    Ret -->|relevance >= RETRIEVAL_SCORE_THRESHOLD| Branch{"docs empty?"}
    Branch -->|Yes| Abstain["Return NO_ANSWER_MESSAGE<br/>citations = []"]
    Branch -->|No| Format["format_documents_for_context<br/>([Excerpt i | file | page | document_id])"]
    Format --> Prompt["RAG_PROMPT_TEMPLATE<br/>(Untrusted-data instruction + MessagesPlaceholder)"]
    Prompt --> LLM["ChatGoogleGenerativeAI<br/>(gemini-3.5-flash, request_timeout=60s)"]
    LLM --> Parse["StrOutputParser()"]
    Parse --> Cite["extract_citations(docs)<br/>(Deduplicated by document_id + page)"]
```

- **User-Level Isolation**: `RetrievalService.validate_document_ids` checks MongoDB ownership (`403` for other users, `404` for missing, `422` for unready documents) before retrieval. ChromaDB queries always include `{"user_id": {"$eq": user_id}}`.
- **Multi-Document Balancing**: When multiple `document_ids` are provided, `_MultiDocumentRetriever` queries each document's retriever and merges chunks round-robin so every selected document is represented.
- **Relevance Filtering**: `_ScoreFilteredRetriever` computes `1.0 / (1.0 + distance)` and drops chunks below `RETRIEVAL_SCORE_THRESHOLD` (`0.45` default).
- **Citations**: Extracted strictly from retrieved ChromaDB chunk metadata (`document_id`, `source`, `page`, `chunk_id`, `snippet`) and deduplicated by `(document_id, page)`—never generated by the LLM.

---

## 6. Conversation Persistence & Follow-Up Questions

- Stored across MongoDB `conversations` (`id`, `user_id`, `title`, `created_at`, `updated_at`) and `messages` (`id`, `conversation_id`, `user_id`, `role`, `content`, `citations`, `created_at`) in [conversation_service.py](file:///c:/Users/Nitika/Downloads/Documind/backend/app/services/conversation_service.py).
- When `conversation_id` is supplied to `POST /api/chat/ask`, ownership is verified and only the latest `MAX_HISTORY_MESSAGES` (`6`) messages are loaded into `MessagesPlaceholder("chat_history")`. The prompt instructs Gemini to use history solely to resolve follow-up references, not as authoritative document evidence.

---

## 7. Summarization, Comparison, Suggestions & Exports

- **Summarization** ([summarization_service.py](file:///c:/Users/Nitika/Downloads/Documind/backend/app/services/summarization_service.py)):
  - Loads pages from the stored PDF (with ChromaDB chunk fallback) and batches them up to `SUMMARY_GROUP_CHAR_LIMIT` (`8000` chars) without truncating oversized pages.
  - Uses single-pass JSON generation for 1 batch or concurrent bounded map + recursive hierarchical reduce (`strategy="map_reduce"`) for large documents.
  - Caches results in MongoDB `document_summaries` (unique index on `(user_id, document_id)`). `POST /summarize` returns cached summaries (`cached=true`) unless `force_refresh=true`.
- **Comparison** ([comparison_service.py](file:///c:/Users/Nitika/Downloads/Documind/backend/app/services/comparison_service.py)):
  - Validates ownership and `COMPLETED` status of 2–5 documents, retrieves `COMPARE_CHUNKS_PER_DOC` (`4`) chunks per document (semantic when `focus_topic` is given, evenly spaced otherwise), and maps `supporting_chunk_ids` strictly against the retrieved chunk lookup table.
- **Suggested Questions** ([suggestion_service.py](file:///c:/Users/Nitika/Downloads/Documind/backend/app/services/suggestion_service.py)):
  - Samples up to 6 representative chunks from ChromaDB and generates `1–10` grounded questions.
- **Exports** ([export_service.py](file:///c:/Users/Nitika/Downloads/Documind/backend/app/services/export_service.py)):
  - Renders cached summaries or full conversations (with timestamps and citations) as UTF-8 `.txt` or `fpdf2` `.pdf` into isolated temporary files, streams via `FileResponse`, and deletes temp files via Starlette `BackgroundTask`.

---

## 8. Deployment Architecture & Persistence Strategy

- **Stateless Frontend**: Built via `npm run build` (`frontend/dist/`) and served by any CDN/static host with SPA fallback routing.
- **FastAPI Backend**: Deployed behind HTTPS reverse proxy (`uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` when using embedded local ChromaDB).
- **Persistent vs Ephemeral Storage**:
  - **MongoDB Atlas** provides managed cloud persistence for all metadata, users, summaries, and conversations.
  - **ChromaDB (`CHROMA_PERSIST_DIRECTORY`) and Uploaded PDFs (`UPLOAD_DIR`)** currently reside on the backend filesystem; in production they **must** be backed by a persistent disk volume or migrated to object storage (S3/GCS) + a dedicated Chroma server / managed vector store.
