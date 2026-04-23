import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncIterator

import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, BackgroundTasks
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.config import settings
from app.core.auth import require_admin, get_admin_token
from app.core.logging import get_logger, get_request_id, set_request_id, new_request_id
from app.core.runtime import runtime
from app.core.model_history import record_switch, get_history
from app.rag.ingestion import (
    ingest_file,
    delete_file_documents,
    list_indexed_files,
    get_strategy_name,
    SUPPORTED_EXTENSIONS,
)
from app.core.ingest_log import append_entry, get_last_ingested, get_recent as get_recent_log
from app.core.rag_config import RagConfig, load_rag_config, save_rag_config
from app.core.prompts import get_prompts, save_prompts, reset_prompts, DEFAULTS as PROMPT_DEFAULTS
from app.rag.store import reset_vector_store, get_vector_store

logger = get_logger("oscar.admin")

UPLOADS_DIR = Path(settings.chroma_persist_dir).parent / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

_startup_time = time.time()


# ── Auth endpoint (no protection required) ────────────────────────────────────

_auth_router = APIRouter(prefix="/admin", tags=["admin"])


class LoginRequest(BaseModel):
    password: str


@_auth_router.post("/auth/login")
async def login(body: LoginRequest):
    """Validates the admin password and returns a Bearer token."""
    if body.password != settings.admin_password:
        raise HTTPException(status_code=401, detail="Incorrect password.")
    return {"token": get_admin_token()}


# ── Protected router ──────────────────────────────────────────────────────────

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
)


# ── Request models ────────────────────────────────────────────────────────────

class PullModelRequest(BaseModel):
    model_name: str


class SetModelRequest(BaseModel):
    model_name: str
    role: str  # "llm" or "embed"


class IngestRequest(BaseModel):
    force: bool = False
    filename: str | None = None        # ingest a single file if provided
    filenames: list[str] | None = None  # ingest a specific list of files


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _probe_model(model_name: str, role: str) -> str | None:
    """
    Sends a minimal inference request to Ollama to verify the model doesn't crash.
    Returns an error string if the model fails, None if it passes (or just times out).
    """
    logger.debug("Probing model '%s' for role '%s' via %s", model_name, role, settings.ollama_base_url)
    try:
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=30) as client:
            if role == "llm":
                resp = await client.post(
                    f"{settings.ollama_base_url}/api/generate",
                    json={"model": model_name, "prompt": "hi", "stream": False, "options": {"num_predict": 1}},
                )
            else:
                resp = await client.post(
                    f"{settings.ollama_base_url}/api/embed",
                    json={"model": model_name, "input": "test"},
                )
        probe_ms = int((time.perf_counter() - t0) * 1000)
        if resp.status_code != 200:
            detail = resp.json().get("error", resp.text[:200]) if resp.content else str(resp.status_code)
            logger.warning(
                "Model probe failed: '%s' role=%s  HTTP %d  detail=%s  (%dms)",
                model_name, role, resp.status_code, detail, probe_ms,
            )
            return f"Model '{model_name}' failed inference test (HTTP {resp.status_code}): {detail}"
        logger.debug("Model probe passed: '%s' role=%s  %dms", model_name, role, probe_ms)
        return None
    except httpx.TimeoutException:
        logger.debug("Model probe timed out for '%s' (role=%s) — treated as ok", model_name, role)
        return None  # Slow model ≠ broken model
    except Exception as e:
        logger.error("Model probe error for '%s' (role=%s): %s", model_name, role, e, exc_info=True)
        return str(e)


def _dir_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return round(total / (1024 * 1024), 2)


def _read_mem() -> dict:
    try:
        with open("/proc/meminfo") as f:
            lines = {k.strip(): v.strip() for k, v in
                     (line.split(":", 1) for line in f if ":" in line)}
        total = int(lines["MemTotal"].split()[0]) // 1024
        available = int(lines["MemAvailable"].split()[0]) // 1024
        return {"total_mb": total, "available_mb": available, "used_mb": total - available}
    except Exception:
        return {}


# ── System status ─────────────────────────────────────────────────────────────

