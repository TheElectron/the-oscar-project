# The Oscar Project — Roadmap

A local-first, RAG-powered AI assistant for querying all editions of the Academy Awards.

**Stack:** React + Vite · FastAPI · LangChain · ChromaDB · Ollama · Docker

---

## Phase 1 — Environment & Infrastructure Setup ✅

> Goal: every tool installed, services running, "hello world" end-to-end.

- [x] Install and configure Ollama locally — **v0.18.3**
- [x] Pull LLM model `gemma2:2b` and embedding model `embeddinggemma`
- [x] Verify Ollama API responds correctly on `localhost:11434`
- [x] Scaffold backend project structure (FastAPI + Python 3.12 virtual environment)
  - Admin area included: `/admin/status`, `/admin/models`, `/admin/models/pull`, `/admin/documents`, `/admin/ingest`, `/admin/chromadb/reset`
- [x] Scaffold frontend project (Vite 8 + React + TypeScript)
- [x] Confirm frontend ↔ backend communication (`GET /health` returns Ollama + model status)

---

## Phase 2 — Data Collection & Preparation ⏸ Postponed

> Replaced by the admin file manager (Phase 3). Data preparation is the operator's responsibility — files are uploaded directly via the admin panel and ingested into the RAG pipeline. This phase may be revisited if automated data validation or enrichment is needed post-MVP.

---

## Phase 3 — RAG Pipeline + Admin File Manager ✅

> Goal: Oscar data fully indexed in ChromaDB via an admin file manager, and retrievable by semantic search.

**File Manager (Admin UI — backend routes)**
- [x] `POST /admin/files/upload` — upload one or more files (CSV, TXT, PDF, JSON, Markdown)
- [x] `GET /admin/files` — list uploaded files with metadata (name, size, upload date, ingestion status)
- [x] `DELETE /admin/files/{filename}` — delete a file and remove its documents from ChromaDB

**Ingestion Pipeline**
- [x] Set up ChromaDB in embedded mode (persistent at `./data/chromadb`)
- [x] Implement document loaders for supported file types (LangChain community loaders)
- [x] Define chunking strategy: `RecursiveCharacterTextSplitter` (chunk_size=800, overlap=100) with metadata tagging (source file, chunk index)
- [x] Generate embeddings using `embeddinggemma` via Ollama
- [x] `POST /admin/ingest` — trigger ingestion of uploaded files (supports `force` flag for re-ingestion, runs in background)
- [x] `GET /admin/documents` — list all indexed files with chunk counts
- [x] `DELETE /admin/chromadb/reset` — wipe the entire ChromaDB collection
- [x] Retrieval smoke test: query "Best Picture winner 1994" returned Schindler's List as top result ✓

---

## Phase 4 — RAG Pipeline (Query) ✅

> Goal: a working retrieval-augmented query chain using a single Ollama model for both roles.

- [x] Implement the **Summarizer** chain: compress retrieved chunks into a concise context window
- [x] Implement the **Main** chain: generate a final answer from the summarized context + user question
- [x] Wire Summarizer → Main into a single LCEL pipeline with shared `llama3.2:3b` instance
- [x] Enable LangChain streaming (`astream()`) for token-by-token SSE output
- [x] Add prompt templates for both roles (tuned for Oscar domain)
- [x] Run manual query tests:
  - Factual: "Who won Best Picture in 1994?" → Schindler's List ✓
  - Comparative: "Which director has won the most Oscars?" → correctly deferred to context limits ✓
  - Open-ended: "Most controversial Oscar decisions?" → 2017 envelope mix-up + 1937 impostor incident ✓

> **Note:** `gemma2:2b` crashes on this hardware (llama runner segfault, Ollama v0.18.3 / i7-7500U). Switched to `llama3.2:3b` which runs stably. `gemma2:2b` can be revisited with a future Ollama update.

---

## Phase 5 — Backend API ✅

> Goal: a FastAPI server that exposes the RAG chain as a streaming HTTP API.

