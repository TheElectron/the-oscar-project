# The Oscar Project

A local-first, RAG-powered AI assistant for querying all editions of the Academy Awards ceremony. Ask anything about nominees, winners, categories, or trends — answered by a small language model running entirely on your machine, no GPU required.

---

## Project Status

| Phase | Description | Status |
|---|---|---|
| 1 | Environment & Infrastructure | ✅ Complete |
| 2 | Data Collection & Preparation | ⏸ Postponed — replaced by admin file manager |
| 3 | RAG Pipeline + Admin File Manager | ✅ Complete |
| 4 | RAG Pipeline — Query Chain | ✅ Complete |
| 5 | Backend API | ✅ Complete |
| 6 | Frontend Chat UI | ✅ Complete |
| 7 | Integration & Testing | ✅ Complete |
| 8 | Polish, Admin Portal & Documentation | ✅ Complete |

---

## Stack

### Backend

| Component | Technology | Version |
|---|---|---|
| API framework | FastAPI | 0.135.3 |
| ASGI server | Uvicorn | 0.44.0 |
| Configuration | pydantic-settings | 2.13.1 |
| RAG framework | LangChain | 1.2.15 |
| LLM integration | langchain-ollama | 1.1.0 |
| Vector store integration | langchain-chroma | 1.1.0 |
| Vector database | ChromaDB | 1.5.7 |
| Document loaders | langchain-community | 0.4.1 |
| HTTP client | httpx | 0.28.1 |
| PDF support | pypdf | 6.10.0 |
| Markdown support | unstructured | 0.17.2 |
| File uploads | python-multipart | 0.0.26 |

### Frontend

| Component | Technology |
|---|---|
| UI framework | React 19 + TypeScript |
| Build tool | Vite 8 |
| Routing | React Router v7 |
| Styling | Plain CSS with custom properties |

### Infrastructure

| Component | Technology |
|---|---|
| Containerisation | Docker + Compose |
| LLM runtime | Ollama (llama.cpp backend) |
| LLM model | `llama3.2:3b` (default) |
| Embedding model | `embeddinggemma` |
| Model pool | `llama3.2:3b`, `gemma3:1b`, `phi3.5:3.8b` |

---

## Prerequisites

### Docker (recommended)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) or Docker Engine + Compose plugin