@router.get("/status")
async def admin_status():
    """Enhanced system status: Ollama latency, disk usage, RAM, uptime."""
    ollama_ok = False
    ollama_latency_ms = None
    models = []
    try:
        t0 = time.perf_counter()
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(f"{settings.ollama_base_url}/api/tags")
            ollama_latency_ms = int((time.perf_counter() - t0) * 1000)
            if resp.status_code == 200:
                ollama_ok = True
                models = [m["name"] for m in resp.json().get("models", [])]
    except Exception:
        pass

    indexed = list_indexed_files()
    uptime_s = int(time.time() - _startup_time)
    mem = _read_mem()

    return {
        "ollama": "ok" if ollama_ok else "unreachable",
        "ollama_latency_ms": ollama_latency_ms,
        "available_models": models,
        "active_llm_model": runtime.llm_model,
        "active_embed_model": runtime.embed_model,
        "chroma_collection": settings.chroma_collection_name,
        "chroma_size_mb": _dir_size_mb(Path(settings.chroma_persist_dir)),
        "uploads_size_mb": _dir_size_mb(UPLOADS_DIR),
        "indexed_files": len(indexed),
        "total_chunks": sum(f["chunk_count"] for f in indexed),
        "uptime_seconds": uptime_s,
        "ram": mem,
    }


# ── Model management ──────────────────────────────────────────────────────────

@router.get("/models")
async def list_models():
    """
    Lists all Ollama models with enriched metadata:
    size, parameter count, quantization level, and last-switched history.
    """
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(f"{settings.ollama_base_url}/api/tags")
            resp.raise_for_status()
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Ollama unreachable: {e}")

    history = get_history()
    raw_models = resp.json().get("models", [])

    models = []
    for m in raw_models:
        details = m.get("details", {})
        hist = history.get(m["name"], {})
        models.append({
            "name": m["name"],
            "size_bytes": m.get("size", 0),
            "parameter_size": details.get("parameter_size", ""),
            "quantization_level": details.get("quantization_level", ""),
            "last_switched": hist.get("last_switched"),
            "last_role": hist.get("role"),
        })

    return {
        "models": models,
        "active_llm_model": runtime.llm_model,
        "active_embed_model": runtime.embed_model,
    }


@router.post("/models/pull")
async def pull_model(request: PullModelRequest):
    """
    Pulls a model from Ollama registry and streams progress as SSE.

    SSE event format:
      data: {"status": "pulling manifest", "pct": 0, "completed": 0, "total": 0}
      data: {"status": "pulling layer …", "pct": 45, "completed": 12345, "total": 27000}
      data: {"status": "success", "pct": 100, "completed": 0, "total": 0}
      data: {"status": "error", "detail": "model not found"}
      data: [DONE]
    """
    async def _generate() -> AsyncIterator[str]:
        logger.info("Pull started: %s → %s/api/pull", request.model_name, settings.ollama_base_url)
        t0 = time.time()
        try:
            async with httpx.AsyncClient(timeout=600) as client:
                async with client.stream(
                    "POST",
                    f"{settings.ollama_base_url}/api/pull",
                    json={"name": request.model_name, "stream": True},
                ) as resp:
                    if resp.status_code != 200:
                        body = await resp.aread()
                        detail = json.loads(body).get("error", f"HTTP {resp.status_code}") if body else f"HTTP {resp.status_code}"
                        logger.error(
                            "Pull rejected by Ollama: '%s'  HTTP %d  detail=%s",
                            request.model_name, resp.status_code, detail,
                        )
                        yield f'data: {json.dumps({"status": "error", "detail": detail})}\n\n'
                        yield "data: [DONE]\n\n"
                        return

                    async for raw_line in resp.aiter_lines():
                        if not raw_line:
                            continue
                        try:
                            obj = json.loads(raw_line)
                        except Exception:
                            continue

                        status = obj.get("status", "")
                        total = obj.get("total", 0)
                        completed = obj.get("completed", 0)
                        pct = round(completed / total * 100) if total > 0 else 0

                        yield f'data: {json.dumps({"status": status, "pct": pct, "completed": completed, "total": total})}\n\n'

                        if status == "success":
                            elapsed_s = round(time.time() - t0, 1)
                            logger.info("Pull complete: '%s'  %ss", request.model_name, elapsed_s)
                            break

        except Exception as e:
            logger.error("Pull failed for '%s': %s", request.model_name, e, exc_info=True)
            yield f'data: {json.dumps({"status": "error", "detail": str(e)})}\n\n'

        yield "data: [DONE]\n\n"

    return StreamingResponse(_generate(), media_type="text/event-stream")