- [x] `GET /health` — Ollama + model status
- [x] `POST /query` — streaming SSE response
- [x] `StreamingResponse` with SSE (sources event first, then tokens, then `[DONE]`)
- [x] Pydantic validation (`min_length=1`, `max_length=500`)
- [x] Error handling: Ollama unreachable, empty retrieval, blank input, summarization/generation failures — all streamed as `event: error` SSE events
- [x] CORS configured for `http://localhost:5173`

---

## Phase 6 — Frontend ✅

> Goal: a clean, functional chat UI that streams responses in real time.

- [x] Chat interface: message input (auto-resize), send button, conversation history
- [x] `fetch` + `ReadableStream` SSE consumer (Enter to send, Shift+Enter for new line)
- [x] Token-by-token rendering as they arrive
- [x] Animated typing indicator (3-dot bounce) while waiting for first token
- [x] Expandable source citations per AI message (unique filenames as chips)
- [x] Error messages rendered inline in the conversation (distinct red style)
- [x] Backend status dot in header (green/amber/red)
- [x] Responsive layout, light/dark mode via CSS variables

---

## Phase 7 — Integration & Testing ✅

> Goal: the full system works end-to-end reliably.

- [x] End-to-end test: question → streamed answer with citations — working
- [x] Edge case: out-of-domain ("capital of France?") → correctly refused ✓
- [x] Edge case: very long input — handled without crash (API rejects >500 chars via Pydantic) ✓
- [x] Edge case: blank/whitespace input — caught gracefully at chain level ✓
- [x] Measure response time on target hardware (i7-7500U, CPU-only):
  - Normal factual queries: **~65–86 seconds**
  - Oversized queries: **~132 seconds**
  - Streaming is critical — users see tokens from ~5s, full answer at ~65s
- [x] Top-k tuning: k=5 vs k=3 shows no meaningful time difference — **bottleneck is LLM inference, not retrieval**. k=5 kept for better recall.
- [x] Single model dual-role validated: `llama3.2:3b` handles both Summarizer and Main prompts correctly in all test cases
- [x] No regressions found

> **Performance note:** ~65–85s response time is expected on CPU-only hardware. Streaming masks latency — users see the first tokens within seconds. No further optimisation is warranted without a GPU.

---

## Phase 8 — Polish & Documentation ✅

> Goal: the project is presentable, reproducible, and easy to run from a fresh clone.

- [x] `README.md` complete: overview, stack, setup, all API endpoints, performance notes, technical decisions
- [x] All environment variables documented in `.env.example`
- [x] **Frontend improvements**
  - Trophy emoji favicon and "The Oscar Project" tab title
  - Floating trophy animation on empty state
  - `Thinking…` label + animated dots before first token
  - Pulsing accent border on AI bubble while actively streaming
  - Slide-in animation for each new message
  - Send button press animation
- [x] **Structured logging** — rotating file handler at `logs/oscar_project.log`; HTTP request middleware logs method, path, status, and latency; chain logs query mode, elapsed time, and errors
- [x] **User feedback** — thumbs up/down under each completed AI response; ratings stored in `data/feedback.jsonl`; `GET /feedback` endpoint for analysis
- [x] **RAG toggle** — `RAG ON / RAG OFF` button in chat header; sends `use_rag` flag to backend; when off, bypasses retrieval and answers from model's own knowledge for direct comparison
- [x] **Admin authentication** — password-protected admin portal; JWT-style Bearer token (SHA-256 of password); login page at `/admin/login`; protected React routes via `RequireAuth`; auto-redirect on 401
- [x] **Enhanced system status** — Ollama latency (ms), ChromaDB disk usage, uploads disk usage, RAM bar (used/total from `/proc/meminfo`), server uptime
- [x] **Visual ingestion indicators** — ✓ / ✗ icons (green/red) replace Yes/No text in file table; per-file inline "Ingest" button for un-ingested files; chunk count column
- [x] **Runtime model switching** — available Ollama models shown as chips; click = set LLM, Shift+click = set embed; warns when embed model change requires ChromaDB reset and re-ingestion
- [x] **Feedback section in admin** — total/up/down stats with positive-% bar; last 20 entries table with question, answer preview, and timestamp
- [ ] `setup.sh` for one-command local setup — deferred to post-MVP
- [ ] Screen capture demo — deferred to post-MVP

