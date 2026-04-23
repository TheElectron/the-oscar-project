"""
RAG pipeline configuration.

Persisted to data/rag_config.json. Read at ingest time and query time
so admin changes take effect without a server restart.
"""
import json
from dataclasses import dataclass, asdict, fields
from pathlib import Path

from app.core.config import settings

_CONFIG_FILE = Path(settings.chroma_persist_dir).parent / "rag_config.json"


@dataclass
class RagConfig:
    # Chunking strategy (applied at ingest time)
    strategy: str = "semantic"          # "semantic" | "recursive" | "sentence" | "fixed"
    chunk_size: int = 800
    chunk_overlap: int = 100
    semantic_breakpoint_threshold: float = 90.0

    # Retrieval
    top_k: int = 5
    score_threshold: float | None = None

    # Hybrid search (BM25 + vector with RRF)
    hybrid_search: bool = False
    semantic_weight: float = 0.7
    keyword_weight: float = 0.3

    # Cross-encoder reranking (requires sentence-transformers)
    reranking_enabled: bool = False
    reranker_top_r: int = 3

    # Conversation memory
    memory_turns: int = 4


def load_rag_config() -> RagConfig:
    """Load config from disk, filling missing keys with defaults."""
    if not _CONFIG_FILE.exists():
        return RagConfig()
    try:
        data = json.loads(_CONFIG_FILE.read_text(encoding="utf-8"))
        valid_keys = {f.name for f in fields(RagConfig)}
        return RagConfig(**{k: v for k, v in data.items() if k in valid_keys})
    except Exception:
        return RagConfig()


def save_rag_config(config: RagConfig) -> None:
    _CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    _CONFIG_FILE.write_text(json.dumps(asdict(config), indent=2), encoding="utf-8")