@router.delete("/models/{model_name:path}")
async def delete_model(model_name: str):
    """
    Removes a model from Ollama.
    Returns 409 if the model is currently active as LLM or embed.
    """
    if model_name == runtime.llm_model:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot delete '{model_name}': it is the active LLM model. Switch to another model first.",
        )
    if model_name == runtime.embed_model:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot delete '{model_name}': it is the active embed model. Switch to another model first.",
        )

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.request(
                "DELETE",
                f"{settings.ollama_base_url}/api/delete",
                json={"name": model_name},
            )
            if resp.status_code == 404:
                raise HTTPException(status_code=404, detail=f"Model '{model_name}' not found in Ollama.")
            if resp.status_code not in (200, 204):
                raise HTTPException(status_code=502, detail=f"Ollama returned HTTP {resp.status_code}.")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Delete failed: {e}")

    logger.info("Model deleted from Ollama: %s", model_name)
    return {"status": "deleted", "model": model_name}


@router.post("/models/set")
async def set_model(request: SetModelRequest):
    """
    Switches the active LLM or embedding model at runtime.
    Runs a quick inference probe first — rejects models that crash the Ollama runner.
    Changing the embed model requires a ChromaDB reset + re-ingestion.
    """
    if request.role not in ("llm", "embed"):
        raise HTTPException(status_code=422, detail="role must be 'llm' or 'embed'.")

    probe_error = await _probe_model(request.model_name, request.role)
    if probe_error:
        logger.warning("Model probe failed for '%s' (%s): %s", request.model_name, request.role, probe_error)
        raise HTTPException(status_code=422, detail=probe_error)

    if request.role == "llm":
        previous = runtime.llm_model
        runtime.llm_model = request.model_name
        record_switch(request.model_name, "llm")
        logger.info("LLM model switched: %s → %s", previous, request.model_name)
        return {
            "status": "switched",
            "role": "llm",
            "previous": previous,
            "active": runtime.llm_model,
            "warning": None,
        }

    # role == "embed"
    previous = runtime.embed_model
    runtime.embed_model = request.model_name
    get_vector_store.cache_clear()
    record_switch(request.model_name, "embed")
    logger.info("Embed model switched: %s → %s", previous, request.model_name)
    return {
        "status": "switched",
        "role": "embed",
        "previous": previous,
        "active": runtime.embed_model,
        "warning": (
            "Embedding model changed. Existing ChromaDB vectors were generated with "
            f"'{previous}' and are now incompatible. Reset ChromaDB and re-ingest all files."
        ),
    }


# ── File manager ──────────────────────────────────────────────────────────────

@router.post("/files/upload")
async def upload_files(files: list[UploadFile] = File(...)):
    """Uploads files to the uploads directory. Does not ingest automatically."""
    results = []
    for upload in files:
        ext = Path(upload.filename).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            results.append({
                "filename": upload.filename,
                "status": "rejected",
                "reason": f"Unsupported type '{ext}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}",
            })
            continue
        dest = UPLOADS_DIR / upload.filename
        content = await upload.read()
        dest.write_bytes(content)
        results.append({"filename": upload.filename, "status": "uploaded", "size_bytes": len(content)})
        logger.info("File uploaded: %s (%d bytes)", upload.filename, len(content))

    return {"files": results}


@router.get("/files")
async def list_files():
    """Lists uploaded files with size, upload date, ingestion status, and chunk count."""
    indexed_map = {f["source_file"]: f["chunk_count"] for f in list_indexed_files()}

    files = []
    for f in sorted(UPLOADS_DIR.iterdir()):
        if f.is_file():
            stat = f.stat()
            last_ingested = get_last_ingested(f.name)
            file_mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
            stale = False
            if last_ingested and f.name in indexed_map:
                from datetime import datetime as dt
                ingested_at = dt.fromisoformat(last_ingested)
                stale = file_mtime > ingested_at
            files.append({
                "filename": f.name,
                "size_bytes": stat.st_size,
                "uploaded_at": file_mtime.isoformat(),
                "ingested": f.name in indexed_map,
                "chunk_count": indexed_map.get(f.name, 0),
                "stale": stale,
                "last_ingested": last_ingested,
            })

    return {"files": files}


@router.delete("/files/{filename}")
async def delete_file(filename: str):
    """Deletes a file from disk and removes its documents from ChromaDB."""
    dest = UPLOADS_DIR / filename
    if not dest.exists():
        raise HTTPException(status_code=404, detail=f"File '{filename}' not found.")
    removed_chunks = delete_file_documents(filename)
    dest.unlink()
    logger.info("File deleted: %s (%d chunks removed)", filename, removed_chunks)
    return {"filename": filename, "status": "deleted", "chunks_removed": removed_chunks}


# ── Ingestion ─────────────────────────────────────────────────────────────────