---

## Phase 9 — Docker Migration + Model Pool ✅

> Goal: containerise the full stack for reproducible local deployment; pre-pull a defined pool of CPU-appropriate models so the admin portal has multiple models to switch between.

**Infrastructure**
- [x] `backend/Dockerfile` — Python 3.12 slim; installs requirements, copies app code, sets entrypoint
- [x] `frontend/Dockerfile` — multi-stage build: Node 20 Alpine (Vite build) → nginx 1.27 Alpine (static serve)
- [x] `frontend/nginx.conf` — SPA routing (`try_files`), immutable cache headers for hashed bundles
- [x] `docker-compose.yml` — three services: `ollama`, `backend`, `frontend`; named volume for Ollama model files; bind mounts for `data/` and `logs/`
- [x] `.env.example` (project root) — docker-compose environment template; all secrets and tunable values documented

**Model pool**
- [x] `MODEL_POOL` env var — comma-separated list of models to pre-pull at container startup
- [x] `backend/entrypoint.sh` — waits for Ollama healthcheck, then pulls each model in `MODEL_POOL` (already-downloaded models skipped); starts uvicorn when pool is ready
- [x] Default pool: `llama3.2:3b` (stable baseline), `gemma3:1b` (fastest/smallest), `phi3.5:3.8b` (strong reasoning at small size)
- [x] All three models switchable at runtime via the existing admin portal model chips

**Frontend**
- [x] `VITE_API_BASE` build arg — bakes the backend URL into the JS bundle at image build time; falls back to `http://localhost:8000` in dev
- [x] `api.ts` updated to read `import.meta.env.VITE_API_BASE`

**Service wiring**
- [x] `backend` depends on `ollama` with `condition: service_healthy` — Docker waits for Ollama's `/api/tags` to return 200 before starting the backend
- [x] `OLLAMA_BASE_URL` is hardcoded to `http://ollama:11434` in docker-compose, overriding any `.env` value — backend always uses internal Docker networking

---

---

## Phase 10 — Brutalist UI Redesign 🔲

> Goal: modernise the chat interface and admin portal with a brutalist design language — bold typography, high-contrast palette, exposed grid structure, flat geometry.

**Design Language**
- [ ] Define design tokens: thick borders (2–3px solid), zero border-radius, monospace type scale, stark black/white base with one vivid accent colour
- [ ] Replace CSS custom property theme with brutalist palette: `--border: 2px solid #000`, `--radius: 0`, `--mono` as primary UI font
- [ ] Remove all box-shadows, gradients, pill shapes, and subtle opacities — every element is hard-edged and deliberate
- [ ] Dark mode treated as first-class, not an afterthought: inverted palette, same border weight

**Chat Page**
- [ ] Header: monospace logotype, thick bottom border, no background fill — transparent on scroll
- [ ] Message bubbles: rectangular, thick bordered, no rounded corners; user messages right-aligned with accent fill
- [ ] AI bubble: left-aligned, bordered box, monospace body text — typing indicator becomes a blinking cursor `▌`
- [ ] Input bar: full-width textarea with thick border, uppercase placeholder, square send button with arrow glyph
- [ ] Citations rendered as inline `[1]` superscripts → expandable numbered list below the message
- [ ] RAG toggle redesigned as a hard-edged `[RAG ON]` / `[RAG OFF]` label (no pill shape)
- [ ] Status dot replaced by a `■ LIVE` / `■ DOWN` text badge

**Admin Portal**
- [ ] Section headers: full-width thick border + uppercase, heavy-weight label — no dividers
- [ ] Status grid: replaced by a bordered table layout (metrics as table rows, not cards)
- [ ] File table: zebra striping with thick row borders, action column on the left (reversed reading order)
- [ ] Model chips replaced by a toggle-style selector: each model is a bordered rectangular label, active state = filled background
- [ ] Drop zone: thick dashed border, uppercase instruction text, no emoji icons
- [ ] Buttons: `[INGEST]`, `[DELETE]`, `[RESET]` — all caps, bordered, no fill on secondary actions