### Manual
- [Ollama](https://ollama.com) installed and running (`ollama serve`)
- Python 3.11+
- Node.js 18+

---

## Setup

### Docker (recommended)

```bash
cp .env.example .env   # edit ADMIN_PASSWORD and other settings if needed
docker compose up --build
docker compose --profile tunnel up --build
```

On first run, the backend entrypoint pulls all models in `MODEL_POOL` before starting — this takes several minutes depending on connection speed. Subsequent starts are fast because model files are cached in the `ollama_data` Docker volume.

The chat interface is at `http://localhost:5173`.  
The admin portal is at `http://localhost:5173/admin` (default password: `oscar`).  
Interactive API docs are at `http://localhost:8000/docs`.

#### Docker workflow reference

| Situation | Command |
|---|---|
| First start, or after code changes | `docker compose up --build` |
| Restart without code changes | `docker compose down && docker compose up` |
| Quick restart (keeps containers) | `docker compose restart` |
| Stop without removing containers | `docker compose stop` |
| Resume stopped containers | `docker compose start` |

> **Never run `docker compose down -v`** unless you want to delete the downloaded Ollama models and re-pull everything from scratch. The `-v` flag removes named volumes, including `ollama_data`.

What each command removes:

| | `stop` | `down` | `down -v` |
|---|---|---|---|
| Stops containers | ✅ | ✅ | ✅ |
| Removes containers | ❌ | ✅ | ✅ |
| Removes images | ❌ | ❌ | ❌ |
| Removes `ollama_data` volume (models) | ❌ | ❌ | ✅ ⚠️ |

---

### Manual setup

#### 1. Pull Ollama models

```bash
ollama pull llama3.2:3b
ollama pull embeddinggemma
```

#### 2. Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env           # edit ADMIN_PASSWORD and other settings if needed
uvicorn app.main:app --reload --port 8000
```

#### 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

The chat interface is at `http://localhost:5173`.  
The admin portal is at `http://localhost:5173/admin` (default password: `oscar`).  
Interactive API docs are at `http://localhost:8000/docs`.

---

## Environment Variables

Defined in `backend/.env` (copy from `.env.example`):

| Variable | Default | Description |
|---|---|---|
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama API URL |
| `OLLAMA_LLM_MODEL` | `llama3.2:3b` | Default LLM model at startup |
| `OLLAMA_EMBED_MODEL` | `embeddinggemma` | Default embedding model at startup |
| `CHROMA_PERSIST_DIR` | `./data/chromadb` | Where ChromaDB stores vectors on disk |
| `CHROMA_COLLECTION_NAME` | `oscar_docs` | ChromaDB collection name |
| `FRONTEND_ORIGIN` | `http://localhost:5173` | Allowed CORS origin |
| `ADMIN_PASSWORD` | `oscar` | Admin portal password — change before exposing to a network |

---

## API Endpoints

### Public

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Returns Ollama status and active model names |
| `POST` | `/query` | Submit a question; streams answer tokens via SSE |
| `POST` | `/feedback` | Submit a thumbs-up / thumbs-down rating |
| `GET` | `/feedback` | Retrieve all stored feedback entries |

`POST /query` body:
```json
{ "question": "Who won Best Picture in 1994?", "use_rag": true }
```

SSE event protocol:
```
event: sources
data: [{"source_file": "oscars.csv", "chunk_index": 4}, ...]

data: The winner was...

data: [DONE]
```

### Admin (requires `Authorization: Bearer <token>`)

| Method | Path | Description |
|---|---|---|
| `POST` | `/admin/auth/login` | Exchange password for Bearer token |
| `GET` | `/admin/status` | Ollama latency, disk usage, RAM, uptime |
| `GET` | `/admin/models` | List models available in Ollama |
| `POST` | `/admin/models/pull` | Pull a new model from Ollama registry |
| `POST` | `/admin/models/set` | Switch active LLM or embed model at runtime (with inference probe) |
| `POST` | `/admin/files/upload` | Upload files for ingestion (CSV, TXT, PDF, JSON, MD) |
| `GET` | `/admin/files` | List uploaded files with size, date, ingestion status, chunk count |
| `DELETE` | `/admin/files/{filename}` | Delete a file and remove its vectors from ChromaDB |
| `POST` | `/admin/ingest` | Ingest pending files; `filename` for single-file mode, `force` to re-ingest |
| `GET` | `/admin/documents` | List indexed documents with chunk counts |
| `DELETE` | `/admin/chromadb/reset` | Wipe the entire ChromaDB collection |

---

## Performance (CPU-only baseline)

Measured on Intel i7-7500U (dual-core, no GPU), `llama3.2:3b`:

| Query type | End-to-end time | First token |
|---|---|---|
| Factual / open-ended | ~65–86 seconds | ~5 seconds |
| Oversized input (>200 words of context) | ~130 seconds | ~5 seconds |

Streaming masks the latency — users see the first tokens within seconds while the full answer builds up. The bottleneck is LLM inference, not retrieval. Reducing top-k from 5 to 3 has no measurable impact. A GPU or modern CPU would improve times linearly.

---

## Concepts Applied

### Retrieval-Augmented Generation (RAG)
User questions are answered in two stages rather than relying solely on the LLM's parametric knowledge:
1. **Retrieval** — the question is embedded and used to find the top-5 most semantically similar document chunks from ChromaDB.
2. **Summarization** — the retrieved chunks are condensed into a focused context block by a Summarizer LLM call, reducing token count and noise before the main generation step.
3. **Generation** — the Main LLM call produces the final answer from the summarized context.

This pattern grounds responses in the operator-provided Oscar data, reducing hallucination and enabling answers about events that post-date the model's training cutoff.

### LangChain Expression Language (LCEL)
Chains are composed with the `|` pipe operator (`prompt | llm | parser`), making the pipeline declarative and easy to swap components. The Summarizer and Main chains both use `ChatOllama` with `StrOutputParser`, differentiated only by their prompt templates.

### Server-Sent Events (SSE) streaming
`POST /query` returns a `StreamingResponse` with `media_type="text/event-stream"`. The frontend consumes it with `fetch` + `ReadableStream`, rendering tokens as they arrive. Three named event types are used: `sources` (JSON array, emitted first), unnamed data frames (answer tokens), and `[DONE]` (end-of-stream sentinel). Errors are sent as `event: error` frames, keeping the stream protocol clean even on failure.

### Singleton with `@lru_cache`
`get_vector_store()` uses `@lru_cache(maxsize=1)` to create the ChromaDB connection once and reuse it across all requests. When the embed model changes or the collection is reset, `get_vector_store.cache_clear()` is called to force re-initialisation on the next request.

### Runtime mutable configuration
`RuntimeConfig` is a plain Python singleton (`runtime = RuntimeConfig()`) that holds the currently active LLM and embed model names. `POST /admin/models/set` mutates it in place; `get_llm()` and `get_embeddings()` read from it on every invocation. This allows model switching without a server restart.

### FastAPI dependency injection
`require_admin` is a FastAPI dependency that validates the Bearer token using `Depends()`. Adding it to the admin router's `dependencies=[...]` list protects all routes uniformly, without repeating auth logic in each handler.

### Bearer token authentication
The admin password is never sent after login. `POST /admin/auth/login` validates the plaintext password and returns `SHA-256(password)` as the Bearer token. The frontend stores it in `sessionStorage` (cleared when the tab closes) and sends it on every admin request via `Authorization: Bearer <token>`. The server recomputes `SHA-256(config.admin_password)` on each request to compare — no token store needed.

### Model inference probe
Before committing a model switch, `POST /admin/models/set` sends a minimal one-token generation request to Ollama. A model that crashes the llama runner returns HTTP 500 almost immediately; the endpoint rejects the switch and returns an error. A timeout (30 s) is treated as success — a slow model is not a broken model.

### Background tasks for ingestion
`POST /admin/ingest` uses FastAPI's `BackgroundTasks` to run the ingestion pipeline after the HTTP response is sent. This prevents the long-running embedding process from blocking the request. The frontend polls for status changes via delayed `fetchAll()` calls.

### Deterministic document IDs
Each chunk's ChromaDB ID is `MD5("{filename}::{chunk_index}")`. This makes ingestion idempotent — re-ingesting the same file with `force=True` produces the same IDs, so `store.add_documents(..., ids=ids)` overwrites rather than duplicates. Deleting by filename uses a metadata filter (`where={"source_file": filename}`).

### Structured logging with rotation
`logging.RotatingFileHandler` writes to `logs/oscar_project.log` with a 5 MB cap and 5 backup files. A FastAPI HTTP middleware logs every request with method, path, status code, and latency. Noisy third-party loggers (`httpx`, `chromadb`, `langchain`) are quietened to WARNING.

### CSS custom properties for theming
All colours are defined as CSS variables (e.g. `--bg`, `--accent`, `--error`) in `:root` with a `@media (prefers-color-scheme: dark)` override block. Components reference only the variables, so light/dark mode is handled entirely in one place with zero JavaScript.

---

## Technical Decisions

### Single model for two LLM roles
The Summarizer and Main roles both use `ChatOllama` with `runtime.llm_model`. On CPU-only hardware, loading two separate models would exhaust RAM. Differentiation is by system prompt alone. The model is kept resident in Ollama between calls, so only the first request incurs model-load latency.

### `llama3.2:3b` as the default model
`gemma2:2b` was the original plan but crashes on the target hardware (llama runner segfault, Ollama v0.18.3 / i7-7500U). `llama3.2:3b` runs stably on the same machine. The active model is configurable via `OLLAMA_LLM_MODEL` in `.env` and switchable at runtime from the admin portal — no code change required.

### `embeddinggemma` for embeddings
A Gemma-family embedding model that produces dense vectors for semantic similarity search. Kept separate from the LLM so each can be swapped independently. Switching the embed model invalidates existing ChromaDB vectors; the admin UI warns you and prompts a reset + re-ingestion.

### ChromaDB in embedded mode
No separate database process. ChromaDB persists vectors to disk at `./data/chromadb`, making the full stack runnable with a single `uvicorn` command. The collection is accessed through a cached singleton and can be wiped from the admin portal.

### RAG toggle
The chat UI includes a `RAG ON / RAG OFF` button. When off, the backend skips retrieval and summarization entirely (`DIRECT_PROMPT` → `astream()`), answering from the model's own knowledge. Useful for direct A/B comparison between the grounded and ungrounded modes.

### Data quality is the operator's responsibility
Files are uploaded via the admin file manager and ingested as-is. The pipeline does not validate, clean, or deduplicate source data. For best results:
- **Complete**: cover all Oscar editions and categories you want answered
- **Consistent**: uniform field names and UTF-8 encoding across files
- **Deduplicated**: the same record ingested twice produces duplicate chunks and may skew retrieval rankings

### FastAPI over Flask
Native `async`/`await` is required for non-blocking token streaming via `StreamingResponse`. Flask is synchronous by default and would require additional WSGI/ASGI adapter work.

---

## Project Structure

```
the-oscar-project/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app, CORS, HTTP logging middleware
│   │   ├── core/
│   │   │   ├── config.py            # pydantic-settings: reads .env
│   │   │   ├── auth.py              # Bearer token dependency (SHA-256)
│   │   │   ├── runtime.py           # Mutable active-model singleton
│   │   │   └── logging.py           # RotatingFileHandler + console setup
│   │   ├── api/
│   │   │   └── routes/
│   │   │       ├── health.py        # GET /health — Ollama status + active models
│   │   │       ├── query.py         # POST /query — streaming SSE, use_rag flag
│   │   │       ├── feedback.py      # POST/GET /feedback — JSONL storage
│   │   │       └── admin.py         # /admin/* — auth, status, files, ingest, models
│   │   └── rag/
│   │       ├── store.py             # ChromaDB singleton (@lru_cache) + reset
│   │       ├── ingestion.py         # Loaders, chunking, deterministic IDs, delete
│   │       └── chain.py             # LCEL chains, SSE streaming, RAG/direct modes
│   ├── data/
│   │   ├── uploads/                 # Raw files uploaded via admin file manager
│   │   ├── chromadb/                # ChromaDB persistent vector storage
│   │   └── feedback.jsonl           # User ratings (one JSON object per line)
│   ├── logs/
│   │   └── oscar_project.log        # Rotating backend logs (5 MB × 5 files)
│   ├── .env                         # Local config (not committed)
│   ├── .env.example                 # Config template
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── App.tsx                  # React Router: /, /admin, /admin/login
│   │   ├── api.ts                   # API_BASE constant
│   │   ├── auth.ts                  # sessionStorage token helpers
│   │   ├── components/
│   │   │   └── RequireAuth.tsx      # Redirects to /admin/login if no token
│   │   ├── pages/
│   │   │   ├── ChatPage.tsx         # Chat: streaming, RAG toggle, model chip, feedback
│   │   │   ├── ChatPage.css
│   │   │   ├── AdminPage.tsx        # Admin: status, file manager, models, feedback
│   │   │   ├── AdminPage.css
│   │   │   ├── LoginPage.tsx        # Password form → /admin on success
│   │   │   └── LoginPage.css
│   │   └── index.css                # CSS custom properties, light/dark mode
│   └── package.json
├── roadmap.md
└── README.md
```

---

## Future Considerations

- **Conversation memory** — maintain multi-turn context for follow-up questions
- **Hybrid search** — combine semantic (vector) + keyword (BM25) search for better factual recall
- **Reranking** — add a cross-encoder step between retrieval and summarization
- **Data pipeline** — automate ingestion of new Oscar ceremony data each year
- **`setup.sh`** — one-command local setup script
- **Model upgrade path** — larger model when better hardware is available; the runtime switching mechanism is already in place