@router.post("/ingest")
async def ingest(request: IngestRequest, background_tasks: BackgroundTasks):
    """
    Ingests files into ChromaDB.
    - filename: ingest a single file; omit to ingest all pending files.
    - force: re-ingest even if already indexed.
    """
    indexed_files = {f["source_file"] for f in list_indexed_files()}

    if request.filenames:
        to_ingest = []
        for name in request.filenames:
            target = UPLOADS_DIR / name
            if target.exists():
                to_ingest.append(target)
    elif request.filename:
        target = UPLOADS_DIR / request.filename
        if not target.exists():
            raise HTTPException(status_code=404, detail=f"File '{request.filename}' not found.")
        to_ingest = [target]
    else:
        all_files = [f for f in UPLOADS_DIR.iterdir() if f.is_file()]
        to_ingest = all_files if request.force else [
            f for f in all_files if f.name not in indexed_files
        ]

    if not to_ingest:
        return {
            "status": "nothing_to_ingest",
            "detail": "All files are already indexed. Use force=true to re-ingest.",
        }

    trigger_rid = get_request_id()

    def _run():
        # Carry the triggering request's ID into the background task
        set_request_id(trigger_rid)
        logger.info(
            "Ingestion task started: %d file(s)  force=%s",
            len(to_ingest), request.force,
        )
        succeeded, failed = 0, 0
        for fp in to_ingest:
            t0 = time.time()
            try:
                if request.force:
                    delete_file_documents(fp.name)
                n = ingest_file(fp)
                duration_ms = int((time.time() - t0) * 1000)
                append_entry(fp.name, n, get_strategy_name(fp), duration_ms)
                succeeded += 1
            except Exception as e:
                duration_ms = int((time.time() - t0) * 1000)
                logger.error(
                    "Ingestion failed for '%s' after %dms: %s",
                    fp.name, duration_ms, e,
                    exc_info=True,
                )
                failed += 1
        logger.info(
            "Ingestion task complete: %d succeeded  %d failed",
            succeeded, failed,
        )

    background_tasks.add_task(_run)
    return {
        "status": "ingestion_started",
        "files_queued": [f.name for f in to_ingest],
        "force": request.force,
    }


# ── ChromaDB management ───────────────────────────────────────────────────────

@router.get("/documents")
async def list_documents():
    """Lists indexed files with chunk counts."""
    indexed = list_indexed_files()
    return {"indexed_files": indexed, "total_chunks": sum(f["chunk_count"] for f in indexed)}


@router.delete("/chromadb/reset")
async def reset_chromadb():
    """Wipes the entire ChromaDB collection. Irreversible."""
    reset_vector_store()
    logger.warning("ChromaDB collection wiped by admin.")
    return {"status": "reset", "detail": "ChromaDB collection wiped."}


@router.get("/chromadb/stats")
async def chromadb_stats():
    """Per-file chunk counts with percentage of total."""
    indexed = list_indexed_files()
    total = sum(f["chunk_count"] for f in indexed)
    return {
        "files": [
            {
                "source_file": f["source_file"],
                "chunk_count": f["chunk_count"],
                "pct": round(f["chunk_count"] / total * 100, 1) if total > 0 else 0,
            }
            for f in sorted(indexed, key=lambda x: x["chunk_count"], reverse=True)
        ],
        "total_chunks": total,
    }


# ── File preview ──────────────────────────────────────────────────────────────

@router.get("/files/{filename}/preview")
async def preview_file(filename: str):
    """
    Returns a short text preview of a file.
    - CSV: first 10 rows (raw text)
    - PDF: first page text
    - All others: first 1000 characters
    """
    dest = UPLOADS_DIR / filename
    if not dest.exists():
        raise HTTPException(status_code=404, detail=f"File '{filename}' not found.")

    ext = dest.suffix.lower()
    try:
        if ext == ".csv":
            lines = dest.read_text(encoding="utf-8", errors="replace").splitlines()
            preview = "\n".join(lines[:10])
            if len(lines) > 10:
                preview += f"\n… ({len(lines) - 10} more rows)"
        elif ext == ".pdf":
            from langchain_community.document_loaders import PyPDFLoader
            loader = PyPDFLoader(str(dest))
            docs = loader.load()
            preview = docs[0].page_content[:1000] if docs else "(empty)"
        else:
            text = dest.read_text(encoding="utf-8", errors="replace")
            preview = text[:1000]
            if len(text) > 1000:
                preview += "\n…"
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Preview failed: {e}")

    return {"filename": filename, "preview": preview}


# ── Bulk file operations ──────────────────────────────────────────────────────