**Typography**
- [ ] Pull in `JetBrains Mono` (or `IBM Plex Mono`) as primary UI font via `@font-face` — no external CDN dependency
- [ ] Heading scale: 11px uppercase tracking, 15px body, 22px stat values — same as current but rendered in mono
- [ ] No italic, no light weights; every label either regular or bold

---

## Phase 11 — Advanced Model Management ✅

> Goal: transform the admin portal's model section into a full model lifecycle manager — pull, inspect, switch, and delete models without leaving the UI.

**Backend**
- [ ] `GET /admin/models` — extend response to include model size, parameter count, quantization, and last-switched timestamp (from Ollama `/api/show`)
- [ ] `DELETE /admin/models/{model_name}` — removes a model from Ollama (`DELETE /api/delete`); rejects if model is currently active
- [ ] `GET /admin/models/pull/status` — SSE stream of pull progress for an in-flight `ollama pull` (byte count, total, percentage)
- [ ] Persist last-switched timestamp for each model in a local JSON sidecar (`data/model_history.json`)

**Frontend**
- [ ] **Model cards** (replaces chips): each model displayed as a bordered card showing name, size, quant level, last switched; active LLM and embed marked with coloured tags
- [ ] **Pull new model**: input field + `[PULL]` button; progress shown inline via SSE (download bar + bytes/total); error shown if model name is invalid
- [ ] **Delete model**: `[DELETE]` button per card; blocked with tooltip if model is currently active as LLM or embed
- [ ] **Switch confirmation**: switching the embed model triggers a modal warning — "switching embed model requires ChromaDB reset and full re-ingestion; all current vectors will be lost"
- [ ] **LLM selector** and **Embed selector** as separate, clearly labelled sections — no more Shift+click ambiguity
- [ ] Model history: collapsible "Last switched" log per model (timestamp, role switched to)

---

## Phase 12 — Advanced RAG File & Vector DB Management 🔲

> Goal: give operators full visibility and control over what's ingested, how it's structured in ChromaDB, and how to maintain a healthy knowledge base.

**Backend**
- [ ] `GET /admin/files/{filename}/preview` — returns the first N rows (CSV) or first 500 characters (prose) of an uploaded file; no full read into memory
- [ ] `POST /admin/files/bulk-delete` — accepts a list of filenames, deletes files and their ChromaDB vectors in a single transaction
- [ ] `POST /admin/ingest/bulk` — triggers ingestion of all pending files in one call with per-file status returned
- [ ] `GET /admin/chromadb/stats` — extend status with per-file chunk counts, total embedding dimensions, estimated disk usage per file
- [ ] Ingestion event log: append each ingestion run (file, timestamp, chunk count, strategy used, duration) to `data/ingest_log.jsonl`
- [ ] `GET /admin/ingest/log` — returns the last 50 ingestion events

**Frontend**
- [ ] **File browser**: multi-select checkboxes; `[INGEST SELECTED]` and `[DELETE SELECTED]` bulk actions in a sticky action bar
- [ ] **File preview panel**: clicking a filename opens a side drawer with the first N rows/lines shown in a monospace code block
- [ ] **Ingestion history tab**: table of recent ingestion events (file, date, strategy, chunks, duration)
- [ ] **ChromaDB inspector**: shows per-file chunk breakdown as a horizontal bar chart (chunk count / total), plus collection-level stats (total vectors, disk size)
- [ ] **Health indicator per file**: if a file has been modified on disk since last ingestion, flag it with a `[STALE]` badge and prompt re-ingestion

---

## Phase 13 — Advanced RAG Engineering 🔲

> Goal: expose RAG pipeline configuration in the admin portal; upgrade retrieval quality with hybrid search and reranking; add multi-turn memory; enable prompt editing without code changes.

