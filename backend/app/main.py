import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.logging import setup_logging, get_logger, set_request_id, new_request_id

setup_logging()
logger = get_logger("oscar.api")

app = FastAPI(
    title="The Oscar Project API",
    description="RAG-powered API for querying all editions of the Academy Awards.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request tracing + access log ──────────────────────────────────────────────

@app.middleware("http")
async def request_middleware(request: Request, call_next):
    rid = new_request_id()
    set_request_id(rid)
    request.state.request_id = rid

    t0     = time.perf_counter()
    method = request.method
    path   = request.url.path

    # Log request start for non-trivial paths (skip /health noise)
    if path not in ("/health", "/"):
        logger.debug("→ %s %s  client=%s", method, path, request.client.host if request.client else "?")

    try:
        response = await call_next(request)
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        logger.error(
            "Unhandled exception: %s %s  %dms",
            method, path, elapsed_ms,
            exc_info=True,
        )
        return JSONResponse(status_code=500, content={"detail": "Internal server error."})

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    status     = response.status_code

    # Choose log level by status code
    if status >= 500:
        log = logger.error
    elif status >= 400:
        log = logger.warning
    else:
        log = logger.info

    # Skip spammy health-check access log
    if path not in ("/health", "/"):
        log("← %s %s  %d  %dms", method, path, status, elapsed_ms)

    return response


# ── Startup diagnostics ───────────────────────────────────────────────────────

@app.on_event("startup")
async def on_startup():
    from app.core.runtime import runtime
    from app.core.rag_config import load_rag_config
    from app.core.prompts import get_prompts, DEFAULTS
    from pathlib import Path

    cfg    = load_rag_config()
    prompts = get_prompts()
    prompts_custom = any(prompts[k] != DEFAULTS[k] for k in DEFAULTS)
    data_dir = Path(settings.chroma_persist_dir).parent

    logger.info("━" * 60)
    logger.info("The Oscar Project — API starting up")
    logger.info("━" * 60)
    logger.info("Ollama base URL   : %s", settings.ollama_base_url)
    logger.info("LLM model         : %s", runtime.llm_model)
    logger.info("Embed model       : %s", runtime.embed_model)
    logger.info("ChromaDB          : %s  (collection: %s)", settings.chroma_persist_dir, settings.chroma_collection_name)
    logger.info("Data directory    : %s", data_dir)
    logger.info("Frontend origin   : %s", settings.frontend_origin)
    logger.info("─" * 60)
    logger.info("RAG strategy      : %s", cfg.strategy)
    logger.info("RAG top-k         : %d", cfg.top_k)
    logger.info("Hybrid search     : %s  (sem=%.2f  kw=%.2f)", cfg.hybrid_search, cfg.semantic_weight, cfg.keyword_weight)
    logger.info("Reranking         : %s  (top_r=%d)", cfg.reranking_enabled, cfg.reranker_top_r)
    logger.info("Memory turns      : %d", cfg.memory_turns)
    logger.info("Prompts           : %s", "custom (data/prompts.json)" if prompts_custom else "defaults")
    logger.info("━" * 60)


# ── Routes ────────────────────────────────────────────────────────────────────

from app.api.routes import health, query, admin, feedback  # noqa: E402

app.include_router(health.router,      tags=["health"])
app.include_router(query.router,       tags=["query"])
app.include_router(feedback.router,    tags=["feedback"])
app.include_router(admin._auth_router)  # login — no auth
app.include_router(admin.router)        # everything else — auth required
