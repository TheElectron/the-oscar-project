import hashlib
import time
from pathlib import Path
from typing import List

from langchain_core.documents import Document
from langchain_community.document_loaders import (
    CSVLoader,
    TextLoader,
    PyPDFLoader,
    UnstructuredMarkdownLoader,
)
from langchain_experimental.text_splitter import SemanticChunker
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.logging import get_logger
from app.rag.store import get_vector_store, get_embeddings

logger = get_logger("oscar.ingestion")

# Supported file extensions and their loaders
SUPPORTED_EXTENSIONS = {".csv", ".txt", ".pdf", ".json", ".md"}


def _get_loader(file_path: Path):
    ext = file_path.suffix.lower()
    if ext == ".csv":
        return CSVLoader(str(file_path), encoding="utf-8")
    if ext == ".pdf":
        return PyPDFLoader(str(file_path))
    if ext == ".md":
        return UnstructuredMarkdownLoader(str(file_path))
    # .txt and .json fall through to TextLoader
    return TextLoader(str(file_path), encoding="utf-8")


def _get_splitter(file_path: Path):
    """
    Returns the appropriate text splitter based on the current RagConfig.

    CSV: always RecursiveCharacterTextSplitter — the loader produces one Document
    per row, and fixed-size grouping preserves row context better than semantic splitting.

    All other formats: respects config.strategy —
      semantic  → SemanticChunker (embedding-similarity breakpoints)
      recursive → RecursiveCharacterTextSplitter (configurable size/overlap)
      sentence  → RecursiveCharacterTextSplitter with sentence-friendly separators
      fixed     → CharacterTextSplitter (hard fixed-size, minimal overlap logic)
    """
    from app.core.rag_config import load_rag_config
    from langchain_text_splitters import CharacterTextSplitter

    config = load_rag_config()

    if file_path.suffix.lower() == ".csv":
        return RecursiveCharacterTextSplitter(
            chunk_size=config.chunk_size,
            chunk_overlap=config.chunk_overlap,
            separators=["\n\n", "\n", ",", " ", ""],
        )

    if config.strategy == "semantic":
        return SemanticChunker(
            embeddings=get_embeddings(),
            breakpoint_threshold_type="percentile",
            breakpoint_threshold_amount=config.semantic_breakpoint_threshold,
        )
    if config.strategy == "sentence":
        return RecursiveCharacterTextSplitter(
            chunk_size=config.chunk_size,
            chunk_overlap=config.chunk_overlap,
            separators=[". ", "! ", "? ", "\n\n", "\n", " ", ""],
        )
    if config.strategy == "fixed":
        return CharacterTextSplitter(
            chunk_size=config.chunk_size,
            chunk_overlap=config.chunk_overlap,
            separator="\n",
        )
    # "recursive" — default fallback
    return RecursiveCharacterTextSplitter(
        chunk_size=config.chunk_size,
        chunk_overlap=config.chunk_overlap,
    )


def _doc_id(source: str, chunk_index: int) -> str:
    """Stable, deterministic document ID from source filename + chunk position."""
    raw = f"{source}::{chunk_index}"
    return hashlib.md5(raw.encode()).hexdigest()


def get_strategy_name(file_path: Path) -> str:
    """Returns the chunking strategy that will be used for this file."""
    if file_path.suffix.lower() == ".csv":
        return "recursive"
    from app.core.rag_config import load_rag_config
    return load_rag_config().strategy


def ingest_file(file_path: Path) -> int:
    """
    Loads, splits, and embeds a single file into ChromaDB.
    Returns the number of chunks ingested.
    """
    file_size_kb = round(file_path.stat().st_size / 1024, 1)
    logger.info("Ingesting: %s  (%.1f KB)", file_path.name, file_size_kb)

    # ── Load ───────────────────────────────────────────────────────────────────
    t_load = time.perf_counter()
    loader = _get_loader(file_path)
    try:
        raw_docs: List[Document] = loader.load()
    except Exception as e:
        logger.error(
            "Loader failed for %s (%s): %s",
            file_path.name, type(loader).__name__, e,
            exc_info=True,
        )
        raise
    load_ms = int((time.perf_counter() - t_load) * 1000)
    logger.debug(
        "Loaded %d raw doc(s) via %s · %dms",
        len(raw_docs), type(loader).__name__, load_ms,
    )

    # ── Split ──────────────────────────────────────────────────────────────────
    t_split = time.perf_counter()
    splitter = _get_splitter(file_path)
    try:
        chunks = splitter.split_documents(raw_docs)
    except Exception as e:
        logger.error(
            "Splitter failed for %s (%s): %s",
            file_path.name, type(splitter).__name__, e,
            exc_info=True,
        )
        raise
    split_ms = int((time.perf_counter() - t_split) * 1000)
    logger.debug(
        "Split into %d chunk(s) via %s · %dms",
        len(chunks), type(splitter).__name__, split_ms,
    )

    # Tag every chunk with the source filename for traceability
    for i, chunk in enumerate(chunks):
        chunk.metadata["source_file"] = file_path.name
        chunk.metadata["chunk_index"] = i

    ids = [_doc_id(file_path.name, i) for i in range(len(chunks))]

    # ── Embed + store ──────────────────────────────────────────────────────────
    t_store = time.perf_counter()
    try:
        store = get_vector_store()
        store.add_documents(documents=chunks, ids=ids)
    except Exception as e:
        logger.error(
            "ChromaDB store failed for %s: %s",
            file_path.name, e,
            exc_info=True,
        )
        raise
    store_ms = int((time.perf_counter() - t_store) * 1000)

    logger.info(
        "Ingested %s · %d chunks · load=%dms split=%dms embed+store=%dms",
        file_path.name, len(chunks), load_ms, split_ms, store_ms,
    )
    return len(chunks)


def delete_file_documents(filename: str) -> int:
    """
    Removes all ChromaDB documents that originated from the given filename.
    Returns the number of documents deleted.
    """
    store = get_vector_store()
    results = store.get(where={"source_file": filename})
    ids = results.get("ids", [])
    if ids:
        store.delete(ids=ids)
        logger.info("Removed %d chunk(s) from ChromaDB for: %s", len(ids), filename)
    else:
        logger.debug("No chunks found in ChromaDB for: %s", filename)
    return len(ids)


def list_indexed_files() -> List[dict]:
    """
    Returns one summary entry per unique source file currently in ChromaDB,
    with chunk count.
    """
    store = get_vector_store()
    results = store.get(include=["metadatas"])

    counts: dict[str, int] = {}
    for meta in results.get("metadatas", []):
        src = meta.get("source_file", "unknown")
        counts[src] = counts.get(src, 0) + 1

    return [{"source_file": src, "chunk_count": count} for src, count in sorted(counts.items())]