**Chunking Strategy Configuration**
- [ ] `RagConfig` model: stores chunking strategy (`semantic` | `recursive` | `sentence` | `fixed`), chunk size, overlap, semantic breakpoint threshold — persisted to `data/rag_config.json`
- [ ] `GET /admin/rag/config` — returns current config
- [ ] `PUT /admin/rag/config` — updates config; triggers `get_vector_store.cache_clear()` so next ingestion uses new parameters; warns that existing vectors were chunked differently
- [ ] Ingestion pipeline reads `rag_config.json` at ingest time, not just at startup — each file stores the strategy used in its ingestion log entry
- [ ] Admin UI: "Chunking Strategy" card with radio selector and parameter inputs; save button with a warning banner: "Changing strategy does not automatically re-ingest existing files"

**Hybrid Search**
- [ ] Add `rank_bm25` (BM25Okapi) as a keyword retriever alongside the existing vector retriever
- [ ] Reciprocal Rank Fusion (RRF): merge vector and BM25 result lists; configurable blend weight (`semantic_weight`, `keyword_weight`) in `RagConfig`
- [ ] Hybrid retrieval exposed as a toggle in the admin portal ("Semantic only" | "Hybrid")

**Cross-Encoder Reranking**
- [ ] Integrate `sentence-transformers` `CrossEncoder` (`cross-encoder/ms-marco-MiniLM-L-6-v2`) as an optional reranker stage
- [ ] Reranker takes the top-k retrieval results, re-scores them, returns the top-r subset (configurable) to the Summarizer
- [ ] Enabled/disabled via `RagConfig.reranking_enabled` toggle in admin portal
- [ ] Note: adds ~1–2s on CPU; disabled by default

**Conversation Memory**
- [ ] `ConversationBuffer`: stores last N (configurable, default 4) turns per `session_id` — held in-memory, keyed by UUID passed from frontend
- [ ] `POST /query` accepts optional `session_id`; if provided, last N turns are prepended to the main prompt as `(human, assistant)` message pairs
- [ ] Frontend: generates a `session_id` on page load (stored in `sessionStorage`), sends it with every query request
- [ ] "New conversation" button in the chat header clears the buffer by generating a new `session_id`

**Prompt Editor**
- [ ] Prompts (`SUMMARIZER_PROMPT`, `MAIN_PROMPT`, `DIRECT_PROMPT`) loaded from `data/prompts.json` at startup; fall back to hardcoded defaults if file absent
- [ ] `GET /admin/prompts` — returns current prompts
- [ ] `PUT /admin/prompts` — saves to `data/prompts.json`; updates in-memory prompts without restart
- [ ] Admin UI: three labelled textarea fields (Summarizer system, Main system, Direct system) with a `[SAVE]` button and a `[RESET TO DEFAULT]` button

**Configurable Retrieval Parameters**
- [ ] `RagConfig` extended with `top_k` (default 5), `score_threshold` (default None), `reranker_top_r` (default 3)
- [ ] Admin UI: numeric inputs for top-k and score threshold in the "Retrieval" settings card

---

## Phase 14 — Kubernetes Migration 🔲

> Goal: migrate from Docker Compose to a production-grade Kubernetes cluster matching the architecture defined in `the_oscar_project.svg` — four workloads (frontend, backend, ollama, logs), persistent volumes, ingress, config/secret management.

**Architecture (from `the_oscar_project.svg`)**
```
User ──→ Ingress ──→ frontend (nginx)
                          │
                    /api/ proxy
                          │
                       backend (FastAPI)
                          │
              ┌───────────┼────────────┐
           ChromaDB    LLM (Ollama)   logs
         (PVC-backed)  (PVC-backed)
```

**Manifests — `k8s/` directory**
- [ ] `k8s/namespace.yaml` — `oscar` namespace; all resources scoped to it
- [ ] `k8s/configmap.yaml` — `OLLAMA_BASE_URL`, `CHROMA_COLLECTION_NAME`, `FRONTEND_ORIGIN`, `MODEL_POOL`, `OLLAMA_LLM_MODEL`, `OLLAMA_EMBED_MODEL`
- [ ] `k8s/secret.yaml` — `ADMIN_PASSWORD` as a Kubernetes Secret (base64); never stored in plaintext in manifests
- [ ] `k8s/pvc.yaml` — four PersistentVolumeClaims:
  - `ollama-data` (models, 20Gi, ReadWriteOnce)
  - `chromadb-data` (vectors, 2Gi, ReadWriteOnce)
  - `uploads-data` (raw files, 1Gi, ReadWriteOnce)
  - `logs-data` (application logs, 1Gi, ReadWriteOnce)

