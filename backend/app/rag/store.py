from functools import lru_cache
from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings
from app.core.config import settings
from app.core.logging import get_logger
from app.core.runtime import runtime

logger = get_logger("oscar.store")


def get_embeddings() -> OllamaEmbeddings:
    return OllamaEmbeddings(
        base_url=settings.ollama_base_url,
        model=runtime.embed_model,
    )


@lru_cache(maxsize=1)
def get_vector_store() -> Chroma:
    """Returns a singleton ChromaDB vector store backed by disk."""
    logger.debug(
        "Initialising ChromaDB vector store: collection=%s  persist=%s  embed_model=%s",
        settings.chroma_collection_name, settings.chroma_persist_dir, runtime.embed_model,
    )
    return Chroma(
        collection_name=settings.chroma_collection_name,
        embedding_function=get_embeddings(),
        persist_directory=settings.chroma_persist_dir,
    )


def reset_vector_store() -> None:
    """Deletes all documents from the collection and clears the in-memory cache."""
    store = get_vector_store()
    store.delete_collection()
    get_vector_store.cache_clear()
    logger.warning(
        "ChromaDB collection '%s' wiped — cache cleared",
        settings.chroma_collection_name,
    )