class BulkDeleteRequest(BaseModel):
    filenames: list[str]


@router.post("/files/bulk-delete")
async def bulk_delete_files(request: BulkDeleteRequest):
    """Deletes multiple files from disk and removes their ChromaDB documents."""
    results = []
    for filename in request.filenames:
        dest = UPLOADS_DIR / filename
        if not dest.exists():
            results.append({"filename": filename, "status": "not_found"})
            continue
        removed_chunks = delete_file_documents(filename)
        dest.unlink()
        logger.info("File deleted (bulk): %s (%d chunks removed)", filename, removed_chunks)
        results.append({"filename": filename, "status": "deleted", "chunks_removed": removed_chunks})
    return {"results": results}


# ── Ingestion history ─────────────────────────────────────────────────────────

@router.get("/ingest/log")
async def ingest_log():
    """Returns the most recent 50 ingestion log entries, newest first."""
    return {"entries": get_recent_log(50)}


# ── RAG configuration ─────────────────────────────────────────────────────────

@router.get("/rag/config")
async def get_rag_config():
    """Returns the current RAG pipeline configuration."""
    from dataclasses import asdict
    return asdict(load_rag_config())


class RagConfigRequest(BaseModel):
    strategy: str | None = None
    chunk_size: int | None = None
    chunk_overlap: int | None = None
    semantic_breakpoint_threshold: float | None = None
    top_k: int | None = None
    score_threshold: float | None = None
    hybrid_search: bool | None = None
    semantic_weight: float | None = None
    keyword_weight: float | None = None
    reranking_enabled: bool | None = None
    reranker_top_r: int | None = None
    memory_turns: int | None = None


@router.put("/rag/config")
async def update_rag_config(request: RagConfigRequest):
    """
    Updates RAG pipeline configuration. Only supplied fields are changed.
    Changes to chunking strategy/size do NOT automatically re-ingest existing files.
    Changes to hybrid_search/reranking/top_k take effect on the next query.
    """
    from dataclasses import asdict

    config = load_rag_config()
    updated: list[str] = []

    for field, value in request.model_dump(exclude_none=True).items():
        if hasattr(config, field):
            setattr(config, field, value)
            updated.append(field)

    if config.strategy not in ("semantic", "recursive", "sentence", "fixed"):
        raise HTTPException(
            status_code=422,
            detail="strategy must be one of: semantic, recursive, sentence, fixed",
        )
    if not (1 <= config.top_k <= 50):
        raise HTTPException(status_code=422, detail="top_k must be between 1 and 50.")
    if config.reranker_top_r > config.top_k:
        raise HTTPException(status_code=422, detail="reranker_top_r cannot exceed top_k.")

    save_rag_config(config)
    get_vector_store.cache_clear()

    chunking_changed = bool({"strategy", "chunk_size", "chunk_overlap", "semantic_breakpoint_threshold"} & set(updated))
    warning = (
        "Chunking parameters changed. Existing vectors were generated with the previous settings "
        "and may produce inconsistent retrieval. Re-ingest all files to apply the new strategy."
        if chunking_changed else None
    )

    logger.info("RAG config updated: %s", updated)
    return {"status": "updated", "fields": updated, "config": asdict(config), "warning": warning}


# ── Prompt management ─────────────────────────────────────────────────────────

@router.get("/prompts")
async def get_admin_prompts():
    """Returns the current system prompts."""
    return {"prompts": get_prompts(), "defaults": PROMPT_DEFAULTS}


class PromptsRequest(BaseModel):
    summarizer: str | None = None
    main: str | None = None
    direct: str | None = None


@router.put("/prompts")
async def update_prompts(request: PromptsRequest):
    """Saves updated prompts. Only supplied fields are changed. Takes effect immediately."""
    current = dict(get_prompts())
    updated: list[str] = []

    for key in ("summarizer", "main", "direct"):
        value = getattr(request, key, None)
        if value is not None:
            if not value.strip():
                raise HTTPException(status_code=422, detail=f"Prompt '{key}' cannot be empty.")
            current[key] = value.strip()
            updated.append(key)

    if not updated:
        raise HTTPException(status_code=422, detail="No prompt fields provided.")

    save_prompts(current)
    logger.info("Prompts updated: %s", updated)
    return {"status": "saved", "fields": updated}


@router.post("/prompts/reset")
async def reset_admin_prompts():
    """Resets all prompts to hardcoded defaults."""
    prompts = reset_prompts()
    logger.info("Prompts reset to defaults.")
    return {"status": "reset", "prompts": prompts}
