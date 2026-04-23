import httpx
from fastapi import APIRouter
from app.core.config import settings
from app.core.runtime import runtime

router = APIRouter()


@router.get("/health")
async def health_check():
    """Liveness check: verifies Ollama is reachable and returns active model names."""
    ollama_status = "unreachable"
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            resp = await client.get(f"{settings.ollama_base_url}/api/tags")
            if resp.status_code == 200:
                ollama_status = "ok"
    except Exception:
        pass

    return {
        "status": "ok",
        "ollama": ollama_status,
        "llm_model": runtime.llm_model,
        "embed_model": runtime.embed_model,
    }