**Ollama**
- [ ] `k8s/ollama/deployment.yaml` — single replica; mounts `ollama-data` at `/root/.ollama`; resource limits (CPU: 4, memory: 6Gi)
- [ ] `k8s/ollama/service.yaml` — ClusterIP on port 11434; not exposed externally
- [ ] Liveness probe: `exec: [ollama, list]` (every 30s, failure threshold 3)
- [ ] Readiness probe: same — backend Pod does not start until Ollama is ready (init container or readiness gate)

**Backend**
- [ ] `k8s/backend/deployment.yaml` — single replica; mounts `chromadb-data`, `uploads-data`, `logs-data`; env from ConfigMap + Secret; init container waits for `ollama-svc:11434` to respond
- [ ] `k8s/backend/service.yaml` — ClusterIP on port 8000
- [ ] Liveness probe: `GET /health` (every 15s)
- [ ] Readiness probe: `GET /health` (every 10s, initial delay 10s)
- [ ] Resource limits (CPU: 1, memory: 1Gi)

**Frontend**
- [ ] `k8s/frontend/deployment.yaml` — single replica; nginx serving the React build; `VITE_API_BASE=/api` baked at image build time
- [ ] `k8s/frontend/service.yaml` — ClusterIP on port 80
- [ ] Liveness probe: `GET /` (every 30s)

**Ingress**
- [ ] `k8s/ingress.yaml` — nginx Ingress controller; routes `/api/` → `backend-svc:8000`, `/` → `frontend-svc:80`; rewrite rule strips `/api` prefix before forwarding; sets `Origin: http://localhost:5173` header for CORS compatibility
- [ ] Cloudflare Tunnel annotation support: optional `external-dns` annotation for automatic DNS when deployed with a named tunnel

**Observability**
- [ ] `k8s/logging/` — lightweight log aggregation: `fluent-bit` DaemonSet tailing the `logs-data` PVC and `stdout` from all pods; outputs to stdout (or optionally to a Loki instance)
- [ ] Application logs (`logs/oscar_project.log`) served at `GET /admin/logs/stream` via SSE in the admin portal

**Deployment tooling**
- [ ] `Makefile` targets: `make k8s-apply`, `make k8s-delete`, `make k8s-status`
- [ ] `k8s/kustomization.yaml` — Kustomize base with namespace, common labels, resource list
- [ ] `.github/workflows/build.yml` — GitHub Actions CI: build + push Docker images to registry on merge to main, then `kubectl rollout restart` for each deployment

---

## Future Considerations (Post-MVP)

- **Monitoring**: Prometheus metrics on the backend (`/metrics` endpoint via `prometheus-fastapi-instrumentator`); Grafana dashboard for request rate, latency, and retrieval score distribution
- **Auto data refresh**: CronJob that fetches new Oscar ceremony data from a public source and triggers ingestion automatically
- **A/B evaluation framework**: log retrieval scores and user feedback per session; compare pipeline variants (chunking strategy, top-k, reranking) over time
- **Multi-tenancy**: per-user ChromaDB collections with isolated knowledge bases (useful for a generic RAG platform)
- **Model fine-tuning**: LoRA fine-tune `llama3.2:3b` on Oscar-domain Q&A pairs generated from the knowledge base

---

## Hardware Baseline

| Constraint | Implication |
|---|---|
| No GPU | All inference runs on CPU via Ollama (llama.cpp backend) |
| Limited RAM | Single model loaded at a time; Summarizer + Main share one Ollama instance |
| Slow inference | Streaming is mandatory — users see tokens as they're generated |
| Local only | No cloud APIs, no network dependency at runtime |
